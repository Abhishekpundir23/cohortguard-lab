"""Frozen pairs, event matching and repeatability limits for the writer trial."""

import unittest

from cohortguard.temporal_audit import AuditError
from scripts.writer_inputs import registry
from scripts.writer_stats import GRANT, SERVICE, summarize


def panel():
    rows = []
    for spec in registry():
        count = len(spec["changes"])
        fifo = spec["mode"] == "fifo"
        lag = ([10, 20] if fifo else [14, 19])[:count]
        grants = [dict(dict.fromkeys(GRANT, 0), dispatch=t - 1, notify=1, total=t,
                       passed=0 if fifo else 1) for t in lag]
        service = [dict(dict.fromkeys(SERVICE, 0), execute=1, total=1) for _ in range(6)]
        rows.append(dict(spec, elapsed_ns=10_000 if spec["warmup"] else 100,
                         promised=[0, 1, 2], protected=[0, 1], order="ABCDEF",
                         stored=list(range(6)), strict=[0, 2], timely=[0, 2],
                         recovered=[], retried=[], denied=0, read_denied=0, canceled=[],
                         choices=6, switches=0, label2=1, overlaps=count, crossed=0,
                         publish_lag_ns=lag, return_lag_ns=[t - 1 for t in lag],
                         unseen=count, after_last=count, grant=grants, service=service))
    return rows


class WriterStatsTests(unittest.TestCase):
    def test_ordinal_matching_and_overhead(self):
        summary = summarize(reversed(panel()))
        self.assertEqual(summary["status"], "complete")
        self.assertEqual(summary["measured"]["cases"], 96)
        self.assertEqual(summary["measured"]["elapsed_ns"]["max"], 100)
        self.assertEqual(summary["warmup"]["cases"], 2)
        native = summary["modes"]["native"]
        self.assertEqual(native["passed"], 60)
        self.assertEqual(native["grants_passed"], 60)
        self.assertEqual(native["unseen"], 60)
        self.assertEqual(native["no_visible_change_cases"], 36)
        self.assertEqual(native["grant_ns"]["notify"]["median"], 1)
        self.assertEqual(native["service_ns"]["execute"]["count"], 288)
        pair = summary["fifo_minus_native"]
        self.assertEqual((pair["earlier"], pair["later"], pair["tied"]), (36, 24, 0))
        by_event = pair["publish_lag_delta_by_ordinal_ns"]
        self.assertEqual((by_event["1"]["median"], by_event["2"]["median"]), (-4, 1))
        self.assertEqual(summary["by_burst"]["0"]["modes"]["native"]["grant_ns"]["entry"]["count"], 0)

    def test_id_turnover_when_totals_match(self):
        rows = panel()
        change = next(r for r in rows if r["mode"] == "fifo" and not r["warmup"])
        change.update(strict=[1], timely=[1], order="BACDEF", elapsed_ns=120)
        pair = summarize(rows)["fifo_minus_native"]
        self.assertEqual((pair["pairs"], pair["changed_orders"]), (48, 1))
        self.assertEqual(pair["rescued_ids"], [[0, 0, 1]])
        self.assertEqual(pair["displaced_ids"], [[0, 0, 0]])
        self.assertEqual(pair["missed_protected_delta"], 0)
        self.assertEqual(pair["strict_delta"], -1)
        self.assertEqual(pair["elapsed_delta_ns"]["max"], 20)

    def test_per_mode_noise_can_fail_independently(self):
        rows = panel()
        # Two deviations out of 12 unchanged FIFO cases. Combined p90 is still zero.
        affected = [r for r in rows if r["mode"] == "fifo" and not r["changes"] and r["repeat"] == 0]
        for t, expected in ((106, "complete"), (107, "inconclusive")):
            for row in affected:
                row["elapsed_ns"] = t
            summary = summarize(rows)
            self.assertEqual(summary["noise"]["pooled"]["unchanged"]["p90"], 0)
            self.assertEqual(summary["status"], expected)
            self.assertEqual(summary["measured"]["cases"], 96)

    def test_both_modes_need_overlap(self):
        rows = panel()
        for row in rows:
            if row["mode"] == "native":
                row["overlaps"] = 0
        result = summarize(rows)
        self.assertFalse(result["checks"]["service_overlap"])
        self.assertEqual(result["status"], "inconclusive")

    def test_invalid_panel_and_transaction_evidence(self):
        rows = panel()
        with self.assertRaises(AuditError):
            summarize(rows[:-1])
        with self.assertRaises(AuditError):
            summarize(rows + rows[:1])
        rows[-1]["protected"] = []
        with self.assertRaises(AuditError):
            summarize(rows)
        rows = panel()
        grant = next(r["grant"][0] for r in rows if r["mode"] == "fifo" and r["grant"])
        grant["passed"] = 1
        with self.assertRaises(AuditError):
            summarize(rows)
        grant.update(passed=0, entry=1)
        with self.assertRaises(AuditError):
            summarize(rows)
