import json,runpy,copy,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
module=runpy.run_path(str(ROOT/'scripts/check_budget_pilot.py'));review=module['review']
packet=json.loads(module['PROFILE'].read_text())
class BudgetPilot(unittest.TestCase):
 def test_template(self):self.assertEqual(review(packet)['offline_configuration_errors'],[])
 def test_fixed_owner_budget(self):
  p=copy.deepcopy(packet);p['monthly_budget_inr']=2000;self.assertIn('OWNER_BUDGET_CANNOT_BE_RAISED',review(p)['offline_configuration_errors'])
 def test_cost_and_no_false_ready(self):
  r=review(packet);self.assertEqual(r['status'],'BLOCKED');self.assertEqual([x['conditional_envelope_inr'] for x in r['cost_comparison']],[840.6,1122.5]);self.assertFalse(any(x['recurring_quote_verified'] for x in r['cost_comparison']))
 def test_activation(self):
  p=copy.deepcopy(packet);p['activation_authorized']=True;self.assertIn('UNREVIEWED_ACTIVATION',review(p)['offline_configuration_errors'])
 def test_public_listener(self):
  p=copy.deepcopy(packet);p['network']['public_listeners']=[5432];self.assertIn('PUBLIC_ORIGIN_FORBIDDEN',review(p)['offline_configuration_errors'])
 def test_no_memory_fallback(self):
  for key in ('storage','limiter'):
   p=copy.deepcopy(packet);p[key]['memory_fallback']=True;self.assertIn('DURABILITY_REQUIRED',review(p)['offline_configuration_errors'])
 def test_no_online_synthetic_identity(self):
  p=copy.deepcopy(packet);p['identity']['synthetic_accounts_allowed_online']=True;self.assertIn('IDENTITY_BOUNDARY',review(p)['offline_configuration_errors'])
 def test_encrypted_backup_required(self):
  p=copy.deepcopy(packet);p['backup']['encrypted_offsite']=False;self.assertIn('OFFSITE_RECOVERY_REQUIRED',review(p)['offline_configuration_errors'])
 def test_memory_limit(self):
  p=copy.deepcopy(packet);p['resources']['ram_plan_mib']['next_production']=2048;self.assertIn('RESOURCE_OVERCOMMIT',review(p)['offline_configuration_errors'])
 def test_no_development_bypass(self):
  p=copy.deepcopy(packet);p['environment']='development';self.assertIn('DEVELOPMENT_WORKAROUND_FORBIDDEN',review(p)['offline_configuration_errors'])
 def test_solver_paid_and_certification_disabled(self):
  for key in packet['safety']:
   p=copy.deepcopy(packet);p['safety'][key]=True;self.assertIn('UNAPPROVED_CAPABILITY',review(p)['offline_configuration_errors'])
if __name__=='__main__':unittest.main()
