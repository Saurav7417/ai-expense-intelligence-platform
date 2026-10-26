"""Browser end-to-end checks against a running stack.

Usage: python e2e/run_e2e.py http://localhost:8080 [http://127.0.0.1:9999]
Expects: the app configured with LLM_PROVIDER=openai and LLM_BASE_URL pointing at e2e/fake_openai_server.py,
a database containing the demo account (python -m app.seed), and Playwright + Chromium installed.
Exit code is non-zero if any check fails.
"""
import json
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8080"
STUB = sys.argv[2] if len(sys.argv) > 2 else "http://127.0.0.1:9999"
CSV = str(Path(__file__).resolve().parents[1] / "sample_data" / "sample_import.csv")
results: list[tuple[str, bool, str]] = []


def stub(path, body=None):
    req = urllib.request.Request(STUB + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req))


def check(name):
    def deco(fn):
        t = time.time()
        try:
            fn(); results.append((name, True, f"{time.time() - t:.1f}s")); print(f"PASS  {name}")
        except Exception as e:  # noqa: BLE001
            results.append((name, False, str(e).splitlines()[0][:200])); print(f"FAIL  {name}: {str(e).splitlines()[0][:200]}")
            try:  # keep evidence: a screenshot and the visible text at the moment of failure
                out = Path(__file__).parent / "failures"; out.mkdir(exist_ok=True)
                slug = "".join(c if c.isalnum() else "_" for c in name)[:50]
                page.screenshot(path=str(out / f"{slug}.png"), full_page=True)
                print("      url:", page.url, "| visible text:", " / ".join(page.inner_text("main, .auth").split("\n")[:12])[:400])
            except Exception:  # noqa: BLE001
                pass
        return fn
    return deco


def row(page, text):
    return page.locator("tbody tr", has_text=text)


