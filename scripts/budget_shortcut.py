"""Post-hoc sufficient condition for keeping farthest next use without simulation.

This shortcut only applies to the six-job, three-home, cyclic-read fixture.
A failed precheck says nothing about which option is best.
"""

import argparse
from collections import Counter
import gzip
import json
from pathlib import Path

from .budget_policy import choose
from .budget_queues import queues
from .ring_policy import CLEAN, preferences, rotations


def exclusion(ready, old):
    """For each alternative, exhibit a lost ID on an allowed branch or abstain.

    These witnesses show infeasibility. They need not be the first failure
    in the frozen enumeration, unlike choose()'s rejection records.
    """
    if len(ready.jobs) != 6 or tuple(old) not in rotations(ready.names):
        raise ValueError("expected six reports and a cyclic history")
    if not 27 <= ready.focus_deadline < 31:
        return None

    order = preferences(ready)
    ref = int(order[0][-1])
    homes = ready.names[:3]
    if ready.focus_deadline == 27:
        reset_loss = ("nominal", 0, 3)  # C would finish at 28.
    else:
        # In the unchanged branch, restarting any slot costs one tick
        # immediately. Even the latest reload costs three more starting
        # with the first use of the reference home.
        finish, delay = 29, 1
        for i, (source, passes, due) in enumerate(ready.jobs):
            if source == homes[ref]:
                delay = 4
            finish += passes
            slack = due - finish
            if 0 <= slack <= delay:
                # At exact equality, a single extra pass leaves the warm
                # reference on time and puts even the best reset over.
                reset_loss = (f"q{i}" if slack == delay else "nominal", 0, 4 + i)
                break
        else:
            return None

    # Every other two-origin set includes the sole home missing from the
    # reference's two. Withdrawing it during C forces both to retry at 31.
    missing, = set(homes) - {homes[ref], old[ref]}
    event = 1 + ready.names.index(missing)  # tick 25 in grant order, after unchanged
    witnesses = {action: ("nominal", event, 3) for action in order[1:3]}
    witnesses.update(dict.fromkeys(CLEAN, reset_loss))
    return witnesses


def place(ready, old):
    if exclusion(ready, old) is not None:
        return preferences(ready)[0]
    return choose(ready, old)[0]


def check_archive(archive):
    """Validate every exclusion against independently simulated report sets."""
    result = Counter()
    with gzip.open(archive, "rt", encoding="utf-8") as file:
        for index, (ready, line) in enumerate(zip(queues(), file, strict=True)):
            row = json.loads(line)
            if row["index"] != index:
                raise ValueError("wrong input order")
            for h, old in enumerate(rotations(ready.names)):
                result["decisions"] += 1
                if place(ready, old) != row["choices"]["budget"][h]:
                    raise ValueError("precheck changed a choice")
                proof = exclusion(ready, old)
                if proof is None:
                    result["remaining_forecasts"] += row["work"][h]["forecasts"]
                    continue
                result["skipped_decisions"] += 1
                result["avoided_forecasts"] += row["work"][h]["forecasts"]
                result["due_" + str(ready.focus_deadline)] += 1
                ref = row["choices"]["next_use"][h]
                if set(proof) != set(preferences(ready)) - {ref}:
                    raise ValueError("missing alternative")
                for action, (profile, i, bit) in proof.items():
                    table = row["scores"][profile][h]
                    if not table[ref][i] & ~table[action][i] & (1 << bit):
                        raise ValueError("predicted loss absent from saved outcomes")
                    result["verified_exclusions"] += 1
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    print(json.dumps(check_archive(parser.parse_args().archive), indent=2, sort_keys=True))
