# User-assisted Cloud Shell browser upload — prepared, NOT executed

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

Required initial available budget: **2031413188 bytes** = 751,288,139 payload + 34937 controls + 743,219,200 extra partial/browser overhead allowance + 536,870,912 reserve. No archive extraction occurs. The later 8 GiB Ubuntu scratch requirement is separate and is not applied to Cloud Shell.

```bash
python3 - <<'PY'
import json, os, shutil, stat, subprocess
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
    conservative_available_bytes=budget_available,required_bytes=2031413188),indent=2))
assert budget_available>=2031413188, 'STOP: insufficient measured headroom'

PY
```

Save the printed preflight output in the owner record. These commands are provided, not executed here.

## 2. Create fresh private staging only after every gate passes

The exact root must not exist. Stop rather than reuse/delete/overwrite any previous root. Required tool: existing python3 >=3.11 (hashlib.file_digest); no installation authorized. Confirm with `python3 --version` before proceeding.

```bash
python3 - <<'PY'
import os,stat
from pathlib import Path
os.umask(0o077)
h=Path(os.environ['HOME']); assert h.resolve()==h
for p in (h,*h.parents):
    s=p.lstat(); assert stat.S_ISDIR(s.st_mode) and s.st_uid in (0,os.getuid()) and not s.st_mode&0o022
r=h/'struvocivil-final-admission'
r.mkdir(mode=0o700)  # fails if anything already exists; never reuse/overwrite
for name in ['control', 'incoming', '.partial/controls', '.partial/payload-01', '.partial/payload-02', '.partial/payload-03', '.partial/payload-04', '.partial/payload-05', '.partial/payload-06', '.partial/payload-07', '.partial/payload-08', '.partial/payload-09', '.partial/payload-10', '.partial/payload-11', '.partial/payload-12', '.partial/payload-13', '.partial/payload-14', '.partial/payload-15', '.partial/payload-16', '.partial/payload-17', '.partial/payload-18', '.partial/payload-19', '.partial/payload-20', '.partial/payload-21', '.partial/payload-22', '.partial/payload-23', '.partial/payload-24', '.partial/payload-25', '.partial/payload-26', 'incoming/acquisition-evidence', 'incoming/application', 'incoming/final-admission', 'incoming/native-additions', 'incoming/acquisition-evidence/metadata']:
    p=r/name
    p.mkdir(mode=0o700,parents=True,exist_ok=True)
    s=p.lstat(); assert p.resolve()==p and s.st_uid==os.getuid() and stat.S_IMODE(s.st_mode)==0o700
print('UI upload directory for controls:',r/'.partial/controls')

PY
```

## 3. Upload and independently authenticate the five controls

Use Cloud Shell Editor Explorer's **Upload Files** on the printed `.partial/controls` directory, or More > Upload with that exact absolute destination. Expand `$HOME` by copying the printed absolute path; UI text fields need not expand variables. If the UI cannot target this directory, stop. Do not upload into HOME and move unrelated files. Choose these original Windows files individually; no folders, recursion, renamed files or new archives:

- Source: `D:\layout project\docs\release-phase-c\batch-2-final-transfer\transfer-plan.json`
  Size: 21201; SHA-256: `dafe1b0728cbba6b38c11a308c840672c0b8aa5aba087d942a0952d8788ed4e6`
  Final: `$HOME/struvocivil-final-admission/control/transfer-plan.json`

- Source: `D:\layout project\docs\release-phase-c\batch-2-final-transfer\DESTINATION-SHA256SUMS`
  Size: 3156; SHA-256: `cc6e0b481bac7626ab6984124eb5a202227f671330e03dadf7e3f1e76b129b8b`
  Final: `$HOME/struvocivil-final-admission/control/DESTINATION-SHA256SUMS`

- Source: `D:\layout project\docs\release-phase-c\batch-2-final-transfer\verify-destination.py`
  Size: 2545; SHA-256: `986a5453bde69de07b62a26a02bf366a4a9756f7c18476767069eea6e4ff178b`
  Final: `$HOME/struvocivil-final-admission/control/verify-destination.py`

