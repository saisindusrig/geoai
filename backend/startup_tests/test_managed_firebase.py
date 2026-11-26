"""Gate 2Q mocked managed identities; no real metadata, credentials or services."""
from concurrent.futures import ThreadPoolExecutor
import copy
import json
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi import HTTPException
import google.auth
from google.oauth2 import id_token
from app.core.config import settings
from app.core import firebase_auth, managed_firebase as managed
RealPinnedRequest = managed.PinnedRequest
from app.core.startup_security import StartupSecurityError, enforce_qualified_dependencies
import test_firebase_auth as existing
from test_firebase_auth import sdk  # noqa: F401
from test_private_beta_security import secured  # noqa: F401
from conftest import db_session  # noqa: F401


@pytest.fixture
def runtime(sdk, monkeypatch):
    for name in list(managed.os.environ):
        if name.upper().endswith('_PROXY') or name.upper().startswith(('GOOGLE_', 'GCE_', 'CLOUDSDK_')) or name.upper() in {'FIREBASE_CONFIG','NETRC','REQUESTS_CA_BUNDLE','CURL_CA_BUNDLE','SSL_CERT_FILE','SSL_CERT_DIR'}:
            monkeypatch.delenv(name, raising=False)
    values = dict(ENVIRONMENT='staging', FIREBASE_AUTH_ENABLED=True, AUTH_REQUIRE_JWT=True,
        FIREBASE_AUTH_CREDENTIAL_MODE=managed.MODE, FIREBASE_AUTH_CREDENTIALS_FILE='',
        FIREBASE_PROJECT_ID='struvocivil-918c9', FIREBASE_MANAGED_ENABLED=True,
        FIREBASE_MANAGED_SERVICE_ACCOUNT=managed.SERVICE_ACCOUNT,
        FIREBASE_MANAGED_SERVICE_ACCOUNT_SUBJECT='123456789012345678901', FIREBASE_MANAGED_SERVICE=managed.SERVICE)
    for name, value in values.items(): monkeypatch.setattr(settings, name, value)
    for name, value in dict(K_SERVICE=managed.SERVICE, K_CONFIGURATION=managed.SERVICE, K_REVISION=managed.SERVICE+'-synthetic-001').items():monkeypatch.setenv(name, value)
    monkeypatch.setattr(existing, 'PROJECT', 'struvocivil-918c9')
    monkeypatch.setattr(existing, 'ISSUER', 'https://securetoken.google.com/struvocivil-918c9')
    monkeypatch.setattr(managed, '_clients', {})
    sdk.module.__version__ = '7.7.0'
    forbidden = Mock(side_effect=AssertionError('ADC discovery, keys or global app adoption forbidden'))
    monkeypatch.setattr(google.auth, 'default', forbidden)
    sdk.module.get_app = forbidden
    sdk.module.credentials.Certificate = forbidden
    sdk.module.credentials.ApplicationDefault = forbidden
    now = time.time()
    state = SimpleNamespace(sdk=sdk, forbidden=forbidden, metadata_calls=[], initializations=[], callback=None,
        audiences=[], claims=dict(iss='https://accounts.google.com', aud=managed.AUDIENCE, email=managed.SERVICE_ACCOUNT,
                    sub=values['FIREBASE_MANAGED_SERVICE_ACCOUNT_SUBJECT'], email_verified=True, iat=now-5, exp=now+300),
        responses={'project/project-id': 'struvocivil-918c9', 'project/numeric-project-id': managed.PROJECT_NUMBER,
                   'instance/region': 'projects/'+managed.PROJECT_NUMBER+'/regions/asia-south1',
                   'instance/service-accounts/default/email': managed.SERVICE_ACCOUNT}, header='Google')
    class Metadata:
        def __init__(self, binding): self.binding=binding
        def __call__(self, url, **kwargs):
            state.metadata_calls.append(url)
            relative = url.removeprefix(managed.METADATA).split('?')[0]
            value = state.responses.get(relative, 'synthetic-signed-google-token')
            if isinstance(value, Exception):raise value
            return SimpleNamespace(status=200, data=value.encode(), headers={'metadata-flavor': state.header})
    monkeypatch.setattr(managed, 'PinnedRequest', Metadata)
    def verify_google(token, request, **kwargs):
        assert kwargs['audience'].startswith(managed.AUDIENCE+'/') and kwargs['clock_skew_in_seconds']==0
        state.audiences.append(kwargs['audience'])
        if isinstance(state.claims, Exception): raise state.claims
        result=copy.deepcopy(state.claims)
        if result.get('aud')==managed.AUDIENCE:result['aud']=kwargs['audience']
        return result
    monkeypatch.setattr(id_token, 'verify_oauth2_token', verify_google)
    class Client:
        def __init__(self, app):
            import requests
            self.app=app
            self._token_verifier=SimpleNamespace(request=SimpleNamespace(session=requests.Session()))
            self._user_manager=SimpleNamespace(http_client=SimpleNamespace(session=requests.Session()))
        def verify_id_token(self, token, **kwargs):
            result=sdk.module.auth.verify_id_token(token, app=self.app, **kwargs)
            if state.callback:state.callback()
            return result
    sdk.module.auth.Client=Client
    initialize=sdk.module.initialize_app
    def initialize_managed(credential, options, name):
        from google.auth.compute_engine import Credentials
        assert isinstance(credential, Credentials)
        state.initializations.append((credential,options,name))
        return initialize(credential,options,name)
    sdk.module.initialize_app=initialize_managed
    return state


