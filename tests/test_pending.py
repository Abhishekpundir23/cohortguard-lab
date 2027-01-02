import json
from contextlib import closing
import sqlite3
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cohortguard.temporal_audit import AuditError
from scripts.drain_inputs import compact
from scripts.pending_fixture import execute
from scripts.pending_inputs import RULES, registry
from scripts.pending_oracle import oracle
from scripts.pending_policy import DISPATCH, MS, plan
from scripts.pending_replay import DIGEST, score, verified_row
from scripts.pending_screen import model
from scripts.route_fixture import intake
from scripts.route_inputs import development


class PendingPolicyTests(unittest.TestCase):
    def test_balanced_blocks_and_frozen_inputs(self):
        cases = registry()
        self.assertEqual(sha256("".join(map(compact, cases)).encode()).hexdigest(), DIGEST)
        self.assertEqual(len(cases), 350)
        groups = {}
        for pos, spec in enumerate(cases):
            key = spec["index"], spec["scenario"], pos % 5
            groups.setdefault(key, []).append(spec["rule"])
        self.assertEqual(len(groups), 70)
        for rules in groups.values():
            self.assertCountEqual(rules, RULES)

    def test_independent_enumeration_and_ties(self):
        queues = list(development())
        for jobs in [queues[i] for i in (0, 3, 6, 71, 127)] + [
                [[group, 4, due * MS] for group in "XXYYXY"] for due in (10, 61, 200, 400)]:
            for notice in ("A", "V" + jobs[0][0]):
                self.assertEqual({r: plan(jobs, notice, r) for r in RULES}, oracle(jobs, notice))

    def test_one_tick_after_dispatch_can_block_a(self):
        jobs = [[g, 4, 52 * MS if i == 0 else 500 * MS] for i, g in enumerate("XXYYXY")]
        self.assertEqual(plan(jobs, "VX", "guard"), [])
        eager = plan(jobs, "VX", "eager")
        self.assertEqual(model(jobs, "VX", "eager", eager, True, DISPATCH), 63)
        self.assertEqual(model(jobs, "VX", "eager", eager, True, DISPATCH + 1), 62)
        self.assertEqual(model(jobs, "VX", "wait", [], True, DISPATCH + 1), 63)

    def test_preserves_non_head_identity(self):
        jobs = list(development())[3]
        def hits(rule):
            return model(jobs, "VX", rule, plan(jobs, "VX", rule), True, 80 * MS)
        self.assertEqual(plan(jobs, "VX", "guard"), [1, 4])
        self.assertEqual(plan(jobs, "VX", "slack"), [5, 1, 4])
        self.assertEqual(hits("wait"), 45)
        self.assertEqual(hits("slack"), 59)
        self.assertEqual(hits("guard"), 63)

    def test_unrelated_notice_is_not_a_planner_input(self):
        with self.assertRaises(AuditError):
            plan(next(development()), "DX", "guard")

    def test_loss_does_not_cancel_gain(self):
        rows = [dict(case=str(k), rule=r, index=0, scenario="short", repeat=k,
                     allowed=63, timely=1 if r == "wait" else 6, early=0, launched=[], before=0,
                     wall_ns=100 if k != 4 else 110, overshoot_ns=0, publication_wait_ns=0,
                     setup_ns=0, plan_ns=0, cpu_ns=0, writer_ns=0, observations=6, captures=6,
                     released_bytes=100, denied_bytes=0, tickets=40)
                for k in range(5) for r in RULES]
        result = score(rows)
        self.assertFalse(result["repeatable"])
        self.assertEqual(result["variation_ppm"]["guard"], 100000)
        self.assertEqual(result["totals"]["guard"]["gain"], 10)
        self.assertEqual(result["totals"]["guard"]["loss"], 5)
        with self.assertRaises(AuditError):
            score(rows[:-1])


class PendingFixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = registry()
        cls.pool, _ = intake(cls.cases[0], small=True)

    def run_case(self, scenario, rule, delay=1):
        spec = next(s for s in self.cases if s["index"] == 0 and s["scenario"] == scenario
                    and s["rule"] == rule)
        spec = dict(spec, delay_ns=delay * MS)
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "request"
        execute(path, spec, self.pool, small=True)
        return path, spec, verified_row(path, spec, small=True)

    def test_recovery_and_disjoint_work(self):
        for scenario, rule in (("short", "wait"), ("middle", "guard"), ("long", "cancel"),
                               ("customer", "eager"), ("unrelated", "slack"), ("delayed", "guard")):
            with self.subTest(scenario=scenario, rule=rule):
                _, _, row = self.run_case(scenario, rule)
                self.assertEqual(row["allowed"], 62 if scenario == "customer" else 63)
                self.assertEqual(row["denied_bytes"], 0)
                self.assertFalse(row["before"] & 1 and scenario != "unrelated")
                if scenario in ("unrelated", "delayed"):
                    self.assertEqual(row["plan"], [])

    def test_abort_reuses_epoch_except_on_cancel(self):
        for rule in RULES:
            _, _, row = self.run_case("abort", rule)
            self.assertEqual(row["observations"], 7 if rule == "cancel" else 6)
            self.assertEqual(row["captures"], 6)

    def test_reject_ledger_bytes_disagreeing_with_trace(self):
        path, spec, _ = self.run_case("abort", "guard")
        with closing(sqlite3.connect(path / "ledger.sqlite")) as db, db:
            db.execute("UPDATE effects SET payload=? WHERE effect_id='q0'", (b"different",))
        with self.assertRaises(AuditError):
            verified_row(path, spec, small=True)

    def test_reject_altered_visibility_transfers_and_ticket_order(self):
        path, spec, row = self.run_case("middle", "guard", 12)
        self.assertTrue(row["plan"])
        file = path / "trace.json"
        raw = file.read_text()
        for mutate in (
                lambda t: t.update(plan=[]),
                lambda t: t["launches"][0].__setitem__(2, not t["launches"][0][2]),
                lambda t: t.update(settled=t["origin"]),
                lambda t: t["publisher"][1].__setitem__(2, "A"),
                lambda t: t["checks"][0].__setitem__(2, []),
                lambda t: t["transactions"][-1].update(ticket=0),
                lambda t: t["events"][-1].__setitem__(4, "source_revoked")):
            with self.subTest(mutate=mutate):
                changed = json.loads(raw)
                mutate(changed)
                file.write_text(json.dumps(changed))
                with self.assertRaises(AuditError):
                    verified_row(path, spec, small=True)
