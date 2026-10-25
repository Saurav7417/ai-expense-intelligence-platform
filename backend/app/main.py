from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.db import SessionLocal
from app.routers import auth, budgets, dashboard, expenses, imports, insights
from app.services.expenses import ensure_categories


@asynccontextmanager
async def lifespan(app: FastAPI):
    get_settings().validate_for_production()
    with SessionLocal() as db:  # idempotent: inserts the fixed taxonomy if missing (after migrations)
        ensure_categories(db)
    yield


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title="AI Expense Intelligence API", version="1.0.0", lifespan=lifespan,
                  description="Expense tracking with schema-validated LLM categorization and "
                              "allowlisted, deterministic analytics.")
    app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in s.cors_origins.split(",") if o.strip()],
                       allow_methods=["*"], allow_headers=["*"])
    for r in (auth, dashboard, expenses, budgets, imports, insights):
        app.include_router(r.router)

    @app.get("/health", tags=["meta"])
    def health():
        return {"status": "ok"}

    return app


app = create_app()
