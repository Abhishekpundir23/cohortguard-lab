"""No real containers or matrix workload are run in these coordinator tests."""

from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from cohortguard.baseline_cases import CHECKS, frozen_matrix, resolve
from cohortguard.temporal_audit import AuditError
from scripts import baseline_batch as runner


class BatchTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        self.name = CHECKS[0]
        self.host = dict(case=self.name, image=runner.IMAGE, container_id="1" * 64, watchdog_s=60,
                         status="ok", stage="exited", exit_code=0, cleanup_ok=True,
                         timed_out=False, oom_killed=False)

    def test_every_case_matches_archived_plan(self):
        archive_cases = frozen_matrix()  # checks the original archive entry digest
        # The minimal test container mounts only code. A checkout also has the ZIP.
        path = runner.ROOT / "evidence/wall-clock/control.zip"
        if path.exists():
            with zipfile.ZipFile(path) as archive:
                self.assertEqual(archive_cases, json.loads(archive.read("run-001/matrix.json")))
            self.assertEqual(runner.manifest("matrix")["cases"], archive_cases)
        self.assertEqual(len(archive_cases), 108)
        for index, expected in enumerate(archive_cases):
            self.assertEqual(resolve(f"matrix-{index:03}").manifest(), expected)
        self.assertTrue(all(resolve(n).manifest() not in archive_cases for n in CHECKS))

    def test_failed_cases_keep_every_offer_and_zero_credit(self):
        for name, status, exit_code, stop in ((self.name, "timeout", None, False),
                                               ("matrix-107", "failed", 137, False),
                                               ("matrix-000", "failed", 2, True)):
            host = dict(self.host, case=name, status=status, exit_code=exit_code)
            (self.path / "host.json").write_text(json.dumps(host))
            row = runner.assess(self.path, name, set())
            self.assertEqual(row["offered"], 5 if name == self.name else 8)
            self.assertEqual(len(row["unscored"]), row["offered"])
            self.assertEqual(row["credited"], 0)
            self.assertEqual(row["stop"], stop)

    def test_corrupt_partial_ledger_stops_even_after_timeout(self):
        (self.path / "data").mkdir()
        (self.path / "data/ledger.sqlite").write_bytes(b"interrupted")
        (self.path / "host.json").write_text(json.dumps(dict(self.host, status="timeout")))
        self.assertTrue(runner.assess(self.path, self.name, set())["stop"])

    def test_wrong_container_or_inconsistent_success_cannot_count(self):
        for bad in (dict(container_id="abcd"), dict(oom_killed=True), dict(cleanup_ok=False),
                    dict(exit_code=1), dict(image="other")):
            (self.path / "host.json").write_text(json.dumps(dict(self.host, **bad)))
            self.assertTrue(runner.assess(self.path, self.name, set())["stop"])
        (self.path / "host.json").write_text(json.dumps(self.host))
        self.assertTrue(runner.assess(self.path, self.name, {"1" * 64})["stop"])

    def test_audit_failure_stops_before_second_case_and_preserves_evidence(self):
        out = self.path / "checks"

        def fail(path, name):
            self.assertTrue((out / "manifest.json").is_file())
            path.mkdir()
            (path / "host.json").write_text(json.dumps(self.host))

        with patch.object(runner, "run_container", side_effect=fail) as launch, \
                patch.object(runner, "verify", side_effect=AuditError("bad history")):
            result = runner.batch(out, "checks")
            self.assertFalse(result["complete"])
            self.assertEqual(result["failed"], 1)
            self.assertEqual(launch.call_count, 1)
            self.assertEqual(runner.batch(out), result)
            with self.assertRaises(FileExistsError):
                runner.batch(out, "checks")
            altered = deepcopy(result)
            altered["cases"][0]["credited"] = 2
            (out / "summary.json").write_text(json.dumps(altered))
            with self.assertRaisesRegex(AuditError, "different batch"):
                runner.batch(out)
