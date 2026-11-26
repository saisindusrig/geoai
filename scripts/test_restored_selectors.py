"""Pure selector regression; no application/database import or protected reads."""
import runpy
from pathlib import Path
repo=Path(__file__).resolve().parents[1]
selector=runpy.run_path(str(repo/'backend/app/core/startup_security.py'))['local_database_selector']
normal=repo/'.local-development/synthetic_20261027b0000001'
restored=repo/'.local-development/synthetic_20261027b0000001_restore_20261027203523_749b47'
base='postgresql+psycopg2://struvocivil_app_20261027b0000001:synthetic@127.0.0.1:5547/'
cases=[(selector(base+'struvocivil_20261027b0000001',normal),True),
 (selector(base+'struvocivil_20261027b0000001_restore_20261027203523_749b47',restored),True),
 (selector(base+'struvocivil_20261027b0000001',restored),False),
 (selector('sqlite:///'+(restored/'application.sqlite').as_posix(),restored),False),
 (selector('sqlite:///'+(normal/'application.sqlite').as_posix(),normal),True),
 (selector(base+'struvocivil_20261027b0000001_restore_20261027203523_749b47?host=elsewhere',restored),False),
 (selector(base+'struvocivil_20261027b0000001_restore_20261027203523_749b47',restored,True),False)]
assert all(a==b for a,b in cases)
print('PASS: 7 pure selector assertions; default behavior preserved; restored fallback rejected')
