"""Separate offline budget review, never imports or admits an application runtime."""
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
PROFILE=ROOT/'docs/release-phase-c/budget-pilot/profile.json'
def review(p):
 errors=[]
 if p['monthly_budget_inr']!=1000:errors.append('OWNER_BUDGET_CANNOT_BE_RAISED')
 if p['activation_authorized'] or p['runtime_implemented']:errors.append('UNREVIEWED_ACTIVATION')
 if p['environment']!='staging':errors.append('DEVELOPMENT_WORKAROUND_FORBIDDEN')
 r=p['resources']
 if r['ram_mib']<4096 or r['vcpus']<2 or r['disk_gb']<40:errors.append('RESOURCE_MINIMUM')
 if sum(r['ram_plan_mib'].values())>r['ram_mib'] or sum(r['disk_plan_gb'].values())>r['disk_gb'] or r['build_on_vps']:errors.append('RESOURCE_OVERCOMMIT')
 if p['network']['public_listeners'] or not p['network']['default_deny_ipv4_ipv6'] or p['network']['ingress']!='cloudflare_tunnel_access_only':errors.append('PUBLIC_ORIGIN_FORBIDDEN')
 if p['identity']['synthetic_accounts_allowed_online'] or p['identity']['public_registration'] or not p['identity']['cloudflare_is_only_outer_layer']:errors.append('IDENTITY_BOUNDARY')
 if p['storage']['memory_fallback'] or p['limiter']['memory_fallback'] or not p['limiter']['durable']:errors.append('DURABILITY_REQUIRED')
 if not p['backup']['encrypted_offsite'] or not p['backup']['key_separate_from_vps']:errors.append('OFFSITE_RECOVERY_REQUIRED')
 if any(p['safety'].values()):errors.append('UNAPPROVED_CAPABILITY')
 costs=[];common=sum(p['cost_comparison']['common_monthly_inr'].values())
 for c in p['cost_comparison']['candidates']:
  total=round(c['taxed_compute_inr']+common,2)
  if total!=c['total_envelope_inr']:errors.append('COST_ARITHMETIC')
  costs.append({'provider':c['provider'],'conditional_envelope_inr':total,'within_budget':total<=p['monthly_budget_inr'],'recurring_quote_verified':c['quote_verified']})
 return {'status':'BLOCKED','activation_authorized':False,'offline_configuration_errors':errors,'cost_comparison':costs,'blockers':p['runtime_blockers']}
if __name__=='__main__':
 print(json.dumps(review(json.loads(PROFILE.read_text())),indent=2));raise SystemExit(2)
