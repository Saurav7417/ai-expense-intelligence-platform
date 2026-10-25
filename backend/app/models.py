"""Database schema. Every user-owned table carries user_id; every query filters on it."""
import enum
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import (Boolean, Date, DateTime, Enum, Float, ForeignKey, Index, Numeric, String,
                        UniqueConstraint)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class PaymentMethod(str, enum.Enum):
    card = "card"
    cash = "cash"
    upi = "upi"
    bank_transfer = "bank_transfer"
    other = "other"


class CategorySource(str, enum.Enum):
    user = "user"          # chosen or confirmed by the user
    user_rule = "user_rule"  # learned from a previous user correction (deterministic)
    llm = "llm"            # model suggestion that passed schema validation
    rules = "rules"        # deterministic keyword baseline
    fallback = "fallback"  # nothing matched; defaulted to "other"
    demo_seed = "demo_seed"  # synthetic demo data, NOT an AI result


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(100))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Category(Base):
    """System-wide fixed taxonomy. Fixed so LLM output can be validated against it."""
    __tablename__ = "categories"
    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(60))


class Expense(Base):
    __tablename__ = "expenses"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"))
    date: Mapped[date] = mapped_column(Date)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    merchant: Mapped[str] = mapped_column(String(120))
    merchant_norm: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(String(300), default="")
    payment_method: Mapped[PaymentMethod] = mapped_column(
        Enum(PaymentMethod, name="payment_method"), default=PaymentMethod.card)
    category_source: Mapped[CategorySource] = mapped_column(
        Enum(CategorySource, name="category_source"), default=CategorySource.user)
    # Model-reported value, NOT calibrated. Only used to route rows into the review queue.
    category_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    needs_review: Mapped[bool] = mapped_column(Boolean, default=False)
    fingerprint: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    category: Mapped[Category] = relationship(lazy="joined")

    __table_args__ = (
        Index("ix_expenses_user_date", "user_id", "date"),
        Index("ix_expenses_user_fingerprint", "user_id", "fingerprint"),
    )


class Budget(Base):
    __tablename__ = "budgets"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"))
    monthly_limit: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    category: Mapped[Category] = relationship(lazy="joined")
    __table_args__ = (UniqueConstraint("user_id", "category_id", name="uq_budget_user_category"),)


class MerchantRule(Base):
    """Learned from user corrections: merchant -> category, applied before any AI call."""
    __tablename__ = "merchant_rules"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    merchant_norm: Mapped[str] = mapped_column(String(120))
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"))
    __table_args__ = (UniqueConstraint("user_id", "merchant_norm", name="uq_rule_user_merchant"),)
