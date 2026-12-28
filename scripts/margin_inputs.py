"""Input order and charges for the store uncertainty screen."""

from itertools import islice

from .drain_inputs import EVENTS, bursts

RULES = ("drain", "guard", "moore", "anchor", "first", "priced", "flat", "margin")
PROFILES = ("exact", "plan") + tuple(f"{kind}{i}" for kind in "sr" for i in range(6))
FAMILIES = ("save", "loss", "forced", "retry")


def grid():
    return islice(bursts(), 1024)


def histories():
    return enumerate(EVENTS)


def charge(profile):
    if profile not in PROFILES:
        raise ValueError("unknown cost profile")
    return int(profile != "exact")


def overrun(profile, i, retry):
    return 4 if profile == ("r" if retry else "s") + str(i) else 0
