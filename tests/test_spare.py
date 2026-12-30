"""Contract, negative controls and replay for one-copy preparation."""

from itertools import islice, permutations
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from cohortguard.temporal_audit import AuditError
from scripts.drain_inputs import TARGETS
from scripts.spare_fixture import Service, execute
from scripts.spare_inputs import PRIMARY, PROFILES, RULES, STRESS, WINDOWS, development, registry
from scripts.spare_oracle import oracle
from scripts.spare_policy import ISOLATED, REACTIVE, Queue
from scripts.spare_replay import verify_case
from scripts.spare_screen import fixed_scores, record


def sample(index=0):
    return next(islice(development(), index, index + 1))


class PreparationTests(unittest.TestCase):
    def test_registry_and_development_split(self):
        self.assertEqual(len(list(development())), 1024)
        cases = registry()
        self.assertEqual(len(cases), 56)
        for start in range(0, len(cases), len(RULES)):
            block = cases[start:start + len(RULES)]
            self.assertEqual({s["rule"] for s in block}, set(RULES))
            self.assertEqual(len({(s["index"], s["window"], s["changes"],
                                   s["profile"]) for s in block}), 1)

    def test_required_sources_excluded(self):
        q = Queue.prepare(sample(), "required")
        self.assertEqual(q.mandatory, {2, 4})
        self.assertEqual(q.eligible(225), [3, 5])
        for i in (0, 1, 2, 4):
            with self.assertRaises(ValueError):
                q.forecast("", i)
            with self.assertRaises(ValueError):
                oracle(sample(), "required", "", i)

    def test_tight_window_abstains(self):
        q = Queue.prepare(sample(), "incidental")
        self.assertEqual(q.eligible(100), [])
        for rule in RULES:
            self.assertEqual(q.choose(rule, 100), ISOLATED if rule == "isolated" else REACTIVE)
        with self.assertRaises(ValueError):
            q.choose("paired", 226)
        with self.assertRaises(ValueError):
            q.choose("unknown", 225)

    def test_cost_of_unused_original(self):
        q = Queue.prepare(sample(), "incidental")
        base = q.forecast("", REACTIVE)
        spare = q.forecast("", 2)
        isolated = q.forecast("", ISOLATED)
        self.assertEqual(spare[2] - base[2], 214803500)
        self.assertEqual(base[2] - isolated[2], 260000000)
        self.assertEqual(spare[0], base[0])
        self.assertNotEqual(spare[1], base[1])
        self.assertEqual(isolated[1], 63)

    def test_equal_counts_can_displace_an_id(self):
        q = Queue.prepare(sample(6), "incidental")
        base, displaced = q.forecast("X", REACTIVE)[0], q.forecast("X", 3)[0]
        self.assertEqual(base.bit_count(), displaced.bit_count())
        self.assertTrue(base & ~displaced)
        pick = q.choose("paired", 225)
        self.assertEqual(pick, 4)
        for h in PRIMARY:
            self.assertFalse(q.forecast(h, REACTIVE)[0] & ~q.forecast(h, pick)[0])

    def test_independent_variants_and_decisions(self):
        for n, jobs in enumerate(islice(development(), 12)):
            for profile in PROFILES:
                self.assertEqual(record(n, jobs, profile), record(n, jobs, profile, replay=True))
        self.assertEqual(len(STRESS), 12)
        self.assertEqual(len(WINDOWS), 3)

    def test_pooled_fixed_scores_match_direct_enumeration(self):
        records = [record(n, sample(n), p) for n in range(3) for p in PROFILES]
        scores = fixed_scores(records)
        self.assertEqual(len(scores), 720)
        for permutation in permutations(TARGETS):
            credits = 0
            for item in records:
                for pool, _ in item["decisions"].values():
                    v = min(pool, key=lambda i: permutation.index(TARGETS[i]), default=REACTIVE)
                    credits += sum(item["rows"][v][h][0].bit_count() for h in PRIMARY)
            self.assertEqual(scores["".join(permutation)], credits)


class BrokerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def run_case(self, index, rule, changes):
        spec = next(s for s in registry() if s["index"] == index and s["rule"] == rule
                    and s["changes"] == changes)
        execute(self.root / spec["case"], spec, 1)
        return self.root / spec["case"], spec

    def test_missing_required_input_cannot_be_rebuilt(self):
        service = Service(self.root, sample(), "required", 1)
        for kind in ("spare", "retry"):
            with self.assertRaisesRegex(AuditError, "no target-only recipe"):
                service.capture(2, kind)

    def test_broker_checks_observed_origins_before_attempt(self):
        service = Service(self.root, sample(), "required", 1)
        epoch = service.broker.start_worker("slot-2")
        service.broker.observe_read("slot-2", epoch, "C")
        service.broker.capture_artifact("slot-2", epoch, "C", b"{}", "q2-original")
        with self.assertRaisesRegex(AuditError, "incomplete recipe"):
            service.attempt(2, "original")

    def test_isolation_keeps_mandatory_context(self):
        path, spec = self.run_case(2, "isolated", "XY")
        counts = verify_case(path, spec, 1)["counts"]
        self.assertEqual(counts["required_denied"], 2)
        self.assertEqual(counts["retry"], 0)
        self.assertEqual(counts["committed"], 4)

    def test_revoked_target_still_blocks_spare(self):
        path, spec = self.run_case(0, "alphabetic", "XC")
        counts = verify_case(path, spec, 1)["counts"]
        self.assertEqual(counts["spare_denied"], 1)
        self.assertEqual(counts["committed"], 5)
        self.assertEqual(counts["retry"], 1)

    def test_retry_all_including_late(self):
        path, spec = self.run_case(1, "reactive", "XY")
        counts = verify_case(path, spec, 1)["counts"]
        self.assertEqual(counts["committed"], 6)
        self.assertEqual(counts["retry"], 4)
        self.assertEqual(counts["capture"], 10)

    def test_ledger_rejects_different_bytes(self):
        path, spec = self.run_case(0, "paired", "")
        db = sqlite3.connect(path / "ledger.sqlite")
        self.addCleanup(db.close)
        with db:
            db.execute("UPDATE escrow_artifacts SET payload=? WHERE artifact_id='q2-spare'",
                       (b"changed",))
        with self.assertRaises(AuditError):
            verify_case(path, spec, 1)

    def test_reject_altered_trace(self):
        path, spec = self.run_case(2, "paired", "XY")
        file = path / "trace.json"
        original = file.read_text()
        for mode in ("refusal", "clock", "missing", "variant", "ticket"):
            trace = json.loads(original)
            if mode == "refusal":
                next(e for e in trace["events"] if "source_revoked" in e)[3] = "committed"
            elif mode == "clock":
                trace["events"][0][-1] = trace["start"] - 1
            elif mode == "missing":
                trace["events"].pop()
            elif mode == "variant":
                trace["events"][2][1] = -2
            else:
                trace["transactions"][0]["ticket"] = False
            file.write_text(json.dumps(trace))
            with self.subTest(mode=mode), self.assertRaises(AuditError):
                verify_case(path, spec, 1)
