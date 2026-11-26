"""Local-only evidence and manual procedure generation; never connects or uploads."""
import datetime
import hashlib
import json
from pathlib import Path, PurePosixPath
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
FINAL = ROOT.parent / 'batch-2-final-transfer'
PINS = {
    'transfer-plan.json': 'dafe1b0728cbba6b38c11a308c840672c0b8aa5aba087d942a0952d8788ed4e6',
    'DESTINATION-SHA256SUMS': 'cc6e0b481bac7626ab6984124eb5a202227f671330e03dadf7e3f1e76b129b8b',
    'verify-destination.py': '986a5453bde69de07b62a26a02bf366a4a9756f7c18476767069eea6e4ff178b',
    'report.md': 'ba7a564f32b1b11618f1c784f0020c4dacc87d0d34a5e1609fbefe412f3f47f1',
    'SHA256SUMS': '6c2a7487b7a5d079f0bc8c99754d5abe3a62e6d20ef74bc96535ec8f91ba994c',
}

def digest(p):
    h = hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda: f.read(1048576), b''):
            h.update(b)
    return h.hexdigest()

plan = json.loads((FINAL / 'transfer-plan.json').read_text())
entries = plan['entries']
assert len(entries) == 26 and sum(e['bytes'] for e in entries) == 751288139
assert len({e['source_path'] for e in entries}) == 26
assert len({e['destination_relative'] for e in entries}) == 26
for e in entries:
    rel = PurePosixPath(e['destination_relative'])
    assert not rel.is_absolute() and '..' not in rel.parts and '\\' not in str(rel)
    assert e['proposed_cloudshell_path'] == '$HOME/struvocivil-final-admission/incoming/' + str(rel)
    p = Path(e['source_path'])
    assert p.is_file() and not p.is_symlink() and p.resolve() == p
    assert p.stat().st_size == e['bytes'] and digest(p) == e['sha256']
controls = []
for name, pin in PINS.items():
    p = FINAL / name
    assert p.is_file() and not p.is_symlink() and digest(p) == pin
    controls.append(dict(source_path=str(p), bytes=p.stat().st_size, sha256=pin,
                         destination_relative='control/' + name))
for line in (FINAL / 'SHA256SUMS').read_text().splitlines():
    h, name = line.split('  ', 1)
    assert digest(FINAL / name) == h
assert (FINAL / 'DESTINATION-SHA256SUMS').read_text().splitlines() == [
    e['sha256'] + '  ' + e['destination_relative'] for e in entries]
checked = subprocess.run([sys.executable, str(FINAL / 'verify-destination.py'),
                          '--plan', str(FINAL / 'transfer-plan.json'), '--sources'],
                         check=True, capture_output=True, text=True)
control_bytes = sum(c['bytes'] for c in controls)
required = 751288139 + control_bytes + 743219200 + 512 * 1024 * 1024
now = datetime.datetime.now(datetime.timezone.utc).isoformat()
evidence = dict(timestamp_utc=now, decision='BLOCKED_CLI_UNAVAILABLE',
    source_access='PASS', source_count=26, source_bytes=751288139,
    payload=entries, controls=controls, control_bytes=control_bytes,
    final_manifest_records_verified=10, archive_verification=checked.stdout.strip(),
    cli_check='No gcloud/gcloud.cmd in PATH; absent from standard SDK, Scoop, Chocolatey and bounded alternate installation paths checked. No exhaustive whole-drive search.',
    authentication='NOT_CHECKED_CLI_UNAVAILABLE', remote_access='BLOCKED',
    project_identity='UNVERIFIED', capacity='UNMEASURED',
    proposed_cloudshell_root='$HOME/struvocivil-final-admission',
    transfer_count=0, transferred_bytes=0, destination_verified_count=0,
    uploaded_paths=[], remaining_remote_storage_bytes=None,
    manual_preflight_minimum_available_bytes=required,
    authorization='Current owner authorization supersedes historical transfer_authorized:false for these exact payload/control files only; original plan unchanged.',
    no_cloud_mutations=True, no_installs=True, no_application_execution=True)
