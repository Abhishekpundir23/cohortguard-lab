"""Compare the deadline classifier with a small forward simulation."""

from itertools import product
import unittest

from cohortguard.deadline import classify


TICKS = range(5)


def simulate(deadline, revoke, commit, ack):
    state = "pending"
    closed = False
    for tick in TICKS:
        # Policy takes effect first. It cannot cancel a prior effect or miss.
        if tick == revoke and state == "pending":
            state = "canceled"
        if tick == commit and not closed:
            state = "unknown"
        if tick == ack:
            state = "late" if closed else "on_time"
        if tick == deadline:
            closed = True
            if state == "pending":
                state = "missed"
    return state


class DeadlineMatrixTests(unittest.TestCase):
    def test_all_valid_five_tick_histories(self):
        times = (None, *TICKS)
        histories = 0
        for deadline, revoke, commit, ack in product(TICKS, times, times, times):
            if commit is not None and revoke is not None and commit >= revoke:
                continue
            if ack is not None and (commit is None or ack < commit):
                continue
            with self.subTest(deadline=deadline, revoke=revoke, commit=commit, ack=ack):
                actual = classify(deadline=deadline, revoked_at=revoke,
                                  original_call_at=commit, ack_at=ack)
                self.assertEqual(actual, simulate(deadline, revoke, commit, ack))
            histories += 1

        self.assertEqual(histories, 380)
