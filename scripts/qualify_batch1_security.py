"""Existing offline security regression guard with separate evidence output."""
from pathlib import Path
import sys
root=Path(__file__).resolve().parents[1]
out=root/'docs/release-phase-c/batch-1/security';out.mkdir(exist_ok=True)
path=root/'scripts/run_gate2p_checks.py';source=path.read_text()
before="EVIDENCE = ROOT / 'docs/release-phase-c' / GATE"
assert source.count(before)==1
source=source.replace(before,"EVIDENCE = ROOT / 'docs/release-phase-c/batch-1/security'")
sys.argv=[str(path),'--gate2r']
exec(compile(source,str(path),'exec'),{'__file__':str(path),'__name__':'__main__'})
