"""Registration, login, and JWT token endpoints."""

import re

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.startup_security import is_secure_environment, staging_cloud_run_admitted
from app.core.passwords import hash_password, verify_password
from app.core.plans import PLAN_ADMIN
from app.core.security import DEV_USER_ID, ROLE_USER, create_access_token, get_current_user, get_current_user_id
from app.db.models import User
from app.db.session import get_db
from app.services.audit import log_audit_event
from app.services.rate_limit import enforce_rate_limit, enforce_login_account_limit

router = APIRouter(prefix="/api/auth", tags=["auth"])

# Equalize the expensive password check for unknown/passwordless accounts.
# This is a non-user dummy hash, never a valid account credential.
_DUMMY_PASSWORD_HASH = hash_password("struvocivil-non-user-timing-check")


def _require_legacy_auth():
    if settings.FIREBASE_AUTH_ENABLED:
        raise HTTPException(403, 'Password and development-token login are disabled in Firebase mode')
    if is_secure_environment(settings.ENVIRONMENT) and not staging_cloud_run_admitted(settings):
        raise HTTPException(403, 'Legacy authentication is unavailable in staging/production')


@router.get('/config')
def auth_configuration():
    from app.core.firebase_auth import readiness
    state = readiness()
    protected = is_secure_environment(settings.ENVIRONMENT) and not staging_cloud_run_admitted(settings)
    return {'mode': 'firebase' if settings.FIREBASE_AUTH_ENABLED else 'unavailable' if protected else
            'legacy_jwt' if settings.AUTH_REQUIRE_JWT else 'local_development',
            'firebase': state, 'firebase_project_id': settings.FIREBASE_PROJECT_ID if state['enabled'] else None,
            'local_auth_emulator': settings.LOCAL_FIREBASE_EMULATOR,
            # Legacy FastAPI password login only. Firebase Email/Password uses
            # the Firebase SDK and is intentionally not controlled by this flag.
            'password_login_allowed': not settings.FIREBASE_AUTH_ENABLED and not protected,
            'registration_allowed': (settings.FIREBASE_AUTH_ENABLED and settings.FIREBASE_ALLOW_AUTO_PROVISION)
            or (not settings.FIREBASE_AUTH_ENABLED and not protected)}


class TokenRequest(BaseModel):
    user_id: int = DEV_USER_ID


_EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s.]+\.[^@\s]{2,}$")


class RegisterRequest(BaseModel):
    name: str = Field(min_length=2, max_length=255)
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Enter your full name (at least 2 characters).")
        return cleaned

    @field_validator("email")
    @classmethod
    def _clean_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not _EMAIL_RE.fullmatch(cleaned):
            raise ValueError("Enter a valid email address.")
        return cleaned


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def _clean_email(cls, value: str) -> str:
        return value.strip().lower()


def _user_out(user: User) -> dict:
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "role": user.role or ROLE_USER,
        "plan": user.plan or "free",
    }


def _issue_token(user: User) -> dict:
    token = create_access_token(user.id)
    return {"access_token": token, "token_type": "bearer", "user_id": user.id, "user": _user_out(user)}


