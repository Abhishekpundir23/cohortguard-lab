"""One placement that preserves the reference's timely IDs under one overrun."""

from .budget_queues import INSIDE, scenario
from .cover_policy import contains, forecast
from .ring_policy import preferences, rotations


def choose(ready, old):
    """Discard a placement at the first concrete loss against farthest next use.

    The return value includes rejection evidence and logical work. A tie
    preserves the order from preferences(). This path has no ledger access
    and does not take either a realized service vector or an event.
    """
    order = preferences(ready)
    ref = order[0]
    scores = dict.fromkeys(order, 0)
    rejected = {}
    forecasts = windows = checks = 0
    for profile in INSIDE:
        variant = scenario(ready, profile)
        baseline, n = forecast(variant, old, ref)
        forecasts += 1
        windows += n
        scores[ref] += sum(map(int.bit_count, baseline))
        for action in order[1:]:
            if action in rejected:
                continue
            candidate, n = forecast(variant, old, action)
            forecasts += 1
            windows += n
            for i, (a, b) in enumerate(zip(candidate, baseline, strict=True)):
                checks += 1
                missing = b & ~a
                if missing:
                    rejected[action] = [profile, i, missing]
                    del scores[action]
                    break
            else:
                scores[action] += sum(map(int.bit_count, candidate))
        if len(scores) == 1:
            break
    work = dict(forecasts=forecasts, windows=windows, branch_checks=checks)
    return max(scores, key=scores.get), rejected, work


def project(ready, profile, old):
    variant = scenario(ready, profile)
    return {a: forecast(variant, old, a) for a in preferences(ready)}


def decide(index, ready):
    """Build the complete comparison before the out-of-budget trials.

    The exhaustive controls perform separate work from choose(). Keep
    forecasts for rejected options here so every alternative is checked.
    """
    order = preferences(ready)
    ref = order[0]
    work = {s: sum(w for source, w, _ in ready.jobs if s == source) for s in ready.names[:3]}
    least = min(order[:3], key=lambda a: work[ready.names[int(a[-1])]])
    choices = {k: [] for k in ("budget", "counts", "cover", "slack", "next_use", "most_work", "total")}
    common = dict.fromkeys(order, 0)
    rejects, costs = [], []
    for old in rotations(ready.names):
        action, rejected, cost = choose(ready, old)
        rejects.append(rejected)
        costs.append(cost)
        choices["budget"].append(action)
        choices["next_use"].append(ref)
        choices["most_work"].append(least)
        totals = dict.fromkeys(order, 0)
        allowed = set(order)
        by_count = set(order)
        for profile in INSIDE:
            table = project(ready, profile, old)
            baseline = table[ref][0]
            for a, (masks, _) in table.items():
                totals[a] += sum(map(int.bit_count, masks))
                if not contains(masks, baseline):
                    allowed.discard(a)
                if any(v.bit_count() < b.bit_count() for v, b in zip(masks, baseline, strict=True)):
                    by_count.discard(a)
            if profile == "nominal":
                nominal = [a for a in order if a in allowed]
                margin = project(ready, "margin", old)
                slack = [a for a in nominal if contains(margin[a][0], margin[ref][0])]
                choices["cover"].append(max(nominal, key=totals.get))
                choices["slack"].append(max(slack, key=totals.get))
        if (set(order) - allowed != set(rejected)
                or max((a for a in order if a in allowed), key=totals.get) != action):
            raise ValueError("pruning disagrees with exhaustive inclusion")
        choices["total"].append(max(order, key=totals.get))
        choices["counts"].append(max((a for a in order if a in by_count), key=totals.get))
        common = {a: score + totals[a] for a, score in common.items() if a in allowed}
    choices["common"] = [max(common, key=common.get)] * 2
    return dict(index=index, choices=choices, rejections=rejects, work=costs)
