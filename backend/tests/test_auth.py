from app.config import get_settings
from tests.conftest import register


def test_register_login_me(client):
    h = register(client)
    assert client.get("/api/auth/me", headers=h).json()["email"] == "alice@example.com"
    r = client.post("/api/auth/login", json={"email": "ALICE@example.com", "password": "correct-horse-1"})
    assert r.status_code == 200 and r.json()["token_type"] == "bearer"


def test_duplicate_email_rejected(client):
    register(client)
    r = client.post("/api/auth/register", json={"email": "alice@example.com", "password": "another-pass-1"})
    assert r.status_code == 409


def test_wrong_password_and_unknown_email_give_same_error(client):
    register(client)
    a = client.post("/api/auth/login", json={"email": "alice@example.com", "password": "nope-nope-1"})
    b = client.post("/api/auth/login", json={"email": "ghost@example.com", "password": "nope-nope-1"})
    assert a.status_code == b.status_code == 401 and a.json() == b.json()


def test_password_policy(client):
    assert client.post("/api/auth/register", json={"email": "a@b.co", "password": "short"}).status_code == 422
    assert client.post("/api/auth/register", json={"email": "a@b.co", "password": "x" * 80}).status_code == 422
    assert client.post("/api/auth/register", json={"email": "bad", "password": "long-enough-1"}).status_code == 422


def test_password_is_hashed(client, db):
    from sqlalchemy import select
    from app.models import User
    register(client)
    u = db.scalar(select(User))
    assert u.password_hash.startswith("$2") and "correct-horse-1" not in u.password_hash


def test_protected_routes_require_valid_token(client):
    for path in ["/api/expenses", "/api/budgets", "/api/dashboard", "/api/auth/me"]:
        assert client.get(path).status_code == 401
    assert client.get("/api/expenses", headers={"Authorization": "Bearer garbage"}).status_code == 401


def test_expired_token_rejected(client, monkeypatch):
    import jwt
    from datetime import datetime, timedelta, timezone
    s = get_settings()
    tok = jwt.encode({"sub": "1", "exp": datetime.now(timezone.utc) - timedelta(minutes=1)}, s.secret_key, "HS256")
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"}).status_code == 401


def test_token_with_wrong_algorithm_or_secret_rejected(client):
    import jwt
    tok = jwt.encode({"sub": "1"}, "some-other-secret-that-is-long-enough-xx", "HS256")
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"}).status_code == 401


def test_login_rate_limited(client, monkeypatch):
    import app.deps as deps
    from app.security import limiter
    limiter.reset()
    monkeypatch.setattr(deps, "get_settings", lambda: get_settings().model_copy(update={"rate_limit_enabled": True}))
    codes = [client.post("/api/auth/login", json={"email": "x@y.co", "password": "whatever-1"}).status_code
             for _ in range(12)]
    limiter.reset()
    assert codes[:10] == [401] * 10 and codes[10:] == [429, 429]


def test_production_refuses_weak_or_placeholder_secrets():
    import pytest
    from app.config import Settings
    for bad in ("change-me-in-production", "short", "CHANGE_ME_to_a_random_value_of_32_or_more_characters"):
        with pytest.raises(RuntimeError):
            Settings(env="production", secret_key=bad).validate_for_production()
    Settings(env="production", secret_key="x" * 48).validate_for_production()  # a real-looking secret passes
    Settings(env="development").validate_for_production()  # only enforced in production


def test_database_url_normalizes_managed_postgres_schemes():
    from app.config import Settings
    assert Settings(database_url="postgres://u:p@h:5432/db").database_url == "postgresql+psycopg://u:p@h:5432/db"
    assert Settings(database_url="postgresql://u:p@h:5432/db").database_url == "postgresql+psycopg://u:p@h:5432/db"
    assert Settings(database_url="postgresql+psycopg://u:p@h:5432/db").database_url == "postgresql+psycopg://u:p@h:5432/db"
    assert Settings(database_url="sqlite:///:memory:").database_url == "sqlite:///:memory:"
