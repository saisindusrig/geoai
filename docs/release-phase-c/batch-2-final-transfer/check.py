"""Local final admission only: no network, application imports or installations."""
import hashlib,json,lzma,tarfile,zipfile
from pathlib import Path
R=Path(__file__).resolve().parents[3];O=Path(__file__).parent
A=R/'docs/release-phase-c/batch-2-acquisition/run-0547d5b051eb4c77bdf65f88917a46e6'
C=R/'docs/release-phase-c/batch-2-cleanup';B=R/'docs/release-phase-c/batch-1'
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()
def read(p):return json.loads(p.read_text())
def write(n,v):(O/n).write_text(json.dumps(v,indent=2)+'\n',encoding='utf-8')
preserved=[]
for base in [A,C]:
 for line in (base/'SHA256SUMS').read_text().splitlines():
  expected,n=line.split('  ',1);assert sha(base/n)==expected,n
 preserved.append(dict(path=str(base/'SHA256SUMS'),sha256=sha(base/'SHA256SUMS')))
acquired=read(A/'acquired-packages.json');repo=read(A/'repository-verification.json');supp=read(A/'supplemental-transfer-manifest.json')
assert repo['status']==acquired['status']=='PASS' and len(supp['entries'])==len(acquired['packages'])==5
assert len(list((A/'debs').glob('*.deb')))==5
corrected=[];corrections=[]
for p in acquired['packages']:
 path=Path(p['path']);assert path.is_file() and not path.is_symlink() and path.resolve()==path
 actual=sha(path);size=path.stat().st_size
 assert (actual,size)==(p['SHA256'],int(p['Size']))==(p['verified_sha256'],p['verified_size'])
 s=next(x for x in supp['entries'] if x['package']==p['Package']);assert (s['sha256'],s['bytes'],s['source_path'])==(actual,size,str(path))
 provenance=p['provenance'];release=next(x for x in repo['records'] if x['type']=='release' and x['suite']==provenance['suite'])
 assert release['signature']=='VALID' and release['freshness_result']=='PASS'
 assert sha(A/'metadata'/(release['suite']+'-InRelease'))==release['sha256']==provenance['inrelease_sha256']
 index=next(x for x in repo['records'] if x['type']=='index' and (x['suite'],x['component'])==(provenance['suite'],provenance['component']))
 compressed=(A/'metadata'/(index['suite']+'-'+index['component']+'-Packages.xz')).read_bytes()
 assert hashlib.sha256(compressed).hexdigest()==index['sha256']==provenance['compressed_index_sha256'] and len(compressed)==index['bytes']
 plain=lzma.decompress(compressed).decode();matches=[]
 for paragraph in plain.split('\n\n'):
  row={}
  for line in paragraph.splitlines():
   if ': ' in line and not line.startswith(' '):k,v=line.split(': ',1);row[k]=v
  if all(row.get(k)==p[k] for k in ['Package','Version','Architecture']):matches.append(row)
 assert len(matches)==1
 assert all(matches[0][k]==p[k] for k in ['SHA256','Size','Filename'])
 entry={**p,'artifact_present':True,'verification':'PRESENT; size/SHA256 recalculated against authenticated index and pinned plan; historical signature verification not rerun',
        'final_recheck_sha256':actual,'final_recheck_bytes':size}
 corrected.append(entry)
 corrections.append(dict(package=p['Package'],source=str(A/'acquired-packages.json'),old_artifact_present=p.get('artifact_present'),old_verification=p.get('verification'),
  correction='Copied pre-acquisition fields were stale. This separate overlay supersedes presence labels only; original acquisition evidence unchanged.',artifact_present=True,actual_sha256=actual,actual_bytes=size))
write('presence-corrections.json',dict(status='PASS_SEPARATE_CORRECTION',original_file_sha256=sha(A/'acquired-packages.json'),corrections=corrections))
write('acquired-packages.reconciled.json',dict(status='PASS_REHASHED',packages=corrected,original_preserved=True))
manifest=read(C/'transfer-manifest.json');listed={x['payload_path']:x for x in manifest['entries']};assert len(listed)==120
for x in listed.values():assert sha(Path(x['source_path']))==x['sha256']
embedded={}
archive_path=C/'transfer-payload.tar'
assert sha(archive_path)==read(C/'packet-verification.json')['payload_sha256']
with tarfile.open(archive_path,'r|') as tar:
 for m in tar:
  assert m.isfile() and m.name not in embedded and not Path(m.name).is_absolute() and '..' not in Path(m.name).parts
  f=tar.extractfile(m);h=hashlib.sha256()
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
  embedded[m.name]=h.hexdigest()
  if m.name in listed:assert h.hexdigest()==listed[m.name]['sha256']
  elif m.name=='admission/transfer-manifest.json':assert h.hexdigest()==sha(C/'transfer-manifest.json')
  elif m.name=='TRANSFER-SHA256SUMS':assert h.hexdigest()==hashlib.sha256((C/'TRANSFER-SHA256SUMS').read_text().encode()).hexdigest()
  else:raise AssertionError('Unexpected TAR member')
