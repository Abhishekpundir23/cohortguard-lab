"""Reconcile the selected service traces, read histories and individual releases."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from cohortguard.deadline import check
from cohortguard.resources import summarize
from cohortguard.temporal_audit import AuditError
from .cover_fixture import registry
from .cover_oracle import simulate
from .eviction_replay import _capture, _same
from .placement_replay import _counts, _history, _sum, _value
from .ring_replay import _view


class Ledger:
    """Read a single consistent snapshot. All times come from the fixed recipe."""

    def __init__(self, db, spec, size):
        self.db, self.size = db, size
        self.names, self.change = spec["names"], spec["change"]
        self.events = _history(db, self.names, self.change)  # Includes audit_snapshot.
        self.tick = 0
        self.epoch = [0] * 3
        self.cache = [set() for _ in range(3)]
        self.seen = [set() for _ in range(3)]
        self.prefix = []

    def lost(self):
        return self.change[0] if self.change and self.tick >= self.change[1] else None

    def take(self, kind, slot=None, **expected):
        if slot is not None:
            expected.update(worker_id=f"slot-{slot}", epoch=self.epoch[slot])
        seq, actual, data, after = self.events.popleft()
        check(after == (self.lost() is not None), "wrong event order")
        check(kind == actual and all(data[k] == v for k, v in expected.items()), f"wrong {kind}")
        if kind == "read" and self.tick < 24:
            self.prefix.append(data)
        return seq

    def read(self, slot, source, work=1):
        self.take("read", slot, checked_at=self.tick, job_id=source)
        self.seen[slot].add(source)
        self.tick += work + 2 * (source not in self.cache[slot])
        self.cache[slot].add(source)
        return _value(source, work, self.size)

    def attempt(self, slot, task, source, work, number, reset):
        if reset:
            if self.epoch[slot]:
                self.take("retire", slot)
            self.epoch[slot] += 1
            self.tick += 1
            self.take("start", slot)
            self.seen[slot].clear()
            self.cache[slot].clear()
        artifact = f"{task}-{number}"
        entry = dict(artifact=artifact, epoch=self.epoch[slot], read_tick=self.tick,
                     end_tick=self.tick, reason="job_revoked", sequence=None, origins=[])
        if source == self.lost():
            return entry
        self.read(slot, source, work)
        self.take("capture", slot, artifact_id=artifact, job_id=source, captured_at=self.tick)
        _capture(self.db, artifact, task, source, work, self.size, self.seen[slot])
        entry.update(end_tick=self.tick, reason="source_revoked", origins=sorted(self.seen[slot]))
        if self.lost() not in self.seen[slot]:
            seq = self.take("commit", artifact_id=artifact, effect_id=task, checked_at=self.tick)
            entry.update(reason="committed", sequence=seq)
        return entry


def reconcile(db, spec, trace, size):
    state = Ledger(db, spec, size)
    jobs, focus, action = spec["jobs"], spec["focus_deadline"], spec["action"]
    outcomes = simulate(state.names, spec["old"], jobs, focus, action, state.change)
    recipes = [(s, 1, 4 + 7 * i) for i, s in enumerate(state.names[:3])] + [(state.names[3], 1, focus), *jobs]
    reports, evictions, refreshes = [], [], []
    for i, (outcome, recipe) in enumerate(zip(outcomes, recipes, strict=True)):
        task, disposition, ack, credited, retry = outcome
        source, work, deadline = recipe
        if i == 3:
            for slot, home in enumerate(state.names[:3]):
                value = state.read(slot, home)
                refreshes.append(dict(slot=slot, source=home, tick=state.tick,
                                      epoch=state.epoch[slot], value=value))
            view = _view(db, state.names, jobs, state.prefix, state.cache, state.tick)
        slot = int(action[-1]) if i == 3 else state.names.index(source)
        reset = action.startswith("clean") if i == 3 else source not in state.cache[slot]
        reset |= state.lost() in state.seen[slot]
        attempts = []
        if disposition != "withdrawn":
            attempts.append(state.attempt(slot, task, source, work, 0, reset))
            if retry:
                check(attempts[0]["reason"] == "source_revoked" and source != state.lost(),
                      "invalid collateral repair")
                attempts.append(state.attempt(slot, task, source, work, 1, True))
        released = [a["end_tick"] for a in attempts if a["sequence"] is not None]
        check(released == ([] if ack is None else [ack]), "release differs from oracle")
        reports.append(dict(task=task, source=source, work=work, deadline=deadline, slot=slot,
                            disposition=disposition, ack=ack, credited=credited, attempts=attempts))
        if i < 3:
            old = spec["old"][slot]
            value = state.read(slot, old)
            state.cache[slot].remove(old)
            evictions.append(dict(slot=slot, old=old, epoch=state.epoch[slot], tick=state.tick,
                                  cache=sorted(state.cache[slot]), origins=sorted(state.seen[slot]),
                                  released=True, old_value=value))
        elif i == 3:
            state.tick += 2
    expected = dict(case=spec["case"], end_tick=state.tick, change=state.change, evictions=evictions,
                    refreshes=refreshes, reports=reports)
    check(not state.events and _same(trace, expected), "inconsistent trace or extra ledger events")
    return _counts(outcomes), view


def verify_case(path, spec, size=4096):
    try:
        check(type(size) is int and size in (1, 4096), "wrong input size")
        uri = (path / "ledger.sqlite").resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, isolation_level=None)) as db:
            db.execute("BEGIN")
            return reconcile(db, spec, json.loads((path / "trace.json").read_bytes()), size)
    except (sqlite3.Error, OSError, ValueError, TypeError, KeyError, IndexError) as exc:
        raise AuditError(f"{spec['case']}: {exc}") from exc


def verify(directory):
    cases, view, rows = registry(), None, {}
    try:
        manifest = json.loads((directory / "manifest.json").read_bytes())
        check(_same(manifest, dict(cases=cases, state_kib=4096)), "invalid manifest")
        check({p.name for p in directory.glob("case-*")} == {c["case"] for c in cases}, "case set")
        resource = json.loads((directory / "resources.json").read_bytes())
        usage = summarize(resource["before"], resource["after"])
        check(_same(usage, resource["summary"]) and usage["cpu_delta_usec"] > 0, "wrong resource summary")
        check(usage["limits"] == {"cpu.max": "100000 100000", "memory.max": 268435456, "pids.max": 64},
              "wrong limits")
        check(not any(resource["after"]["memory.events"].get(k, 0)
                      for k in ("oom", "oom_kill", "oom_group_kill")), "out of memory")
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise AuditError(f"invalid batch: {exc}") from exc
    for spec in cases:
        counts, current = verify_case(directory / spec["case"], spec)
        if view is None:
            view = current
        check(_same(view, current), "unmatched preparation")
        rows.setdefault(spec["family"], []).append(counts)
    groups = {family: _sum(group) for family, group in rows.items()}
    return dict(_sum(groups.values()), status="ok", matched_prefix=view, families=groups)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    print(json.dumps(verify(parser.parse_args().directory), indent=2, sort_keys=True))
