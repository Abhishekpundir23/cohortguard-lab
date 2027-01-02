"""Analyze completed calls only. No scheduler or grant decision runs here."""

from collections import Counter
from itertools import pairwise

from cohortguard.deadline import check
from .route_replay import STAGES

TICKET = ("admission", "open", "begin", "execute", "commit", "close", "release")
PARTS = (*TICKET, "compute", "other")
CALLS = ("start", "observe", "transfer", "compute", "capture", "retire", "commit")
OPTIONS = ("immediate", "compute", "boundary", "writer", *("before_" + k for k in CALLS))


def partition(start, end, events, tickets):
    """Clip disjoint service spans. A grant may overlap, but earns no extra time."""
    check(type(start) is type(end) is int and 0 <= start <= end, "bad window")
    spans = []
    flags = dict(in_ticket=False, in_transaction=False, in_compute=False,
                 future_writer=False)
    for kind, *_, a, b in events:
        check(kind in CALLS and type(a) is type(b) is int and a <= b, "bad call")
        if kind == "compute":
            spans.append((a, b, "compute"))
            flags["in_compute"] |= a <= start < b
        else:
            flags["future_writer"] |= start <= a < end
    for tx in tickets:
        check(tx["lane"] in ("grant", "service"), "bad lane")
        if tx["lane"] == "grant":
            continue
        times = [tx[k] for k in STAGES]
        check(all(type(t) is int for t in times) and times == sorted(times), "bad ticket")
        flags["in_ticket"] |= tx["arrival"] <= start < tx["released"]
        flags["in_transaction"] |= tx["acquired"] <= start < tx["committed"]
        spans.extend((a, b, kind) for (a, b), kind in zip(pairwise(times), TICKET, strict=True))
    totals = Counter(dict.fromkeys(PARTS, 0))
    cursor, location = start, "other"
    for a, b, kind in sorted(spans):
        left, right = max(a, start), min(b, end)
        if left >= right:
            continue
        check(left >= cursor, "overlapping stages")
        if left == start:
            location = kind
        totals[kind] += right - left
        cursor = right
    totals["other"] = end - start - sum(totals.values())
    check(min(totals.values()) >= 0 and sum(totals.values()) == end - start, "bad accounting")
    return totals, location, flags


def window(trace):
    """Find the one launched customer still occupying the serial lane at visibility."""
    seen, origin = trace["settled"], trace["request"]
    events = trace["events"]
    replies = {i: end for kind, i, *_, end in events if kind == "commit"}
    active = [(i, stamp) for i, stamp, stopped in trace["launches"]
              if not stopped and stamp < seen < replies[i]]
    check(len(active) <= 1, "two simultaneous early reports")
    if not active:
        return None
    (i, stamp), = active
    end = replies[i]
    calls = [e for e in events if e[1] == i]
    check(tuple(e[0] for e in calls) == CALLS and stamp <= calls[0][-2]
          and all(a[-1] <= b[-2] for a, b in pairwise(calls)), "unexpected early service")
    totals, where, flags = partition(seen, end, calls, trace["transactions"])
    cuts = {k: [] for k in OPTIONS}
    cuts["immediate"].append(seen - origin)
    if flags["in_compute"]:
        cuts["compute"].append(seen - origin)
    for kind, *_, begin, finish in calls:
        if seen <= begin < end:
            check(not any(t["arrival"] < begin < t["released"] for t in trace["transactions"]),
                  "proposed cut holds writer")
            cuts["boundary"].append(begin - origin)
            cuts["before_" + kind].append(begin - origin)
            if kind != "compute":
                cuts["writer"].append(begin - origin)
    return dict(job=i, seen_ns=seen - origin, end_ns=end - origin, duration_ns=end - seen,
                stages_ns=totals, location=where, flags=flags, cuts_ns=cuts)


def timely(finishes, due):
    return sum(1 << i for i, finish in enumerate(finishes) if finish is not None and finish <= due[i])


def deletion(finishes, due, job, cuts, wait):
    """Upper bound only. Give the entire remaining tail to each later reply."""
    if not cuts:
        return 0
    end = finishes[job]
    freed = end - min(cuts)
    return wait & sum(1 << i for i, t in enumerate(finishes)
                      if t is not None and t > end and 0 < t - due[i] <= freed)


def slot(finishes, due, job, cuts, wait, fee, first_only=False):
    """Find a protected insertion by scanning deadlines once, with hindsight.

    A later cut can only decrease time saved. With uniform fees it cannot
    improve the deferred customer's new completion or any later completion.
    Each originally timely suffix reply with less than two fees of slack
    must be moved ahead of resumption. The deferred job's deadline caps
    how far we can move it. An empty interval rules out the maneuver.
    """
    noop = (0, 0, -1)
    if not cuts:
        return noop
    end, cut = finishes[job], min(cuts)
    check(type(fee) is int and fee >= 0 and 0 <= cut <= end, "bad switch")
    advance = end - cut - fee
    if advance <= 0:
        return noop
    later = sorted((t, i) for i, t in enumerate(finishes) if t is not None and t > end)
    latest = due[job] - 2 * fee if end <= due[job] else None
    restored = 0
    position = -1
    for rank, (t, i) in enumerate(later):
        fits = (latest is None or t <= latest) and (not first_only or rank == 0)
        urgent = 0 <= due[i] - t < 2 * fee
        if urgent and not fits:
            return noop
        if fits and wait & (1 << i) and 0 < t - due[i] <= advance:
            restored |= 1 << i
            position = i
        if urgent:
            position = i
    return (restored, cut, position) if restored else noop


def project(finishes, job, choice, fee):
    """Return every hypothetical reply, including the newly delayed one."""
    _, cut, after = choice
    if after == -1:
        return list(finishes)
    old, through = finishes[job], finishes[after]
    check(cut <= old < through, "invalid insertion")
    shifted = list(finishes)
    for i, t in enumerate(finishes):
        if t is not None and t > old:
            shifted[i] = t - (old - cut) + fee if t <= through else t + 2 * fee
    shifted[job] = through + 2 * fee
    check(max(t for t in shifted if t is not None) ==
          max(t for t in finishes if t is not None) + 2 * fee, "work not conserved")
    return shifted
