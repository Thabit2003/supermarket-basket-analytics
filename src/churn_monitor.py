"""
churn_monitor.py

ChurnMonitor: spots members who are drifting away, before they are gone.

The idea is a RELATIVE one. Someone who shops every week and has been away for six weeks is a
warning sign; someone who shops twice a year and has been away for six weeks is normal. So each
member is compared with their own rhythm:

    typical gap   the median number of days between their visits
    days away     days since their last visit (as of a chosen date)
    ratio         days away / typical gap

    ratio below 1.5      Active     (still inside their normal rhythm)
    ratio 1.5 to 3       Slipping   (clearly overdue)
    ratio 3 or more      At risk    (several visits missed)

Only members with at least 3 visits get a rhythm (2 visits give one gap, which tells us little).

evaluate() tests the rule honestly. It pretends it is an earlier date, flags members, then looks at
what they did in the next 180 days. If "At risk" members really are the ones who stop coming, they
will stay away more often than "Active" members do. If not, the rule is useless and
the result should say so.
"""

from datetime import date, timedelta
from statistics import median

from src.errors import BasketAtlasError


class ChurnError(BasketAtlasError):
    """Raised when the monitor cannot answer (bad date, bad setting)."""


class ChurnMonitor:

    def __init__(self, repository, slipping_ratio=1.5, risk_ratio=3.0):
        self.repository = repository
        self.slipping_ratio = slipping_ratio
        self.risk_ratio = risk_ratio

    def _visits(self):
        """member -> sorted list of visit dates (a date object per DISTINCT day)."""
        visits = {}
        for b in self.repository.search_baskets():
            visits.setdefault(b["member_id"], set()).add(date.fromisoformat(b["purchase_date"]))
        return {m: sorted(days) for m, days in visits.items()}

    @staticmethod
    def _parse(value, name):
        try:
            return date.fromisoformat(value)
        except (TypeError, ValueError):
            raise ChurnError(f"{name} must be a date like 2015-06-30.")

    def _status(self, ratio):
        if ratio >= self.risk_ratio:
            return "At risk"
        if ratio >= self.slipping_ratio:
            return "Slipping"
        return "Active"

    def assess(self, as_of=None, min_visits=3, visits=None):
        """One row per member with enough history, most overdue first."""
        visits = self._visits() if visits is None else visits
        if not visits:
            raise ChurnError("There are no visits to look at.")
        end = self._parse(as_of, "as_of") if as_of else max(days[-1] for days in visits.values())
        rows = []
        for member, days in visits.items():
            days = [d for d in days if d <= end]                # only what was known at that date
            if len(days) < min_visits:
                continue
            gaps = [(b - a).days for a, b in zip(days, days[1:])]
            typical = max(median(gaps), 1)                      # never divide by zero for same-week repeat visits
            away = (end - days[-1]).days
            ratio = away / typical
            rows.append({"member": member, "visits": len(days), "last_visit": days[-1].isoformat(),
                         "typical_gap_days": round(typical, 1), "days_away": away,
                         "ratio": round(ratio, 2), "status": self._status(ratio)})
        rows.sort(key=lambda r: (-r["ratio"], r["member"]))
        return {"as_of": end.isoformat(), "members_assessed": len(rows),
                "counts": {s: sum(1 for r in rows if r["status"] == s) for s in ("Active", "Slipping", "At risk")},
                "rows": rows}

    def evaluate(self, as_of="2015-06-30", horizon_days=180, min_visits=3):
        """Did the warning mean anything? Share of each status that never came back in the next horizon_days."""
        if horizon_days < 7:
            raise ChurnError("horizon_days must be at least 7.")
        visits = self._visits()
        end = self._parse(as_of, "as_of")
        if end + timedelta(days=horizon_days) > max(days[-1] for days in visits.values()):
            raise ChurnError("The data does not reach far enough past that date to check what happened next.")
        flagged = self.assess(as_of, min_visits, visits)
        result = {}
        for status in ("Active", "Slipping", "At risk"):
            group = [r for r in flagged["rows"] if r["status"] == status]
            gone = 0
            for r in group:
                came_back = any(end < d <= end + timedelta(days=horizon_days) for d in visits[r["member"]])
                gone += not came_back
            result[status] = {"members": len(group), "did_not_return": gone,
                              "did_not_return_rate": round(gone / len(group), 3) if group else None}
        everyone = sum(v["members"] for v in result.values())
        total_gone = sum(v["did_not_return"] for v in result.values())
        risk, active = result["At risk"]["did_not_return_rate"], result["Active"]["did_not_return_rate"]
        gap = None if risk is None or active is None else round(risk - active, 3)
        # a warning only means something if flagged members really do leave more often (5 points is a modest bar)
        predictive = gap is not None and gap >= 0.05
        verdict = ("At-risk members left clearly more often than active ones, so the warning is useful." if predictive
                   else "At-risk members were NOT noticeably more likely to leave than active ones, so on this "
                        "data the status describes past behaviour but does not predict the future.")
        return {"as_of": end.isoformat(), "horizon_days": horizon_days, "by_status": result,
                "overall_did_not_return_rate": round(total_gone / everyone, 3) if everyone else None,
                "gap_at_risk_minus_active": gap, "predictive": predictive, "verdict": verdict}
