.PHONY: setup test test-pg test-web eval eval-llm migrate seed api web smoke-llm e2e
setup:      ## install backend + frontend dependencies
	cd backend && pip install -r requirements.txt && cd ../frontend && npm install
test:       ## backend tests on in-memory SQLite (fast)
	cd backend && python -m pytest -q
test-pg:    ## backend tests on PostgreSQL: make test-pg TEST_DATABASE_URL=postgresql+psycopg://...
	cd backend && TEST_DATABASE_URL=$(TEST_DATABASE_URL) python -m pytest -q
eval:       ## deterministic baseline evaluation (no API key needed)
	cd backend && python -m evals.run_eval --mode rules
eval-llm:   ## full LLM pipeline evaluation (needs LLM_* env vars)
	cd backend && python -m evals.run_eval --mode pipeline
migrate:
	cd backend && alembic upgrade head
seed:       ## demo account demo@example.com
	cd backend && python -m app.seed
api:
	cd backend && uvicorn app.main:app --reload --port 8000
web:
	cd frontend && npm run dev
test-web:   ## frontend unit tests (Vitest)
	cd frontend && npm test
smoke-llm:  ## real-provider check with YOUR key: needs LLM_PROVIDER / LLM_API_KEY / LLM_MODEL
	cd backend && python -m scripts.smoke_llm
e2e:        ## browser end-to-end against a stub LLM: make e2e E2E_DATABASE_URL=postgresql+psycopg://...
	E2E_DATABASE_URL=$(E2E_DATABASE_URL) bash e2e/run_local.sh
