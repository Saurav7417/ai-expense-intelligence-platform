"""Helpers for untrusted, user-controlled text (CSV cells, descriptions, questions)."""
import hashlib
import re

_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069]")
_WS = re.compile(r"\s+")


def clean_text(value: str | None, max_len: int) -> str:
    """Strip control/bidi characters, collapse whitespace, truncate."""
    value = _CONTROL.sub("", value or "")
    return _WS.sub(" ", value).strip()[:max_len]


def normalize_merchant(value: str) -> str:
    return _WS.sub(" ", re.sub(r"[^a-z0-9& ]+", " ", value.lower())).strip()[:120]


def fingerprint(user_id: int, date_iso: str, amount: str, merchant_norm: str) -> str:
    raw = f"{user_id}|{date_iso}|{amount}|{merchant_norm}"
    return hashlib.sha256(raw.encode()).hexdigest()
