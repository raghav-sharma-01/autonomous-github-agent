from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import SessionLocal
from app.models import AuthSession, User

router = APIRouter(prefix="/auth", tags=["authentication"])
SESSION_COOKIE = "agent_session"
STATE_COOKIE = "github_oauth_state"

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()

def _cookie_options() -> dict:
    return {"httponly": True, "secure": settings.secure_cookies, "samesite": "lax", "path": "/"}

def current_session(request: Request, db: Session) -> tuple[User, AuthSession]:
    raw = request.cookies.get(SESSION_COOKIE)
    if not raw:
        raise HTTPException(status_code=401, detail="Sign in with GitHub to continue.")
    session = db.scalar(select(AuthSession).where(AuthSession.token_hash == _hash(raw)))
    now = datetime.now(timezone.utc)
    if not session or session.expires_at <= now:
        if session:
            db.delete(session); db.commit()
        raise HTTPException(status_code=401, detail="Your session has expired. Sign in again.")
    user = db.get(User, session.user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="This account is disabled.")
    return user, session

def require_csrf(request: Request, db: Session = Depends(get_db)) -> None:
    if request.method in {"GET", "HEAD", "OPTIONS"} or request.url.path.endswith("/webhook"):
        return
    user, session = current_session(request, db)
    supplied = request.headers.get("x-csrf-token", "")
    if not supplied or not hmac.compare_digest(supplied, session.csrf_token):
        raise HTTPException(status_code=403, detail="CSRF token is missing or invalid. Refresh the page and try again.")

def require_user(request: Request, db: Session = Depends(get_db)) -> User:
    return current_session(request, db)[0]

@router.get("/github")
def github_login(response: Response):
    if not settings.github_client_id or not settings.github_client_secret or not settings.session_secret:
        raise HTTPException(status_code=503, detail="GitHub sign-in is not configured. Set GITHUB_CLIENT_ID, GITHUB_CLIENT_SECRET, and SESSION_SECRET.")
    state = secrets.token_urlsafe(32)
    signature = hmac.new(settings.session_secret.encode(), state.encode(), hashlib.sha256).hexdigest()
    redirect = RedirectResponse("https://github.com/login/oauth/authorize?" + urlencode({
        "client_id": settings.github_client_id,
        "redirect_uri": f"{settings.app_base_url.rstrip('/')}/api/v1/auth/callback",
        "scope": "read:user user:email",
        "state": state,
    }), status_code=302)
    redirect.set_cookie(STATE_COOKIE, f"{state}.{signature}", max_age=600, **_cookie_options())
    return redirect

@router.get("/callback")
def github_callback(code: str, state: str, request: Request, db: Session = Depends(get_db)):
    if not settings.github_client_id or not settings.github_client_secret or not settings.session_secret:
        raise HTTPException(status_code=503, detail="GitHub sign-in is not configured.")
    cookie_state = request.cookies.get(STATE_COOKIE, "")
    try:
        nonce, signature = cookie_state.rsplit(".", 1)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="GitHub sign-in state is invalid. Please start again.") from exc
    expected = hmac.new(settings.session_secret.encode(), state.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(nonce, state) or not hmac.compare_digest(signature, expected):
        raise HTTPException(status_code=400, detail="GitHub sign-in state is invalid. Please start again.")
    try:
        with httpx.Client(timeout=15, follow_redirects=False) as client:
            token_response = client.post("https://github.com/login/oauth/access_token", headers={"Accept": "application/json"}, json={
                "client_id": settings.github_client_id, "client_secret": settings.github_client_secret, "code": code,
            })
            token_response.raise_for_status()
            access_token = token_response.json().get("access_token")
            if not access_token:
                raise ValueError("GitHub did not return a token")
            profile_response = client.get("https://api.github.com/user", headers={"Authorization": f"Bearer {access_token}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"})
            profile_response.raise_for_status()
            profile = profile_response.json()
            email_response = client.get("https://api.github.com/user/emails", headers={"Authorization": f"Bearer {access_token}", "Accept": "application/vnd.github+json"})
            emails = email_response.json() if email_response.is_success else []
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(status_code=502, detail="GitHub sign-in could not be completed.") from exc
    github_id, login = profile.get("id"), profile.get("login")
    if not github_id or not login:
        raise HTTPException(status_code=502, detail="GitHub returned an incomplete profile.")
    email = next((item.get("email") for item in emails if item.get("primary") and item.get("verified")), None)
    email = email or f"{github_id}+{login}@users.noreply.github.com"
    user = db.scalar(select(User).where(User.github_user_id == int(github_id)))
    if user is None:
        user = User(github_user_id=int(github_id), email=email, display_name=str(profile.get("name") or login))
        db.add(user)
    else:
        user.email = email
        user.display_name = str(profile.get("name") or login)
        user.is_active = True
    db.flush()
    raw_session, csrf = secrets.token_urlsafe(48), secrets.token_urlsafe(32)
    db.add(AuthSession(user_id=user.id, token_hash=_hash(raw_session), csrf_token=csrf,
                       expires_at=datetime.now(timezone.utc) + timedelta(hours=12)))
    db.commit()
    redirect = RedirectResponse(settings.app_base_url.rstrip("/") + "/", status_code=303)
    redirect.set_cookie(SESSION_COOKIE, raw_session, max_age=43200, **_cookie_options())
    redirect.delete_cookie(STATE_COOKIE, path="/", secure=settings.secure_cookies, httponly=True, samesite="lax")
    return redirect

@router.get("/me")
def me(request: Request, db: Session = Depends(get_db)):
    user, session = current_session(request, db)
    return {"user": {"id": str(user.id), "github_user_id": user.github_user_id, "login": user.display_name, "email": user.email}, "csrf_token": session.csrf_token}

@router.post("/logout", dependencies=[Depends(require_csrf)])
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    _, session = current_session(request, db)
    db.delete(session); db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/", secure=settings.secure_cookies, httponly=True, samesite="lax")
    return {"ok": True}
