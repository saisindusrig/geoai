"""Per-project capability-based RBAC and studio-scoped access checks for collaborative workflows."""

from __future__ import annotations

from typing import Literal

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import Project, ProjectMember, User

ProjectRole = Literal["viewer", "reviewer", "editor", "owner"]
StudioId = Literal["architecture", "structural", "mepf", "civil"]
ProjectCapability = Literal[
    "project:read",
    "draft:create_or_edit",
    "draft:accept_working_branch",
    "draft:accept_project_head",
    "studio:technical_review",
    "cad2d:markup_review",
    "cad2d:publish_cde",
    "pipeline:approve_gate",
    "engineering:signoff",
    "project:admin",
]

ALL_STUDIOS: tuple[StudioId, ...] = ("architecture", "structural", "mepf", "civil")
VALID_ROLES: tuple[ProjectRole, ...] = ("viewer", "reviewer", "editor", "owner")

CAPABILITY_ALLOWED_ROLES: dict[ProjectCapability, frozenset[str]] = {
    "project:read": frozenset({"viewer", "reviewer", "editor", "owner"}),
    "draft:create_or_edit": frozenset({"editor", "owner"}),
    "draft:accept_working_branch": frozenset({"editor", "owner"}),
    "draft:accept_project_head": frozenset({"owner"}),
    "studio:technical_review": frozenset({"reviewer", "owner"}),
    "cad2d:markup_review": frozenset({"editor", "reviewer", "owner"}),
    "cad2d:publish_cde": frozenset({"editor", "owner"}),
    "pipeline:approve_gate": frozenset({"reviewer", "owner"}),
    "engineering:signoff": frozenset({"reviewer", "owner"}),
    "project:admin": frozenset({"owner"}),
}

_MIN_ROLE_TO_CAPABILITY: dict[str, ProjectCapability] = {
    "viewer": "project:read",
    "reviewer": "studio:technical_review",
    "editor": "draft:create_or_edit",
    "owner": "project:admin",
}

SERVICE_ACTOR_ROLE = "service"
AUTHORIZED_SERVICE_IDENTITIES: frozenset[str] = frozenset({
    "design_orchestrator",
    "system_worker",
    "fixture_seeder",
})


def resolve_authorized_service_actor(db: Session, service_identity: str) -> User:
    """Resolve (or provision) a dedicated non-owner service identity User row."""
    ident = (service_identity or "").strip().lower()
    if ident not in AUTHORIZED_SERVICE_IDENTITIES:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "UNAUTHORIZED_SERVICE_IDENTITY",
                "message": f"Service identity '{service_identity}' is not authorized.",
            },
        )
    email = f"{ident}@service.struvocivil.internal"
    user = db.query(User).filter(User.email == email).first()
    if user is None:
        try:
            with db.begin_nested():
                user = User(
                    name=f"StruvoCivil Service ({ident})",
                    email=email,
                    password_hash=None,
                    role=SERVICE_ACTOR_ROLE,
                    plan="system",
                )
                db.add(user)
                db.flush()
        except IntegrityError:
            user = db.query(User).filter(User.email == email).first()
            if user is None:
                raise
    if user.role != SERVICE_ACTOR_ROLE:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "INVALID_SERVICE_IDENTITY",
                "message": f"Account '{email}' does not hold role '{SERVICE_ACTOR_ROLE}'.",
            },
        )
    return user


def resolve_project_membership(
    db: Session,
    project_id: int,
    user_id: int,
) -> tuple[Project, str, list[str]]:
    """Return (project, role, allowed_studios) or raise 404 if user is not a member/owner."""
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    if project.user_id == user_id:
        return project, "owner", list(ALL_STUDIOS)
    member = (
        db.query(ProjectMember)
        .filter(ProjectMember.project_id == project_id, ProjectMember.user_id == user_id)
        .first()
    )
    if member is None:
        raise HTTPException(status_code=404, detail="Project not found")
    studios = [s for s in (member.allowed_studios_json or []) if s in ALL_STUDIOS]
    return project, str(member.role or "viewer"), studios


