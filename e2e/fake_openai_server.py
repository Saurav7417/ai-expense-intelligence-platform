"""A STUB of an OpenAI-compatible /v1/chat/completions endpoint, for integration testing only.

It is NOT a language model. It answers with simple keyword logic so the real FastAPI app, the real
HttpLLMClient, real HTTP, retries and the real UI can be exercised end to end without an API key.
It proves the wiring and the failure handling; it says nothing about model quality.

Control: POST /_mode {"mode": "ok" | "down" | "garbage"}; GET /_calls returns the request count.
"""
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

STATE = {"mode": "ok", "calls": 0}
CATS = {"swiggy": "dining", "zomato": "dining", "uber": "transport", "netflix": "subscriptions",
        "bigbasket": "groceries", "amazon": "shopping", "cult.fit": "health", "indian oil": "transport",
        "irctc": "travel", "jio": "utilities", "starbucks": "dining", "raju tailors": "shopping"}


def categorize(user: str) -> dict:
    items = json.loads(user.split("\n", 1)[1])
    out = []
    for it in items:
        m = it["merchant"].lower()
        cat = next((c for k, c in CATS.items() if k in m), None)
        if "chaos" in m:  # simulate a model returning an out-of-schema answer
            out.append({"id": it["id"], "category": "NOT_A_REAL_CATEGORY", "confidence": 0.99})
        elif cat:
            out.append({"id": it["id"], "category": cat, "confidence": 0.9})
        else:
            out.append({"id": it["id"], "category": "other", "confidence": 0.3})
    return {"results": out}


def plan(user: str) -> dict:
    q = json.loads(user)["question"].lower()
    if "why" in q or "increase" in q:
        return {"operation": "compare_periods", "period": {"kind": "this_month"}}
    if "food" in q:
        return {"operation": "total_spend", "period": {"kind": "last_month"}, "categories": ["groceries", "dining"]}
    if "budget" in q:
        return {"operation": "budget_status"}
    return {"operation": "unsupported", "reason": "That is not a question about your own expenses."}


def narrative(user: str) -> dict:
    d = json.loads(user)
    f = d["facts"]
    if d["operation"] == "compare_periods":
        return {"narrative": f"Spending changed by {abs(f['change']):,.2f} compared with the previous period."}
    return {"narrative": "Here is a short summary of your spending."}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _send(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)

    def do_GET(self):
        self._send(200, {"calls": STATE["calls"], "mode": STATE["mode"]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        if self.path == "/_mode":
            STATE["mode"] = body["mode"]; return self._send(200, STATE)
        STATE["calls"] += 1
        if STATE["mode"] == "down":
            return self._send(503, {"error": "unavailable"})
        msgs = body["messages"]; system, user = msgs[0]["content"], msgs[1]["content"]
        if STATE["mode"] == "garbage":
            content = "I'm sorry, I can't help with that."
        elif "classify personal expense" in system:
            content = json.dumps(categorize(user))
        elif "query plan" in system:
            content = json.dumps(plan(user))
        elif "plain-English explanation" in system:
            content = json.dumps(narrative(user))
        else:
            content = "{}"
        self._send(200, {"choices": [{"message": {"content": content}}]})


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 9999
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
