from __future__ import annotations

from uuid import UUID
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.github import get_db
from app.models import GitHubConnection, Issue, Repository, User
from app.api.auth import require_user, require_csrf
from app.services.issue_discovery import sync_repository_issues

router = APIRouter(prefix="/issues", tags=["issues"], dependencies=[Depends(require_csrf)])


def issue_dict(issue: Issue, repository: Repository) -> dict[str, Any]:
    return {
        "id": str(issue.id),
        "github_issue_id": issue.github_issue_id,
        "number": issue.number,
        "repository": repository.full_name,
        "title": issue.title,
        "body": issue.body,
        "state": issue.state,
        "processing_status": issue.processing_status,
        "labels": issue.labels,
        "comments": issue.comments_json,
        "metadata": issue.metadata_json,
        "first_discovered_at": issue.created_at.isoformat(),
        "last_record_updated_at": issue.updated_at.isoformat(),
    }


@router.post("/discover")
def discover_issues(repository_id: UUID | None = None, user: User = Depends(require_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    """Fetch open issues from one selected repository, or all selected repositories."""
    statement = select(Repository).join(GitHubConnection, Repository.github_connection_id == GitHubConnection.id).where(Repository.is_enabled.is_(True), GitHubConnection.user_id == user.id)
    if repository_id:
        statement = statement.where(Repository.id == repository_id)
    repositories = db.scalars(statement.order_by(Repository.full_name)).all()
    if repository_id and not repositories:
        exists = db.scalar(select(Repository).join(GitHubConnection, Repository.github_connection_id == GitHubConnection.id).where(Repository.id == repository_id, GitHubConnection.user_id == user.id))
        if exists:
            raise HTTPException(status_code=409, detail="Repository is not selected for issue discovery.")
        raise HTTPException(status_code=404, detail="Repository was not found.")
    if not repositories:
        return {"message": "No repositories are selected for issue discovery.", "results": []}
    results = []
    for repository in repositories:
        results.append(sync_repository_issues(db, repository))
    return {"results": results}


@router.get("")
def list_issues(
    status: str | None = None,
    repository_id: UUID | None = None,
    search: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(require_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    statement = select(Issue, Repository).join(Repository, Issue.repository_id == Repository.id).join(GitHubConnection, Repository.github_connection_id == GitHubConnection.id).where(GitHubConnection.user_id == user.id)
    if status:
        statement = statement.where(Issue.processing_status == status)
    if repository_id:
        statement = statement.where(Issue.repository_id == repository_id)
    if search:
        statement = statement.where(Issue.title.ilike(f"%{search}%"))
    rows = db.execute(statement.order_by(Issue.created_at.desc()).limit(limit).offset(offset)).all()
    return {"issues": [issue_dict(issue, repository) for issue, repository in rows],
            "limit": limit, "offset": offset}


@router.get("/{issue_id}")
def get_issue(issue_id: UUID, user: User = Depends(require_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    row = db.execute(select(Issue, Repository).join(Repository, Issue.repository_id == Repository.id)
                     .join(GitHubConnection, Repository.github_connection_id == GitHubConnection.id).where(Issue.id == issue_id, GitHubConnection.user_id == user.id)).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Issue was not found.")
    issue, repository = row
    return issue_dict(issue, repository)
