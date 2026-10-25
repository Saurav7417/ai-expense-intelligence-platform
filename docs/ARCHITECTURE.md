# Architecture

## Components

| Layer | Choice | Why |
|---|---|---|
| Frontend | React 18 + TypeScript + Vite (not Next.js) | The app is an authenticated SPA behind an API; there is no SEO or server rendering need, so Next.js would add moving parts without benefit. |
| API | FastAPI | Automatic OpenAPI, Pydantic validation at the edge, dependency injection (used heavily for auth, DB, LLM and "today" so tests can swap them). |
| DB | PostgreSQL + SQLAlchemy 2 + Alembic | Real `NUMERIC(12,2)` for money, enums, indexes, cascade deletes. |
| Validation | Pydantic v2 | Same library validates HTTP input **and** untrusted model output. |
| Auth | bcrypt hashes, HS256 JWT (60 min) | Simple and stateless. Trade-offs in INTERVIEW.md. |

## Database schema

```mermaid
erDiagram
  users ||--o{ expenses : owns
  users ||--o{ budgets : owns
  users ||--o{ merchant_rules : owns
  categories ||--o{ expenses : classifies
  categories ||--o{ budgets : limits
  categories ||--o{ merchant_rules : maps_to
  users { int id PK  string email UK  string password_hash  bool is_demo }
  categories { int id PK  string slug UK  string name }
  expenses { int id PK  int user_id FK  int category_id FK  date date  numeric amount  string merchant  string merchant_norm  string description  enum payment_method  enum category_source  float category_confidence  bool needs_review  string fingerprint }
  budgets { int id PK  int user_id FK  int category_id FK  numeric monthly_limit }
  merchant_rules { int id PK  int user_id FK  string merchant_norm  int category_id FK }
```

Notes
- `category_source` records provenance: `user`, `user_rule`, `llm`, `rules`, `fallback`, `demo_seed`. The UI uses it to label what is AI, what is a keyword match, and what is demo data.
- `category_confidence` is whatever the model reported. It is stored only to route rows into the review queue; it is **not** treated as a probability.
- `fingerprint` = sha256(user, date, amount to 2 dp, normalized merchant). It is indexed but not unique, because buying two identical coffees on one day is legitimate. Duplicate detection is therefore a *warning* the user can override.
- Unique constraints: one budget per (user, category); one merchant rule per (user, merchant).
- Every user-owned table has `user_id` with `ON DELETE CASCADE`.

## Request flow: creating an expense without a category

1. `POST /api/expenses` → `get_current_user` decodes the JWT and loads the user (401 otherwise).
2. Pydantic validates the body (amount > 0, ≤ 2 decimals, lengths, enums).
3. `categorize_batch` runs: (a) the user's saved merchant rule, (b) the LLM, (c) keyword rules, (d) fallback to `other` flagged for review.
4. The row is stored with its `category_source`, optional confidence, and `needs_review`.

## Categorization pipeline

```
user rule? ──yes──▶ done (source=user_rule, no API call)
   │no
LLM configured and row under per-import cap?
   │yes
   batch (≤20 rows) ─▶ provider (timeout, ≤2 retries, backoff)
   │                    │ failure → remember error, stop calling for this request
   ▼                    ▼
 per-item Pydantic validation (slug in fixed enum, 0≤confidence≤1, id requested, no duplicate id)
   │valid                      │invalid / missing
   ▼                           ▼
 source=llm                keyword rules ─▶ source=rules, or fallback "other" + needs_review
 needs_review if confidence < threshold or category == other
```

Injection defence is layered: (1) fields are sent as a JSON data array, truncated and stripped of control/bidi characters; (2) the system prompt says field text is data and must never be followed; (3) the output schema is a closed enum, so even a successful injection can only pick a *wrong valid category*, never produce arbitrary output; (4) low confidence and `other` go to human review. Layer 3 is enforced by code and covered by tests; layers 1 and 2 reduce the chance of a wrong label but are not guarantees.

## Natural-language analytics

```
question ─▶ clean (≤300 chars)
        ─▶ planner
              LLM planner (sees ONLY the question and today's date) ─▶ Plan
              on failure/invalid ─▶ rule planner (deny-list first) ─▶ Plan
        ─▶ Plan = Pydantic model, extra="forbid" (a smuggled user_id or sql field is a validation error)
        ─▶ one of 6 operations: total_spend, category_breakdown, top_merchants,
                                compare_periods, monthly_trend, budget_status
        ─▶ SQLAlchemy queries, parameterized, user_id taken from the session
        ─▶ facts (Decimal-based) + supporting transactions
        ─▶ computed_summary (template)  +  optional ai_narrative (LLM, numbers-only input, number-grounding guard)
```

Design points
- No model-generated SQL exists anywhere. The model can only choose an operation and typed parameters.
- Merchant filters are matched literally (`LIKE` wildcards escaped) and rejected if they contain no letters or digits (an empty filter would match every row; a test caught this).
- **Like-for-like comparison:** when the current period is still in progress, both periods are truncated to the same number of elapsed days. Comparing 25 days of October to all of September made nearly every month look like a decrease; this was found by running the app and fixed. The answer states the basis.
- The narrative guard extracts every number from the model's text and requires each to match a number in the facts (within rounding tolerance). It checks numbers, not claims: a narrative that says "rose" when spending fell would pass if it used only true numbers. That is a known gap.

## Security summary

| Concern | Control |
|---|---|
| Passwords | bcrypt; 72-byte limit enforced (bcrypt truncates silently beyond it) |
| Login enumeration | identical error and a dummy hash comparison for unknown emails |
| Tenant isolation | `user_id` filter in every query; other users' rows return 404; tests for every resource |
| API key exposure | key only in server env; `/api/meta` returns a boolean, never the key |
| SQL injection | ORM/Core only, bound parameters, no generated SQL |
| LIKE injection | `autoescape=True` on search and merchant filters |
| Abuse | in-memory sliding-window limits on login/register, import, suggest, ask |
| Provider failure | timeout, bounded retries, stop-on-outage, per-item fallback |
| Production misconfig | refuses to boot with a weak or placeholder `SECRET_KEY` |
| Uploads | 2 MB, 2000 rows, UTF-8 only, parsed in memory, cells cleaned |
