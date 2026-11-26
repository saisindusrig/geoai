"""Bounded offline inspection; writes only this preparation directory."""
import hashlib,json,re,tarfile,urllib.parse
from pathlib import Path
R=Path(__file__).resolve().parents[3];O=Path(__file__).parent;C=R/'docs/release-phase-c/batch-2-cleanup';A=R/'docs/release-phase-c/batch-2-admission'
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()
def write(n,x):(O/n).write_text(json.dumps(x,indent=2)+'\n',encoding='utf-8')
for base in [C,A]:
 for line in (base/'SHA256SUMS').read_text().splitlines():
  d,n=line.split('  ',1);assert sha(base/n)==d,n
m=json.loads((C/'transfer-manifest.json').read_text());listed={x['payload_path']:x for x in m['entries']};assert len(listed)==120
for x in listed.values():assert sha(Path(x['source_path']))==x['sha256']
with tarfile.open(C/'transfer-payload.tar','r|') as t:
 names=[]
 for member in t:
  assert member.isfile() and member.name not in names;names.append(member.name)
  h=hashlib.sha256();f=t.extractfile(member)
  for block in iter(lambda:f.read(1048576),b''):h.update(block)
  if member.name=='TRANSFER-SHA256SUMS':
   # TAR builder used UTF-8 LF; Windows text output uses CRLF. Logical
   # entries must be identical, but do not equate these two byte hashes.
   expected=hashlib.sha256((C/'TRANSFER-SHA256SUMS').read_text().encode()).hexdigest()
  else:expected=listed[member.name]['sha256'] if member.name in listed else sha(C/'transfer-manifest.json')
  assert h.hexdigest()==expected
assert set(names)-set(listed)=={'admission/transfer-manifest.json','TRANSFER-SHA256SUMS'} and len(names)==122
write('packet-reconciliation.json',dict(status='PASS_BYTES_ONLY',listed_files=120,manifest_self_entry=1,checksum_self_entry=1,tar_entries=122,
 payload_path=str(C/'transfer-payload.tar'),payload_bytes=(C/'transfer-payload.tar').stat().st_size,payload_sha256=sha(C/'transfer-payload.tar'),remote_availability='UNVERIFIED',source_unchanged=True,
 checksum_line_endings='Embedded TRANSFER-SHA256SUMS is LF; loose Windows counterpart is CRLF. Logical entries match; use extracted embedded file at destination.'))
# Build exact recursive package graph from archived indexes, not live sources.
native=json.loads((A/'native-reconciliation.json').read_text())['deb_records']
available={}
for x in native:available.setdefault(x['package'],x)
missing=json.loads((A/'missing-prerequisites.json').read_text())['missing_artifact_candidates']
wanted={x['Package']:x['Version'] for x in missing};wanted.update({k:v['version'] for k,v in available.items()})
archive=Path('C:/Users/ADMIN/Downloads/struvocivil-noble-amd64-offline.tar.gz')
nodes={};proof={};fingerprints={}
with tarfile.open(archive) as t:
 fingerprints=json.loads(t.extractfile('struvocivil-offline/evidence/key-fingerprints.json').read())
 proof={x['index']:x for x in json.loads(t.extractfile('struvocivil-offline/evidence/index-proof.json').read())}
 for member in t:
  if not member.isfile() or '/evidence/apt-lists/' not in member.name or not member.name.endswith('_Packages'):continue
  index=Path(member.name).name;h=hashlib.sha256();row={};last=None
  def flush():
   if row.get('Package') in wanted and row.get('Version')==wanted[row['Package']]:
    nodes.setdefault(row['Package'],dict(package=row['Package'],version=row['Version'],architecture=row.get('Architecture'),
     depends=row.get('Depends',''),pre_depends=row.get('Pre-Depends',''),filename=row.get('Filename'),sha256=row.get('SHA256'),bytes=row.get('Size'),index=index,
     signature_chain=proof.get(index),artifact='PRESENT_IN_VERIFIED_NATIVE_ARCHIVE' if row['Package'] in available else 'MISSING_NOT_DOWNLOADED'))
  for raw in t.extractfile(member):
   h.update(raw);line=raw.decode(errors='replace').rstrip('\r\n')
   if not line:flush();row={};last=None
   elif line[0].isspace() and last:row[last]+=' '+line.strip()
   elif ': ' in line:last,value=line.split(': ',1);row[last]=value
  flush()
  assert index in proof and h.hexdigest()==proof[index]['sha256']
todo=list(x['Package'] for x in missing);closure={};unresolved=[]
while todo:
 name=todo.pop()
 if name in closure:continue
 if name not in nodes:unresolved.append(name);continue
 node=dict(nodes[name]);edges=[]
 for expression in filter(None,re.split(r',\s*',node['pre_depends']+','+node['depends'])):
  choices=expression.split('|');selected=None
  for choice in choices:
   match=re.match(r'\s*([a-z0-9+.-]+)(?::[a-z0-9-]+)?',choice)
   if match and match[1] in nodes:selected=match[1];break
  edges.append(dict(requirement=expression,selected=selected,status='STATIC_CANDIDATE_NOT_DPKG_VERSION_ACCEPTANCE'))
  if selected:todo.append(selected)
  else:unresolved.append(expression)
 node['edges']=edges;closure[name]=node
write('acquisition-plan.json',dict(status='PLANNED_NOT_ACQUIRED',missing_roots=missing,recursive_candidate_closure=closure,unresolved_candidates=sorted(set(unresolved)),
 index_hash_chain_rechecked=True,signature_verification_this_task=False,archived_key_fingerprints=fingerprints,
 source='Archived noble/noble-updates/noble-security Ubuntu indexes. No network request. Expected package hashes are not verification of absent files.',
 version_semantics='Recursive dependencies and alternatives recorded. Genuine dpkg/APT version, predependency, provider and target installed-state solver acceptance remains mandatory; no Windows approximation is used to claim installability.'))
print(json.dumps(dict(packet='PASS',listed=120,tar=122,transitive_packages=len(closure),unresolved=sorted(set(unresolved)))))
