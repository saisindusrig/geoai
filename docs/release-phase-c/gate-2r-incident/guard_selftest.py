"""Narrow stdlib-only self-test. No app, settings, pytest or service imports.

Run from repository root using the existing Python -B. Does not open any actual
original database, even to prove rejection: path policy is invoked directly.
Actual denied database attempts use a disposable sibling synthetic sentinel.
"""
from pathlib import Path
import ast
import hashlib
import json
import os
import sqlite3
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / 'scripts'))
from offline_sqlite_guard import OfflineSQLiteGuard, IsolationViolation

OUTPUT = Path(__file__).parent
TEMP = Path(tempfile.mkdtemp(prefix='guard-only-', dir=OUTPUT)).resolve()
WORK = TEMP / 'allowed'
WORK.mkdir()
SENTINEL = TEMP / 'outside-synthetic.db'
# Only disposable synthetic data, before installing the stronger audit hook.
with sqlite3.connect(str(SENTINEL)) as connection:
    connection.execute('CREATE TABLE marker(value TEXT)')
    connection.execute("INSERT INTO marker VALUES ('unchanged synthetic sentinel')")
connection.close()
sentinel_before = hashlib.sha256(SENTINEL.read_bytes()).hexdigest()
guard = OfflineSQLiteGuard(WORK)

# Static preflight before any guarded SQLite call: no application imports,
# workspace is new/resolved, actual original path is outside it. Calling policy
# below does not call sqlite3.connect or open that database.
assert not (ROOT / 'backend/dev.db').resolve().is_relative_to(WORK)
assert not any(name in sys.modules for name in ('app.main', 'app.core.config', 'app.db.session'))
sys.addaudithook(guard.audit)


class GuardTests(unittest.TestCase):
    def test_01_original_paths_policy_only(self):
        for path in (ROOT / 'backend/dev.db', ROOT / '.fresh-local/gate2k/application.db'):
            with self.assertRaises(IsolationViolation):
                guard.audit('sqlite3.connect', (str(path),))  # Pure policy call only.

    def test_02_actual_outside_connect_rejected_before_open(self):
        with self.assertRaises(IsolationViolation):
            sqlite3.connect(str(SENTINEL))

    def test_03_relative_and_uri_paths(self):
        for path in ('../outside-synthetic.db', 'file:'+str(SENTINEL)+'?mode=rw',
                     str(WORK/'sub'/'..'/'ambiguous.db'), 'file::memory:?cache=shared'):
            with self.assertRaises(IsolationViolation):
                guard.audit('sqlite3.connect', (path,))

    def test_04_disposable_database_and_memory_work(self):
        for name in (':memory:', str(WORK / 'new.db')):
            connection = sqlite3.connect(name)
            try:
                connection.execute('CREATE TABLE example(value INTEGER)')
                connection.execute('INSERT INTO example VALUES (7)')
                connection.commit()
                self.assertEqual(connection.execute('SELECT value FROM example').fetchone(), (7,))
            finally:
                connection.close()

    def test_05_child_launch_network_policy_denied(self):
        for event,args in [('subprocess.Popen',('python',)),('os.system',('unused',)),
                           ('os.exec',('unused',)),('socket.connect',(None,('127.0.0.1',8001)))]:
            with self.assertRaises(IsolationViolation):guard.audit(event,args)
        # No child, service socket, shell or worker is actually launched.

    def test_06_existing_harness_sqlite_guard_extracted_without_execution(self):
        source = ast.parse((ROOT/'scripts/run_gate2p_checks.py').read_text())
        node = next(n for n in source.body if isinstance(n,ast.FunctionDef) and n.name=='audit')
        # Execute ONLY the existing guard function definition. Never import/run
        # the harness, pytest or the broad suite. No app/settings loading.
        namespace=dict(os=os,Path=Path,WORK=WORK,inside=lambda path,parent:path==parent or path.is_relative_to(parent))
        exec(compile(ast.Module(body=[node],type_ignores=[]),'<existing-audit-definition>','exec'),namespace)
        check=namespace['audit']
        with self.assertRaises(RuntimeError):check('sqlite3.connect',(str(SENTINEL),))
        check('sqlite3.connect',(':memory:',))
        check('sqlite3.connect',(str(WORK/'new.db'),))
        # Confirm current escape: child launch is not rejected by old guard.
        check('subprocess.Popen',('unused',))

    def test_07_symlink_and_hardlink_resolution_policy(self):
        # Pure synthetic resolution metadata; no actual link to any original.
        from unittest.mock import patch
        original_resolve=Path.resolve
        candidate=WORK/'link.db'
        def resolve(path,*args,**kwargs):
            return SENTINEL if path==candidate else original_resolve(path,*args,**kwargs)
        with patch.object(Path,'resolve',resolve):
            with self.assertRaises(IsolationViolation):guard.allowed_path(candidate)
        target=WORK/'new.db'
        original_stat=Path.stat
        def stat(path,*args,**kwargs):
            result=original_stat(path,*args,**kwargs)
            if path!=target:return result
            from types import SimpleNamespace
            return SimpleNamespace(st_mode=result.st_mode,st_nlink=2)
        with patch.object(Path,'stat',stat):
            with self.assertRaises(IsolationViolation):guard.allowed_path(target)


result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(GuardTests))
assert hashlib.sha256(SENTINEL.read_bytes()).hexdigest()==sentinel_before
print(json.dumps({'tests_run':result.testsRun,'success':result.wasSuccessful(),
                  'synthetic_sentinel_unchanged':True,'original_sqlite_connections':0,
                  'application_imports':False,'child_processes_launched':0,
                  'scope':'stdlib direct guard tests only; not full-suite or OS sandbox qualification'}))
raise SystemExit(0 if result.wasSuccessful() else 1)
