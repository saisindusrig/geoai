"""Per-project RBAC and studio-scoped access checks for collaborative workflows."""

from __future__ import annotations

from typing import Literal

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import Project, ProjectMember, User

ProjectRole = Literal["viewer", "reviewer", "editor", "owner"]
StudioId = Literal["architecture", "structural", "mepf", "civil"]

ALL_STUDIOS: tuple[StudioId, ...] = ("architecture", "structural", "mepf", "civil")
VALID_ROLES: tuple[ProjectRole, ...] = ("viewer", "reviewer", "editor", "owner")
ROLE_RANK: dict[str, int] = {
    "viewer": 0,
    "reviewer": 1,
    "editor": 2,
    "owner": 3,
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


def require_project_access(
    db: Session,
    project_id: int,
    user_id: int,
    *,
    min_role: ProjectRole = "viewer",
    studio_id: str | None = None,
) -> tuple[Project, str, list[str]]:
    """Enforce project membership, minimum role rank, and optional studio-level permission."""
    project, role, allowed_studios = resolve_project_membership(db, project_id, user_id)
    if ROLE_RANK.get(role, -1) < ROLE_RANK.get(min_role, 99):
        raise HTTPException(
            status_code=403,
            detail={
                "code": "INSUFFICIENT_PROJECT_ROLE",
                "message": f"Role '{role}' cannot perform this action; requires '{min_role}' or higher.",
                "required_role": min_role,
                "actual_role": role,
            },
        )
    if studio_id is not None and role != "owner":
        if studio_id not in allowed_studios:
            raise HTTPException(
                status_code=403,
                detail={
                    "code": "STUDIO_ACCESS_DENIED",
                    "message": f"User does not have access to the '{studio_id}' studio on this project.",
                    "studio_id": studio_id,
                    "allowed_studios": allowed_studios,
                },
            )
    return project, role, allowed_studios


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
