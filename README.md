# Ledgerlight: AI Expense Intelligence Platform

An expense tracker where the AI parts are the product, and where every AI output is treated as untrusted until it has been validated.

![Dashboard](docs/screenshots/02-dashboard.png)

## Problem statement

Personal expense apps either make you categorize everything by hand, or bolt on a chatbot that confidently invents totals. This project explores a safer pattern for LLM features over financial data:

1. **The LLM suggests; code decides.** Categories must come from a fixed list and pass Pydantic validation, or they are discarded.
2. **The LLM never does arithmetic.** Questions are translated into one of six allowlisted, read-only operations. SQL and Decimal math compute every number.
3. **Computed facts and AI text are shown separately**, and AI text is rejected if it contains a number that isn't in the computed facts.
4. **Everything degrades gracefully.** With no API key, a timeout, or garbage model output, the app falls back to deterministic rules and keeps working.

## Features

- Accounts (bcrypt + JWT), per-user data isolation.
- Expenses: add, edit, delete (with confirmation), search, filter by category/payment/date/amount, sort, paginate.
- **AI categorization** on create and import, with a "Suggest category" button, a review queue, and one-click confirm or correct. Corrections become per-user merchant rules that run before any AI call.
- **CSV import** with a preview step: validation per row, line numbers, duplicate detection (against your existing data and within the file), per-row category editing, nothing saved until you commit.
- Dashboard: month total, like-for-like comparison with the previous month, cumulative "pace" chart, category and merchant breakdowns, six-month trend, budget progress.
- **Insights**: natural-language questions ("Why did my spending increase this month?") answered from your transactions, with supporting transactions, the interpreted query plan, and a clear split between *Computed from your data* and *AI explanation*. Unsupported questions are rejected with suggestions.
- Budgets per category, with over-budget highlighting.
- Demo account with clearly labelled synthetic data.

| | |
|---|---|
| ![Insights](docs/screenshots/06-insights.png) | ![Import](docs/screenshots/05-import-preview.png) |

More screenshots are in `docs/screenshots/` (login, expenses, add-expense dialog, rejected question, budgets, mobile).

## Architecture

```mermaid
flowchart LR
  B[React + TypeScript SPA] -->|JWT, JSON| A[FastAPI]
  A --> R[Routers: auth, expenses, imports, insights, budgets, dashboard]
  R --> C[Categorizer]
  R --> P[Question planner]
  R --> O[Allowlisted analytics operations]
  C -->|1 user rule| DB[(PostgreSQL)]
  C -->|2 validated LLM| L[LLM provider]
  C -->|3 keyword rules, 4 fallback| C
  P -->|question only, never data| L
  P -->|fallback| RP[Rule parser]
  P --> V[Plan validation: Pydantic, extra=forbid]
  V --> O
  O -->|parameterized SQLAlchemy, user_id from session| DB
  O --> E[Explain: computed summary + optional AI narrative with number guard]
  E -->|numbers and category names only| L
```

Details, the database schema and request flows: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md). Endpoints: [`docs/API.md`](docs/API.md) (generated from the app) and `/docs` (Swagger UI) when running.

## Repository layout

```
backend/app/
  main.py config.py db.py models.py schemas.py security.py deps.py seed.py
  routers/            thin HTTP layer (auth, expenses, imports, insights, budgets, dashboard)
  services/
    llm_client.py     provider-agnostic client: timeout, bounded retries, strict JSON parsing
    sanitize.py       cleaning of untrusted text, merchant normalization, fingerprints
    csv_import.py     pure parsing/validation
    categorization/   taxonomy.py  rules.py (baseline)  categorizer.py (pipeline)
    analytics/        periods.py  plan.py  operations.py  planner.py  explain.py
backend/alembic/      migrations          backend/tests/   167 tests
backend/scripts/      smoke_llm.py (real-provider check), export_openapi.py
e2e/                  stub LLM server + Playwright suite (run_local.sh)
backend/evals/        dataset.csv (139 rows), run_eval.py, results/
frontend/src/         pages/, api.ts (typed client), ctx.tsx, ui.tsx, styles.css, test/ (Vitest)
docs/                 ARCHITECTURE, API, DEPLOYMENT, INTERVIEW, WALKTHROUGH, screenshots
sample_data/          sample_import.csv
```

