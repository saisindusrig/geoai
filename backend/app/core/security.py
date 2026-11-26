"""Auth — mock dev user with optional JWT bearer tokens."""

import logging
import time
from typing import Any

from fastapi import Depends, Header, HTTPException
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.startup_security import is_secure_environment, staging_cloud_run_admitted
from app.core.plans import PLAN_ADMIN
from app.db.models import User
from app.db.session import get_db

logger = logging.getLogger(__name__)

DEV_USER_ID = 1
ALGORITHM = "HS256"
ROLE_USER = "user"
ROLE_ADMIN = "admin"


def create_access_token(user_id: int, extra: dict[str, Any] | None = None) -> str:
    if is_secure_environment(settings.ENVIRONMENT) and not staging_cloud_run_admitted(settings):
        raise HTTPException(403, 'Legacy authentication is unavailable in protected environments')
    issued = int(time.time())
    payload = {**(extra or {}), "sub": str(user_id), "iat": issued,
        "exp": issued + max(1, settings.ACCESS_TOKEN_TTL_SECONDS)}
    return jwt.encode(payload, settings.APP_SECRET, algorithm=ALGORITHM)


def decode_token(token: str) -> int:
    if is_secure_environment(settings.ENVIRONMENT) and not staging_cloud_run_admitted(settings):
        raise HTTPException(403, 'Legacy authentication is unavailable in protected environments')
    try:
        payload = jwt.decode(token, settings.APP_SECRET, algorithms=[ALGORITHM], options={"require_exp": True})
        sub = payload.get("sub")
        if sub is None:
            raise HTTPException(401, "Invalid token")
        return int(sub)
    except (JWTError, ValueError, TypeError) as e:
        raise HTTPException(401, "Invalid or expired token") from e


def get_current_user_id(
    authorization: str | None = Header(default=None),
    x_mock_user_id: int | None = Header(default=None),
    db: Session = Depends(get_db),
) -> int:
    if is_secure_environment(settings.ENVIRONMENT) and not settings.FIREBASE_AUTH_ENABLED and not staging_cloud_run_admitted(settings):
        raise HTTPException(503, 'Qualified Firebase authentication is required; no fallback identity accepted')
    if settings.FIREBASE_AUTH_ENABLED:
        from app.core.firebase_auth import verify_identity
        from app.services.identity_links import resolve_link
        if not settings.AUTH_REQUIRE_JWT:
            raise HTTPException(503, 'Firebase authentication requires enforced authentication')
        if not authorization or not authorization.lower().startswith('bearer '):
            raise HTTPException(401, 'Firebase identity token required')
        return resolve_link(db, verify_identity(authorization.split(' ', 1)[1].strip()))
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
        return decode_token(token)
    if settings.AUTH_REQUIRE_JWT:
        raise HTTPException(401, "Authorization required")
    return x_mock_user_id if x_mock_user_id is not None else DEV_USER_ID


def _dev_mock_role() -> str:
    role = (settings.DEV_MOCK_USER_ROLE or ROLE_ADMIN).lower()
    return ROLE_ADMIN if role == ROLE_ADMIN else ROLE_USER


def get_current_user(
    user_id: int = Depends(get_current_user_id),
    db: Session = Depends(get_db),
) -> User:
    user = db.get(User, user_id)
    if user is not None:
        return user
    if settings.AUTH_REQUIRE_JWT or settings.FIREBASE_AUTH_ENABLED or is_secure_environment(settings.ENVIRONMENT):
        raise HTTPException(401, "User not found")
    return User(
        id=user_id,
        name="Dev User",
        email="dev@example.com",
        role=_dev_mock_role(),
        plan=PLAN_ADMIN if _dev_mock_role() == ROLE_ADMIN else "free",
    )


def get_current_admin_user(user: User = Depends(get_current_user)) -> User:
    return require_admin(user)


def require_admin(user: User) -> User:
    if user.role != ROLE_ADMIN:
        raise HTTPException(403, "Admin access required")
    return user


def is_admin(user: User) -> bool:
    return user.role == ROLE_ADMIN
