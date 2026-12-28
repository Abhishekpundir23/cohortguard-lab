"""Independent tests of dispatch, serial costs, authority and captured bytes."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from cohortguard.temporal_audit import AuditError
from scripts.drain_fixture import execute, registry
from scripts.drain_inputs import EVENTS, RULES, bursts
from scripts.drain_oracle import simulate
from scripts.drain_policy import Model, commitments, pick, retained, serve
from scripts.drain_replay import _matrix, verify_case
from scripts.drain_screen import conditions, protected, selection, timely


def run(jobs, changes, name):
    return serve(jobs, name, Model(jobs, changes))


class SchedulingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.grid = list(bursts())

    def test_split_and_matrix(self):
        self.assertEqual(len(set(self.grid)), 1152)
        self.assertEqual(len(set(EVENTS)), 19)
        self.assertEqual(len(RULES), 10)
        selected = registry()
        _matrix(selected)
        self.assertEqual(len(selected), 80)
        self.assertLess(max(spec["index"] for spec in selected), 1024)
        with self.assertRaises(ValueError):
            _matrix(selected[:-1] + [selected[0]])

    def test_empty_overdue_prefix_is_not_an_infeasible_promise(self):
        jobs = [(None, 1, 2, 4), (None, 1, 1, 8)]
        order = [(0, 0), (1, 0)]
        self.assertEqual(retained(jobs, order, 6, set(), 2), 2)
        self.assertEqual(retained(jobs, order, 10, set(), 0), 0)
        with self.assertRaises(ValueError):
            retained(jobs, order, 6, set(), 1)

    def test_repair_and_stale_copies_are_optional(self):
        jobs = [("X", 1, 1, 8), (None, 1, 3, 8)]
        order = [(0, 0), (1, 0)]
        self.assertEqual(retained(jobs, order, 0, set(), 3), 3)
        self.assertEqual(retained(jobs, order, 0, {"X"}, 3), 2)
        self.assertEqual(retained(jobs, [(0, 1), (1, 0)], 1, {"X"}, 3), 2)

    def test_count_against_all_subsets_before_any_change(self):
        for jobs in self.grid[:128]:
            order = sorted(range(6), key=lambda i: (jobs[i][3], i))
            possible = []
            for mask in range(64):
                clock = 0
                for i in order:
                    if mask & (1 << i):
                        clock += jobs[i][2]
                        if clock > jobs[i][3]:
                            break
                else:
                    possible.append(mask)
            for must in [0, commitments(jobs)]:
                actual = retained(jobs, [(i, 0) for i in order], 0, set(), must)
                self.assertIn(actual, possible)
                self.assertEqual(actual & must, must)
                self.assertEqual(actual.bit_count(), max(m.bit_count() for m in possible if m & must == must))

    def test_guard_looks_past_stale_head_and_handles_exact_slack(self):
        jobs = [(None, 1, 1, 5), ("X", 1, 1, 6), (None, 1, 2, 7)]
        queue = [(1, 0), (2, 0), (0, 1)]
        self.assertEqual(pick("guard", jobs, queue, 0, {"X"}, 0), (1, 0))
        self.assertEqual(pick("head", jobs, queue, 0, {"X"}, 0), (0, 1))
        jobs[2] = (None, 1, 2, 8)
        self.assertEqual(pick("guard", jobs, queue, 0, {"X"}, 0), (0, 1))

    def test_discrete_replay_agrees_on_every_witness_branch(self):
        for i in (0, 1, 10, 17):
            jobs = self.grid[i]
            for changes in EVENTS:
                for rule in RULES:
                    case = run(jobs, changes, rule)
                    self.assertEqual(case, simulate(jobs, changes, rule))
                    if rule == "anchor":
                        self.assertEqual(protected(jobs, changes) & ~timely(jobs, case), 0)

    def test_unchanged_deadlines_and_cancellation_at_release(self):
        jobs = [(None, 1, 1, i + 1) for i in range(6)]
        for rule in RULES:
            self.assertEqual(run(jobs, (), rule)["ack"], [1, 2, 3, 4, 5, 6])
        case = run(jobs, [("A", 1), ("C", 2)], "fifo")
        self.assertEqual(case["actions"][0], [0, 0, 0, 1, "source_revoked"])
        self.assertEqual(case["ack"], [None, 2, None, 3, 4, 5])

    def test_commitment_can_exchange_ids_without_changing_count(self):
        jobs, changes = self.grid[17], EVENTS[2]
        ids = {r: timely(jobs, run(jobs, changes, r)) for r in ("anchor", "moore")}
        self.assertEqual(ids["anchor"].bit_count(), ids["moore"].bit_count())
        self.assertEqual(protected(jobs, changes) & ~ids["moore"], 1 << 5)
        self.assertEqual(ids["moore"] & ~ids["anchor"], 1 << 4)

    def test_witnesses_and_fallback_order(self):
        for spec in registry():
            if spec["rule"] != "anchor" or not spec["changes"]:
                continue
            jobs, changes = spec["jobs"], spec["changes"]
            runs = {r: run(jobs, changes, r) for r in ("guard", "moore", "anchor")}
            sets = {r: timely(jobs, case) for r, case in runs.items()}
            hits = conditions(sets, protected(jobs, changes), runs["anchor"]["actions"], changes)
            self.assertTrue(hits[spec["family"]])
        empty = selection({s: [] for s in ("gain", "loss", "promise", "interrupted")})
        self.assertEqual([v["index"] for v in empty.values()], [0, 1, 2, 3])
        self.assertTrue(all(v["fallback"] for v in empty.values()))


class StoreTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "case"
        self.spec = next(s for s in registry() if s["family"] == "interrupted"
                         and s["changes"] and s["rule"] == "anchor")
        execute(self.path, self.spec, 1)

    def test_clean_copy_refused_when_target_withdrawn_during_retry(self):
        result = verify_case(self.path, self.spec, 1)
        self.assertEqual(result["withdrawn"], 1)
        self.assertEqual(result["missed_protected"], 0)
        with closing(sqlite3.connect(self.path / "ledger.sqlite")) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM effects WHERE effect_id='q2'").fetchone(), (0,))
            self.assertEqual(db.execute("SELECT source_job_id FROM escrow_sources "
                                        "WHERE artifact_id='q2-1'").fetchall(), [("C",)])

    def test_trace_acknowledgment_must_match_ledger(self):
        path = self.path / "trace.json"
        trace = json.loads(path.read_text())
        trace["ack"][2] = 14
        path.write_text(json.dumps(trace))
        with self.assertRaises(AuditError):
            verify_case(self.path, self.spec, 1)

    def test_original_sources_remain_auditable_after_retirement(self):
        with closing(sqlite3.connect(self.path / "ledger.sqlite")) as db:
            db.execute("DELETE FROM escrow_sources WHERE artifact_id='q2-0' AND source_job_id='X'")
            db.commit()
        with self.assertRaises(AuditError):
            verify_case(self.path, self.spec, 1)


if __name__ == "__main__":
    unittest.main()
