"""Loopback-only, authenticated research control plane for report workers.

The local operator is trusted. This API is a lab ingress, not tenant auth.
Only disposable synthetic records should be supplied.
"""

from __future__ import annotations

import json
import os
import secrets
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .core import ReleaseController
from .sandbox import DEFAULT_IMAGE, MAX_MESSAGE, SandboxWorker


def read_effects(database: str | Path) -> list[dict]:
    """Independent sink observation; no controller decision log is consulted."""
    with sqlite3.connect(Path(database).resolve().as_uri() + "?mode=ro", uri=True) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT effect_id,job_id,destination,worker_id,epoch,payload FROM effects ORDER BY rowid").fetchall()
    return [{**dict(row), "payload": bytes(row["payload"]).decode("utf-8")}
            for row in rows]


class ReportLab:
    def __init__(self, database, mode="cohort", image=DEFAULT_IMAGE):
        self.database = str(database)
        self.controller = ReleaseController(self.database, mode=mode)
        self.mode = mode
        self.image = image
        self._inputs = {}
        self._workers = {}
        self._lock = threading.RLock()

    def register(self, spec: dict) -> dict:
        records = spec["records"]
        if not isinstance(records, list) or len(records) > 100:
            raise ValueError("records must be a list with at most 100 synthetic records")
        encoded = json.dumps(records, allow_nan=False, separators=(",", ":"))
        if len(encoded.encode()) > 16000:
            raise ValueError("synthetic input exceeds the lab size limit")
        with self._lock:
            self.controller.register_job(
                spec["job_id"], spec["tenant"], spec["destination"],
                byte_budget=spec.get("byte_budget", 100000),
                max_releases=spec.get("max_releases", 10),
                expires_at=spec.get("expires_at"),
            )
            self._inputs[spec["job_id"]] = json.loads(encoded)
        return {"registered": spec["job_id"]}

    def start(self, worker_id: str) -> dict:
        with self._lock:
            if worker_id in self._workers:
                raise ValueError("retire the existing worker before reusing its name")
            # Validate and invalidate any old authority before starting a process.
            epoch = self.controller.start_worker(worker_id)
            try:
                worker = SandboxWorker(self.image)
            except BaseException:
                self.controller.retire_worker(worker_id, epoch)
                raise
            self._workers[worker_id] = (epoch, worker)
            return {"worker_id": worker_id, "epoch": epoch, "topology": worker.topology}

    def load(self, worker_id: str, job_id: str) -> dict:
        with self._lock:
            epoch, worker = self._workers[worker_id]
            records = self._inputs[job_id]
            decision = self.controller.observe_read(worker_id, epoch, job_id)
            if not decision["allowed"]:
                return decision
            try:
                response = worker.call({"operation": "load", "job_id": job_id, "records": records})
                if response != {"loaded": job_id}:
                    raise RuntimeError("worker did not acknowledge the input")
            except BaseException:
                self.controller.mark_unknown(worker_id, epoch)
                raise
            return {"allowed": True, "loaded": job_id}

    def render(self, worker_id: str, job_id: str, destination: str, effect_id: str,
               source_job: str | None = None) -> dict:
        with self._lock:
            epoch, worker = self._workers[worker_id]
            request = {"operation": "render", "job_id": job_id, "destination": destination}
            if source_job is not None:
                request["source_job"] = source_job
            response = worker.call(request)
            if "error" in response:
                return {"allowed": False, "reason": response["error"], "effect_id": effect_id}
            if set(response) != {"job_id", "destination", "payload"} or not isinstance(response["payload"], str):
                self.controller.mark_unknown(worker_id, epoch)
                raise ValueError("invalid worker output")
            return self.controller.release(
                worker_id, epoch, response["job_id"], response["destination"],
                response["payload"].encode("utf-8"), effect_id,
            )

    def revoke(self, job_id: str) -> dict:
        # Do not queue revocation behind Docker startup or a stalled worker.
        # It fences new effects at the DB commit, not already delivered inputs.
        return self.controller.revoke_job(job_id)

    def mark_unknown(self, worker_id: str) -> dict:
        with self._lock:
            epoch, _ = self._workers[worker_id]
            return self.controller.mark_unknown(worker_id, epoch)

    def probe(self, worker_id: str) -> dict:
        with self._lock:
            _, worker = self._workers[worker_id]
            return {"probes": worker.call({"operation": "probe"}), "topology": worker.topology}

    def retire(self, worker_id: str) -> dict:
        with self._lock:
            epoch, worker = self._workers[worker_id]
            result = self.controller.retire_worker(worker_id, epoch)
            worker.close()
            del self._workers[worker_id]
            return result

    def close(self):
        with self._lock:
            errors = []
            for worker_id in list(self._workers):
                try:
                    self.retire(worker_id)
                except Exception as exc:
                    errors.append(str(exc))
            if errors:
                raise RuntimeError("worker cleanup failed: " + "; ".join(errors))


