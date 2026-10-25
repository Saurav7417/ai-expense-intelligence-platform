from datetime import date as Date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, PlainSerializer, field_validator

from app.models import CategorySource, PaymentMethod
from app.services.categorization.taxonomy import CategorySlug

# Money is stored as Decimal and sent to the client as a JSON number.
Money = Annotated[Decimal, PlainSerializer(lambda v: float(v), return_type=float, when_used="json")]
MAX_AMOUNT = Decimal("10000000")


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)

    @field_validator("password")
    @classmethod
    def _bytes(cls, v: str) -> str:
        if len(v.encode()) > 72:  # bcrypt silently truncates beyond 72 bytes
            raise ValueError("password is too long")
        return v


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(max_length=72)


class TokenOut(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    email: str
    is_demo: bool


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    slug: str
    name: str


class ExpenseIn(BaseModel):
    date: Date
    amount: Decimal = Field(gt=0, le=MAX_AMOUNT, decimal_places=2)
    merchant: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=300)
    payment_method: PaymentMethod = PaymentMethod.card
    category: CategorySlug | None = None  # omitted -> categorized automatically


class ExpenseUpdate(BaseModel):
    date: Date | None = None
    amount: Decimal | None = Field(default=None, gt=0, le=MAX_AMOUNT, decimal_places=2)
    merchant: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=300)
    payment_method: PaymentMethod | None = None
    category: CategorySlug | None = None
    learn_merchant_rule: bool = True  # remember this merchant->category choice for future rows


class ExpenseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    date: Date
    amount: Money
    merchant: str
    description: str
    payment_method: PaymentMethod
    category: CategoryOut
    category_source: CategorySource
    category_confidence: float | None
    needs_review: bool
    created_at: datetime


class ExpensePage(BaseModel):
    items: list[ExpenseOut]
    total: int
    page: int
    page_size: int


class SuggestIn(BaseModel):
    merchant: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=300)
    amount: Decimal | None = Field(default=None, gt=0)


class SuggestOut(BaseModel):
    category: CategorySlug
    source: str
    confidence: float | None
    needs_review: bool
    llm_error: str | None = None


class BudgetIn(BaseModel):
    monthly_limit: Decimal = Field(gt=0, le=MAX_AMOUNT, decimal_places=2)


class BudgetOut(BaseModel):
    category: CategoryOut
    monthly_limit: Money
    spent: Money
    remaining: Money
    used_pct: float | None


# ---- CSV import ----
class ImportRowPreview(BaseModel):
    line: int
    date: Date | None = None
    amount: Money | None = None
    merchant: str = ""
    description: str = ""
    payment_method: PaymentMethod = PaymentMethod.other
    status: Literal["ok", "invalid", "duplicate_existing", "duplicate_in_file"]
    errors: list[str] = []
    suggested_category: CategorySlug | None = None
    suggested_source: str | None = None
    suggested_confidence: float | None = None
    needs_review: bool = False
    include: bool = False


class ImportPreviewOut(BaseModel):
    rows: list[ImportRowPreview]
    total_rows: int
    counts: dict[str, int]
    llm_used: bool
    llm_error: str | None = None


class ImportRowCommit(BaseModel):
    date: Date
    amount: Decimal = Field(gt=0, le=MAX_AMOUNT, decimal_places=2)
    merchant: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=300)
    payment_method: PaymentMethod = PaymentMethod.other
    category: CategorySlug
    suggested_category: CategorySlug | None = None
    suggested_source: Literal["user_rule", "llm", "rules", "fallback"] | None = None
    suggested_confidence: float | None = Field(default=None, ge=0, le=1)
    needs_review: bool = False
    include: bool = True
    import_anyway: bool = False  # keep a row flagged as a duplicate


class ImportCommitIn(BaseModel):
    rows: list[ImportRowCommit] = Field(max_length=2000)


class ImportCommitOut(BaseModel):
    imported: int
    skipped_not_selected: int
    skipped_duplicates: int


# ---- Insights ----
class AskIn(BaseModel):
    question: str = Field(min_length=3, max_length=300)


class EvidenceTxn(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    date: Date
    amount: Money
    merchant: str
    category: CategoryOut


class AskOut(BaseModel):
    supported: bool
    question: str
    unsupported_reason: str | None = None
    suggested_questions: list[str] = []
    operation: str | None = None
    plan: dict | None = None
    plan_source: Literal["llm", "rules"] | None = None
    computed_summary: str | None = None  # deterministic
    facts: dict | None = None            # deterministic, authoritative
    evidence: list[EvidenceTxn] = []
    ai_narrative: str | None = None      # AI-generated, number-checked, optional
    ai_notes: list[str] = []