def test_managed_success_uses_sdk_revocation_and_remains_unqualified(runtime):
    state=firebase_auth.readiness()
    assert not state['ready'] and state['code']=='MANAGED_RUNTIME_NOT_QUALIFIED'
    assert runtime.metadata_calls==[]
    identity=firebase_auth.verify_identity('valid')
    assert identity.uid=='one' and identity.project_id=='struvocivil-918c9'
    assert runtime.initializations[0][1]=={'projectId':'struvocivil-918c9','httpTimeout':2}
    assert runtime.sdk.calls[-1][1]['check_revoked'] is True
    assert runtime.sdk.calls[-1][1]['clock_skew_seconds']==0
    runtime.forbidden.assert_not_called()
    with pytest.raises(StartupSecurityError,match='PRIVATE_GCS_NOT_QUALIFIED'):
        enforce_qualified_dependencies(settings)


@pytest.mark.parametrize('field,value', [
    ('FIREBASE_MANAGED_ENABLED',False),('FIREBASE_AUTH_ENABLED',False),('AUTH_REQUIRE_JWT',False),
    ('FIREBASE_PROJECT_ID','wrong-project'),('FIREBASE_MANAGED_SERVICE_ACCOUNT','developer@example.test'),
    ('FIREBASE_MANAGED_SERVICE_ACCOUNT_SUBJECT',''),('FIREBASE_MANAGED_SERVICE','other'),
    ('FIREBASE_AUTH_CREDENTIALS_FILE','DO_NOT_OPEN.json'),('ENVIRONMENT','development'),
])
def test_managed_optin_and_identity_policy_before_metadata(runtime,monkeypatch,field,value):
    monkeypatch.setattr(settings,field,value)
    with pytest.raises(HTTPException):firebase_auth.verify_identity('valid')
    assert runtime.metadata_calls==[] and runtime.initializations==[]


@pytest.mark.parametrize('name,value',[('K_SERVICE','wrong-service'),('K_CONFIGURATION','wrong-service'),('K_REVISION','')])
def test_runtime_markers_do_not_select_arbitrary_services(runtime,monkeypatch,name,value):
    monkeypatch.setenv(name,value)
    with pytest.raises(HTTPException):firebase_auth.verify_identity('valid')
    assert runtime.metadata_calls==[]


@pytest.mark.parametrize('name,value', [
    ('GOOGLE_APPLICATION_CREDENTIALS','DO_NOT_OPEN.json'),('CLOUDSDK_CONFIG','DO_NOT_OPEN'),
    ('CLOUDSDK_AUTH_CREDENTIAL_FILE_OVERRIDE','DO_NOT_OPEN'),('GCE_METADATA_HOST','evil.example.test'),
    ('GCE_METADATA_ROOT','http://evil.example.test'),('GCE_METADATA_IP','127.0.0.1'),
    ('FIREBASE_AUTH_EMULATOR_HOST','127.0.0.1:9099'),('HTTP_PROXY','http://evil.example.test'),
    ('https_proxy','http://evil.example.test'),('ALL_PROXY','http://evil.example.test'),
    ('NO_PROXY','*'),('GOOGLE_CLOUD_PROJECT','wrong-project'),('GCLOUD_PROJECT','wrong-project'),
    ('GOOGLE_CLOUD_QUOTA_PROJECT','other'),('GOOGLE_API_CERTIFICATE_CONFIG','DO_NOT_OPEN'),
    ('REQUESTS_CA_BUNDLE','DO_NOT_OPEN'),('SSL_CERT_FILE','DO_NOT_OPEN'),('NETRC','DO_NOT_OPEN'),
    ('FIREBASE_CONFIG','{"projectId":"wrong"}'),
])
def test_overrides_rejected_without_discovery(runtime,monkeypatch,name,value):
    monkeypatch.setenv(name,value)
    with pytest.raises(HTTPException) as error:firebase_auth.verify_identity('valid')
    assert error.value.status_code==503 and 'DO_NOT_OPEN' not in error.value.detail
    assert runtime.metadata_calls==[] and runtime.initializations==[]


