"""Analytics math is checked against hand-computed values (TODAY = 2026-10-15)."""
from datetime import date
from decimal import Decimal

import pytest

from app.models import CategorySource, PaymentMethod, User
from app.services.analytics import operations as ops
from app.services.analytics.periods import PeriodSpec, month_bounds, previous_period, resolve, shift_month
from app.services.analytics.plan import Plan
from app.services.expenses import category_map, new_expense
from tests.conftest import TODAY


@pytest.fixture()
def uid(db):
    u = User(email="calc@example.com", password_hash="x")
    db.add(u); db.commit()
    cats = category_map(db)
    rows = [  # (date, amount, merchant, category)
        ("2026-10-02", "100.00", "Swiggy", "dining"), ("2026-10-05", "250.50", "Zomato", "dining"),
        ("2026-10-07", "900.00", "BigBasket", "groceries"), ("2026-10-12", "49.50", "Uber", "transport"),
        ("2026-10-12", "7450.00", "IRCTC", "travel"),
        ("2026-09-03", "200.00", "Swiggy", "dining"), ("2026-09-20", "1000.00", "BigBasket", "groceries"),
        ("2026-09-25", "50.00", "Uber", "transport"),
        ("2026-08-15", "10.00", "Uber", "transport"),
        ("2026-10-20", "999.00", "FutureShop", "shopping"),  # after TODAY but inside October
        ("2025-10-10", "5.00", "OldYear", "other"),
    ]
    for d, a, m, c in rows:
        db.add(new_expense(u.id, cats[c], date.fromisoformat(d), Decimal(a), m, "", PaymentMethod.card,
                           CategorySource.user, None, False))
    db.commit()
    return u.id


def run(db, uid, **kw):
    return ops.execute(db, uid, Plan(**kw), TODAY)


def test_total_spend_month_and_category_filter(db, uid):
    r = run(db, uid, operation="total_spend", period=PeriodSpec(kind="this_month"))
    assert r.facts["total"] == 100 + 250.5 + 900 + 49.5 + 7450 + 999 and r.facts["transaction_count"] == 6
    f = run(db, uid, operation="total_spend", period=PeriodSpec(kind="last_month"), categories=["dining"]).facts
    assert f["total"] == 200.0 and f["transaction_count"] == 1 and f["average_transaction"] == 200.0


def test_total_spend_multi_category_food(db, uid):
    f = run(db, uid, operation="total_spend", period=PeriodSpec(kind="this_month"),
            categories=["dining", "groceries"]).facts
    assert f["total"] == 1250.5


def test_merchant_filter_is_literal_not_wildcard(db, uid):
    assert run(db, uid, operation="total_spend", period=PeriodSpec(kind="this_year"), merchant="swiggy").facts["total"] == 300.0
    with pytest.raises(ValueError):  # '%' has no letters/digits: rejected instead of matching every row
        Plan(operation="total_spend", period=PeriodSpec(kind="this_year"), merchant="%")
    assert run(db, uid, operation="total_spend", period=PeriodSpec(kind="this_year"), merchant="' OR 1=1 --").facts["total"] == 0.0


def test_empty_period_returns_zero_not_error(db, uid):
    f = run(db, uid, operation="total_spend", period=PeriodSpec(kind="month", year=2020, month=1)).facts
    assert f["total"] == 0.0 and f["transaction_count"] == 0 and f["average_transaction"] == 0.0


def test_category_breakdown_shares(db, uid):
    f = run(db, uid, operation="category_breakdown", period=PeriodSpec(kind="last_month")).facts
    assert f["total"] == 1250.0
    shares = {r["category"]: r["share_pct"] for r in f["rows"]}
    assert shares == {"groceries": 80.0, "dining": 16.0, "transport": 4.0}
    assert abs(sum(shares.values()) - 100) < 0.01 and f["rows"][0]["category"] == "groceries"


def test_compare_periods_default_previous_month(db, uid):
    f = run(db, uid, operation="compare_periods", period=PeriodSpec(kind="this_month")).facts
    # Oct 15 is mid-month, so compare Oct 1-15 with Sep 1-15 (not with all of September)
    assert f["partial_period"] is True and f["days_compared"] == 15
    assert f["current_total"] == 8750.0 and f["previous_total"] == 200.0 and f["previous_full_total"] == 1250.0
    assert f["change"] == 8550.0 and f["change_pct"] == round(8550 / 200 * 100, 1)
    assert f["previous_period"] == "September 2026"
    top = f["category_changes"][0]
    assert top["category"] == "travel" and top["change"] == 7450.0 and top["change_pct"] is None  # prior was 0
    irctc = next(m for m in f["merchant_changes"] if m["merchant"] == "IRCTC")
    assert irctc["new_this_period"] is True


