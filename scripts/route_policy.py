"""Plan possible routes without seeing the future or touching grants."""

from .route_inputs import PRIMARY

MS = 1_000_000
OTHER = {"D": "V", "V": "D"}
VIEWS = ("VVVVVV", -1)


def build(job, route):
    return (30 + (4 * job[1] if route == "D" else 0)) * MS


def price(jobs, plan):
    routes, spare = plan
    cost = sum(build(job, route) for job, route in zip(jobs, routes, strict=True))
    if spare >= 0:
        cost += build(jobs[spare], OTHER[routes[spare]])
    return cost


def service(jobs, plan, changes, start, edf=False):
    """Choose one serial dispatch order. Even terminal refusals reach the broker."""
    routes, spare = plan
    pending, terminal = [], []
    cost = {}
    for i in sorted(range(6), key=lambda j: jobs[j][2]):
        group = jobs[i][0]
        route = routes[i]
        lost = route + group in changes
        if ("ABCDEF"[i] in changes or "DATA" in changes
                or (lost and OTHER[route] + group in changes)):
            terminal.append(i)
            continue
        cost[i] = 8 * MS
        if lost and spare != i:
            cost[i] += MS + build(jobs[i], OTHER[route])
        pending.append(i)

    keep, end = [], start
    for i in pending:
        keep.append(i)
        end += cost[i]
        if not edf and end > jobs[i][2]:
            removed = max(keep, key=lambda j: (cost[j], j))
            end -= cost[removed]
            keep.remove(removed)

    order = keep + [i for i in pending if i not in keep] + terminal
    timely = allowed = 0
    now = start
    for i in order:
        now += cost.get(i, MS)
        if i in cost:
            allowed |= 1 << i
            if now <= jobs[i][2]:
                timely |= 1 << i
    return order, timely, allowed, now


def predict(jobs, plan, changes, edf=False):
    prep = price(jobs, plan)
    result = service(jobs, plan, changes, prep + len(changes) * 5 * MS, edf)
    return (*result[:3], prep, result[3])


def alternatives():
    for mask in range(64):
        routes = "".join("D" if mask & (1 << i) else "V" for i in range(6))
        for spare in range(-1, 6):
            yield routes, spare


def search(jobs):
    """Retain the reference's timely identities separately for every history."""
    def forecast(plan):
        prep = price(jobs, plan)
        return prep, [service(jobs, plan, h, prep + len(h) * 5 * MS)[1] for h in PRIMARY]

    baseline = forecast(VIEWS)[1]
    best = safe = None
    for plan in alternatives():
        prep, masks = forecast(plan)
        score = -sum(mask.bit_count() for mask in masks), prep, plan
        if best is None or score < best:
            best = score
        if all((a & b) == a for a, b in zip(baseline, masks, strict=True)):
            if safe is None or score < safe:
                safe = score
    return {"count": best[-1], "preserve": safe[-1]}


def choose(jobs, rule):
    if rule in ("cheap", "reactive"):
        return VIEWS
    if rule == "split":
        return "DVDVDV", -1
    if rule == "spare":
        return VIEWS[0], min(range(6), key=lambda i: jobs[i][2])
    if rule in ("count", "preserve"):
        return search(jobs)[rule]
    raise ValueError("unknown policy")