(ROOT / 'verification.json').write_text(json.dumps(evidence, indent=2) + '\n', encoding='utf-8')

preflight = r'''import json, os, shutil, stat, subprocess
from pathlib import Path
h=Path(os.environ['HOME'])
assert h.is_absolute() and h.resolve()==h and h.is_dir()
for p in (h, *h.parents):
    s=p.lstat()
    assert stat.S_ISDIR(s.st_mode) and s.st_uid in (0,os.getuid())
    assert not s.st_mode & 0o022, ('untrusted ancestor', str(p))
r=h/'struvocivil-final-admission'
assert not os.path.lexists(r), 'STOP: staging root already exists; preserve and review it'
usage=subprocess.run(['du','-sx','--block-size=1',str(h)],check=True,capture_output=True,text=True)
allocated=int(usage.stdout.split()[0])
v=os.statvfs(h); filesystem_available=v.f_bavail*v.f_frsize
# Conservative decimal 5 GB cap. Every existing HOME file remains counted.
# Apply any lower actual quota headroom shown by quota -s before proceeding.
budget_available=min(filesystem_available,max(0,5_000_000_000-allocated))
print(json.dumps(dict(uid=os.getuid(),home=str(h),home_allocated_bytes=allocated,
    filesystem_available_bytes=filesystem_available,
    conservative_available_bytes=budget_available,required_bytes=REQUIRED),indent=2))
assert budget_available>=REQUIRED, 'STOP: insufficient measured headroom'
'''.replace('REQUIRED', str(required))

dirs = sorted({'control', '.partial/controls', 'incoming'} |
              {'incoming/' + str(PurePosixPath(e['destination_relative']).parent) for e in entries} |
              {'.partial/payload-%02d' % i for i in range(1, 27)}, key=lambda x: (x.count('/'), x))
setup = r'''import os,stat
from pathlib import Path
os.umask(0o077)
h=Path(os.environ['HOME']); assert h.resolve()==h
for p in (h,*h.parents):
    s=p.lstat(); assert stat.S_ISDIR(s.st_mode) and s.st_uid in (0,os.getuid()) and not s.st_mode&0o022
r=h/'struvocivil-final-admission'
r.mkdir(mode=0o700)  # fails if anything already exists; never reuse/overwrite
for name in DIRS:
    p=r/name
    p.mkdir(mode=0o700,parents=True,exist_ok=True)
    s=p.lstat(); assert p.resolve()==p and s.st_uid==os.getuid() and stat.S_IMODE(s.st_mode)==0o700
print('UI upload directory for controls:',r/'.partial/controls')
'''.replace('DIRS', repr(dirs))

control_check = r'''import hashlib,os,stat
from pathlib import Path
r=Path(os.environ['HOME'])/'struvocivil-final-admission'
t=r/'.partial/controls'; d=r/'control'
pins=PINS
assert {p.name for p in t.iterdir()}==set(pins), 'unexpected/missing controls'
for p in (r,t.parent,t,d):
    s=p.lstat(); assert p.resolve()==p and stat.S_ISDIR(s.st_mode) and s.st_uid==os.getuid() and stat.S_IMODE(s.st_mode)==0o700
assert not list(d.iterdir()), 'STOP: controls destination not empty'
for name,(size,sha) in pins.items():
    p=t/name; s=p.lstat()
    assert stat.S_ISREG(s.st_mode) and s.st_nlink==1 and s.st_uid==os.getuid()
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(fd,'rb') as f:
        assert os.fstat(f.fileno())==s
        assert s.st_size==size and hashlib.file_digest(f,'sha256').hexdigest()==sha
        os.fchmod(f.fileno(),0o600)
for name in pins:
    os.link(t/name,d/name,follow_symlinks=False) # atomic no-overwrite
    (t/name).unlink() # only this exact verified temporary upload
print('PASS: five controls independently pinned and finalized')
'''.replace('PINS', repr({Path(c['source_path']).name: (c['bytes'], c['sha256']) for c in controls}))

