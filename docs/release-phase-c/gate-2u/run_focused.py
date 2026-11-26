"""Read this bootstrap before running: no pytest/conftest/app/DB/solver startup."""
import sys
sys.dont_write_bytecode = True
import importlib.util
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('offline_guard', ROOT/'scripts/offline_sqlite_guard.py')
guard_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard_module)
guard = guard_module.OfflineSQLiteGuard(HERE/'disposable')

def audit(event, args):
    if event == 'sqlite3.connect':
        raise RuntimeError('GATE2U_ALL_DATABASE_CONNECTIONS_FORBIDDEN')
    if event == 'open' and isinstance(args[0], (str, bytes)):
        name = str(args[0]).lower()
        if any(part in name for part in ('.db', '.sqlite', '.env')):
            raise RuntimeError('GATE2U_DATA_AND_ENV_FILES_FORBIDDEN')
    if event == 'import' and any(str(args[0]).startswith(p) for p in ('app.db','app.main','app.core','app.api','dotenv','opensees','openseespy','sqlite3','sqlalchemy','firebase_admin')):
        raise RuntimeError('GATE2U_APPLICATION_DB_SOLVER_IMPORT_FORBIDDEN')
    guard.audit(event, args)

sys.addaudithook(audit)
sys.path.insert(0, str(ROOT/'backend'))
sys.path.insert(0, str(HERE))
import test_is_flexure

# Neither the application startup nor the backend conftest is imported.
suite = unittest.defaultTestLoader.loadTestsFromModule(test_is_flexure)
result = unittest.TextTestRunner(verbosity=2).run(suite)
from app.services.design import foundation_system as s
sample = s.is_rectangular_flexure(test_is_flexure.section())
(HERE/'disposable/numerical-evidence.json').write_text(json.dumps(sample,indent=2),encoding='utf-8')
print('Isolation: all DB connects, database/env opens, network, child processes and application/solver imports denied.')
sys.exit(not result.wasSuccessful())
