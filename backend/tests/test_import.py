import pytest

from app.services.csv_import import CsvError, parse_amount, parse_csv
from tests.conftest import FakeLLM, add_expense

GOOD = b"""date,amount,merchant,description,payment_method
2026-10-01,"1,240.50",BigBasket,weekly vegetables,UPI
2026-10-02,250,Swiggy,dinner,credit card
2026-10-03,60,Uber,,cash
"""


# ---- parser unit tests ----
def test_parse_basic_and_aliases():
    rows = parse_csv(b"Transaction Date,Debit,Payee,Memo\n2026-10-01,Rs. 99.50,Shop,hello\n")
    r = rows[0]
    assert (str(r.date), str(r.amount), r.merchant, r.description, r.errors) == ("2026-10-01", "99.50", "Shop", "hello", [])


def test_parse_semicolon_delimiter_and_bom():
    rows = parse_csv("\ufeffdate;amount;merchant\n2026-10-01;10;Shop\n".encode())
    assert rows[0].merchant == "Shop" and not rows[0].errors


@pytest.mark.parametrize("fmt,raw", [("dmy", "05/10/2026"), ("mdy", "10/05/2026"), ("iso", "2026-10-05")])
def test_date_formats(fmt, raw):
    r = parse_csv(f"date,amount,merchant\n{raw},1,X\n".encode(), fmt)[0]
    assert str(r.date) == "2026-10-05"


@pytest.mark.parametrize("amount", ["", "abc", "12abc34", "-5", "0", "(50.00)", "1.999", "99999999999"])
def test_bad_amounts_flag_the_row(amount):
    r = parse_csv(f"date,amount,merchant\n2026-10-01,{amount},X\n".encode())[0]
    assert r.errors and r.amount is None


def test_amount_helper():
    assert str(parse_amount("₹ 1,234.50")) == "1234.50"
    assert str(parse_amount("Rs. 99.50")) == "99.50" and str(parse_amount("$7")) == "7"
    with pytest.raises(ValueError):
        parse_amount("12.345")


def test_bad_rows_do_not_block_good_rows_and_blank_lines_skipped():
    rows = parse_csv(b"date,amount,merchant\n2026-10-01,5,A\n\nnot-a-date,5,B\n2026-10-02,7,\n")
    assert [bool(r.errors) for r in rows] == [False, True, True]
    assert rows[1].line == 4  # line numbers match the file, so users can find them


@pytest.mark.parametrize("content,msg", [
    (b"", "empty"), (b"date,amount\n", "Missing required"), (b"foo,bar,baz\n1,2,3\n", "Missing required"),
    (b"date,amount,merchant\n", "No data rows"), (b"\xff\xfe\x00bad", "UTF-8"),
])
def test_structural_errors(content, msg):
    with pytest.raises(CsvError, match=msg):
        parse_csv(content)


def test_size_and_row_limits():
    with pytest.raises(CsvError, match="2 MB"):
        parse_csv(b"x" * 2_000_001)
    big = "date,amount,merchant\n" + "2026-10-01,1,A\n" * 2001
    with pytest.raises(CsvError, match="more than 2000"):
        parse_csv(big.encode())


def test_untrusted_cells_are_cleaned():
    r = parse_csv("date,amount,merchant,description\n2026-10-01,5,Shop\x00 X,\u202eevil  \n spaced\n".encode())[0]
    assert r.merchant == "Shop X" and r.description == "evil"


# ---- endpoints ----
def preview(client, h, content=GOOD, **form):
    return client.post("/api/imports/preview", files={"file": ("t.csv", content)}, data=form, headers=h)


def test_preview_returns_rows_categories_and_counts(client, alice):
    r = preview(client, alice).json()
    assert r["counts"] == {"ok": 3, "invalid": 0, "duplicate_existing": 0, "duplicate_in_file": 0}
    assert [x["suggested_category"] for x in r["rows"]] == ["groceries", "dining", "transport"]
    assert all(x["include"] for x in r["rows"]) and r["llm_used"] is False
    assert client.get("/api/expenses", headers=alice).json()["total"] == 0  # preview writes nothing


def test_preview_flags_invalid_and_duplicates(client, alice):
    add_expense(client, alice, date="2026-10-01", amount="1240.50", merchant="bigbasket", category="groceries")
    csv = (b"date,amount,merchant\n2026-10-01,1240.50,BigBasket\n2026-10-02,10,Chai\n2026-10-02,10,Chai\n"
           b"bad,10,Z\n")
    r = preview(client, alice, csv).json()
    assert [x["status"] for x in r["rows"]] == ["duplicate_existing", "ok", "duplicate_in_file", "invalid"]
    assert [x["include"] for x in r["rows"]] == [False, True, False, False]
    assert r["rows"][3]["errors"] and r["rows"][3]["suggested_category"] is None


