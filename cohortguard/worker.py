"""Synthetic report worker. Treat every byte emitted here as untrusted.

The retain-and-mislabel operation deliberately models a compromised worker using
only synthetic records. It does not exploit another program or contact a target.
"""

import json
import os
import socket
import sys


def emit(value):
    print(json.dumps(value, separators=(",", ":"), allow_nan=False), flush=True)


def main():
    retained = {}
    emit({"ready": True, "pid": os.getpid()})
    while True:
        line = sys.stdin.buffer.readline(65537)
        if not line:
            return
        if len(line) > 65536 or not line.endswith(b"\n"):
            return
        try:
            request = json.loads(line)
            operation = request["operation"]
            if operation == "load":
                retained[request["job_id"]] = request["records"]
                emit({"loaded": request["job_id"]})
            elif operation == "render":
                source = request.get("source_job", request["job_id"])
                if source not in retained:
                    emit({"error": "source_not_loaded"})
                    continue
                payload = json.dumps(
                    {"records": retained[source]}, sort_keys=True, separators=(",", ":")
                )
                emit({"job_id": request["job_id"],
                      "destination": request["destination"], "payload": payload})
            elif operation == "probe":
                checks = {}
                try:
                    with socket.create_connection(("192.0.2.1", 9), timeout=0.3):
                        checks["network"] = "unexpected_connection"
                except OSError as exc:
                    checks["network"] = {"blocked": True, "errno": exc.errno}
                try:
                    with open("/etc/cohortguard-write-probe", "w") as stream:
                        stream.write("synthetic")
                    checks["root_write"] = "unexpected_write"
                except OSError as exc:
                    checks["root_write"] = {"blocked": True, "errno": exc.errno}
                checks["report_store_mounted"] = os.path.exists("/reports/state.db")
                checks["docker_socket_mounted"] = os.path.exists("/var/run/docker.sock")
                checks["uid"] = os.getuid()
                emit(checks)
            else:
                emit({"error": "unknown_operation"})
        except (KeyError, TypeError, ValueError) as exc:
            emit({"error": type(exc).__name__})


if __name__ == "__main__":
    main()