finalize = r'''import hashlib,json,os,stat,sys
from pathlib import Path
r=Path(os.environ['HOME'])/'struvocivil-final-admission'
n=int(sys.argv[1]); assert 1<=n<=26
p=r/'control/transfer-plan.json'
assert hashlib.sha256(p.read_bytes()).hexdigest()=='PLANPIN'
e=json.loads(p.read_text())['entries'][n-1]
t=r/('.partial/payload-%02d'%n); s=t/Path(e['source_path'].replace('\\','/')).name
d=r/'incoming'/e['destination_relative']
assert list(t.iterdir())==[s], 'unexpected/missing upload'
for ancestor in (t,t.parent,d.parent,*d.parent.parents):
    a=ancestor.lstat()
    assert stat.S_ISDIR(a.st_mode) and ancestor.resolve()==ancestor
    assert a.st_uid in (0,os.getuid()) and not a.st_mode&0o022
assert not os.path.lexists(d), 'STOP: final file already exists'
a=s.lstat(); assert stat.S_ISREG(a.st_mode) and a.st_uid==os.getuid() and a.st_nlink==1
fd=os.open(s,os.O_RDONLY|os.O_NOFOLLOW)
with os.fdopen(fd,'rb') as f:
    b=os.fstat(f.fileno()); assert (a.st_dev,a.st_ino)==(b.st_dev,b.st_ino)
    h=hashlib.file_digest(f,'sha256').hexdigest()
    assert b.st_size==e['bytes'] and h==e['sha256']
    os.fchmod(f.fileno(),0o600); os.fsync(f.fileno())
os.link(s,d,follow_symlinks=False) # cannot overwrite existing filename
s.unlink() # only this exact verified temporary upload; preserves prior evidence
print('VERIFIED',n,str(d),e['bytes'],h)
'''.replace('PLANPIN', PINS['transfer-plan.json'])

audit = r'''import hashlib,json,os,stat
from pathlib import Path
r=Path(os.environ['HOME'])/'struvocivil-final-admission'
plan=r/'control/transfer-plan.json'
assert hashlib.sha256(plan.read_bytes()).hexdigest()=='PLANPIN'
es=json.loads(plan.read_text())['entries']
expected={'incoming/'+e['destination_relative'] for e in es}|{'control/'+n for n in CONTROLS}
actual=set()
for base,dirs,files in os.walk(r,followlinks=False):
    p=Path(base); s=p.lstat()
    assert p.resolve()==p and stat.S_ISDIR(s.st_mode) and s.st_uid==os.getuid() and stat.S_IMODE(s.st_mode)==0o700
    for name in dirs:
        q=p/name; assert not q.is_symlink() and q.resolve()==q
    for name in files:
        q=p/name; s=q.lstat()
        assert stat.S_ISREG(s.st_mode) and s.st_nlink==1 and s.st_uid==os.getuid() and stat.S_IMODE(s.st_mode)==0o600
        actual.add(q.relative_to(r).as_posix())
assert actual==expected, ('missing',sorted(expected-actual),'extra',sorted(actual-expected))
v=os.statvfs(r)
print('PASS: exactly 26 payloads + five controls; no extra files/links')
for e in es: print(str(r/'incoming'/e['destination_relative']))
print('remaining_filesystem_available_bytes',v.f_bavail*v.f_frsize)
'''.replace('PLANPIN',PINS['transfer-plan.json']).replace('CONTROLS',repr(list(PINS)))

# These are syntax checks only. None of these Linux instructions is executed here.
for name,code in [('preflight',preflight),('setup',setup),('control_check',control_check),('finalize',finalize),('audit',audit)]:
    compile(code, name, 'exec')

