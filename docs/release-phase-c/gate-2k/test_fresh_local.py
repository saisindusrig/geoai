"""Read-only checks of the new local schema and intentionally blocked admission."""
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import unittest
from contextlib import contextmanager
ROOT=Path(__file__).resolve().parents[3];OUT=Path(__file__).parent
PROFILE=json.loads((OUT/'fresh-local.profile.review.json').read_text())
DATA=ROOT/'.fresh-local/gate2k'
@contextmanager
def readonly(path):
 db=sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)
 try:yield db
 finally:db.close()
class FreshLocalTests(unittest.TestCase):
 def test_namespace_in_place_not_a_project_copy(self):
  self.assertTrue(DATA.resolve().is_relative_to(ROOT.resolve()))
  self.assertFalse((DATA/'frontend').exists());self.assertFalse((DATA/'backend').exists())
  for path in DATA.rglob('*'):self.assertFalse(path.is_symlink() or path.is_junction())
 def test_all_application_tables_empty(self):
  with readonly(DATA/'application.db') as db:
   tables=[r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
   self.assertEqual(len(tables),62)
   self.assertTrue({'users','projects','model_revisions','engineering_analyses','audit_logs','usage_events','auth_identity_links'}<=set(tables))
   for table in tables:self.assertEqual(db.execute('SELECT count(*) FROM "'+table+'"').fetchone()[0],0)
   self.assertEqual(db.execute('PRAGMA integrity_check').fetchone()[0],'ok')
   self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(),[])
 def test_required_security_schema_retained(self):
  with readonly(DATA/'application.db') as db:
   self.assertGreater(db.execute("SELECT count(*) FROM sqlite_master WHERE type='trigger'").fetchone()[0],0)
   self.assertGreater(db.execute("SELECT count(*) FROM sqlite_master WHERE type='index' AND tbl_name='auth_identity_links'").fetchone()[0],0)
   self.assertTrue(db.execute('PRAGMA foreign_key_list(projects)').fetchall())
 def test_history_accounting_and_storage_empty(self):
  with readonly(DATA/'assistant-history.db') as db:self.assertEqual(db.execute('SELECT count(*) FROM tasks').fetchone()[0],0)
  self.assertEqual([p for p in (DATA/'private-files').rglob('*') if p.is_file()],[])
 def test_profile_inactive_and_no_fallback_or_seeding(self):
  for key in ('firebase_auth_enabled','backend_adc_changed','legacy_authentication_allowed','database_fallback_allowed','automatic_seeding_allowed','nebius_inference_enabled'):self.assertFalse(PROFILE[key])
  self.assertTrue(PROFILE['auth_require_jwt']);self.assertEqual(PROFILE['startup_admission'],'BLOCKED');self.assertIsNone(PROFILE['startup_entry_point'])
 def test_startup_rejects_before_application_import(self):
  before={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in DATA.glob('*.db')}
  result=subprocess.run([sys.executable,str(OUT/'prepare_fresh_local.py'),'--check-startup'],env={'SYSTEMROOT':r'C:\Windows','PATH':r'C:\Windows\System32'},capture_output=True,text=True,timeout=15)
  self.assertNotEqual(result.returncode,0);self.assertIn('startup blocked',result.stderr)
  self.assertEqual(before,{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in DATA.glob('*.db')})
 def test_existing_namespace_cannot_be_reprovisioned(self):
  result=subprocess.run([sys.executable,str(OUT/'prepare_fresh_local.py')],env={'SYSTEMROOT':r'C:\Windows','PATH':r'C:\Windows\System32'},capture_output=True,text=True,timeout=15)
  self.assertNotEqual(result.returncode,0);self.assertIn('Refusing to overwrite',result.stderr)
if __name__=='__main__':unittest.main(verbosity=2)
