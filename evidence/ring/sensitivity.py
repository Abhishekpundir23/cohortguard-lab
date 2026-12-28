"""Post-hoc decomposition of the saved grid. Never reselect on later events."""

from collections import Counter
from fractions import Fraction
import gzip
import json
from pathlib import Path


def contrast(row, stats):
    tables, choices = row["scores"], row["choices"]
    mix = ("mix0", "mix1", "mix2")
    modeled = [{a: sum(v[:9]) for a, v in table.items()} for table in tables]
    full = sum(max(t.values()) for t in modeled)
    shared = max(sum(t[a] for t in modeled) for a in modeled[0])
    mix_full = sum(max(t[a] for a in mix) for t in modeled)
    mix_shared = max(sum(t[a] for t in modeled) for a in mix)
    stats["pairs"] += 1
    stats["informed"] += full
    stats["restricted"] += shared
    stats["mix_only"] += mix_full
    stats["common_mix_only"] += mix_shared
    stats["mix_disjoint"] += mix_full > mix_shared
    stats["all_disjoint"] += full > shared
    stats["gain_only_when_resets_available"] += full > shared and mix_full == mix_shared
    stats["gain_only_when_resets_excluded"] += full == shared and mix_full > mix_shared
    if full > shared:
        best = [[a for a in t if t[a] == max(t.values())] for t in modeled]
        if all(len(options) == 1 for options in best):
            resets = sum(options[0].startswith("clean") for options in best)
            stats[f"strict_switch_with_{resets}_resets"] += 1
    for h, table in enumerate(tables):
        action = choices["informed"][h]
        if sum(table[choices["mix_only"][h]][:9]) != max(modeled[h][a] for a in mix):
            raise ValueError("mix-only option missed a better mix")
        diff = [x - y for x, y in zip(table[action], table[choices["next_use"][h]], strict=True)]
        stats["no_change_delta"] += diff[0]
        stats["no_change_wins"] += diff[0] > 0
        stats["no_change_losses"] += diff[0] < 0
        stats["withdrawal_delta"] += sum(diff[1:9])
        stats["late_delta"] += sum(diff[9:])


def analyze(path):
    groups = {3: Counter(), 4: Counter()}
    with gzip.open(path, "rt", encoding="utf-8") as rows:
        for line in rows:
            row = json.loads(line)
            contrast(row, groups[len(row["jobs"])])
    pooled = Counter()
    for counts in groups.values():
        # Counter addition drops negative values. Preserve signed margins.
        pooled.update(counts)
    # Compare the frozen rule to next use. With probability p withdraw
    # uniformly over the eight modeled changes, otherwise make no change.
    unchanged, changed = pooled["no_change_delta"], Fraction(pooled["withdrawal_delta"], 8)
    late = Fraction(pooled["late_delta"], 4)
    if not (late < unchanged < 0 < changed):
        raise ValueError("the reported break-even example no longer applies")
    return dict(by_length=groups, pooled=pooled, versus_next_use=dict(
        modeled_change_break_even=str(-unchanged / (changed - unchanged)),
        later_change_break_even=None))


if __name__ == "__main__":
    print(json.dumps(analyze(Path(__file__).with_name("rows.jsonl.gz")), indent=2, sort_keys=True))
