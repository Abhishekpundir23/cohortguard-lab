"""Small logical and SQLite checks for uncertain placement and rejection witnesses."""

from itertools import permutations
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from cohortguard.temporal_audit import AuditError
from scripts.budget_fixture import execute, registry
from scripts.budget_policy import choose, decide
from scripts.budget_queues import INSIDE, queues, scenario
from scripts.budget_replay import _matrix
from scripts.budget_screen import evaluate, qualify, select
from scripts.budget_shortcut import exclusion, place
from scripts.cover_oracle import simulate
from scripts.cover_queues import EVENTS, NAMES
from scripts.cover_replay import verify_case
from scripts.cover_screen import mask
from scripts.ring_policy import ACTIONS, Ready, preferences, rotations


class BudgetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.grid = list(queues())

    def test_fixed_profiles_and_immutable_input(self):
        self.assertEqual(len(set(self.grid)), 1024)
        ready = self.grid[0]
        for p in INSIDE[1:]:
            variant = scenario(ready, p)
            self.assertEqual([i for i in range(6) if ready.jobs[i] != variant.jobs[i]], [int(p[1])])
        for p, extra in (("ends", [1, 0, 0, 0, 0, 1]), ("middle", [0, 0, 0, 2, 0, 0])):
            self.assertEqual([b[1] - a[1] for a, b in zip(ready.jobs, scenario(ready, p).jobs)], extra)
        self.assertEqual(ready, scenario(ready, "nominal"))
        self.assertEqual(ready.focus_deadline - 1, scenario(ready, "margin").focus_deadline)
        with self.assertRaises(ValueError):
            scenario(ready, "q6")

    def test_full_sweep_and_first_violations(self):
        for i in (0, 27, 42, 225):
            ready = self.grid[i]
            decision = decide(i, ready)
            row = evaluate(ready, decision)
            for h in range(2):
                ref = preferences(ready)[0]
                first, scores = {}, dict.fromkeys(preferences(ready), 0)
                for p in INSIDE:
                    t = row["scores"][p][h]
                    for a in ACTIONS:
                        scores[a] += sum(x.bit_count() for x in t[a])
                        for k, (v, r) in enumerate(zip(t[a], t[ref], strict=True)):
                            if r & ~v:
                                first.setdefault(a, [p, k, r & ~v])
                self.assertEqual(first, row["rejections"][h])
                winner = max((a for a in scores if a not in first), key=scores.get)
                self.assertEqual(winner, decision["choices"]["budget"][h])
                self.assertEqual(winner, place(ready, rotations(NAMES)[h]))

    def test_first_overrun_rejection_and_saved_work(self):
        old = rotations(NAMES)[0]
        winner, rejected, work = choose(self.grid[27], old)
        self.assertEqual(winner, "mix0")
        self.assertEqual(rejected["mix1"], ["q3", EVENTS.index(("C", 36)), 0b1110000000])
        self.assertLess(work["forecasts"], 42)
        self.assertEqual(choose(self.grid[0], old)[2]["forecasts"], 6)

    def test_gain_can_depend_on_overrun(self):
        row = decide(225, self.grid[225])
        self.assertEqual(row["choices"]["cover"][1], "mix2")
        self.assertEqual(row["choices"]["budget"][1], "mix0")
        self.assertEqual(row["choices"]["next_use"][1], "mix2")

    def test_selected_roles_and_fallback(self):
        matches = {}
        for role, i in (("gain", 42), ("rescue", 27)):
            row = evaluate(self.grid[i], decide(i, self.grid[i]))
            matches[role] = [qualify(row, role)]
        matches["outside"] = []
        picked = select(matches)
        self.assertEqual(picked["gain"]["profile"], "q0")
        self.assertEqual(picked["rescue"]["change"], ("C", 36))
        self.assertTrue(picked["outside"]["fallback"])
        self.assertEqual(picked["outside"]["index"], 0)

    def test_invariant_under_source_renaming(self):
        q = self.grid[42]
        old = rotations(NAMES)[0]
        baseline = choose(q, old)
        for names in permutations(NAMES):
            label = dict(zip(NAMES, names, strict=True))
            jobs = tuple((label[s], w, d) for s, w, d in q.jobs)
            ready = Ready(names, jobs, q.focus_deadline)
            self.assertEqual(choose(ready, rotations(names)[0]), baseline)

    def test_shortcut_must_abstain_when_retry_can_meet_deadline(self):
        self.assertIsNone(exclusion(self.grid[42], rotations(NAMES)[0]))
        with self.assertRaises(ValueError):
            exclusion(self.grid[0], NAMES[:3])

    def test_shortcut_exact_slack_boundary(self):
        # Nominal q0 finishes at 30. The latest reload can delay it by
        # only one tick, so the unchanged +1 vector witnesses the loss.
        jobs = tuple((s, 1, d) for s, d in zip("ABEAEB", (31, 39, 40, 41, 42, 43)))
        q = Ready(NAMES, jobs, 30)
        for old in rotations(NAMES):
            proof = exclusion(q, old)
            self.assertEqual(proof["clean2"], ("q0", 0, 4))
            self.assertEqual(len(proof), 5)
            for a, (profile, index, bit) in proof.items():
                variant = scenario(q, profile)

                def outcome(action):
                    return mask(simulate(NAMES, old, variant.jobs, 30, action, EVENTS[index]))

                self.assertTrue(outcome("mix2") & ~outcome(a) & (1 << bit))

    def test_shortcut_encodes_withdrawals_in_grant_order(self):
        names = tuple("WXYZ")
        ready = Ready(names, tuple((s, 1, 40) for s in "WXYWXY"), 27)
        proof = exclusion(ready, tuple("XYW"))
        # The reference has seen Y and W. Both alternative mixes saw X.
        self.assertEqual(proof["mix0"], ("nominal", 2, 3))
        self.assertEqual(proof["mix1"], ("nominal", 2, 3))

    def test_invalid_or_incomplete_matrix(self):
        cases = registry()
        self.assertEqual(len(cases), 144)
        _matrix(cases)
        with self.assertRaises(AuditError):
            _matrix(cases[:-1])


class LedgerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = registry()

    def test_q3_retry_and_reference_against_store(self):
        with tempfile.TemporaryDirectory() as tmp:
            for action, ack in (("mix1", 42), ("mix0", 37)):
                spec = next(c for c in self.cases if c["profile"] == "q3" and c["old"] == list("BEA")
                            and c["change"] and c["action"] == action)
                path = Path(tmp) / action
                execute(path, spec, 1)
                verify_case(path, spec, 1)
                row = json.loads((path / "trace.json").read_bytes())["reports"][7]
                self.assertEqual((row["ack"], row["credited"]), (ack, ack <= 41))
                self.assertEqual(len(row["attempts"]), 2 if action == "mix1" else 1)

    def test_event_after_service_still_published(self):
        spec = dict(self.cases[0], jobs=[[s, 1, 42] for s in "ABEABE"], change=["E", 45])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "late"
            execute(path, spec, 1)
            verify_case(path, spec, 1)
            self.assertEqual(json.loads((path / "trace.json").read_bytes())["end_tick"], 35)
            db = sqlite3.connect((path / "ledger.sqlite").as_uri() + "?mode=ro", uri=True)
            try:
                row = db.execute("SELECT kind FROM authority_events ORDER BY sequence DESC LIMIT 1").fetchone()
                self.assertEqual(row, ("revoke",))
            finally:
                db.close()