- Source: `D:\layout project\docs\release-phase-c\batch-2-final-transfer\report.md`
  Size: 7162; SHA-256: `ba7a564f32b1b11618f1c784f0020c4dacc87d0d34a5e1609fbefe412f3f47f1`
  Final: `$HOME/struvocivil-final-admission/control/report.md`

- Source: `D:\layout project\docs\release-phase-c\batch-2-final-transfer\SHA256SUMS`
  Size: 873; SHA-256: `6c2a7487b7a5d079f0bc8c99754d5abe3a62e6d20ef74bc96535ec8f91ba994c`
  Final: `$HOME/struvocivil-final-admission/control/SHA256SUMS`

Compare these locally pinned hashes via this local document, not a checksum obtained from the upload. After all five uploads finish, run this terminal snippet to reject extras and links, independently verify all five and finalize without overwrites. An upload interruption means stop and record partial paths; do not retry over an existing file.

```bash
python3 - <<'PY'
import hashlib,os,stat
from pathlib import Path
r=Path(os.environ['HOME'])/'struvocivil-final-admission'
t=r/'.partial/controls'; d=r/'control'
pins={'transfer-plan.json': (21201, 'dafe1b0728cbba6b38c11a308c840672c0b8aa5aba087d942a0952d8788ed4e6'), 'DESTINATION-SHA256SUMS': (3156, 'cc6e0b481bac7626ab6984124eb5a202227f671330e03dadf7e3f1e76b129b8b'), 'verify-destination.py': (2545, '986a5453bde69de07b62a26a02bf366a4a9756f7c18476767069eea6e4ff178b'), 'report.md': (7162, 'ba7a564f32b1b11618f1c784f0020c4dacc87d0d34a5e1609fbefe412f3f47f1'), 'SHA256SUMS': (873, '6c2a7487b7a5d079f0bc8c99754d5abe3a62e6d20ef74bc96535ec8f91ba994c')}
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
PY
```

## 4. Upload the 26 payloads individually

For each numbered item, use the listed original Windows source and the corresponding private `.partial/payload-NN` directory. Upload exactly one file using its original basename. Wait for completion. Then run the finalization snippet below with that item's integer index. This verifies size/hash against the independently pinned plan, sets mode 0600 and atomically links the final name only if absent. The exact verified temporary upload is then unlinked; no prior evidence is removed. A failure or interruption stops the operation; report final and partial paths, never automatically resume or clean old evidence.

Copy the following block for EACH item, changing only the integer after `-` (1 through 26):

```bash
python3 - 1 <<'PY'
import hashlib,json,os,stat,sys
from pathlib import Path
r=Path(os.environ['HOME'])/'struvocivil-final-admission'
n=int(sys.argv[1]); assert 1<=n<=26
p=r/'control/transfer-plan.json'
assert hashlib.sha256(p.read_bytes()).hexdigest()=='dafe1b0728cbba6b38c11a308c840672c0b8aa5aba087d942a0952d8788ed4e6'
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
PY
```

### Payload 01

- Windows source: `D:\layout project\docs\release-phase-c\batch-2-cleanup\transfer-payload.tar`
- UI upload directory: `$HOME/struvocivil-final-admission/.partial/payload-01`
- Final path: `$HOME/struvocivil-final-admission/incoming/application/transfer-payload.tar`
- Bytes: 743219200; SHA-256: `9d7f3aacf205b4e77b2a42160cac57415ac5afb1639b2fe167a9c9212ebef25c`
- Finalization argument: `1`

### Payload 02

- Windows source: `D:\layout project\docs\release-phase-c\batch-2-acquisition\run-0547d5b051eb4c77bdf65f88917a46e6\debs\libunwind8_1.6.2-3build1.1_amd64.deb`
- UI upload directory: `$HOME/struvocivil-final-admission/.partial/payload-02`
- Final path: `$HOME/struvocivil-final-admission/incoming/native-additions/libunwind8_1.6.2-3build1.1_amd64.deb`
- Bytes: 55254; SHA-256: `825cb8724bb6b3389587e30c03ab3381f56a2422cafe3b1945f37e055c65e942`
- Finalization argument: `2`