def create_http_server(lab: ReportLab, token: str, port: int = 0) -> ThreadingHTTPServer:
    if not isinstance(token, str) or len(token) < 32:
        raise ValueError("control-plane token must be at least 32 characters")

    class BoundedHTTPServer(ThreadingHTTPServer):
        daemon_threads = True
        request_queue_size = 16
        socket_timeout = 5

        def __init__(self, *args, **kwargs):
            self._slots = threading.BoundedSemaphore(16)
            super().__init__(*args, **kwargs)

        def get_request(self):
            connection, address = super().get_request()
            connection.settimeout(self.socket_timeout)
            return connection, address

        def process_request(self, request, client_address):
            if not self._slots.acquire(blocking=False):
                self.shutdown_request(request)
                return
            try:
                super().process_request(request, client_address)
            except BaseException:
                self._slots.release()
                raise

        def process_request_thread(self, request, client_address):
            try:
                super().process_request_thread(request, client_address)
            finally:
                self._slots.release()

    class Handler(BaseHTTPRequestHandler):
        server_version = "CohortGuardLab/0.1"

        def log_message(self, *_):
            pass  # Avoid retaining synthetic input or authentication headers.

        def reply(self, status: int, result: dict):
            data = json.dumps(result, allow_nan=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def authorized(self):
            candidate = self.headers.get("Authorization", "")
            return secrets.compare_digest(candidate.encode(), ("Bearer " + token).encode())

        def do_GET(self):
            if self.path == "/health":
                self.reply(200, {"status": "research_lab", "mode": lab.mode})
            elif not self.authorized():
                self.reply(401, {"error": "unauthorized"})
            elif self.path == "/reports":
                self.reply(200, {"effects": read_effects(lab.database)})
            else:
                self.reply(404, {"error": "not_found"})

        def do_POST(self):
            if not self.authorized():
                self.reply(401, {"error": "unauthorized"})
                return
            try:
                self.connection.settimeout(5)
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= MAX_MESSAGE:
                    self.reply(413, {"error": "bounded_content_length_required"})
                    return
                raw = self.rfile.read(length)
                if len(raw) != length:
                    raise ValueError("incomplete body")
                spec = json.loads(raw)
                if not isinstance(spec, dict):
                    raise ValueError("body must be an object")
                if self.path == "/jobs":
                    result = lab.register(spec)
                elif self.path == "/workers":
                    result = lab.start(spec["worker_id"])
                elif self.path == "/load":
                    result = lab.load(spec["worker_id"], spec["job_id"])
                elif self.path == "/render":
                    result = lab.render(spec["worker_id"], spec["job_id"], spec["destination"],
                                        spec["effect_id"], spec.get("source_job"))
                elif self.path == "/revoke":
                    result = lab.revoke(spec["job_id"])
                elif self.path == "/unknown":
                    result = lab.mark_unknown(spec["worker_id"])
                elif self.path == "/probe":
                    result = lab.probe(spec["worker_id"])
                elif self.path == "/retire":
                    result = lab.retire(spec["worker_id"])
                else:
                    self.reply(404, {"error": "not_found"})
                    return
                self.reply(200, result)
            except (ValueError, TypeError, KeyError) as exc:
                self.reply(400, {"error": type(exc).__name__, "detail": str(exc)[:200]})
            except Exception as exc:
                self.reply(503, {"error": type(exc).__name__})

    server = BoundedHTTPServer(("127.0.0.1", port), Handler)
    return server


def serve(database: str, token_file: str, port: int, image: str):
    token = secrets.token_urlsafe(32)
    path = Path(token_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Never overwrite an existing credential or write through a symlink.
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        stream.write(token + "\n")
    lab = ReportLab(database, image=image)
    server = create_http_server(lab, token, port)
    print(json.dumps({"url": f"http://127.0.0.1:{server.server_port}",
                      "token_file": str(path.resolve()), "status": "synthetic research lab"}), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        lab.close()
