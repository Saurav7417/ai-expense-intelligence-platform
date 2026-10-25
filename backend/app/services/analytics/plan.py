"""The ONLY things a question may be translated into. Anything else is rejected."""
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.services.analytics.periods import PeriodSpec
from app.services.categorization.taxonomy import CategorySlug
from app.services.sanitize import normalize_merchant

Operation = Literal["total_spend", "category_breakdown", "top_merchants", "compare_periods",
                    "monthly_trend", "budget_status"]

NEEDS_PERIOD = {"total_spend", "category_breakdown", "top_merchants", "compare_periods"}


class Plan(BaseModel):
    model_config = {"extra": "forbid"}
    operation: Operation
    period: PeriodSpec | None = None
    compare_to: PeriodSpec | None = None
    categories: list[CategorySlug] | None = Field(default=None, max_length=6)
    merchant: str | None = Field(default=None, max_length=60)
    limit: int = Field(default=5, ge=1, le=20)
    months: int = Field(default=6, ge=2, le=12)

    @field_validator("merchant")
    @classmethod
    def _merchant(cls, v):
        if not v or not v.strip():
            return None
        if len(normalize_merchant(v)) < 2:  # an empty/1-char filter would match (almost) every row
            raise ValueError("merchant filter must contain at least 2 letters or digits")
        return v.strip()

    @model_validator(mode="after")
    def _check(self):
        if self.operation in NEEDS_PERIOD and self.period is None:
            raise ValueError(f"{self.operation} requires a period")
        return self


class Unsupported(BaseModel):
    reason: str


SUPPORTED_QUESTIONS = [
    "How much did I spend on food last month?",
    "Why did my spending increase this month?",
    "Show my category breakdown for September 2026",
    "Who are my top merchants this year?",
    "What is my monthly spending trend?",
    "Am I within my budgets this month?",
]
