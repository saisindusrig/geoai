"""No app startup, SQLite, dotenv, cloud or structural solver. Synthetic values only."""
import sys
sys.dont_write_bytecode=True
import importlib.util
import json
from pathlib import Path
import unittest

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
spec=importlib.util.spec_from_file_location('offline_guard',ROOT/'scripts/offline_sqlite_guard.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
guard=module.OfflineSQLiteGuard(HERE/'disposable')
def audit(event,args):
    if event=='sqlite3.connect':raise RuntimeError('GATE2V_ALL_DATABASE_CONNECTIONS_FORBIDDEN')
    if event=='open' and isinstance(args[0],(str,bytes)) and any(s in str(args[0]).lower() for s in ('.db','.sqlite','.env')):
        raise RuntimeError('GATE2V_DATABASE_OR_ENV_OPEN_FORBIDDEN')
    if event=='import' and any(str(args[0]).startswith(p) for p in ('app.db','app.main','app.api','app.core','dotenv','sqlite3','sqlalchemy','firebase_admin','opensees','openseespy')):
        raise RuntimeError('GATE2V_APP_DB_SOLVER_IMPORT_FORBIDDEN')
    guard.audit(event,args)
sys.addaudithook(audit)
sys.path[:0]=[str(ROOT/'backend'),str(HERE),str(HERE.parent/'gate-2u')]
import test_beam_flexure
import test_is_flexure
suite=unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromModule(m) for m in (test_beam_flexure,test_is_flexure)])
result=unittest.TextTestRunner(verbosity=2).run(suite)
from app.services.design import beam_flexure as b
r=b.review(test_beam_flexure.document(),test_beam_flexure.request(),90001)
(HERE/'disposable/numerical-evidence.json').write_text(json.dumps(r,indent=2),encoding='utf-8')
print('Gate2V isolation: no database connections/data opens, application startup, network, child processes or structural solvers.')
sys.exit(not result.wasSuccessful())
