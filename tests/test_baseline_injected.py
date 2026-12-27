"""Script scan and reset timing while exercising the real SQLite release gate."""

from contextlib import closing
from copy import deepcopy
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from cohortguard.baseline_audit import reconcile
from cohortguard.baseline_cases import Case
from cohortguard.baseline_runner import Dispatcher, ObservedController, SINK
from cohortguard.deadline import Offer
from cohortguard.report_fixture import compute_report, make_fixture
from cohortguard.temporal_audit import AuditError, audit
from cohortguard.wall_clock import Change, Plan, View
from cohortguard.wall_smoke import LIMITS


class InjectedDispatcherTests(unittest.TestCase):
    def exercise(self, sources="AB", policy="reactive", revoke_in_scan="", revoke_in_reset=""):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        directory = Path(temp.name)
        self.path = directory / "ledger.sqlite"
        tick = 0

        def now():
            return tick

        controller = ObservedController(self.path, clock=now)
        changes = []

        def withdraw(source):
            controller.revoke_job(source)
            changes.append(dict(source=source, scheduled_ns=tick, invoked_ns=tick,
                                returned_ns=tick, published_ns=tick))

        for source in sorted(set(sources)):
            controller.register_job(source, "tenant", SINK)
        offers = tuple(Offer(f"t{i}", source, 1, 0, deadline)
                       for i, (source, deadline) in enumerate(zip(sources, (80, 100, 80, 50))))

        class TinyWorker:
            """One KiB per source and synthetic elapsed ticks, never benchmark data."""

            def __init__(self, engine, path, *, state_kib):
                nonlocal tick
                self.inputs = {}
                tick += 2

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                self.inputs.clear()

            def reset(self):
                nonlocal tick
                tick += 3
                for source in revoke_in_reset:
                    withdraw(source)
                self.inputs.clear()

            def task(self, offer):
                nonlocal tick
                tick += 5
                source = offer.source
                fresh = source not in self.inputs
                if fresh:
                    self.inputs[source] = make_fixture(source, 1)
                if source == "B" and "A" in self.inputs:
                    for generation in revoke_in_scan:
                        withdraw(generation)
                payload = {"source": source, "marker": "SYNTHETIC_" + source,
                           "task_id": offer.task_id,
                           "value": compute_report(self.inputs[source], offer.work)}
                return dict(payload=payload, retained=sorted(self.inputs), source_materialized=fresh,
                            retained_payload_bytes=len(self.inputs) * 1024, cpu_ms=0,
                            materialization_cpu_ms=0, materialization_wall_ms=0)

        journal, rows = [], []
        dispatcher = Dispatcher(directory, controller, "fork", policy, now,
                                journal.append, runner_factory=TinyWorker)
        with dispatcher.stack:
            for _ in offers:
                # A concurrent withdrawal can commit before the publication reaches the inbox.
                dispatcher.dispatch(View(now(), offers, frozenset()), rows)
        self.assertEqual(rows, journal)
        self.assertEqual(dispatcher.done, {o.task_id for o in offers})
        result = audit(self.path)
        self.assertEqual(result["status"], "ok")
        self.effects = {row["effect_id"]: row["artifact_id"] for row in result["effects"]}
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT sum(releases_used) FROM jobs").fetchone(),
                             (len(self.effects),))
        plan = Plan(offers, tuple(Change(c["source"], c["scheduled_ns"]) for c in changes))
        self.case = Case("synthetic", "fork", policy, plan)
        gauge = dict(LIMITS, group="test")
        gauge.update({"cpu.stat": dict(usage_usec=1, user_usec=1, system_usec=0),
                      "memory.current": 1, "memory.peak": 1, "pids.current": 1, "pids.peak": None,
                      "memory.events": dict(low=0, high=0, max=0, oom=0, oom_kill=0)})
        self.raw = dict(case="synthetic", decisions=rows, setup_ns=0, changes=changes,
                        shutdown_begin_ns=tick, shutdown_end_ns=tick, before=gauge,
                        after=deepcopy(gauge), arrivals=[dict(task_id=o.task_id, scheduled_ns=0,
                                                             dispatched_ns=0) for o in offers])
        self.raw["after"]["cpu.stat"]["usage_usec"] = 2
        with patch("cohortguard.wall_clock.STATE_KIB", 1):
            self.raw["manifest"] = self.case.manifest()
        self.result = self.replay(self.raw)
        return rows

    def replay(self, raw):
        directory = self.path.parent
        (directory / "decisions.jsonl").write_text(
            "".join(json.dumps(row) + "\n" for row in raw["decisions"]))
        with patch("cohortguard.wall_clock.STATE_KIB", 1), patch("cohortguard.baseline_audit.STATE_KIB", 1):
            return reconcile(directory, self.case, raw)

    def test_collateral_withdrawal_charges_clean_regeneration_on_same_slot(self):
        first, second = self.exercise(revoke_in_scan="A")
        self.assertEqual(first["end_ns"], 7)
        self.assertEqual((second["slot"], second["disposition"]), (0, "stored"))
        mixed, clean = second["attempts"]
        denial = mixed["steps"][-1]
        self.assertEqual(denial["result"]["reason"], "source_revoked")
        self.assertEqual(denial["revoked"], ["A"])
        steps = clean["steps"]
        self.assertEqual([s["op"] for s in steps],
                         ["retire", "reset", "start", "read", "scan", "capture", "commit"])
        self.assertEqual(steps[1]["end_ns"] - steps[1]["begin_ns"], 3)
        self.assertEqual(steps[4]["end_ns"] - steps[4]["begin_ns"], 5)
        self.assertEqual(second["end_ns"] - second["selected_ns"], 5 + 3 + 5)
        self.assertEqual(self.effects, {"t0": "t0-0", "t1": "t1-1"})
        self.assertEqual(self.result["summary"]["credited"], 2)
        self.assertEqual(self.result["serial_cost_ns"]["reset"], 3)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute(
                "SELECT worker_id,epoch,source_count FROM escrow_artifacts "
                "WHERE job_id='B' ORDER BY epoch").fetchall(), [("slot-0", 1, 2), ("slot-0", 2, 1)])

    def test_required_withdrawal_dominates_collateral_even_before_publication(self):
        _, row = self.exercise(revoke_in_scan="AB")
        attempt, = row["attempts"]
        self.assertEqual(row["revoked"], [])
        self.assertEqual(attempt["steps"][-1]["revoked"], ["A", "B"])
        self.assertEqual(row["disposition"], "required_revoked")
        self.assertEqual(row["end_ns"] - row["selected_ns"], 5)
        self.assertEqual(self.effects, {"t0": "t0-0"})

    def test_required_withdrawal_during_repair_blocks_the_new_read(self):
        _, row = self.exercise(revoke_in_scan="A", revoke_in_reset="B")
        denied, repair = row["attempts"]
        self.assertEqual(denied["steps"][-1]["revoked"], ["A"])
        self.assertEqual([s["op"] for s in repair["steps"]], ["retire", "reset", "start", "read"])
        self.assertEqual(repair["steps"][-1]["revoked"], ["A", "B"])
        self.assertEqual(row["disposition"], "read_revoked")
        self.assertEqual(row["end_ns"] - row["selected_ns"], 5 + 3)
        self.assertEqual(self.effects, {"t0": "t0-0"})

    def test_affinity_reuses_a_then_evicts_b_and_charges_reset(self):
        rows = self.exercise("ABAC", "affinity")
        self.assertEqual([(r["slot"], r["action"]) for r in rows],
                         [(0, "start"), (1, "start"), (0, "reuse"), (1, "reset")])
        self.assertEqual([r["end_ns"] - r["selected_ns"] for r in rows], [7, 7, 5, 8])
        self.assertEqual(len(self.effects), 4)

    def test_edf_orders_ready_tasks_and_preserves_ties(self):
        rows = self.exercise("ABAC", "edf")
        self.assertEqual([row["task_id"] for row in rows], ["t3", "t0", "t2", "t1"])
        self.assertEqual(len(self.effects), 4)

    def test_replay_rejects_inconsistent_broker_and_ledger_evidence(self):
        self.exercise(revoke_in_scan="A")
        for mutation in ("visible", "future", "prefix", "origins", "swap", "order", "missing",
                         "overlap", "attempt", "commit", "reset", "wrong_charge"):
            raw = deepcopy(self.raw)
            first, mixed = raw["decisions"]
            denial, repair = mixed["attempts"]
            if mutation == "visible":
                mixed["visible"] = 1
            elif mutation == "future":
                mixed["revoked"] = ["A"]
            elif mutation == "prefix":
                denial["steps"][-1]["prefix"] -= 1
            elif mutation == "origins":
                denial["steps"][-1]["revoked"].append("B")
            elif mutation == "swap":
                mixed["slot"] = 1
            elif mutation == "order":
                first["task_id"] = "t1"
            elif mutation == "missing":
                raw["decisions"].pop()
            elif mutation == "overlap":
                first["end_ns"] += 1
            elif mutation == "attempt":
                mixed["attempts"].pop()
            elif mutation == "commit":
                repair["steps"][-1]["result"]["sequence"] -= 1
            elif mutation == "reset":
                repair["steps"].pop(1)
            elif mutation == "wrong_charge":
                repair["steps"][4]["source_materialized"] = False
            with self.subTest(mutation=mutation), self.assertRaises(AuditError):
                self.replay(raw)

    def test_snapshot_rejects_mismatched_effect_bytes(self):
        self.exercise()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE effects SET payload=? WHERE effect_id='t0'", (b'inconsistent',))
        with self.assertRaisesRegex(AuditError, "history mismatch"):
            self.replay(self.raw)