### Payload 03

- Windows source: `D:\layout project\docs\release-phase-c\batch-2-acquisition\run-0547d5b051eb4c77bdf65f88917a46e6\debs\python3-pip-whl_24.0+dfsg-1ubuntu1.3_all.deb`
- UI upload directory: `$HOME/struvocivil-final-admission/.partial/payload-03`
- Final path: `$HOME/struvocivil-final-admission/incoming/native-additions/python3-pip-whl_24.0+dfsg-1ubuntu1.3_all.deb`
- Bytes: 1706638; SHA-256: `4b7c50db8f261b208c1d9cde8db148c1f682cc516957b986ada5088cfcee1359`
- Finalization argument: `3`

### Payload 04

- Windows source: `D:\layout project\docs\release-phase-c\batch-2-acquisition\run-0547d5b051eb4c77bdf65f88917a46e6\debs\python3-setuptools-whl_68.1.2-2ubuntu1.2_all.deb`
- UI upload directory: `$HOME/struvocivil-final-admission/.partial/payload-04`
- Final path: `$HOME/struvocivil-final-admission/incoming/native-additions/python3-setuptools-whl_68.1.2-2ubuntu1.2_all.deb`
- Bytes: 716284; SHA-256: `edfa94cc1f6a33af99cfaf6ebfe35dbcd9c4bdd8555b90c0d8e78479faf5c8f0`
- Finalization argument: `4`

### Payload 05

- Windows source: `D:\layout project\docs\release-phase-c\batch-2-acquisition\run-0547d5b051eb4c77bdf65f88917a46e6\debs\python3.12-venv_3.12.3-1ubuntu0.17_amd64.deb`
- UI upload directory: `$HOME/struvocivil-final-admission/.partial/payload-05`
- Final path: `$HOME/struvocivil-final-admission/incoming/native-additions/python3.12-venv_3.12.3-1ubuntu0.17_amd64.deb`
- Bytes: 5684; SHA-256: `b8d4bfea3df63945b6a202bd0773caf7727dde86d2df91df6e88a8ccf7c18b7e`
- Finalization argument: `5`

### Payload 06

- Windows source: `D:\layout project\docs\release-phase-c\batch-2-acquisition\run-0547d5b051eb4c77bdf65f88917a46e6\debs\strace_6.8-0ubuntu2_amd64.deb`
- UI upload directory: `$HOME/struvocivil-final-admission/.partial/payload-06`
- Final path: `$HOME/struvocivil-final-admission/incoming/native-additions/strace_6.8-0ubuntu2_amd64.deb`
- Bytes: 584172; SHA-256: `d588810ae26b06fee6678dc81e5b54f6efcde8e718e4589adb4d11d254b9820b`
- Finalization argument: `6`

### Payload 07

- Windows source: `D:\layout project\docs\release-phase-c\batch-2-acquisition\run-0547d5b051eb4c77bdf65f88917a46e6\report.md`
- UI upload directory: `$HOME/struvocivil-final-admission/.partial/payload-07`
- Final path: `$HOME/struvocivil-final-admission/incoming/acquisition-evidence/report.md`
- Bytes: 3808; SHA-256: `2b3225aa501cc70c1ae2db046b7b0a60142a55bae93ea543b2947f120c54653d`
- Finalization argument: `7`

### Payload 08

- Windows source: `D:\layout project\docs\release-phase-c\batch-2-acquisition\run-0547d5b051eb4c77bdf65f88917a46e6\acquired-packages.json`
- UI upload directory: `$HOME/struvocivil-final-admission/.partial/payload-08`
- Final path: `$HOME/struvocivil-final-admission/incoming/acquisition-evidence/acquired-packages.json`
- Bytes: 11743; SHA-256: `61ebbc6cfab054a45f5ed6b8528fd9c003be65c76886b520e038d5a4b9f87a3c`
- Finalization argument: `8`

### Payload 09

