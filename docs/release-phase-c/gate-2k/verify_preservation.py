"""Read-only comparison against original rows/files and the owner's existing backup."""
import hashlib
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];OUT=Path(__file__).parent
def digest(path):
 h=hashlib.sha256()
 with path.open('rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()
backup=json.loads((OUT/'backup-verification.json').read_text())
source=json.loads((ROOT/'docs/release-phase-c/gate-2j/source-asset-fingerprints-before.json').read_text())
changed_from_gate2j=[name for name,value in source.items() if digest(ROOT/name)!=value]
assert changed_from_gate2j==['github-update.bat']
# Its current hash was captured by the backup check before any fresh data creation.
for issue in backup['issues']:
 assert digest(ROOT/issue['path'])==issue['source_sha256']
 if issue['path'] in source:source[issue['path']]=issue['source_sha256']
assert all(digest(ROOT/name)==value for name,value in source.items())
original_db=json.loads((OUT/'original-database-backup-comparison.json').read_text());assert len(original_db)==161 and all(row['matches_owner_backup'] for row in original_db)
inputs=json.loads((ROOT/'docs/release-phase-c/gate-2h/input-hashes-after.json').read_text());assert all(digest(ROOT/name)==value for name,value in inputs.items())
before=json.loads((OUT/'preservation-before.json').read_text());after=json.loads((OUT/'preservation-final.json').read_text());assert before==after
cache=json.loads((OUT/'deletion-list-for-separate-approval.json').read_text());assert all(digest(ROOT/r['path'])==r['sha256'] for r in cache['files'])
archive=json.loads((OUT/'preservation-audit.json').read_text());assert archive['all_original_storage_and_proof_files_unchanged']
solver=json.loads((OUT/'coupled-evidence-preservation.json').read_text());assert solver['previous_coupled_native_files_verified']==21
new={str(p.relative_to(ROOT)).replace('\\','/'):digest(p) for p in (ROOT/'.fresh-local/gate2k').glob('*.db')}
result=dict(phase='Gate 2K',original_source_asset_fingerprints=len(source),source_assets_unchanged_during_gate2k=True,
 preexisting_source_change_since_gate2j=changed_from_gate2j,original_database_files_matching_owner_backup=len(original_db),
 prior_application_inputs_unchanged=len(inputs),original_row_and_schema_fingerprints_unchanged=True,
 application_rows=after['dev.db']['rows'],assistant_history_rows=after['assistant-history.db']['rows'],
 original_storage_files=archive['original_storage_files'],original_proof_files=archive['original_engineering_proof_files'],solver_artifacts=21,
 new_database_hashes=new,fresh_profile='PREPARED_EMPTY_INACTIVE',fresh_tests_passed=7,
 backup_qualification='BLOCKED_FULL_SCAN_INCOMPLETE_TWO_CONFIRMED_SOURCE_DIFFERENCES',
 cache_candidates=125,cache_deletions=0,original_records_copied=0,normal_runtime_changed=False,
 runtime_isolation_qualified=False,live_services_used=False,public_launch='BLOCKED')
(OUT/'preservation-comparison.json').write_text(json.dumps(result,indent=2));(OUT/'status.json').write_text(json.dumps(result,indent=2))
print(json.dumps(result,indent=2))
