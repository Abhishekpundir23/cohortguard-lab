"""Delivery contract, planning and evidence checks with small synthetic inputs."""

from itertools import permutations
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from cohortguard.temporal_audit import AuditError
from scripts.route_fixture import Broker, execute, intake
from scripts.route_inputs import PRIMARY, RULES, STRESS, development, registry
from scripts.route_oracle import evaluate
from scripts.route_policy import MS, VIEWS, alternatives, choose, predict, search, service
from scripts.route_replay import verify_case
from scripts.route_screen import row


class PlanningTests(unittest.TestCase):
    def test_registry(self):
        self.assertEqual(len(list(development())), 128)
        self.assertEqual(len(set(alternatives())), 448)
        cases = registry()
        self.assertEqual(len(cases), 168)
        for offset in range(0, len(cases), 6):
            block = cases[offset:offset + 6]
            self.assertEqual({s["rule"] for s in block}, set(RULES))
            self.assertEqual(len({(s["index"], s["block"], tuple(s["changes"])) for s in block}), 1)

    def test_independent_policies_and_orders(self):
        for i in (0, 2, 57):
            jobs = list(development())[i]
            self.assertEqual(row(i, jobs), row(i, jobs, independent=True))
        with self.assertRaises(ValueError):
            choose(jobs, "guess")

    def test_displacing_an_id_excludes_the_higher_total(self):
        jobs = list(development())[57]
        plans = search(jobs)
        self.assertEqual(plans["count"], ("VDVVVV", -1))
        self.assertEqual(plans["preserve"], VIEWS)
        before = [predict(jobs, VIEWS, h)[1] for h in PRIMARY]
        after = [predict(jobs, plans["count"], h)[1] for h in PRIMARY]
        self.assertTrue(before[1] & ~after[1])
        self.assertGreater(sum(map(int.bit_count, after)), sum(map(int.bit_count, before)))

    def test_protected_plan_can_improve_one_history(self):
        jobs = list(development())[2]
        plan = choose(jobs, "preserve")
        self.assertEqual(plan, ("DVVVVV", -1))
        self.assertEqual(predict(jobs, plan, ["VY"])[1], 31)
        self.assertEqual(predict(jobs, VIEWS, ["VY"])[1], 15)

    def test_schedule_against_all_orders(self):
        jobs = next(development())
        for history in PRIMARY + STRESS:
            plan = ("VVVVVV", 0)
            order, timely, allowed, prep, finish = predict(jobs, plan, history)
            revoked = set(history)
            durations = {}
            for i, (group, size, _) in enumerate(jobs):
                if allowed & (1 << i):
                    repair = i != 0 and "V" + group in revoked
                    durations[i] = (8 + (31 + 4 * size if repair else 0)) * MS
            origin = prep + len(revoked) * 5 * MS

            def hits(sequence):
                time, n = origin, 0
                for i in sequence:
                    time += durations[i]
                    n += time <= jobs[i][2]
                return n

            self.assertEqual(sorted(order), list(range(6)))
            self.assertEqual(timely.bit_count(), max(map(hits, permutations(durations))))
            self.assertEqual(finish, origin + sum(durations.values()) + (6 - len(durations)) * MS)

    def test_real_elapsed_includes_planning(self):
        jobs = next(development())
        for start in (0, 244 * MS, 500 * MS):
            for history in PRIMARY + STRESS:
                observed = service(jobs, VIEWS, history, start)
                expected = evaluate(jobs, VIEWS, history, elapsed=start)
                self.assertEqual(observed, (*expected[:3], expected[4]))
                if start == 500 * MS:
                    self.assertFalse(observed[1])


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def example(self, changes, rule="reactive", index=0):
        spec = dict(case="sample", index=index, block=0, jobs=list(development())[index],
                    rule=rule, changes=changes)
        directory = self.root / "sample"
        pool, _ = intake(spec, small=True)
        execute(directory, spec, pool, small=True)
        return directory, spec

    def test_available_alternate_has_its_own_capture(self):
        directory, spec = self.example(["VX"])
        result = verify_case(directory, spec, True)
        self.assertEqual(result["counts"]["via_retry"], 3)
        self.assertEqual(result["allowed"], 63)
        db = sqlite3.connect(directory / "ledger.sqlite")
        self.addCleanup(db.close)
        rows = db.execute("SELECT payload FROM escrow_artifacts WHERE job_id='A'").fetchall()
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0], rows[1])
        origins = db.execute("SELECT artifact_id,source_job_id FROM escrow_sources "
                             "WHERE artifact_id LIKE 'q0-%'")
        self.assertEqual(set(origins), {("q0-original", s) for s in ("VX", "A", "DATA")}
                         | {("q0-retry", s) for s in ("DX", "A", "DATA")})

    def test_no_permission_to_underlying_data(self):
        directory, spec = self.example(["VY", "DATA"], "spare")
        result = verify_case(directory, spec, True)
        self.assertEqual(result["allowed"], 0)
        self.assertEqual(result["counts"]["source_revoked"], 6)
        self.assertEqual(result["counts"]["retry"], 0)
        self.assertIn([5, "spare", "D", "source_revoked"], [r[:4] for r in result["responses"]])

    def test_prepared_detail_uses_no_withdrawn_summary(self):
        directory, spec = self.example(["VY"], "preserve", 2)
        result = verify_case(directory, spec, True)
        self.assertEqual(result["counts"]["via_retry"], 2)
        self.assertEqual(result["plan"], ("DVVVVV", -1))

    def test_customer_blocked_on_both_paths(self):
        directory, spec = self.example(["VX", "A"])
        result = verify_case(directory, spec, True)
        self.assertEqual(result["allowed"], 62)
        self.assertEqual(result["counts"]["retry"], 2)

    def test_both_group_routes_withdrawn(self):
        directory, spec = self.example(["VX", "DX"], "split")
        result = verify_case(directory, spec, True)
        self.assertEqual(result["allowed"], 50)
        self.assertEqual(result["counts"]["committed"], 3)
        self.assertEqual(result["counts"]["retry"], 0)

    def test_no_submission_with_incomplete_origins(self):
        jobs = next(development())
        broker = Broker(self.root / "ledger.sqlite", jobs, intake(dict(jobs=jobs), True)[0])
        epoch = broker.store.start_worker("slot-0")
        for origin in ("A", "VX"):
            broker.store.observe_read("slot-0", epoch, origin)
        broker.store.capture_artifact("slot-0", epoch, "A", b"{}", "q0-original")
        with self.assertRaisesRegex(AuditError, "wrong provenance"):
            broker.attempt(0, "original", "V")

    def test_changed_capture_is_detected(self):
        directory, spec = self.example(["VX"])
        db = sqlite3.connect(directory / "ledger.sqlite")
        self.addCleanup(db.close)
        with db:
            db.execute("UPDATE escrow_artifacts SET payload=? WHERE artifact_id='q0-retry'", (b"{}",))
        with self.assertRaises(AuditError):
            verify_case(directory, spec, True)

    def test_case_rejects_mismatched_clock_route_and_reply(self):
        directory, spec = self.example(["VX"])
        path = directory / "trace.json"
        original = path.read_text()
        for issue in ("clock", "route", "reply", "ticket", "truncated"):
            trace = json.loads(original)
            if issue == "clock":
                trace["dispatch"] = trace["request"]
            elif issue == "route":
                trace["events"][1][1] = "DDDDDD"
            elif issue == "reply":
                next(e for e in trace["events"] if "source_revoked" in e)[4] = "committed"
            elif issue == "ticket":
                trace["transactions"][0]["ticket"] = False
            else:
                trace["events"].pop()
            path.write_text(json.dumps(trace))
            with self.subTest(issue=issue), self.assertRaises(AuditError):
                verify_case(directory, spec, True)
