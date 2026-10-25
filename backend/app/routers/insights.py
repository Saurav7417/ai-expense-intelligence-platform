import re
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_db
from app.deps import get_current_user, get_llm, get_today, rate_limit
from app.models import Expense, User
from app.schemas import AskIn, AskOut, EvidenceTxn
from app.services.analytics import explain, operations as ops
from app.services.analytics.periods import PeriodSpec
from app.services.analytics.plan import SUPPORTED_QUESTIONS, Plan
from app.services.analytics.planner import plan_question
from app.services.llm_client import LLMClient

router = APIRouter(prefix="/api/insights", tags=["insights"])


def _answer(db: Session, user: User, plan: Plan, plan_source: str, question: str, today: date,
            llm: LLMClient | None, settings: Settings, notes: list[str]) -> AskOut:
    result = ops.execute(db, user.id, plan, today)  # user_id comes from the session, never from the plan
    summary = explain.computed_summary(result.operation, result.facts, settings.currency)
    narrative, reason = explain.ai_narrative(result.operation, result.facts, llm)
    if reason:
        notes.append(f"AI narrative unavailable ({reason}); showing computed summary only.")
    return AskOut(
        supported=True, question=question, operation=result.operation,
        plan=plan.model_dump(mode="json", exclude_none=True), plan_source=plan_source,  # type: ignore[arg-type]
        computed_summary=summary, facts=result.facts,
        evidence=[EvidenceTxn.model_validate(e) for e in result.evidence],
        ai_narrative=narrative, ai_notes=notes)


@router.post("/ask", response_model=AskOut, dependencies=[Depends(rate_limit("ask", 20))])
def ask(body: AskIn, db: Session = Depends(get_db), user: User = Depends(get_current_user),
        llm: LLMClient | None = Depends(get_llm), today: date = Depends(get_today),
        settings: Settings = Depends(get_settings)):
    merchants = list(db.scalars(select(Expense.merchant_norm).where(Expense.user_id == user.id).distinct().limit(500)))
    outcome = plan_question(body.question, today, llm, merchants)
    notes = []
    if outcome.llm_error:
        notes.append(f"The AI planner failed ({outcome.llm_error}); used the built-in rule-based parser instead.")
    if not outcome.plan:
        return AskOut(supported=False, question=body.question, unsupported_reason=outcome.unsupported_reason,
                      suggested_questions=SUPPORTED_QUESTIONS, plan_source=outcome.source, ai_notes=notes)  # type: ignore[arg-type]
    return _answer(db, user, outcome.plan, outcome.source, body.question, today, llm, settings, notes)


@router.get("/monthly-summary", response_model=AskOut, dependencies=[Depends(rate_limit("ask", 20))])
def monthly_summary(month: str | None = None, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user), llm: LLMClient | None = Depends(get_llm),
                    today: date = Depends(get_today), settings: Settings = Depends(get_settings)):
    if month and not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month):
        raise HTTPException(422, "month must be YYYY-MM")
    spec = PeriodSpec(kind="month", year=int(month[:4]), month=int(month[5:])) if month else PeriodSpec(kind="this_month")
    plan = Plan(operation="compare_periods", period=spec)
    return _answer(db, user, plan, "rules", "Monthly summary", today, llm, settings, [])
