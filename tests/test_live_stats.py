"""Fixed denominators, paired IDs and the development noise threshold."""

import unittest

from cohortguard.temporal_audit import AuditError
from scripts.live_inputs import registry
from scripts.live_stats import summarize


def panel():
    rows = []
    for spec in registry():
        changes = len(spec["changes"])
        rows.append(dict(spec, elapsed_ns=100_000 if spec["warmup"] else 100,
                         order="ABCDEF", promised=[0, 1, 2], protected=[0, 1],
                         stored=list(range(6)), timely=[0, 2], strict=[0, 2],
                         retried=[], recovered=[], canceled=[], denied=0, read_denied=0,
                         choices=6, switches=0, label2=1, overlaps=changes, crossed=0,
                         publish_lag_ns=[3] * changes, return_lag_ns=[1] * changes))
    return rows


class LiveStatsTests(unittest.TestCase):
    def test_rescues_compare_ids_in_each_matched_pair(self):
        rows = panel()
        rows[5].update(order="BACDEF", timely=[1], strict=[1], elapsed_ns=101)
        result = summarize(list(reversed(rows)))
        pair = result["reserve_minus_control"]["priced"]
        self.assertEqual(pair["rescued_ids"], [[0, 0, 1]])
        self.assertEqual(pair["displaced_ids"], [[0, 0, 0]])
        self.assertEqual((pair["changed_orders"], pair["missed_protected_delta"],
                          pair["strict_delta"], pair["elapsed_delta_ns"]["max"]), (1, 0, -1, 1))
        self.assertEqual(result["measured"]["cases"], 200)
        self.assertEqual(result["warmup"]["cases"], 5)
        self.assertEqual(result["by_burst"]["0"]["excluded"], [2])
        self.assertEqual(result["measured"]["elapsed_ns"]["max"], 101)

    def test_limit_inclusive_and_changes_separate(self):
        rows = panel()
        for r in rows:
            if r["repeat"] == 0:
                r["elapsed_ns"] = 500 if r["changes"] else 106
        result = summarize(rows)
        self.assertEqual(result["noise"]["unchanged"]["p90"], 0.06)
        self.assertEqual(result["noise"]["changed"]["p90"], 4)
        self.assertEqual(result["status"], "complete")
        for r in rows:
            if r["elapsed_ns"] == 106:
                r["elapsed_ns"] += 1
        noisy = summarize(rows)
        self.assertEqual(noisy["status"], "inconclusive")
        self.assertEqual(noisy["measured"]["offered"], 1200)

    def test_reject_partial_duplicate_and_changed_promises(self):
        rows = panel()
        with self.assertRaises(AuditError):
            summarize(rows[1:])
        with self.assertRaises(AuditError):
            summarize(rows + rows[:1])
        rows[-1]["protected"] = []
        with self.assertRaises(AuditError):
            summarize(rows)

    def test_strict_recovery_and_coverage(self):
        rows = panel()
        for r in rows:
            r["overlaps"] = 0
        rows[-1].update(retried=[1, 2], recovered=[1, 2])
        result = summarize(rows)
        self.assertEqual(result["status"], "inconclusive")
        self.assertEqual(result["measured"]["strict_recoveries"], 1)
