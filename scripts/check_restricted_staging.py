"""Offline template review. No settings/app import, network, SDK or credentials."""
import json,runpy
from pathlib import Path
from types import SimpleNamespace
ROOT=Path(__file__).resolve().parents[1]
FILE=ROOT/'docs/release-phase-c/restricted-staging-prep/staging.template.json'
def review(packet):
    policy=runpy.run_path(str(ROOT/'backend/app/core/startup_security.py'))
    values=packet['configuration']
    errors=policy['configuration_errors'](SimpleNamespace(**values),set(values))
    try:policy['enforce_qualified_dependencies'](SimpleNamespace(**values))
    except policy['StartupSecurityError'] as e:dependency_block=str(e)
    else:dependency_block='UNEXPECTED: qualification guard did not reject'
    return {'status':'BLOCKED','activation_authorized':False,
        'template_inactive':packet.get('activation_authorized') is False and values['FIREBASE_AUTH_ENABLED'] is False,
        'placeholders_remaining':any('__' in str(v) for v in values.values()),
        'configuration_findings':errors,'dependency_block':dependency_block,
        'required_acceptance':packet['required_acceptance'],'cost_inputs':packet['cost_inputs']}
if __name__=='__main__':
    print(json.dumps(review(json.loads(FILE.read_text())),indent=2))
    # A successful template inspection is not permission to deploy. CI must
    # receive a failing readiness code while real-service qualification is blocked.
    raise SystemExit(2)