parts = ['''# User-assisted Cloud Shell browser upload — prepared, NOT executed

Direct local CLI transfer is BLOCKED: gcloud was not found. Do not install it under this authorization. This procedure is for the owner in an already accessible, authenticated existing Cloud Shell browser session. No new intermediary, archive, VM or persistent home is permitted. Stop if no existing session is available, authentication is absent, or access asks to enable APIs/change IAM. Do not automate around disabled browser access.

Only the original 26 payloads and the five pinned controls below may be uploaded. This document, generator and verification.json are local records, NOT additions to that upload allowlist. Historical transfer_authorized:false fields are preserved; current owner authorization covers the named files only.

## 1. Read-only identity and storage gate

Visually verify the Google account is the owner's authorized account. Do not infer authorization from the project name alone. In the existing Cloud Shell terminal run:

```bash
gcloud auth list --filter=status:ACTIVE --format='value(account)'
gcloud config get-value project
gcloud projects describe struvocivil-918c9 --format='value(projectId,lifecycleState)'
id
df -B1 --output=source,size,used,avail,target "$HOME"
if command -v quota >/dev/null 2>&1; then quota -s; fi
```

Require exactly the authorized active account, selected project struvocivil-918c9 and ACTIVE project state. If any command fails or project differs, stop; no auth/config/API changes are included. Inspect quota output if present; any lower quota headroom governs. Never delete existing evidence to pass capacity.

Google documents 5 GB persistent HOME storage, shared across projects. The following conservative gate counts existing allocated HOME bytes (including archives), filesystem available bytes, and a 5,000,000,000-byte cap. It reads allocation metadata, not file contents. Stop if HOME allocation cannot be measured, HOME is not persistent, or actual quota uncertainty could invalidate the headroom. Keep all other HOME writes paused during upload.

Required initial available budget: **REQUIRED bytes** = 751,288,139 payload + CONTROLBYTES controls + 743,219,200 extra partial/browser overhead allowance + 536,870,912 reserve. No archive extraction occurs. The later 8 GiB Ubuntu scratch requirement is separate and is not applied to Cloud Shell.

```bash
python3 - <<'PY'
PREFLIGHT
PY
```

Save the printed preflight output in the owner record. These commands are provided, not executed here.

## 2. Create fresh private staging only after every gate passes

The exact root must not exist. Stop rather than reuse/delete/overwrite any previous root. Required tool: existing python3 >=3.11 (hashlib.file_digest); no installation authorized. Confirm with `python3 --version` before proceeding.

```bash
python3 - <<'PY'
SETUP
PY
```

## 3. Upload and independently authenticate the five controls

Use Cloud Shell Editor Explorer's **Upload Files** on the printed `.partial/controls` directory, or More > Upload with that exact absolute destination. Expand `$HOME` by copying the printed absolute path; UI text fields need not expand variables. If the UI cannot target this directory, stop. Do not upload into HOME and move unrelated files. Choose these original Windows files individually; no folders, recursion, renamed files or new archives:
'''.replace('REQUIRED',str(required)).replace('CONTROLBYTES',str(control_bytes)).replace('PREFLIGHT',preflight).replace('SETUP',setup)]
for c in controls:
    parts.append('\n- Source: `' + c['source_path'] + '`\n  Size: ' + str(c['bytes']) + '; SHA-256: `' + c['sha256'] + '`\n  Final: `$HOME/struvocivil-final-admission/' + c['destination_relative'] + '`\n')
