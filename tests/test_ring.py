"""Scheduling and SQLite replay checks for the matched three-worker experiment."""

from contextlib import closing
from itertools import permutations
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from cohortguard.temporal_audit import AuditError
from scripts.ring_fixture import DIAGNOSTIC, execute, registry, save
from scripts.ring_oracle import simulate
from scripts.ring_policy import ACTIONS, Ready, estimate, preferences, rotations
from scripts.ring_replay import verify, verify_case
from scripts.ring_screen import NAMES, changes, evaluate, queues


class DecisionTests(unittest.TestCase):
    def test_grid_dimensions_and_diagnostic_coverage(self):
        self.assertEqual([len(set(queues(n))) for n in (3, 4)], [11520, 23760])
        cases = registry()
        self.assertEqual(len(cases), 156)
        self.assertEqual({(tuple(c["old"]), c["action"], tuple(c["change"] or ())) for c in cases},
                         {(r, a, e or ()) for r in rotations(NAMES) for a in ACTIONS for e in changes(NAMES)})

    def test_protocol_choice_and_totals(self):
        row = evaluate(DIAGNOSTIC)
        self.assertEqual([[sum(t[a][:9]) for a in ACTIONS] for t in row["scores"]],
                         [[42, 45, 44, 39, 42, 42], [42, 42, 43, 37, 44, 42]])
        self.assertEqual(row["choices"]["informed"], ["mix1", "clean1"])
        self.assertEqual(row["choices"]["restricted"], ["mix2", "mix2"])
        self.assertEqual(row["choices"]["local"], ["mix1", "mix2"])
        self.assertEqual(row["choices"]["partner_deadline"], ["mix1", "mix0"])
        self.assertEqual(row["choices"]["partner_work"], ["mix2", "mix1"])

    def test_invariant_to_all_renamings(self):
        ref = evaluate(DIAGNOSTIC)
        for names in permutations(NAMES):
            lookup = dict(zip(NAMES, names, strict=True))
            jobs = tuple((lookup[s], w, d) for s, w, d in DIAGNOSTIC.jobs)
            row = evaluate(Ready(names, jobs, DIAGNOSTIC.focus_deadline))
            self.assertEqual(row["choices"], ref["choices"])
            self.assertEqual(row["scores"], ref["scores"])

    def test_repeat_home_paid_once_after_a_reset(self):
        jobs = (("E", 1, 30), ("A", 1, 34), ("A", 1, 35), ("B", 1, 37))
        ready = Ready(NAMES, jobs, 27)
        self.assertEqual(preferences(ready), ("mix1", "mix0", "mix2", "clean1", "clean0", "clean2"))
        # Losing B also forces A to reset because A read B. A was already
        # cold from clean0. Its second report reuses the same reload.
        rows = simulate(NAMES, tuple("BEA"), jobs, 27, "clean0", ("B", 29))
        self.assertEqual([r[2] for r in rows[4:]], [31, 35, 36, None])
        self.assertEqual(evaluate(ready)["scores"][0]["clean0"][6], 3)

    def test_invalid_input(self):
        with self.assertRaises(ValueError):
            Ready(NAMES, (("A", 1, 31), ("E", 1, 32)), 27)
        with self.assertRaises(ValueError):
            Ready(NAMES, (("A", 1, 31), ("B", 1, 30), ("E", 1, 32)), 27)
        with self.assertRaises(ValueError):
            estimate(DIAGNOSTIC, tuple("ABE"))
        with self.assertRaises(ValueError):
            simulate(NAMES, tuple("BEA"), DIAGNOSTIC.jobs, 30, "mix0", ("B", 25))


class LedgerTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.base = Path(scratch.name)

    def sample(self, old="BEA", action="mix1", change=("E", 26)):
        case = next(c for c in registry() if c["old"] == list(old) and c["action"] == action
                    and tuple(c["change"] or ()) == change)
        path = self.base / case["case"]
        execute(path, case, 1)
        verify_case(path, case, 1)
        return path, case, json.loads((path / "trace.json").read_bytes())

    def test_every_action_matches_the_same_visible_prefix(self):
        cases = registry()
        save(self.base / "manifest.json", dict(cases=cases, state_kib=1))
        for case in cases:
            execute(self.base / case["case"], case, 1)
        result = verify(self.base)
        self.assertEqual((result["cases"], result["stored"], result["credited"]), (156, 978, 745))
        view = result["matched_prefix"]
        for slot, home in enumerate(NAMES[:3]):
            source = view["sources"][home]
            self.assertEqual((source["last_read"], source["workers"], source["reads"]), (21 + slot, 2, 3))
            self.assertEqual(view["slots"][slot], dict(age=23 - 7 * slot, cache=[home], reads=3,
                                                       origins=2, other_pending=1))
        self.assertEqual(view["sources"]["C"]["reads"], 0)
        self.assertEqual((result["repair_stored"], result["repair_credited"]), (24, 0))

    def test_early_withdrawal_rejects_the_mixed_report_and_allows_clean_retry(self):
        _, _, trace = self.sample()
        focus = trace["reports"][3]
        original, retry = focus["attempts"]
        self.assertEqual(original["origins"], ["B", "C", "E"])
        self.assertEqual((original["reason"], original["sequence"]), ("source_revoked", None))
        self.assertEqual((retry["epoch"], retry["origins"], focus["ack"]), (2, ["C"], 31))
        self.assertFalse(focus["credited"])
        _, _, opposite = self.sample(old="EAB")
        self.assertEqual(opposite["reports"][3]["ack"], 27)

    def test_later_change_respects_original_acknowledgment(self):
        _, _, trace = self.sample(change=("E", 29))
        focus = trace["reports"][3]
        self.assertEqual((focus["ack"], focus["credited"]), (27, True))
        self.assertEqual(trace["reports"][5]["attempts"][0]["epoch"], 2)
        self.assertEqual(trace["reports"][6]["disposition"], "withdrawn")

    def test_trace_cannot_change_refresh_or_hide_evicted_origin(self):
        path, case, trace = self.sample()
        for entry, field, invalid in ((trace["refreshes"][2], "tick", 23),
                                      (trace["evictions"][0], "origins", ["A"]),
                                      (trace["refreshes"][0], "value", {}),
                                      (trace["evictions"][2], "released", 1)):
            original, entry[field] = entry[field], invalid
            (path / "trace.json").write_text(json.dumps(trace))
            with self.assertRaises(AuditError):
                verify_case(path, case, 1)
            entry[field] = original

    def test_replay_requires_last_refresh_in_ledger(self):
        path, case, _ = self.sample()
        with closing(sqlite3.connect(path / "ledger.sqlite")) as db, db:
            rows = db.execute("SELECT sequence,data FROM authority_events WHERE kind='read'")
            last = next(seq for seq, data in rows if json.loads(data)["checked_at"] == 23)
            db.execute("DELETE FROM authority_events WHERE sequence=?", (last,))
        with self.assertRaises(AuditError):
            verify_case(path, case, 1)
