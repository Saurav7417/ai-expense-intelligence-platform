"""Shared helpers for creating/categorizing expenses."""
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Category, CategorySource, Expense, MerchantRule, PaymentMethod
from app.services.categorization.taxonomy import CATEGORY_NAMES
from app.services.sanitize import clean_text, fingerprint, normalize_merchant


def ensure_categories(db: Session) -> dict[str, Category]:
    existing = {c.slug: c for c in db.scalars(select(Category))}
    for slug, name in CATEGORY_NAMES.items():
        if slug not in existing:
            c = Category(slug=slug, name=name)
            db.add(c)
            existing[slug] = c
    db.commit()
    return existing


def category_map(db: Session) -> dict[str, Category]:
    return {c.slug: c for c in db.scalars(select(Category))}


def user_rules(db: Session, user_id: int) -> dict[str, str]:
    rows = db.execute(select(MerchantRule.merchant_norm, Category.slug)
                      .join(Category, Category.id == MerchantRule.category_id)
                      .where(MerchantRule.user_id == user_id)).all()
    return {m: s for m, s in rows}


def make_fingerprint(user_id: int, d: date, amount: Decimal, merchant_norm: str) -> str:
    return fingerprint(user_id, d.isoformat(), f"{Decimal(amount):.2f}", merchant_norm)


def new_expense(user_id: int, cat: Category, d: date, amount: Decimal, merchant: str, description: str,
                pm: PaymentMethod, source: CategorySource, confidence: float | None,
                needs_review: bool) -> Expense:
    merchant = clean_text(merchant, 120)
    norm = normalize_merchant(merchant)
    return Expense(user_id=user_id, category_id=cat.id, date=d, amount=amount, merchant=merchant,
                   merchant_norm=norm, description=clean_text(description, 300), payment_method=pm,
                   category_source=source, category_confidence=confidence, needs_review=needs_review,
                   fingerprint=make_fingerprint(user_id, d, amount, norm))
