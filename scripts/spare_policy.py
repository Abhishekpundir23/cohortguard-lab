"""Choose a report before any withdrawal is visible. No grant operations."""

from dataclasses import dataclass

from .drain_inputs import TARGETS
from .live_inputs import CHOOSE, COMMIT, INIT, RECORD, REFUSAL, REGEN
from .live_oracle import schedule
from .spare_inputs import AUX_NS, PRIMARY, PROFILES, PUBLISH_NS, RULES, WINDOWS

ISOLATED, REACTIVE = -2, -1


@dataclass(frozen=True)
class Queue:
    builds: tuple
    aux: tuple
    mandatory: frozenset
    due: tuple
    order: tuple
    reference: int

    @classmethod
    def prepare(cls, jobs, profile):
        if profile not in PROFILES or len(jobs) != len(TARGETS):
            raise ValueError("unknown input")
        aux = tuple(job[0] for job in jobs)
        if any(aux.count(name) != 2 for name in (None, "X", "Y")):
            raise ValueError("invalid exposure mix")
        mandatory = frozenset(aux.index(s) for s in "XY") if profile == "required" else frozenset()
        builds = tuple(REGEN[job[1]] for job in jobs)
        due, _ = schedule(jobs)
        order = tuple(sorted(range(len(jobs)), key=due.__getitem__))
        return cls(builds, aux, mandatory, due, order, sum(builds) + 4 * AUX_NS)

    def eligible(self, window):
        if window not in WINDOWS:
            raise ValueError("unknown preparation window")
        return [i for i, source in enumerate(self.aux)
                if source and i not in self.mandatory and self.builds[i] <= window * 1_000_000]

    def forecast(self, changes, variant):
        """Predict timely IDs, preparation and service cost for a possible history."""
        prep = self.reference
        if variant == ISOLATED:
            prep -= (4 - len(self.mandatory)) * AUX_NS
        elif variant != REACTIVE:
            if variant not in self.eligible(max(WINDOWS)):
                raise ValueError("invalid spare")
            prep += self.builds[variant]
        elapsed = INIT + len(changes) * PUBLISH_NS
        gate = charged = allowed = 0
        retry = []
        for i in self.order:  # Complete the first sweep before paying for any rebuild.
            aux = self.aux[i]
            missing = aux is not None and aux in changes
            if TARGETS[i] in changes or (i in self.mandatory and missing):
                elapsed += CHOOSE + REFUSAL + RECORD
                continue
            allowed |= 1 << i
            if missing and variant not in (i, ISOLATED):
                elapsed += CHOOSE + REFUSAL + RECORD
                retry.append(i)
                continue
            elapsed += CHOOSE + COMMIT
            if elapsed <= self.due[i]:
                gate |= 1 << i
            if elapsed + prep <= self.reference + self.due[i]:
                charged |= 1 << i
        for i in retry:
            elapsed += self.builds[i] + CHOOSE + COMMIT
            if elapsed <= self.due[i]:
                gate |= 1 << i
            if elapsed + prep <= self.reference + self.due[i]:
                charged |= 1 << i
        return gate, charged, prep, elapsed, allowed

    def choose(self, rule, window):
        candidates = self.eligible(window)
        if rule not in RULES:
            raise ValueError("unknown rule")
        if rule == "isolated":
            return ISOLATED
        if rule == "reactive" or not candidates:
            return REACTIVE
        if rule == "alphabetic":
            return candidates[0]
        if rule == "earliest":
            return min(candidates, key=self.due.__getitem__)
        if rule == "longest":
            return min(candidates, key=lambda i: (-self.builds[i], self.due[i], i))
        if rule == "last_start":
            return min(candidates, key=lambda i: (self.due[i] - self.builds[i] - CHOOSE - COMMIT,
                                                  self.due[i], i))

        # Compare actual sets of report IDs. Equal counts can hide a displaced report.
        baseline = [self.forecast(change, REACTIVE)[0] for change in PRIMARY]
        options = []
        for i in candidates:
            gain = 0
            for change, keep in zip(PRIMARY, baseline, strict=True):
                timely = self.forecast(change, i)[0]
                if keep & ~timely:
                    break
                gain += (timely & ~keep).bit_count()
            else:
                if gain:
                    options.append((-gain, self.builds[i], self.due[i], i))
        return min(options)[-1] if options else REACTIVE
