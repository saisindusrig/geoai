"""Reuse genuine role driver; redirect only its report path to preserve evidence."""
from pathlib import Path
path=Path(__file__).with_name('run_application_sql_roles.py')
source=path.read_text()
before="target=REPO/'docs/release-phase-c/application-qualification'"
assert source.count(before)==1
source=source.replace(before,"target=REPO/'docs/release-phase-c/batch-1/roles'")
exec(compile(source,str(path),'exec'),{'__file__':str(path),'__name__':'__main__'})
