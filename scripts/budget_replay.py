"""Read-only replay of the service uncertainty diagnostics and matched preparation."""

import argparse
from collections import Counter, defaultdict
from itertools import product
import json
from pathlib import Path

from cohortguard.deadline import check
from cohortguard.resources import summarize
from cohortguard.temporal_audit import AuditError
from .budget_fixture import registry
from .cover_replay import verify_case
from .eviction_replay import _same
from .placement_replay import _sum
from .ring_policy import ACTIONS, rotations


def _matrix(cases):
    names = tuple("ABEC")
    cells, recipes, indices = defaultdict(Counter), {}, {}
    for spec in cases:
        check(tuple(spec["names"]) == names and len(spec["jobs"]) == 6, "wrong workload")
        family, profile = spec["family"], spec["profile"]
        check(indices.setdefault(family, spec["index"]) == spec["index"], "unmatched queue")
        recipe = (spec["focus_deadline"], spec["jobs"])
        check(_same(recipes.setdefault((family, profile), recipe), recipe), "unmatched offers")
        key = profile, tuple(spec["old"]), tuple(spec["change"] or ()), spec["action"]
        cells[family][key] += 1
    check(set(cells) == {"gain", "rescue", "outside"}, "wrong diagnostic families")
    for family, counts in cells.items():
        profiles = {p for p, _, _, _ in counts}
        events = {e for _, _, e, _ in counts}
        check(len(profiles) == len(events) == 2 and "nominal" in profiles and () in events,
              f"unmatched branches in {family}")
        expected = product(profiles, rotations(names), events, ACTIONS)
        check(counts == Counter(expected), f"incomplete or duplicate comparisons in {family}")


def verify(directory):
    directory = Path(directory)
    cases = registry()
    try:
        manifest = json.loads((directory / "manifest.json").read_bytes())
        check(_same(manifest, dict(cases=cases, state_kib=4096)), "invalid manifest")
        _matrix(cases)
        expected = {spec["case"] for spec in cases}
        check(len(expected) == len(cases) and expected == {p.name for p in directory.glob("case-*")},
              "missing, duplicate or extra case")
        samples = json.loads((directory / "resources.json").read_bytes())
        usage = summarize(samples["before"], samples["after"])
        check(_same(usage, samples["summary"]) and usage["cpu_delta_usec"] > 0, "invalid counters")
        check(usage["limits"] == {"cpu.max": "100000 100000", "memory.max": 268435456, "pids.max": 64},
              "wrong limits")
        check(not any(samples["after"]["memory.events"].get(k, 0)
                      for k in ("oom", "oom_kill", "oom_group_kill")), "out of memory")
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise AuditError(f"invalid batch: {exc}") from exc

    view, rows = None, defaultdict(list)
    for spec in cases:
        # verify_case audits the entire SQLite history, including a scheduled
        # withdrawal after the last report. The trace ends at that report.
        counts, current = verify_case(directory / spec["case"], spec, 4096)
        if view is None:
            view = current
        check(current is not None and _same(view, current), f"unmatched preparation in {spec['case']}")
        rows[spec["family"]].append(counts)
    groups = {family: _sum(group) for family, group in rows.items()}
    return dict(_sum(groups.values()), status="ok", matched_prefix=view, families=groups)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    print(json.dumps(verify(parser.parse_args().directory), indent=2, sort_keys=True))
