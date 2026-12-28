"""Compare entire eligible sets and match service overruns to the same report IDs."""

from collections import Counter
import gzip
import json
from pathlib import Path


def inspect(path):
    counts = Counter()
    with gzip.open(path, "rt", encoding="utf-8") as rows:
        for line in rows:
            row = json.loads(line)
            choices = row["choices"]
            for h, table in enumerate(row["scores"]["nominal"]):
                ref = choices["next_use"][h]
                pick = choices["cover"][h]
                counts["decisions"] += 1
                counts["different_count_choice"] += pick != choices["counts"][h]
                counts["changed_to_restart"] += pick.startswith("clean")
                for a, scores in table.items():
                    if a == ref:
                        continue
                    counts["alternatives"] += 1
                    pairs = list(zip(scores, table[ref], strict=True))
                    eligible = all(c.bit_count() >= r.bit_count() for c, r in pairs)
                    covers = all(c | r == c for c, r in pairs)
                    counts["count_eligible"] += eligible
                    counts["id_eligible"] += covers
                    counts["different_eligibility"] += eligible != covers
                    counts["any_equal_count_swap"] += any(
                        c != r and c.bit_count() == r.bit_count() for c, r in pairs)
                slower = row["scores"]["slower"][h]
                # Link both profiles by the same queue, history, event and ID.
                for c, r, d, b in zip(table[pick], table[ref], slower[pick], slower[ref], strict=True):
                    counts["extra_in_both_profiles"] += ((c & ~r) & (d & ~b)).bit_count()
                    counts["slower_losses_timely_for_both_nominally"] += (b & ~d & c & r).bit_count()
                    counts["slower_losses_new_to_reference"] += (b & ~d & ~r).bit_count()
    return counts


if __name__ == "__main__":
    print(json.dumps(inspect(Path(__file__).with_name("rows.jsonl.gz")), sort_keys=True, indent=2))
