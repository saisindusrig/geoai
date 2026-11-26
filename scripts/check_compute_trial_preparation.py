"""Offline preparation check; no application, settings, SDK, SQL or networking."""
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def review(p):
 errors=[]
 if p['activation_authorized'] or any(p['safety'].values()):errors.append('UNAPPROVED_ACTIVATION')
 if p['duration_hours']!=48:errors.append('TRIAL_SCOPE_CHANGED')
 r=p['resources']
 if r['ram_mib']!=4096 or sum(r['reservations_mib'].values())>4096 or sum(r['reservations_gib'].values())>r['disk_gib']:errors.append('RESOURCE_OVERCOMMIT')
 return {'status':'BLOCKED','offline_errors':errors,'activation_authorized':False,'unqualified':p['required_runtime_acceptance'],'linux_release_built':p['release']['linux_artifacts_built']}
if __name__=='__main__':
 p=json.loads((ROOT/'docs/release-phase-c/budget-pilot/compute-trial-preparation.json').read_text());print(json.dumps(review(p),indent=2));raise SystemExit(2)
