"""A bounded JSON pipe to a network-isolated Linux Docker worker."""

from __future__ import annotations

import json
import os
from pathlib import Path
import selectors
import subprocess
import threading
import time
import uuid


DEFAULT_IMAGE = "python:3.12.15-slim"
MAX_MESSAGE = 65536


def resolve_image(image: str = DEFAULT_IMAGE) -> str:
    result = subprocess.run(
        ["docker", "image", "inspect", image, "--format", "{{.Id}} {{.Os}} {{.Architecture}}"],
        capture_output=True, text=True, timeout=10, check=True,
    )
    image_id, operating_system, _architecture = result.stdout.strip().split()
    if operating_system != "linux" or not image_id.startswith("sha256:"):
        raise RuntimeError("A locally available Linux image is required")
    return image_id


class SandboxWorker:
    def __init__(self, image: str = DEFAULT_IMAGE):
        self.image = resolve_image(image)
        self.name = "cohortguard-" + uuid.uuid4().hex
        self._lock = threading.Lock()
        self._buffer = b""
        self._closed = False
        self._removed = False
        source = str(Path(__file__).with_name("worker.py").resolve())
        command = [
            "docker", "run", "--rm", "--pull=never", "--name", self.name,
            "--label", "cohortguard.lab=true", "--network", "none", "--read-only",
            "--log-driver", "none",
            "--user", "65534:65534", "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges=true", "--pids-limit", "32",
            "--memory", "96m", "--cpus", "1",
            "--mount", f"type=bind,source={source},target=/worker.py,readonly",
            "-i", self.image, "python", "-I", "-u", "/worker.py",
        ]
        self.process = subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, bufsize=0,
        )
        os.set_blocking(self.process.stdin.fileno(), False)
        try:
            ready = self._read(30)
            if ready.get("ready") is not True:
                raise RuntimeError("Worker did not provide a ready response")
            self.topology = self._inspect()
        except BaseException:
            self.close()
            raise

    def _inspect(self) -> dict:
        template = '{"network":{{json .HostConfig.NetworkMode}},"read_only":{{json .HostConfig.ReadonlyRootfs}},"log_driver":{{json .HostConfig.LogConfig.Type}},"privileged":{{json .HostConfig.Privileged}},"caps":{{json .HostConfig.CapDrop}},"security":{{json .HostConfig.SecurityOpt}},"user":{{json .Config.User}},"mounts":{{json .Mounts}},"image":{{json .Image}},"memory":{{json .HostConfig.Memory}},"pids":{{json .HostConfig.PidsLimit}}}'
        result = subprocess.run(["docker", "inspect", "--format", template, self.name],
                                capture_output=True, text=True, timeout=10, check=True)
        topology = json.loads(result.stdout)
        mounts = topology["mounts"]
        if not (topology["network"] == "none" and topology["read_only"]
                and topology["log_driver"] == "none"
                and not topology["privileged"] and topology["user"] == "65534:65534"
                and "ALL" in topology["caps"]
                and "no-new-privileges=true" in topology["security"]
                and len(mounts) == 1 and mounts[0]["Destination"] == "/worker.py"
                and mounts[0]["RW"] is False):
            raise RuntimeError("Worker isolation configuration differs from the required profile")
        # The evidence needs the boundary, not host filesystem paths.
        topology["mounts"] = [{"destination": m["Destination"], "writable": m["RW"]}
                              for m in mounts]
        return topology

    def _read(self, timeout: float) -> dict:
        deadline = time.monotonic() + timeout
        with selectors.DefaultSelector() as selector:
            selector.register(self.process.stdout, selectors.EVENT_READ)
            while b"\n" not in self._buffer:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not selector.select(remaining):
                    raise TimeoutError("Worker response deadline exceeded")
                chunk = os.read(self.process.stdout.fileno(), 4096)
                if not chunk:
                    raise RuntimeError("Worker exited without a complete response")
                self._buffer += chunk
                if len(self._buffer) > MAX_MESSAGE:
                    raise ValueError("Worker response exceeded the bounded protocol")
        line, self._buffer = self._buffer.split(b"\n", 1)
        value = json.loads(line)
        if not isinstance(value, dict):
            raise ValueError("Worker response must be an object")
        return value

    def call(self, value: dict, timeout: float = 5) -> dict:
        message = json.dumps(value, separators=(",", ":"), allow_nan=False).encode() + b"\n"
        if len(message) > MAX_MESSAGE:
            raise ValueError("Worker request exceeded the bounded protocol")
        with self._lock:
            if self._closed:
                raise RuntimeError("Worker is closed")
            try:
                deadline = time.monotonic() + timeout
                with selectors.DefaultSelector() as selector:
                    selector.register(self.process.stdin, selectors.EVENT_WRITE)
                    offset = 0
                    while offset < len(message):
                        remaining = deadline - time.monotonic()
                        if remaining <= 0 or not selector.select(remaining):
                            raise TimeoutError("Worker stopped reading its bounded input")
                        try:
                            offset += os.write(self.process.stdin.fileno(), message[offset:])
                        except BlockingIOError:
                            continue
                return self._read(max(0, deadline - time.monotonic()))
            except BaseException:
                self.close()
                raise

    def close(self):
        if self._removed:
            return
        self._closed = True
        removal_error = None
        try:
            removed = subprocess.run(["docker", "rm", "--force", self.name],
                                     capture_output=True, text=True, timeout=10, check=False)
            if removed.returncode and "No such container" not in removed.stderr:
                removal_error = RuntimeError("Could not verify removal of the lab container")
            else:
                self._removed = True
        finally:
            if self.process.poll() is None:
                self.process.kill()
            self.process.wait(timeout=5)
            for stream in (self.process.stdin, self.process.stdout):
                if stream:
                    stream.close()
        if removal_error:
            raise removal_error

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
