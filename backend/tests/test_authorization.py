"""Tenant isolation: one user must never see or change another user's data."""
from datetime import date
from decimal import Decimal

from tests.conftest import FakeLLM, add_expense, register


def test_other_users_expense_is_invisible_everywhere(client, alice, bob):
    e = add_expense(client, alice, merchant="AliceSecretShop")
    path = f"/api/expenses/{e['id']}"
    assert client.get(path, headers=bob).status_code == 404            # 404, not 403: no existence leak
    assert client.patch(path, json={"amount": "1"}, headers=bob).status_code == 404
    assert client.post(path + "/confirm-category", headers=bob).status_code == 404
    assert client.delete(path, headers=bob).status_code == 404
    assert client.get(path, headers=alice).json()["amount"] == 100.0   # untouched
    assert client.get("/api/expenses", headers=bob).json()["total"] == 0
    assert client.get("/api/expenses?q=AliceSecret", headers=bob).json()["total"] == 0


def test_dashboard_and_budgets_are_per_user(client, alice, bob):
    add_expense(client, alice, amount="5000", category="dining", date="2026-10-05")
    client.put("/api/budgets/1", json={"monthly_limit": "100"}, headers=alice)
    d = client.get("/api/dashboard", headers=bob).json()
    assert d["total"] == 0 and d["categories"] == [] and d["top_merchants"] == []
    assert client.get("/api/budgets", headers=bob).json() == []
    assert client.delete("/api/budgets/1", headers=bob).status_code == 404


def test_insights_only_use_callers_data(client, alice, bob, llm_holder):
    add_expense(client, alice, merchant="AliceSecretShop", amount="777", date="2026-10-05")
    r = client.post("/api/insights/ask", json={"question": "how much did I spend this month"}, headers=bob).json()
    assert r["facts"]["total"] == 0 and r["evidence"] == []
    assert "AliceSecretShop" not in str(r)
    r = client.post("/api/insights/ask", json={"question": "top merchants this month"}, headers=bob).json()
    assert r["facts"]["rows"] == []


def test_model_cannot_smuggle_a_user_id_into_a_plan(client, alice, bob, llm_holder):
    add_expense(client, alice, amount="777", date="2026-10-05")
    # A (hypothetically manipulated) model tries to target user 1 while Bob is asking.
    llm_holder["llm"] = FakeLLM(lambda s, u: {"operation": "total_spend", "period": {"kind": "this_month"}, "user_id": 1})
    r = client.post("/api/insights/ask", json={"question": "how much did I spend this month"}, headers=bob).json()
    assert r["plan_source"] == "rules" and r["facts"]["total"] == 0  # plan rejected; bob's own data only


def test_merchant_rules_do_not_leak_between_users(client, alice, bob):
    e = client.post("/api/expenses", json={"date": "2026-10-10", "amount": "5", "merchant": "Raju Tailors"}, headers=alice).json()
    client.patch(f"/api/expenses/{e['id']}", json={"category": "shopping"}, headers=alice)
    j = client.post("/api/expenses", json={"date": "2026-10-10", "amount": "5", "merchant": "Raju Tailors"}, headers=bob).json()
    assert j["category_source"] == "fallback"


def test_import_duplicate_detection_ignores_other_users_rows(client, alice, bob):
    add_expense(client, alice, date="2026-10-05", amount="100.00", merchant="Swiggy", category="dining")
    csv = b"date,amount,merchant\n2026-10-05,100.00,Swiggy\n"
    r = client.post("/api/imports/preview", files={"file": ("a.csv", csv)}, headers=bob).json()
    assert r["rows"][0]["status"] == "ok"
    r = client.post("/api/imports/preview", files={"file": ("a.csv", csv)}, headers=alice).json()
    assert r["rows"][0]["status"] == "duplicate_existing"


def test_commit_only_writes_to_callers_account(client, alice, bob, db):
    from sqlalchemy import select
    from app.models import Expense
    body = {"rows": [{"date": "2026-10-05", "amount": "10.00", "merchant": "X", "category": "other", "user_id": 1}]}
    assert client.post("/api/imports/commit", json=body, headers=bob).json()["imported"] == 1
    owners = {e.user_id for e in db.scalars(select(Expense))}
    assert len(owners) == 1 and client.get("/api/expenses", headers=alice).json()["total"] == 0


def test_tokens_from_deleted_users_stop_working(client, db):
    from sqlalchemy import delete
    from app.models import User
    h = register(client, "gone@example.com")
    db.execute(delete(User)); db.commit()
    assert client.get("/api/auth/me", headers=h).status_code == 401
