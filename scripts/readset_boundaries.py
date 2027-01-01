"""Untimed two-connection withdrawal checks for one report on route VX."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from time import monotonic_ns

from cohortguard.deadline import check
from cohortguard.readset import ReadSetController
from cohortguard.route_data import certify, compute, make_source
from cohortguard.temporal_audit import audit_snapshot
from .drain_replay import _load
from .eviction_replay import _same
from .placement_fixture import save
from .readset_inputs import RULES, SOURCES, boundaries
from .route_ledger import _payload


def _visible(db):
    reads = [json.loads(raw)["job_id"] for raw, in db.execute(
        "SELECT data FROM authority_events WHERE kind='read' ORDER BY sequence")]
    exposures = [s for s, in db.execute("SELECT source_job_id FROM exposures ORDER BY source_job_id")]
    return dict(reads=reads, exposures=exposures)


class _ProbeController(ReadSetController):
    """Pause inside the real writer after an event, before it can commit."""

    probe_after = 0
    probe = None
    reads = 0

    def _record(self, connection, kind, **data):
        seq = super()._record(connection, kind, **data)
        if kind == "read":
            self.reads += 1
            if self.reads == self.probe_after:
                with closing(sqlite3.connect(self.db_path, timeout=0, isolation_level=None)) as db:
                    self.probe = dict(writer=_visible(connection), reader=_visible(db))
                    try:
                        db.execute("BEGIN IMMEDIATE")
                    except sqlite3.OperationalError as error:
                        check(error.sqlite_errorcode == sqlite3.SQLITE_BUSY, "unexpected writer error")
                        self.probe["writer_error"] = error.sqlite_errorname
                    else:
                        db.rollback()
                        raise AssertionError("a second writer entered the observation")
        return seq


def _execute(directory, spec):
    directory.mkdir()
    path = directory / "ledger.sqlite"
    store = _ProbeController(path, clock=monotonic_ns)
    for grant in SOURCES:
        store.register_job(grant, "tenant", "report-store")
    other = ReadSetController(path, clock=monotonic_ns)
    epoch = store.start_worker("slot-0")
    phase, source = spec["phase"], spec["source"]
    interior = {"first": 1, "second": 2}.get(phase)
    withdrawal = other.revoke_job(source) if phase == "before" else None
    observations = []
    if spec["rule"] == "atomic":
        store.probe_after = interior or 0
        observations.append(store.observe_report("slot-0", epoch, "A", "X", "V"))
        if interior:
            # The competing writer can only withdraw after the read transaction ends.
            withdrawal = other.revoke_job(source)
    else:
        for i, name in enumerate(SOURCES, 1):
            observations.append(store.observe_read("slot-0", epoch, name))
            if not observations[-1]["allowed"]:
                break
            if i == interior:
                withdrawal = other.revoke_job(source)
    if phase == "observed":
        withdrawal = other.revoke_job(source)

    capture = commit = None
    if all(reply["allowed"] for reply in observations):
        snapshot = make_source("A", 1)
        certify(snapshot, "A", 1)
        count, total = compute(snapshot, "V")
        report = json.dumps(dict(customer="A", snapshot="s1", count=count, total=total),
                            sort_keys=True).encode()
        capture = store.capture_artifact("slot-0", epoch, "A", report, "q0-original")
        if phase == "captured":
            withdrawal = other.revoke_job(source)
    retire = store.retire_worker("slot-0", epoch)
    if capture:
        commit = store.commit_artifact("q0-original", "report-store", "q0")
    save(directory / "trace.json", dict(spec=spec, epoch=epoch, probe=store.probe,
                                       observations=observations, withdrawal=withdrawal,
                                       capture=capture, retire=retire, commit=commit))


def generate(directory):
    directory.mkdir(parents=True)
    for spec in boundaries():
        _execute(directory / spec["case"], spec)


def _verify_case(db, trace, spec):
    audit = audit_snapshot(db)
    check(audit["status"] == "ok" and audit["effects"] == [], "invalid history or effect")

    # An origin already observed when the withdrawal commits remains an exposure.
    # A later withdrawn origin stops the serial scan just before that origin.
    position = {"before": 0, "first": 1, "second": 2, "observed": 3, "captured": 4}[spec["phase"]]
    atomic = spec["rule"] == "atomic"
    cutoff = 3 if atomic and position in (1, 2) else position
    target = SOURCES.index(spec["source"])
    complete = target < cutoff
    n = 3 if complete else (0 if atomic else target)
    probe = None
    if atomic and position in (1, 2):
        prefix = list(SOURCES[:position])
        probe = dict(writer=dict(reads=prefix, exposures=sorted(prefix)),
                     reader=dict(reads=[], exposures=[]), writer_error="SQLITE_BUSY")
    replies = [dict(allowed=True, reason="read_recorded")] * (1 if atomic and complete else n)
    capture = commit = None
    if complete:
        capture = dict(allowed=True, reason="captured", artifact_id="q0-original", replayed=False)
        commit = dict(allowed=False, reason="source_revoked", effect_id="q0", replayed=False)
    else:
        replies.append(dict(allowed=False, reason="job_revoked"))
    expected = dict(spec=spec, epoch=1, probe=probe, observations=replies, capture=capture,
                    withdrawal=dict(allowed=True, reason="job_revoked"),
                    retire=dict(allowed=True, reason="worker_retired"), commit=commit)
    check(_same(trace, expected), "incorrect boundary probe or decision")

    worker = dict(worker_id="slot-0", epoch=1)
    events = [("register", dict(job_id=s, tenant="tenant", destination="report-store",
                                byte_budget=100000, max_releases=10, expires_at=None))
              for s in SOURCES]
    events.append(("start", worker))
    operations = [("read", dict(worker, job_id=s)) for s in SOURCES[:n]]
    if complete:
        operations.append(("capture", dict(worker, artifact_id="q0-original", job_id="A")))
        check(db.execute("SELECT payload FROM escrow_artifacts").fetchall() == [(_payload(0, 1),)],
              "wrong escrow bytes")
    operations.insert(cutoff, ("revoke", dict(job_id=spec["source"])))
    events.extend(operations)
    events.append(("retire", worker))

    actual, times = [], []
    for kind, raw in db.execute("SELECT kind,data FROM authority_events ORDER BY sequence"):
        data = json.loads(raw)
        if kind == "read":
            times.append(data.pop("checked_at"))
        elif kind == "capture":
            data.pop("payload_sha256")  # audit_snapshot verified this against the private bytes.
            check(times and data.pop("captured_at") >= times[-1], "capture before observation")
        actual.append((kind, data))
    check(_same(actual, events), "wrong boundary mutation sequence")
    check(times == sorted(times) and (not atomic or len(set(times)) <= 1),
          "inconsistent observation clock")
    return dict(cases=1, busy_probes=int(probe is not None), prefixes=int(0 < n < 3),
                refused=int(not complete), captures=int(complete), denied=int(complete),
                effects=len(audit["effects"]), reads=n)


def verify(directory):
    specs = boundaries()
    check({p.name for p in directory.iterdir()} == {s["case"] for s in specs},
          "unexpected or missing boundary case")
    summary = dict(cases=len(specs), effects=0, **{rule: {} for rule in RULES})
    for spec in specs:
        folder = directory / spec["case"]
        check({p.name for p in folder.iterdir()} == {"trace.json", "ledger.sqlite"},
              "unexpected or missing boundary files")
        uri = (folder / "ledger.sqlite").resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, isolation_level=None)) as db:
            db.execute("BEGIN")
            counts = _verify_case(db, _load(folder / "trace.json"), spec)
        totals = summary[spec["rule"]]
        for name, value in counts.items():
            totals[name] = totals.get(name, 0) + value
        summary["effects"] += counts["effects"]
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--generate", action="store_true")
    args = parser.parse_args()
    if args.generate:
        generate(args.directory)
    print(json.dumps(verify(args.directory), indent=2, sort_keys=True))
