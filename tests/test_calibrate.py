"""Independent replay and descriptive timing checks on small fixtures."""

from collections import defaultdict
from copy import deepcopy
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from cohortguard.temporal_audit import AuditError
from scripts.calibrate_fixture import batch, execute
from scripts.calibrate_inputs import registry
from scripts.calibrate_replay import _matrix, verify, verify_case
from scripts.calibrate_stats import _grouped, _intervals, _pairs, _ticks, _variation, distribution


class PilotTests(unittest.TestCase):
    def test_order_and_population(self):
        cases = registry()
        _matrix(cases)
        self.assertEqual([s["case"] for s in cases], [f"case-{i:03}" for i in range(105)])
        self.assertEqual([s["index"] for s in cases if s["warmup"]], [0] * 5)
        self.assertEqual({s["index"] for s in cases if not s["warmup"]}, {6, 7, 8, 17})
        for key, value in (("index", 1024), ("position", 1), ("warmup", True), ("repeat", 1)):
            with self.subTest(key=key), self.assertRaises(AuditError):
                changed = deepcopy(cases)
                changed[5][key] = value
                _matrix(changed)
        with self.assertRaises(AuditError):
            _matrix(cases[:-1])

    def test_batch_failure_preserves_skips_and_stops(self):
        with tempfile.TemporaryDirectory() as d, patch(
                "scripts.calibrate_fixture.execute", side_effect=RuntimeError) as run:
            directory = Path(d) / "pilot"
            with self.assertRaises(RuntimeError):
                batch(directory, 1)
            run.assert_called_once()
            failure, = json.loads((directory / "failures.json").read_text())
            self.assertEqual(failure["completed"], 0)
            self.assertEqual(failure["remaining"], [s["case"] for s in registry()])
            with self.assertRaises(AuditError):
                verify(directory, 1)
            with self.assertRaises(FileExistsError):
                batch(directory, 1)

    def test_clock_and_failure_checks_precede_replay(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            cases = registry()
            for c in cases:
                (root / c["case"]).mkdir()
            (root / "manifest.json").write_text(json.dumps(dict(cases=cases, state_kib=1)))
            settings = dict(clock=dict(monotonic=True, adjustable=False, resolution=1e-9),
                            pragmas=dict(foreign_keys=1, journal_mode="delete", synchronous=2))
            for errors, adjustable, message in (([{}], False, "incomplete"), ([], True, "clock")):
                settings["clock"]["adjustable"] = adjustable
                (root / "settings.json").write_text(json.dumps(settings))
                (root / "failures.json").write_text(json.dumps(errors))
                with self.assertRaisesRegex(AuditError, message):
                    verify(root, 1)


class TraceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.spec = registry()[10]
        self.case = Path(tmp.name) / self.spec["case"]
        execute(self.case, self.spec, 1)
        self.path = self.case / "timing.json"
        self.timing = json.loads(self.path.read_text())

    def reject(self, data):
        self.path.write_text(json.dumps(data))
        with self.assertRaises(AuditError):
            verify_case(self.case, self.spec, 1)

    def test_recovered_reports(self):
        totals = verify_case(self.case, self.spec, 1)
        self.assertEqual((totals["stored"], totals["denied"], totals["retries"]), (6, 2, 2))
        self.assertEqual(self.timing["pool_bytes"], 8192)

    def test_missing_and_duplicate_spans(self):
        spans = self.timing["spans"]
        for changed in (spans[1:], spans + spans[:1], spans + [["unexpected", "X", 0, 1]]):
            self.reject(dict(self.timing, spans=changed))

    def test_bad_timing_and_refusal_log(self):
        for key, value in (("elapsed_ns", True), ("prepare_ns", -1), ("pool_bytes", 1),
                           ("refusals", []), ("extra", None)):
            with self.subTest(key=key):
                self.reject(dict(self.timing, **{key: value}))

    def test_call_order_and_bounds(self):
        for op in ("choose", "validate", "read", "publish", "record"):
            with self.subTest(op=op):
                changed = deepcopy(self.timing)
                span = next(s for s in changed["spans"] if s[0] == op)
                span[2:] = [0, changed["elapsed_ns"]]
                self.reject(changed)

    def test_invalid_interval(self):
        for bounds in ((2, 1), (False, 0), (-1, 0), (0, self.timing["elapsed_ns"] + 1)):
            changed = deepcopy(self.timing)
            changed["spans"][0][2:] = bounds
            self.reject(changed)

    def test_denied_attempt_cannot_be_counted_as_stored(self):
        path = self.case / "trace.json"
        trace = json.loads(path.read_text())
        denial = next(a for a in trace["actions"] if a[-1] == "source_revoked")
        denial[-1] = "committed"
        path.write_text(json.dumps(trace))
        with self.assertRaises(AuditError):
            verify_case(self.case, self.spec, 1)

    def test_ledger_required_even_for_consistent_timings(self):
        db = sqlite3.connect(self.case / "ledger.sqlite")
        self.addCleanup(db.close)
        with db:
            db.execute("DELETE FROM authority_events WHERE kind = 'commit'")
        with self.assertRaises(AuditError):
            verify_case(self.case, self.spec, 1)


class TimingTests(unittest.TestCase):
    def test_nearest_rank(self):
        self.assertEqual(distribution(range(10, 0, -1)),
                         dict(count=10, min=1, max=10, median=5.5, p90=9))
        self.assertEqual(distribution(range(11))["p90"], 9)
        self.assertIsNone(distribution([])["p90"])

    def test_order_test_requires_all_groups(self):
        for values, expected in (([2], True), ([1], False), ([], None)):
            grouped = _grouped({1: [1], 2: values}, (1, 2))
            self.assertIs(grouped["strictly_increasing"], expected)

    def test_nested_work_and_publish_once(self):
        samples, commits, rebuilds = (defaultdict(list) for _ in range(3))
        spans = [["init", "first", 0, 1], ["choose", "q0-1", 1, 3],
                 ["read", "q0-1", 4, 7], ["publish", "Y", 8, 10],
                 ["regenerate", "q0-1", 3, 13], ["store", "q0-1", 13, 17]]
        timing = dict(spans=spans, prepare_ns=100, elapsed_ns=17)
        choices, planner = _intervals(timing, [[0, 1, 1, 33, "committed"]],
                                      [["X", 1, 4, 15]], samples, commits, rebuilds)
        self.assertEqual((choices, planner), ([2], 3))
        self.assertEqual((dict(commits), dict(rebuilds)), ({}, {1: [8]}))
        self.assertEqual((samples["read"], samples["publish"], samples["commit"]), ([3], [2], [4]))

    def test_weight_by_operation_and_include_tolerance_endpoints(self):
        tick = _ticks([1], {1: [8, 8], 3: [300]}, {1: [64]})
        self.assertEqual(tick["estimates_ns"], dict(original_commit=8, choose=4, regenerate=16))
        self.assertTrue(all(tick["within_factor_two"].values()))
        self.assertFalse(any(_ticks([1], {1: [10]}, {1: [84]})["within_factor_two"].values()))
        with self.assertRaises(AuditError):
            _ticks([1], {1: [0]}, {1: [2]})

    def test_paired_signs(self):
        blocks = {i: dict(margin=10, priced=v) for i, v in enumerate([9, 10, 12, 13])}
        delta = _pairs(blocks, ["priced", "margin"])["priced"]
        self.assertEqual((delta["faster"], delta["tie"], delta["slower"]), (2, 1, 1))
        self.assertEqual(delta["delta_ns"]["median"], -1)

    def test_noise_is_relative_to_each_groups_median(self):
        blocks = {("f", i): dict(margin=v) for i, v in enumerate([9, 10, 10, 11, 20])}
        noise = _variation(blocks, ["margin"])
        self.assertEqual(noise["absolute_relative_deviation"]["p90"], 1)
        self.assertEqual(noise["groups"]["f"]["margin"]["spread"], 1.1)
        blocks["f", 4]["margin"] = 0
        with self.assertRaises(AuditError):
            _variation(blocks, ["margin"])
