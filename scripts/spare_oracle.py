"""Reconstruct the logical cost of a given preparation choice independently."""

from .drain_inputs import TARGETS
from .live_inputs import CHOOSE, COMMIT, INIT, RECORD, REFUSAL, REGEN

_AUX_SCAN = 65_000_000
_WITHDRAW = 4_019_333


def _deadline(label):
    slot = CHOOSE + COMMIT
    if label <= 16:
        return (label - 3) * slot
    return REGEN[2] + (label - 11) * slot


def oracle(jobs, profile, changes, variant):
    """Return prep ns, elapsed ns since the gate, completion ns and attempts.

    A completion of -1 denotes a terminal refusal. Variant -2 is isolated,
    -1 is reactive and a nonnegative index names a precomputed spare.
    """
    if len(jobs) != len(TARGETS) or profile not in ("required", "incidental"):
        raise ValueError("invalid report set")
    if type(variant) is not int or not -2 <= variant < len(jobs):
        raise ValueError("invalid preparation choice")
    revoked = set(changes)
    if len(revoked) != len(changes) or not revoked.issubset(TARGETS + "XY"):
        raise ValueError("invalid withdrawals")

    prep = 0
    seen = set()
    first = []
    for i, (aux, passes, _, label) in enumerate(jobs):
        if (aux not in (None, "X", "Y") or type(passes) is not int or passes not in REGEN
                or type(label) is not int or not 4 <= label <= 24):
            raise ValueError("invalid report")
        required = profile == "required" and aux is not None and aux not in seen
        seen.add(aux)
        sources = {TARGETS[i]}
        prep += REGEN[passes]
        if aux and (required or variant != -2):
            prep += _AUX_SCAN
            sources.add(aux)
        if i == variant:
            if not aux or required:
                raise ValueError("spare requires an incidental input")
            prep += REGEN[passes]
            sources = {TARGETS[i]}
        first.append((_deadline(label), i, sources, required))

    elapsed = INIT + _WITHDRAW * len(changes)
    done = [-1] * len(jobs)
    attempts = []
    retries = []
    for _, i, sources, required in sorted(first):
        denied = not sources.isdisjoint(revoked)
        attempts.append((i, "spare" if i == variant else "original",
                         "source_revoked" if denied else "committed"))
        elapsed += CHOOSE
        if denied:
            elapsed += REFUSAL + RECORD
            if not required and TARGETS[i] not in revoked:
                retries.append(i)
        else:
            elapsed += COMMIT
            done[i] = elapsed

    # No new changes arrive after the gate. A retry reads only its live target.
    for i in retries:
        elapsed += REGEN[jobs[i][1]] + CHOOSE + COMMIT
        attempts.append((i, "retry", "committed"))
        done[i] = elapsed
    return prep, elapsed, tuple(done), attempts


def scores(jobs, profile, changes, variant):
    """Return gate and charged timeliness masks, prep, elapsed and eligibility."""
    prep, elapsed, done, _ = oracle(jobs, profile, changes, variant)
    reference = sum(REGEN[p] + (_AUX_SCAN if aux else 0) for aux, p, _, _ in jobs)
    auxiliaries = [job[0] for job in jobs]
    gate = charged = allowed = 0
    for i, finish in enumerate(done):
        aux = auxiliaries[i]
        mandatory = profile == "required" and aux and auxiliaries.index(aux) == i
        if TARGETS[i] in changes or (mandatory and aux in changes):
            continue
        allowed |= 1 << i
        if finish >= 0:
            due = _deadline(jobs[i][3])
            if finish <= due:
                gate |= 1 << i
            if prep + finish <= reference + due:
                charged |= 1 << i
    return gate, charged, prep, elapsed, allowed


def choices(jobs, profile, window, rows):
    """Check the seven rules from independently replayed variant scores."""
    if profile not in ("incidental", "required") or window not in (100, 160, 225):
        raise ValueError("invalid preparation setting")
    cost = [REGEN[job[1]] for job in jobs]
    due = [_deadline(job[3]) for job in jobs]
    aux = [job[0] for job in jobs]
    eligible = [i for i, source in enumerate(aux)
                if source and (profile == "incidental" or source in aux[:i])
                and cost[i] <= window * 1_000_000]

    def timely(variant):
        # Pair each report with its history so a gain elsewhere cannot hide a loss.
        return {(history, i) for history in ("", "X", "Y", "XY")
                for i in range(len(jobs)) if rows[variant][history][0] & (1 << i)}

    baseline = timely(-1)
    improvements = []
    for i in eligible:
        deliveries = timely(i)
        if deliveries > baseline:
            improvements.append((-len(deliveries - baseline), cost[i], due[i], i))

    def last_start(i):
        return due[i] - cost[i] - CHOOSE - COMMIT, due[i], i

    return eligible, {
        "isolated": -2,
        "reactive": -1,
        "earliest": min(eligible, key=lambda i: (due[i], i), default=-1),
        "longest": min(eligible, key=lambda i: (-jobs[i][1], due[i], i), default=-1),
        "last_start": min(eligible, key=last_start, default=-1),
        "paired": min(improvements)[-1] if improvements else -1,
        "alphabetic": min(eligible, default=-1),
    }
