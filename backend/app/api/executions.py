from __future__ import annotations

import logging
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.issue_analysis import resume_plan_review, run_analysis
from app.api.github import get_db
from app.core.config import settings
from app.db.session import SessionLocal
from app.models import AgentExecution, ExecutionLog, Issue

router = APIRouter(tags=["agent executions"])
logger = logging.getLogger(__name__)


class ExecutionStart(BaseModel):
    issue_id: UUID


class PlanReview(BaseModel):
    decision: Literal["approve", "reject"]
    comment: str | None = Field(default=None, max_length=4000)


@router.get("/agents/status")
def agent_status() -> dict[str, Any]:
    return {
        "analysis_configured": bool(settings.groq_api_key),
        "provider": "Groq",
        "model": settings.groq_model,
        "poll_interval_seconds": settings.issue_poll_interval_seconds,
        "message": "Groq analysis is ready." if settings.groq_api_key else "Set GROQ_API_KEY in .env to enable issue analysis.",
    }


@router.post("/executions", status_code=status.HTTP_202_ACCEPTED)
def start_execution(request: ExecutionStart, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    if not settings.groq_api_key:
        raise HTTPException(status_code=503, detail="Issue analysis is unavailable until GROQ_API_KEY is configured.")
    issue = db.get(Issue, request.issue_id)
    if issue is None:
        raise HTTPException(status_code=404, detail="Issue was not found in the local issue store.")
    active = db.scalar(select(AgentExecution).where(
        AgentExecution.issue_id == issue.id,
        AgentExecution.status.in_(["queued", "running", "awaiting_plan_approval", "plan_approved"]),
    ))
    if active:
        raise HTTPException(status_code=409, detail={"message": "An active execution already exists for this issue.", "execution_id": str(active.id)})
    execution = AgentExecution(issue_id=issue.id, status="queued", current_stage="queued", state_json={})
    db.add(execution)
    db.commit()
    db.refresh(execution)
    background_tasks.add_task(run_analysis, str(execution.id))
    return {"execution_id": str(execution.id), "issue_id": str(issue.id), "status": execution.status}


def execution_payload(db: Session, execution: AgentExecution) -> dict[str, Any]:
    issue = db.get(Issue, execution.issue_id)
    logs = db.scalars(select(ExecutionLog).where(ExecutionLog.execution_id == execution.id)
                      .order_by(ExecutionLog.created_at)).all()
    return {
        "id": str(execution.id),
        "issue_id": str(execution.issue_id),
        "issue_title": issue.title if issue else None,
        "status": execution.status,
        "current_stage": execution.current_stage,
        "state": execution.state_json,
        "error": execution.error_summary,
        "started_at": execution.started_at.isoformat() if execution.started_at else None,
        "finished_at": execution.finished_at.isoformat() if execution.finished_at else None,
        "logs": [{"level": log.level, "stage": log.stage, "message": log.message,
                   "details": log.details, "created_at": log.created_at.isoformat()} for log in logs],
    }


@router.get("/executions")
def list_executions(
    issue_id: UUID | None = None,
    execution_status: str | None = Query(default=None, alias="status", max_length=40),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    statement = select(AgentExecution)
    if issue_id:
        statement = statement.where(AgentExecution.issue_id == issue_id)
    if execution_status:
        statement = statement.where(AgentExecution.status == execution_status)
    items = db.scalars(statement.order_by(AgentExecution.created_at.desc()).limit(limit).offset(offset)).all()
    return {"executions": [execution_payload(db, item) for item in items], "limit": limit, "offset": offset}


@router.get("/executions/{execution_id}")
def get_execution(execution_id: UUID, db: Session = Depends(get_db)) -> dict[str, Any]:
    execution = db.get(AgentExecution, execution_id)
    if execution is None:
        raise HTTPException(status_code=404, detail="Execution was not found.")
    return execution_payload(db, execution)


@router.post("/executions/{execution_id}/plan-review")
def review_plan(execution_id: UUID, review: PlanReview, db: Session = Depends(get_db)) -> dict[str, Any]:
    execution = db.get(AgentExecution, execution_id)
    if execution is None:
        raise HTTPException(status_code=404, detail="Execution was not found.")
    if execution.status != "awaiting_plan_approval":
        raise HTTPException(status_code=409, detail=f"Execution is not awaiting plan review (status: {execution.status}).")
    try:
        resume_plan_review(str(execution.id), {"decision": review.decision, "comment": review.comment})
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    db.refresh(execution)
    return execution_payload(db, execution)


def recover_pending_executions() -> None:
    try:
        with SessionLocal() as db:
            pending = db.scalars(select(AgentExecution.id).where(AgentExecution.status.in_(["queued", "running"]))).all()
    except Exception as exc:
        logger.warning("Could not scan pending executions at startup (%s).", type(exc).__name__)
        return
    for execution_id in pending:
        run_analysis(str(execution_id))