parts.append('''
Compare these locally pinned hashes via this local document, not a checksum obtained from the upload. After all five uploads finish, run this terminal snippet to reject extras and links, independently verify all five and finalize without overwrites. An upload interruption means stop and record partial paths; do not retry over an existing file.

```bash
python3 - <<'PY'
''' + control_check + '''PY
```

## 4. Upload the 26 payloads individually

For each numbered item, use the listed original Windows source and the corresponding private `.partial/payload-NN` directory. Upload exactly one file using its original basename. Wait for completion. Then run the finalization snippet below with that item's integer index. This verifies size/hash against the independently pinned plan, sets mode 0600 and atomically links the final name only if absent. The exact verified temporary upload is then unlinked; no prior evidence is removed. A failure or interruption stops the operation; report final and partial paths, never automatically resume or clean old evidence.

Copy the following block for EACH item, changing only the integer after `-` (1 through 26):

```bash
python3 - 1 <<'PY'
''' + finalize + '''PY
```
''')
for i,e in enumerate(entries,1):
    parts.append(f"\n### Payload {i:02d}\n\n- Windows source: `{e['source_path']}`\n- UI upload directory: `$HOME/struvocivil-final-admission/.partial/payload-{i:02d}`\n- Final path: `{e['proposed_cloudshell_path']}`\n- Bytes: {e['bytes']}; SHA-256: `{e['sha256']}`\n- Finalization argument: `{i}`\n")