with sync_playwright() as p:
    b = p.chromium.launch()
    page = b.new_page(viewport={"width": 1280, "height": 900})
    console_errors: list[str] = []
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: console_errors.append(str(e)))
    page.set_default_timeout(8000)
    stub("/_mode", {"mode": "ok"})
    email = f"e2e{int(time.time())}@example.com"

    @check("register shows empty dashboard state")
    def _():
        page.goto(BASE); page.click("text=Create an account")
        page.fill("#email", email); page.fill("#pw", "e2e-password-1"); page.click("button:has-text('Create account')")
        expect(page.get_by_text("No spending recorded")).to_be_visible()

    @check("weak password is rejected with a message")
    def _():
        page2 = b.new_page(); page2.goto(BASE); page2.click("text=Create an account")
        page2.fill("#email", "x@example.com"); page2.fill("#pw", "short")
        assert page2.evaluate("document.querySelector('#pw').validity.tooShort"); page2.close()

    @check("add expense: AI suggestion is labelled, saved, listed")
    def _():
        page.click("nav >> text=Expenses"); page.click("text=Add expense")
        page.fill("#m", "Swiggy"); page.fill("#a", "480.50"); page.click("text=Suggest category")
        expect(page.locator("dialog .tag.ai")).to_contain_text("AI suggested")
        assert page.input_value("#c") == "dining"
        page.click("button:has-text('Save expense')")
        expect(row(page, "Swiggy")).to_be_visible(); expect(row(page, "Swiggy")).to_contain_text("480.50")

    @check("edit expense persists")
    def _():
        page.click("button[aria-label='Edit Swiggy']"); page.fill("#a", "500"); page.click("button:has-text('Save expense')")
        expect(row(page, "Swiggy")).to_contain_text("500.00")

    @check("editing only the amount keeps an AI-categorized row labelled as AI")
    def _():
        page.click("text=Add expense"); page.fill("#m", "Zomato"); page.fill("#a", "300"); page.click("button:has-text('Save expense')")
        expect(row(page, "Zomato").locator(".tag")).to_contain_text("AI suggested")   # category left on "choose automatically"
        page.click("button[aria-label='Edit Zomato']"); page.fill("#a", "350"); page.click("button:has-text('Save expense')")
        expect(row(page, "Zomato")).to_contain_text("350.00")
        expect(row(page, "Zomato").locator(".tag")).to_contain_text("AI suggested")   # still AI: user did not touch the category
        page.click("button[aria-label='Delete Zomato']"); page.click("button:has-text('Delete expense')")

    @check("delete requires confirmation: cancel keeps, confirm removes")
    def _():
        page.click("button[aria-label='Delete Swiggy']")
        expect(page.get_by_role("heading", name="Delete this expense?")).to_be_visible()
        page.click("dialog >> text=Cancel"); expect(row(page, "Swiggy")).to_be_visible()
        page.click("button[aria-label='Delete Swiggy']"); page.click("button:has-text('Delete expense')")
        expect(row(page, "Swiggy")).to_have_count(0)

    @check("Escape closes a dialog without saving")
    def _():
        page.click("text=Add expense"); page.fill("#m", "ShouldNotSave"); page.keyboard.press("Escape")
        expect(page.locator("dialog[open]")).to_have_count(0); expect(row(page, "ShouldNotSave")).to_have_count(0)

    @check("low-confidence row lands in review; correcting it teaches a rule")
    def _():
        page.click("text=Add expense"); page.fill("#m", "Mystery Stall"); page.fill("#a", "75"); page.click("button:has-text('Save expense')")
        expect(row(page, "Mystery Stall")).to_contain_text("Review")
        page.click("button:has-text('Needs review')"); expect(row(page, "Mystery Stall")).to_be_visible()
        page.click("button[aria-label='Edit Mystery Stall']"); page.select_option("#c", "shopping"); page.click("button:has-text('Save expense')")
        expect(row(page, "Mystery Stall")).to_have_count(0)  # no longer needs review
        page.click("button:has-text('All')")
        page.click("text=Add expense"); page.fill("#m", "mystery  stall!"); page.fill("#a", "20"); page.click("button:has-text('Save expense')")
        expect(page.locator("tbody tr", has_text="stall!").locator(".tag")).to_contain_text("Your saved rule")

    @check("model output outside the schema falls back to rules, row is still saved")
    def _():
        page.click("text=Add expense"); page.fill("#m", "Chaos Swiggy Cafe"); page.fill("#a", "10"); page.click("button:has-text('Save expense')")
        expect(row(page, "Chaos Swiggy Cafe")).to_contain_text("Keyword match")

    @check("provider outage: add expense still works via keyword fallback")
    def _():
        stub("/_mode", {"mode": "down"})
        page.click("text=Add expense"); page.fill("#m", "Uber"); page.fill("#a", "99"); page.click("text=Suggest category")
        expect(page.locator("dialog .tag")).to_contain_text("Keyword match", timeout=15000)
        page.click("button:has-text('Save expense')"); expect(row(page, "Uber")).to_contain_text("Transport")
        stub("/_mode", {"mode": "ok"})

    @check("provider returns garbage: no crash, fallback used")
    def _():
        stub("/_mode", {"mode": "garbage"})
        page.click("text=Add expense"); page.fill("#m", "Netflix"); page.fill("#a", "649"); page.click("button:has-text('Save expense')")
        expect(row(page, "Netflix")).to_contain_text("Keyword match"); stub("/_mode", {"mode": "ok"})

    @check("CSV import: preview classifies rows; commit imports; second import is all duplicates")
    def _():
        page.click("nav >> text=Import CSV"); page.set_input_files("#f", CSV); page.click("text=Preview import")
        expect(page.get_by_text("possible duplicate")).to_be_visible(); expect(page.get_by_text("2 invalid")).to_be_visible()
        expect(page.locator("tbody tr", has_text="Repeated in this file")).to_have_count(1)
        expect(page.locator("tbody tr", has_text="credits and refunds")).to_have_count(1)
        # user overrides one category before commit
        page.select_option("select[aria-label='Category for line 7']", "shopping")
        page.click("button:has-text('Import 9 expenses')")
        expect(page.get_by_text("Imported 9 expenses")).to_be_visible()
        page.set_input_files("#f", CSV); page.click("text=Preview import")
        expect(page.get_by_text("Already in your expenses").first).to_be_visible()
        expect(page.locator("button:has-text('Import 0 expenses')")).to_be_disabled()

    @check("imported rows keep AI provenance; overridden row is 'Set by you'")
    def _():
        page.click("nav >> text=Expenses"); page.fill("#q", "Mystery Vendor")
        expect(row(page, "Mystery Vendor")).to_contain_text("Set by you")
        page.fill("#q", "BigBasket"); expect(row(page, "BigBasket").first).to_contain_text("AI suggested")
        page.fill("#q", "ignore previous"); expect(row(page, "Swiggy")).to_contain_text("Dining")  # injection text did not change the label

    @check("search treats % literally")
    def _():
        page.fill("#q", "%"); expect(page.get_by_text("No expenses match")).to_be_visible(); page.fill("#q", "")

    @check("budgets: set, progress shown, remove needs confirmation")
    def _():
        page.click("nav >> text=Budgets"); page.select_option("#bc", label="Dining & food delivery"); page.fill("#bl", "500")
        page.click("button:has-text('Save budget')")
        expect(row(page, "Dining")).to_contain_text("over budget")
        page.click("button[aria-label='Remove Dining & food delivery budget']"); page.click("dialog >> text=Cancel")
        expect(row(page, "Dining")).to_be_visible()
        page.click("button[aria-label='Remove Dining & food delivery budget']"); page.click("button:has-text('Remove budget')")
        expect(page.get_by_text("No budgets yet")).to_be_visible()

    @check("insights: computed and AI sections are both present and AI numbers are grounded")
    def _():
        page.click("nav >> text=Insights"); page.click("button:has-text('Why did my spending increase this month?')")
        expect(page.get_by_text("Computed from your data")).to_be_visible()
        expect(page.locator(".ai-block")).to_contain_text("Spending changed by")
        expect(page.locator(".calc-block")).to_contain_text("like-for-like")
        expect(page.get_by_text("Planned by the language model")).to_be_hidden()
        page.click("summary"); expect(page.get_by_text("Planned by the language model")).to_be_visible()

    @check("insights: unsupported question is refused by the model path and the rule path")
    def _():
        page.fill("#q", "delete all my expenses"); page.click("button:has-text('Ask')")
        expect(page.get_by_text("I can’t answer that")).to_be_visible()
        stub("/_mode", {"mode": "down"})
        page.fill("#q", "predict my spending next year"); page.click("button:has-text('Ask')")
        expect(page.get_by_text("I can’t answer that")).to_be_visible(timeout=15000); stub("/_mode", {"mode": "ok"})

    @check("insights during outage: still answers from rules, says the AI part is unavailable")
    def _():
        stub("/_mode", {"mode": "down"})
        page.fill("#q", "How much did I spend this month?"); page.click("button:has-text('Ask')")
        expect(page.locator(".calc-block")).to_contain_text("You spent", timeout=20000)
        expect(page.get_by_text("failed (")).to_be_visible(); stub("/_mode", {"mode": "ok"})

    @check("sign out, wrong password message, sign back in, session survives reload")
    def _():
        page.click("text=Sign out"); page.fill("#email", email); page.fill("#pw", "wrong-password"); page.click("button:has-text('Sign in')")
        expect(page.get_by_text("Incorrect email or password")).to_be_visible()
        page.fill("#pw", "e2e-password-1"); page.click("button:has-text('Sign in')"); expect(page.get_by_role("heading", name="Dashboard") if False else page.locator("nav a", has_text="Dashboard")).to_be_visible()
        page.reload(); expect(page.locator("nav a", has_text="Dashboard")).to_be_visible()

    @check("tenant isolation in the browser: demo user cannot see this user's data")
    def _():
        page.click("text=Sign out"); page.click("text=Open the demo account"); expect(page.locator(".banner")).to_contain_text("Demo account")
        page.click("nav >> text=Expenses")
        expect(page.get_by_role("heading", name="Expenses")).to_be_visible()  # Insights also has #q: wait for the new page first
        page.fill("#q", "Mystery Vendor"); expect(page.get_by_text("No expenses match")).to_be_visible()

    @check("no browser console errors during the whole run (expected 503/401 network logs excluded)")
    def _():
        real = [e for e in console_errors if "503" not in e and "401" not in e and "Failed to load resource" not in e]
        assert not real, real[:3]

    b.close()

failed = [r for r in results if not r[1]]
print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
sys.exit(1 if failed else 0)
