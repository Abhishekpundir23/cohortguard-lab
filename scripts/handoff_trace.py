"""Independent expected calls, publisher order and transaction checks."""

from collections import Counter

from cohortguard.deadline import check
from .drain_replay import _load
from .eviction_replay import _same
from .handoff_ledger import verify_ledger
from .route_ledger import _payload
from .route_replay import STAGES


def expected(spec, small):
    """Derive route, epoch and replies from settled histories and the first barrier."""
    jobs, phase, rule = spec["jobs"], spec["phase"], spec["rule"]
    revoked = set(spec["changes"])
    pending = phase in ("inside", "gap")
    matching = sorted({token for token, name in spec["notices"]
                       if pending and name in ("A", "DATA", "VX")})
    first = ("job_revoked" if phase in ("early", "late") else
             rule if matching and rule != "recheck" else "sent")
    calls = []
    for i in [0] + sorted(range(1, 6), key=lambda k: (jobs[k][2], k)):
        group, mib, _ = jobs[i]
        common = not revoked.intersection(("ABCDEF"[i], "DATA"))
        legal = [r for r in ("V", "D") if common and r + group not in revoked]
        # No other report begins until the publisher has settled.
        original = ["sent"] if "V" in legal else []
        if i == 0:
            original = [first]
            if first == "park":
                original.append("sent" if "V" in legal else "job_revoked")
        plans = [("V", original)]
        if legal and not ("sent" in original and "V" in legal):
            plans.append((legal[0], ["sent"]))
        for epoch, (route, transfers) in enumerate(plans, 1):
            def add(kind, result):
                calls.append([kind, i, epoch, route, result])

            add("start", "started")
            add("observe", "read_recorded" if transfers else "job_revoked")
            for decision in transfers:
                add("transfer", decision)
            if "sent" in transfers:
                add("compute", len(_payload(i, 1 if small else mib)))
                add("capture", "captured")
            add("retire", "worker_retired")
            if "sent" in transfers:
                add("commit", "committed" if route in legal else "source_revoked")
    return calls, matching


def check_publisher(spec, trace, first_ticket):
    """Check before/inside/after constraints on both clocks, including duplicates."""
    expected, seen = [], {}
    phase = spec["phase"]
    for token, name in spec["notices"]:
        expected.append(["duplicate" if token in seen else "notice", token, name])
        seen[token] = name
    revokes = [["revoke", 0, name] for name in spec["changes"]]
    expected = revokes + expected if phase == "late" else expected + revokes
    expected += [["settle" if name in spec["changes"] else "abort", token, name]
                 for token, name in seen.items()]
    publisher = trace["publisher"]
    check(_same([e[:-2] for e in publisher], expected), "wrong publisher history")
    observe, transfer, following = trace["events"][1:4]
    check(type(trace["first_read"]) is int and
          first_ticket["acquired"] <= trace["first_read"] <= first_ticket["executed"],
          "invalid first read")
    cursor = trace["request"]
    for kind, token, name, start, end in publisher:
        check(type(start) is int and type(end) is int and cursor <= start <= end, "publisher clocks")
        cursor = end
        left, right = transfer[-1], following[-2]
        if kind in ("notice", "duplicate") and phase == "inside":
            left, right = trace["first_read"], first_ticket["executed"]
        if kind in ("notice", "duplicate") and phase == "gap":
            left, right = trace["checks"][0][0], trace["checks"][0][1]
        if ((kind == "revoke" and phase in ("early", "late"))
                or (kind == "notice" and phase == "early")):
            left, right = observe[-1], transfer[-2]
        check(left <= start <= end <= right, "publisher missed barrier")


def transactions(trace):
    """Bind every mutating or nonmutating call to one serialized writer ticket."""
    calls = [(trace["setup"], trace["request"], "service", "register")] * 11
    work = [(begin, end, "service", kind)
            for kind, _, _, _, _, begin, end in trace["events"] if kind != "compute"]
    work += [(begin, end, "grant", name)
             for kind, _, name, begin, end in trace["publisher"] if kind == "revoke"]
    calls.extend(sorted(work))
    tickets = trace["transactions"]
    check(len(tickets) == len(calls), "missing or extra transaction")
    cursor, commits, attempts = trace["setup"], {}, []
    for idx, ((begin, end, lane, name), tx) in enumerate(zip(calls, tickets)):
        check(_same(tx["ticket"], idx) and tx["lane"] == lane
              and tx["arrival"] == tx["admit"], "wrong FIFO ticket")
        times = [max(begin, cursor), *(tx[k] for k in STAGES), end]
        check(all(type(t) is int for t in times) and times == sorted(times), "writer clock")
        cursor = tx["released"]
        if lane == "grant":
            commits[name] = tx["committed"]
        elif name == "transfer":
            attempts.append(tx)
    return commits, attempts