def test_complete_periods_are_compared_in_full(db, uid):
    f = run(db, uid, operation="compare_periods", period=PeriodSpec(kind="last_month")).facts
    assert f["partial_period"] is False and f["current_total"] == 1250.0 and f["previous_total"] == 10.0


def test_future_dated_rows_are_excluded_from_like_for_like_but_not_month_total(db, uid):
    cmp_ = run(db, uid, operation="compare_periods", period=PeriodSpec(kind="this_month")).facts
    assert all(m["merchant"] != "FutureShop" for m in cmp_["merchant_changes"])
    assert run(db, uid, operation="total_spend", period=PeriodSpec(kind="this_month")).facts["total"] == 9749.0


def test_compare_periods_evidence_contains_the_driver(db, uid):
    r = run(db, uid, operation="compare_periods", period=PeriodSpec(kind="this_month"))
    assert r.evidence[0].merchant == "IRCTC"
    assert len({e.id for e in r.evidence}) == len(r.evidence)


def test_compare_with_explicit_period_and_decrease(db, uid):
    f = run(db, uid, operation="compare_periods", period=PeriodSpec(kind="last_month"),
            compare_to=PeriodSpec(kind="this_month")).facts
    assert f["change"] == 1250.0 - 9749.0 and f["change_pct"] < 0


def test_compare_when_previous_is_empty_has_no_percentage(db, uid):
    f = run(db, uid, operation="compare_periods", period=PeriodSpec(kind="month", year=2026, month=8)).facts
    assert f["previous_total"] == 0.0 and f["change_pct"] is None


def test_top_merchants(db, uid):
    rows = run(db, uid, operation="top_merchants", period=PeriodSpec(kind="this_month"), limit=2).facts["rows"]
    assert [r["merchant"] for r in rows] == ["IRCTC", "FutureShop"]


def test_monthly_trend_covers_requested_months(db, uid):
    rows = run(db, uid, operation="monthly_trend", months=3).facts["rows"]
    assert [r["month"] for r in rows] == ["2026-08", "2026-09", "2026-10"]
    assert [r["total"] for r in rows] == [10.0, 1250.0, 9749.0]


def test_budget_status(db, uid):
    from app.models import Budget
    cats = category_map(db)
    db.add(Budget(user_id=uid, category_id=cats["dining"].id, monthly_limit=Decimal("300")))
    db.add(Budget(user_id=uid, category_id=cats["groceries"].id, monthly_limit=Decimal("1000")))
    db.commit()
    rows = {r["category"]: r for r in run(db, uid, operation="budget_status").facts["rows"]}
    assert rows["dining"]["spent"] == 350.5 and rows["dining"]["over_budget"] is True
    assert rows["dining"]["remaining"] == -50.5 and rows["dining"]["used_pct"] == 116.8
    assert rows["groceries"]["over_budget"] is False and rows["groceries"]["remaining"] == 100.0


def test_money_has_no_float_drift(db):
    u = User(email="drift@example.com", password_hash="x"); db.add(u); db.commit()
    cats = category_map(db)
    for _ in range(10):
        db.add(new_expense(u.id, cats["other"], date(2026, 10, 1), Decimal("0.10"), "Penny", "",
                           PaymentMethod.cash, CategorySource.user, None, False))
    db.commit()
    assert run(db, u.id, operation="total_spend", period=PeriodSpec(kind="this_month")).facts["total"] == 1.0


# ---- period arithmetic ----
def test_year_boundaries():
    assert month_bounds(2026, 12) == (date(2026, 12, 1), date(2027, 1, 1))
    assert shift_month(2026, 1, -1) == (2025, 12) and shift_month(2026, 12, 1) == (2027, 1)
    jan = resolve(PeriodSpec(kind="this_month"), date(2026, 1, 20))
    prev = previous_period(jan, date(2026, 1, 20))
    assert (prev.start, prev.end) == (date(2025, 12, 1), date(2026, 1, 1))


def test_rolling_windows_and_leap_february():
    p = resolve(PeriodSpec(kind="last_7_days"), date(2026, 10, 15))
    assert (p.start, p.end) == (date(2026, 10, 9), date(2026, 10, 16))
    assert month_bounds(2028, 2)[1] == date(2028, 3, 1)
    prev = previous_period(p, date(2026, 10, 15))
    assert prev.end == p.start and (prev.end - prev.start).days == 7


def test_invalid_period_specs_rejected():
    for bad in ({"kind": "month"}, {"kind": "month", "year": 2026, "month": 13}, {"kind": "forever"}):
        with pytest.raises(Exception):
            PeriodSpec(**bad)