- Windows source: `D:\layout project\docs\release-phase-c\batch-2-acquisition\run-0547d5b051eb4c77bdf65f88917a46e6\repository-verification.json`
- UI upload directory: `$HOME/struvocivil-final-admission/.partial/payload-09`
- Final path: `$HOME/struvocivil-final-admission/incoming/acquisition-evidence/repository-verification.json`
- Bytes: 12273; SHA-256: `2408a945984e62b0d19b210ee35c0aa0e00823634ceb244681bd9c6cc381aefe`
- Finalization argument: `9`

### Payload 10

- Windows source: `D:\layout project\docs\release-phase-c\batch-2-acquisition\run-0547d5b051eb4c77bdf65f88917a46e6\supplemental-transfer-manifest.json`
- UI upload directory: `$HOME/struvocivil-final-admission/.partial/payload-10`
- Final path: `$HOME/struvocivil-final-admission/incoming/acquisition-evidence/supplemental-transfer-manifest.json`
- Bytes: 3067; SHA-256: `8afdedd0f1af9132ac25a565cadf5cad7a7c2bc34aaa88e5fc1c07763a0b70e7`
- Finalization argument: `10`

### Payload 11

- Windows source: `D:\layout project\docs\release-phase-c\batch-2-acquisition\run-0547d5b051eb4c77bdf65f88917a46e6\SHA256SUMS`
- UI upload directory: `$HOME/struvocivil-final-admission/.partial/payload-11`
- Final path: `$HOME/struvocivil-final-admission/incoming/acquisition-evidence/SHA256SUMS`
- Bytes: 3036; SHA-256: `e3c1e180457b736a91a919a3570ba056355ad538a490fd4d565d15a275b87377`
- Finalization argument: `11`

### Payload 12

- Windows source: `D:\layout project\docs\release-phase-c\batch-2-acquisition\run-0547d5b051eb4c77bdf65f88917a46e6\windows-permissions.json`
- UI upload directory: `$HOME/struvocivil-final-admission/.partial/payload-12`
- Final path: `$HOME/struvocivil-final-admission/incoming/acquisition-evidence/windows-permissions.json`
- Bytes: 217; SHA-256: `b298e234d255781fe97398c00fa7f4efee46c1c212c73953496952a42cccc3a9`
- Finalization argument: `12`

### Payload 13

- Windows source: `D:\layout project\docs\release-phase-c\batch-2-acquisition\run-0547d5b051eb4c77bdf65f88917a46e6\metadata\790BC7277767219C42C86F933B4FE6ACC0B21F32.asc`
- UI upload directory: `$HOME/struvocivil-final-admission/.partial/payload-13`
- Final path: `$HOME/struvocivil-final-admission/incoming/acquisition-evidence/metadata/790BC7277767219C42C86F933B4FE6ACC0B21F32.asc`
- Bytes: 16804; SHA-256: `06de21b7db174f2987cd7c45d7573ed79b42ae25e605afece0b25cd80cce08ce`
- Finalization argument: `13`

### Payload 14

- Windows source: `D:\layout project\docs\release-phase-c\batch-2-acquisition\run-0547d5b051eb4c77bdf65f88917a46e6\metadata\790BC7277767219C42C86F933B4FE6ACC0B21F32.gpg`
- UI upload directory: `$HOME/struvocivil-final-admission/.partial/payload-14`
- Final path: `$HOME/struvocivil-final-admission/incoming/acquisition-evidence/metadata/790BC7277767219C42C86F933B4FE6ACC0B21F32.gpg`
- Bytes: 12317; SHA-256: `583df12fffea79dd64f99ebb6759778260d19d70e395d72e9a6be63edb94097f`
- Finalization argument: `14`

### Payload 15

- Windows source: `D:\layout project\docs\release-phase-c\batch-2-acquisition\run-0547d5b051eb4c77bdf65f88917a46e6\metadata\F6ECB3762474EDA9D21B7022871920D1991BC93C.asc`
- UI upload directory: `$HOME/struvocivil-final-admission/.partial/payload-15`
- Final path: `$HOME/struvocivil-final-admission/incoming/acquisition-evidence/metadata/F6ECB3762474EDA9D21B7022871920D1991BC93C.asc`
- Bytes: 4747; SHA-256: `85309b698b7bdac6f21de64aa1eaa998470bbd9c8c853ea274d0c27a95013210`
- Finalization argument: `15`

