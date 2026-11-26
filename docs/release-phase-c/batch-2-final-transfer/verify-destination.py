"""Read-only destination verification. Never extracts, installs or executes payloads."""
import argparse,hashlib,json,tarfile
from pathlib import Path,PurePosixPath
def digest(path):
 h=hashlib.sha256()
 with path.open('rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()
p=argparse.ArgumentParser();p.add_argument('--plan',type=Path,required=True);p.add_argument('--root',type=Path);p.add_argument('--sources',action='store_true',help='Read original local source paths; no staging or copying');a=p.parse_args()
assert a.sources or a.root
root=a.root.resolve(strict=True) if a.root else None;plan=json.loads(a.plan.read_text())
for entry in plan['entries']:
 relative=PurePosixPath(entry['destination_relative'])
 assert not relative.is_absolute() and '..' not in relative.parts and '\\' not in str(relative)
 target=Path(entry['source_path']) if a.sources else root.joinpath(*relative.parts)
 assert target.is_file() and not target.is_symlink() and target.resolve()==target and (a.sources or target.is_relative_to(root))
 assert target.stat().st_size==entry['bytes'] and digest(target)==entry['sha256'],str(relative)
archive=Path(next(x['source_path'] for x in plan['entries'] if x['destination_relative']=='application/transfer-payload.tar')) if a.sources else root/'application/transfer-payload.tar'
with tarfile.open(archive) as tar:
 members=tar.getmembers();assert len(members)==122
 assert len({m.name for m in members})==122
 for m in members:
  name=PurePosixPath(m.name);assert m.isfile() and not name.is_absolute() and '..' not in name.parts
 checks=tar.extractfile('TRANSFER-SHA256SUMS').read().decode().splitlines()
 expected={}
 for line in checks:
  value,name=line.split('  ',1);assert name not in expected;expected[name]=value
 assert set(expected)=={m.name for m in members}-{'TRANSFER-SHA256SUMS'}
 for name,value in expected.items():
  f=tar.extractfile(name);h=hashlib.sha256()
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
  assert h.hexdigest()==value,name
 manifest=json.loads(tar.extractfile('admission/transfer-manifest.json').read())
 assert len(manifest['entries'])==120
 assert {x['payload_path'] for x in manifest['entries']}==set(expected)-{'admission/transfer-manifest.json'}
 for x in manifest['entries']:
  assert expected[x['payload_path']]==x['sha256'] and tar.getmember(x['payload_path']).size==x['bytes']
print('PASS: '+('local source' if a.sources else 'destination')+' artifact bytes and 122-entry archive; NOT Linux qualification or free-space acceptance')
