from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.issue_analysis import resume_plan_review, run_analysis
from app.agents.repository_workflow import create_pull_request, resume_change_review, run_implementation_pipeline
from app.api.github import get_db
from app.core.config import settings
from app.db.session import SessionLocal
from app.models import ApprovalRecord, AgentExecution, CodeChange, ExecutionLog, GitHubConnection, Issue, PullRequest, Repository, TestResult, User
from app.api.auth import require_user, require_csrf

router = APIRouter(tags=["agent executions"], dependencies=[Depends(require_csrf)])
logger = logging.getLogger(__name__)


class ExecutionStart(BaseModel):
    issue_id: UUID


class PlanReview(BaseModel):
    decision: Literal["approve", "reject"]
    comment: str | None = Field(default=None, max_length=4000)


class ChangeReview(BaseModel):
    decision: Literal["approve", "reject"]
    comment: str | None = Field(default=None, max_length=4000)
    accept_test_risk: bool = False

def owned_execution(db: Session, execution_id: UUID, user: User) -> AgentExecution | None:
    return db.scalar(select(AgentExecution).join(Issue, AgentExecution.issue_id == Issue.id)
                     .join(Repository, Issue.repository_id == Repository.id)
                     .join(GitHubConnection, Repository.github_connection_id == GitHubConnection.id)
                     .where(AgentExecution.id == execution_id, GitHubConnection.user_id == user.id))


@router.get("/agents/status")
def agent_status() -> dict[str, Any]:
    return {
        "analysis_configured": bool(settings.groq_api_key),
        "provider": "Groq",
        "model": settings.groq_model,
        "poll_interval_seconds": settings.issue_poll_interval_seconds,
        "webhook_configured": bool(settings.github_webhook_secret),
        "sandbox_available": Path("/var/run/docker.sock").exists(),
        "message": "Groq analysis is ready." if settings.groq_api_key else "Set GROQ_API_KEY in .env to enable issue analysis.",
    }


