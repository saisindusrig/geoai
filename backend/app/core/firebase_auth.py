"""Optional official-SDK verification. No token decoding or offline substitute."""
import importlib.util
import os
import math
import re
import threading
import time
import hashlib
from dataclasses import dataclass
from pathlib import Path

from fastapi import HTTPException
from app.core.config import settings
from app.core.startup_security import APPROVED_FIREBASE_PROJECT, is_secure_environment, local_emulator_allowed

_lock = threading.Lock()
_APPROVED_ADC_PROJECT = 'struvocivil-918c9'
_certificate_apps = {}
_emulator_apps = {}


def _credential_mode_error():
    """Never discover ambient ADC, including cached developer Google logins."""
    mode = settings.FIREBASE_AUTH_CREDENTIAL_MODE
    if mode == 'emulator':
        if not local_emulator_allowed(settings) or os.environ.get('FIREBASE_AUTH_EMULATOR_HOST')!='127.0.0.1:9099':
            return ('LOCAL_EMULATOR_REJECTED','Emulator requires an explicit disposable local demo configuration.')
        return None
    if mode == 'certificate':
        return None
    if mode == 'managed_cloud_run':
        from app.core.managed_firebase import local_binding, ManagedIdentityError
        try:
            local_binding(settings)
        except ManagedIdentityError as error:
            return (str(error), 'Managed Firebase prerequisites are incomplete; no fallback permitted.')
        return None
    if mode == 'adc':
        if settings.FIREBASE_PROJECT_ID != _APPROVED_ADC_PROJECT:
            return ('ADC_PROJECT_NOT_APPROVED', 'ADC requires the approved staging project.')
        return ('ADC_IDENTITY_NOT_QUALIFIED',
                'Keyless authentication is unavailable: an explicitly pinned workload identity source requires separate review. Ambient ADC discovery is forbidden.')
    return ('CREDENTIAL_MODE_UNSUPPORTED', 'Firebase credential mode is unsupported.')


@dataclass(frozen=True)
class FirebaseIdentity:
    project_id: str
    issuer: str
    uid: str
    email: str | None = None
    name: str | None = None
    email_verified: bool = False
    sign_in_provider: str | None = None


def readiness() -> dict:
    """Sanitized, local-only prerequisite inspection; never initializes the SDK."""
    if not settings.FIREBASE_AUTH_ENABLED:
        return dict(enabled=False, ready=False, code='DISABLED', message='Firebase authentication is disabled.')
    if getattr(settings,'LOCAL_FIREBASE_EMULATOR',False):
        error=_credential_mode_error()
        ready=not error and importlib.util.find_spec('firebase_admin') is not None
        return dict(enabled=True,ready=ready,code='LOCAL_EMULATOR' if ready else 'LOCAL_EMULATOR_REJECTED',
                    message='Local Firebase Auth Emulator only; unsigned test tokens are not live Firebase authentication.' if ready else 'Local emulator configuration rejected.')
    if is_secure_environment(settings.ENVIRONMENT):
        if settings.FIREBASE_PROJECT_ID != APPROVED_FIREBASE_PROJECT:
            code = 'FIREBASE_PROJECT_NOT_APPROVED'
        else:
            error = _credential_mode_error()
            code = error[0] if error else ('MANAGED_RUNTIME_NOT_QUALIFIED'
                    if settings.FIREBASE_AUTH_CREDENTIAL_MODE == 'managed_cloud_run' else 'FIREBASE_VERIFIER_NOT_QUALIFIED')
        return dict(enabled=True, ready=False, code=code,
                    message='Protected Firebase verifier is unqualified; no credential discovery or fallback permitted.')
    checks = [
        (settings.AUTH_REQUIRE_JWT, 'AUTH_ENFORCEMENT_REQUIRED'),
        (bool(re.fullmatch(r'[a-z][a-z0-9-]{4,28}[a-z0-9]', settings.FIREBASE_PROJECT_ID)), 'PROJECT_REQUIRED'),
        (not os.environ.get('FIREBASE_AUTH_EMULATOR_HOST'), 'EMULATOR_FORBIDDEN'),
        (importlib.util.find_spec('firebase_admin') is not None, 'ADMIN_SDK_MISSING'),
    ]
    for ok, code in checks:
        if not ok:
            return dict(enabled=True, ready=False, code=code, message='Firebase authentication prerequisites are incomplete. Sign-in is unavailable.')
    mode_error = _credential_mode_error()
    if mode_error:
        code, message = mode_error
        return dict(enabled=True, ready=False, code=code, message=message)
    try:
        credential_present = bool(settings.FIREBASE_AUTH_CREDENTIALS_FILE) and Path(settings.FIREBASE_AUTH_CREDENTIALS_FILE).is_file()
    except (OSError, ValueError):
        credential_present = False
    if not credential_present:
        return dict(enabled=True, ready=False, code='CREDENTIALS_MISSING', message='Firebase authentication prerequisites are incomplete. Sign-in is unavailable.')
    return dict(enabled=True, ready=True, code='PREREQUISITES_PRESENT', message='Local prerequisites present; live authentication is not qualified.')


