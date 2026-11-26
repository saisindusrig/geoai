"""Read-only full-folder backup comparison. Never executes backup contents."""
import hashlib
import json
import os
from pathlib import Path
import time
ROOT=Path(__file__).resolve().parents[3]
BACKUP=Path(r'E:\backup\layout project')
OUT=Path(__file__).parent
assert BACKUP.is_dir() and not BACKUP.is_symlink() and not BACKUP.is_junction()
cache={};issues=[];counts=dict(files=0,bytes=0,directory_links=0,backup_files_read=0)
started=time.monotonic();last=started
def digest(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
 return h.hexdigest()
def publish(done=False):
 result=dict(backup=str(BACKUP),source=str(ROOT),complete=done,counts=counts,issues=issues,
  source_physical_files_hashed=len(cache),elapsed_seconds=round(time.monotonic()-started,2),
  new_gate2k_evidence_excluded=True,git_commands_executed=False,backup_writes=0)
 (OUT/('backup-verification.json' if done else 'backup-progress.json')).write_text(json.dumps(result,indent=2))
manifest=(OUT/'backup-comparison.jsonl').open('w',encoding='utf-8')
stack=[(ROOT,set())]
while stack:
 directory,ancestors=stack.pop()
 try:
  resolved=directory.resolve(strict=True)
  if not resolved.is_relative_to(ROOT):raise ValueError('source link outside original root')
  if resolved in ancestors:raise ValueError('directory link cycle')
  entries=list(os.scandir(directory))
 except Exception as e:
  issues.append(dict(path=str(directory.relative_to(ROOT)),reason=type(e).__name__,stage='source_directory'));continue
 for entry in entries:
  p=Path(entry.path)
  if p==OUT or OUT in p.parents:continue
  relative=p.relative_to(ROOT);q=BACKUP/relative
  try:
   target=p.resolve(strict=True)
   if not target.is_relative_to(ROOT):raise ValueError('source target outside root')
   if not q.exists():issues.append(dict(path=str(relative),reason='MISSING_IN_BACKUP'));continue
   if not q.resolve(strict=True).is_relative_to(BACKUP):issues.append(dict(path=str(relative),reason='BACKUP_LINK_NOT_SELF_CONTAINED'));continue
   if p.is_dir():
    if not q.is_dir():issues.append(dict(path=str(relative),reason='DIRECTORY_TYPE_MISMATCH'));continue
    if p.is_symlink() or p.is_junction():counts['directory_links']+=1
    stack.append((p,ancestors|{resolved}));continue
   if not p.is_file():continue
   if not q.is_file():issues.append(dict(path=str(relative),reason='FILE_TYPE_MISMATCH'));continue
   s=p.stat();b=q.stat();counts['files']+=1;counts['bytes']+=s.st_size
   key=(str(target),s.st_size,s.st_mtime_ns)
   if key not in cache:cache[key]=digest(p)
   backup_hash=digest(q);counts['backup_files_read']+=1
   same=s.st_size==b.st_size and cache[key]==backup_hash
   manifest.write(json.dumps(dict(path=str(relative).replace('\\','/'),bytes=s.st_size,sha256=cache[key],backup_sha256=backup_hash,match=same))+'\n')
   if not same:issues.append(dict(path=str(relative),reason='CONTENT_MISMATCH',source_bytes=s.st_size,backup_bytes=b.st_size))
  except Exception as e:issues.append(dict(path=str(relative),reason=type(e).__name__,stage='file_or_link'))
  if time.monotonic()-last>5:
   publish();last=time.monotonic()
manifest.close();publish(True)
print(json.dumps(dict(complete=True,issues=len(issues),counts=counts,elapsed_seconds=round(time.monotonic()-started,2)),indent=2))
raise SystemExit(bool(issues))