@router.post("/register", status_code=201)
def register(payload: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    _require_legacy_auth()
    if is_secure_environment(settings.ENVIRONMENT) and not staging_cloud_run_admitted(settings):
        # Production onboarding belongs to the reviewed Firebase/linking flow.
        # Reject before looking up the address, regardless of account existence.
        raise HTTPException(403, "Legacy registration is unavailable in production")
    enforce_rate_limit("auth.register", request=request)
    email = payload.email.strip().lower()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(409, "An account with this email already exists")
    user = User(
        name=payload.name.strip(),
        email=email,
        password_hash=hash_password(payload.password),
        role=ROLE_USER,
        plan="free",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    log_audit_event(
        db,
        user_id=user.id,
        action="auth.register",
        entity_type="user",
        entity_id=user.id,
        metadata={"email": email},
        request=request,
    )
    return _issue_token(user)


@router.post("/login")
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    _require_legacy_auth()
    enforce_rate_limit("auth.login", request=request)
    email = payload.email.strip().lower()
    enforce_login_account_limit(email)
    user = db.query(User).filter(User.email == email).first()
    valid_password = verify_password(payload.password, user.password_hash if user and user.password_hash else _DUMMY_PASSWORD_HASH)
    if user is None or not user.password_hash or not valid_password:
        log_audit_event(
            db,
            user_id=user.id if user else None,
            action="auth.login_failed",
            entity_type="user",
            metadata={"email": email},
            request=request,
        )
        raise HTTPException(401, "Invalid email or password")
    log_audit_event(
        db,
        user_id=user.id,
        action="auth.login",
        entity_type="user",
        entity_id=user.id,
        metadata={"email": email},
        request=request,
    )
    return _issue_token(user)


@router.get("/me")
def me(user: User = Depends(get_current_user)):
    protected = is_secure_environment(settings.ENVIRONMENT) and not staging_cloud_run_admitted(settings)
    mode = (
        "firebase"
        if settings.FIREBASE_AUTH_ENABLED
        else "unavailable"
        if protected
        else "legacy_jwt"
        if settings.AUTH_REQUIRE_JWT
        else "local_development"
    )
    return {**_user_out(user), "auth_mode": mode}


@router.post("/logout-all")
def logout_all_sessions(
    request: Request,
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    enforce_rate_limit("auth.logout_all", request=request, user_id=user.id)
    revoked = False
    if settings.FIREBASE_AUTH_ENABLED:
        from app.core.firebase_auth import revoke_user_sessions, verify_identity
        if not authorization or not authorization.lower().startswith("bearer "):
            raise HTTPException(401, "Firebase identity token required")
        identity = verify_identity(authorization.split(" ", 1)[1].strip())
        revoke_user_sessions(identity.uid)
        revoked = True
    log_audit_event(
        db,
        user_id=user.id,
        action="auth.logout_all",
        entity_type="user",
        entity_id=user.id,
        metadata={"revoked_firebase": revoked},
        request=request,
    )
    return {
        "status": "ok",
        "revoked": revoked,
        "detail": (
            "All active sessions have been revoked."
            if revoked
            else "Local session cleared. Existing legacy tokens expire automatically."
        ),
    }


@router.get("/preferences")
def get_preferences(user: User = Depends(get_current_user)):
    from app.domain.user_preferences import (
        UserPreferencesResponse,
        resolve_billing_profile,
        resolve_user_preferences,
    )

    source = "server" if user.preferences_json is not None or user.billing_profile_json is not None else "default"
    return UserPreferencesResponse(
        preferences=resolve_user_preferences(user.preferences_json),
        billing_profile=resolve_billing_profile(user.billing_profile_json, fallback_name=user.name or ""),
        source=source,
    )


@router.put("/preferences")
def update_preferences(
    payload: dict,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    from fastapi import HTTPException
    from pydantic import ValidationError
    from app.domain.user_preferences import (
        UserPreferencesResponse,
        UserPreferencesUpdateRequest,
        resolve_billing_profile,
        resolve_user_preferences,
    )

    try:
        req = UserPreferencesUpdateRequest.model_validate(payload)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors()) from exc
    current_prefs = resolve_user_preferences(user.preferences_json).model_dump()
    if req.preferences is not None:
        patch = req.preferences.model_dump(exclude_unset=True, exclude_none=True)
        current_prefs.update(patch)
    validated_prefs = resolve_user_preferences(current_prefs)
    user.preferences_json = validated_prefs.model_dump()

    current_profile = resolve_billing_profile(user.billing_profile_json, fallback_name=user.name or "").model_dump()
    if req.billing_profile is not None:
        prof_patch = req.billing_profile.model_dump(exclude_unset=True, exclude_none=True)
        if "taxId" in prof_patch and isinstance(prof_patch["taxId"], str):
            prof_patch["taxId"] = prof_patch["taxId"].strip().upper()
        if "companyName" in prof_patch and isinstance(prof_patch["companyName"], str):
            prof_patch["companyName"] = prof_patch["companyName"].strip()
        current_profile.update(prof_patch)
    validated_profile = resolve_billing_profile(current_profile, fallback_name=user.name or "")
    user.billing_profile_json = validated_profile.model_dump()

    db.add(user)
    db.commit()
    db.refresh(user)
    return UserPreferencesResponse(
        preferences=validated_prefs,
        billing_profile=validated_profile,
        source="server",
    )


@router.post("/token")
def issue_token(payload: TokenRequest, db: Session = Depends(get_db)):
    """Dev-only shortcut to mint a JWT without password. Disabled in production."""
    _require_legacy_auth()
    if settings.AUTH_REQUIRE_JWT or is_secure_environment(settings.ENVIRONMENT):
        raise HTTPException(403, "Dev token endpoint is disabled when authentication is enforced")
    user = db.get(User, payload.user_id)
    if user is None:
        raise HTTPException(404, "User not found")
    return _issue_token(user)
