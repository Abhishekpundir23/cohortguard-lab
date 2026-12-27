"""Check the ledger, logical return channel and offered-work denominators together."""

from contextlib import closing
from copy import deepcopy
import json
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import unittest

from cohortguard.deadline import classify, reconcile
from cohortguard.deadline_demo import OFFERS, SCHEDULE, run_trace
from cohortguard.report_fixture import make_fixture
from cohortguard.temporal_audit import AuditError, audit_snapshot


class DeadlineContractTests(unittest.TestCase):
    def test_conflicting_observations(self):
        for revoked, call, ack in ((None, None, 4), (None, 5, 4), (5, 5, None), (4, 5, 6)):
            with self.subTest(revoked=revoked, call=call, ack=ack), self.assertRaises(AuditError):
                classify(deadline=5, revoked_at=revoked, original_call_at=call, ack_at=ack)

    def test_each_grant_uses_a_different_synthetic_input(self):
        grants = {offer.source for offer in OFFERS}
        self.assertEqual(len({make_fixture(source, 1).data for source in grants}), len(grants))

    def test_snapshot_requires_a_transaction(self):
        with closing(sqlite3.connect(":memory:")) as db:
            with self.assertRaisesRegex(AuditError, "open transaction"):
                audit_snapshot(db)


@unittest.skipUnless(sys.platform == "linux", "report workers need Linux")
class DeadlineDemoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.path = Path(temp.name) / "demo"
        cls.ledger = cls.path / "ledger.sqlite"
        cls.result = run_trace(cls.path, "fork", state_kib=16)
        cls.trace = json.loads((cls.path / "trace.json").read_text())
        cls.rows = {row["task_id"]: row for row in cls.result["offers"]}

    def attempts(self, task):
        return [a for a in self.result["attempts"] if a["task_id"] == task]

    def test_all_offers_count_once_including_rejected_and_disputed(self):
        summary = self.result["summary"]
        self.assertEqual(len(self.rows), 12)
        self.assertEqual(summary["on_time_per_offered"], 3 / 12)
        self.assertEqual(summary["on_time_per_admitted"], 3 / 11)
        self.assertEqual(summary["outcomes"], {
            "on_time": 4, "late": 1, "unknown": 1, "canceled": 2, "missed": 4})
        self.assertEqual(summary["misses"], 5)
        self.assertEqual(summary["stored"], 7)
        self.assertEqual(summary["missing_original_acks"], 2)
        self.assertEqual(self.rows["disputed"]["authority"], "disputed")
        self.assertEqual(self.rows["disputed"]["outcome"], "on_time")
        self.assertFalse(self.rows["rejected"]["admitted"])
        self.assertEqual(self.rows["rejected"]["rejection"], "scripted_capacity")
        self.assertFalse(self.attempts("rejected"))
        self.assertEqual(self.result["by_generation"]["B1"]["misses"], 2)

    def test_deadline_ties_and_revocation_order(self):
        for name, tick, expected in (("before", 9, "canceled"), ("tie", 10, "canceled"),
                                     ("after", 11, "missed")):
            row = self.rows[name]
            self.assertEqual((row["deadline"], row["required_revoked_at"]), (10, tick))
            self.assertEqual(row["outcome"], expected)
            self.assertIsNone(row["sequence"])
        late = self.rows["late"]
        self.assertEqual((late["original_call_at"], late["required_revoked_at"],
                          late["deadline"], late["original_ack_at"]), (13, 14, 16, 17))
        self.assertEqual(late["outcome"], "late")

    def test_tainted_capture_and_clean_repair_are_distinct(self):
        held, = self.attempts("collateral")
        mixed, repair = self.attempts("repaired")
        preserved, = self.attempts("preserved")
        self.assertEqual(held["origins"], ["A1", "B1"])
        self.assertEqual(mixed["origins"], held["origins"])
        self.assertEqual(mixed["reason"], "source_revoked")
        self.assertEqual(held["reason"], "source_revoked")
        self.assertEqual(self.rows["collateral"]["outcome"], "missed")
        self.assertIsNone(self.rows["collateral"]["required_revoked_at"])
        self.assertNotEqual(repair["artifact_id"], mixed["artifact_id"])
        for release in (preserved, repair):
            self.assertEqual(release["origins"], ["B1"])
            self.assertEqual(release["reply_at"], 10)
            self.assertEqual(release["reason"], "committed")

    def test_exact_retries_never_replace_original_evidence(self):
        for name, outcome, original, retried in (("exact", "on_time", 16, 19),
                                                 ("lost", "unknown", None, 14),
                                                 ("overdue", "missed", None, 19)):
            first, second = self.attempts(name)
            self.assertEqual(first["reason"], "committed")
            self.assertEqual(second["reason"], "already_committed")
            self.assertEqual(first["sequence"], second["sequence"])
            self.assertEqual(second["reply_at"], retried)
            self.assertEqual(self.rows[name]["original_ack_at"], original)
            self.assertEqual(self.rows[name]["outcome"], outcome)
        with closing(sqlite3.connect(self.ledger)) as db:
            self.assertEqual(db.execute("SELECT sum(releases_used) FROM jobs").fetchone(), (7,))
            self.assertEqual(db.execute("SELECT count(*) FROM effects").fetchone(), (7,))

    def test_trace_changes_cannot_hide_a_rejection_or_relabel_a_retry(self):
        for change in ("drop_offer", "generation", "omit_step", "admission", "revoke_tick",
                       "event_count", "elapsed", "retained", "binding", "retry_sequence", "retry_label",
                       "invent_reply"):
            with self.subTest(change=change):
                trace = deepcopy(self.trace)
                steps = trace["steps"]

                def find(op, target):
                    return next(s for s in steps if s["op"] == op and s["target"] == target)

                if change == "drop_offer":
                    trace["offers"].pop(4)
                elif change == "generation":
                    trace["offers"][0]["source"] = "A1"
                elif change == "omit_step":
                    steps.pop()
                elif change == "admission":
                    find("reject", "rejected")["op"] = "admit"
                elif change == "revoke_tick":
                    find("revoke", "A3")["tick"] = 10
                elif change == "event_count":
                    find("revoke", "A3")["sequence_after"] -= 1
                elif change == "elapsed":
                    steps[-1]["end_ns"] = -1
                elif change == "retained":
                    find("repair", "repaired")["retained_payload_bytes"] *= 2
                elif change == "binding":
                    find("call", "collateral")["artifact_id"] = "capture-before"
                elif change == "retry_sequence":
                    find("reply", "lost")["decision"]["sequence"] += 1
                elif change == "retry_label":
                    find("reply", "lost")["decision"]["replayed"] = False
                elif change == "invent_reply":
                    find("drop", "lost")["decision"] = find("reply", "lost")["decision"]
                with self.assertRaises(AuditError):
                    reconcile(self.ledger, OFFERS, SCHEDULE, trace, 16)

    def test_invalid_store_does_not_receive_a_score(self):
        copy = self.path / "inconsistent.sqlite"
        shutil.copyfile(self.ledger, copy)
        with closing(sqlite3.connect(copy)) as db, db:
            db.execute("DELETE FROM effects WHERE effect_id='lost'")
        with self.assertRaisesRegex(AuditError, "history mismatch"):
            reconcile(copy, OFFERS, SCHEDULE, self.trace, 16)
