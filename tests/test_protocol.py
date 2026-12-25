import os
import subprocess
import sys
import threading
import time
import unittest
from unittest.mock import Mock, patch

from cohortguard.sandbox import SandboxWorker


class PipeFixture(SandboxWorker):
    """Only tests pipe framing/deadlines; this is not an isolation test."""
    def __init__(self, script):
        self._lock = threading.Lock()
        self._buffer = b""
        self._closed = False
        self.process = subprocess.Popen([sys.executable, "-I", "-u", "-c", script],
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT, bufsize=0)
        os.set_blocking(self.process.stdin.fileno(), False)

    def close(self):
        if self._closed:
            return
        self._closed = True
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait(timeout=5)
        self.process.stdin.close()
        self.process.stdout.close()


class PipeProtocolTests(unittest.TestCase):
    def test_failed_container_cleanup_can_be_retried(self):
        fixture = SandboxWorker.__new__(SandboxWorker)
        fixture._closed = False
        fixture._removed = False
        fixture.name = "synthetic-name"
        fixture.process = Mock()
        fixture.process.poll.return_value = 0
        failed = subprocess.CompletedProcess([], 1, "", "daemon unavailable")
        success = subprocess.CompletedProcess([], 0, "removed", "")
        with patch("cohortguard.sandbox.subprocess.run", side_effect=[failed, success]) as runner:
            with self.assertRaisesRegex(RuntimeError, "removal"):
                fixture.close()
            self.assertFalse(fixture._removed)
            fixture.close()
            self.assertTrue(fixture._removed)
            self.assertEqual(runner.call_count, 2)

    def test_response_flood_is_bounded(self):
        with PipeFixture("import sys,time;sys.stdout.write('x'*70000);sys.stdout.flush();time.sleep(5)") as fixture:
            with self.assertRaisesRegex(ValueError, "bounded protocol"):
                fixture._read(2)

    def test_unterminated_response_cannot_hang_reader(self):
        with PipeFixture("import sys,time;sys.stdout.write('{');sys.stdout.flush();time.sleep(5)") as fixture:
            start = time.monotonic()
            with self.assertRaises(TimeoutError):
                fixture._read(0.2)
            self.assertLess(time.monotonic() - start, 2)

    def test_nonreading_worker_cannot_hang_writer(self):
        with PipeFixture("import time;time.sleep(5)") as fixture:
            start = time.monotonic()
            with self.assertRaises(TimeoutError):
                fixture.call({"value": "x" * 62000}, timeout=0.2)
            self.assertLess(time.monotonic() - start, 2)
            self.assertTrue(fixture._closed)

    def test_nonobject_response_is_rejected(self):
        with PipeFixture("print('[]',flush=True)") as fixture:
            with self.assertRaisesRegex(ValueError, "object"):
                fixture._read(2)


if __name__ == "__main__":
    unittest.main()