def test_preview_with_llm_uses_validated_suggestions_and_degrades_per_row(client, alice, llm_holder):
    llm_holder["llm"] = FakeLLM({"results": [{"id": 0, "category": "health", "confidence": 0.9},
                                             {"id": 1, "category": "NOT_A_CATEGORY", "confidence": 0.9}]})
    r = preview(client, alice, GOOD).json()
    cats = [(x["suggested_category"], x["suggested_source"]) for x in r["rows"]]
    assert cats == [("health", "llm"), ("dining", "rules"), ("transport", "rules")]


def test_preview_survives_provider_outage(client, alice, llm_holder):
    from app.services.llm_client import LLMError
    llm_holder["llm"] = FakeLLM(LLMError("timeout"))
    r = preview(client, alice)
    assert r.status_code == 200 and r.json()["llm_error"] == "timeout"
    assert r.json()["rows"][0]["suggested_source"] == "rules"


@pytest.mark.parametrize("content", [b"", b"foo,bar\n1,2\n", b"\xff\xfe\x00"])
def test_preview_rejects_unusable_files(client, alice, content):
    assert preview(client, alice, content).status_code == 422


def test_preview_requires_auth_and_valid_date_format(client, alice):
    assert client.post("/api/imports/preview", files={"file": ("t.csv", GOOD)}).status_code == 401
    assert preview(client, alice, date_format="weird").status_code == 422


def commit_rows(client, h, preview_json, **overrides):
    rows = []
    for r in preview_json["rows"]:
        if r["status"] == "invalid":
            continue
        rows.append({"date": r["date"], "amount": r["amount"], "merchant": r["merchant"], "description": r["description"],
                     "payment_method": r["payment_method"], "category": r["suggested_category"],
                     "suggested_category": r["suggested_category"], "suggested_source": r["suggested_source"],
                     "suggested_confidence": r["suggested_confidence"], "needs_review": r["needs_review"],
                     "include": r["include"], **overrides})
    return client.post("/api/imports/commit", json={"rows": rows}, headers=h)


def test_full_import_flow_and_second_import_is_all_duplicates(client, alice):
    p = preview(client, alice).json()
    assert commit_rows(client, alice, p).json() == {"imported": 3, "skipped_not_selected": 0, "skipped_duplicates": 0}
    items = client.get("/api/expenses?sort=date_asc", headers=alice).json()["items"]
    assert [i["category_source"] for i in items] == ["rules"] * 3 and items[0]["amount"] == 1240.5
    p2 = preview(client, alice).json()
    assert p2["counts"]["duplicate_existing"] == 3
    # even if a stale client force-includes them, the server re-checks
    again = commit_rows(client, alice, p2, include=True).json()
    assert again["imported"] == 0 and again["skipped_duplicates"] == 3


def test_commit_import_anyway_and_unselected_rows(client, alice):
    p = preview(client, alice).json()
    commit_rows(client, alice, p)
    r = commit_rows(client, alice, preview(client, alice).json(), include=True, import_anyway=True).json()
    assert r["imported"] == 3
    r = commit_rows(client, alice, preview(client, alice).json(), include=False).json()
    assert r["skipped_not_selected"] == 3 and r["imported"] == 0


def test_user_edited_category_is_recorded_as_user_choice(client, alice):
    p = preview(client, alice).json()
    rows = [{"date": r["date"], "amount": r["amount"], "merchant": r["merchant"], "category": "other",
             "suggested_category": r["suggested_category"], "suggested_source": r["suggested_source"]} for r in p["rows"]]
    client.post("/api/imports/commit", json={"rows": rows}, headers=alice)
    items = client.get("/api/expenses", headers=alice).json()["items"]
    assert {i["category_source"] for i in items} == {"user"} and {i["category"]["slug"] for i in items} == {"other"}


def test_commit_validates_rows_again(client, alice):
    bad = {"rows": [{"date": "2026-10-01", "amount": "-5", "merchant": "X", "category": "other"}]}
    assert client.post("/api/imports/commit", json=bad, headers=alice).status_code == 422
    bad = {"rows": [{"date": "2026-10-01", "amount": "5", "merchant": "X", "category": "bogus"}]}
    assert client.post("/api/imports/commit", json=bad, headers=alice).status_code == 422
