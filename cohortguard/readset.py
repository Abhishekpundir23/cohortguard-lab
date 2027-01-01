"""Opt-in, all-or-none observations for a trusted two-route report broker."""

from .core import _identifier, _integer
from .temporal import TemporalController


class ReadSetController(TemporalController):
    def observe_report(self, worker_id: str, epoch: int, customer: str,
                       group: str, route: str) -> dict:
        """Record possible exposure before the broker hands out any input.

        The broker binds the job to the group and route. This is one check
        instant, not a lease. Later withdrawals still govern escrow release.
        """
        worker_id = _identifier(worker_id, "worker_id")
        epoch = _integer(epoch, "epoch", 1)
        for value, name, choices in ((customer, "customer", "ABCDEF"),
                                     (group, "group", "XY"), (route, "route", "DV")):
            if len(_identifier(value, name)) != 1 or value not in choices:
                raise ValueError(f"invalid report {name}")
        origins = (customer, "DATA", route + group)
        with self._transaction() as db:
            _, error = self._worker(db, worker_id, epoch)
            if error:
                return self._decision(False, error)
            grants = {row["job_id"]: row for row in db.execute(
                "SELECT job_id, revoked, expires_at FROM jobs WHERE job_id IN (?,?,?)", origins)}
            now = self._now()
            for name in origins:
                if name not in grants:
                    return self._decision(False, "unknown_job")
                grant = grants[name]
                if grant["revoked"]:
                    return self._decision(False, "job_revoked")
                if grant["expires_at"] is not None and now >= grant["expires_at"]:
                    return self._decision(False, "job_expired")

            for name in origins:
                db.execute(
                    """INSERT INTO exposures(worker_id, epoch, source_job_id) VALUES(?,?,?)
                       ON CONFLICT(worker_id, epoch, source_job_id) DO NOTHING""",
                    (worker_id, epoch, name))
                self._record(db, "read", worker_id=worker_id, epoch=epoch,
                             job_id=name, checked_at=now)
            return self._decision(True, "read_recorded")
