from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
import unittest

from cohortguard.temporal_audit import AuditError
from scripts.pause_conformance import MODES, execute, schedule
from scripts.pause_oracle import oracle
from scripts.pause_replay import evaluate
from scripts.pause_window import CALLS, deletion, partition, project, slot, timely, window
from scripts.route_fixture import intake
from scripts.route_replay import STAGES


def ticket(a, lane="service"):
    return dict(lane=lane, **dict(zip(STAGES, range(a, a + 8), strict=True)))


def early_trace():
    events = [[kind, 1, 1, "D", None, 10 * k, 10 * k + 9] for k, kind in enumerate(CALLS, 1)]
    return dict(events=events, launches=[[1, 9, False]], request=2, settled=47,
                transactions=[ticket(e[-2] + 1) for e in events if e[0] != "compute"])


class PartitionTests(unittest.TestCase):
    def test_exact_clip_gaps_and_concurrent_publisher(self):
        event = ["compute", 1, 1, "D", 73, 19, 23]
        totals, location, flags = partition(12, 27, [event], [ticket(10), ticket(17, "grant"), ticket(25)])
        self.assertEqual(location, "begin")
        self.assertFalse(flags["in_transaction"])
        self.assertEqual(totals["compute"], 4)
        self.assertEqual(totals["other"], 4)
        self.assertEqual(sum(totals.values()), 15)
        self.assertEqual([totals[k] for k in ("admission", "open", "begin", "commit")], [1] * 4)

    def test_no_double_counting(self):
        with self.assertRaises(AuditError):
            partition(0, 20, [], [ticket(3), ticket(7)])
        with self.assertRaises(AuditError):
            partition(0, 20, [], [dict(ticket(1), admit=0)])

    def test_compute_and_writer_have_distinct_boundaries(self):
        t = early_trace()
        w = window(t)
        self.assertEqual(w["location"], "compute")
        self.assertEqual(w["cuts_ns"]["compute"], [45])
        self.assertEqual(w["cuts_ns"]["writer"], [48, 58, 68])
        t["settled"] = 40
        self.assertEqual(window(t)["cuts_ns"]["boundary"], [38, 48, 58, 68])
        t["settled"] = 49
        self.assertEqual(window(t)["cuts_ns"]["compute"], [])
        t["settled"] = 55
        self.assertTrue(window(t)["flags"]["in_transaction"])
        self.assertEqual(window(t)["cuts_ns"]["writer"], [58, 68])

    def test_inside_final_call_and_reply_tie(self):
        t = early_trace()
        t["settled"] = 75
        self.assertEqual(window(t)["cuts_ns"]["boundary"], [])
        t["settled"] = 79
        self.assertIsNone(window(t))
        t["settled"] = 40
        t["launches"].append([1, 11, False])
        with self.assertRaises(AuditError):
            window(t)