@pytest.mark.parametrize('path,value', [
    ('project/project-id','wrong-project'),('project/numeric-project-id','999'),
    ('instance/region','projects/811049052914/regions/us-central1'),
    ('instance/service-accounts/default/email','owner@example.test'),
    ('project/project-id',OSError('SYNTHETIC_PRIVATE_ERROR')),
])
def test_attached_metadata_mismatch_or_outage_denies(runtime,path,value):
    runtime.responses[path]=value
    with pytest.raises(HTTPException) as error:firebase_auth.verify_identity('valid')
    assert error.value.status_code==503 and 'SYNTHETIC_PRIVATE_ERROR' not in error.value.detail
    assert runtime.initializations==[]


def test_metadata_flavor_spoof_without_signed_proof_denied(runtime):
    runtime.header='NotGoogle'
    with pytest.raises(HTTPException):firebase_auth.verify_identity('valid')
    runtime.header='Google';runtime.claims=ValueError('Synthetic invalid signature')
    with pytest.raises(HTTPException):firebase_auth.verify_identity('valid')
    assert runtime.initializations==[]


@pytest.mark.parametrize('claims', [
    {'email':'owner@example.test'},{'sub':'999999999999999999999'},{'aud':'other-audience'},
    {'iss':'https://untrusted.invalid'},{'email_verified':False},{'exp':0},{'exp':float('nan')},
    {'iat':time.time()+300},{'exp':True},
])
def test_signed_metadata_claims_are_bound_to_approved_principal(runtime,claims):
    runtime.claims.update(claims)
    with pytest.raises(HTTPException):firebase_auth.verify_identity('valid')
    assert runtime.initializations==[]


@pytest.mark.parametrize('token', ['forged','expired','revoked','disabled','malformed'])
def test_sdk_token_rejections_no_fallback(runtime,token):
    with pytest.raises(HTTPException) as error:firebase_auth.verify_identity(token)
    assert error.value.status_code==401
    runtime.forbidden.assert_not_called()


def test_verifier_outage_and_unknown_issuer_fail_closed(runtime):
    with pytest.raises(HTTPException) as error:firebase_auth.verify_identity('outage')
    assert error.value.status_code==503
    runtime.sdk.values['bad']={**existing.claims(),'iss':'https://securetoken.google.com/other'}
    with pytest.raises(HTTPException) as error:firebase_auth.verify_identity('bad')
    assert error.value.status_code==401


def test_concurrent_initialization_and_cache_rechecks(runtime):
    with ThreadPoolExecutor(max_workers=6) as pool:
        assert list(pool.map(lambda _:firebase_auth.verify_identity('valid').uid,range(8)))==['one']*8
    assert len(runtime.initializations)==1 and len(runtime.sdk.calls)==8
    assert len(set(runtime.audiences))==8
    before=len(runtime.sdk.calls)
    runtime.responses['instance/service-accounts/default/email']='other@example.test'
    with pytest.raises(HTTPException):firebase_auth.verify_identity('valid')
    assert len(runtime.sdk.calls)==before


def test_copied_attestation_audience_cannot_be_replayed(runtime):
    firebase_auth.verify_identity('valid')
    runtime.claims['aud']=runtime.audiences[-1]
    with pytest.raises(HTTPException) as error:firebase_auth.verify_identity('valid')
    assert error.value.status_code==503 and len(runtime.sdk.calls)==1


def test_account_switching_does_not_cache_user_claims(runtime):
    assert firebase_auth.verify_identity('valid').uid=='one'
    assert firebase_auth.verify_identity('other').uid=='two'
    assert len(runtime.initializations)==1 and len(runtime.sdk.calls)==2


def test_configuration_switch_during_sdk_result_rejected(runtime,monkeypatch):
    runtime.callback=lambda:monkeypatch.setattr(settings,'FIREBASE_MANAGED_SERVICE_ACCOUNT_SUBJECT','999999999999999999999')
    with pytest.raises(HTTPException) as error:firebase_auth.verify_identity('valid')
    assert error.value.status_code==503


