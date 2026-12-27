"""Logical placement checks, using 1 KiB per source for the SQLite tests."""

from collections import Counter
import gc
from itertools import permutations
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
import weakref

from cohortguard.temporal_audit import AuditError
from scripts.placement_fixture import Service, examples, execute, registry, save
from scripts.placement_oracle import simulate
from scripts.placement_policy import ACTIONS, Loss, Ready, losses, policies
from scripts.placement_replay import verify, verify_case
from scripts.placement_screen import changes, queues, reconcile, scores


class PolicyTests(unittest.TestCase):
    def test_reload_interval_excludes_the_delayed_deadline_tie(self):
        # Nominal finishes at 14 and 15. With three ticks of delay the
        # first deadline is still met, while the second is crossed.
        ready = Ready(tuple("ABC"), (("A", 1, 17), ("B", 1, 17)), 11)
        self.assertEqual([loss.reload for loss in losses(ready)], [1, 1])
        self.assertEqual(losses(examples()["three"]), (Loss(1, 1), Loss(1, 3)))

    def test_bad_queue_rejected(self):
        for jobs in [(("A", 1, 17),), (("A", 1, 16), ("B", 1, 15)),
                     (("B", 0, 15), ("A", 1, 16)), (("C", 1, 16), ("B", 2, 19))]:
            with self.assertRaises(ValueError):
                Ready(tuple("ABC"), jobs, 11)

    def test_separating_choices_depend_on_ready_jobs_only(self):
        for names in permutations("ABC"):
            a, b, _ = names
            ready = Ready(names, ((a, 1, 17), (a, 1, 18), (b, 1, 18)), 11)
            chosen = policies(ready)
            self.assertEqual(chosen["both"], "mix0")
            for rule in ("most_work", "most_jobs", "tightest", "next_use", "no_collateral"):
                self.assertEqual(chosen[rule], "mix1")
            # One decision faces both a gain and a loss on mirrored events.
            outcome = scores(ready)
            self.assertEqual((outcome["mix0"][1], outcome["mix1"][1]), (3, 4))
            self.assertEqual((outcome["mix0"][2], outcome["mix1"][2]), (5, 2))
            self.assertEqual((outcome["mix0"][9], outcome["mix1"][9]), (4, 5))

    def test_fourth_report_breaks_reload_first_equivalence(self):
        ready = examples()["four"]
        self.assertEqual(losses(ready), (Loss(2, 1), Loss(1, 4)))
        selected = policies(ready)
        self.assertEqual((selected["both"], selected["reload_first"]), ("mix0", "mix1"))
        by_action = scores(ready)
        self.assertEqual(sum(by_action["mix0"][:7]) - sum(by_action["mix1"][:7]), 1)
        self.assertEqual(sum(by_action["mix0"][7:]) - sum(by_action["mix1"][7:]), -2)

    def test_direct_counts_match_independent_transitions_on_all_canonical_queues(self):
        for length, expected in ((3, 11520), (4, 9240)):
            count = 0
            for ready in queues(tuple("ABC"), length):
                results = scores(ready)
                reconcile(ready, results)
                choices = policies(ready)
                self.assertEqual(choices["no_collateral"], choices["next_use"])
                self.assertEqual(choices["reload_only"], choices["next_use"])
                if length == 3:
                    self.assertEqual(choices["both"], choices["reload_first"])
                count += 1
            self.assertEqual(count, expected)

    def test_projection_mismatch_stops_screen(self):
        ready = examples()["three"]
        wrong = scores(ready)
        wrong["mix0"] = (0,) * 10
        with self.assertRaisesRegex(ValueError, "projection mismatch"):
            reconcile(ready, wrong)

    def test_realized_event_is_not_a_policy_input(self):
        # Grouping by action saves duplicate deterministic evaluations.
        for family in examples():
            cases = [c for c in registry() if c["family"] == family]
            self.assertEqual(len(cases), 40)
            self.assertEqual(Counter(c["action"] for c in cases), {a: 10 for a in ACTIONS})
            choices = []
            for c in cases:
                ready = Ready(tuple(c["names"]), tuple(map(tuple, c["jobs"])), c["focus_deadline"])
                choices.append(policies(ready))
            self.assertTrue(all(c == choices[0] for c in choices))
            self.assertEqual(len(set(changes(ready.names))), 10)


class FixtureTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)

    def run_case(self, index):
        spec = registry()[index]
        case = self.path / spec["case"]
        execute(case, spec, 1)
        return case, spec

    def test_clock_does_not_retain_previous_worker_inputs(self):
        enabled = gc.isenabled()
        gc.disable()
        try:
            service = Service(self.path, registry()[0], 1)
            service.report("warm0", "A", 1, 4, 0, True)
            sample = weakref.ref(service.inputs[0]["A"])
            clock = service.controller.clock
            del service
            self.assertEqual(clock(), 4)
            self.assertIsNone(sample())
        finally:
            if enabled:
                gc.enable()

    def test_full_small_batch_and_missing_case(self):
        save(self.path / "manifest.json", dict(cases=registry(), state_kib=1))
        for spec in registry():
            execute(self.path / spec["case"], spec, 1)
        result = verify(self.path)
        self.assertEqual([result[k] for k in ("cases", "offered", "stored", "credited", "repairs",
                                              "repair_stored", "repair_credited")],
                         [80, 520, 432, 311, 6, 6, 0])
        self.assertEqual(result["timing"]["read_revoked"], 2)
        (self.path / "case-000").rename(self.path / "missing")
        with self.assertRaises(AuditError):
            verify(self.path)

    def test_collateral_denial_preserves_original_effect_id(self):
        case, spec = self.run_case(9)
        outcome = verify_case(case, spec, 1)
        self.assertEqual(outcome["repair_stored"], 1)
        self.assertEqual(outcome["repair_credited"], 0)
        with sqlite3.connect(case / "ledger.sqlite") as db:
            pairs = db.execute("SELECT artifact_id, source_count FROM escrow_artifacts "
                               "WHERE job_id='C' ORDER BY artifact_id").fetchall()
            releases = db.execute("SELECT effect_id, artifact_id FROM escrow_effects "
                                  "WHERE effect_id='focus'").fetchall()
        self.assertEqual(pairs, [("focus-0", 2), ("focus-1", 1)])
        self.assertEqual(releases, [("focus", "focus-1")])

    def test_replay_rejects_altered_ack_origin_and_charge(self):
        case, spec = self.run_case(9)
        path = case / "trace.json"
        original = path.read_bytes()
        for field in ("ack", "origins"):
            trace = json.loads(original)
            focus = trace["reports"][2]
            if field == "ack":
                focus["ack"] = 11
            else:
                focus["attempts"][0]["origins"] = ["C"]
            path.write_text(json.dumps(trace))
            with self.assertRaises(AuditError):
                verify_case(case, spec, 1)
        path.write_bytes(original)
        with sqlite3.connect(case / "ledger.sqlite") as db:
            db.execute("UPDATE jobs SET bytes_used=bytes_used+1 WHERE job_id='A'")
        with self.assertRaises(AuditError):
            verify_case(case, spec, 1)

    def test_withdrawal_wins_a_tie_with_a_reply(self):
        ready = examples()["three"]
        replies = simulate(ready.names, ready.jobs, ready.focus_deadline, "mix1", ("A", 15))
        self.assertEqual(replies[3][1:4], ("stored", 14, True))
        self.assertEqual(replies[4][1:4], ("required_revoked", None, False))
