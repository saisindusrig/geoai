#!/bin/bash
# Candidate only. Native qualification has NOT been run. No package installation.
set -euo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C TMPDIR=/tmp
unset APT_CONFIG PYTHONOPTIMIZE PYTHONPATH
O=/srv/struvocivil-approved-04b-r2-1400
N=/srv/struvocivil-qualification-r2-1400/native-input/struvocivil-apt-fix-20261028
V=/srv/struvocivil-qualification-r2-1400/native-verify/struvocivil-apt-fix-20261028
T=/srv/struvocivil-apt-b2i-20261030-04b-r2-1400
E=/srv/struvocivil-evidence-b2i-20261030-04b-r2-1400-apt
test "$(id -u)" = 0
mkdir -m 0700 "$E" # exclusive; never reuse a partial evidence run
exec >"$E/probe.log" 2>&1
# Fail closed before any repository preparation, APT update or simulation.
# Capture diagnostic stdout/stderr and require a durable pass receipt.
python3 -I -B "$O/prep_unit_gate_v3.py" --evidence "$E" --host-netns "$O/host-netns" \
 >"$E/prep-isolation.log" 2>&1
python3 -I - "$O" <<'PYGUARD'
import hashlib,json,pathlib,sys,time
sys.path.insert(0,sys.argv[1])
import acl_bootstrap_v04b as b
import cutoff_v2 as c
o=pathlib.Path(sys.argv[1])
# Literal digest binds the proposed, owner-unapproved two-hour schedule.
s=c.load_schedule(o/'schedule.json','5b84e29723b47d7bb6f8540bf0decc83c3d337d2a287ff95bed5a07b33ca139f')
c.verify_cutoff(s,b.run)
b.require(c.epoch(s['work_stop'])-time.time()>=1860,'insufficient APT-unit runtime/stop budget')
r=json.loads(pathlib.Path('/srv/struvocivil-evidence-b2i-20261030-04b-r2-1400-bootstrap/bootstrap-ready.json').read_text())
b.require(r['status']=='BOOTSTRAP_NATIVE_FUNCTIONAL_READY','bootstrap functional acceptance absent')
b.require(r['schedule_sha256']=='5b84e29723b47d7bb6f8540bf0decc83c3d337d2a287ff95bed5a07b33ca139f','bootstrap schedule differs')
b.require(r['boot_id']==pathlib.Path('/proc/sys/kernel/random/boot_id').read_text().strip(),'bootstrap belongs to another boot')
b.require(r['packages_sha256']==hashlib.sha256(json.dumps(b.package_rows(b.snapshot()),sort_keys=True).encode()).hexdigest(),'packages changed after bootstrap')
PYGUARD
date --utc --iso-8601=seconds
id
cat /etc/os-release /proc/self/mountinfo
test "$(dpkg --print-architecture)" = amd64
grep -qx 'ID=ubuntu' /etc/os-release
grep -qx 'VERSION_ID="24.04"' /etc/os-release
for tool in python3 apt-get apt-config dpkg dpkg-deb dpkg-query gpgv setfacl getfacl namei findmnt ip; do
  command -v "$tool"
done
readlink /proc/self/ns/net >"$E/unit-netns"
test "$(cat "$E/unit-netns")" != "$(cat "$O/host-netns")"
ip -j link >"$E/interfaces.json"
python3 -I -c 'import json,sys; x=json.load(open(sys.argv[1])); sys.exit(0 if {i["ifname"] for i in x}=={"lo"} else 1)' "$E/interfaces.json"
namei -l "$N/prepare_repository.py" "$O/native_probe_v04b.sh" /srv
findmnt -T "$N"
python3 -I - "$N" <<'PY'
import os,pathlib,subprocess,sys,tempfile
n=pathlib.Path(sys.argv[1])
os.chdir(n)
subprocess.run([sys.executable,'-I','-c','pass'],cwd=n,check=True,timeout=10)
compile((n/'prepare_repository.py').read_text(),str(n/'prepare_repository.py'),'exec')
with tempfile.TemporaryDirectory(dir='/tmp') as td:
 p=pathlib.Path(td)/'probe'
 with p.open('xb') as f: f.write(b'probe');f.flush();os.fsync(f.fileno())
 subprocess.run(['/usr/bin/dpkg-deb','--show',str(n/'solver/cache/archives/adduser_3.137ubuntu1_all.deb')],
                env={'PATH':'/usr/bin:/bin','LC_ALL':'C','TMPDIR':td},check=True,timeout=30)
