"""The scheduling model never controls what SQLite may release."""

from collections import Counter
from contextlib import closing
from itertools import permutations
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from cohortguard.temporal_audit import AuditError
from scripts.eviction_fixture import examples, execute, registry
from scripts.eviction_policy import project
from scripts.eviction_replay import verify_case
from scripts.eviction_screen import evaluate, queues
from scripts.placement_policy import ACTIONS, Ready


def diagnostic(family, names=tuple("ABCD")):
    deadline, jobs = examples()[family]
    rename = dict(zip("ABCD", names, strict=True))
    ready = Ready(names[:3], tuple((rename[s], w, d) for s, w, d in jobs), deadline)
    return evaluate(ready, names[3])


class DecisionTests(unittest.TestCase):
    def test_grid_and_registry(self):
        self.assertEqual([len(set(queues(tuple("ABCD"), n))) for n in (2, 3)], [576, 11520])
        self.assertEqual(len({(c["family"], tuple(c["old"]), c["action"], tuple(c["change"] or ()))
                              for c in registry()}), 208)

    def test_strict_switch_with_later_loss(self):
        row = diagnostic("share")
        self.assertEqual([[sum(s[a][:9]) for a in ACTIONS] for s in row["scores"]],
                         [[37, 35, 20, 25], [35, 36, 20, 25]])
        self.assertEqual(row["choices"]["informed"], ["mix0", "mix1"])
        self.assertEqual(row["choices"]["restricted"], ["mix0", "mix0"])
        self.assertEqual([[sum(s[a][9:]) for a in ACTIONS] for s in row["scores"]],
                         [[18, 17, 9, 10], [18, 17, 8, 10]])

    def test_strict_switch_includes_reset(self):
        row = diagnostic("reset")
        self.assertEqual([[sum(s[a][:9]) for a in ACTIONS] for s in row["scores"]],
                         [[43, 41, 38, 45], [42, 44, 40, 43]])
        self.assertEqual(row["choices"]["informed"], ["clean1", "mix1"])
        self.assertEqual(row["choices"]["restricted"], ["clean1", "clean1"])

    def test_one_bit_and_label_permutations(self):
        for family in examples():
            ref = diagnostic(family)
            for names in permutations("ABCD"):
                row = diagnostic(family, names)
                self.assertEqual(row["scores"], ref["scores"])
                self.assertEqual(row["choices"], ref["choices"])
                self.assertEqual(row["choices"]["one_bit"], row["choices"]["informed"])

    def test_invalid_model_state(self):
        ready = next(queues(tuple("ABCD"), 2))
        for origins in [({"B"}, {"A", "B"}), ({"A"}, {"C", "B"}), ({"A"},)]:
            with self.assertRaises(ValueError):
                project(ready, "D", origins, "mix0")


class EvictionTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.base = Path(scratch.name)

    def sample(self, old="BD", action="mix1", change=("D", 18)):
        case = next(c for c in registry() if c["old"] == list(old) and c["family"] == "share"
                    and c["action"] == action and tuple(c["change"] or ()) == change)
        path = self.base / case["case"]
        execute(path, case, 1)
        report = verify_case(path, case, 1)
        return case, path, json.loads((path / "trace.json").read_bytes()), report

    def test_ledger_prefixes_match_visible_state_and_charges(self):
        views = []
        for history in ("BD", "DA"):
            _, path, data, _ = self.sample(history)
            with closing(sqlite3.connect(path / "ledger.sqlite")) as db:
                prefix = list(db.execute("SELECT kind,data FROM authority_events "
                                         "WHERE sequence <= 16 ORDER BY sequence"))
                charges = list(db.execute("SELECT artifact_id,payload FROM escrow_artifacts "
                                          "WHERE artifact_id LIKE 'warm%' ORDER BY artifact_id"))
            reads = [json.loads(row) for kind, row in prefix if kind == "read"]
            self.assertEqual(Counter(r["job_id"] for r in reads), {"A": 2, "B": 2, "D": 2})
            self.assertEqual(len(charges), 2)
            views.append(([row for row in prefix if row[0] != "read"], charges,
                          [(r["worker_id"], r["epoch"], r["checked_at"]) for r in reads],
                          [(e["cache"], len(e["origins"]), e["tick"]) for e in data["evictions"]]))
        self.assertEqual(*views)

    def test_revoked_evicted_input_blocks_release_until_retirement(self):
        for old, unsafe, unaffected in (("BD", "mix1", "mix0"), ("DA", "mix0", "mix1")):
            _, _, trace, report = self.sample(old, unsafe)
            self.assertEqual(report["credited"], 2)
            focus = trace["reports"][2]
            original, retry = focus["attempts"]
            self.assertIn("D", original["origins"])
            self.assertEqual((original["reason"], original["sequence"]), ("source_revoked", None))
            self.assertEqual((retry["epoch"], retry["origins"], focus["ack"]), (2, ["C"], 23))
            self.assertEqual(self.sample(old, unaffected)[-1]["credited"], 5)

    def test_unchanged_and_withdrawal_windows(self):
        for change in ((), ("C", 18), ("A", 21), ("B", 23)):
            for action in ACTIONS:
                self.sample(action=action, change=change)

    def test_trace_cannot_erase_history_or_invent_scan(self):
        case, path, trace, _ = self.sample()
        for field, invalid in (("origins", ["B"]), ("old_value", {}), ("released", 1),
                               ("epoch", 2), ("repeat", "B")):
            eviction = trace["evictions"][1]
            value, eviction[field] = eviction[field], invalid
            (path / "trace.json").write_text(json.dumps(trace))
            with self.assertRaises(AuditError):
                verify_case(path, case, 1)
            eviction[field] = value

    def test_ledger_must_record_the_repeat_read(self):
        case, path, _, _ = self.sample()
        with closing(sqlite3.connect(path / "ledger.sqlite")) as db, db:
            db.execute("DELETE FROM authority_events WHERE sequence=16")
        with self.assertRaises(AuditError):
            verify_case(path, case, 1)
