"""Read-only cgroup v2 counters for one bounded run in a fresh container.

Reads of different files are sequential. CPU totals and peak gauges include
startup through the sample. They cover all tasks in the group, including the
observer. Use a fresh group per run and sample after workers have exited.
"""

from pathlib import Path


_LIMITS = ("cpu.max", "memory.max", "pids.max")
_REQUIRED = {
    "cpu.stat": {"usage_usec", "user_usec", "system_usec"},
    "memory.events": {"low", "high", "max", "oom", "oom_kill"},
}


def _number(name, text):
    if not text.isascii() or not text.isdecimal():
        raise ValueError(f"{name} requires a finite unsigned integer, got {text!r}")
    return int(text)


def _counters(name, text):
    counters = {}
    for line in text.splitlines():
        fields = line.split()
        if len(fields) != 2 or fields[0] in counters:
            raise ValueError(f"invalid or duplicate {name} entry: {line!r}")
        key, raw = fields
        counters[key] = _number(f"{name}.{key}", raw)
    return counters


def _validate(sample):
    """Validate both live observations and saved JSON before computing deltas."""
    try:
        cpu = sample["cpu.max"]
        if not isinstance(cpu, str) or len(cpu.split()) != 2 or any(
                _number("cpu.max", part) == 0 for part in cpu.split()):
            raise ValueError("cpu.max needs a positive quota and period")
        for name in ("memory.max", "pids.max", "memory.current", "pids.current",
                     "memory.peak", "pids.peak"):
            value = sample[name]
            if name == "pids.peak" and value is None:
                continue
            if type(value) is not int or value < (1 if name in _LIMITS else 0):
                raise ValueError(f"invalid {name}")
            if name.endswith(".peak") and value < sample[name.replace(".peak", ".current")]:
                raise ValueError(f"{name} below observed current value")
        for name, required in _REQUIRED.items():
            counters = sample[name]
            if not isinstance(counters, dict) or not required <= counters.keys():
                raise ValueError(f"incomplete {name}")
            if any(type(value) is not int or value < 0 for value in counters.values()):
                raise ValueError(f"invalid {name} counter")
    except KeyError as error:
        raise ValueError(f"missing cgroup evidence: {error}") from error


def snapshot(root=Path("/sys/fs/cgroup")):
    """Read finite limits and raw counters. Only pids.peak may be absent."""
    root = Path(root)

    def read(name):
        return (root / name).read_text(encoding="ascii").strip()

    try:
        group = root.stat()
        sample = {"group": f"{group.st_dev}:{group.st_ino}",
                  "cpu.max": " ".join(read("cpu.max").split())}
        # Read each current gauge before its peak, never resetting the peak.
        for name in ("memory.max", "pids.max", "memory.current", "memory.peak", "pids.current"):
            sample[name] = _number(name, read(name))
        try:
            sample["pids.peak"] = _number("pids.peak", read("pids.peak"))
        except FileNotFoundError:
            sample["pids.peak"] = None
        for name in _REQUIRED:
            sample[name] = _counters(name, read(name))
    except OSError as error:
        raise ValueError(f"cannot read cgroup v2 evidence: {error}") from error
    _validate(sample)
    return sample


def summarize(before, after):
    """Check comparable snapshots and separate lifetime peaks from interval costs."""
    _validate(before)
    _validate(after)
    if not before.get("group") or before["group"] != after.get("group"):
        raise ValueError("different or missing cgroup identity")
    for name in _LIMITS:
        if before[name] != after[name]:
            raise ValueError(f"{name} changed during run")
    for name in ("memory.peak", "pids.peak"):
        start, end = before[name], after[name]
        if (start is None) != (end is None) or (end is not None and end < start):
            raise ValueError(f"{name} unavailable or decreased during run")

    def delta(name):
        start, end = before[name], after[name]
        if start.keys() != end.keys():
            raise ValueError(f"{name} fields changed during run")
        changes = {key: end[key] - start[key] for key in start}
        if any(value < 0 for value in changes.values()):
            raise ValueError(f"{name} counter decreased during run")
        return changes

    cpu = delta("cpu.stat")
    return {
        "limits": {name: after[name] for name in _LIMITS},
        "cpu_total_usec": after["cpu.stat"]["usage_usec"],
        "cpu_delta_usec": cpu["usage_usec"],
        "cpu_stat_delta": cpu,
        "memory_peak_bytes": after["memory.peak"],
        "memory_events_delta": delta("memory.events"),
        "pids_peak": after["pids.peak"],
    }
