"""Tiny real ledgers, controlled handoffs and independent timing checks."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic_ns
import unittest
from unittest.mock import patch

from cohortguard.temporal_audit import AuditError
from scripts.drain_inputs import compact
from scripts.writer_audit import _join
from scripts.writer_fixture import batch, execute
from scripts.writer_gate import Gate, TimedController, equivalence
from scripts.writer_inputs import INDICES, MODES, registry
from scripts.writer_replay import DIGEST, _handoffs, verify_case


class AdmissionTests(unittest.TestCase):
    def test_two_callers_are_equivalent(self):
        states = equivalence()
        self.assertEqual((states["states"], states["transitions"], states["max_waiters"]), (5, 8, 1))
        self.assertEqual(states["third_caller"],
                         dict(waiting=["service", "grant"], fifo="service", priority="grant"))

    def run_contenders(self, mode, lanes):
        # Clock callbacks signal admission inside the condition lock. The
        # holder cannot hand off until the chosen waiter has actually queued.
        arrivals = [Event() for lane in lanes]
        order = []

        def clock():
            if len(gate.transactions) and len(gate.transactions) <= len(lanes):
                arrivals[len(gate.transactions) - 1].set()
            return monotonic_ns()

        gate = Gate(mode, clock)

        def request(lane):
            with gate.turn(lane) as tx:
                order.append(tx["ticket"])

        with ThreadPoolExecutor(max_workers=len(lanes)) as pool:
            with gate.turn("service"):
                futures = []
                for lane, waiting in zip(lanes, arrivals, strict=True):
                    futures.append(pool.submit(request, lane))
                    self.assertTrue(waiting.wait(5))
                self.assertFalse(order)
            for future in futures:
                future.result(timeout=5)
        self.assertIsNone(gate.owner)
        self.assertEqual(gate.waiting, [])
        return order, gate.transactions

    def test_handoff_reserved_before_wakeup(self):
        for mode in ("fifo", "priority"):
            order, txs = self.run_contenders(mode, ["grant"])
            self.assertEqual(order, [1])
            self.assertEqual(txs[0]["released"], txs[1]["admit"])

    def test_third_caller_breaks_equivalence(self):
        lanes = ["service", "grant"]
        fifo, _ = self.run_contenders("fifo", lanes)
        priority, _ = self.run_contenders("priority", lanes)
        self.assertEqual((fifo, priority), ([1, 2], [2, 1]))

    def test_native_does_not_serialize_requests_in_python(self):
        gate = Gate("native", monotonic_ns)
        with gate.turn("service") as first:
            with gate.turn("grant") as second:
                self.assertEqual(second["arrival"], second["admit"])
                self.assertNotIn("released", first)

    def test_failed_transaction_releases_turn_and_rolls_back(self):
        with TemporaryDirectory() as temp:
            controller = TimedController(Path(temp) / "ledger.sqlite", clock=monotonic_ns)
            gate = Gate("fifo", monotonic_ns)
            controller.instrument(gate)
            with self.assertRaisesRegex(RuntimeError, "abort"):
                with controller._transaction() as db:
                    db.execute("CREATE TABLE rolled_back(n INTEGER)")
                    raise RuntimeError("abort")
            self.assertIsNone(gate.owner)
            self.assertNotIn("committed", gate.transactions[0])
            with controller._transaction() as db:
                self.assertIsNone(db.execute(
                    "SELECT name FROM sqlite_master WHERE name='rolled_back'").fetchone())
            self.assertEqual(len(gate.transactions), 2)


class WriterTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)

    def test_frozen_order(self):
        cases = registry()
        self.assertEqual(sha256("".join(map(compact, cases)).encode()).hexdigest(), DIGEST)
        self.assertEqual(len(cases), 98)
        self.assertEqual(sum(s["warmup"] for s in cases), 2)
        self.assertEqual({s["index"] for s in cases}, {0, 1, 2, 3, 4, 5, 9, 10})
        for index in INDICES:
            for mode in MODES:
                arm = [s for s in cases[2:] if s["index"] == index and s["mode"] == mode]
                self.assertEqual(sorted(s["position"] for s in arm), [0] * 3 + [1] * 3)
                self.assertEqual(sorted(s["repeat"] for s in arm), list(range(6)))

    def test_measured_stages_sum_to_replies(self):
        for spec in registry()[6:8]:
            spec["changes"] = [["Y", 0], ["X", 1]]
            path = self.base / spec["case"]
            execute(path, spec, 1)
            row = verify_case(path, spec, 1)
            self.assertEqual(row["stored"], list(range(6)))
            self.assertEqual(len(row["grant"]), 2)
            for timing, lag in zip(row["grant"], row["publish_lag_ns"], strict=True):
                self.assertEqual(timing["total"], lag)
                self.assertEqual(sum(v for k, v in timing.items() if k not in ("total", "passed")), lag)
                if spec["mode"] == "fifo":
                    self.assertEqual(timing["passed"], 0)

    def test_bad_tickets_intervals_and_unmatched_calls(self):
        spec = registry()[1]
        path = self.base / spec["case"]
        execute(path, spec, 1)
        file = path / "writers.json"
        original = json.loads(file.read_text())
        for key, value in (("arrival", True), ("acquired", -1), ("lane", "grant"),
                           ("admit", 0), ("ticket", 3), ("unknown", 0)):
            changed = deepcopy(original)
            changed[0][key] = value
            file.write_text(json.dumps(changed))
            with self.assertRaises(AuditError):
                verify_case(path, spec, 1)
        file.write_text(json.dumps(original[:-1]))
        with self.assertRaises(AuditError):
            verify_case(path, spec, 1)

    def test_transaction_body_must_surround_ledger_timestamp(self):
        spec = registry()[0]
        path = self.base / spec["case"]
        execute(path, spec, 1)
        file = path / "writers.json"
        txs = json.loads(file.read_text())
        txs[0]["acquired"] = txs[0]["executed"] = txs[0]["committed"]
        file.write_text(json.dumps(txs))
        with self.assertRaisesRegex(AuditError, "controller clock"):
            verify_case(path, spec, 1)

    def test_gate_cannot_admit_second_writer_early(self):
        trace = dict(changes=[dict(invoked_ns=2, returned_ns=10, source="X")],
                     actions=[dict(i=0, retry=0, calls=[["store", 0, 7, "committed"]])])
        txs = [dict(lane="service", ticket=0, arrival=1, admit=1, begin=1, acquired=1,
                    executed=4, committed=5, closed=6, released=7),
               dict(lane="grant", ticket=1, arrival=3, admit=3, begin=3, acquired=7,
                    executed=8, committed=9, closed=9, released=10)]
        self.assertEqual(len(_join("native", trace, txs)), 2)
        with self.assertRaises(AuditError):
            _join("fifo", trace, txs)
        with self.assertRaises(AuditError):
            _handoffs(txs)
        txs[1].update(admit=7, begin=7)
        self.assertEqual(len(_join("fifo", trace, txs)), 2)
        _handoffs(txs)

    def test_partial_run_stops_before_second_case(self):
        path = self.base / "run"
        with patch("scripts.writer_replay.verify_case", side_effect=AuditError("stop")) as call:
            with self.assertRaises(AuditError):
                batch(path, 1)
        call.assert_called_once()
        self.assertTrue((path / "case-000" / "writers.json").exists())
        self.assertFalse((path / "case-001").exists())
        failure, = json.loads((path / "failures.json").read_text())
        self.assertEqual(failure["completed"], 0)
        self.assertEqual(len(failure["remaining"]), 98)
