from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import SessionLocal
from app.models import GitHubConnection, Repository
from app.models import User
from app.api.auth import require_user, require_csrf, current_session
from app.services.github_app import app_jwt, github_json, installation_token
from app.services.issue_discovery import process_issue_webhook, process_pull_request_webhook

router = APIRouter(prefix="/github", tags=["github"])
STATE_COOKIE = "github_install_state"


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def require_configured() -> None:
    if not settings.github_app_configured:
        raise HTTPException(status_code=503, detail={
            "message": "GitHub App is not configured.",
            "required_environment": ["GITHUB_APP_ID", "GITHUB_APP_SLUG", "GITHUB_APP_PRIVATE_KEY_PATH or GITHUB_APP_PRIVATE_KEY", "GITHUB_STATE_SECRET"],
        })


@router.get("/status")
def github_status(user: User = Depends(require_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    connections = db.scalars(select(GitHubConnection).where(GitHubConnection.user_id == user.id).order_by(GitHubConnection.created_at)).all()
    return {
        "configured": settings.github_app_configured,
        "connected": bool(connections),
        "connection_count": len(connections),
        "message": "GitHub App is ready." if settings.github_app_configured else "Set the GitHub App environment variables to enable connection.",
        "connections": [{"installation_id": c.installation_id, "account": c.login, "account_type": c.account_type} for c in connections],
    }


@router.get("/install", include_in_schema=False)
def start_install(request: Request, db: Session = Depends(get_db)):
    require_configured()
    user, _ = current_session(request, db)
    state = secrets.token_urlsafe(32)
    state_payload = f"{user.id}.{state}"
    redirect = RedirectResponse(
        f"https://github.com/apps/{settings.github_app_slug}/installations/new?{urlencode({'state': state})}",
        status_code=302,
    )
    signature = hmac.new(settings.github_state_secret.encode(), state_payload.encode(), hashlib.sha256).hexdigest()
    redirect.set_cookie(STATE_COOKIE, f"{state_payload}.{signature}", max_age=600, httponly=True, secure=settings.secure_cookies, samesite="lax", path="/api/v1/github")
    return redirect


@router.get("/callback")
def finish_install(
    request: Request,
    installation_id: int = Query(gt=0),
    setup_action: str = Query(default="install"),
    state: str | None = None,
    db: Session = Depends(get_db),
):
    require_configured()
    user, _ = current_session(request, db)
    cookie_state = request.cookies.get(STATE_COOKIE)
    if not state or not cookie_state:
        raise HTTPException(status_code=400, detail="GitHub installation state is missing or invalid. Start again from the app.")
    try:
        state_user_id, cookie_nonce, cookie_signature = cookie_state.rsplit(".", 2)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="GitHub installation state is missing or invalid. Start again from the app.") from exc
    state_payload = f"{state_user_id}.{state}"
    expected_signature = hmac.new(settings.github_state_secret.encode(), state_payload.encode(), hashlib.sha256).hexdigest()
    if state_user_id != str(user.id) or not secrets.compare_digest(state, cookie_nonce) or not secrets.compare_digest(expected_signature, cookie_signature):
        raise HTTPException(status_code=400, detail="GitHub installation state is missing or invalid. Start again from the app.")
    if setup_action not in {"install", "update"}:
        raise HTTPException(status_code=400, detail="GitHub installation was not completed.")

    # Verify that this installation belongs to this GitHub App. Never trust the query ID alone.
    installation = github_json("GET", f"/app/installations/{installation_id}", token=app_jwt())
    account = installation.get("account") or {}
    account_id, login = account.get("id"), account.get("login")
    if not account_id or not login:
        raise HTTPException(status_code=502, detail="GitHub installation response is missing its account.")
    connection = db.scalar(select(GitHubConnection).where(GitHubConnection.installation_id == installation_id))
    if connection is None:
        connection = GitHubConnection(installation_id=installation_id, user_id=user.id, github_user_id=int(account_id), login=str(login),
                                      account_type=str(account.get("type") or "Organization"), credential_ref=None)
        db.add(connection)
    else:
        if connection.user_id not in (None, user.id):
            raise HTTPException(status_code=409, detail="This GitHub installation is already linked to another account.")
        connection.user_id = user.id
        connection.github_user_id = int(account_id)
        connection.login = str(login)
        connection.account_type = str(account.get("type") or "Organization")
    db.commit()
    redirect = RedirectResponse(f"{settings.app_base_url.rstrip('/')}/?github=connected", status_code=303)
    redirect.delete_cookie(STATE_COOKIE, path="/api/v1/github", httponly=True,
                           secure=settings.secure_cookies, samesite="lax")
    return redirect


@router.get("/repositories")
def list_repositories(installation_id: int = Query(gt=0), user: User = Depends(require_user), db: Session = Depends(get_db)) -> dict[str, Any]:
    connection = db.scalar(select(GitHubConnection).where(GitHubConnection.installation_id == installation_id, GitHubConnection.user_id == user.id))
    if connection is None:
        raise HTTPException(status_code=404, detail="GitHub installation is not connected. Install the app first.")
    token = installation_token(installation_id)
    repos: list[dict[str, Any]] = []
    page = 1
    while True:
        batch = github_json("GET", f"/installation/repositories?per_page=100&page={page}", token=token).get("repositories", [])
        if not isinstance(batch, list):
            raise HTTPException(status_code=502, detail="GitHub returned an unexpected repository list.")
        for item in batch:
            owner = item.get("owner") or {}
            repo_id = item.get("id")
            full_name = item.get("full_name")
            if not repo_id or not full_name:
                continue
            row = db.scalar(select(Repository).where(Repository.github_repo_id == int(repo_id)))
            if row is None:
                row = Repository(github_connection_id=connection.id, github_repo_id=int(repo_id), full_name=str(full_name),
                                 default_branch=str(item.get("default_branch") or "main"), is_enabled=False)
                db.add(row)
            else:
                row.github_connection_id = connection.id
                row.full_name = str(full_name)
                row.default_branch = str(item.get("default_branch") or "main")
            repos.append({"id": int(repo_id), "full_name": str(full_name), "private": bool(item.get("private")),
                          "default_branch": item.get("default_branch"), "owner": owner.get("login"), "selected": bool(row.is_enabled)})
        if len(batch) < 100:
            break
        page += 1
    db.commit()
    return {"installation_id": installation_id, "account": connection.login, "repositories": repos}


class RepositorySelection(BaseModel):
    enabled: bool


@router.put("/repositories/{github_repo_id}/selection", dependencies=[Depends(require_csrf)])
def set_repository_selection(github_repo_id: int, selection: RepositorySelection, user: User = Depends(require_user), db: Session = Depends(get_db)):
    repository = db.scalar(select(Repository).join(GitHubConnection, Repository.github_connection_id == GitHubConnection.id).where(Repository.github_repo_id == github_repo_id, GitHubConnection.user_id == user.id))
    if repository is None:
        raise HTTPException(status_code=404, detail="Repository was not found in a connected installation. Refresh the repository list first.")
    repository.is_enabled = selection.enabled
    db.commit()
    return {"github_repo_id": repository.github_repo_id, "full_name": repository.full_name, "selected": repository.is_enabled}


@router.post("/webhook", status_code=202)
async def receive_github_webhook(request: Request, background_tasks: BackgroundTasks):
    if not settings.github_webhook_secret:
        raise HTTPException(status_code=503, detail="GitHub webhook secret is not configured.")
    content_length = request.headers.get("content-length")
    if content_length and content_length.isdigit() and int(content_length) > 2_000_000:
        raise HTTPException(status_code=413, detail="GitHub webhook payload is too large.")
    body = await request.body()
    if len(body) > 2_000_000:
        raise HTTPException(status_code=413, detail="GitHub webhook payload is too large.")
    signature = request.headers.get("x-hub-signature-256", "")
    expected = "sha256=" + hmac.new(settings.github_webhook_secret.encode(), body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature, expected):
        raise HTTPException(status_code=401, detail="GitHub webhook signature is invalid.")
    event = request.headers.get("x-github-event", "")
    if event not in {"issues", "issue_comment", "pull_request"}:
        return {"received": True, "processed": False, "reason": "event_not_used"}
    try:
        payload = await request.json()
        repo_id = int(payload["repository"]["id"])
        installation_id = int(payload["installation"]["id"])
        action = str(payload.get("action") or "")
    except (ValueError, TypeError, KeyError):
        raise HTTPException(status_code=400, detail="GitHub webhook payload is incomplete.")
    if event in {"issues", "issue_comment"}:
        try:
            issue_number = int(payload["issue"]["number"])
            issue_state = str(payload["issue"].get("state") or "open")
        except (ValueError, TypeError, KeyError):
            raise HTTPException(status_code=400, detail="GitHub issue webhook payload is incomplete.")
        background_tasks.add_task(process_issue_webhook, repo_id, installation_id, action, issue_number, issue_state)
    else:
        try:
            pull_request = payload["pull_request"]
            github_pr_id = int(pull_request["id"])
            merged = bool(pull_request.get("merged"))
            pr_state = str(pull_request.get("state") or "open")
        except (ValueError, TypeError, KeyError):
            raise HTTPException(status_code=400, detail="GitHub pull request webhook payload is incomplete.")
        background_tasks.add_task(process_pull_request_webhook, repo_id, installation_id, github_pr_id, action, merged, pr_state)
    return {"received": True, "processed": True}