@router.post("/executions", status_code=status.HTTP_202_ACCEPTED)
def start_execution(request: ExecutionStart, background_tasks: BackgroundTasks, user: User = Depends(require_user), db: Session = Depends(get_db)):
    if not settings.groq_api_key:
        raise HTTPException(status_code=503, detail="Issue analysis is unavailable until GROQ_API_KEY is configured.")
    issue = db.scalar(select(Issue).join(Repository, Issue.repository_id == Repository.id).join(GitHubConnection, Repository.github_connection_id == GitHubConnection.id).where(Issue.id == request.issue_id, GitHubConnection.user_id == user.id))
    if issue is None:
        raise HTTPException(status_code=404, detail="Issue was not found in the local issue store.")
    active = db.scalar(select(AgentExecution).where(
        AgentExecution.issue_id == issue.id,
        AgentExecution.status.in_(["queued", "running", "awaiting_plan_approval", "plan_approved", "repository_exploration", "code_generation", "testing", "awaiting_change_approval", "change_approved", "creating_pull_request"]),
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
    change = db.scalar(select(CodeChange).where(CodeChange.execution_id == execution.id).order_by(CodeChange.created_at.desc()))
    tests = db.scalars(select(TestResult).where(TestResult.execution_id == execution.id).order_by(TestResult.created_at)).all()
    pull_request = db.scalar(select(PullRequest).where(PullRequest.execution_id == execution.id))
    return {
        "id": str(execution.id),
        "issue_id": str(execution.issue_id),
        "issue_title": issue.title if issue else None,
        "status": execution.status,
        "current_stage": execution.current_stage,
        "state": execution.state_json,
        "code_change": ({"branch_name": change.branch_name, "diff": change.diff, "status": change.status,
                         "files": [{"path": item.get("path"), "operation": item.get("operation"), "reason": item.get("reason")} for item in (change.files_changed or [])]} if change else None),
        "test_results": [{"command": item.command, "exit_code": item.exit_code, "passed": item.passed, "output": item.output,
                           "created_at": item.created_at.isoformat()} for item in tests],
        "pull_request": ({"number": pull_request.number, "url": pull_request.url, "title": pull_request.title, "status": pull_request.status} if pull_request else (execution.state_json or {}).get("pull_request")),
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
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    statement = select(AgentExecution).join(Issue, AgentExecution.issue_id == Issue.id).join(Repository, Issue.repository_id == Repository.id).join(GitHubConnection, Repository.github_connection_id == GitHubConnection.id).where(GitHubConnection.user_id == user.id)
    if issue_id:
        statement = statement.where(AgentExecution.issue_id == issue_id)
    if execution_status:
        statement = statement.where(AgentExecution.status == execution_status)
    items = db.scalars(statement.order_by(AgentExecution.created_at.desc()).limit(limit).offset(offset)).all()
    return {"executions": [execution_payload(db, item) for item in items], "limit": limit, "offset": offset}


@router.get("/executions/{execution_id}")
def get_execution(execution_id: UUID, user: User = Depends(require_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    execution = owned_execution(db, execution_id, user)
    if execution is None:
        raise HTTPException(status_code=404, detail="Execution was not found.")
    return execution_payload(db, execution)


@router.post("/executions/{execution_id}/plan-review")
def review_plan(execution_id: UUID, review: PlanReview, background_tasks: BackgroundTasks,
                user: User = Depends(require_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    execution = owned_execution(db, execution_id, user)
    if execution is None:
        raise HTTPException(status_code=404, detail="Execution was not found.")
    if execution.status != "awaiting_plan_approval":
        raise HTTPException(status_code=409, detail=f"Execution is not awaiting plan review (status: {execution.status}).")
    try:
        resume_plan_review(str(execution.id), {"decision": review.decision, "comment": review.comment})
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    db.add(ApprovalRecord(execution_id=execution.id, user_id=user.id, decision=review.decision,
                          scope="plan", comment=review.comment))
    db.commit()
    db.refresh(execution)
    if review.decision == "approve":
        background_tasks.add_task(run_implementation_pipeline, str(execution.id))
    return execution_payload(db, execution)


@router.post("/executions/{execution_id}/changes-review", status_code=status.HTTP_202_ACCEPTED)
def review_changes(execution_id: UUID, review: ChangeReview, background_tasks: BackgroundTasks,
                   user: User = Depends(require_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    execution = owned_execution(db, execution_id, user)
    if execution is None:
        raise HTTPException(status_code=404, detail="Execution was not found.")
    if execution.status != "awaiting_change_approval":
        raise HTTPException(status_code=409, detail=f"Execution is not awaiting change review (status: {execution.status}).")
    tests = db.scalars(select(TestResult).where(TestResult.execution_id == execution_id).order_by(TestResult.created_at.desc())).all()
    has_green_test = bool(tests) and tests[0].passed is True
    if review.decision == "approve" and not has_green_test and not review.accept_test_risk:
        raise HTTPException(status_code=409, detail="Tests failed or no test suite was detected. Review the output and explicitly accept the test risk to continue.")
    change = db.scalar(select(CodeChange).where(CodeChange.execution_id == execution_id).order_by(CodeChange.created_at.desc()))
    if change is None:
        raise HTTPException(status_code=409, detail="There is no generated code change to review.")
    background_tasks.add_task(resume_change_review, str(execution_id), {
        "decision": review.decision, "comment": review.comment, "accept_test_risk": review.accept_test_risk,
    })
    db.add(ApprovalRecord(execution_id=execution.id, user_id=user.id, decision=review.decision,
                          scope="change", comment=review.comment))
    db.commit()
    return {"execution_id": str(execution_id), "status": "change_review_submitted",
            "message": "Your decision is being recorded; an approved change will proceed to pull request creation."}


@router.post("/executions/{execution_id}/pull-request/retry", status_code=status.HTTP_202_ACCEPTED)
def retry_pull_request(execution_id: UUID, background_tasks: BackgroundTasks, user: User = Depends(require_user), db: Session = Depends(get_db)):
    execution = owned_execution(db, execution_id, user)
    if execution is None:
        raise HTTPException(status_code=404, detail="Execution was not found.")
    change = db.scalar(select(CodeChange).where(CodeChange.execution_id == execution_id).order_by(CodeChange.created_at.desc()))
    if change is None or change.status != "approved":
        raise HTTPException(status_code=409, detail="The code change must be approved before retrying pull request creation.")
    if db.scalar(select(PullRequest).where(PullRequest.execution_id == execution_id, PullRequest.status == "open")):
        raise HTTPException(status_code=409, detail="A pull request is already open for this execution.")
    execution.status = "change_approved"
    execution.error_summary = None
    db.commit()
    background_tasks.add_task(create_pull_request, str(execution_id))
    return {"execution_id": str(execution_id), "status": "creating_pull_request"}


@router.post("/executions/{execution_id}/retry", status_code=status.HTTP_202_ACCEPTED)
def retry_implementation(execution_id: UUID, background_tasks: BackgroundTasks, user: User = Depends(require_user), db: Session = Depends(get_db)):
    execution = owned_execution(db, execution_id, user)
    if execution is None:
        raise HTTPException(status_code=404, detail="Execution was not found.")
    if execution.status != "failed" or execution.current_stage == "pull_request_agent":
        raise HTTPException(status_code=409, detail="Only a failed implementation workflow can be restarted here; use pull-request retry for a PR failure.")
    if not (execution.state_json or {}).get("plan_decision", {}).get("decision") == "approve":
        raise HTTPException(status_code=409, detail="The implementation plan must be approved before retrying.")
    state = {**(execution.state_json or {})}
    state["implementation_attempt"] = int(state.get("implementation_attempt", 0)) + 1
    execution.state_json = state
    execution.status = "plan_approved"
    execution.current_stage = "queued"
    execution.error_summary = None
    execution.finished_at = None
    db.commit()
    background_tasks.add_task(run_implementation_pipeline, str(execution_id))
    return {"execution_id": str(execution_id), "status": "queued"}


def recover_pending_executions() -> None:
    try:
        with SessionLocal() as db:
            pending = db.scalars(select(AgentExecution.id).where(AgentExecution.status.in_(
                ["queued", "running", "plan_approved", "repository_exploration", "code_generation", "testing"]))).all()
    except Exception as exc:
        logger.warning("Could not scan pending executions at startup (%s).", type(exc).__name__)
        return
    for execution_id in pending:
        with SessionLocal() as db:
            execution = db.get(AgentExecution, execution_id)
            if execution and execution.status in {"plan_approved", "repository_exploration", "code_generation", "testing"}:
                run_implementation_pipeline(str(execution_id))
            elif execution and execution.status in {"queued", "running"}:
                run_analysis(str(execution_id))


@router.get("/pull-requests")
def list_pull_requests(limit: int = Query(default=100, ge=1, le=200), user: User = Depends(require_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(PullRequest).join(AgentExecution, PullRequest.execution_id == AgentExecution.id).join(Issue, AgentExecution.issue_id == Issue.id).join(Repository, Issue.repository_id == Repository.id).join(GitHubConnection, Repository.github_connection_id == GitHubConnection.id).where(GitHubConnection.user_id == user.id).order_by(PullRequest.created_at.desc()).limit(limit)).all()
    result = []
    for pull_request in rows:
        execution = db.get(AgentExecution, pull_request.execution_id)
        issue = db.get(Issue, execution.issue_id) if execution else None
        repository = db.get(Repository, issue.repository_id) if issue else None
        result.append({"id": str(pull_request.id), "execution_id": str(pull_request.execution_id),
                       "number": pull_request.number, "url": pull_request.url, "title": pull_request.title,
                       "status": pull_request.status, "repository": repository.full_name if repository else None,
                       "issue_number": issue.number if issue else None, "issue_title": issue.title if issue else None,
                       "created_at": pull_request.created_at.isoformat()})
    return {"pull_requests": result}