def test_global_firebase_application_collision_is_not_adopted(runtime):
    runtime.sdk.module.initialize_app=Mock(side_effect=ValueError('Existing app is not owned by this boundary'))
    with pytest.raises(HTTPException) as error:firebase_auth.verify_identity('valid')
    assert error.value.status_code==503
    runtime.forbidden.assert_not_called()


def test_reapproved_numeric_principal_uses_distinct_cache_and_old_credential_denies(runtime,monkeypatch):
    firebase_auth.verify_identity('valid')
    old=runtime.initializations[0][0]
    monkeypatch.setattr(settings,'FIREBASE_MANAGED_SERVICE_ACCOUNT_SUBJECT','999999999999999999999')
    runtime.claims['sub']='999999999999999999999'
    firebase_auth.verify_identity('valid')
    assert len(runtime.initializations)==2
    assert runtime.initializations[0][2]!=runtime.initializations[1][2]
    with pytest.raises(managed.ManagedIdentityError,match='MANAGED_BINDING_CHANGED'):
        old.refresh(Mock(side_effect=AssertionError('Old credential cannot refresh')))


@pytest.mark.parametrize('change', ['missing-client','version','wrong-project'])
def test_missing_or_incompatible_sdk_services_deny(runtime,change):
    if change=='missing-client': del runtime.sdk.module.auth.Client
    elif change=='version': runtime.sdk.module.__version__='unreviewed'
    else: runtime.sdk.module.initialize_app=lambda *a,**k:SimpleNamespace(project_id='wrong-project')
    with pytest.raises(HTTPException) as error:firebase_auth.verify_identity('valid')
    assert error.value.status_code==503


def test_development_certificate_cache_is_bound_to_parsed_principal(sdk,monkeypatch):
    monkeypatch.setattr(settings,'ENVIRONMENT','development')
    principal=['first@synthetic.iam.gserviceaccount.com']
    sdk.module.credentials.Certificate=lambda _:SimpleNamespace(project_id=existing.PROJECT,service_account_email=principal[0])
    firebase_auth.verify_identity('valid')
    first=sdk.calls[-1][1]['app']
    principal[0]='second@synthetic.iam.gserviceaccount.com'
    firebase_auth.verify_identity('valid')
    second=sdk.calls[-1][1]['app']
    assert first is not second
    firebase_auth.verify_identity('valid')
    assert sdk.calls[-1][1]['app'] is second


def test_real_installed_sdk_accepts_pinned_credential_and_session_controls(monkeypatch):
    import firebase_admin
    from firebase_admin import auth
    binding=managed.Binding('struvocivil-918c9',managed.SERVICE_ACCOUNT,'123456789012345678901',managed.SERVICE,managed.SERVICE+'-compat-001')
    forbidden=Mock(side_effect=AssertionError('No discovery/network/refresh'))
    monkeypatch.setattr(google.auth,'default',forbidden)
    credential=managed.create_credential(binding,forbidden,lambda:binding)
    app=firebase_admin.initialize_app(credential,{'projectId':binding.project,'httpTimeout':2},name='gate2q-synthetic-local-compat')
    client=None
    try:
        client=auth.Client(app)
        managed._harden_client(client)
        assert app.credential.get_credential() is credential
        assert client._token_verifier.request.session.trust_env is False
        assert client._user_manager.http_client.session.trust_env is False
        assert client._user_manager.http_client.session.get_adapter('https://').max_retries.total==0
        forbidden.assert_not_called()
    finally:
        if client:
            client._token_verifier.request.session.close()
            client._user_manager.http_client.session.close()
        firebase_admin.delete_app(app)  # In-memory SDK object disposal only.


def test_official_compute_refresh_uses_pinned_source_without_adc(monkeypatch):
    from google.auth import _agent_identity_utils
    binding=managed.Binding('struvocivil-918c9',managed.SERVICE_ACCOUNT,'123456789012345678901',managed.SERVICE,managed.SERVICE+'-compat-001')
    monkeypatch.setattr(managed,'attest',lambda *a:None)  # Test refresh only, not attestation qualification.
    monkeypatch.setattr(_agent_identity_utils,'get_agent_identity_certificate_and_bytes',lambda:(None,None))
    forbidden=Mock(side_effect=AssertionError('No generic ADC or default transport'))
    monkeypatch.setattr(google.auth,'default',forbidden)
    calls=[]
    def request(url,**kwargs):
        calls.append(url)
        data={'access_token':'synthetic-only','expires_in':300,'token_type':'Bearer'} if '/token?' in url else {'email':binding.email,'scopes':[managed.SCOPE]}
        return SimpleNamespace(status=200,data=json.dumps(data).encode(),headers={'content-type':'application/json','metadata-flavor':'Google'})
    credential=managed.create_credential(binding,request,lambda:binding)
    credential.refresh(forbidden)
    assert credential.token=='synthetic-only' and credential.service_account_email==binding.email
    assert len(calls)==2 and all('/computeMetadata/v1/instance/service-accounts/' in url for url in calls)
    forbidden.assert_not_called()


