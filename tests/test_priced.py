"""Calibrated planning and independent checks of the delivered effect set."""

import json
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
import unittest

from cohortguard.temporal_audit import AuditError
from scripts.priced_fixture import execute
from scripts.priced_inputs import RULES, registry
from scripts.priced_oracle import choices, evaluate, points
from scripts.priced_policy import SINGLE, VIEWS, choose, dispatch, floor_gain, path, price, work
from scripts.priced_replay import percentile, verify_case
from scripts.priced_screen import transitions
from scripts.route_fixture import intake
from scripts.route_inputs import PRIMARY, STRESS, development

P = dict(V=30_000_000, D4=46_000_000, D6=54_000_000, D8=62_000_000,
         store=8_000_000, publish=5_000_000, deny=1_000_000)


class DecisionTests(unittest.TestCase):
    def test_disjoint_cohorts_and_repeats(self):
        pilot, comparison = registry(True), registry()
        self.assertEqual((len(pilot), len(comparison)), (40, 600))
        self.assertTrue({s["index"] for s in pilot}.isdisjoint(s["index"] for s in comparison))
        for offset in range(0, len(comparison), len(RULES)):
            group = comparison[offset:offset + len(RULES)]
            self.assertEqual({s["rule"] for s in group}, set(RULES))
            self.assertEqual(len({(s["index"], tuple(s["changes"]), s["repeat"]) for s in group}), 1)

    def test_nearest_rank(self):
        self.assertEqual(percentile([10, 1, 3, 4], 50), 3)
        self.assertEqual(percentile(range(1, 31), 90), 27)

    def test_intermediate_deadline_loss_invisible_at_endpoints(self):
        # E meets its deadline at delays 0 and 12 but loses its place at 6.
        jobs = [("Y", 6, 53), ("Y", 8, 56), ("X", 6, 44), ("X", 4, 36),
                ("X", 6, 53), ("Y", 6, 33)]
        p = dict(V=3, D4=6, D6=7, D8=8, store=2, deny=1, publish=1)
        history = ("VX",)
        intervals = list(path(jobs, SINGLE[1], history, p, 12))
        self.assertEqual(intervals, [(0, 59), (2, 55), (6, 39), (8, 7), (11, 19)])
        self.assertIsNone(floor_gain(jobs, SINGLE[1], [(p, history, 16)], 12))
        self.assertTrue(floor_gain(jobs, SINGLE[1], [(p, history, 16)], 5) > 0)

    def test_each_tick_matches_both_implementations(self):
        rng = Random(1729)
        for n in range(45):
            jobs = [(rng.choice("XY"), rng.choice((4, 6, 8)), rng.randint(16, 72))
                    for _ in range(6)]
            prices = {key: rng.randint(1, 6) for key in P}
            plan = SINGLE[n % 6]
            history = (PRIMARY + STRESS)[n % 10]
            start = price(jobs, plan, prices) + len(history) * prices["publish"]
            brute = [(t, evaluate(jobs, plan, history, prices, start + t)[1]) for t in range(25)]
            self.assertEqual(transitions(path(jobs, plan, history, prices, 24)), transitions(brute))
            self.assertEqual(transitions(points(jobs, plan, history, prices, 24).items()),
                             transitions(brute))

    def test_budget_can_change_selection(self):
        jobs = list(development())[2]
        self.assertEqual(choose(jobs, "guard", [P] * 3, 1000), SINGLE[0])
        self.assertEqual(choose(jobs, "guard", [P] * 3, 50_000_000), VIEWS)
        with self.assertRaises(ValueError):
            choose(jobs, "bad", [P] * 3, 1000)

    def test_decisions_and_schedules_independent(self):
        for index in (2, 55, 57, 61):
            jobs = list(development())[index]
            profiles = [dict(P, V=28_000_000), P, dict(P, D8=70_000_000)]
            oracle = choices(jobs, profiles, 100_000)
            for rule, plan in oracle.items():
                self.assertEqual(choose(jobs, rule, profiles, 100_000), plan)
                for history in PRIMARY + STRESS:
                    observed = 217_000_000
                    predicted = dispatch(jobs, work(jobs, plan, history, P), observed)
                    self.assertEqual(predicted[:2], evaluate(jobs, plan, history, P, observed)[:2])


class BrokerTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name) / "case"

    def sample(self, rule="guard", changes=("VX",), budget=0):
        config = dict(profiles=[P] * 3, budget=budget)
        spec = dict(case="case", rule=rule, changes=list(changes), jobs=list(development())[2],
                    index=2, block=0, repeat=0)
        execute(self.directory, spec, intake(spec, small=True)[0], config, True)
        return spec, config

    def test_expired_choice_is_charged_and_does_not_switch(self):
        spec, config = self.sample()
        row = verify_case(self.directory, spec, config, True)
        self.assertEqual(row["proposal"], SINGLE[0])
        self.assertEqual(row["plan"], VIEWS)
        self.assertTrue(row["over"])
        self.assertGreaterEqual(row["costs_ns"]["choose"], row["selection_ns"])
        self.assertGreater(row["selection_ns"], 0)
        self.assertEqual(row["counts"]["via_retry"], 3)

    def test_loss_of_common_data_blocks_fixed_routes(self):
        spec, config = self.sample("fixed", ["VX", "DATA"])
        row = verify_case(self.directory, spec, config, True)
        self.assertEqual(row["allowed"], 0)
        self.assertEqual(row["counts"]["source_revoked"], 6)

    def test_full_cost_accounting(self):
        spec, config = self.sample("seven", ["VY"])
        row = verify_case(self.directory, spec, config, True)
        self.assertEqual(row["plan"], SINGLE[0])
        self.assertEqual(row["allowed"], 63)
        self.assertEqual(row["counts"]["via_retry"], 2)
        costs = row["costs_ns"]
        self.assertEqual(sum(call["ns"] for call in row["calls"]), costs["validate"] + costs["attempt"])
        self.assertEqual(sum(row["withdrawals"]), costs["revoke"])

    def test_trace_rejects_bad_price_decision_time_or_effect(self):
        spec, config = self.sample()
        source = self.directory / "trace.json"
        raw = source.read_text()
        for mode in ("clock", "plan", "proposal", "denial", "timestamp", "ticket"):
            record = json.loads(raw)
            if mode == "clock":
                record["decision_end"] = record["dispatch"]
            elif mode == "plan":
                record["events"][1][1] = "DDDDDD"
            elif mode == "proposal":
                record["proposed"] = ["VVVVVV", -1]
            elif mode == "denial":
                next(e for e in record["events"] if "source_revoked" in e)[4] = "committed"
            elif mode == "timestamp":
                record["events"][-1][-1] = record["request"]
            else:
                record["transactions"][0]["ticket"] = False
            source.write_text(json.dumps(record))
            with self.subTest(mode=mode), self.assertRaises(AuditError):
                verify_case(self.directory, spec, config, True)
