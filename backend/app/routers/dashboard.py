import re
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_db
from app.deps import get_current_user, get_today
from app.models import Category, Expense, User
from app.schemas import CategoryOut
from app.services.analytics import operations as ops
from app.services.analytics.periods import month_bounds, shift_month
from app.services.analytics.plan import Plan
from app.services.analytics.periods import PeriodSpec

router = APIRouter(prefix="/api", tags=["dashboard"])


@router.get("/meta")
def meta(db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    from app.models import PaymentMethod
    cats = db.scalars(select(Category).order_by(Category.name)).all()
    return {"currency": settings.currency, "categories": [CategoryOut.model_validate(c) for c in cats],
            "payment_methods": [p.value for p in PaymentMethod],
            "llm_enabled": settings.llm_provider != "none" and bool(settings.llm_api_key),
            "llm_provider": settings.llm_provider if settings.llm_api_key else "none"}


def _daily_cumulative(db: Session, user_id: int, y: int, m: int, upto_day: int | None) -> list[float]:
    s, e = month_bounds(y, m)
    rows = db.execute(select(Expense.date, func.sum(Expense.amount))
                      .where(Expense.user_id == user_id, Expense.date >= s, Expense.date < e)
                      .group_by(Expense.date)).all()
    by_day = {d.day: float(t) for d, t in rows}
    n = (e - s).days if upto_day is None else min(upto_day, (e - s).days)
    out, run = [], 0.0
    for day in range(1, n + 1):
        run += by_day.get(day, 0.0)
        out.append(round(run, 2))
    return out


@router.get("/dashboard")
def dashboard(month: str | None = Query(None, description="YYYY-MM; defaults to the current month"),
              db: Session = Depends(get_db), user: User = Depends(get_current_user),
              today: date = Depends(get_today)):
    if month:
        if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month):
            raise HTTPException(422, "month must be YYYY-MM")
        y, m = int(month[:4]), int(month[5:])
    else:
        y, m = today.year, today.month
    spec = PeriodSpec(kind="month", year=y, month=m)
    cmp_ = ops.compare_periods(db, user.id, Plan(operation="compare_periods", period=spec), today)
    breakdown = ops.category_breakdown(db, user.id, Plan(operation="category_breakdown", period=spec), today)
    merchants = ops.top_merchants(db, user.id, Plan(operation="top_merchants", period=spec, limit=5), today)
    budgets = ops.budget_status(db, user.id, Plan(operation="budget_status", period=spec), today)
    # trend ending at the selected month
    trend = []
    for back in range(5, -1, -1):
        ty, tm = shift_month(y, m, -back)
        s, e = month_bounds(ty, tm)
        total = db.scalar(select(func.coalesce(func.sum(Expense.amount), 0))
                          .where(Expense.user_id == user.id, Expense.date >= s, Expense.date < e))
        trend.append({"month": f"{ty}-{tm:02d}", "total": ops.money(total)})
    is_current = (y, m) == (today.year, today.month)
    py, pm = shift_month(y, m, -1)
    f = cmp_.facts
    return {
        "month": f"{y}-{m:02d}", "label": f["current_period"], "previous_label": f["previous_period"],
        # headline = whole month so far; the comparison is like-for-like when the month is in progress
        "total": breakdown.facts["total"], "previous_total": f["previous_full_total"],
        "compare": {"basis": f["comparison_basis"], "partial": f["partial_period"], "days": f["days_compared"],
                    "current": f["current_total"], "previous": f["previous_total"],
                    "change": f["change"], "change_pct": f["change_pct"]},
        "transaction_count": sum(c["count"] for c in breakdown.facts["rows"]),
        "categories": breakdown.facts["rows"], "top_merchants": merchants.facts["rows"],
        "budgets": budgets.facts["rows"], "trend": trend,
        "pace": {"current": _daily_cumulative(db, user.id, y, m, today.day if is_current else None),
                 "previous": _daily_cumulative(db, user.id, py, pm, None),
                 "days_in_month": (month_bounds(y, m)[1] - month_bounds(y, m)[0]).days,
                 "today_day": today.day if is_current else None},
        "needs_review_count": db.scalar(select(func.count(Expense.id)).where(
            Expense.user_id == user.id, Expense.needs_review.is_(True))) or 0,
    }
