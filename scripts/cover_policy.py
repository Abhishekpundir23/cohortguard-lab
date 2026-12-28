"""Preserve timely report IDs over withdrawal windows using a single warm timeline.

This is a scheduling calculation for the three-worker experiment. It never
reads the actual event, service perturbation, ledger or enforcement result.
"""

from .ring_policy import ACTIONS, estimate, preferences, rotations

FIRST, LAST = 25, 45


def forecast(ready, old, action):
    """Return 85 timely-ID masks and the number of distinct windows evaluated.

    The unchanged path is shared until dispatch, read or release first sees
    a withdrawal. After that one change, canceling one source and paying at
    most one cold reload per surviving home determines the remaining suffix.
    """
    if action not in ACTIONS or tuple(old) not in rotations(ready.names):
        raise ValueError("invalid action or rotation")
    homes, focus = ready.names[:3], ready.names[3]
    active = {h: {h, p} for h, p in zip(homes, old, strict=True)}
    chosen = homes[int(action[-1])]
    cold = set()
    tick, covered, timely = 24, 24, 0b111
    windows = 0
    masks = []
    jobs = ((focus, 1, ready.focus_deadline), *ready.jobs)
    for i, (source, work, due) in enumerate(jobs):
        home = chosen if i == 0 else source
        start = tick + (2 if i == 1 else 0)
        fresh = action.startswith("clean") if i == 0 else home in cold
        read = start + int(fresh)
        end = read + (2 if fresh or i == 0 else 0) + work
        if fresh:
            active[home].clear()
            cold.add(home)
        active[home].add(source)
        cold.discard(source)

        # Each span is open at its left endpoint and closed on the right.
        # Check dispatch first on a dispatch/read tie. A previous release
        # owns a release/dispatch tie. Everything before this offer is fixed.
        for stage, boundary in (("dispatch", start), ("read", read), ("release", end)):
            upper = min(boundary, LAST)
            if upper <= covered:
                continue
            by_source = []
            for lost in ready.names:
                reloads = cold | {h for h in homes if lost in active[h]}
                mask = timely
                if source == lost:
                    finish = boundary  # canceled, denied at read or rejected at release
                else:
                    finish = end
                    if lost in active[home]:
                        # A known withdrawal resets before service. A later
                        # collateral refusal repeats a full cold attempt.
                        finish = (start if stage == "dispatch" else end) + 3 + work
                    reloads.discard(source)
                    if finish <= due:
                        mask |= 1 << (3 + i)
                if i == 0:
                    finish += 2
                for j, (s, passes, deadline) in enumerate(jobs[i + 1:], i + 4):
                    if s == lost:
                        continue
                    if s in reloads:
                        finish += 3
                        reloads.remove(s)
                    finish += passes
                    if finish <= deadline:
                        mask |= 1 << j
                by_source.append(mask)
            masks.extend(by_source * (upper - covered))
            windows += 1
            covered = upper
        if end <= due:
            timely |= 1 << (3 + i)
        tick = end
    # Changes after the last release leave all earlier acknowledgments intact.
    masks.extend([timely] * (4 * (LAST - covered)))
    return [timely, *masks], windows


def contains(candidate, reference):
    return all(c & r == r for c, r in zip(candidate, reference, strict=True))


def decide(ready):
    """Return fixed choices and predictions. The common action sees both
    possible rotations with equal weights, never which one was observed.
    """
    order = preferences(ready)
    ref = order[0]
    choices = {name: [] for name in ("cover", "counts", "total", "next_use", "most_work", "ring")}
    common = dict.fromkeys(order, 0)
    predictions, windows = [], 0
    for old in rotations(ready.names):
        table = {}
        for a in order:
            table[a], n = forecast(ready, old, a)
            windows += n
        predictions.append(table)
        totals = {a: sum(map(int.bit_count, v)) for a, v in table.items()}
        eligible = [a for a in order if contains(table[a], table[ref])]
        by_count = [a for a in order if all(c.bit_count() >= r.bit_count()
                                            for c, r in zip(table[a], table[ref], strict=True))]
        choices["cover"].append(max(eligible, key=totals.get))
        choices["counts"].append(max(by_count, key=totals.get))
        choices["total"].append(max(order, key=totals.get))
        choices["next_use"].append(ref)
        work = {s: sum(w for name, w, _ in ready.jobs if name == s) for s in ready.names[:3]}
        choices["most_work"].append(min(order[:3], key=lambda a: work[ready.names[int(a[-1])]]))
        choices["ring"].append(max(order, key=estimate(ready, old).get))
        common = {a: score + totals[a] for a, score in common.items() if a in eligible}
    choices["common"] = [max(common, key=common.get)] * 2
    return choices, predictions, windows
