import time
from collections import defaultdict, deque
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session
from .config import get_settings
from .db import get_db
from .models import User
from .security import decode_token

_bearer = HTTPBearer(auto_error=False)
_hits: dict[str, deque] = defaultdict(deque)  # single-process limiter; use Redis if you scale out


def _limit(key: str, per_minute: int):
    now, q = time.monotonic(), _hits[key]
    while q and now - q[0] > 60:
        q.popleft()
    if len(q) >= per_minute:
        raise HTTPException(429, "Too many requests. Wait a minute and try again.")
    q.append(now)


def auth_rate_limit(request: Request):
    _limit(f"auth:{request.client.host if request.client else '?'}", get_settings().auth_rate_limit_per_minute)


def current_user(cred: HTTPAuthorizationCredentials | None = Depends(_bearer), db: Session = Depends(get_db)) -> User:
    uid = decode_token(cred.credentials) if cred else None
    user = db.get(User, uid) if uid else None
    if not user:
        raise HTTPException(401, "Sign in to continue.", headers={"WWW-Authenticate": "Bearer"})
    _limit(f"user:{user.id}", get_settings().rate_limit_per_minute)
    return user


def ai_user(user: User = Depends(current_user)) -> User:
    """Document text is sent to external AI providers, so the user must have agreed first."""
    if not user.ai_consent:
        raise HTTPException(403, "consent_required")
    return user