assert len(embedded)==122 and set(embedded)-set(listed)=={'TRANSFER-SHA256SUMS','admission/transfer-manifest.json'}
# Expanded staging measurement, not an estimate of installed Ubuntu usage.
wheel_unpacked=sum(sum(i.file_size for i in zipfile.ZipFile(p).infolist()) for p in (B/'wheelhouse').glob('*.whl'))
native_unpacked=[]
for name in ['struvocivil-noble-amd64-offline.tar.gz','struvocivil-apt-fix-final-20261028.tar.gz']:
 p=Path('C:/Users/ADMIN/Downloads')/name
 with tarfile.open(p) as tar:total=sum(m.size for m in tar if m.isfile())
 native_unpacked.append(dict(name=name,expanded_regular_file_bytes=total))
with tarfile.open(C/'bundle/struvocivil-linux-application-source.tar.gz') as tar:source_unpacked=sum(m.size for m in tar if m.isfile())
inputs=[(archive_path,'application/transfer-payload.tar')]+[(Path(x['path']),'native-additions/'+Path(x['path']).name) for x in corrected]
for n in ['report.md','acquired-packages.json','repository-verification.json','supplemental-transfer-manifest.json','SHA256SUMS','windows-permissions.json']:
 inputs.append((A/n,'acquisition-evidence/'+n))
for p in sorted((A/'metadata').iterdir()):
 if p.is_file():inputs.append((p,'acquisition-evidence/metadata/'+p.name))
for n in ['presence-corrections.json','acquired-packages.reconciled.json']:inputs.append((O/n,'final-admission/'+n))
entries=[dict(source_path=str(p),bytes=p.stat().st_size,sha256=sha(p),destination_relative=dest,
 proposed_ubuntu_path='/srv/struvocivil-qualification/incoming/'+dest,proposed_cloudshell_path='$HOME/struvocivil-final-admission/incoming/'+dest,
 proposed_work_path='/mnt/data/struvocivil-final-admission/incoming/'+dest,transfer_authorized=False) for p,dest in inputs]
assert len({e['destination_relative'] for e in entries})==len(entries)
write('transfer-plan.json',dict(status='TRANSFER_READY_NOT_TRANSFERRED',entries=entries,excluded=['gpg-home','private keys','contexts','live database files','customer records','dev.db'],
 dependency_installability='PENDING_UBUNTU_APT',linux_qualified=False))
(O/'DESTINATION-SHA256SUMS').write_text(''.join(e['sha256']+'  '+e['destination_relative']+'\n' for e in entries))
transfer_bytes=sum(e['bytes'] for e in entries)
nested_bytes=sum(x['bytes'] for x in listed.values()) # includes nested native archives/wheels/source
measured=transfer_bytes+nested_bytes+sum(x['expanded_regular_file_bytes'] for x in native_unpacked)+wheel_unpacked+source_unpacked
write('disk-capacity.json',dict(status='BLOCKED_GENUINELY_FREE_TARGET_SPACE_UNMEASURED',transfer_bytes=transfer_bytes,
 outer_and_extracted_and_expanded_staging_planning_bytes=measured,expanded_wheel_bytes=wheel_unpacked,expanded_source_bytes=source_unpacked,native_archive_expansion=native_unpacked,
 historical_disk_reference='40 decimal GB in budget-pilot/profile.json; not a verified Batch 2 disk allocation',
 proposed_allocation_bytes=40000000000,planning_caps=dict(os_native_and_all_other_usage_bytes=20*1024**3,scratch_reserve_bytes=8*1024**3),
 conditional_headroom_bytes=40000000000-measured-20*1024**3-8*1024**3,
 caveat='Archive file-size sums do not measure allocated blocks, apt unpack/configuration growth, filesystem reserves or target use. No post-install df measurement exists. Stop execution unless actual writable destination filesystem has >=8589934592 available bytes after preparation/install and before suites. Budget fixtures/evidence growth additionally.'))
write('verification.json',dict(status='TRANSFER_READY',artifact_checks='PASS',debs_present_and_rehashed=5,total_deb_bytes=sum(int(x['Size']) for x in corrected),
 original_archive_bytes=archive_path.stat().st_size,original_archive_sha256=sha(archive_path),manifest_file_entries=120,tar_entries=122,
 authenticated_index_records_reparsed=True,prior_signature_verification_preserved=True,signature_verification_rerun=False,presence_labels_corrected_separately=True,
 original_manifests_preserved=preserved,target_capacity='BLOCKED_UNMEASURED',linux_qualified=False,no_transfers_or_installs=True))
print(json.dumps(dict(status='TRANSFER_READY',debs=5,tar_entries=122,transfer_files=len(entries),transfer_bytes=transfer_bytes,staging_planning_bytes=measured,capacity='BLOCKED_UNMEASURED')))
