"""Audited identity association boundary with opt-in open sign-up provisioning."""
import hashlib
from uuid import uuid4
from sqlalchemy import Column, Integer, MetaData, String, Table, UniqueConstraint, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from fastapi import HTTPException
from app.core.config import settings
from app.core.firebase_auth import FirebaseIdentity
from app.db.models import AuditLog, User

identity_metadata = MetaData()
identity_links = Table('auth_identity_links', identity_metadata,
    Column('id', String(36), primary_key=True),
    Column('issuer', String(255), nullable=False),
    Column('subject', String(128), nullable=False),
    Column('user_id', Integer, nullable=False),
    Column('approved_by', Integer, nullable=False),
    Column('audit_id', Integer, nullable=False, unique=True),
    Column('state', String(16), nullable=False),
    UniqueConstraint('issuer', 'subject'),
    UniqueConstraint('issuer', 'user_id'))


def _auto_provision(db, identity: FirebaseIdentity) -> int:
    if not identity.email or not identity.email_verified:
        raise HTTPException(403, 'Please verify your email address before signing in.')
    identity_metadata.create_all(db.get_bind(), checkfirst=True)
    user = db.query(User).filter(User.email == identity.email).one_or_none()
    if user is not None:
        if user.role == 'admin':
            raise HTTPException(403, 'Administrator accounts must be linked manually.')
        existing_for_user = db.execute(select(identity_links).where(
            identity_links.c.issuer == identity.issuer,
            identity_links.c.user_id == user.id)).mappings().one_or_none()
        if existing_for_user is not None:
            raise HTTPException(403, 'This email is already linked to a different Firebase account.')
    else:
        display_name = (identity.name or identity.email.split('@')[0])[:255]
        user = User(name=display_name, email=identity.email, password_hash=None, role='user', plan='free')
        db.add(user)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            user = db.query(User).filter(User.email == identity.email).one_or_none()
            if user is None or user.role == 'admin':
                raise HTTPException(403, 'Account could not be provisioned automatically.') from None
    link_id = str(uuid4())
    proof = dict(
        issuer=identity.issuer,
        subject_sha256=hashlib.sha256(identity.uid.encode()).hexdigest(),
        internal_user_id=user.id,
        approved_by=user.id,
    )
    entry = AuditLog(
        user_id=user.id,
        action='auth.firebase.auto_provisioned',
        entity_type='identity_link',
        entity_id=link_id,
        metadata_json=proof,
    )
    db.add(entry)
    db.flush()
    try:
        db.execute(identity_links.insert().values(
            id=link_id,
            issuer=identity.issuer,
            subject=identity.uid,
            user_id=user.id,
            approved_by=user.id,
            audit_id=entry.id,
            state='AUTO',
        ))
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.execute(select(identity_links).where(
            identity_links.c.issuer == identity.issuer,
            identity_links.c.subject == identity.uid)).mappings().one_or_none()
        if existing is not None and existing['state'] in {'ACTIVE', 'AUTO'}:
            return existing['user_id']
        raise HTTPException(403, 'Firebase identity could not be linked.') from None
    return user.id


def resolve_link(db, identity: FirebaseIdentity) -> int:
    try:
        row = db.execute(select(identity_links).where(
            identity_links.c.issuer == identity.issuer,
            identity_links.c.subject == identity.uid)).mappings().one_or_none()
    except SQLAlchemyError:
        if settings.FIREBASE_ALLOW_AUTO_PROVISION:
            db.rollback()
            return _auto_provision(db, identity)
        raise HTTPException(503, 'Identity linking is not provisioned; no account was created') from None
    if row is None:
        if settings.FIREBASE_ALLOW_AUTO_PROVISION:
            return _auto_provision(db, identity)
        raise HTTPException(403, 'Firebase identity is not linked to an authorized internal account')
    if row['state'] == 'AUTO' and settings.FIREBASE_ALLOW_AUTO_PROVISION:
        user = db.get(User, row['user_id'])
        approval = db.get(AuditLog, row['audit_id'])
        expected = dict(issuer=identity.issuer,
                        subject_sha256=hashlib.sha256(identity.uid.encode()).hexdigest(),
                        internal_user_id=row['user_id'], approved_by=row['approved_by'])
        if (user is None or user.role == 'admin' or approval is None
                or approval.action != 'auth.firebase.auto_provisioned'
                or approval.entity_type != 'identity_link' or approval.entity_id != row['id']
                or approval.user_id != row['approved_by'] or approval.metadata_json != expected):
            raise HTTPException(403, 'Identity association lacks matching audit authorization')
        return user.id
    if row['state'] != 'ACTIVE':
        raise HTTPException(403, 'Firebase identity is not linked to an authorized internal account')
    user = db.get(User, row['user_id'])
    approval = db.get(AuditLog, row['audit_id'])
    approver = db.get(User, row['approved_by'])
    # Bind the association to an existing explicit audit approval; never email.
    expected = dict(issuer=identity.issuer,
                    subject_sha256=hashlib.sha256(identity.uid.encode()).hexdigest(),
                    internal_user_id=row['user_id'], approved_by=row['approved_by'])
    if (user is None or approver is None or approver.role != 'admin'
            or approval is None or approval.action != 'auth.firebase.link_approved'
            or approval.entity_type != 'identity_link' or approval.entity_id != row['id']
            or approval.user_id != row['approved_by'] or approval.metadata_json != expected):
        raise HTTPException(403, 'Identity association lacks matching audit authorization')
    return user.id
