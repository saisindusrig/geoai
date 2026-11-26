"""Pure configuration regressions, no application import or database access."""
import json,runpy,unittest
from pathlib import Path
from types import SimpleNamespace
ROOT=Path(__file__).resolve().parents[1]
policy=runpy.run_path(str(ROOT/'backend/app/core/startup_security.py'))
packet=json.loads((ROOT/'docs/release-phase-c/restricted-staging-prep/staging.template.json').read_text())
class StagingPolicy(unittest.TestCase):
 def values(self,query):
  v=dict(packet['configuration']);v['DATABASE_URL']='postgresql+psycopg2://runtime:synthetic@sql.invalid/struvocivil_restricted_staging?'+query
  return v
 def rejected(self,query):
  v=self.values(query);return 'ISOLATED_POSTGRESQL_REQUIRED' in policy['configuration_errors'](SimpleNamespace(**v),set(v))
 def test_supported_tls_options(self):self.assertFalse(self.rejected('sslmode=verify-full&sslrootcert=/run/secrets/ca.pem&connect_timeout=5'))
 def test_target_and_identity_overrides(self):
  for key in ('host','hostaddr','port','dbname','user','password','service','options','sslcert','sslkey'):
   with self.subTest(key=key):self.assertTrue(self.rejected('sslmode=verify-full&'+key+'=synthetic'))
 def test_tls_downgrade_and_duplicate(self):
  for q in ('sslmode=require','sslmode=verify-full&sslmode=disable','sslmode=verify-full&sslrootcert=','sslmode=verify-full&connect_timeout=0'):
   with self.subTest(query=q):self.assertTrue(self.rejected(q))
 def test_protected_startup_remains_blocked(self):
  with self.assertRaises(policy['StartupSecurityError']):policy['enforce_qualified_dependencies'](SimpleNamespace(**packet['configuration']))
 def test_template_cannot_enable_services(self):
  self.assertIs(packet['activation_authorized'],False)
  for k in ('FIREBASE_AUTH_ENABLED','FIREBASE_MANAGED_ENABLED','ASSISTANT_INFERENCE_APPROVED','ENGINEERING_AI_BUDGET_APPROVED'):self.assertIs(packet['configuration'][k],False)
 def test_readiness_is_not_deployment_authority(self):
  review=runpy.run_path(str(ROOT/'scripts/check_restricted_staging.py'))['review'](packet)
  self.assertEqual(review['status'],'BLOCKED');self.assertIs(review['activation_authorized'],False)
  self.assertTrue(review['template_inactive']);self.assertTrue(review['placeholders_remaining'])
if __name__=='__main__':unittest.main()
