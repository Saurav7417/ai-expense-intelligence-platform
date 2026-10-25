from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user, get_today
from app.models import Budget, Category, User
from app.schemas import BudgetIn, BudgetOut
from app.services.analytics.operations import _by_category, money, pct
from app.services.analytics.periods import month_bounds

router = APIRouter(prefix="/api/budgets", tags=["budgets"])


def _out(db: Session, user: User, today: date) -> list[BudgetOut]:
    s, e = month_bounds(today.year, today.month)
    spent = _by_category(db, user.id, s, e)
    rows = []
    for b in db.scalars(select(Budget).where(Budget.user_id == user.id)).all():
        used = spent.get(b.category.slug, (None, 0, 0))[1]
        rows.append(BudgetOut(category=b.category, monthly_limit=b.monthly_limit, spent=money(used),  # type: ignore[arg-type]
                              remaining=money(b.monthly_limit - used), used_pct=pct(used, b.monthly_limit)))
    return sorted(rows, key=lambda r: r.category.name)


@router.get("", response_model=list[BudgetOut])
def list_budgets(db: Session = Depends(get_db), user: User = Depends(get_current_user),
                 today: date = Depends(get_today)):
    return _out(db, user, today)


@router.put("/{category_id}", response_model=list[BudgetOut])
def set_budget(category_id: int, body: BudgetIn, db: Session = Depends(get_db),
               user: User = Depends(get_current_user), today: date = Depends(get_today)):
    if not db.get(Category, category_id):
        raise HTTPException(404, "Category not found")
    b = db.scalar(select(Budget).where(Budget.user_id == user.id, Budget.category_id == category_id))
    if b: b.monthly_limit = body.monthly_limit
    else: db.add(Budget(user_id=user.id, category_id=category_id, monthly_limit=body.monthly_limit))
    db.commit()
    return _out(db, user, today)


@router.delete("/{category_id}", status_code=204)
def delete_budget(category_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    b = db.scalar(select(Budget).where(Budget.user_id == user.id, Budget.category_id == category_id))
    if not b:
        raise HTTPException(404, "Budget not found")
    db.delete(b)
    db.commit()
    return Response(status_code=204)