PY
dpkg-query -W '-f=${Package}\t${Architecture}\t${Version}\t${Status}\n' >"$E/packages.before.tsv"
sha256sum /var/lib/dpkg/status >"$E/status.before.sha256"
dpkg --get-selections >"$E/selections.before"
apt-mark showhold >"$E/holds.before"
dpkg --audit >"$E/audit.before"
test ! -s "$E/audit.before"
systemctl is-active chrony >"$E/chrony.before.active"
systemctl show chrony -p ActiveState -p SubState -p UnitFileState -p FragmentPath >"$E/chrony.before.unit"
find /etc/chrony -type f -exec sha256sum '{}' + | sort >"$E/chrony.before.sha256"
systemctl list-units --type=service --state=running --no-legend --plain >"$E/services.before"
python3 -I - "$E/packages.before.tsv" "$O" <<'PY'
import sys
sys.path.insert(0,sys.argv[2])
import acl_bootstrap_v04b as b
rows=b.inventory(open(sys.argv[1]).read())
b.require(b.classify(rows,'acl',b.VERSION)=='installed','approved ACL bootstrap required first')
b.require(any(k[0]=='chrony' and v[1]=='install ok installed' for k,v in rows.items()),'chrony missing')
b.require(not any(k[0]=='systemd-timesyncd' and v[1].split()[-1] not in ('not-installed','config-files') for k,v in rows.items()),'timesyncd present')
PY
# This distinct verification copy was checked against SHA256SUMS.final BEFORE
# the admitted historical patcher was applied. Never patch native-input.
(cd "$N" && sha256sum -c SHA256SUMS.final) >"$E/native-source-sha256.log" 2>&1
python3 -I - "$N" "$V" <<'PYSOURCE'
import hashlib,pathlib,stat,sys
n,v=map(pathlib.Path,sys.argv[1:])
manifest=(n/'SHA256SUMS.final').read_bytes()
if manifest != (v/'SHA256SUMS.final').read_bytes(): raise RuntimeError('copy manifests differ')
rows=manifest.decode().splitlines()
if len(rows)!=881: raise RuntimeError('native manifest count mismatch')
seen=set()
for line in rows:
 digest,rel=line.split('  ',1)
 parts=pathlib.PurePosixPath(rel).parts
 if not parts or '..' in parts or rel.startswith('/') or rel in seen: raise RuntimeError('unsafe/duplicate source path')
 seen.add(rel)
 a,b=n/rel,v/rel
 sa,sb=a.lstat(),b.lstat()
 if not stat.S_ISREG(sa.st_mode) or not stat.S_ISREG(sb.st_mode): raise RuntimeError('nonregular source/copy member')
 if (sa.st_dev,sa.st_ino)==(sb.st_dev,sb.st_ino): raise RuntimeError('source and verifier copies share inode')
 if rel!='struvocivil-offline/verify.py' and hashlib.sha256(b.read_bytes()).hexdigest()!=digest:
  raise RuntimeError('verification-copy member hash mismatch: '+rel)
if hashlib.sha256((n/'struvocivil-offline/verify.py').read_bytes()).hexdigest()!='5652ae9965fd483b98bcd96610016f7ae31a59ee08f343f3b17f0e82f70a27ef':
 raise RuntimeError('original verifier changed')
print('INDEPENDENT_NATIVE_COPIES_PASS',len(rows))
PYSOURCE
echo '363f5d0e031d2f92ef02dd4966254f2eb7dec4cf89a3ce57d3a0de9b3bd698a6  '"$V/struvocivil-offline/verify.py" | sha256sum -c -
python3 -I -B "$V/struvocivil-offline/verify.py" >"$E/signed-chain.log" 2>&1
for repetition in 1 2; do
 python3 -I -B "$O/repair_layout.py" --inventory "$O/apt-inputs.json" \
 --inventory-sha256 6a7daade208534d5193735be1b020d041b3d5b3bcef2aa26bd1ab89daeb37db7 \
 --source "$N" --apply >"$E/layout-$repetition.log" 2>&1