## Setup (local)

Requirements: Python 3.12, Node 20+, PostgreSQL 14+.

```bash
# 1. database
createdb expense_db            # or use docker compose (below)
cp .env.example backend/.env   # then edit DATABASE_URL and SECRET_KEY

# 2. backend
cd backend
pip install -r requirements.txt
alembic upgrade head           # create tables
python -m app.seed             # demo@example.com / value of DEMO_PASSWORD (default demo-password-123)
uvicorn app.main:app --reload --port 8000

# 3. frontend (new terminal)
cd frontend && npm install && npm run dev      # http://localhost:5173 (proxies /api to :8000)
```

`make setup | test | test-web | e2e | smoke-llm | eval | eval-llm | seed | api | web` wrap the same commands.

### Enabling the LLM

The app runs fully without one. To enable it, set in `backend/.env`:

```
LLM_PROVIDER=openai        # or anthropic
LLM_API_KEY=...            # server-side only
LLM_MODEL=...              # set explicitly; defaults are only a convenience
```

The Add-expense dialog, CSV preview and Insights page then use the model, and fall back per row/per request when it fails.

## Environment variables

See [`.env.example`](.env.example) (placeholders only). Key ones: `DATABASE_URL`, `SECRET_KEY` (the app refuses to start in `ENV=production` with a weak or placeholder key), `CORS_ORIGINS`, `LLM_PROVIDER`, `LLM_API_KEY`, `LLM_MODEL`, `LLM_TIMEOUT_SECONDS`, `LLM_MAX_RETRIES`, `LLM_MAX_ROWS_PER_IMPORT`, `REVIEW_CONFIDENCE_THRESHOLD`, `RATE_LIMIT_ENABLED`.

## Database migrations

```bash
cd backend
alembic upgrade head      # apply
alembic downgrade base    # roll back (also drops the Postgres enum types)
alembic revision --autogenerate -m "describe change"   # after editing models.py; review the output
```

The fixed category taxonomy is inserted idempotently at API startup, not in the migration.

## Testing

```bash
cd backend
python -m pytest -q                                   # in-memory SQLite, ~3 s
TEST_DATABASE_URL=postgresql+psycopg://user:pw@localhost/expense_test python -m pytest -q   # real PostgreSQL
```

167 tests cover: auth and token handling; CRUD, filters, search wildcard escaping; **cross-user isolation on every resource** (including a manipulated model trying to smuggle a `user_id` into a plan); analytics math against hand-computed values (year boundaries, leap February, empty periods, float drift); the LLM client's real code path via a mocked HTTP transport (retries, backoff bounds, 4xx not retried, timeouts, bad JSON); categorizer behaviour on invalid categories, out-of-range confidence, missing ids, provider outage, and injection text; planner rejection of unsupported/dangerous questions; the number-grounding guard; CSV parsing and import duplicate handling.

Frontend: `cd frontend && npm test`. The test double `FakeLLM` replaces only the provider boundary, to script specific model behaviours. It is never used by the running app.

## AI evaluation

Reproduce:

```bash
cd backend
python -m evals.run_eval --mode rules       # deterministic baseline, no key needed
python -m evals.run_eval --mode pipeline    # LLM + validation + fallback; needs LLM_* env vars
```

Each run writes `evals/results/<mode>_<timestamp>.{json,md}` containing the date, git commit, dataset hash, provider/model and settings. `pipeline` mode refuses to run without a configured LLM rather than producing placeholder numbers.

**Dataset:** `evals/dataset.csv`, 139 synthetic transactions with labels, in four slices: clear (97), ambiguous (15), out-of-distribution merchants (17), prompt-injection attempts (10).

**Measured result: keyword baseline** (run 2026-10-25, commit `5d50b57`, dataset hash `6a0454f20265e543`, no LLM):

| Slice | n | Accuracy |
|---|---|---|
| clear | 97 | 95.9% |
| ambiguous | 15 | 80.0% |
| out-of-distribution | 17 | 47.1% |
| adversarial (injection text) | 10 | 100.0% |
| **overall** | **139** | **88.5%** (macro-F1 89.4%) |