### Payload 16

- Windows source: `D:\layout project\docs\release-phase-c\batch-2-acquisition\run-0547d5b051eb4c77bdf65f88917a46e6\metadata\F6ECB3762474EDA9D21B7022871920D1991BC93C.gpg`
- UI upload directory: `$HOME/struvocivil-final-admission/.partial/payload-16`
- Final path: `$HOME/struvocivil-final-admission/incoming/acquisition-evidence/metadata/F6ECB3762474EDA9D21B7022871920D1991BC93C.gpg`
- Bytes: 3413; SHA-256: `aff7b0bd431039349cfd2b8e97e722f360f61dd02f1c2087f911d80c5bd57614`
- Finalization argument: `16`

### Payload 17

- Windows source: `D:\layout project\docs\release-phase-c\batch-2-acquisition\run-0547d5b051eb4c77bdf65f88917a46e6\metadata\noble-gpg-status.txt`
- UI upload directory: `$HOME/struvocivil-final-admission/.partial/payload-17`
- Final path: `$HOME/struvocivil-final-admission/incoming/acquisition-evidence/metadata/noble-gpg-status.txt`
- Bytes: 615; SHA-256: `efd800abc5a0a482a612537f41abf8adfa86de350444a724edf3513b4b78db99`
- Finalization argument: `17`

### Payload 18

- Windows source: `D:\layout project\docs\release-phase-c\batch-2-acquisition\run-0547d5b051eb4c77bdf65f88917a46e6\metadata\noble-InRelease`
- UI upload directory: `$HOME/struvocivil-final-admission/.partial/payload-18`
- Final path: `$HOME/struvocivil-final-admission/incoming/acquisition-evidence/metadata/noble-InRelease`
- Bytes: 255850; SHA-256: `cdb2f31d809f589719a53c6ad15f255b27569c4059542ada282aaa21b8e164b0`
- Finalization argument: `18`

### Payload 19

- Windows source: `D:\layout project\docs\release-phase-c\batch-2-acquisition\run-0547d5b051eb4c77bdf65f88917a46e6\metadata\noble-main-Packages.xz`
- UI upload directory: `$HOME/struvocivil-final-admission/.partial/payload-19`
- Final path: `$HOME/struvocivil-final-admission/incoming/acquisition-evidence/metadata/noble-main-Packages.xz`
- Bytes: 1401160; SHA-256: `2a6a199e1031a5c279cb346646d594993f35b1c03dd4a82aaa0323980dd92451`
- Finalization argument: `19`

### Payload 20

- Windows source: `D:\layout project\docs\release-phase-c\batch-2-acquisition\run-0547d5b051eb4c77bdf65f88917a46e6\metadata\noble-updates-gpg-status.txt`
- UI upload directory: `$HOME/struvocivil-final-admission/.partial/payload-20`
- Final path: `$HOME/struvocivil-final-admission/incoming/acquisition-evidence/metadata/noble-updates-gpg-status.txt`
- Bytes: 615; SHA-256: `884fcd6b027a6e99ea366705657a192bf18d43c25b803003a0da5d6156cc9b0d`
- Finalization argument: `20`

### Payload 21

- Windows source: `D:\layout project\docs\release-phase-c\batch-2-acquisition\run-0547d5b051eb4c77bdf65f88917a46e6\metadata\noble-updates-InRelease`
- UI upload directory: `$HOME/struvocivil-final-admission/.partial/payload-21`
- Final path: `$HOME/struvocivil-final-admission/incoming/acquisition-evidence/metadata/noble-updates-InRelease`
- Bytes: 126125; SHA-256: `dde65505d79602a02abdf88976ece41212ff81a388fec3d4efb3c47f48c20ee1`
- Finalization argument: `21`

### Payload 22

