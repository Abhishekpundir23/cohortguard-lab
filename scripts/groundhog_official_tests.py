"""Run unmodified Groundhog functional cases, checking real exit status.

The upstream test.sh reports text and always returns zero. This adapter records
each exit status and verifies restore counters instead. Output is drained but
bounded on disk. The source itself is not patched or vendored here.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import selectors
import signal
import subprocess
import time

CASES = (
    "hello-world", "hello-world-multithreaded", "simple-operations",
    "memtest-stack", "memtest-malloc", "memtest-free", "memtest-mmap-none",
    "memtest-removed", "memtest-madvise", "memtest-diff",
    "memtest-multithreaded-malloc",
)
ERROR = re.compile(rb"\berror\b|\bfailure\b|failed|aborted|segmentation fault", re.I)


def capture(command, cwd, log_path, timeout=90):
    started = time.monotonic()
    process = subprocess.Popen(command, cwd=cwd, stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               start_new_session=True)
    selector = selectors.DefaultSelector()
    selector.register(process.stdout, selectors.EVENT_READ)
    first = bytearray()
    tail = b""
    carry = b""
    digest = hashlib.sha256()
    total = 0
    error_found = False
    timeout_hit = False
    try:
        while selector.get_map():
            if time.monotonic() - started > timeout:
                timeout_hit = True
                os.killpg(process.pid, signal.SIGKILL)
                break
            for key, _ in selector.select(timeout=0.2):
                block = os.read(key.fd, 65536)
                if not block:
                    selector.unregister(key.fd)
                    continue
                digest.update(block)
                total += len(block)
                first.extend(block[:max(0, 1048576 - len(first))])
                tail = (tail + block)[-65536:]
                error_found |= bool(ERROR.search(carry + block))
                carry = block[-64:]
        returncode = process.wait(timeout=5)
    finally:
        selector.close()
        process.stdout.close()
        # Also remove any descendants if an upstream case terminated abnormally.
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait(timeout=5)
    data = bytes(first)
    if total > len(first):
        data += b"\n[log truncated; final 64 KiB follows]\n" + tail
    log_path.write_bytes(data)
    return {
        "command": command, "exit_code": returncode, "timeout": timeout_hit,
        "error_text_detected": error_found, "duration_seconds": time.monotonic() - started,
        "stdout_bytes": total, "stdout_sha256": digest.hexdigest(),
        "log_truncated": total > len(first),
    }, data


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--upstream", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    upstream, output = args.upstream.resolve(), args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    results = []
    result, data = capture(["tests/bin/test_sd_stability"], upstream,
                           output / "soft-dirty.log")
    result["name"] = "soft-dirty-stability"
    result["passed"] = result["exit_code"] == 0 and b"Success" in data and not result["error_text_detected"]
    results.append(result)
    for name, executable in [*( (x, [f"tests/bin/{x}"]) for x in CASES),
                              ("simple-operations.py", ["python3", "tests/simple-operations.py"])]:
        stats_dir = output / name / "stats"
        stats_dir.mkdir(parents=True, exist_ok=True)
        command = ["build/groundhog-launcher", "5", str(stats_dir), *executable]
        result, data = capture(command, upstream, output / name / "stdout.log")
        result["name"] = name
        restore_counts = []
        stats_error = None
        try:
            for path in stats_dir.glob("*.json"):
                document = json.loads(path.read_text())
                for stat in document.get("xstats", []):
                    if stat.get("name") == "Time for restoring a process (ns)":
                        restore_counts.append(stat.get("count"))
        except (ValueError, OSError) as exc:
            stats_error = str(exc)
        result["restore_counts"] = restore_counts
        result["stats_error"] = stats_error
        result["passed"] = (result["exit_code"] == 0 and not result["timeout"]
                            and not result["error_text_detected"] and restore_counts == [4]
                            and (name != "hello-world" or data.count(b"0: Hello Wordl!") == 5))
        results.append(result)
        print(f"{name}: {'PASS' if result['passed'] else 'FAIL'}", flush=True)
    document = {"tests": results, "passed": sum(x["passed"] for x in results),
                "total": len(results), "upstream_unmodified": True}
    (output / "results.json").write_text(json.dumps(document, indent=2) + "\n")
    return 0 if all(x["passed"] for x in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
