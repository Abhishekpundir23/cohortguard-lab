from dataclasses import FrozenInstanceError
import json
import unittest

from cohortguard.report_fixture import (
    CONTROL_BYTES, MAX_STATE_KIB, ReportFixture, compute_report, make_fixture,
)


class ReportFixtureTests(unittest.TestCase):
    def test_source_a_matches_independent_closed_form(self):
        fixture = make_fixture("A", 1)
        self.assertEqual(fixture.data[:16], bytes([
            66, 83, 100, 117, 70, 87, 104, 121,
            74, 91, 108, 125, 78, 95, 112, 129,
        ]))
        # Each 64-byte cycle is a permutation of 66..129. One KiB holds 16
        # cycles, so the arithmetic-series sum and bucket counts are exact.
        report = compute_report(fixture, 3)
        self.assertEqual(report, {
            "source": "A", "requested_state_kib": 1, "byte_count": 1024,
            "passes": 3, "sum": 99840, "min": 66, "max": 129,
            "histogram": [0, 0, 480, 512, 32, 0, 0, 0],
            "work_total": 299520, "logical_bytes_processed": 3072,
        })

    def test_aggregate_bucket_edges_from_explicit_data(self):
        values = bytes([0, 31, 32, 63, 64, 95, 96, 127,
                        128, 159, 160, 191, 192, 223, 224, 255]) * 4
        fixture = ReportFixture("manual", 0, values)
        result = compute_report(fixture, 2)
        self.assertEqual(result["sum"], 8160)
        self.assertEqual(result["histogram"], [8] * 8)
        self.assertEqual((result["min"], result["max"]), (0, 255))
        self.assertEqual(result["work_total"], 16320)
        self.assertEqual(result["logical_bytes_processed"], 128)

    def test_repeatable_source_data_changes_the_aggregates(self):
        for size in (0, 1, 251):
            with self.subTest(size=size):
                left = make_fixture("A", size)
                right = make_fixture("B", size)
                self.assertEqual(left, make_fixture("A", size))
                self.assertNotEqual(left.data, right.data)
                a, b = compute_report(left), compute_report(right)
                # B shifts every byte up by one; the difference is in the
                # aggregates themselves, not merely in an echoed source name.
                self.assertEqual(b["sum"] - a["sum"], left.byte_count)
                self.assertEqual(b["min"] - a["min"], 1)
                self.assertEqual(b["max"] - a["max"], 1)

    def test_effective_sizes_and_materialized_nonzero_payload(self):
        for size in (0, 1, 16, MAX_STATE_KIB):
            with self.subTest(size=size):
                fixture = make_fixture("A", size)
                expected = size * 1024 if size else CONTROL_BYTES
                self.assertIs(type(fixture.data), bytes)
                self.assertEqual(fixture.byte_count, expected)
                self.assertEqual(len(fixture.data), expected)
                self.assertNotIn(0, fixture.data)
                # The first and last byte of every complete page are backed by
                # the deterministic pattern, not uninitialized reserved space.
                for offset in range(0, expected, 4096):
                    self.assertEqual(fixture.data[offset], 66)
                    self.assertEqual(fixture.data[min(offset + 4095, expected - 1)], 113)

    def test_fixture_is_immutable_and_serializable_report_is_bounded(self):
        fixture = make_fixture("source-α", 1)
        with self.assertRaises(FrozenInstanceError):
            fixture.source = "changed"
        with self.assertRaises(TypeError):
            fixture.data[0] = 0
        report = compute_report(fixture, 100)
        self.assertLess(len(json.dumps(report)), 1024)
        self.assertEqual(sum(report["histogram"]), fixture.byte_count)
        self.assertEqual(report["work_total"], report["sum"] * 100)

    def test_invalid_source_state_work_and_fixture_are_rejected(self):
        for source in (None, True, "", " padded", "padded ", "line\nbreak", "x" * 256, "\ud800"):
            with self.subTest(source=repr(source)), self.assertRaises(ValueError):
                make_fixture(source, 0)
        for size in (True, -1, 8193, 0.0, "1", None):
            with self.subTest(size=size), self.assertRaises(ValueError):
                make_fixture("A", size)
        fixture = make_fixture("A", 0)
        for work in (True, 0, -1, 101, 1.0, "1", None):
            with self.subTest(work=work), self.assertRaises(ValueError):
                compute_report(fixture, work)
        with self.assertRaises(ValueError):
            ReportFixture("A", 1, bytes(64))
        with self.assertRaises(ValueError):
            ReportFixture("A", 0, bytearray(64))
        with self.assertRaises(TypeError):
            compute_report({"source": "A"})


if __name__ == "__main__":
    unittest.main()
