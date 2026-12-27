"""Accounting checks using fabricated outcomes. No workload is rerun."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from cohortguard.temporal_audit import AuditError
from scripts import baseline_analysis as analysis


def failure(index):
    return dict(case=f"matrix-{index:03}", offered=8, credited=0, status="failed", reason="timeout")


def summary(*rows):
    return dict(mode="matrix", planned=108, cases=list(rows))


class AnalysisTests(unittest.TestCase):
    def test_pairing_tracks_the_rotated_case_names(self):
        blocks = list(analysis.blocks())
        self.assertEqual(len(blocks), 36)
        for index, (block, arms) in enumerate(blocks):
            offset = (3 - block["repeat"]) % 3
            self.assertEqual(arms["reactive"][0], f"matrix-{3 * index + offset:03}")
            self.assertEqual(len(arms["affinity"][1]["offers"]), 8)
        self.assertEqual(blocks[-1][0], dict(repeat=2, engine="fork", order="ABCABCAB", profile="AB"))

    def test_pair_sign_and_outcomes(self):
        def paired(a, b):
            arms = {policy: dict(case=policy, status="ok", credited=value, confirmed=5)
                    for policy, value in zip(analysis.POLICIES, (a, b, 0))}
            return next(analysis.pair({}, arms))
        rows = [paired(4, 1), paired(2, 2), paired(1, 2)]
        self.assertEqual([r["credited_delta"] for r in rows], [3, 0, -1])
        self.assertEqual([r["confirmed_delta"] for r in rows], [0, 0, 0])
        self.assertEqual(analysis.compare(rows), dict(blocks=3, unpaired=0, with_failure=0,
                                                     wins=1, ties=1, losses=1, paired_delta=2))

    def test_failed_arms_are_scored_but_missing_arms_are_unpaired(self):
        cases, offers, changes, pairs = analysis.records(None, summary(failure(0), failure(1)))
        self.assertEqual((len(cases), len(offers), len(changes), len(pairs)), (108, 864, 0, 108))
        self.assertEqual(pairs[0]["credited_delta"], 0)
        self.assertIsNone(pairs[0]["confirmed_delta"])
        self.assertIsNone(pairs[1]["credited_delta"])
        self.assertEqual(analysis.compare(pairs)["unpaired"], 107)
        self.assertEqual(analysis.compare(pairs)["with_failure"], 3)
        counts = analysis.totals(offers)
        self.assertEqual((counts["failed"], counts["missing"], counts["admitted"]), (16, 848, 0))

    def test_invalid_rows_and_separate_checks_cannot_enter(self):
        for saved in (summary(failure(0), failure(0)), summary(failure(108)),
                      summary(dict(failure(0), credited=1)), dict(summary(), mode="checks")):
            with self.subTest(saved=saved), self.assertRaises(AuditError):
                analysis.records(None, saved)

    def test_repair_attempts_are_not_necessarily_stored_or_timely(self):
        stored = dict(disposition="stored", repaired=1, confirmed=1, credited=0,
                      timing="on_time", relation="unresolved_at_trigger")
        late = dict(stored, timing="late", confirmed=0, relation="clear")
        canceled = dict(stored, disposition="required_revoked", timing="canceled", confirmed=0)
        result = analysis.totals([stored, late, canceled])
        self.assertEqual([result[key] for key in ("repairs", "repairs_stored", "repairs_confirmed",
                                                   "repairs_credited", "unresolved_at_trigger")],
                         [3, 2, 1, 0, 1])

    def test_measurements_bind_to_the_offer_and_preserve_all_repair_time(self):
        with tempfile.TemporaryDirectory() as temp:
            data = Path(temp) / "case/data"
            data.mkdir(parents=True)
            recipe = dict(task_id="r0", source="C", arrival=1, deadline=90)
            score = dict(task_id="r0", source="C", disposition="stored", repaired=True,
                         confirmed=True, credited=True, timing="on_time", relation="clear", ack_ns=70)
            row = dict(offered=1, admitted=1, stored=1, confirmed=1, credited=1, repairs=1)
            result = dict(summary=row, audit=dict(events=12), operation_counts=dict(reset=1),
                          resources=dict(cpu_total_usec=750, cpu_delta_usec=600, memory_peak_bytes=500,
                                         pids_peak=None, memory_events_delta=dict(max=0), cpu_stat_delta={}),
                          serial_cost_ns=dict(policy=3), offers=[score], changes={})
            decision = dict(task_id="r0", view_ns=5, selected_ns=8, action="reuse", visible=1,
                            attempts=[dict(steps=[dict(end_ns=19)]),
                                      dict(steps=[dict(begin_ns=20, end_ns=23),
                                                  dict(begin_ns=30, end_ns=70)])])
            raw = dict(arrivals=[dict(task_id="r0", dispatched_ns=4)], decisions=[decision],
                       setup_ns=10, shutdown_begin_ns=80, shutdown_end_ns=91)
            (data / "results.json").write_text(json.dumps(result))
            (data / "observations.json").write_text(json.dumps(raw))
            read = analysis._measured
            case, (offer,), _ = read(Path(temp), "case", dict(offers=[recipe]), row, {})
            self.assertEqual((case["reset_count"], case["shutdown_ns"], case["service_ns"]), (1, 11, 91))
            self.assertEqual(offer["denial_ns"], 19)
            self.assertEqual((offer["dispatch_lag_ns"], offer["policy_ns"], offer["repair_ns"]), (3, 3, 50))
            with self.assertRaisesRegex(AuditError, "wrong offer binding"):
                read(Path(temp), "case", dict(offers=[dict(recipe, source="A")]), row, {})

    def test_partial_export_retains_unresolved_blocks_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(analysis, "batch", return_value=summary(failure(0))):
            out = Path(temp) / "out"
            self.assertEqual(analysis.main([temp, str(out)]), 1)
            self.assertEqual(len((out / "offers.csv").read_text().splitlines()), 865)
            self.assertEqual(len((out / "comparisons.csv").read_text().splitlines()), 61)
            with self.assertRaises(FileExistsError):
                analysis.main([temp, str(out)])

    def test_replay_failure_writes_nothing(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(analysis, "batch", side_effect=AuditError("bad")):
            out = Path(temp) / "out"
            with self.assertRaises(AuditError):
                analysis.main([temp, str(out)])
            self.assertFalse(out.exists())
