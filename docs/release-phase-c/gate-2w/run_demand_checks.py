"""Pure synthetic test bootstrap: no app/database/solver imports or calls."""
import sys
sys.dont_write_bytecode=True
import importlib.util
import json
from pathlib import Path
import unittest
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
spec=importlib.util.spec_from_file_location('offline_guard',ROOT/'scripts/offline_sqlite_guard.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
guard=module.OfflineSQLiteGuard(HERE/'demand-disposable')
def audit(event,args):
    if event=='sqlite3.connect':raise RuntimeError('GATE2W_ALL_DB_CONNECTIONS_FORBIDDEN')
    if event=='open' and isinstance(args[0],(str,bytes)) and any(v in str(args[0]).lower() for v in ('.db','.sqlite','.env')):raise RuntimeError('GATE2W_DB_ENV_OPEN_FORBIDDEN')
    if event=='import' and any(str(args[0]).startswith(p) for p in ('app.db','app.main','app.core','app.api','dotenv','sqlite3','sqlalchemy','firebase_admin','opensees','openseespy')):raise RuntimeError('GATE2W_APP_DB_SOLVER_IMPORT_FORBIDDEN')
    guard.audit(event,args)
sys.addaudithook(audit)
sys.path[:0]=[str(ROOT/'backend'),str(HERE),str(HERE.parent/'gate-2v'),str(HERE.parent/'gate-2u')]
import test_demand_provenance as tests
import test_beam_flexure as v
import test_is_flexure as u
suite=unittest.TestSuite([unittest.defaultTestLoader.loadTestsFromModule(tests),unittest.defaultTestLoader.loadTestsFromModule(u)])
# Gate2V arithmetic only; old loose source fixtures are intentionally rejected now.
for name in unittest.defaultTestLoader.getTestCaseNames(v.BeamTests):
    if name!='test_exact_optional_saved_result_contract':suite.addTest(v.BeamTests(name))
r=unittest.TextTestRunner(verbosity=2).run(suite)
from app.services.design import beam_demand as p,beam_flexure as b
evidence=dict(manual=b.calculate(v.section()),independent=p.reference(tests.source(),'synthetic-beam','D',tests.doc()),combination=p.reference(tests.source(True),'synthetic-beam','UserCombo',tests.doc()))
(HERE/'demand-disposable/evidence.json').write_text(json.dumps(evidence,indent=2),encoding='utf-8')
print('No databases, normal startup, network, children, solver execution or application writes.')
sys.exit(not r.wasSuccessful())
