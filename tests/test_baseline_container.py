"""External watchdog checks with a simulated Docker client. No daemon needed."""

import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts import baseline_container as host


CID = "f" * 64


class ContainerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.output = Path(temp.name) / "run"
        self.client = self.enterContext(patch.object(host.subprocess, "run"))

    def run_case(self, *responses, case="check-fork-reactive"):
        replies = iter(responses)

        def invoke(command, **options):
            self.assertEqual(command[:2], ["docker", "container"])
            self.assertTrue(options["check"])
            self.assertGreater(options["timeout"], 0)
            self.assertLessEqual(options["timeout"], 60)
            reply = next(replies)
            if isinstance(reply, Exception):
                raise reply
            return subprocess.CompletedProcess(command, 0, stdout=reply + "\n")

        self.client.side_effect = invoke
        result = host.run_container(self.output, case)
        self.assertEqual(result, json.loads((self.output / "host.json").read_text()))
        for file in ("docker.log", "stdout.log", "stderr.log"):
            self.assertTrue((self.output / file).is_file())
        return result

    def commands(self):
        return [call.args[0][2:] for call in self.client.call_args_list]

    def test_pinned_limits_case_and_successful_cleanup(self):
        result = self.run_case(CID, CID, "0", "0 false", CID, case="matrix-107")
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["exit_code"], 0)
        self.assertTrue(result["cleanup_ok"])
        self.assertFalse(result["timed_out"] or result["oom_killed"])
        create, start, wait, inspect, remove = self.commands()
        self.assertEqual(create[0], "create")
        for flag in ("--init", "--read-only", "--pull=never"):
            self.assertIn(flag, create)
        for flag, expected in (("--cpus", "1"), ("--memory", "256m"), ("--pids-limit", "64"),
                               ("--network", "none"), ("--log-driver", "none"), ("--cap-drop", "ALL"),
                               ("--security-opt", "no-new-privileges=true"), ("--name", result["name"])):
            self.assertEqual(create[create.index(flag) + 1], expected)
        self.assertEqual(create[create.index("--workdir") + 2], host.IMAGE)
        self.assertIn("cohortguard.run=" + result["name"], create)
        self.assertIn(f"type=bind,src={self.output},dst=/out", create)
        self.assertEqual(create[-1], "matrix-107")
        self.assertIn('cohortguard.baseline_runner --case "$1"', create[-3])
        self.assertIn("--output /out/data", create[-3])
        self.assertEqual(start, ["start", CID])
        self.assertEqual(wait, ["wait", CID])
        self.assertEqual(inspect[-1], CID)
        self.assertEqual(remove, ["rm", "--force", CID])

    def test_watchdog_excludes_setup_and_removes_timed_out_case(self):
        # Slow setup must not use up the case watchdog. Recording the start does.
        with patch.object(host.time, "monotonic_ns", side_effect=(0, 12_000_000_000, 13_000_000_000)):
            result = self.run_case(CID, CID, subprocess.TimeoutExpired("wait", 59), CID)
        self.assertEqual(self.client.call_args_list[2].kwargs["timeout"], 59)
        self.assertTrue(result["timed_out"] and result["cleanup_ok"])
        self.assertEqual((result["status"], result["stage"]), ("timeout", "wait"))
        self.assertIsNone(result["exit_code"])
        self.assertEqual(self.commands()[-1], ["rm", "--force", CID])

    def test_nonzero_exit_and_oom_are_failed_cases(self):
        result = self.run_case(CID, CID, "137", "137 true", CID)
        self.assertEqual((result["status"], result["exit_code"]), ("failed", 137))
        self.assertTrue(result["oom_killed"] and result["cleanup_ok"])

    def test_bad_exit_and_oom_evidence_never_passes(self):
        result = self.run_case(CID, CID, "0", "1 false", CID)
        self.assertEqual(result["status"], "error")
        self.assertTrue(result["cleanup_ok"])

    def test_start_timeout_also_cleans_up(self):
        result = self.run_case(CID, subprocess.TimeoutExpired("start", 20), CID)
        self.assertEqual((result["status"], result["stage"]), ("timeout", "start"))
        self.assertEqual(self.commands()[-1], ["rm", "--force", CID])

    def test_setup_timeout_does_not_remove_container_with_wrong_label(self):
        result = self.run_case(subprocess.TimeoutExpired("create", 30), CID + " unrelated")
        self.assertEqual(result["status"], "timeout")
        self.assertFalse(result["cleanup_ok"])
        self.assertEqual([args[0] for args in self.commands()], ["create", "inspect"])

    def test_recover_ownership_after_timed_out_create(self):
        with patch.object(host.uuid, "uuid4") as uid:
            uid.return_value.hex = "d" * 32
            label = "cohortguard-" + "d" * 32
            result = self.run_case(subprocess.TimeoutExpired("create", 30), CID + " " + label, CID)
        self.assertEqual(result["status"], "timeout")
        self.assertTrue(result["cleanup_ok"])
        self.assertEqual(self.commands()[-1], ["rm", "--force", CID])

    def test_cleanup_failure_cannot_claim_success(self):
        result = self.run_case(CID, CID, "0", "0 false", subprocess.CalledProcessError(1, "rm"))
        self.assertEqual(result["status"], "error")
        self.assertFalse(result["cleanup_ok"])

    def test_fresh_output_and_fixed_case_required(self):
        for invalid in ("matrix-108", "matrix-0", "--case", "check-fork-unknown", "check-exec-edf\n"):
            with self.assertRaises(ValueError):
                host.run_container(self.output, invalid)
        self.output.mkdir()
        prior = self.output / "stdout.log"
        prior.write_text("previous")
        with self.assertRaises(FileExistsError):
            host.run_container(self.output, "matrix-000")
        self.assertEqual(prior.read_text(), "previous")
        self.client.assert_not_called()