Per-category precision/recall/F1 and every misclassified row are in `evals/results/rules_20261025T162705Z.md`.

**How to read this honestly:**
- The dataset and the keyword list were both written by the project author, so 88.5% is an optimistic sanity check, not real-world accuracy. The rules were not tuned after seeing the results.
- The baseline's weak spot is exactly what you would expect: unfamiliar local merchants fall through to "other" (19 rows). That is the gap an LLM is meant to close.
- 100% on adversarial rows is trivially true for a keyword matcher, which cannot follow instructions. It says nothing about the LLM.
- **The LLM pipeline has not been evaluated.** No API key was available while building this, so there are no LLM accuracy or calibration numbers. Run `--mode pipeline` with your own key to get them (the harness itself was verified end to end against the stub); the report will also include model-reported confidence versus measured accuracy by bin, which is the only valid way to claim anything about calibration.

## What was and was not verified

| Verified by running it | Not verified |
|---|---|
| **167 backend tests** pass on SQLite and on PostgreSQL 16 | **Any call to a real LLM provider.** No API key was available. Run `make smoke-llm` with your key (below) |
| **24 frontend unit tests** (Vitest), mutation-checked so they fail when the guarded behaviour breaks | **LLM accuracy and calibration.** Run `make eval-llm` with your key |
| **21 browser end-to-end checks** (Playwright) pass three runs in a row from a clean git checkout, with `ENV=production`, rate limiting on, a non-root user, the repo's real `nginx.conf`, and a stub LLM server | **Building the Docker images.** Docker Hub is unreachable from the build sandbox, so `docker build` could not pull base images |
| Container-equivalent run: clean `pip install -r requirements.txt`, the Dockerfile's exact start command on an empty database, SPA served by nginx with `/api` proxying | A hosted deployment |
| `docker compose config` validates `docker-compose.yml` (Compose 2.40) and its required-variable guard works | Default model names in `llm_client.py` (set `LLM_MODEL` yourself) |
| Alembic upgrade, downgrade, upgrade on PostgreSQL 16 | |
| Baseline evaluation run and recorded; `--mode pipeline` verified to run end to end against the stub (results discarded) | |

**About the stub.** `e2e/fake_openai_server.py` imitates an OpenAI-compatible endpoint with keyword logic. It is not a language model. It proves the wiring (config, HTTP client, retries, validation, fallbacks, UI) and lets the suite simulate outages and malformed output. It says nothing about how well a real model categorizes or plans.

### Verify the real LLM yourself (two commands)

```bash
cd backend
# with LLM_PROVIDER, LLM_API_KEY and LLM_MODEL set in backend/.env
python -m scripts.smoke_llm            # ~6 real calls through the production prompts; checks format compliance, injection row, refusals, number guard
python -m evals.run_eval --mode pipeline   # full accuracy, per-category F1, and model-confidence vs measured accuracy
```

`smoke_llm` exits non-zero if the provider errors, the model's output never validates, or a question that should be refused is answered.

### Run the browser end-to-end suite

```bash
pip install playwright && playwright install chromium
E2E_DATABASE_URL=postgresql+psycopg://user:pw@localhost:5432/expense_e2e bash e2e/run_local.sh   # use a throwaway database
```

On a failed check it saves a screenshot to `e2e/failures/` and prints the page text.

## Limitations

See [`docs/INTERVIEW.md`](docs/INTERVIEW.md#known-limitations) for the full list. The main ones: in-memory rate limiter (single process), JWT in `sessionStorage` with no refresh or revocation, no email verification or password reset, single currency, spending only (no income or refunds), fixed categories, English-only question parsing, server-date "today" (no per-user timezone).

## Deployment

Practical configuration is included (`docker-compose.yml`, `backend/Dockerfile`, `frontend/Dockerfile`, `.env.example`); the compose file is validated and the container contents were exercised outside Docker, but the images themselves were not built here. Steps and caveats: [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md).

## Design decisions and interview prep

[`docs/INTERVIEW.md`](docs/INTERVIEW.md) explains the trade-offs and likely questions. [`docs/WALKTHROUGH.md`](docs/WALKTHROUGH.md) is a beginner-friendly tour of the request flow, schema and LLM interaction.
