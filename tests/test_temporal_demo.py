"""Check evidence of interrupted releases and exact retries in the Linux driver."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

from cohortguard.temporal import TemporalController
from cohortguard.temporal_audit import audit
from cohortguard.temporal_demo import run_trace


@unittest.skipUnless(sys.platform == "linux", "report worker needs Linux")
class TemporalDemoTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "trace"

    def journal(self):
        return [json.loads(line) for line in (self.path / "attempts.jsonl").read_text().splitlines()]

    def test_early_release_and_later_dispute_require_different_audit_outcomes(self):
        with patch("cohortguard.temporal_demo.STATE_KIB", 32):
            result = run_trace(self.path, "fork")
        self.assertEqual(result["flagged_by_final_revocation_only"], ["early"])
        by_id = {e["effect_id"]: e for e in result["audit"]["effects"]}
        self.assertEqual(by_id["early"]["status"], "authorized")
        self.assertEqual(by_id["uncertain"]["status"], "disputed")
        self.assertEqual(by_id["independent"]["artifact_id"], "initial-independent")
        self.assertEqual(by_id["mixed"]["artifact_id"], "repair-mixed")
        self.assertEqual(by_id["held"]["artifact_id"], "repair-held")
        journal = self.journal()
        self.assertEqual(len(journal), 2 * len(result["attempts"]))
        for start, end in zip(journal[::2], journal[1::2]):
            self.assertEqual((start["phase"], end["phase"]), ("started", "returned"))
            self.assertEqual(start["attempt"], end["attempt"])
            if end["allowed"]:
                original = result["original_commits"][end["effect_id"]]
                self.assertEqual(original["sequence"], end["sequence"])
                if end["replayed"]:
                    self.assertLessEqual(original["ack_ns"], end["before_ns"])
                else:
                    self.assertEqual(original["ack_ns"], end["returned_ns"])

    def test_missing_acknowledgment_does_not_erase_the_committed_effect(self):
        real_commit = TemporalController.commit_artifact

        def lost_return(controller, artifact, destination, effect):
            real_commit(controller, artifact, destination, effect)
            raise TimeoutError("injected lost acknowledgment")

        with patch("cohortguard.temporal_demo.STATE_KIB", 32), \
                patch.object(TemporalController, "commit_artifact", lost_return):
            with self.assertRaisesRegex(TimeoutError, "lost acknowledgment"):
                run_trace(self.path, "exec")
        self.assertEqual([row["phase"] for row in self.journal()], ["started"])
        ledger = self.path / "ledger.sqlite"
        original, = audit(ledger)["effects"]
        retry = TemporalController(ledger).commit_artifact("initial-early", "report-store", "early")
        self.assertTrue(retry["replayed"])
        self.assertEqual(retry["sequence"], original["sequence"])
        with closing(sqlite3.connect(ledger)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM effects").fetchone(), (1,))
            self.assertEqual(db.execute("SELECT sum(releases_used) FROM jobs").fetchone(), (1,))