- Windows source: `D:\layout project\docs\release-phase-c\batch-2-acquisition\run-0547d5b051eb4c77bdf65f88917a46e6\metadata\noble-updates-main-Packages.xz`
- UI upload directory: `$HOME/struvocivil-final-admission/.partial/payload-22`
- Final path: `$HOME/struvocivil-final-admission/incoming/acquisition-evidence/metadata/noble-updates-main-Packages.xz`
- Bytes: 1406108; SHA-256: `a5fac3178157eb87f80cb488375b1c9d9821ee0fbc4de78deffcc516162467d8`
- Finalization argument: `22`

### Payload 23

- Windows source: `D:\layout project\docs\release-phase-c\batch-2-acquisition\run-0547d5b051eb4c77bdf65f88917a46e6\metadata\noble-updates-universe-Packages.xz`
- UI upload directory: `$HOME/struvocivil-final-admission/.partial/payload-23`
- Final path: `$HOME/struvocivil-final-admission/incoming/acquisition-evidence/metadata/noble-updates-universe-Packages.xz`
- Bytes: 1707204; SHA-256: `8850fc58d2fba2acbe92bfa0987eab8ff4fe3381cbc118c2fb466069ca596e28`
- Finalization argument: `23`

### Payload 24

- Windows source: `D:\layout project\docs\release-phase-c\batch-2-acquisition\run-0547d5b051eb4c77bdf65f88917a46e6\metadata\ubuntu-archive.gpg`
- UI upload directory: `$HOME/struvocivil-final-admission/.partial/payload-24`
- Final path: `$HOME/struvocivil-final-admission/incoming/acquisition-evidence/metadata/ubuntu-archive.gpg`
- Bytes: 15730; SHA-256: `2cab0fd55a237625b04ed90df9908fbfe729a30617f3c87d9e68d0cf3e75b359`
- Finalization argument: `24`

### Payload 25

- Windows source: `D:\layout project\docs\release-phase-c\batch-2-final-transfer\presence-corrections.json`
- UI upload directory: `$HOME/struvocivil-final-admission/.partial/payload-25`
- Final path: `$HOME/struvocivil-final-admission/incoming/final-admission/presence-corrections.json`
- Bytes: 3327; SHA-256: `d64b19d7deaea9c6a8b8ef3eadae6f42461627f5a68533056eb818fa22edd71c`
- Finalization argument: `25`

### Payload 26

- Windows source: `D:\layout project\docs\release-phase-c\batch-2-final-transfer\acquired-packages.reconciled.json`
- UI upload directory: `$HOME/struvocivil-final-admission/.partial/payload-26`
- Final path: `$HOME/struvocivil-final-admission/incoming/final-admission/acquired-packages.reconciled.json`
- Bytes: 12748; SHA-256: `88e6ef43c5bf472a01fda25cc735fba794f1ba77d897d9ccb207dd06937779a5`
- Finalization argument: `26`

## 5. Independent destination acceptance and final record

Re-run the control hash verification against the pinned five hashes, reading `control/` rather than the now-empty temporary directory (or compare `sha256sum "$HOME/struvocivil-final-admission/control/"*` output with section 3). Do not execute the delivered verifier until its hash still matches. Then run:

```bash
python3 "$HOME/struvocivil-final-admission/control/verify-destination.py"   --plan "$HOME/struvocivil-final-admission/control/transfer-plan.json"   --root "$HOME/struvocivil-final-admission/incoming"
(cd "$HOME/struvocivil-final-admission/incoming" &&   sha256sum --check --strict "$HOME/struvocivil-final-admission/control/DESTINATION-SHA256SUMS")
python3 - <<'PY'
import hashlib,json,os,stat
from pathlib import Path
r=Path(os.environ['HOME'])/'struvocivil-final-admission'
plan=r/'control/transfer-plan.json'
assert hashlib.sha256(plan.read_bytes()).hexdigest()=='dafe1b0728cbba6b38c11a308c840672c0b8aa5aba087d942a0952d8788ed4e6'
es=json.loads(plan.read_text())['entries']
expected={'incoming/'+e['destination_relative'] for e in es}|{'control/'+n for n in ['transfer-plan.json', 'DESTINATION-SHA256SUMS', 'verify-destination.py', 'report.md', 'SHA256SUMS']}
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
PY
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