@pytest.mark.parametrize('url', [
    'http://evil.invalid/computeMetadata/v1/project/project-id',
    'http://127.0.0.1/computeMetadata/v1/project/project-id',
    'http://169.254.169.254/computeMetadata/v1/../secrets',
    'http://169.254.169.254/computeMetadata/v1/project/project-id?override=true',
    'https://evil.invalid/certs', 'https://www.googleapis.com/oauth2/v1/certs?redirect=evil',
])
def test_transport_allowlist_before_connection(monkeypatch,url):
    binding=managed.Binding('struvocivil-918c9',managed.SERVICE_ACCOUNT,'123456789012345678901',managed.SERVICE,managed.SERVICE+'-compat-001')
    forbidden=Mock(side_effect=AssertionError('No connection for untrusted target'))
    monkeypatch.setattr(managed.http.client,'HTTPConnection',forbidden)
    monkeypatch.setattr(managed.http.client,'HTTPSConnection',forbidden)
    with pytest.raises(managed.ManagedIdentityError):RealPinnedRequest(binding)(url)
    forbidden.assert_not_called()


@pytest.mark.parametrize('status,flavor,data',[(302,'Google',b'redirect'),(200,'evil',b'fake'),(200,'Google',b'x'*16385)])
def test_transport_denies_redirects_bad_flavor_and_unbounded_data(monkeypatch,status,flavor,data):
    binding=managed.Binding('struvocivil-918c9',managed.SERVICE_ACCOUNT,'123456789012345678901',managed.SERVICE,managed.SERVICE+'-compat-001')
    response=Mock(status=status);response.read.return_value=data
    response.getheaders.return_value=[('Metadata-Flavor',flavor),('Content-Type','text/plain')]
    connection=Mock();connection.getresponse.return_value=response
    factory=Mock(return_value=connection);monkeypatch.setattr(managed.http.client,'HTTPConnection',factory)
    with pytest.raises(managed.ManagedIdentityError):RealPinnedRequest(binding)(managed.METADATA+'project/project-id',headers={'Host':'evil','Authorization':'DO_NOT_FORWARD'})
    factory.assert_called_once_with('169.254.169.254',timeout=2)
    assert connection.request.call_args.kwargs['headers']=={'Metadata-Flavor':'Google'}
    connection.close.assert_called_once()


@pytest.fixture
def managed_client(secured,db_session,runtime):
    from app.services.identity_links import identity_metadata
    from app.api.routes import site_assistant
    identity_metadata.create_all(db_session.bind)
    existing.link(db_session,'one',1);existing.link(db_session,'two',2)
    client,root=secured;client.app.include_router(site_assistant.router)
    return client,root,runtime


def test_managed_uid_linking_and_user_isolation(managed_client,db_session):
    from app.db.models import User,Project
    client,root,runtime=managed_client
    before=db_session.query(User).count()
    assert client.get('/api/auth/me',headers=existing.bearer()).json()['id']==1
    assert client.get('/api/auth/me',headers=existing.bearer('other')).json()['id']==2
    runtime.sdk.values['unknown']={**existing.claims('unknown'),'email':db_session.get(User,1).email,'user_id':1,'role':'admin'}
    assert client.get('/api/auth/me',headers=existing.bearer('unknown')).status_code==403
    for path in ['/api/projects/1','/api/assistant/history?project_id=1','/files/projects/1/proof.txt']:
        assert client.get(path,headers=existing.bearer('other')).status_code==404
    assert client.get('/api/auth/me',headers={'X-Mock-User-Id':'1'}).status_code==401
    assert client.post('/api/auth/token',json={'user_id':1}).status_code==403
    assert db_session.query(User).count()==before
    assert [(p.id,p.user_id) for p in db_session.query(Project).order_by(Project.id)]==[(1,1),(2,2)]
