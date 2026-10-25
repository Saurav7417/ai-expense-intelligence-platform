"""Allowlisted, read-only analytics. All money math is done here (SQL + Decimal), never by an LLM.

Every function takes `user_id` from the authenticated session, never from a plan or a model.
"""
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Budget, Category, Expense
from app.services.analytics.periods import (Period, PeriodSpec, month_bounds, month_label,
                                            previous_period, resolve, shift_month)
from app.services.analytics.plan import Plan
from app.services.sanitize import normalize_merchant

ZERO = Decimal("0")


def money(v) -> float:
    return float(round(Decimal(v or 0), 2))


def pct(part, whole) -> float | None:
    return None if not whole else round(float(Decimal(part) / Decimal(whole) * 100), 1)


@dataclass
class OperationResult:
    operation: str
    facts: dict
    evidence: list[Expense] = field(default_factory=list)


def _filters(user_id: int, start: date, end: date, plan: Plan | None, cat_ids: list[int] | None):
    conds = [Expense.user_id == user_id, Expense.date >= start, Expense.date < end]
    if cat_ids:
        conds.append(Expense.category_id.in_(cat_ids))
    if plan and plan.merchant:
        conds.append(Expense.merchant_norm.contains(normalize_merchant(plan.merchant), autoescape=True))
    return conds


def _cat_ids(db: Session, plan: Plan) -> list[int] | None:
    if not plan.categories:
        return None
    slugs = [c.value for c in plan.categories]
    return list(db.scalars(select(Category.id).where(Category.slug.in_(slugs))))


def _total(db: Session, conds) -> tuple[Decimal, int]:
    total, count = db.execute(
        select(func.coalesce(func.sum(Expense.amount), 0), func.count(Expense.id)).where(*conds)).one()
    return Decimal(total), int(count)


def _by_category(db: Session, user_id: int, start: date, end: date) -> dict[str, tuple[str, Decimal, int]]:
    rows = db.execute(
        select(Category.slug, Category.name, func.sum(Expense.amount), func.count(Expense.id))
        .join(Category, Category.id == Expense.category_id)
        .where(*_filters(user_id, start, end, None, None)).group_by(Category.slug, Category.name)).all()
    return {r[0]: (r[1], Decimal(r[2]), int(r[3])) for r in rows}


def _by_merchant(db: Session, user_id: int, start: date, end: date) -> dict[str, tuple[str, Decimal, int]]:
    rows = db.execute(
        select(Expense.merchant_norm, func.max(Expense.merchant), func.sum(Expense.amount),
               func.count(Expense.id))
        .where(*_filters(user_id, start, end, None, None)).group_by(Expense.merchant_norm)).all()
    return {r[0]: (r[1], Decimal(r[2]), int(r[3])) for r in rows}


def _largest(db: Session, conds, n: int = 10) -> list[Expense]:
    return list(db.scalars(select(Expense).where(*conds).order_by(Expense.amount.desc(), Expense.id).limit(n)))


def total_spend(db: Session, user_id: int, plan: Plan, today: date) -> OperationResult:
    p = resolve(plan.period, today)  # type: ignore[arg-type]
    conds = _filters(user_id, p.start, p.end, plan, _cat_ids(db, plan))
    total, count = _total(db, conds)
    return OperationResult("total_spend", {
        "period": p.label, "total": money(total), "transaction_count": count,
        "average_transaction": money(total / count) if count else 0.0,
        "categories": [c.value for c in plan.categories] if plan.categories else None,
        "merchant": plan.merchant}, _largest(db, conds))


def category_breakdown(db: Session, user_id: int, plan: Plan, today: date) -> OperationResult:
    p = resolve(plan.period, today)  # type: ignore[arg-type]
    cats = _by_category(db, user_id, p.start, p.end)
    total = sum((v[1] for v in cats.values()), ZERO)
    rows = [{"category": slug, "name": name, "total": money(t), "count": n, "share_pct": pct(t, total)}
            for slug, (name, t, n) in sorted(cats.items(), key=lambda kv: -kv[1][1])]
    return OperationResult("category_breakdown", {"period": p.label, "total": money(total), "rows": rows},
                           _largest(db, _filters(user_id, p.start, p.end, None, None)))


def top_merchants(db: Session, user_id: int, plan: Plan, today: date) -> OperationResult:
    p = resolve(plan.period, today)  # type: ignore[arg-type]
    cat_ids = _cat_ids(db, plan)
    q = (select(Expense.merchant_norm, func.max(Expense.merchant), func.sum(Expense.amount),
                func.count(Expense.id))
         .where(*_filters(user_id, p.start, p.end, None, cat_ids))
         .group_by(Expense.merchant_norm).order_by(func.sum(Expense.amount).desc()).limit(plan.limit))
    rows = [{"merchant": r[1], "total": money(r[2]), "count": int(r[3])} for r in db.execute(q)]
    return OperationResult("top_merchants", {"period": p.label, "rows": rows},
                           _largest(db, _filters(user_id, p.start, p.end, None, cat_ids)))


