"""Run the same Park report service on two alternating ledger mounts."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import platform
import shutil
import sqlite3
from time import monotonic_ns as now, process_time_ns

from cohortguard.deadline import check
from cohortguard.resources import snapshot, summarize
from .handoff_fixture import Instrumented, Schedule, Service
from .placement_fixture import save
from .route_fixture import intake
from .route_inputs import GRANTS
from .storage_inputs import registry
from .writer_gate import Gate

BIND = Path("/out")
VOLUME = Path("/store")


class Observed(Instrumented):
    """Read connection settings under the same writer lock as the operation."""

    def __init__(self, path, **kwargs):
        self.modes = []
        super().__init__(path, **kwargs)

    @contextmanager
    def _transaction(self):
        with super()._transaction() as db:
            begin = now()
            mode = {key: db.execute("PRAGMA " + key).fetchone()[0]
                    for key in ("journal_mode", "synchronous", "page_size", "foreign_keys")}
            self.modes.append(dict(mode, begin=begin, end=now()))
            check(mode["journal_mode"] == "delete" and mode["synchronous"] == 2
                  and mode["foreign_keys"] == 1, "unexpected SQLite configuration")
            yield db


def mount(root):
    """Retain filesystem type and device number only, never host mount paths."""
    records = [line.split() for line in Path("/proc/self/mountinfo").read_text().splitlines()
               if line.split()[4] == str(root)]
    check(len(records) == 1 and not root.is_symlink(), "expected a separate mount")
    fields = records[0]
    filesystem = fields[fields.index("-") + 1]
    check(filesystem not in ("tmpfs", "ramfs", "overlay"), "unexpected ledger filesystem")
    return dict(device=root.stat().st_dev, filesystem=filesystem)


def execute(directory, path, spec, pool, small=False):
    """The trace always goes to the bind mount, after the request clock stops."""
    check(not path.exists() and not path.is_symlink(), "ledger already exists")
    setup = now()
    store = Observed(path, clock=now)
    gate = Gate("fifo", now)
    store.instrument(gate)
    for name in GRANTS:
        store.register_job(name, "tenant", "report-store")
    with ThreadPoolExecutor(max_workers=1) as executor:
        schedule = Schedule(executor, store, spec)
        service = Service(store, schedule, spec["jobs"], pool, spec["rule"])
        cpu = process_time_ns()
        request = now()
        service.serve(0)
        for i in sorted(range(1, 6), key=lambda i: (spec["jobs"][i][2], i)):
            service.serve(i)
        end = now()
        cpu = process_time_ns() - cpu
    save(directory / "trace.json", dict(
        spec=spec, small=small, setup=setup, request=request, end=end, cpu_ns=cpu,
        events=service.events, checks=service.checks, publisher=schedule.events,
        first_read=store.first_read,
        transactions=gate.transactions, modes=store.modes, device=path.stat().st_dev,
        disk=path.stat().st_size))


def export(source, target):
    """Verify a closed ledger both before and after export. Never overwrite one."""
    check(source.is_file() and not source.is_symlink(), "invalid source")
    data = source.read_bytes()
    if source != target:
        with source.open("rb") as src, target.open("xb") as dst:
            shutil.copyfileobj(src, dst)
    check(not target.is_symlink() and target.read_bytes() == data == source.read_bytes(),
          "ledger changed during export")
    return dict(size=len(data), sha256=sha256(data).hexdigest())


def batch():
    cases = registry()
    directory = BIND / "run-001"
    directory.mkdir()
    roots = {"bind": BIND, "volume": VOLUME}
    mounts = {name: mount(path) for name, path in roots.items()}
    check(mounts["bind"]["device"] != mounts["volume"]["device"] and not any(VOLUME.iterdir()),
          "expected distinct mounts and an empty volume")
    save(directory / "mounts.json", dict(mounts=mounts, python=platform.python_version(),
                                         sqlite=sqlite3.sqlite_version, arch=platform.machine()))
    paths = {}
    for spec in cases:
        case = spec["case"]
        dest = directory / case
        dest.mkdir()
        folder = dest if spec["storage"] == "bind" else VOLUME / case
        if folder != dest:
            folder.mkdir()
        paths[case] = folder / "ledger.sqlite"

    before = snapshot()
    save(directory / "before.json", before)
    pool, ingestion = intake(cases[0])
    save(directory / "ingestion.json", ingestion)
    for spec in cases:
        case = spec["case"]
        execute(directory / case, paths[case], spec, pool)
        print(case, flush=True)
    after = snapshot()
    save(directory / "after.json", after)
    start = now()
    manifest = {}
    for case, source in paths.items():
        if source.parent.parent == VOLUME:
            check(list(source.parent.iterdir()) == [source], "unexpected volume sidecar")
        manifest[case] = export(source, directory / case / "ledger.sqlite")
    save(directory / "export.json", dict(begin=start, end=now(), ledgers=manifest))
    print(json.dumps(summarize(before, after), sort_keys=True))


if __name__ == "__main__":
    batch()
