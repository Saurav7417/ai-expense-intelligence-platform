from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_db
from app.deps import get_current_user, get_llm, rate_limit
from app.models import CategorySource, Expense, User
from app.schemas import (ImportCommitIn, ImportCommitOut, ImportPreviewOut, ImportRowPreview)
from app.services.categorization.categorizer import CatInput, categorize_batch
from app.services.csv_import import CsvError, MAX_BYTES, parse_csv
from app.services.expenses import category_map, make_fingerprint, new_expense, user_rules
from app.services.llm_client import LLMClient
from app.services.sanitize import normalize_merchant

router = APIRouter(prefix="/api/imports", tags=["imports"])


@router.post("/preview", response_model=ImportPreviewOut, dependencies=[Depends(rate_limit("import", 10))])
async def preview(file: UploadFile = File(...), date_format: str = Form("iso"),
                  db: Session = Depends(get_db), user: User = Depends(get_current_user),
                  llm: LLMClient | None = Depends(get_llm), settings: Settings = Depends(get_settings)):
    content = await file.read(MAX_BYTES + 1)
    try:
        parsed = parse_csv(content, date_format)
    except CsvError as e:
        raise HTTPException(422, str(e))

    valid = [r for r in parsed if not r.errors]
    existing: set[str] = set()
    if valid:
        lo, hi = min(r.date for r in valid), max(r.date for r in valid)  # type: ignore[type-var]
        existing = set(db.scalars(select(Expense.fingerprint).where(
            Expense.user_id == user.id, Expense.date >= lo, Expense.date <= hi)))
    seen: set[str] = set()
    statuses: dict[int, str] = {}
    for r in parsed:
        if r.errors:
            statuses[r.line] = "invalid"; continue
        fp = make_fingerprint(user.id, r.date, r.amount, normalize_merchant(r.merchant))  # type: ignore[arg-type]
        if fp in existing: statuses[r.line] = "duplicate_existing"
        elif fp in seen: statuses[r.line] = "duplicate_in_file"
        else: statuses[r.line] = "ok"
        seen.add(fp)

    to_cat = [r for r in valid]
    results = categorize_batch(
        [CatInput(r.merchant, r.description, float(r.amount), normalize_merchant(r.merchant)) for r in to_cat],  # type: ignore[arg-type]
        settings, llm, user_rules(db, user.id)) if to_cat else []
    by_line = {r.line: res for r, res in zip(to_cat, results)}
    llm_error = next((x.llm_error for x in results if x.llm_error), None)

    rows, counts = [], {"ok": 0, "invalid": 0, "duplicate_existing": 0, "duplicate_in_file": 0}
    for r in parsed:
        st = statuses[r.line]; counts[st] += 1
        res = by_line.get(r.line)
        rows.append(ImportRowPreview(
            line=r.line, date=r.date, amount=r.amount, merchant=r.merchant, description=r.description,
            payment_method=r.payment_method, status=st, errors=r.errors,  # type: ignore[arg-type]
            suggested_category=res.category if res else None,  # type: ignore[arg-type]
            suggested_source=res.source if res else None, suggested_confidence=res.confidence if res else None,
            needs_review=res.needs_review if res else False, include=(st == "ok")))
    return ImportPreviewOut(rows=rows, total_rows=len(rows), counts=counts, llm_used=llm is not None,
                            llm_error=llm_error)


@router.post("/commit", response_model=ImportCommitOut, dependencies=[Depends(rate_limit("import", 10))])
def commit(body: ImportCommitIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    cats = category_map(db)
    lo = min((r.date for r in body.rows), default=None)
    hi = max((r.date for r in body.rows), default=None)
    existing = set(db.scalars(select(Expense.fingerprint).where(
        Expense.user_id == user.id, Expense.date >= lo, Expense.date <= hi))) if lo else set()
    imported = not_selected = dups = 0
    for r in body.rows:
        if not r.include:
            not_selected += 1; continue
        norm = normalize_merchant(r.merchant)
        fp = make_fingerprint(user.id, r.date, r.amount, norm)
        if fp in existing and not r.import_anyway:
            dups += 1; continue  # re-checked server-side: another import may have landed since preview
        if r.suggested_source and r.suggested_category == r.category:
            source, conf, review = CategorySource(r.suggested_source), r.suggested_confidence, r.needs_review
        else:
            source, conf, review = CategorySource.user, None, False  # the user changed or chose it
        db.add(new_expense(user.id, cats[r.category.value], r.date, r.amount, r.merchant, r.description,
                           r.payment_method, source, conf, review))
        existing.add(fp)
        imported += 1
    db.commit()
    return ImportCommitOut(imported=imported, skipped_not_selected=not_selected, skipped_duplicates=dups)