def simple_wait(spec):
    """Logical control for customer A. No decisions or costs from the broker."""
    usable = not {"A", "DATA", "VX"}.intersection(spec["changes"])
    if spec["phase"] in ("early", "late"):
        return ["job_revoked"]
    if spec["phase"] in ("inside", "gap"):
        for _, name in spec["notices"]:
            if name in ("A", "DATA", "VX"):
                return ["park", "sent" if usable else "job_revoked"]
    return ["sent"]


def verify_case(directory, spec, small=False):
    check({p.name for p in directory.iterdir()} == {"ledger.sqlite", "trace.json"}, "wrong case")
    trace, db = _load(directory / "trace.json"), directory / "ledger.sqlite"
    request, end = trace["request"], trace["end"]
    check(_same(trace["spec"], spec) and trace["small"] is small and
          _same(trace["disk"], db.stat().st_size), "case or disk mismatch")
    check(all(type(t) is int and t > 0 for t in (trace["setup"], request, end, trace["cpu_ns"]))
          and trace["setup"] <= request < end, "wrong service interval")
    expected_calls, matching = expected(spec, small)
    calls = trace["events"]
    check(_same([call[:-2] for call in calls], expected_calls), "incorrect service or reply")
    actions, costs, counts = [], Counter(), Counter()
    cursor, timely, first_sent = request, 0, 0
    first_decisions, replies, checks = [], [], []
    for kind, i, epoch, route, result, begin, finish in calls:
        check(type(begin) is int and type(finish) is int and cursor <= begin <= finish <= end,
              "service clocks")
        cursor = finish
        costs[kind] += finish - begin
        if kind in ("start", "capture", "retire") or result in ("read_recorded", "committed"):
            actions.append([kind, i, epoch, route, begin, finish])
        if kind == "transfer":
            checks.append(result)
            if i == 0 and epoch == 1:
                first_decisions.append(result)
                first_sent += int(result == "sent")
            counts[result] += 1
        if kind == "commit":
            if result == "committed":
                replies.append([i, epoch, route, finish - request])
                if finish - request <= spec["jobs"][i][2]:
                    timely |= 1 << i
            else:
                counts["refused"] += 1
        if kind == "start":
            started = begin
        if kind == "retire" and i == 0 and epoch == 1 and not first_sent:
            costs["discarded_epoch"] = finish - started
    commits, attempts = transactions(trace)
    check(len(attempts) == len(trace["checks"]) == len(checks), "wrong number of checks")
    for j, ((stamp, sample, active), result, tx) in enumerate(zip(trace["checks"], checks, attempts)):
        check(_same(active, matching if j == 0 else []), "wrong pending notices")
        if result == "job_revoked":
            check(stamp is None and sample is None, "revoked grant passed check")
        else:
            check(type(stamp) is int and type(sample) is float and
                  tx["acquired"] <= stamp <= sample <= tx["executed"],
                  "missing grant check")
    check_publisher(spec, trace, trace["transactions"][12])
    waits = []
    for kind, token, name, begin, finish in trace["publisher"]:
        if kind == "revoke":
            actions.append(["revoke", name, begin, finish])
        elif kind == "notice":
            if name in commits:
                waits.append([name, commits[name] - finish])
    check(all((delta < 0) == (spec["phase"] == "late") for _, delta in waits), "notice order")
    info = verify_ledger(db, spec, sorted(actions, key=lambda a: a[-2]), small)
    check(timely & ~info["allowed"] == 0 and counts["sent"] == info["captures"],
          "invalid timely identity or capture count")
    check(len(replies) == info["allowed"].bit_count(), "missing authorized reply")
    return dict(case=spec["case"], rule=spec["rule"], scenario=spec["scenario"],
                repeat=spec["repeat"], timely=timely, replies=replies,
                cpu_ns=trace["cpu_ns"], setup_ns=request - trace["setup"], wall_ns=end - request,
                costs_ns=costs, waits_ns=waits, counts=counts, first_sent=first_sent,
                first=first_decisions, wait_match=first_decisions == simple_wait(spec),
                tickets=len(trace["transactions"]), disk=trace["disk"], **info)
