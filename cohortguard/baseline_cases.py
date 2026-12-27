"""Separate verification workloads and the frozen wall-clock case registry."""

from dataclasses import dataclass
import hashlib
import json

from .deadline import Offer, check
from .wall_clock import Change, MS, POLICIES, Plan, matrix


FROZEN_SHA256 = "e29fb313dc0463496318b2ecd1501b5a7745ace30ccbcf9d04c9eb714a552361"
CHECK_PLAN = Plan((
    Offer("v0", "A", 1, 0, 850 * MS),
    Offer("v1", "B", 1, 0, 900 * MS),
    Offer("v2", "A", 1, 0, 600 * MS),
    Offer("v3", "C", 1, 20 * MS, 350 * MS),
    Offer("v4", "B", 1, 25 * MS, 950 * MS),
), (Change("A", 250 * MS),))
CHECKS = tuple(f"check-{engine}-{policy}" for engine in ("exec", "fork") for policy in POLICIES)


@dataclass(frozen=True)
class Case:
    name: str
    engine: str
    policy: str
    plan: Plan
    repeat: int | None = None

    def manifest(self):
        return dict(engine=self.engine, policy=self.policy, repeat=self.repeat, plan=self.plan.manifest())


def frozen_matrix():
    cases = list(matrix())
    encoded = (json.dumps(cases, indent=2) + "\n").encode()
    check(hashlib.sha256(encoded).hexdigest() == FROZEN_SHA256, "preregistered matrix changed")
    return cases


def resolve(name):
    if name in CHECKS:
        _, engine, policy = name.split("-")
        return Case(name, engine, policy, CHECK_PLAN)
    if name not in {f"matrix-{i:03}" for i in range(108)}:
        raise ValueError("unknown baseline case")
    row = frozen_matrix()[int(name[-3:])]
    plan = row["plan"]
    offers = tuple(Offer(o["task_id"], o["source"], o["work"], o["arrival"], o["deadline"])
                   for o in plan["offers"])
    case = Case(name, row["engine"], row["policy"],
                Plan(offers, tuple(Change(**c) for c in plan["changes"])), row["repeat"])
    check(case.manifest() == row, "case differs from frozen manifest")
    return case
