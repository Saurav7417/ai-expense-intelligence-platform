"""Deterministic date-range resolution. The LLM never computes dates; it names a period."""
import calendar
from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel, model_validator


class PeriodSpec(BaseModel):
    kind: Literal["this_month", "last_month", "this_year", "last_year",
                  "last_7_days", "last_30_days", "month"]
    year: int | None = None
    month: int | None = None

    @model_validator(mode="after")
    def _check(self):
        if self.kind == "month":
            if self.year is None or self.month is None:
                raise ValueError("kind=month requires year and month")
            if not (1 <= self.month <= 12 and 2000 <= self.year <= 2100):
                raise ValueError("year/month out of range")
        return self


class Period(BaseModel):
    start: date
    end: date  # exclusive
    label: str
    spec: PeriodSpec


def month_bounds(y: int, m: int) -> tuple[date, date]:
    start = date(y, m, 1)
    end = date(y + (m == 12), (m % 12) + 1, 1)
    return start, end


def shift_month(y: int, m: int, delta: int) -> tuple[int, int]:
    idx = y * 12 + (m - 1) + delta
    return idx // 12, idx % 12 + 1


def month_label(y: int, m: int) -> str:
    return f"{calendar.month_name[m]} {y}"


def resolve(spec: PeriodSpec, today: date) -> Period:
    k = spec.kind
    if k in ("this_month", "last_month", "month"):
        if k == "this_month":
            y, m = today.year, today.month
        elif k == "last_month":
            y, m = shift_month(today.year, today.month, -1)
        else:
            y, m = spec.year, spec.month  # type: ignore[assignment]
        s, e = month_bounds(y, m)
        return Period(start=s, end=e, label=month_label(y, m), spec=spec)
    if k in ("this_year", "last_year"):
        y = today.year - (k == "last_year")
        return Period(start=date(y, 1, 1), end=date(y + 1, 1, 1), label=str(y), spec=spec)
    days = 7 if k == "last_7_days" else 30
    return Period(start=today - timedelta(days=days - 1), end=today + timedelta(days=1),
                  label=f"the last {days} days", spec=spec)


def previous_period(p: Period, today: date) -> Period:
    """The comparable period immediately before p."""
    k = p.spec.kind
    if k in ("this_month", "last_month", "month"):
        y, m = shift_month(p.start.year, p.start.month, -1)
        s, e = month_bounds(y, m)
        return Period(start=s, end=e, label=month_label(y, m),
                      spec=PeriodSpec(kind="month", year=y, month=m))
    if k in ("this_year", "last_year"):
        y = p.start.year - 1
        return Period(start=date(y, 1, 1), end=date(y + 1, 1, 1), label=str(y),
                      spec=PeriodSpec(kind="last_year" if y == today.year - 1 else "this_year"))
    n = (p.end - p.start).days
    return Period(start=p.start - timedelta(days=n), end=p.start,
                  label=f"the {n} days before", spec=p.spec)
