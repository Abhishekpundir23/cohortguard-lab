"""Measure the store implementation without driving dispatch from wall time.

Each operation has a relative monotonic start and end. The logical clock still
orders the permission history. No delays are injected to match predictions.
"""

import argparse
from pathlib import Path
import sqlite3
import time
from time import monotonic_ns

from cohortguard.deadline import check
from cohortguard.resources import snapshot, summarize
from cohortguard.temporal import TemporalController
from .calibrate_inputs import registry
from .drain_fixture import save
from .margin_fixture import TimedStore
from .margin_policy import Dispatcher, serve


class Recorder:
    def __init__(self):
        self.spans = []
        self.refusals = []
        self.origin = monotonic_ns()

    def add(self, name, label, start, end):
        self.spans.append([name, label, start - self.origin, end - self.origin])


class ObservedController(TemporalController):
    """Use the actual transaction and grant check, including on refusal."""

    def _artifact_authority(self, connection, artifact, destination, now):
        start = monotonic_ns()
        result = super()._artifact_authority(connection, artifact, destination, now)
        end = monotonic_ns()
        self.recorder.add("validate", artifact["artifact_id"], start, end)
        return result

    def commit_artifact(self, artifact_id, destination, effect_id):
        start = monotonic_ns()
        result = super().commit_artifact(artifact_id, destination, effect_id)
        end = monotonic_ns()
        self.recorder.add("store", artifact_id, start, end)
        if not result["allowed"]:
            start = monotonic_ns()
            self.recorder.refusals.append([artifact_id, self.clock(), result["reason"]])
            self.recorder.add("record", artifact_id, start, monotonic_ns())
        return result

    def revoke_job(self, job_id):
        start = monotonic_ns()
        result = super().revoke_job(job_id)
        self.recorder.add("publish", job_id, start, monotonic_ns())
        return result


class ObservedStore(TimedStore):
    def __init__(self, directory, spec, size):
        super().__init__(directory, spec, size)
        # Reopen the prepared ledger once, outside the measured service time.
        self.controller = ObservedController(directory / "ledger.sqlite", clock=self.clock)

    def regenerate(self, i, start, delay):
        before = monotonic_ns()
        super().regenerate(i, start, delay)
        after = monotonic_ns()
        self.controller.recorder.add("regenerate", f"q{i}-1", before, after)

    def read(self, slot, epoch, source, passes):
        if epoch == 1:
            return super().read(slot, epoch, source, passes)
        start = monotonic_ns()
        result = super().read(slot, epoch, source, passes)
        end = monotonic_ns()
        self.controller.recorder.add("read", f"q{slot.split('-')[1]}-1", start, end)
        return result


class ObservedDispatcher(Dispatcher):
    def choose(self, rule, pending, now, revoked, paid):
        start = monotonic_ns()
        result = super().choose(rule, pending, now, revoked, paid)
        end = monotonic_ns()
        i, _ = result
        self.recorder.add("choose", f"q{i}-{pending[i]}", start, end)
        return result


def execute(directory, spec, size):
    directory.mkdir()
    check(spec["profile"] == "plan", "unexpected profile")
    before = monotonic_ns()
    store = ObservedStore(directory, spec, size)
    prepare = monotonic_ns() - before
    retained = sum(f.byte_count for f in store.pool.values())
    recorder = Recorder()
    store.controller.recorder = recorder
    start = monotonic_ns()
    dispatcher = ObservedDispatcher(spec["jobs"], 1)
    end = monotonic_ns()
    dispatcher.recorder = recorder
    recorder.add("init", spec["rule"], start, end)
    trace, _ = serve(dispatcher, spec["rule"], store)
    if store.events:
        store.withdrawn(store.events[-1][1])
    elapsed = monotonic_ns() - recorder.origin
    check(len(store.revoked) == len(spec["changes"]), "missed withdrawal")
    save(directory / "trace.json", trace)
    save(directory / "timing.json", dict(prepare_ns=prepare, elapsed_ns=elapsed, pool_bytes=retained,
                                         spans=recorder.spans, refusals=recorder.refusals))
    if spec["case"] == "case-000":
        # Inspect a fresh transaction using the same connection setup.
        with store.controller._transaction() as db:
            settings = {k: db.execute("PRAGMA " + k).fetchone()[0]
                        for k in ("journal_mode", "synchronous", "page_size", "foreign_keys")}
        return dict(sqlite=sqlite3.sqlite_version, pragmas=settings,
                    clock=vars(time.get_clock_info("monotonic")))


def batch(directory, size=4096):
    if size not in (1, 4096):
        raise ValueError("invalid payload size")
    directory.mkdir(parents=True, exist_ok=False)
    cases = registry()
    save(directory / "manifest.json", dict(cases=cases, state_kib=size))
    before = snapshot() if size == 4096 else None
    failures = []
    completed = 0
    try:
        if before is not None:
            check((before["cpu.max"], before["memory.max"], before["pids.max"]) ==
                  ("100000 100000", 268435456, 64), "wrong limits")
        for spec in cases:
            settings = execute(directory / spec["case"], spec, size)
            if settings is not None:
                save(directory / "settings.json", settings)
            completed += 1
            print(spec["case"], flush=True)
    except BaseException as error:
        failures.append(dict(stage="batch", completed=completed, error=type(error).__name__,
                             remaining=[c["case"] for c in cases[completed:]]))
        raise
    finally:
        save(directory / "failures.json", failures)
        if before is not None:
            after = snapshot()
            save(directory / "resources.json", dict(before=before, after=after,
                                                    summary=summarize(before, after)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    batch(parser.parse_args().directory)
