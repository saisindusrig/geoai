"""Opt-in, metadata-only Firebase credential boundary. No network at import.

This is prepared integration, not managed-runtime/IAM qualification. Generic
ADC discovery, service-account keys and impersonation are deliberately absent.
JWT signatures are verified only by the installed official Google/Firebase SDKs.
"""
from dataclasses import dataclass
import hashlib
import http.client
import json
import math
import os
import re
import secrets
import ssl
import threading
import time
from types import SimpleNamespace
from urllib.parse import parse_qs, unquote, urlencode, urlsplit

from app.core.startup_security import APPROVED_FIREBASE_PROJECT, check_protected_process_environment

MODE = 'managed_cloud_run'
SERVICE_ACCOUNT = 'struvocivil-staging-verifier@struvocivil-918c9.iam.gserviceaccount.com'
SERVICE = 'struvocivil-stg-api'
PROJECT_NUMBER = '811049052914'  # Owner-supplied Gate 2I Web app project number.
REGION = 'asia-south1'
AUDIENCE = 'https://struvocivil.com/internal/managed-firebase-staging'
METADATA = 'http://169.254.169.254/computeMetadata/v1/'
SCOPE = 'https://www.googleapis.com/auth/identitytoolkit'
CERTS = 'https://www.googleapis.com/oauth2/v1/certs'
_lock = threading.Lock()
_clients = {}


class ManagedIdentityError(RuntimeError):
    """Fixed diagnostic code only; no URLs, bodies, tokens or private values."""


@dataclass(frozen=True)
class Binding:
    project: str
    email: str
    subject: str
    service: str
    revision: str
    region: str = REGION


def local_binding(settings, process=None):
    """No SDK, file, metadata or other network discovery in local policy."""
    process = dict(os.environ) if process is None else process
    if not settings.FIREBASE_AUTH_ENABLED or not settings.FIREBASE_MANAGED_ENABLED:
        raise ManagedIdentityError('MANAGED_MODE_DISABLED')
    if settings.FIREBASE_AUTH_CREDENTIAL_MODE != MODE:
        raise ManagedIdentityError('MANAGED_MODE_REQUIRED')
    if settings.ENVIRONMENT.strip().lower() != 'staging':
        raise ManagedIdentityError('MANAGED_STAGING_REQUIRED')
    if not settings.AUTH_REQUIRE_JWT:
        raise ManagedIdentityError('AUTH_ENFORCEMENT_REQUIRED')
    if settings.FIREBASE_PROJECT_ID != APPROVED_FIREBASE_PROJECT:
        raise ManagedIdentityError('MANAGED_PROJECT_NOT_APPROVED')
    if settings.FIREBASE_AUTH_CREDENTIALS_FILE:
        raise ManagedIdentityError('MANAGED_KEY_FILES_FORBIDDEN')
    try:
        check_protected_process_environment(process)
    except RuntimeError:
        raise ManagedIdentityError('MANAGED_CREDENTIAL_OVERRIDE_FORBIDDEN') from None
    for name, value in process.items():
        upper = name.upper()
        if value and (upper.endswith('_PROXY') or upper in {
            'GOOGLE_API_USE_CLIENT_CERTIFICATE', 'GOOGLE_API_CERTIFICATE_CONFIG',
            'GOOGLE_API_USE_MTLS_ENDPOINT', 'GOOGLE_CLOUD_QUOTA_PROJECT',
            'GOOGLE_CLOUD_UNIVERSE_DOMAIN', 'GOOGLE_AUTH_TRUST_BOUNDARY_ENABLED',
            'REQUESTS_CA_BUNDLE', 'CURL_CA_BUNDLE', 'SSL_CERT_FILE', 'SSL_CERT_DIR',
            'NETRC', 'GCE_METADATA_MTLS_MODE', 'GCE_METADATA_TIMEOUT',
            'GCE_METADATA_DETECT_RETRIES', 'NO_GCE_CHECK', 'FIREBASE_CONFIG',
        } or upper.startswith(('CLOUDSDK_', 'GOOGLE_AUTH_', 'FIREBASE_AUTH_EMULATOR'))):
            raise ManagedIdentityError('MANAGED_TRANSPORT_OVERRIDE_FORBIDDEN')
    email = settings.FIREBASE_MANAGED_SERVICE_ACCOUNT
    subject = settings.FIREBASE_MANAGED_SERVICE_ACCOUNT_SUBJECT
    service = settings.FIREBASE_MANAGED_SERVICE
    if email != SERVICE_ACCOUNT or service != SERVICE or not re.fullmatch(r'[0-9]{15,25}', subject):
        raise ManagedIdentityError('MANAGED_PRINCIPAL_APPROVAL_REQUIRED')
    revision = process.get('K_REVISION', '')
    if (process.get('K_SERVICE') != service or process.get('K_CONFIGURATION') != service
            or not re.fullmatch(re.escape(service) + r'-[a-z0-9-]{1,80}', revision)):
        raise ManagedIdentityError('MANAGED_RUNTIME_MARKERS_REQUIRED')
    return Binding(APPROVED_FIREBASE_PROJECT, email, subject, service, revision)