def _sdk_app():
    if settings.FIREBASE_AUTH_CREDENTIAL_MODE == 'emulator':
        error = _credential_mode_error()
        if error:
            raise HTTPException(503, error[1])
        import firebase_admin
        from firebase_admin import initialize_app
        from google.auth.credentials import AnonymousCredentials
        key = (firebase_admin, settings.FIREBASE_PROJECT_ID, settings.LOCAL_SYNTHETIC_DATA_ROOT, '127.0.0.1:9099')
        with _lock:
            app = _emulator_apps.get(key)
            if app is None:
                app = initialize_app(AnonymousCredentials(), {'projectId': settings.FIREBASE_PROJECT_ID, 'httpTimeout': 5},
                    name='struvocivil-local-emulator-' + hashlib.sha256(repr(key[1:]).encode()).hexdigest())
                _emulator_apps[key] = app
        return app
    if settings.FIREBASE_AUTH_CREDENTIAL_MODE == 'managed_cloud_run':
        return None
    if is_secure_environment(settings.ENVIRONMENT):
        raise HTTPException(503, 'Protected Firebase verifier is unqualified; no fallback permitted')
    mode_error = _credential_mode_error()
    if mode_error:
        raise HTTPException(503, mode_error[1])
    import firebase_admin
    from firebase_admin import credentials, initialize_app
    project = settings.FIREBASE_PROJECT_ID
    with _lock:
        credential = credentials.Certificate(settings.FIREBASE_AUTH_CREDENTIALS_FILE)
        if credential.project_id != project or not credential.service_account_email:
            raise HTTPException(503, 'Firebase credentials do not match the configured project')
        key = (firebase_admin, project, str(Path(settings.FIREBASE_AUTH_CREDENTIALS_FILE).resolve()),
               credential.service_account_email)
        app = _certificate_apps.get(key)
        if app is None:
            name = 'struvocivil-certificate-' + hashlib.sha256(repr(key[1:]).encode()).hexdigest()
            app = initialize_app(credential, {'projectId': project}, name=name)
            if app.project_id != project:
                raise HTTPException(503, 'Firebase application project mismatch')
            _certificate_apps[key] = app
    return app


def _sdk_verify(token: str) -> dict:
    if settings.FIREBASE_AUTH_CREDENTIAL_MODE == 'managed_cloud_run':
        from app.core.managed_firebase import verify_token, ManagedIdentityError
        try:
            return verify_token(token, settings)
        except ManagedIdentityError:
            raise HTTPException(503, 'Managed Firebase identity is unavailable or rejected; no fallback permitted') from None
    from firebase_admin import auth
    app = _sdk_app()
    # Mandatory remote account/revocation check on every verification; no positive cache.
    return auth.verify_id_token(token, app=app, check_revoked=True, clock_skew_seconds=0)


