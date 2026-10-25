"""Test fixtures. Uses in-memory SQLite by default; set TEST_DATABASE_URL to run against PostgreSQL:
    TEST_DATABASE_URL=postgresql+psycopg://user:pw@localhost/expense_test pytest
"""
import os

os.environ.update({"ENV": "test", "RATE_LIMIT_ENABLED": "false", "BCRYPT_ROUNDS": "4",
                   "SECRET_KEY": "test-secret-key-that-is-long-enough-123456", "LLM_PROVIDER": "none"})

from datetime import date  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.db import Base, get_db, make_engine  # noqa: E402
from app.deps import get_llm, get_today  # noqa: E402
from app.main import create_app  # noqa: E402
from app.services.expenses import ensure_categories  # noqa: E402
from app.services.llm_client import LLMError  # noqa: E402

TODAY = date(2026, 10, 15)


class FakeLLM:
    """Scripted test double for the provider boundary. Records every prompt it receives."""
    provider, model = "fake", "fake-model"

    def __init__(self, responder=None):
        self.responder = responder
        self.calls: list[tuple[str, str]] = []

    def complete_json(self, system, user, max_tokens=1000):
        self.calls.append((system, user))
        out = self.responder(system, user) if callable(self.responder) else self.responder
        if isinstance(out, Exception):
            raise out
        return out


@pytest.fixture()
def engine():
    url = os.environ.get("TEST_DATABASE_URL")
    eng = make_engine(url) if url else make_engine("sqlite://", poolclass=StaticPool)
    Base.metadata.drop_all(eng)
    Base.metadata.create_all(eng)
    yield eng
    Base.metadata.drop_all(eng)
    eng.dispose()


@pytest.fixture()
def session_factory(engine):
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@pytest.fixture()
def db(session_factory):
    with session_factory() as s:
        ensure_categories(s)
        yield s


@pytest.fixture()
def llm_holder():
    return {"llm": None}


@pytest.fixture()
def client(session_factory, db, llm_holder):
    app = create_app()

    def _db():
        with session_factory() as s:
            yield s

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_llm] = lambda: llm_holder["llm"]
    app.dependency_overrides[get_today] = lambda: TODAY
    return TestClient(app)


def register(client, email="alice@example.com", password="correct-horse-1"):
    r = client.post("/api/auth/register", json={"email": email, "password": password})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture()
def alice(client):
    return register(client, "alice@example.com")


@pytest.fixture()
def bob(client):
    return register(client, "bob@example.com")


def add_expense(client, headers, **kw):
    body = {"date": "2026-10-10", "amount": "100.00", "merchant": "Test Shop", "category": "shopping", **kw}
    r = client.post("/api/expenses", json=body, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


__all__ = ["FakeLLM", "LLMError", "TODAY", "register", "add_expense"]
