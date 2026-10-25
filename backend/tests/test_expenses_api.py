import pytest

from tests.conftest import FakeLLM, add_expense


def test_create_with_explicit_category(client, alice):
    e = add_expense(client, alice, merchant="Zara", category="shopping", amount="5990.00")
    assert e["category"]["slug"] == "shopping" and e["category_source"] == "user" and e["needs_review"] is False
    assert e["amount"] == 5990.0


def test_create_without_category_uses_rules_when_no_llm(client, alice):
    r = client.post("/api/expenses", json={"date": "2026-10-10", "amount": "250", "merchant": "Swiggy"}, headers=alice)
    j = r.json()
    assert (j["category"]["slug"], j["category_source"]) == ("dining", "rules")


def test_create_without_category_unknown_merchant_goes_to_review(client, alice):
    j = client.post("/api/expenses", json={"date": "2026-10-10", "amount": "10", "merchant": "Zork"}, headers=alice).json()
    assert (j["category"]["slug"], j["category_source"], j["needs_review"]) == ("other", "fallback", True)


def test_create_uses_llm_suggestion_and_records_confidence(client, alice, llm_holder):
    llm_holder["llm"] = FakeLLM({"results": [{"id": 0, "category": "health", "confidence": 0.55}]})
    j = client.post("/api/expenses", json={"date": "2026-10-10", "amount": "10", "merchant": "Zork"}, headers=alice).json()
    assert (j["category"]["slug"], j["category_source"], j["category_confidence"], j["needs_review"]) == ("health", "llm", 0.55, True)


def test_create_survives_provider_failure(client, alice, llm_holder):
    from app.services.llm_client import LLMError
    llm_holder["llm"] = FakeLLM(LLMError("timeout"))
    r = client.post("/api/expenses", json={"date": "2026-10-10", "amount": "99", "merchant": "Uber"}, headers=alice)
    assert r.status_code == 201 and r.json()["category"]["slug"] == "transport"


@pytest.mark.parametrize("patch", [
    {"amount": "0"}, {"amount": "-5"}, {"amount": "1.234"}, {"amount": "99999999999"}, {"merchant": ""},
    {"date": "31-02-2026"}, {"category": "crypto"}, {"payment_method": "barter"}, {"description": "x" * 301},
])
def test_validation_rejects_bad_input(client, alice, patch):
    body = {"date": "2026-10-10", "amount": "10", "merchant": "M", "category": "other", **patch}
    assert client.post("/api/expenses", json=body, headers=alice).status_code == 422


def test_update_and_delete(client, alice):
    e = add_expense(client, alice)
    r = client.patch(f"/api/expenses/{e['id']}", json={"amount": "55.55", "merchant": "New Name"}, headers=alice)
    assert r.json()["amount"] == 55.55 and r.json()["merchant"] == "New Name"
    assert client.patch(f"/api/expenses/{e['id']}", json={"amount": None}, headers=alice).status_code == 422
    assert client.delete(f"/api/expenses/{e['id']}", headers=alice).status_code == 204
    assert client.get(f"/api/expenses/{e['id']}", headers=alice).status_code == 404


def test_correcting_category_learns_a_merchant_rule(client, alice):
    e = client.post("/api/expenses", json={"date": "2026-10-10", "amount": "600", "merchant": "Raju Tailors"}, headers=alice).json()
    assert e["needs_review"] is True
    fixed = client.patch(f"/api/expenses/{e['id']}", json={"category": "shopping"}, headers=alice).json()
    assert (fixed["category"]["slug"], fixed["category_source"], fixed["needs_review"]) == ("shopping", "user", False)
    nxt = client.post("/api/expenses", json={"date": "2026-10-11", "amount": "700", "merchant": "RAJU  tailors!"}, headers=alice).json()
    assert (nxt["category"]["slug"], nxt["category_source"]) == ("shopping", "user_rule")


def test_correction_without_learning(client, alice):
    e = client.post("/api/expenses", json={"date": "2026-10-10", "amount": "600", "merchant": "Raju Tailors"}, headers=alice).json()
    client.patch(f"/api/expenses/{e['id']}", json={"category": "shopping", "learn_merchant_rule": False}, headers=alice)
    nxt = client.post("/api/expenses", json={"date": "2026-10-11", "amount": "700", "merchant": "Raju Tailors"}, headers=alice).json()
    assert nxt["category_source"] == "fallback"


def test_confirm_category_clears_review_flag(client, alice):
    e = client.post("/api/expenses", json={"date": "2026-10-10", "amount": "5", "merchant": "Zork"}, headers=alice).json()
    c = client.post(f"/api/expenses/{e['id']}/confirm-category", headers=alice).json()
    assert c["needs_review"] is False and c["category_source"] == "user"


def test_suggest_category_endpoint_does_not_save(client, alice):
    r = client.post("/api/expenses/suggest-category", json={"merchant": "Netflix"}, headers=alice).json()
    assert r["category"] == "subscriptions"
    assert client.get("/api/expenses", headers=alice).json()["total"] == 0


@pytest.fixture()
def populated(client, alice):
    data = [("2026-10-01", "100", "Swiggy", "dining", "upi", "pizza night"),
            ("2026-10-03", "2500", "Amazon", "shopping", "card", "headphones"),
            ("2026-09-15", "40", "Uber", "transport", "cash", ""),
            ("2026-09-16", "60", "Uber", "transport", "card", "100% airport ride"),
            ("2026-08-01", "999", "Netflix", "subscriptions", "card", "")]
    for d, a, m, c, pm, desc in data:
        add_expense(client, alice, date=d, amount=a, merchant=m, category=c, payment_method=pm, description=desc)
    return alice


def ids(client, h, **params):
    return [e["merchant"] for e in client.get("/api/expenses", params=params, headers=h).json()["items"]]


def test_list_filters(client, populated):
    h = populated
    assert ids(client, h, category="transport") == ["Uber", "Uber"]
    assert ids(client, h, payment_method="cash") == ["Uber"]
    assert ids(client, h, date_from="2026-10-01") == ["Amazon", "Swiggy"]
    assert ids(client, h, date_to="2026-09-30", date_from="2026-09-01") == ["Uber", "Uber"]
    assert ids(client, h, min_amount="1000") == ["Amazon"]
    assert ids(client, h, max_amount="50") == ["Uber"]
    assert client.get("/api/expenses?category=nope", headers=h).status_code == 422


def test_search_matches_merchant_and_description_case_insensitively(client, populated):
    assert ids(client, populated, q="PIZZA") == ["Swiggy"]
    assert ids(client, populated, q="amaz") == ["Amazon"]


def test_search_treats_like_wildcards_literally(client, populated):
    assert ids(client, populated, q="%") == ["Uber"]       # only the description containing a literal '%'
    assert ids(client, populated, q="_") == []


def test_sorting_and_pagination(client, populated):
    assert ids(client, populated, sort="amount_desc")[:2] == ["Amazon", "Netflix"]
    page2 = client.get("/api/expenses?page_size=2&page=2", headers=populated).json()
    assert page2["total"] == 5 and len(page2["items"]) == 2 and page2["page"] == 2
    assert client.get("/api/expenses?page_size=1000", headers=populated).status_code == 422
    assert client.get("/api/expenses?page=0", headers=populated).status_code == 422