def require_project_capability(
    db: Session,
    project_id: int,
    user_id: int,
    capability: ProjectCapability,
    *,
    studio_id: str | None = None,
    require_verified_license: bool = False,
    jurisdiction: str = "INTL",
    disciplines: list[str] | None = None,
    credential_id: str | None = None,
) -> tuple[Project, str, list[str]]:
    """Enforce project membership, non-hierarchical capability matrix, studio scope, and optional PE/SE license."""
    project, role, allowed_studios = resolve_project_membership(db, project_id, user_id)
    allowed_roles = CAPABILITY_ALLOWED_ROLES.get(capability)
    if allowed_roles is None or role not in allowed_roles:
        if capability == "draft:accept_project_head":
            raise HTTPException(
                status_code=403,
                detail={
                    "code": "OWNER_ACCEPTANCE_REQUIRED",
                    "message": (
                        f"Role '{role}' cannot accept changes into the canonical project head; "
                        "only the project owner can perform this action."
                    ),
                    "capability": capability,
                    "actual_role": role,
                },
            )
        raise HTTPException(
            status_code=403,
            detail={
                "code": "INSUFFICIENT_PROJECT_ROLE",
                "message": f"Role '{role}' cannot perform capability '{capability}'.",
                "capability": capability,
                "actual_role": role,
            },
        )

    if studio_id is not None and role != "owner":
        if role == "reviewer":
            if allowed_studios and studio_id not in allowed_studios:
                raise HTTPException(
                    status_code=403,
                    detail={
                        "code": "STUDIO_ACCESS_DENIED",
                        "message": f"User does not have reviewer access to the '{studio_id}' studio on this project.",
                        "studio_id": studio_id,
                        "allowed_studios": allowed_studios,
                    },
                )
        elif studio_id not in allowed_studios:
            raise HTTPException(
                status_code=403,
                detail={
                    "code": "STUDIO_ACCESS_DENIED",
                    "message": f"User does not have access to the '{studio_id}' studio on this project.",
                    "studio_id": studio_id,
                    "allowed_studios": allowed_studios,
                },
            )

    if capability == "engineering:signoff" or require_verified_license:
        from app.services.governance.license_registry import resolve_active_credential_for_signoff

        resolve_active_credential_for_signoff(
            db,
            user_id=user_id,
            jurisdiction=jurisdiction,
            disciplines=disciplines,
            credential_id=credential_id,
        )

    return project, role, allowed_studios


def require_project_access(
    db: Session,
    project_id: int,
    user_id: int,
    *,
    min_role: ProjectRole = "viewer",
    studio_id: str | None = None,
) -> tuple[Project, str, list[str]]:
    """Enforce project membership, capability-mapped role permission, and optional studio scope."""
    capability = _MIN_ROLE_TO_CAPABILITY.get(min_role)
    if capability is None:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "INSUFFICIENT_PROJECT_ROLE",
                "message": f"Invalid required role '{min_role}'.",
                "required_role": min_role,
            },
        )
    try:
        return require_project_capability(
            db,
            project_id,
            user_id,
            capability,
            studio_id=studio_id,
        )
    except HTTPException as exc:
        if exc.status_code == 403 and isinstance(exc.detail, dict) and exc.detail.get("code") == "INSUFFICIENT_PROJECT_ROLE":
            detail = dict(exc.detail)
            detail["required_role"] = min_role
            raise HTTPException(status_code=403, detail=detail) from exc
        raise


def upsert_project_member(
    db: Session,
    project: Project,
    target_user_id: int,
    role: ProjectRole,
    allowed_studios: list[str],
) -> ProjectMember:
    """Add or update a collaborator on a project."""
    user = db.get(User, target_user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="Target user not found")
    if target_user_id == project.user_id:
        role = "owner"
        clean_studios = list(ALL_STUDIOS)
    else:
        if role not in VALID_ROLES:
            raise HTTPException(status_code=422, detail=f"Invalid role '{role}'")
        clean_studios = sorted({s for s in allowed_studios if s in ALL_STUDIOS})
        if role == "owner" and not clean_studios:
            clean_studios = list(ALL_STUDIOS)

    member = (
        db.query(ProjectMember)
        .filter(ProjectMember.project_id == project.id, ProjectMember.user_id == target_user_id)
        .first()
    )
    if member is None:
        member = ProjectMember(
            project_id=project.id,
            user_id=target_user_id,
            role=role,
            allowed_studios_json=clean_studios,
        )
        db.add(member)
    else:
        member.role = role
        member.allowed_studios_json = clean_studios
    db.flush()
    return member
