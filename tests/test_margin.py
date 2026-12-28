"""Service errors, immutable promises, independent bounds and real ledger checks."""

from contextlib import closing
from itertools import permutations
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from cohortguard.temporal_audit import AuditError
from scripts.drain_inputs import EVENTS
from scripts.drain_oracle import simulate as previous
from scripts.margin_fixture import execute, registry
from scripts.margin_inputs import PROFILES, RULES, charge, grid
from scripts.margin_oracle import floor, simulate
from scripts.margin_policy import Dispatcher, Model, serve
from scripts.margin_replay import _matrix, verify_case
from scripts.margin_screen import encode, evaluate, select


def trial(jobs, changes, profile, rule):
    return serve(Dispatcher(jobs, charge(profile)), rule, Model(jobs, changes, profile))


class MarginTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.jobs = list(grid())

    def test_uncharged_reproduces_previous_decisions(self):
        self.assertEqual(len(self.jobs), 1024)
        for jobs in self.jobs[:6]:
            for changes in EVENTS:
                for name in ("anchor", "guard", "drain", "moore"):
                    old, fallback = trial(jobs, changes, "exact", name)
                    self.assertEqual(fallback, 0)
                    original = previous(jobs, changes, name)
                    self.assertEqual(old["actions"], [[i, k, 4*t, 4*u, r]
                                                       for i, k, t, u, r in original["actions"]])
                    self.assertEqual(old["ack"], [4*t if t is not None else None for t in original["ack"]])

    def test_solo_and_joint_infeasibility_are_different(self):
        jobs = [(None, 1, 1, 2)] * 2 + [("X", 1, 2, 12)] * 4
        changes = (("X", 1),)
        self.assertEqual(floor(jobs, changes, "exact"), (3, 0, 0))
        self.assertEqual(floor(jobs, changes, "plan"), (3, 1, 0))
        self.assertEqual(floor(jobs, changes, "s1"), (3, 1, 2))
        self.assertEqual(floor(jobs, changes, "r1"), (3, 1, 0))

    def test_offline_reference_against_permutations(self):
        for i in (0, 6, 7, 17):
            j = self.jobs[i]
            for p in PROFILES:
                mask, minimum, impossible = floor(j, EVENTS[1], p)
                ids = [k for k in range(6) if mask & (1 << k)]
                best = 0
                for order in permutations(ids):
                    time = 0
                    for n, k in enumerate(order, 1):
                        time += 4 * (j[k][2] + int(p == f"s{k}")) + charge(p)
                        if time > 4 * j[k][3]:
                            break
                        self.assertFalse(impossible & (1 << k))
                        best = max(best, n)
                self.assertEqual(best + minimum, len(ids))

    def test_hidden_charge_cannot_change_earlier_dispatches(self):
        jobs, changes = self.jobs[7], EVENTS[6]
        for rule in RULES:
            reference, _ = trial(jobs, changes, "plan", rule)
            for p in PROFILES[2:]:
                actual, _ = trial(jobs, changes, p, rule)
                for k, action in enumerate(reference["actions"]):
                    other = actual["actions"][k]
                    self.assertEqual(other[:3], action[:3])
                    if p == ("r" if action[1] else "s") + str(action[0]):
                        self.assertEqual(other[3], action[3] + 4)
                        break
                    self.assertEqual(other, action)
                else:
                    self.assertEqual(actual, reference)

    def test_immutable_denominator_and_both_simulators(self):
        for jobs in (self.jobs[6], self.jobs[8], self.jobs[17]):
            for changes in (EVENTS[1], EVENTS[14]):
                protected = floor(jobs, changes, "exact")[0]
                for p in PROFILES:
                    row, counts, _ = evaluate(jobs, Dispatcher(jobs, charge(p)), changes, p)
                    self.assertEqual(row["protected"], protected)
                    for rule in RULES:
                        self.assertGreaterEqual(counts[rule]["excess"], 0)
                        self.assertEqual(row["runs"][rule], encode(simulate(jobs, changes, p, rule)["actions"]))

    def test_after_incurrence_margin_equals_charged_forecast(self):
        for j in self.jobs[:20]:
            d = Dispatcher(j, 1)
            state = ({0: 0, 1: 0, 2: 1, 5: 0}, 12, {"X"}, True)
            self.assertEqual(d.choose("margin", *state), d.choose("priced", *state))
            self.assertEqual(d.choose("flat", *state), d.choose("priced", *state))

    def test_permission_change_on_dispatch_and_commit(self):
        j = [(None, 1, 1, i + 2) for i in range(6)]
        case, _ = trial(j, (("B", 2), ("E", 4)), "plan", "drain")
        self.assertEqual(case["actions"][1], [1, 0, 6, 10, "source_revoked"])
        self.assertEqual(case["actions"][3], [3, 0, 16, 20, "committed"])
        self.assertIsNone(case["ack"][4])
        tied, _ = trial(j, (("A", 1),), "exact", "drain")
        self.assertEqual(tied["actions"][0][-1], "source_revoked")

    def test_frozen_anchor_fallback_when_overloaded(self):
        jobs = self.jobs[6]
        run, fallback = trial(jobs, EVENTS[1], "s0", "anchor")
        self.assertGreater(fallback, 0)
        self.assertEqual(run["ack"][:2], [17, 60])
        self.assertEqual(trial(jobs, EVENTS[1], "s0", "margin")[0]["ack"][5], 30)

    def test_fallback_selection_keeps_indices_distinct(self):
        choices = select({name: {} for name in ("save", "loss", "forced", "retry")})
        self.assertEqual(len({c["index"] for c in choices.values()}), 4)
        self.assertTrue(all(c["fallback"] for c in choices.values()))
        self.assertEqual(choices["retry"]["profile"], "r0")


class LedgerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "case"
        self.spec = next(s for s in registry() if s["family"] == "retry" and
                         s["profile"] == "r0" and s["rule"] == "margin")
        execute(self.path, self.spec, 1)

    def test_retry_charge_precedes_recapture(self):
        totals = verify_case(self.path, self.spec, 1)
        self.assertGreater(totals["retries"], 0)
        with closing(sqlite3.connect(self.path / "ledger.sqlite")) as db:
            seen = db.execute("SELECT captured_at FROM escrow_artifacts WHERE artifact_id='q0-1'").fetchone()
            self.assertEqual(seen, (73,))
            self.assertEqual(db.execute("SELECT source_job_id FROM escrow_sources WHERE artifact_id='q0-1'")
                             .fetchall(), [("A",)])

    def test_cannot_substitute_another_delay_or_omit_a_case(self):
        with self.assertRaises(AuditError):
            verify_case(self.path, dict(self.spec, profile="plan"), 1)
        cases = registry()
        self.assertEqual(len(cases), 64)
        _matrix(cases)
        with self.assertRaises(ValueError):
            _matrix(cases[1:])

    def test_reject_changed_dispatch_charge(self):
        path = self.path / "trace.json"
        trace = json.loads(path.read_text())
        trace["actions"][0][2] = 0
        path.write_text(json.dumps(trace))
        with self.assertRaises(AuditError):
            verify_case(self.path, self.spec, 1)


if __name__ == "__main__":
    unittest.main()
