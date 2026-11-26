"""Reuse real PostgreSQL application gate; preserve previous evidence paths."""
from pathlib import Path
path=Path(__file__).with_name('run_application_postgres_qualification.py')
source=path.read_text();before="OUT=REPO/'docs/release-phase-c/application-qualification'"
assert source.count(before)==1
out=path.parents[1]/'docs/release-phase-c/batch-1/application';out.mkdir(exist_ok=True)
source=source.replace(before,"OUT=REPO/'docs/release-phase-c/batch-1/application'")
exec(compile(source,str(path),'exec'),{'__file__':str(path),'__name__':'__main__'})