class PinnedRequest:
    """Narrow transport protocol used by official google-auth, not a JWT decoder.

    Fixed link-local metadata IP, default TLS trust for Google certificates,
    no proxies/netrc, no redirects/retries, two-second socket timeouts/bounded bodies.
    """
    def __init__(self, binding):
        self.binding = binding

    def __call__(self, url, method='GET', body=None, headers=None, timeout=None, **kwargs):
        parsed = urlsplit(url)
        if method != 'GET' or body is not None or parsed.username or parsed.password or parsed.fragment:
            raise ManagedIdentityError('MANAGED_TRANSPORT_REQUEST_REJECTED')
        metadata = parsed.scheme == 'http' and parsed.netloc in {'metadata.google.internal', '169.254.169.254'}
        if metadata:
            path = unquote(parsed.path)
            prefix = '/computeMetadata/v1/'
            if not path.startswith(prefix):
                raise ManagedIdentityError('MANAGED_METADATA_PATH_REJECTED')
            relative = path[len(prefix):]
            query = parse_qs(parsed.query, keep_blank_values=True)
            account_paths = {'instance/service-accounts/default/', f'instance/service-accounts/{self.binding.email}/'}
            if relative in {'project/project-id', 'project/numeric-project-id', 'instance/region', 'instance/service-accounts/default/email'}:
                allowed = not query
            elif relative in account_paths:
                allowed = query == {'recursive': ['true']}
            elif relative == 'instance/service-accounts/default/identity':
                audience = query.get('audience', [''])[0]
                allowed = (set(query) == {'audience', 'format'} and query.get('format') == ['full']
                           and len(query.get('audience', [])) == 1
                           and re.fullmatch(re.escape(AUDIENCE) + r'/[A-Za-z0-9_-]{32}', audience) is not None)
            elif relative == 'instance/service-accounts/default/token':
                allowed = query == {'scopes': [SCOPE]}
            else:
                allowed = False
            if not allowed:
                raise ManagedIdentityError('MANAGED_METADATA_PATH_REJECTED')
            connection = http.client.HTTPConnection('169.254.169.254', timeout=2)
            # No caller-provided auth, Host or forwarding headers.
            sent_headers = {'Metadata-Flavor': 'Google'}
            limit = 16384
        elif url == CERTS:
            connection = http.client.HTTPSConnection('www.googleapis.com', timeout=2, context=ssl.create_default_context())
            sent_headers = {}
            limit = 65536
        else:
            raise ManagedIdentityError('MANAGED_TRANSPORT_TARGET_REJECTED')
        try:
            target = parsed.path + ('?' + parsed.query if parsed.query else '')
            connection.request('GET', target, headers=sent_headers)
            response = connection.getresponse()
            data = response.read(limit + 1)
            received = {k.lower(): v for k, v in response.getheaders()}
            if response.status != 200 or len(data) > limit:
                raise ManagedIdentityError('MANAGED_METADATA_OR_CERTIFICATES_UNAVAILABLE')
            if metadata and received.get('metadata-flavor') != 'Google':
                raise ManagedIdentityError('MANAGED_METADATA_FLAVOR_REJECTED')
            if metadata and relative in account_paths:
                if json.loads(data).get('email') != self.binding.email:
                    raise ManagedIdentityError('MANAGED_ATTACHED_IDENTITY_REJECTED')
            return SimpleNamespace(status=200, data=data, headers=received)
        except ManagedIdentityError:
            raise
        except Exception:
            raise ManagedIdentityError('MANAGED_TRANSPORT_UNAVAILABLE') from None
        finally:
            connection.close()


