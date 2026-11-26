"""Offline source-only regression runner. No application startup or DB engines."""
import sys
sys.dont_write_bytecode = True
import importlib.util
from pathlib import Path
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
spec = importlib.util.spec_from_file_location('offline_guard', ROOT/'scripts/offline_sqlite_guard.py')
guard_module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard_module)
guard = guard_module.OfflineSQLiteGuard(HERE/'disposable')

def audit(event, args):
    if event == 'sqlite3.connect':
        raise RuntimeError('ALL_DATABASE_CONNECTIONS_FORBIDDEN')
    if event == 'import' and any(str(args[0]).startswith(p) for p in (
        'app.main', 'app.core', 'app.api', 'app.db', 'dotenv', 'firebase_admin',
        'opensees', 'psycopg', 'pg8000', 'asyncpg', 'pymysql')):
        raise RuntimeError('STARTUP_CREDENTIAL_SOLVER_DRIVER_IMPORT_FORBIDDEN')
    if event == 'open' and isinstance(args[0], (str, bytes)):
        raw = str(args[0]).replace('\\', '/').lower()
        if any(part.startswith('.env') for part in raw.split('/')) or any(
            suffix in raw for suffix in ('.db', '.sqlite', '.gdb', '.dwg', '.dxf', '.ifc')):
            raise RuntimeError('DATA_ENVIRONMENT_OPEN_FORBIDDEN')
        p = Path(args[0]).absolute()
        if p.is_relative_to(ROOT) and not p.is_relative_to(HERE/'disposable') and not p.is_relative_to(ROOT/'backend/.venv/Lib'):
            if p.suffix not in ('.py', '.pyc', '.pyd'):
                raise RuntimeError('PROJECT_NON_SOURCE_OPEN_FORBIDDEN')
    guard.audit(event, args)

sys.addaudithook(audit)
# SQLAlchemy probes platform.machine(), whose Windows stdlib implementation also
# asks for a hostname. Supply only this process's architecture; no socket exception.
import platform
platform.machine = lambda: 'AMD64' if sys.maxsize > 2**32 else 'x86'
sys.path[:0] = [str(ROOT/'backend'), str(HERE), str(HERE.parent/'gate-2w'),
                str(HERE.parent/'gate-2v'), str(HERE.parent/'gate-2u')]
import sqlalchemy as sa
# Even accidental SQLAlchemy engine construction is rejected before a DBAPI can
# load. Tests below use a fake inspector/connection and SQL metadata only.
def no_engine(*args, **kwargs):
    raise RuntimeError('DATABASE_ENGINE_CREATION_FORBIDDEN')
sa.create_engine = no_engine
import sqlalchemy.engine.create
sqlalchemy.engine.create.create_engine = no_engine

import test_local_contracts
import test_boundaries
import test_demand_provenance
import test_beam_flexure
import test_is_flexure
suite = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromModule(m) for m in (
    test_local_contracts, test_boundaries, test_demand_provenance, test_is_flexure))
for name in unittest.defaultTestLoader.getTestCaseNames(test_beam_flexure.BeamTests):
    if name != 'test_exact_optional_saved_result_contract':
        suite.addTest(test_beam_flexure.BeamTests(name))
result = unittest.TextTestRunner(verbosity=2).run(suite)
if result.wasSuccessful():
    import json
    from app.services.design import beam_flexure as b, beam_demand as p
    import test_demand_provenance as demand
    fixture=b.review(test_beam_flexure.document(),test_beam_flexure.request(),90001)
    (HERE/'disposable/beam.json').write_text(json.dumps(fixture,indent=2),encoding='utf-8')
    (HERE/'disposable/demand.json').write_text(json.dumps(dict(manual=b.calculate(test_beam_flexure.section()),
        independent=p.reference(demand.source(),'synthetic-beam','D',demand.doc()),
        combination=p.reference(demand.source(True),'synthetic-beam','UserCombo',demand.doc())),indent=2),encoding='utf-8')
print('Source-only synthetic checks; no database engine, network, subprocess, solver or app startup.')
sys.exit(not result.wasSuccessful())