parts.append('''
## 5. Independent destination acceptance and final record

Re-run the control hash verification against the pinned five hashes, reading `control/` rather than the now-empty temporary directory (or compare `sha256sum "$HOME/struvocivil-final-admission/control/"*` output with section 3). Do not execute the delivered verifier until its hash still matches. Then run:

```bash
python3 "$HOME/struvocivil-final-admission/control/verify-destination.py" \
  --plan "$HOME/struvocivil-final-admission/control/transfer-plan.json" \
  --root "$HOME/struvocivil-final-admission/incoming"
(cd "$HOME/struvocivil-final-admission/incoming" && \
  sha256sum --check --strict "$HOME/struvocivil-final-admission/control/DESTINATION-SHA256SUMS")
python3 - <<'PY'
''' + audit + '''PY
df -B1 --output=source,size,used,avail,target "$HOME"
du -sx --block-size=1 "$HOME"
if command -v quota >/dev/null 2>&1; then quota -s; fi
```

The tree audit covers files, links, ownership and modes; empty temporary directories are allowed. Report measured remaining filesystem and quota/cap headroom separately. Require >=536,870,912 bytes effective reserve still available. If any mismatch, extra file/link, permission failure, quota error or interruption occurs, label BLOCKED and report exact verified/partial files. Leave existing evidence intact.

Only all 26 destination byte checks, all five independent control checks, exact tree audit and capacity checks justify TRANSFER VERIFIED. This does not establish Ubuntu installed-state compatibility, native Linux runtime acceptance, engineering certification or launch approval. Do not extract TARs, install DEBs/wheels, run suites or provision anything. Stop after the transfer record.

Official references reviewed 2026-10-28:

- [Manage files with Cloud Shell](https://docs.cloud.google.com/shell/docs/uploading-and-downloading-files)
- [gcloud cloud-shell scp](https://docs.cloud.google.com/sdk/gcloud/reference/cloud-shell/scp)
- [gcloud cloud-shell ssh](https://docs.cloud.google.com/sdk/gcloud/reference/cloud-shell/ssh) (can start an inactive session; not invoked here)
- [Cloud Shell quotas and HOME storage](https://docs.cloud.google.com/shell/docs/quotas-limits)
''')
(ROOT / 'browser-upload.md').write_text(''.join(parts),encoding='utf-8')
(ROOT / 'report.md').write_text(f'''# Batch 2 local transfer attempt — {now}

**PASS — Windows source access and artifact integrity. BLOCKED — direct transfer (CLI unavailable).**

Fresh verification passed for all **26 original files / 751,288,139 bytes**, exact source/destination mapping, all ten final SHA256SUMS records, and all five separately pinned control documents ({control_bytes} bytes). The original 743,219,200-byte TAR has 122 regular entries; all 121 embedded checksum records and 120 manifest payload entries passed the existing read-only verifier. No protected database or engineering data was opened.

`gcloud`/`gcloud.cmd` was not found in PATH. Bounded checks also found no executable in standard per-user/Program Files Cloud SDK locations, common Scoop/Chocolatey paths and specified alternate SDK roots. This is not an exhaustive whole-drive search. Authentication could not be queried through an installed CLI; no credential files were inspected. Google's documented cloud-shell scp mechanism therefore cannot run in this environment. No SDK installation, dependency retrieval or alternative transfer channel was attempted.

- Windows source verification: **PASS — 26/26**.
- Control-document integrity: **PASS — 5/5** against independently pinned local hashes.
- Cloud Shell authenticated access / project / permissions: **BLOCKED — not inspected**.
- Cloud Shell actual capacity / quota: **BLOCKED — unmeasured**. Nominal HOME storage is documented as 5 GB, not a measured free-space result.
- Transfer count: **0/26** payloads; **0/5** controls; **0 bytes** uploaded.
- Destination size/SHA-256 verification: **0/26**; controls **0/5**.
- Exact uploaded paths: **none**.
- Proposed destination only: `$HOME/struvocivil-final-admission/incoming/<destination_relative>`; controls in `$HOME/struvocivil-final-admission/control/`.
- Remaining remote storage: **UNKNOWN**.
- Remote extras, links, ownership and partial files: **NOT INSPECTED**; no remote connection was made by this attempt.

The previous Work source-access blocker is resolved by local Windows access. The new blocker is an unavailable local Cloud SDK executable. The historical transfer_authorized:false fields are unchanged: the current owner message authorizes precisely this allowlist plus five named controls. Nothing was uploaded; this packet is locally TRANSFER READY, not remotely admitted or LINUX QUALIFIED.

`verification.json` records exact source paths, sizes and hashes for all payload/control files. `browser-upload.md` supplies the requested user-assisted alternative with read-only identity/storage preflight, private fresh directories, independently pinned controls, 26 exact UI source/destination mappings, per-file no-overwrite verification, complete destination verification and exact-tree audit. These snippets were syntax-checked locally only; they were NOT executed on Linux or against Cloud Shell. No new file in this attempt directory is added to the approved upload allowlist.

Minimum conservative pre-upload headroom in the manual procedure is **{required:,} bytes**: payload + controls + one archive-sized partial/browser allowance + 512 MiB reserve. Actual HOME/filesystem/quota usage must pass before any upload, with no deletion of old evidence. At finish retain at least 512 MiB effective reserve. The later Ubuntu >=8 GiB free scratch gate remains separate and pending.

Manual action: the owner may use an already accessible authorized Cloud Shell browser session and the prepared procedure. Stop if it would require a new environment, auth/API/IAM changes, insufficient capacity, overwrite, unavailable Python or a failed security check. No further transfer authorization is needed for the exact existing scope, but expanded artifacts/channels or installing a local CLI need separate authorization.

No cloud resource changes, package installs/downloads, Cloud Shell/IAP transfers, application execution or production code changes occurred. Public launch, engineering certification and all genuine Ubuntu qualification gates remain blocked/pending. This attempt is stopped.

Sources: [official transfer mechanism](https://docs.cloud.google.com/sdk/gcloud/reference/cloud-shell/scp), [browser upload](https://docs.cloud.google.com/shell/docs/uploading-and-downloading-files), [HOME limits](https://docs.cloud.google.com/shell/docs/quotas-limits).
''',encoding='utf-8')
files=sorted(p for p in ROOT.iterdir() if p.is_file() and p.name!='SHA256SUMS')
(ROOT / 'SHA256SUMS').write_text(''.join(digest(p)+'  '+p.name+'\n' for p in files),encoding='utf-8')
print('PASS: local records written; Linux instruction syntax only checked; no remote actions')
print('payload_bytes',751288139,'control_bytes',control_bytes,'required_manual_headroom',required)
