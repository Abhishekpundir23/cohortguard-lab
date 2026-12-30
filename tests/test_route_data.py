from dataclasses import FrozenInstanceError, replace
import unittest

from cohortguard.route_data import certify, compute, make_source


class RouteDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = make_source("A", 1)

    def test_both_answers_have_independent_closed_form(self):
        # The first 251 residues form a permutation. The last five repeat
        # amounts k+1, k+18, k+35, k+52, k+69 for customer number k.
        for k, target in enumerate("ABCDEF", 1):
            with self.subTest(target=target):
                source = make_source(target, 1)
                certify(source, target, 1)
                cycle = 251 * 126 + 5 * (k + 1) + 170
                expected = (1048576, 4096 * cycle)
                self.assertEqual(compute(source, "D"), expected)
                self.assertEqual(compute(source, "V"), expected)
                self.assertEqual(len(source.partitions), 16)
                self.assertEqual(source.partitions[-1].total, 256 * cycle)

    def test_each_route_reads_one_representation(self):
        # Instrument access with an absent attribute on the unused side.
        class Details:
            detail = b"\x05\x07"

        class Rollup:
            partitions = self.source.partitions

        self.assertEqual(compute(Details(), "D"), (2, 12))
        self.assertEqual(compute(Rollup(), "V"), (1048576, 31806 * 4096))
        with self.assertRaises(ValueError):
            compute(self.source, "both")

    def test_immutable_snapshot(self):
        self.assertIs(type(self.source.detail), bytes)
        self.assertIs(type(self.source.partitions), tuple)
        self.assertLess(len(repr(self.source)), 100)
        with self.assertRaises(FrozenInstanceError):
            self.source.snapshot = "old"
        with self.assertRaises(FrozenInstanceError):
            self.source.partitions[0].total = 0

    def test_strict_fixture_identity(self):
        for target, size in (("", 1), ("AB", 1), ("G", 1), (None, 1),
                             ("A", True), ("A", 1.0), ("A", 5)):
            with self.subTest(target=target, size=size), self.assertRaises(ValueError):
                make_source(target, size)
        for target, size in (("B", 1), ("A", 4), ("A", True)):
            with self.assertRaises(ValueError):
                certify(self.source, target, size)

    def test_reject_stale_wrong_or_malformed_source(self):
        detail = self.source.detail
        for bad in (None, replace(self.source, snapshot="s0"),
                    replace(self.source, detail=bytearray(detail)),
                    replace(self.source, detail=detail[:-1]),
                    replace(self.source, partitions=list(self.source.partitions))):
            with self.assertRaises(ValueError):
                certify(bad, "A", 1)

    def test_reject_partial_overlapping_and_inconsistent_rollups(self):
        parts = self.source.partitions
        a, b = parts[:2]
        for name, changed in {
            "partial": parts[:-1],
            "overlap": (a, a, *parts[2:]),
            "gap": (replace(a, stop=a.stop - 1), *parts[1:]),
            "stale": (replace(a, snapshot="s0"), *parts[1:]),
            "foreign": (replace(a, target="C"), *parts[1:]),
            "wrong count": (replace(a, count=a.count + 1), *parts[1:]),
            "malformed": (None, *parts[1:]),
            "boolean": (replace(a, start=False), *parts[1:]),
            "float": (replace(a, total=float(a.total)), *parts[1:]),
            "compensating": (replace(a, total=a.total + 1), replace(b, total=b.total - 1),
                             *parts[2:]),
        }.items():
            with self.subTest(name=name), self.assertRaises(ValueError):
                certify(replace(self.source, partitions=changed), "A", 1)

    def test_reject_changed_detail_even_when_sum_is_preserved(self):
        data = self.source.detail
        altered = replace(self.source, detail=data[:2][::-1] + data[2:])
        self.assertEqual(compute(altered, "D"), compute(altered, "V"))
        with self.assertRaises(ValueError):
            certify(altered, "A", 1)