def compare_periods(db: Session, user_id: int, plan: Plan, today: date) -> OperationResult:
    cur = resolve(plan.period, today)  # type: ignore[arg-type]
    prev = resolve(plan.compare_to, today) if plan.compare_to else previous_period(cur, today)
    cur_start, cur_end, prev_start, prev_end = cur.start, cur.end, prev.start, prev.end

    # An in-progress period (e.g. this month, on the 25th) must not be compared with a complete one:
    # that would make almost any month look like a decrease. Compare the same number of elapsed days.
    partial = cur_start <= today and today + timedelta(days=1) < cur_end and plan.compare_to is None
    days = (today - cur_start).days + 1 if partial else None
    if partial:
        cur_end = today + timedelta(days=1)
        prev_end = min(prev_start + timedelta(days=days), prev.end)  # type: ignore[arg-type]
    prev_full_total, _ = _total(db, _filters(user_id, prev.start, prev.end, None, None))

    cur_total, cur_n = _total(db, _filters(user_id, cur_start, cur_end, None, None))
    prev_total, prev_n = _total(db, _filters(user_id, prev_start, prev_end, None, None))
    delta = cur_total - prev_total

    cc, pc = _by_category(db, user_id, cur_start, cur_end), _by_category(db, user_id, prev_start, prev_end)
    cat_rows = []
    for slug in set(cc) | set(pc):
        name = (cc.get(slug) or pc[slug])[0]
        c, p_ = (cc[slug][1] if slug in cc else ZERO), (pc[slug][1] if slug in pc else ZERO)
        cat_rows.append({"category": slug, "name": name, "current": money(c), "previous": money(p_),
                         "change": money(c - p_), "change_pct": pct(c - p_, p_)})
    cat_rows.sort(key=lambda r: -abs(r["change"]))

    cm, pm = _by_merchant(db, user_id, cur_start, cur_end), _by_merchant(db, user_id, prev_start, prev_end)
    m_rows = []
    for key in set(cm) | set(pm):
        c, p_ = (cm[key][1] if key in cm else ZERO), (pm[key][1] if key in pm else ZERO)
        m_rows.append({"merchant": (cm.get(key) or pm[key])[0], "current": money(c), "previous": money(p_),
                       "change": money(c - p_), "new_this_period": key not in pm})
    m_rows.sort(key=lambda r: -abs(r["change"]))

    facts = {
        "current_period": cur.label, "previous_period": prev.label,
        "partial_period": partial, "days_compared": days,
        "comparison_basis": (f"first {days} days of each period" if partial else "full periods"),
        "current_total": money(cur_total), "previous_total": money(prev_total),
        "previous_full_total": money(prev_full_total),
        "change": money(delta), "change_pct": pct(delta, prev_total),
        "current_count": cur_n, "previous_count": prev_n,
        "current_avg_transaction": money(cur_total / cur_n) if cur_n else 0.0,
        "previous_avg_transaction": money(prev_total / prev_n) if prev_n else 0.0,
        "category_changes": cat_rows[:6], "merchant_changes": m_rows[:5],
    }
    evidence: list[Expense] = []
    if cat_rows and delta != 0:
        top = max(cat_rows, key=lambda r: r["change"]) if delta > 0 else min(cat_rows, key=lambda r: r["change"])
        ids = list(db.scalars(select(Category.id).where(Category.slug == top["category"])))
        evidence = _largest(db, _filters(user_id, cur_start, cur_end, None, ids), 8)
    seen = {e.id for e in evidence}
    evidence += [e for e in _largest(db, _filters(user_id, cur_start, cur_end, None, None), 5)
                 if e.id not in seen]
    return OperationResult("compare_periods", facts, evidence)


def monthly_trend(db: Session, user_id: int, plan: Plan, today: date) -> OperationResult:
    rows = []
    for back in range(plan.months - 1, -1, -1):
        y, m = shift_month(today.year, today.month, -back)
        s, e = month_bounds(y, m)
        total, n = _total(db, _filters(user_id, s, e, None, _cat_ids(db, plan)))
        rows.append({"month": f"{y}-{m:02d}", "label": month_label(y, m), "total": money(total), "count": n})
    s0, _ = month_bounds(*shift_month(today.year, today.month, -(plan.months - 1)))
    return OperationResult("monthly_trend", {"rows": rows},
                           _largest(db, _filters(user_id, s0, month_bounds(today.year, today.month)[1], None, None), 5))


def budget_status(db: Session, user_id: int, plan: Plan, today: date) -> OperationResult:
    p = resolve(plan.period or PeriodSpec(kind="this_month"), today)
    spent = _by_category(db, user_id, p.start, p.end)
    budgets = db.scalars(select(Budget).where(Budget.user_id == user_id)).all()
    rows = []
    for b in budgets:
        used = spent.get(b.category.slug, (None, ZERO, 0))[1]
        rows.append({"category": b.category.slug, "name": b.category.name, "limit": money(b.monthly_limit),
                     "spent": money(used), "remaining": money(b.monthly_limit - used),
                     "used_pct": pct(used, b.monthly_limit), "over_budget": used > b.monthly_limit})
    rows.sort(key=lambda r: -(r["used_pct"] or 0))
    return OperationResult("budget_status", {"period": p.label, "rows": rows})


OPERATIONS = {
    "total_spend": total_spend, "category_breakdown": category_breakdown, "top_merchants": top_merchants,
    "compare_periods": compare_periods, "monthly_trend": monthly_trend, "budget_status": budget_status,
}


def execute(db: Session, user_id: int, plan: Plan, today: date) -> OperationResult:
    return OPERATIONS[plan.operation](db, user_id, plan, today)
