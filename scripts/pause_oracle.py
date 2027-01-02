"""Exhaustive one-pause reference using full, ordered work segments."""


def oracle(finishes, due, job, cuts, wait, fee):
    """Return (restored Wait mask, cut time, customer immediately before resume).

    Treat each interval between replies as indivisible except the selected
    job's interval. A None finish has no reply and creates no boundary.
    """
    if (len(finishes) != len(due) or not 0 <= job < len(finishes)
            or finishes[job] is None or type(fee) is not int or fee < 0):
        raise ValueError("invalid pause inputs")
    replies = sorted((end, i) for i, end in enumerate(finishes) if end is not None)
    original = sum(1 << i for end, i in replies if end <= due[i])
    work = []
    previous = 0
    for end, i in replies:
        if i == job:
            position = len(work)
            begin = previous
        work.append((end - previous, i))
        previous = end

    best = (0, 0, -1)
    # Ascending cut and chronological insertion order break ties.
    for cut in sorted(cuts):
        if type(cut) is not int or not begin <= cut <= finishes[job]:
            raise ValueError("cut outside selected job")
        prefix = work[:position] + [(cut - begin, None), (fee, None)]
        resume = [(fee, None), (finishes[job] - cut, job)]
        for slot in range(position + 1, len(work)):
            segments = prefix + work[position + 1:slot + 1] + resume + work[slot + 1:]
            clock = timely = 0
            for duration, i in segments:
                clock += duration
                if i is not None and clock <= due[i]:
                    timely |= 1 << i
            if clock != previous + 2 * fee:
                raise AssertionError("pause changed total work")
            if original & ~timely:
                continue
            recovered = timely & wait & ~original
            if recovered.bit_count() > best[0].bit_count():
                best = recovered, cut, work[slot][1]
    return best
