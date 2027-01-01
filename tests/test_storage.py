"""Storage-only crossover, authority parity, export and timing regressions."""

from collections import Counter
from hashlib import sha256
from itertools import permutations
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from cohortguard.temporal_audit import AuditError
from scripts.drain_inputs import compact
from scripts.route_fixture import intake
from scripts.storage_fixture import execute, export
from scripts.storage_inputs import HISTORIES, STORES, registry
from scripts.storage_replay import (DIGEST, mode_checks, spread, verified_row,
                                    verify_devices, verify_export)
from scripts.storage_run import MODULES, check_mounts, create_args


class DesignTests(unittest.TestCase):
    def test_frozen_and_balanced(self):
        cases = registry()
        self.assertEqual(sha256("".join(map(compact, cases)).encode()).hexdigest(), DIGEST)
        orders, first = Counter(), Counter()
        for start in range(0, len(cases), 6):
            chunk = cases[start:start + 6]
            orders[tuple(s["scenario"] for s in chunk[::2])] += 1
            for offset in range(0, 6, 2):
                a, b = chunk[offset:offset + 2]
                self.assertEqual({a["storage"], b["storage"]}, set(STORES))
                self.assertEqual(a, dict(b, case=a["case"], storage=a["storage"]))
                first[a["scenario"], a["storage"], offset // 2] += 1
        self.assertEqual(orders, Counter({o: 4 for o in permutations(HISTORIES)}))
        self.assertEqual(len(first), 18)
        self.assertEqual(set(first.values()), {4})

    def test_nearest_rank_includes_first_observation(self):
        self.assertEqual(spread([106] * 3 + [100] * 21), 60000)
        self.assertEqual(spread([107] * 3 + [100] * 21), 70000)
        self.assertEqual(spread([107] * 2 + [100] * 22), 0)
        with self.assertRaises(AuditError):
            spread([100] * 23)

    def test_distinct_disks(self):
        mounts = {"bind": dict(device=4, filesystem="virtiofs"),
                  "volume": dict(device=8, filesystem="ext4")}
        verify_devices(mounts)
        for bad in (dict(device=4, filesystem="ext4"), dict(device=8, filesystem="tmpfs")):
            with self.assertRaises(AuditError):
                verify_devices(dict(mounts, volume=bad))

    def test_disposable_resource_scope(self):
        output = Path("/out").resolve()
        args = create_args(output)
        self.assertIn("type=volume,dst=/store,volume-nocopy", args)
        self.assertNotIn("--rm", args)
        self.assertEqual(args[args.index("--network") + 1], "none")
        mounts = [dict(Destination="/app/" + name, Type="bind", RW=False) for name in MODULES]
        mounts += [dict(Destination="/out", Type="bind", Source=str(output), RW=True),
                   dict(Destination="/store", Type="volume", Driver="local", Name="a" * 64, RW=True)]
        self.assertEqual(check_mounts(mounts, output), "a" * 64)
        with self.assertRaises(AuditError):
            check_mounts(mounts + [dict(Destination="/extra", Type="volume")], output)
        for replacement in (dict(Driver="other"), dict(Name="existing"), dict(Type="bind")):
            with self.assertRaises(AuditError):
                check_mounts([*mounts[:-1], dict(mounts[-1], **replacement)], output)


class EvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = registry()[:6]
        cls.pool = intake(cls.cases[0], small=True)[0]

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def case(self, spec):
        dest = self.root / spec["case"]
        dest.mkdir()
        db = dest / "ledger.sqlite"
        source = self.root / (spec["case"] + ".sqlite") if spec["storage"] == "volume" else db
        execute(dest, source, spec, self.pool, small=True)
        item = export(source, db)
        verify_export(db, item)
        return dest, item

    def test_three_histories_preserve_authority(self):
        # Temporary folders exercise copying and replay, not Docker placement.
        for i in range(0, 6, 2):
            pair = []
            for spec in self.cases[i:i + 2]:
                path, _ = self.case(spec)
                row, config, actions = verified_row(path, spec, path.stat().st_dev, small=True)
                self.assertEqual(row["allowed"], 0 if spec["scenario"] == "shared" else 63)
                self.assertEqual(row["wall_ns"], row["commit_ns"] + row["execute_ns"] + row["other_ns"])
                self.assertEqual(row["denied_bytes"], 0)
                self.assertGreater(row["probe_ns"], 0)
                pair.append((config, actions))
            self.assertEqual(*pair)

    def test_connection_evidence(self):
        path, _ = self.case(self.cases[0])
        trace = json.loads((path / "trace.json").read_text())
        self.assertEqual(len(trace["modes"]), 1 + len(trace["transactions"]))
        for field, bad in (("journal_mode", "wal"), ("synchronous", 1), ("foreign_keys", True),
                           ("page_size", 0), ("end", trace["end"] + 1)):
            altered = [*trace["modes"]]
            altered[12] = dict(altered[12], **{field: bad})
            with self.subTest(field=field), self.assertRaises(AuditError):
                mode_checks(dict(trace, modes=altered))
        with self.assertRaises(AuditError):
            mode_checks(dict(trace, modes=trace["modes"][1:]))

    def test_wrong_ledger_device(self):
        spec = self.cases[1]
        path, _ = self.case(spec)
        with self.assertRaisesRegex(AuditError, "device"):
            verified_row(path, spec, path.stat().st_dev + 1, small=True)

    def test_cannot_replace_or_corrupt_copy(self):
        path, item = self.case(self.cases[1])
        db = path / "ledger.sqlite"
        with self.assertRaises(FileExistsError):
            export(self.root / (self.cases[1]["case"] + ".sqlite"), db)
        data = db.read_bytes()
        db.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
        with self.assertRaisesRegex(AuditError, "digest"):
            verify_export(db, item)
