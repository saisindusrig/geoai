"""Pure source/policy tests; never imports application/session or opens SQL."""
import ast,copy,runpy,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

REPO=Path(__file__).resolve().parents[1]
policy=runpy.run_path(str(REPO/'backend/app/core/startup_security.py'))
root=REPO/'.local-development/synthetic_20261027a0000001'
url='postgresql+psycopg2://struvocivil_app_20261027a0000001:synthetic-only@127.0.0.1:5547/struvocivil_20261027a0000001'

class LocalContracts(unittest.TestCase):
 def test_exact_postgres_selector(self):
  select=policy['local_database_selector'];self.assertTrue(select(url,root))
  for changed in [url.replace('127.0.0.1','localhost'),url.replace(':5547',':5432'),url.replace('/struvocivil_','/other_'),url+'?host=other',url+'#other',url.replace('struvocivil_app_','owner_'),url.replace('synthetic-only@','@')]:
   with self.subTest(changed=changed):self.assertFalse(select(changed,root))
 def test_migration_role_is_separate(self):
  migrate=url.replace('struvocivil_app_','struvocivil_migrate_')
  self.assertTrue(policy['local_database_selector'](migrate,root,True))
  self.assertFalse(policy['local_database_selector'](migrate,root))
  self.assertFalse(policy['local_database_selector'](url,root,True))
  self.assertFalse(policy['local_database_selector']('sqlite:///'+(root/'application.sqlite').as_posix(),root,True))
 def engine_scope(self):
  tree=ast.parse((REPO/'backend/app/db/session.py').read_text());fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='_resolve_engine')
  settings=SimpleNamespace(DATABASE_URL=url,LOCAL_SYNTHETIC_DATA_ROOT=str(root),LOCAL_POSTGRES_MIGRATION=False,ENVIRONMENT='development')
  create=Mock(side_effect=ConnectionError('SYNTHETIC backend unavailable'))
  scope=dict(settings=settings,enforce_startup=Mock(),is_secure_environment=lambda _:False,create_engine=create,text=lambda x:x)
  exec(compile(ast.Module(body=[fn],type_ignores=[]),'<engine source>','exec'),scope)
  return scope,settings,create
 def test_failed_postgres_never_selects_sqlite(self):
  scope,_,create=self.engine_scope()
  with self.assertRaisesRegex(RuntimeError,'No SQLite fallback'):scope['_resolve_engine']()
  create.assert_called_once();self.assertEqual(create.call_args.args[0],url)
 def test_migration_role_never_creates_runtime_engine(self):
  scope,settings,create=self.engine_scope();settings.LOCAL_POSTGRES_MIGRATION=True
  with self.assertRaisesRegex(RuntimeError,'Migration-role'):scope['_resolve_engine']()
  create.assert_not_called()
 def test_unknown_url_cannot_fall_back(self):
  scope,settings,create=self.engine_scope();settings.DATABASE_URL='mysql://not-admitted'
  with self.assertRaisesRegex(RuntimeError,'no fallback'):scope['_resolve_engine']()
  create.assert_not_called()
 def test_metadata_has_no_runtime_session_import(self):
  tree=ast.parse((REPO/'backend/app/db/models.py').read_text())
  self.assertFalse(any(isinstance(n,ast.ImportFrom) and n.module=='app.db.session' for n in ast.walk(tree)))
 def test_migrations_are_wrapped_in_transactions(self):
  tree=ast.parse((REPO/'backend/alembic/env.py').read_text())
  for name in ('run_migrations_offline','run_migrations_online'):
   fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name==name)
   self.assertTrue(any(isinstance(n,ast.With) and any(isinstance(x.context_expr,ast.Call) and getattr(x.context_expr.func,'attr',None)=='begin_transaction' for x in n.items) for n in ast.walk(fn)))
 def test_local_emulator_environment_is_exact(self):
  env=dict(ENVIRONMENT='development',LOCAL_SYNTHETIC_DATA_ROOT=str(root),LOCAL_FIREBASE_EMULATOR='true',FIREBASE_PROJECT_ID='demo-struvocivil-local',FIREBASE_AUTH_CREDENTIAL_MODE='emulator',FIREBASE_AUTH_EMULATOR_HOST='127.0.0.1:9099')
  filtered=policy['local_process_environment']({},env)
  self.assertNotIn('FIREBASE_AUTH_EMULATOR_HOST',filtered)
  self.assertIn('FIREBASE_AUTH_EMULATOR_HOST',env)
  for key,value in [('ENVIRONMENT','production'),('FIREBASE_PROJECT_ID','struvocivil-918c9'),('FIREBASE_AUTH_EMULATOR_HOST','example.invalid:9099'),('LOCAL_SYNTHETIC_DATA_ROOT',str(REPO/'backend')),('FIREBASE_AUTH_CREDENTIAL_MODE','adc')]:
   with self.subTest(key=key),self.assertRaises(policy['StartupSecurityError']):policy['local_process_environment']({},{**env,key:value})
 def test_emulator_override_remains_forbidden_without_opt_in(self):
  env=dict(FIREBASE_AUTH_EMULATOR_HOST='127.0.0.1:9099')
  with self.assertRaises(policy['StartupSecurityError']):policy['check_protected_process_environment'](policy['local_process_environment']({},env))
 def test_no_startup_schema_creation_in_local_postgres_branch(self):
  tree=ast.parse((REPO/'backend/app/db/init_db.py').read_text())
  fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='init_db')
  branch=next(n for n in ast.walk(fn.body[0]) if isinstance(n,ast.If) and isinstance(n.test,ast.Name) and n.test.id=='IS_POSTGRES')
  self.assertFalse(any(isinstance(n,ast.Call) and getattr(n.func,'attr',None) in {'create_all','add','commit'} for n in ast.walk(branch)))

if __name__=='__main__':unittest.main()