done
getfacl -cpn / /srv >"$E/ancestor-acls"
python3 -I - "$T" <<'PY'
import os,pathlib,pwd,subprocess,sys
a=pwd.getpwnam('_apt')
code='import os,sys,pathlib; print("uid",os.getuid(),"gid",os.getgid(),"groups",os.getgroups());\nif os.getuid()==0 or os.getgroups(): raise RuntimeError("unsafe sandbox credentials")\nprint(pathlib.Path(sys.argv[1],"install.conf").read_text())'
subprocess.run([sys.executable,'-I','-c',code,sys.argv[1]],user=a.pw_uid,group=a.pw_gid,
               extra_groups=[],check=True,timeout=15)
PY
getfacl -Rpn "$T" >"$E/tree-acls"
namei -l "$T/install.conf" "$T/solver/cache/archives/partial" >"$E/traversal"
sha256sum "$T/install.conf" "$T/sources.list" "$T/preferences" >"$E/generated.sha256"
APT_CONFIG="$T/install.conf" apt-config dump >"$E/apt-config.dump"
# Obtain actual fingerprints for each of the five staged repositories.
while read -r repo suite key; do
 gpgv --status-fd 1 --keyring "$T/struvocivil-offline/evidence/keys/$key.gpg" \
 "$T/repos/$repo/dists/$suite/InRelease" >"$E/gpgv-$key-$suite.log" 2>&1
done <<'REPOS'
apt.postgresql.org_pub_repos_apt noble-pgdg pgdg
archive.ubuntu.com_ubuntu noble ubuntu
archive.ubuntu.com_ubuntu noble-updates ubuntu
packages.redis.io_deb noble redis
security.ubuntu.com_ubuntu noble-security ubuntu
REPOS
set +e
APT_CONFIG="$T/install.conf" apt-get -o Debug::pkgAcquire::Worker=1 -o Debug::Acquire::gpgv=true \
 update --error-on=any >"$E/apt-update.log" 2>&1
rc=$?
printf '%s\n' "$rc" >"$E/apt-update.exit"
set -e
python3 -I -B "$O/gate_update.py" "$E/apt-update.log" "$E/apt-update.exit"
set +e
APT_CONFIG="$T/install.conf" apt-get --simulate --no-download --no-remove --no-install-recommends install \
 'redis-server=6:7.4.8-1rl1~noble1' 'redis-tools=6:7.4.8-1rl1~noble1' \
 'postgresql-17=17.11-1.pgdg24.04+2' 'postgresql-client-17=17.11-1.pgdg24.04+2' \
 'postgresql-17-postgis-3=3.6.4+dfsg-2.pgdg24.04+1' \
 'postgresql-17-postgis-3-scripts=3.6.4+dfsg-2.pgdg24.04+1' >"$E/simulation.log" 2>&1
rc=$?
printf '%s\n' "$rc" >"$E/simulation.exit"
set -e
python3 -I -B "$O/cache_closure_v04b.py" --log "$E/simulation.log" \
 --exit-file "$E/simulation.exit" --baseline "$E/packages.before.tsv" >"$E/cache-closure.json"
dpkg-query -W '-f=${Package}\t${Architecture}\t${Version}\t${Status}\n' >"$E/packages.after.tsv"
cmp "$E/packages.before.tsv" "$E/packages.after.tsv"
sha256sum -c "$E/status.before.sha256"
dpkg --audit >"$E/audit.after"
test ! -s "$E/audit.after"
systemctl is-active chrony >"$E/chrony.after.active"
systemctl show chrony -p ActiveState -p SubState -p UnitFileState -p FragmentPath >"$E/chrony.after.unit"
find /etc/chrony -type f -exec sha256sum '{}' + | sort >"$E/chrony.after.sha256"
cmp "$E/chrony.before.active" "$E/chrony.after.active"
cmp "$E/chrony.before.unit" "$E/chrony.after.unit"
cmp "$E/chrony.before.sha256" "$E/chrony.after.sha256"
systemctl list-units --type=service --state=running --no-legend --plain >"$E/services.after"
df -B1 / /srv /tmp >"$E/free-bytes"
echo 'PROBE_COMMANDS_COMPLETED; OWNER MUST REVIEW UNIT, SIGNATURE, SANDBOX AND CLOSURE EVIDENCE'
