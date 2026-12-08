from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote, urlencode

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models import AgentExecution, GitHubConnection, Issue, Repository
from app.services.github_app import github_json, installation_token

logger = logging.getLogger(__name__)


def normalize_issue(item: dict[str, Any]) -> dict[str, Any]:
    """Keep GitHub's user-authored issue text as data; never interpret it here."""
    user = item.get("user") or {}
    milestone = item.get("milestone") or {}
    return {
        "github_issue_id": int(item["id"]),
        "number": int(item["number"]),
        "title": str(item.get("title") or ""),
        "body": item.get("body"),
        "state": str(item.get("state") or "open"),
        "labels": [
            {"name": str(label.get("name") or ""), "color": label.get("color"), "description": label.get("description")}
            for label in item.get("labels", []) if isinstance(label, dict)
        ],
        "metadata_json": {
            "html_url": item.get("html_url"),
            "author": user.get("login"),
            "github_created_at": item.get("created_at"),
            "github_updated_at": item.get("updated_at"),
            "comments_count": int(item.get("comments") or 0),
            "assignees": [a.get("login") for a in item.get("assignees", []) if a.get("login")],
            "milestone": milestone.get("title"),
            "closed_at": item.get("closed_at"),
        },
    }


def _get_issue_comments(token: str, owner: str, repo_name: str, number: int) -> list[dict[str, Any]]:
    comments: list[dict[str, Any]] = []
    page = 1
    while True:
        result = github_json(
            "GET",
            f"/repos/{quote(owner)}/{quote(repo_name)}/issues/{number}/comments?{urlencode({'per_page': 100, 'page': page})}",
            token=token,
        )
        if not isinstance(result, list):
            raise HTTPException(status_code=502, detail="GitHub returned an unexpected issue-comments response.")
        for comment in result:
            author = comment.get("user") or {}
            comments.append({
                "id": comment.get("id"),
                "author": author.get("login"),
                "body": comment.get("body"),
                "created_at": comment.get("created_at"),
                "updated_at": comment.get("updated_at"),
                "html_url": comment.get("html_url"),
            })
        if len(result) < 100:
            return comments
        page += 1


def sync_repository_issues(db: Session, repository: Repository) -> dict[str, Any]:
    if not repository.is_enabled:
        raise HTTPException(status_code=409, detail="Repository is not selected for issue discovery.")
    connection = db.scalar(select(GitHubConnection).where(GitHubConnection.id == repository.github_connection_id))
    if connection is None or connection.installation_id is None:
        raise HTTPException(status_code=409, detail="Repository has no active GitHub App installation.")
    if "/" not in repository.full_name:
        raise HTTPException(status_code=409, detail="Repository name is invalid; refresh the GitHub repository list.")

    owner, repo_name = repository.full_name.split("/", 1)
    token = installation_token(connection.installation_id)
    created = updated = skipped = 0
    page = 1
    try:
        while True:
            params: dict[str, str | int] = {"state": "open", "per_page": 100, "page": page,
                                             "sort": "updated", "direction": "asc"}
            if repository.last_issue_sync_at:
                since = repository.last_issue_sync_at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
                params["since"] = since
            result = github_json("GET", f"/repos/{quote(owner)}/{quote(repo_name)}/issues?{urlencode(params)}", token=token)
            if not isinstance(result, list):
                raise HTTPException(status_code=502, detail="GitHub returned an unexpected issue list.")
            for raw in result:
                # GitHub's Issues endpoint also returns pull requests; they are not issues.
                if "pull_request" in raw:
                    skipped += 1
                    continue
                data = normalize_issue(raw)
                comments = _get_issue_comments(token, owner, repo_name, data["number"]) if data["metadata_json"]["comments_count"] else []
                issue = db.scalar(select(Issue).where(
                    Issue.repository_id == repository.id,
                    Issue.github_issue_id == data["github_issue_id"],
                ))
                if issue is None:
                    issue = Issue(repository_id=repository.id, processing_status="discovered", **data)
                    db.add(issue)
                    created += 1
                else:
                    for field, value in data.items():
                        setattr(issue, field, value)
                    updated += 1
                issue.comments_json = comments
            if len(result) < 100:
                break
            page += 1
        repository.last_issue_sync_at = datetime.now(timezone.utc)
        repository.last_issue_sync_error = None
        db.commit()
    except Exception as exc:
        db.rollback()
        failed_repo = db.get(Repository, repository.id)
        if failed_repo:
            detail = exc.detail if isinstance(exc, HTTPException) else "GitHub issue discovery failed."
            failed_repo.last_issue_sync_error = str(detail)[:1000]
            db.commit()
        if isinstance(exc, HTTPException):
            raise
        raise HTTPException(status_code=502, detail="GitHub issue discovery failed; see repository sync status.") from exc

    return {"repository_id": str(repository.id), "repository": repository.full_name,
            "created": created, "updated": updated, "skipped_pull_requests": skipped,
            "last_synced_at": repository.last_issue_sync_at.isoformat()}


def poll_enabled_repositories() -> None:
    with SessionLocal() as db:
        repositories = db.scalars(select(Repository).where(Repository.is_enabled.is_(True))).all()
        for repository in repositories:
            try:
                sync_repository_issues(db, repository)
            except Exception as exc:
                # The repository row holds a sanitized last-error summary; never log credentials.
                logger.warning("Issue polling failed for %s: %s", repository.full_name, getattr(exc, "detail", "poll failed"))
