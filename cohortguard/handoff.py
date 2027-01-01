"""Trusted local broker for withholding a not-yet-delivered report input."""

from threading import Lock

from .core import _identifier, _integer
from .readset import ReadSetController


class Notices:
    """One request's bounded, idempotent notice register.

    A notice can suppress a transfer. Settling it never restores a grant.
    Keep completed IDs until request teardown to ignore stale duplicates.
    """

    def __init__(self):
        self._lock = Lock()
        self._entries = {}

    def announce(self, token, name):
        _integer(token, "notice", 1)
        _identifier(name, "grant")
        with self._lock:
            if token in self._entries:
                if self._entries[token][0] != name:
                    raise ValueError("conflicting notice")
                return False
            if len(self._entries) >= 16:
                raise ValueError("notice capacity exceeded")
            self._entries[token] = name, True
            return True

    def settle(self, token, name):
        _integer(token, "notice", 1)
        _identifier(name, "grant")
        with self._lock:
            if token not in self._entries or self._entries[token][0] != name:
                raise ValueError("unmatched settlement")
            self._entries[token] = name, False

    def _select(self, rule, origins, extract, valid):
        # Only the trusted broker passes callbacks. Never run report code here.
        with self._lock:
            pending = sorted(t for t, (name, active) in self._entries.items()
                             if active and name in origins)
            if not valid():
                return "job_expired", None, pending
            if rule != "recheck" and pending:
                return rule, None, pending
            return "sent", extract(), pending


class HandoffController(ReadSetController):
    """Non-streaming handoff for fresh report epochs only.

    Acquire the SQLite writer before the notice lock. The publisher must
    release the notice lock before writing SQLite. The broker supplies the
    trusted queue binding and the certified pool. Only the chosen representation
    leaves this method. The existing escrow and effect checks remain separate.
    """

    def _after_grant_check(self):
        """Fixture barrier before notice inspection, never an authorization hook."""

    def transfer(self, worker, epoch, customer, group, route, pool, notices, rule):
        _identifier(worker, "worker")
        _integer(epoch, "epoch", 1)
        if (customer not in tuple("ABCDEF") or group not in ("X", "Y")
                or route not in ("V", "D") or rule not in ("recheck", "cancel", "park")):
            raise ValueError("invalid handoff recipe")
        origins = (customer, "DATA", route + group)

        def extract():
            source = pool["ABCDEF".index(customer)]
            if source.target != customer or source.snapshot != "s1":
                raise ValueError("wrong source binding")
            return source.partitions if route == "V" else source.detail

        with self._transaction() as db:
            state, error = self._worker(db, worker, epoch)
            if error or state["unknown"]:
                return error or "unknown_exposure", None, []
            grants = db.execute(
                """SELECT job_id, revoked, expires_at FROM exposures JOIN jobs
                   ON source_job_id=job_id WHERE worker_id=? AND epoch=?""",
                (worker, epoch)).fetchall()
            if {g["job_id"] for g in grants} != set(origins):
                return "wrong_origins", None, []
            if any(g["revoked"] for g in grants):
                return "job_revoked", None, []

            def current():
                now = self._now()
                return all(g["expires_at"] is None or now < g["expires_at"] for g in grants)

            if not current():
                return "job_expired", None, []
            self._after_grant_check()
            return notices._select(rule, origins, extract, current)
