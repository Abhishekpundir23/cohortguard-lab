import json
from pathlib import Path
import secrets
import socket
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

from cohortguard.server import ReportLab, create_http_server, read_effects


class HTTPControlTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.database = Path(self.directory.name) / "reports.sqlite"
        self.lab = ReportLab(self.database)
        self.token = secrets.token_urlsafe(32)
        self.server = create_http_server(self.lab, self.token)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self.lab.close()
        self.directory.cleanup()

    def request(self, path, data=None, token=None):
        headers = {"Content-Type": "application/json"}
        if token is not None:
            headers["Authorization"] = "Bearer " + token
        body = None if data is None else json.dumps(data).encode()
        request = urllib.request.Request(self.base + path, body, headers)
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as exc:
            return exc.code, json.load(exc)

    def test_loopback_health_and_control_auth(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        self.assertEqual(self.request("/health")[0], 200)
        self.assertEqual(self.request("/reports")[0], 401)
        self.assertEqual(self.request("/jobs", {}, "wrong")[0], 401)
        self.assertEqual(read_effects(self.database), [])

    def test_input_is_immutable_and_copied(self):
        spec = {"job_id": "alpha", "tenant": "alpha", "destination": "alpha-sink", "records": ["x"]}
        self.lab.register(spec)
        spec["records"].append("outside-mutation")
        self.assertEqual(self.lab._inputs["alpha"], ["x"])
        self.assertEqual(self.request("/jobs", spec, self.token)[0], 400)
        self.assertEqual(self.lab._inputs["alpha"], ["x"])

    def test_bad_input_never_creates_report(self):
        bad = {"job_id": "alpha", "tenant": "alpha", "destination": "sink", "records": "not a list"}
        self.assertEqual(self.request("/jobs", bad, self.token)[0], 400)
        self.assertEqual(self.request("/jobs", ["not an object"], self.token)[0], 400)
        self.assertEqual(self.request("/jobs", {"x": "z" * 66000}, self.token)[0], 413)
        self.assertEqual(read_effects(self.database), [])

    def test_actual_report_read_requires_token(self):
        self.lab.controller.register_job("alpha", "alpha", "alpha-sink")
        epoch = self.lab.controller.start_worker("direct-fixture")
        self.lab.controller.observe_read("direct-fixture", epoch, "alpha")
        self.lab.controller.release("direct-fixture", epoch, "alpha", "alpha-sink", b"synthetic", "e1")
        self.assertEqual(self.request("/reports", token="wrong")[0], 401)
        code, body = self.request("/reports", token=self.token)
        self.assertEqual(code, 200)
        self.assertEqual(body["effects"][0]["payload"], "synthetic")

    def test_incomplete_headers_have_a_deadline(self):
        self.server.socket_timeout = 0.15
        with socket.create_connection(self.server.server_address, timeout=2) as connection:
            connection.sendall(b"GET /health HTTP/1.1\r\n")
            self.assertEqual(connection.recv(1), b"")

    def test_revocation_does_not_wait_for_worker_io_lock(self):
        self.lab.controller.register_job("a", "a", "sink")
        entered, release = threading.Event(), threading.Event()
        def holding_worker():
            with self.lab._lock:
                entered.set()
                release.wait(3)
        thread = threading.Thread(target=holding_worker)
        thread.start()
        self.assertTrue(entered.wait(1))
        try:
            start = time.monotonic()
            self.assertTrue(self.lab.revoke("a")["allowed"])
            self.assertLess(time.monotonic() - start, 1)
        finally:
            release.set()
            thread.join(2)


if __name__ == "__main__":
    unittest.main()
