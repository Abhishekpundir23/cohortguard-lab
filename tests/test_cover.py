"""Test report identity preservation and the limits of the service model."""

from contextlib import closing
from itertools import permutations
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from cohortguard.temporal_audit import AuditError
from scripts.cover_fixture import SELECTED, execute, registry
from scripts.cover_oracle import simulate
from scripts.cover_policy import contains, decide, forecast
from scripts.cover_queues import EVENTS, NAMES, queues
from scripts.cover_replay import verify_case
from scripts.cover_screen import actual, evaluate, mask, select
from scripts.ring_policy import ACTIONS, Ready, rotations


class ForecastTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.grid = list(queues())

    def test_matrix(self):
        self.assertEqual(len(set(self.grid)), 1024)
        self.assertEqual([len(self.grid[i].jobs) for i in (0, 511, 512, 1023)], [5, 5, 6, 6])
        self.assertEqual(len(set(EVENTS)), 85)
        self.assertEqual((EVENTS[1], EVENTS[-1]), (("A", 25), ("C", 45)))

    def test_identical_counts_are_insufficient_for_inclusion(self):
        self.assertFalse(contains([0b1011], [0b1101]))
        self.assertFalse(contains([0b1111, 0b1100], [0b0011, 0b0011]))
        self.assertTrue(contains([0b1111, 0b1011], [0b1101, 0b1001]))
        with self.assertRaises(ValueError):
            contains([7], [7, 7])

    def test_fixed_forecasts_agree_at_every_tick(self):
        for ready in self.grid[::53]:
            choices, tables, windows = decide(ready)
            self.assertLess(windows, 12 * 21)
            for h, old in enumerate(rotations(NAMES)):
                table = tables[h]
                for action in ACTIONS:
                    expected = [mask(simulate(NAMES, old, ready.jobs, ready.focus_deadline, action, e))
                                for e in EVENTS]
                    self.assertEqual(expected, table[action])
                ref = table[choices["next_use"][h]]
                for rule in ("cover", "common"):
                    self.assertTrue(contains(table[choices[rule][h]], ref))

    def test_read_release_and_postcompletion_boundaries(self):
        ready = Ready(NAMES, (("A", 1, 32), ("E", 1, 39), ("B", 1, 40)), 28)
        old = rotations(NAMES)[0]
        values, _ = forecast(ready, old, "clean1")
        # Withdrawal during restart prevents a read. At release it
        # prevents only the commit. A tick later C was already released.
        for tick, reason in [(25, "read_revoked"), (28, "required_revoked"), (29, "stored")]:
            event = ("C", tick)
            rows = simulate(NAMES, old, ready.jobs, 28, "clean1", event)
            self.assertEqual(rows[3][1], reason)
            self.assertEqual(values[EVENTS.index(event)], mask(rows))
        self.assertEqual(values[-4:], [values[0]] * 4)

    def test_renaming_preserves_preferences_and_predictions(self):
        queue = self.grid[63]
        result = decide(queue)
        for names in permutations(NAMES):
            mapping = dict(zip(NAMES, names, strict=True))
            jobs = tuple((mapping[s], w, d) for s, w, d in queue.jobs)
            self.assertEqual(decide(Ready(names, jobs, queue.focus_deadline)), result)

    def test_no_reselection_after_overrun(self):
        row, _ = evaluate(80, self.grid[80])
        self.assertEqual(row["choices"]["cover"][1], "mix0")
        self.assertEqual(row["choices"]["next_use"][1], "mix1")
        i = EVENTS.index(("C", 34))
        for profile, lost in (("nominal", 0), ("slower", 1 << 7)):
            table = row["scores"][profile][1]
            self.assertEqual(table["mix1"][i] & ~table["mix0"][i], lost)
        self.assertEqual(self.grid[80].jobs[0], ("E", 1, 32))

    def test_selection_and_marked_fallback(self):
        rows = [evaluate(i, self.grid[i])[0] for i in (0, 63, 80)]
        selected = select(rows)
        self.assertEqual({role: (s["index"], s["change"]) for role, s in selected.items()}, SELECTED)
        self.assertEqual([role for role, spec in selected.items() if spec["fallback"]], ["swap"])

    def test_invalid_forecasts_rejected(self):
        with self.assertRaises(ValueError):
            forecast(self.grid[0], NAMES[:3], "mix0")
        with self.assertRaises(ValueError):
            forecast(self.grid[0], rotations(NAMES)[0], "other")
        with self.assertRaises(ValueError):
            actual(self.grid[0].jobs, "unknown")


class DiagnosticTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cases = registry()

    def sample(self, family, profile, old, action):
        case = next(c for c in self.cases if c["family"] == family and c["profile"] == profile
                    and c["old"] == list(old) and c["change"] and c["action"] == action)
        path = self.root / case["case"]
        execute(path, case, 1)
        verify_case(path, case, 1)
        return path, case, json.loads((path / "trace.json").read_bytes())

    def test_gain_and_drift_ledgers(self):
        self.assertEqual(len(self.cases), 144)
        for family, profile, old, task, actions, times in [
                ("gain", "nominal", "BEA", "q0", ("mix1", "mix2"), [38, 34]),
                ("drift", "nominal", "EAB", "q3", ("mix1", "mix0"), [35, 41]),
                ("drift", "slower", "EAB", "q3", ("mix1", "mix0"), [36, 42])]:
            acks = []
            for action in actions:
                _, _, trace = self.sample(family, profile, old, action)
                acks.append(next(r["ack"] for r in trace["reports"] if r["task"] == task))
            self.assertEqual(acks, times)

    def test_trace_cannot_claim_a_missing_credit(self):
        path, spec, trace = self.sample("drift", "slower", "EAB", "mix0")
        late = trace["reports"][7]
        self.assertFalse(late["credited"])
        late["credited"] = True
        (path / "trace.json").write_text(json.dumps(trace))
        with self.assertRaises(AuditError):
            verify_case(path, spec, 1)

    def test_missing_refresh_read_rejected(self):
        path, spec, _ = self.sample("gain", "nominal", "BEA", "mix2")
        with closing(sqlite3.connect(path / "ledger.sqlite")) as db, db:
            rows = db.execute("SELECT sequence,data FROM authority_events WHERE kind='read'")
            idx = next(seq for seq, data in rows if json.loads(data)["checked_at"] == 23)
            db.execute("DELETE FROM authority_events WHERE sequence=?", (idx,))
        with self.assertRaises(AuditError):
            verify_case(path, spec, 1)
