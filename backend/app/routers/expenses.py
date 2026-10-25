from datetime import date
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_db
from app.deps import get_current_user, get_llm, rate_limit
from app.models import CategorySource, Expense, MerchantRule, PaymentMethod, User
from app.schemas import ExpenseIn, ExpenseOut, ExpensePage, ExpenseUpdate, SuggestIn, SuggestOut
from app.services.categorization.categorizer import CatInput, categorize_batch
from app.services.expenses import category_map, new_expense, make_fingerprint, user_rules
from app.services.llm_client import LLMClient
from app.services.sanitize import clean_text, normalize_merchant

router = APIRouter(prefix="/api/expenses", tags=["expenses"])


def _get_owned(db: Session, user: User, expense_id: int) -> Expense:
    # Filtering by user_id in the query means other users' rows are indistinguishable from missing ones.
    e = db.scalar(select(Expense).where(Expense.id == expense_id, Expense.user_id == user.id))
    if not e:
        raise HTTPException(404, "Expense not found")
    return e


@router.get("", response_model=ExpensePage)
def list_expenses(
    q: str | None = Query(None, max_length=100),
    category: str | None = None,
    payment_method: PaymentMethod | None = None,
    date_from: date | None = None, date_to: date | None = None,
    min_amount: Decimal | None = Query(None, ge=0), max_amount: Decimal | None = Query(None, ge=0),
    needs_review: bool | None = None,
    sort: Literal["date_desc", "date_asc", "amount_desc", "amount_asc"] = "date_desc",
    page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db), user: User = Depends(get_current_user),
):
    conds = [Expense.user_id == user.id]
    if q:
        term = clean_text(q, 100)
        conds.append(or_(Expense.merchant.icontains(term, autoescape=True),
                         Expense.description.icontains(term, autoescape=True)))
    if category:
        cats = category_map(db)
        if category not in cats:
            raise HTTPException(422, "Unknown category")
        conds.append(Expense.category_id == cats[category].id)
    if payment_method:
        conds.append(Expense.payment_method == payment_method)
    if date_from: conds.append(Expense.date >= date_from)
    if date_to: conds.append(Expense.date <= date_to)
    if min_amount is not None: conds.append(Expense.amount >= min_amount)
    if max_amount is not None: conds.append(Expense.amount <= max_amount)
    if needs_review is not None: conds.append(Expense.needs_review == needs_review)
    order = {"date_desc": (Expense.date.desc(), Expense.id.desc()), "date_asc": (Expense.date.asc(), Expense.id.asc()),
             "amount_desc": (Expense.amount.desc(), Expense.id), "amount_asc": (Expense.amount.asc(), Expense.id)}[sort]
    total = db.scalar(select(func.count(Expense.id)).where(*conds)) or 0
    items = db.scalars(select(Expense).where(*conds).order_by(*order)
                       .offset((page - 1) * page_size).limit(page_size)).all()
    return ExpensePage(items=items, total=total, page=page, page_size=page_size)  # type: ignore[arg-type]


@router.post("/suggest-category", response_model=SuggestOut,
             dependencies=[Depends(rate_limit("suggest", 30))])
def suggest_category(body: SuggestIn, db: Session = Depends(get_db), user: User = Depends(get_current_user),
                     llm: LLMClient | None = Depends(get_llm), settings: Settings = Depends(get_settings)):
    c = CatInput(clean_text(body.merchant, 120), clean_text(body.description, 300),
                 float(body.amount) if body.amount else None, normalize_merchant(body.merchant))
    r = categorize_batch([c], settings, llm, user_rules(db, user.id))[0]
    return SuggestOut(category=r.category, source=r.source, confidence=r.confidence,  # type: ignore[arg-type]
                      needs_review=r.needs_review, llm_error=r.llm_error)


@router.post("", response_model=ExpenseOut, status_code=201)
def create_expense(body: ExpenseIn, db: Session = Depends(get_db), user: User = Depends(get_current_user),
                   llm: LLMClient | None = Depends(get_llm), settings: Settings = Depends(get_settings)):
    cats = category_map(db)
    if body.category:
        slug, source, conf, review = body.category.value, CategorySource.user, None, False
    else:
        c = CatInput(clean_text(body.merchant, 120), clean_text(body.description, 300), float(body.amount),
                     normalize_merchant(body.merchant))
        r = categorize_batch([c], settings, llm, user_rules(db, user.id))[0]
        slug, source, conf, review = r.category, CategorySource(r.source), r.confidence, r.needs_review
    e = new_expense(user.id, cats[slug], body.date, body.amount, body.merchant, body.description,
                    body.payment_method, source, conf, review)
    db.add(e)
    db.commit()
    db.refresh(e)
    return e


@router.get("/{expense_id}", response_model=ExpenseOut)
def get_expense(expense_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return _get_owned(db, user, expense_id)


@router.patch("/{expense_id}", response_model=ExpenseOut)
def update_expense(expense_id: int, body: ExpenseUpdate, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    e = _get_owned(db, user, expense_id)
    data = body.model_dump(exclude_unset=True, exclude={"category", "learn_merchant_rule"})
    for k, v in data.items():
        if v is None:
            raise HTTPException(422, f"{k} cannot be null")
        setattr(e, k, clean_text(v, 300 if k == "description" else 120) if isinstance(v, str) else v)
    if "merchant" in data:
        e.merchant_norm = normalize_merchant(e.merchant)
    e.fingerprint = make_fingerprint(user.id, e.date, e.amount, e.merchant_norm)
    if body.category:
        cats = category_map(db)
        e.category_id = cats[body.category.value].id
        e.category_source, e.needs_review, e.category_confidence = CategorySource.user, False, None
        if body.learn_merchant_rule and e.merchant_norm:
            rule = db.scalar(select(MerchantRule).where(MerchantRule.user_id == user.id,
                                                        MerchantRule.merchant_norm == e.merchant_norm))
            if rule: rule.category_id = e.category_id
            else: db.add(MerchantRule(user_id=user.id, merchant_norm=e.merchant_norm, category_id=e.category_id))
    db.commit()
    db.refresh(e)
    return e


@router.post("/{expense_id}/confirm-category", response_model=ExpenseOut)
def confirm_category(expense_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """User accepts the suggested category as correct."""
    e = _get_owned(db, user, expense_id)
    e.category_source, e.needs_review = CategorySource.user, False
    db.commit()
    db.refresh(e)
    return e


@router.delete("/{expense_id}", status_code=204)
def delete_expense(expense_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    db.delete(_get_owned(db, user, expense_id))
    db.commit()
    return Response(status_code=204)
