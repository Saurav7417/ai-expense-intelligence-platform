# Beginner-friendly walkthrough

## 1. The big picture

Think of the app as three layers:

1. **The browser (React)** shows pages and sends requests like "give me this month's dashboard".
2. **The API (FastAPI)** checks who you are, validates the request, runs the logic, and talks to the database and (optionally) an AI provider.
3. **The database (PostgreSQL)** stores users, expenses, budgets and learned merchant rules.

The AI is a *helper inside layer 2*. It never talks to the browser or the database directly.

## 2. Request flow, step by step (adding an expense)

```
Browser ──POST /api/expenses (token)──▶ FastAPI
  1. deps.get_current_user      verifies the JWT, loads the user, else 401
  2. schemas.ExpenseIn          checks amount, date, lengths; bad input → 422
  3. categorizer.categorize_batch   picks a category (see §4)
  4. services.expenses.new_expense  builds the row (cleans text, computes fingerprint)
  5. db.commit()                saves it
Browser ◀── JSON with the saved expense, including where the category came from
```

## 3. Database relationships

- A **user** has many **expenses**, **budgets** and **merchant_rules**.
- A **category** is shared by everyone (a fixed list of 12) and is referenced by expenses, budgets and rules.
- Every user-owned row stores `user_id`, and every query filters on it. That single habit is what keeps users' data separate.

Look at `backend/app/models.py` and the diagram in `docs/ARCHITECTURE.md`.

## 4. How the LLM is used (and boxed in)

**Use 1: categorizing.** For each transaction the code tries, in order:
1. *Your saved rule* for that merchant (no AI call).
2. *The LLM*, which gets the merchant, note and amount as JSON data and must answer with JSON like `{"id": 0, "category": "dining", "confidence": 0.9}`. Pydantic checks the category is one of the 12 and the confidence is between 0 and 1. Anything else is thrown away.
3. *Keyword rules* (`rules.py`), e.g. "swiggy" → dining.
4. *Fallback*: `other`, flagged "needs review".

**Use 2: understanding questions.** The model gets only your question and today's date and must return a small "plan" such as `{"operation": "compare_periods", "period": {"kind": "this_month"}}`. The plan is validated against a fixed list of six operations. Then ordinary Python and SQL do the math.

**Use 3: wording the answer (optional).** The model rewrites the computed facts in friendly language. If its text contains a number that isn't in the facts, the text is discarded.

**The rule of thumb:** the model proposes, code checks, and a deterministic path always exists when the model fails.

## 5. How evaluation works

`backend/evals/dataset.csv` holds 139 transactions with the correct category. `run_eval.py` runs the categorizer on each, compares with the label, and reports overall accuracy, per-category precision/recall/F1, accuracy by slice (clear, ambiguous, unfamiliar merchants, injection attempts) and the specific mistakes. It saves a report with the date, commit and settings. The measured keyword baseline is 88.5%; the LLM has not been measured because no API key was available.

## 6. Files worth reading first (in this order)

1. `backend/app/models.py`: the data.
2. `backend/app/services/categorization/categorizer.py`: the AI pipeline in one file.
3. `backend/app/services/llm_client.py`: timeouts, retries, JSON parsing.
4. `backend/app/services/analytics/plan.py` then `operations.py`: what questions can become.
5. `backend/app/services/analytics/planner.py` and `explain.py`: question handling and the number guard.
6. `backend/app/routers/expenses.py` and `imports.py`: how HTTP connects to services.
7. `backend/tests/test_authorization.py`: the isolation guarantees.
8. `frontend/src/pages/Insights.tsx`: how the UI separates computed from AI.

## 7. Try it

1. Sign in with the demo account. Open **Insights**, click "Why did my spending increase this month?", and open "How this question was interpreted".
2. Ask "delete all my expenses" and watch it refuse.
3. On **Import CSV**, upload `sample_data/sample_import.csv`. Note the duplicate row, the invalid rows, and the row whose note tries to give the AI instructions.
4. Correct a "Check this" category, then add another expense for the same merchant: it uses your saved rule.
5. Run `python -m evals.run_eval --mode rules` and read the misclassified table.