class PauseTests(unittest.TestCase):
    def test_deletion_cannot_cost_the_deferred_customer_a_deadline(self):
        ends, due = [20, 50, None], [49, 41, 100]
        self.assertEqual(deletion(ends, due, 0, [11], 2), 2)
        self.assertEqual(slot(ends, due, 0, [11], 2, 0), (0, 0, -1))
        due[0] = 50
        self.assertEqual(slot(ends, due, 0, [11], 2, 0), (2, 11, 1))

    def test_both_charges_and_urgent_suffix(self):
        ends, due = [20, 30, 40, 50], [54, 23, 90, 52]
        choice = slot(ends, due, 0, [11, 13], 2, 2)
        self.assertEqual(choice, (2, 11, 3))
        self.assertEqual(project(ends, 0, choice, 2), [54, 23, 33, 43])
        self.assertEqual(slot(ends, due, 0, [11], 2, 2, first_only=True), (0, 0, -1))
        self.assertEqual(slot(ends, due, 0, [11], 2, 3), (0, 0, -1))

    def test_late_blocker_and_denied_job(self):
        ends, due = [40, None, 10, 30], [34, 10, 9, 40]
        choice = slot(ends, due, 2, [1], 15, 1)
        self.assertEqual(choice, (1, 1, 0))
        shifted = project(ends, 2, choice, 1)
        self.assertEqual(shifted, [32, None, 42, 22])
        self.assertEqual(timely(shifted, due), 9)

    def test_empty_or_too_late(self):
        self.assertEqual(evaluate([7, 10], [20, 8], 0, [], 3), dict(deletion=0, moves={}))
        self.assertFalse(slot([4, 7], [10, 6], 0, [3], 2, 1)[0])
        self.assertFalse(deletion([4, 7], [3, 8], 0, [1], 3))

    def test_fixed_seed_differential(self):
        rng = Random(20270102)
        for _ in range(3000):
            order = rng.sample(range(6), rng.randint(1, 6))
            job = rng.choice(order)
            ends, due = [None] * 6, [rng.randint(1, 150) for _ in range(6)]
            t = 0
            for i in order:
                length = rng.randint(1, 45)
                if i == job:
                    cuts = [t + rng.randint(0, length) for _ in range(4)]
                t += length
                ends[i] = t
            fee, wait = rng.randrange(10), rng.randrange(64)
            choice = slot(ends, due, job, cuts, wait, fee)
            self.assertEqual(choice, oracle(ends, due, job, cuts, wait, fee))
            shifted = project(ends, job, choice, fee)
            self.assertEqual(timely(ends, due) & ~timely(shifted, due), 0)
            self.assertEqual(choice[0], wait & ~timely(ends, due) & timely(shifted, due))


def example():
    """First park A. Withdraw its V before B transfers, then resume A via D."""
    jobs = [["X" if i == 0 else "Y", 4, 220_000_000] for i in range(6)]
    spec = dict(jobs=jobs, rule="guard", notice="VX", changes=["VX"])
    values = dict(start="started", observe="read_recorded", transfer="sent", compute=None,
                  capture="captured", retire="worker_retired", commit="committed")
    events = []

    def call(kind, i, epoch=1, route="D", result=None):
        begin = (len(events) + 1) * 10
        events.append([kind, i, epoch, route, result or values[kind], begin, begin + 5])

    for kind in ("start", "observe", "transfer"):
        call(kind, 0, 1, "V", "park" if kind == "transfer" else None)
    for kind in CALLS:
        call(kind, 1)
    call("transfer", 0, 1, "V", "job_revoked")
    call("retire", 0, 1, "V")
    for i in (0, 2, 3, 4, 5):
        for kind in CALLS:
            call(kind, i, 2 if i == 0 else 1)
    return dict(events=events, spec=spec, settled=44, request=1,
                transactions=[dict(lane="grant", ticket=14, released=38)])


class FunctionalTests(unittest.TestCase):
    def test_retained_input_and_escrow_are_still_conditional(self):
        trace = example()
        pool = intake(trace["spec"], small=True)[0]
        for kind, reason in (("observe", "observe"), ("compute", "revalidate"),
                             ("retire", "commit"), ("commit", "commit")):
            cut = next(e[-2] - 1 for e in trace["events"] if e[1] == 1 and e[0] == kind)
            move = dict(cut_ns=cut, after=2)
            result = dict(window=dict(job=1), results=dict(boundary=dict(moves={"0": move})))
            plan = schedule(trace, result)
            with TemporaryDirectory() as tmp:
                for mode in MODES:
                    record = execute(Path(tmp) / (mode + ".sqlite"), trace, plan, pool, mode, True)
                    self.assertEqual(record["effects"], 5 if mode == "withdraw" else 6)
                    self.assertEqual(record["refused"], reason if mode == "withdraw" else None)
                    order = [c[2] for c in record["calls"] if c[-1] == "committed"]
                    expected = dict(original=[1, 0, 2, 3, 4, 5], pause=[0, 2, 1, 3, 4, 5],
                                    withdraw=[0, 2, 3, 4, 5])
                    self.assertEqual(order, expected[mode])
