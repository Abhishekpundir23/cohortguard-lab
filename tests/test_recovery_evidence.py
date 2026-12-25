import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from cohortguard import recovery_bench
from cohortguard.recovery import Task


class RecoveryEvidenceTests(unittest.TestCase):
    def test_backend_crash_preserves_case_and_fails_run(self):
        calibration = {"task_median_ms": {"1": 1}, "reset_median_ms": 1}
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "evidence"
            with patch.object(recovery_bench, "calibrate", return_value=calibration), \
                    patch.object(recovery_bench, "queues", return_value={"fixture": [Task("t", "A", 1)]}), \
                    patch.object(recovery_bench, "event_sets", return_value={"unchanged": []}), \
                    patch.object(recovery_bench, "run_case", side_effect=RuntimeError("synthetic reset crash")), \
                    contextlib.redirect_stdout(io.StringIO()):
                status = recovery_bench.main(["--output", str(output), "--engines", "fork",
                                             "--trials", "1", "--case-filter", "minimax"])
            result = json.loads((output / "results.json").read_text())
            journal = [json.loads(line) for line in (output / "cases.jsonl").read_text().splitlines()]
            self.assertEqual(status, 1)
            self.assertEqual(result["cases"], [])
            self.assertEqual(len(result["failures"]), 1)
            self.assertIn("synthetic reset crash", result["failures"][0]["error"])
            self.assertEqual([row["status"] for row in journal], ["started", "failed"])
            self.assertTrue((output / "results.partial.json").exists())

    def test_unavailable_groundhog_is_not_substituted(self):
        with tempfile.TemporaryDirectory() as directory, contextlib.redirect_stdout(io.StringIO()):
            output = Path(directory) / "evidence"
            status = recovery_bench.main(["--output", str(output), "--engines", "groundhog"])
            result = json.loads((output / "results.json").read_text())
        self.assertEqual(status, 2)
        self.assertEqual(result["cases"], [])
        self.assertIn("groundhog", result["unavailable"])


if __name__ == "__main__":
    unittest.main()