def attest(binding, request):
    """Require fixed metadata plus an officially verified Google identity token."""
    def text(path):
        result = request(METADATA + path)
        if result.status != 200 or result.headers.get('metadata-flavor') != 'Google' or len(result.data) > 16384:
            raise ManagedIdentityError('MANAGED_METADATA_REJECTED')
        return result.data.decode('utf-8').strip()
    try:
        if (text('project/project-id') != binding.project
                or text('project/numeric-project-id') != PROJECT_NUMBER
                or text('instance/region') != f'projects/{PROJECT_NUMBER}/regions/{binding.region}'
                or text('instance/service-accounts/default/email') != binding.email):
            raise ManagedIdentityError('MANAGED_ATTACHED_IDENTITY_REJECTED')
        # Per-check challenge prevents a copied metadata ID token from serving
        # as proof in a later call. Official google-auth verifies this audience.
        audience = AUDIENCE + '/' + secrets.token_urlsafe(24)
        token = text('instance/service-accounts/default/identity?' + urlencode({'audience': audience, 'format': 'full'}))
        if not token:
            raise ManagedIdentityError('MANAGED_SIGNED_IDENTITY_REJECTED')
        from google.oauth2.id_token import verify_oauth2_token
        claims = verify_oauth2_token(token, request, audience=audience, clock_skew_in_seconds=0)
        now = time.time()
        if (claims.get('iss') != 'https://accounts.google.com' or claims.get('aud') != audience
                or claims.get('email') != binding.email or claims.get('sub') != binding.subject
                or claims.get('email_verified') is not True
                or not all(isinstance(claims.get(k), (int, float)) and not isinstance(claims.get(k), bool)
                           and math.isfinite(claims[k]) for k in ('exp', 'iat'))
                or not (0 <= claims['iat'] <= now < claims['exp'] <= now + 3660)):
            raise ManagedIdentityError('MANAGED_SIGNED_IDENTITY_REJECTED')
    except ManagedIdentityError:
        raise
    except Exception:
        raise ManagedIdentityError('MANAGED_SIGNED_IDENTITY_UNAVAILABLE') from None


def create_credential(binding, request, current_binding):
    # Explicit managed source: never ApplicationDefault()/google.auth.default().
    from google.auth.compute_engine import Credentials
    class PinnedComputeCredential(Credentials):
        def refresh(self, ignored_request):
            if current_binding() != binding:
                raise ManagedIdentityError('MANAGED_BINDING_CHANGED')
            attest(binding, request)
            # Official OAuth credential refresh, with only the pinned transport.
            super().refresh(request)
            if self.service_account_email != binding.email or current_binding() != binding:
                self.token = None
                raise ManagedIdentityError('MANAGED_BINDING_CHANGED')
    return PinnedComputeCredential(service_account_email=binding.email, scopes=[SCOPE], universe_domain='googleapis.com')


def _harden_client(client):
    # Version-pinned Admin 7.7.0 exposes no public transport injection for these
    # sessions. Refuse changed SDK shapes instead of silently using env/netrc.
    try:
        sessions = [client._token_verifier.request.session, client._user_manager.http_client.session]
        from requests.adapters import HTTPAdapter
        for session in sessions:
            session.trust_env = False
            session.mount('https://', HTTPAdapter(max_retries=0))
    except Exception:
        raise ManagedIdentityError('MANAGED_SDK_TRANSPORT_NOT_SUPPORTED') from None


def verify_token(token, settings):
    binding = local_binding(settings)
    current = lambda: local_binding(settings)
    request = PinnedRequest(binding)
    attest(binding, request)  # Always recheck, including cache hits.
    import firebase_admin
    if getattr(firebase_admin, '__version__', None) != '7.7.0':
        raise ManagedIdentityError('MANAGED_SDK_VERSION_NOT_REVIEWED')
    from firebase_admin import auth
    key = (firebase_admin, binding)
    with _lock:
        if current() != binding:
            raise ManagedIdentityError('MANAGED_BINDING_CHANGED')
        client = _clients.get(key)
        if client is None:
            if len(_clients) >= 16:
                raise ManagedIdentityError('MANAGED_BINDING_CACHE_LIMIT')
            credential = create_credential(binding, request, current)
            name = 'struvocivil-managed-' + hashlib.sha256(repr(binding).encode()).hexdigest()
            # Never adopt a Firebase get_app() or a certificate-mode app.
            app = firebase_admin.initialize_app(credential, {'projectId': binding.project, 'httpTimeout': 2}, name=name)
            if app.project_id != binding.project:
                raise ManagedIdentityError('MANAGED_SDK_PROJECT_REJECTED')
            client = auth.Client(app)
            _harden_client(client)
            _clients[key] = client
    claims = client.verify_id_token(token, check_revoked=True, clock_skew_seconds=0)
    if current() != binding:
        raise ManagedIdentityError('MANAGED_BINDING_CHANGED')
    return claims
