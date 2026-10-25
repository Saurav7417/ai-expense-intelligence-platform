from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import User
from app.security import decode_access_token, limiter

bearer = HTTPBearer(auto_error=False)


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)
) -> User:
    uid = decode_access_token(creds.credentials) if creds else None
    user = db.get(User, uid) if uid else None
    if not user:
        raise HTTPException(401, "Not authenticated", headers={"WWW-Authenticate": "Bearer"})
    return user


def rate_limit(scope: str, limit: int, window: float = 60.0):
    """Dependency factory. Keyed by user id when authenticated, else by client IP."""

    def dep(request: Request) -> None:
        if not get_settings().rate_limit_enabled:
            return
        auth = request.headers.get("authorization", "")
        uid = decode_access_token(auth[7:]) if auth.lower().startswith("bearer ") else None
        who = f"u{uid}" if uid else f"ip{request.client.host if request.client else '?'}"
        if not limiter.check(f"{scope}:{who}", limit, window):
            raise HTTPException(429, "Too many requests. Please wait a moment and try again.")

    return dep


# ---- injectable collaborators (overridden in tests) ----
from datetime import date  # noqa: E402
from functools import lru_cache  # noqa: E402

from app.services.llm_client import LLMClient, get_llm_client  # noqa: E402


@lru_cache
def _llm_singleton() -> LLMClient | None:
    return get_llm_client(get_settings())


def get_llm() -> LLMClient | None:
    return _llm_singleton()


def get_today() -> date:
    return date.today()
