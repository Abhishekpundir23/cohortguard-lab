"""Bounded local Linux benchmark adapter. This is not the security sandbox."""
import json
import os
from pathlib import Path
import selectors
import signal
import subprocess
import sys
import time


class ProcessRunner:
    def __init__(self, mode, stats_dir, launcher=None, library=None, *, state_kib=None):
        if sys.platform != "linux":
            raise RuntimeError("The process-reset benchmark requires Linux")
        self.mode = mode
        if state_kib is not None and (type(state_kib) is not int or not 0 <= state_kib <= 8192):
            raise ValueError("state_kib must be None or an integer in 0..8192")
        self.state_kib = state_kib
        self.stats_dir = Path(stats_dir).resolve()
        self.stats_dir.mkdir(parents=True, exist_ok=True)
        script = str(Path(__file__).with_name("replay_worker.py").resolve())
        # Upstream uses argv[3] in its statistics filename, so avoid slashes.
        executable = Path(sys.executable).name if mode == "groundhog" else sys.executable
        command = [executable, "-I", "-u", script, mode]
        if mode == "groundhog":
            if not launcher or not library:
                raise ValueError("real Groundhog launcher and library are required")
            command += [str(Path(library).resolve())]
            command = [str(Path(launcher).resolve()), "10000", str(self.stats_dir)] + command
        elif mode not in {"fork", "exec"}:
            raise ValueError("unknown reset implementation")
        if state_kib is not None:
            command += ["--report-state-kib", str(state_kib)]
        self.command = command
        self._log = open(self.stats_dir / "process.log", "ab")
        self._buffer = b""
        self.resets = 0
        self.reset_ms = []
        self.compute_cpu_ms = 0
        self.worker_peak_rss_kib = 0
        self.retained_payload_peak_bytes = 0
        self.materialization_cpu_ms = 0
        self.materialization_wall_ms = 0
        self.materializations = 0
        self._closed = False
        self.process = None
        started = time.perf_counter()
        try:
            self._start()
        except BaseException:
            self.close()
            raise
        self.startup_ms = (time.perf_counter() - started) * 1000

    def _start(self):
        self._buffer = b""
        self.process = subprocess.Popen(self.command, stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=self._log,
                                        bufsize=0, start_new_session=True)
        ready = self._read()
        if ready.get("event") != "ready" or ready.get("retained") != []:
            raise RuntimeError("reset did not expose an empty fixture state")

    def _read(self, timeout=15):
        deadline = time.monotonic() + timeout
        with selectors.DefaultSelector() as selector:
            selector.register(self.process.stdout, selectors.EVENT_READ)
            while time.monotonic() < deadline:
                if b"\n" in self._buffer:
                    line, self._buffer = self._buffer.split(b"\n", 1)
                    try:
                        value = json.loads(line)
                    except (ValueError, UnicodeDecodeError):
                        self._log.write(line + b"\n")
                        continue
                    if isinstance(value, dict) and "event" in value:
                        return value
                    self._log.write(line + b"\n")
                    continue
                if not selector.select(max(0, deadline - time.monotonic())):
                    break
                chunk = os.read(self.process.stdout.fileno(), 65536)
                if not chunk:
                    raise RuntimeError("reset process exited before completing the protocol")
                self._buffer += chunk
                if len(self._buffer) > 131072:
                    raise ValueError("oversized benchmark response")
        raise TimeoutError("reset process deadline exceeded")

    def _send(self, message):
        encoded = json.dumps(message, separators=(",", ":")).encode() + b"\n"
        if len(encoded) > 4096:
            raise ValueError("benchmark requests are bounded")
        # Small synchronous requests to an honest benchmark fixture, not a
        # hostile-worker transport. SandboxWorker has adversarial write limits.
        self.process.stdin.write(encoded)
        self.process.stdin.flush()

    def task(self, task):
        started = time.perf_counter()
        self._send({"operation": "task", "task_id": task.task_id,
                    "source": task.source, "marker": "SYNTHETIC_" + task.source,
                    "work": task.work})
        result = self._read()
        if result.get("event") != "result" or result.get("task_id") != task.task_id:
            raise RuntimeError("unexpected fixture response")
        result["wall_ms"] = (time.perf_counter() - started) * 1000
        self.compute_cpu_ms += result["cpu_ms"]
        self.worker_peak_rss_kib = max(self.worker_peak_rss_kib,
                                       result["worker_peak_rss_kib"])
        self.retained_payload_peak_bytes = max(self.retained_payload_peak_bytes,
                                               result.get("retained_payload_bytes", 0))
        self.materialization_cpu_ms += result.get("materialization_cpu_ms", 0)
        self.materialization_wall_ms += result.get("materialization_wall_ms", 0)
        self.materializations += int(result.get("source_materialized", False))
        return result

    def reset(self):
        started = time.perf_counter()
        if self.mode == "exec":
            self._kill()
            self._start()
        else:
            self._send({"operation": "reset"})
            ready = self._read()
            if ready.get("event") != "ready" or ready.get("retained") != []:
                raise RuntimeError("reset left synthetic state behind")
        elapsed = (time.perf_counter() - started) * 1000
        self.resets += 1
        self.reset_ms.append(elapsed)
        return elapsed

    def _kill(self):
        if self.process is None:
            return
        # Let the fork template reap its final child. Killing parent and child
        # together can accumulate orphan zombies under a minimal container PID1.
        if self.mode in {"fork", "exec"} and self.process.poll() is None:
            try:
                self._send({"operation": "stop"})
                self.process.wait(timeout=1)
            except (OSError, subprocess.TimeoutExpired):
                pass
        try:
            os.killpg(self.process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        self.process.wait(timeout=5)
        self.process.stdin.close()
        self.process.stdout.close()
        self.process = None

    def close(self):
        if self._closed:
            return
        self._closed = True
        self._kill()
        self._log.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
