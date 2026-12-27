"""Portable fixtures for the read-only cgroup v2 observer."""

from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from cohortguard.resources import snapshot, summarize


FILES = {
    "cpu.max": "100000 100000\n",
    "cpu.stat": "usage_usec 8000\nuser_usec 6000\nsystem_usec 2000\nnr_throttled 1\n",
    "memory.max": "268435456\n",
    "memory.current": "32768\n",
    "memory.peak": "65536\n",
    "memory.events": "low 0\nhigh 1\nmax 0\noom 0\noom_kill 0\noom_group_kill 0\n",
    "pids.max": "64\n",
    "pids.current": "3\n",
    "pids.peak": "7\n",
}


class ResourceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for name, value in FILES.items():
            (self.root / name).write_text(value)

    def test_read_only_and_json_round_trip(self):
        before = snapshot(self.root)
        self.assertEqual({path.name: path.read_text() for path in self.root.iterdir()}, FILES)
        self.assertEqual(before, json.loads(json.dumps(before)))
        self.assertEqual(before["cpu.stat"]["nr_throttled"], 1)
        self.assertEqual(before["memory.events"]["oom_group_kill"], 0)

    def test_peak_and_total_include_startup_even_when_current_usage_falls(self):
        before = snapshot(self.root)
        (self.root / "cpu.stat").write_text(
            "usage_usec 9600\nuser_usec 7200\nsystem_usec 2400\nnr_throttled 3\n")
        (self.root / "memory.current").write_text("4096")
        (self.root / "pids.current").write_text("1")
        (self.root / "memory.events").write_text(FILES["memory.events"].replace("high 1", "high 4"))
        result = summarize(before, snapshot(self.root))
        self.assertEqual(result["limits"], {
            "cpu.max": "100000 100000", "memory.max": 268435456, "pids.max": 64})
        self.assertEqual(result["cpu_total_usec"], 9600)
        self.assertEqual(result["cpu_delta_usec"], 1600)
        self.assertEqual(result["cpu_stat_delta"]["nr_throttled"], 2)
        self.assertEqual(result["memory_peak_bytes"], 65536)
        self.assertEqual(result["memory_events_delta"]["high"], 3)
        self.assertEqual(result["pids_peak"], 7)
        self.assertEqual(result, json.loads(json.dumps(result)))

    def test_only_pids_peak_can_be_absent(self):
        for name, value in FILES.items():
            with self.subTest(name=name):
                path = self.root / name
                path.unlink()
                if name == "pids.peak":
                    sample = snapshot(self.root)
                    self.assertIsNone(summarize(sample, sample)["pids_peak"])
                else:
                    with self.assertRaisesRegex(ValueError, name):
                        snapshot(self.root)
                path.write_text(value)

    def test_invalid_readings_are_never_substituted_with_zero(self):
        for name, value in (
            ("cpu.max", "max 100000"), ("cpu.max", "100000"), ("cpu.max", "50000 0"),
            ("memory.max", "max"), ("pids.max", "0"), ("memory.current", "-1"),
            ("cpu.stat", "user_usec 7"), ("cpu.stat", FILES["cpu.stat"] + "usage_usec 1"),
            ("memory.events", FILES["memory.events"] + "unexpected"), ("memory.peak", "1"),
            ("pids.peak", "malformed"),
        ):
            with self.subTest(name=name, value=value):
                path = self.root / name
                path.write_text(value)
                with self.assertRaisesRegex(ValueError, name):
                    snapshot(self.root)
                path.write_text(FILES[name])

    def test_rejects_limit_changes_different_groups_and_reset_peaks(self):
        before = snapshot(self.root)
        for name, value in (("cpu.max", "200000 100000"), ("pids.max", 63), ("memory.max", 1024),
                            ("memory.peak", 60000), ("pids.peak", 6), ("pids.peak", None),
                            ("group", "new")):
            with self.subTest(name=name), self.assertRaises(ValueError):
                summarize(before, {**before, name: value})

    def test_rejects_changed_counter_sets_and_negative_deltas(self):
        before = snapshot(self.root)
        for name, key in (("cpu.stat", "nr_throttled"), ("memory.events", "high")):
            for value in (0, False, None):
                after = deepcopy(before)
                after[name][key] = value
                with self.subTest(name=name, value=value), self.assertRaisesRegex(ValueError, name):
                    summarize(before, after)
            after = deepcopy(before)
            after[name]["new_field"] = 0
            with self.assertRaisesRegex(ValueError, name):
                summarize(before, after)
