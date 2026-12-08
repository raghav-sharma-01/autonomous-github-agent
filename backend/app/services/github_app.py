from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
import jwt
from fastapi import HTTPException

from app.core.config import settings

API_ROOT = "https://api.github.com"
API_HEADERS = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}


def app_jwt() -> str:
    if not settings.github_app_configured:
        raise HTTPException(status_code=503, detail="GitHub App is not configured.")
    now = datetime.now(timezone.utc)
    try:
        if settings.github_app_private_key_path:
            private_key = Path(settings.github_app_private_key_path).read_text(encoding="utf-8")
        elif settings.github_app_private_key:
            private_key = settings.github_app_private_key.replace("\\n", "\n")
        else:
            raise ValueError("No GitHub App private key is configured")
        return jwt.encode({"iat": now - timedelta(seconds=30), "exp": now + timedelta(minutes=8),
                           "iss": str(settings.github_app_id)}, private_key, algorithm="RS256")
    except Exception as exc:
        raise HTTPException(status_code=503, detail="GitHub App private key is invalid or unreadable.") from exc


def github_json(method: str, path: str, *, token: str, body: dict | None = None) -> Any:
    headers = {**API_HEADERS, "Authorization": f"Bearer {token}"}
    try:
        with httpx.Client(timeout=20.0, follow_redirects=False) as client:
            response = client.request(method, f"{API_ROOT}{path}", headers=headers, json=body)
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Could not reach the GitHub API.") from exc
    if response.is_error:
        raise HTTPException(status_code=502, detail=f"GitHub API request failed (HTTP {response.status_code}).")
    try:
        return response.json()
    except ValueError as exc:
        raise HTTPException(status_code=502, detail="GitHub returned an invalid response.") from exc


def installation_token(installation_id: int) -> str:
    data = github_json("POST", f"/app/installations/{installation_id}/access_tokens", token=app_jwt(), body={})
    token = data.get("token") if isinstance(data, dict) else None
    if not isinstance(token, str) or not token:
        raise HTTPException(status_code=502, detail="GitHub did not return an installation token.")
    return token