def revoke_user_sessions(uid: str) -> None:
    """Revoke all refresh tokens for a verified Firebase UID using the pinned app."""
    if not isinstance(uid, str) or not 0 < len(uid) <= 128:
        raise HTTPException(400, 'Invalid Firebase user identifier')
    state = readiness()
    if not state['enabled'] or not state['ready']:
        raise HTTPException(503, 'Firebase session revocation is unavailable.')
    if settings.FIREBASE_AUTH_CREDENTIAL_MODE == 'managed_cloud_run':
        raise HTTPException(503, 'Managed Firebase session revocation is unqualified.')
    try:
        from firebase_admin import auth
        app = _sdk_app()
        auth.revoke_refresh_tokens(uid, app=app)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(503, 'Could not revoke active sessions. Try again later.') from None


def verify_identity(token: str) -> FirebaseIdentity:
    state = readiness()
    managed = settings.FIREBASE_AUTH_ENABLED and settings.FIREBASE_AUTH_CREDENTIAL_MODE == 'managed_cloud_run'
    if not state['enabled'] or (not state['ready'] and not managed):
        raise HTTPException(503, state['message'])
    if not isinstance(token, str) or not token or len(token) > 16384:
        raise HTTPException(401, 'Invalid Firebase identity token')
    try:
        claims = _sdk_verify(token)
    except HTTPException:
        raise
    except Exception as exc:
        # Only official SDK credential failures become 401. Everything else fails
        # unavailable, including certificate fetch, IAM and account-service errors.
        try:
            from firebase_admin import auth
        except ImportError:
            raise HTTPException(503, 'Firebase Admin SDK unavailable; no fallback identity accepted') from None
        if isinstance(exc, (auth.InvalidIdTokenError, auth.ExpiredIdTokenError,
                            auth.RevokedIdTokenError, auth.UserDisabledError)):
            raise HTTPException(401, 'Invalid, expired, revoked or disabled Firebase identity') from None
        raise HTTPException(503, 'Firebase verification unavailable; no fallback identity accepted') from None
    project = settings.FIREBASE_PROJECT_ID
    issuer = f'https://securetoken.google.com/{project}'
    now = time.time()
    try:
        uid = claims['sub']
        valid = (claims['aud'] == project and claims['iss'] == issuer
                 and isinstance(uid, str) and 0 < len(uid) <= 128
                 and claims.get('uid') == uid
                 and all(isinstance(claims[k], (int, float)) and not isinstance(claims[k], bool) and math.isfinite(claims[k])
                         for k in ('exp', 'iat', 'auth_time'))
                 and claims['exp'] > now and 0 <= claims['auth_time'] <= claims['iat'] <= now
                 and not (claims.get('firebase') or {}).get('tenant'))
    except (KeyError, TypeError, AttributeError, OverflowError):
        valid = False
    if not valid:
        raise HTTPException(401, 'Firebase identity does not match the configured project or token lifetime')
    raw_email = claims.get('email')
    email = raw_email.strip().lower() if isinstance(raw_email, str) and 3 <= len(raw_email.strip()) <= 255 else None
    raw_name = claims.get('name')
    name = raw_name.strip()[:255] if isinstance(raw_name, str) and raw_name.strip() else None
    email_verified = claims.get('email_verified') is True
    raw_provider = (claims.get('firebase') or {}).get('sign_in_provider')
    sign_in_provider = (
        raw_provider if isinstance(raw_provider, str) and re.fullmatch(r'[a-z0-9.-]{1,40}', raw_provider) else None
    )
    return FirebaseIdentity(
        project,
        issuer,
        uid,
        email=email,
        name=name,
        email_verified=email_verified,
        sign_in_provider=sign_in_provider,
    )
