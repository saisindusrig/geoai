"""Trial 04B candidate v2. Local tests do NOT establish native acceptance.

Default never installs. Installed/no-op still runs the required functional probe.
--install-approved is a separate owner gate, not evidence of human authorization.
Never downloads, resolves dependencies, upgrades dependencies or repairs dpkg.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile

EVIDENCE = None
SEQUENCE = 0

VERSION = '2.3.2-1build1.1'
PINS = {
    'acl': '0beec20d005bb4b3138ac9c99ab7c10a06acaf1ea1ad4e10ad760e56561edd58',
    'libacl1': 'f2bfd3f8f00413d5f1f04fc723063803c56ac0f1e0efae3bc41f2d7276972ec3',
}
ENV = {'PATH': '/usr/sbin:/usr/bin:/sbin:/bin', 'LC_ALL': 'C', 'TMPDIR': '/tmp'}

def require(ok, message):
    if not ok:
        raise ValueError(message)

def record(label, value):
    global SEQUENCE
    if EVIDENCE is not None:
        SEQUENCE += 1
        path = EVIDENCE / f'{SEQUENCE:04d}-{label}.json'
        with path.open('x', encoding='utf-8') as f:
            json.dump(value, f, indent=2)
            f.write('\n'); f.flush(); os.fsync(f.fileno())

def run(args, **credentials):
    timeout = credentials.pop('timeout',120)
    try:
        result = subprocess.run(args, env=ENV, text=True, capture_output=True,
                                check=False, timeout=timeout, **credentials)
    except subprocess.TimeoutExpired as exc:
        record('timeout', {'command':args, 'stdout':str(exc.stdout), 'stderr':str(exc.stderr)})
        raise
    record('command', {'command':args, 'returncode':result.returncode,
                       'stdout':result.stdout, 'stderr':result.stderr})
    if result.stderr:
        print(result.stderr, file=sys.stderr, flush=True)
    if result.returncode:
        print(result.stdout, flush=True)
        result.check_returncode()
    return result.stdout

def inventory(text):
    result = {}
    for line in text.splitlines():
        fields = line.split('\t')
        require(len(fields) == 4, 'malformed dpkg inventory')
        package, arch, version, status = fields
        require(re.fullmatch('[a-z0-9][a-z0-9+.-]*', package), 'malformed package name')
        require(not arch or re.fullmatch('[a-z0-9][a-z0-9-]*', arch), 'malformed architecture')
        require(not version or re.fullmatch(r'[0-9][A-Za-z0-9.+:~\-]*', version), 'malformed version')
        key = (package, arch)
        require(key not in result, 'duplicate dpkg row')
        validate_status(status)
        require(status == 'unknown ok not-installed' or (arch and version), 'missing installed metadata')
        result[key] = (version, status)
    return result

def snapshot():
    # Query all rows successfully: rc=1 is never guessed to mean absent.
    text = run(['/usr/bin/dpkg-query', '-W',
        '-f=${Package}\t${Architecture}\t${Version}\t${Status}\n'])
    require(bool(text.strip()), 'empty whole-system package inventory')
    return inventory(text)

def validate_status(status):
    fields = status.split(' ')
    require(len(fields) == 3, 'malformed dpkg status')
    want, error, state = fields
    require(want in ('unknown','install','hold','deinstall','purge') and
            error in ('ok','reinstreq') and state in ('not-installed','config-files',
            'half-installed','unpacked','half-configured','triggers-awaited','triggers-pending','installed'),
            'malformed dpkg status')
    return want, error, state

def classify(rows, package, version):
    matches = [(arch, value) for (name, arch), value in rows.items() if name == package]
    if not matches:
        return 'missing'
    if len(matches) != 1:
        return 'mismatched'
    arch = matches[0][0]
    actual, status = matches[0][1]
    want, error, state = validate_status(status)
    if status == 'unknown ok not-installed':
        return 'missing' if arch in ('', 'amd64') and actual in ('', version) else 'mismatched'
    if arch != 'amd64' or not actual:
        return 'mismatched'
    if error != 'ok':
        return 'partial'
    if state in ('not-installed', 'config-files'):
        return 'residual'
    if state != 'installed':
        return 'partial'
    if want not in ('install', 'hold'):
        return 'partial'
    return 'installed' if actual == version else 'mismatched'

def validate_dependencies(rows, compare, allow_missing_libacl=False):
    lib_state = classify(rows, 'libacl1', VERSION)
    require(lib_state == 'installed' or (allow_missing_libacl and lib_state == 'missing'),
            'libacl1 must be fully installed at the approved version or cleanly absent')
    libc = rows.get(('libc6', 'amd64'))
    require(libc is not None and libc[1] in ('install ok installed', 'hold ok installed'),
            'libc6 must already be fully installed')
    require(compare(libc[0], 'ge', '2.38'), 'libc6 >= 2.38 required; no dependency upgrades')

def approved_bytes(path, expected):
    require(hashlib.sha256(Path(path).read_bytes()).hexdigest() == expected,
            'approved package SHA-256 mismatch')

def trusted_path(path):
    require(path.is_absolute() and '..' not in path.parts, 'absolute trusted path required')
    for item in [*reversed(path.parents), path]:
        s = item.lstat()
        require(not stat.S_ISLNK(s.st_mode) and s.st_uid == 0 and not s.st_mode & 0o022,
                'untrusted package path')
    require(stat.S_ISREG(path.lstat().st_mode), 'package must be regular')

def unchanged_except_acl(before, after, allow_libacl_install=False):
    require(classify(after, 'acl', VERSION) == 'installed', 'acl not fully installed')
    if allow_libacl_install:
        require(classify(before, 'libacl1', VERSION) == 'missing' and
                classify(after, 'libacl1', VERSION) == 'installed',
                'libacl1 not installed at approved exact version')
    strip = lambda rows: {k: v for k, v in rows.items() if k[0] not in
                          (('acl', 'libacl1') if allow_libacl_install else ('acl',))}
    require(strip(before) == strip(after), 'another package state changed')

def config_hashes(root, extra):
    root = Path(root)
    require(root.is_dir() and not root.is_symlink(), 'chrony config directory missing/linked')
    paths = set(Path(p) for p in extra)
    for p in root.rglob('*'):
        require(not p.is_symlink(), 'linked chrony configuration')
        if p.is_file():
            paths.add(p)
        else:
            require(p.is_dir(), 'special chrony configuration')
    require(bool(paths), 'chrony configuration empty')
    result = {}
    for p in sorted(paths):
        require(p.is_absolute() and '..' not in p.parts and p.is_file() and not p.is_symlink(),
                'missing/unsafe chrony configuration')
        result[str(p)] = hashlib.sha256(p.read_bytes()).hexdigest()
    return result

def chrony_state(rows):
    matches = [(key, value) for key, value in rows.items() if key[0] == 'chrony']
    require(len(matches) == 1, 'chrony package absent/ambiguous')
    (name, arch), (version, status) = matches[0]
    require(arch == 'amd64' and version and status in ('install ok installed','hold ok installed'),
            'chrony not fully installed')
    require(run(['/usr/bin/systemctl', 'is-active', 'chrony']).strip() == 'active', 'chrony inactive')
    state = run(['/usr/bin/systemctl','show','chrony','--no-pager',
                 '--property=ActiveState','--property=SubState','--property=MainPID',
                 '--property=UnitFileState','--property=FragmentPath'])
    import cutoff_v2 as cutoff
    props = cutoff.properties(state)
    require(props.get('ActiveState') == 'active' and props.get('SubState') == 'running' and
            props.get('MainPID','').isdigit() and int(props['MainPID']) > 0,
            'chrony not actively running')
    conffiles = run(['/usr/bin/dpkg-query','-W','-f=${Conffiles}',name + ':' + arch])
    extra = []
    for line in conffiles.splitlines():
        fields = line.split()
        require(len(fields) == 2 and fields[0].startswith('/etc/') and
                re.fullmatch('[0-9a-f]{32}', fields[1]), 'unexpected chrony conffile record')
        extra.append(fields[0])
    require(extra, 'chrony conffile inventory missing')
    fragment = props.get('FragmentPath','')
    require(fragment.startswith('/'), 'chrony unit fragment missing')
    extra.append(fragment)
    return {'version':version, 'status':status, 'unit':props,
            'configuration':config_hashes('/etc/chrony',extra)}

def check_acl_text(text, uid, directory):
    expected = ['user::rwx' if directory else 'user::rw-',
                f'user:{uid}:' + ('r-x' if directory else 'r--'), 'group::---',
                'mask::' + ('r-x' if directory else 'r--'), 'other::---']
    require([x for x in text.splitlines() if x] == expected, 'native ACL listing mismatch')

ACL_CHILD = '''import os,pathlib,sys
uid,gid=int(sys.argv[2]),int(sys.argv[3])
if (os.getuid(),os.geteuid(),os.getgid(),os.getegid(),os.getgroups()) != (uid,uid,gid,gid,[]):
 raise RuntimeError('sandbox credentials differ')
root=pathlib.Path(sys.argv[1])
os.chdir(root/'traverse')
if pathlib.Path('read-only').read_bytes()!=b'ACL_READ_PROBE': raise RuntimeError('ACL read failed')
try: pathlib.Path('read-only').open('ab')
except PermissionError: pass
else: raise RuntimeError('unexpected write access')
try: pathlib.Path('forbidden-create').open('xb')
except PermissionError: pass
else: raise RuntimeError('unexpected directory write access')
print('ACL_UID_READ_TRAVERSE_DENIAL_PASS',uid,gid,os.getgroups())
'''

def native_acl_probe():
    import pwd
    account = pwd.getpwnam('_apt')
    require(account.pw_uid > 0 and account.pw_gid > 0, 'unsafe _apt identity')
    root = Path(tempfile.mkdtemp(prefix='struvocivil-acl-r3-1400-', dir='/srv'))
    s = root.lstat()
    record('acl-probe-owned-path', {'path':str(root),'device':s.st_dev,'inode':s.st_ino,'uid':s.st_uid,
                                  'cleanup':'retain for failure review; delete only with owned VM'})
    leaf = root/'traverse'; leaf.mkdir(mode=0o700)
    f = leaf/'read-only'
    fd = os.open(f,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'wb') as handle:
        handle.write(b'ACL_READ_PROBE'); handle.flush(); os.fsync(handle.fileno())
    for path, directory in ((root,True),(leaf,True),(f,False)):
        owner = 'rwx' if directory else 'rw-'; access = 'r-x' if directory else 'r--'
        entries = f'user::{owner},user:{account.pw_uid}:{access},group::---,mask::{access},other::---'
        run(['/usr/bin/setfacl','--set='+entries,'--',str(path)])
        check_acl_text(run(['/usr/bin/getfacl','-cpn','--',str(path)]),account.pw_uid,directory)
    output = run(['/usr/bin/python3','-I','-B','-c',ACL_CHILD,str(root),str(account.pw_uid),str(account.pw_gid)],
                 user=account.pw_uid,group=account.pw_gid,extra_groups=[])
    require(output.strip() == f'ACL_UID_READ_TRAVERSE_DENIAL_PASS {account.pw_uid} {account.pw_gid} []',
            'native functional acceptance missing')
    record('acl-functional-pass', {'path':str(root),'uid':account.pw_uid,'gid':account.pw_gid,'stdout':output})

def package_rows(rows):
    return [[*k,*v] for k,v in sorted(rows.items())]

def failure_capture():
    for label, action in (('failure-inventory',lambda:package_rows(snapshot())),
                          ('failure-audit',lambda:run(['/usr/bin/dpkg','--audit'])),
                          ('failure-chrony',lambda:chrony_state(snapshot()))):
        try:
            record(label,action())
        except Exception as exc:
            record(label,{'unavailable':repr(exc)})

def qualify(deb, install_approved, guard, expected_baseline=None, libdeb=None):
    guard()
    before = snapshot()
    if expected_baseline is not None:
        require(before == expected_baseline,'validated dependency baseline changed')
    state = classify(before,'acl',VERSION)
    require(state in ('missing','installed'), 'ACL residual/partial/mismatched state')
    lib_state = classify(before,'libacl1',VERSION)
    require(lib_state in ('missing','installed'), 'libacl1 residual/partial/mismatched state')
    require(state == 'missing' or lib_state == 'installed',
            'installed ACL with absent libacl1 is inconsistent')
    baseline = chrony_state(before)
    record('packages-before',package_rows(before)); record('chrony-before',baseline)
    try:
        if state == 'missing' and not install_approved:
            require(snapshot() == before,'precheck package state changed')
            current = chrony_state(before); record('chrony-after',current)
            require(current == baseline,'chrony changed during precheck')
            return 'INSTALL_APPROVAL_REQUIRED_NOT_READY'
        if state == 'missing':
            approved_bytes(deb,PINS['acl'])
            if lib_state == 'missing':
                require(libdeb is not None, 'approved libacl1 DEB required')
                approved_bytes(libdeb,PINS['libacl1'])
            require(snapshot() == before,'installed state changed since precheck')
            require(chrony_state(before) == baseline,'chrony changed before install')
            guard()
            install = ['/usr/bin/dpkg','--install']
            if lib_state == 'missing':
                install.append(str(libdeb))
            install.append(str(deb))
            run(install)
        after = snapshot(); record('packages-after',package_rows(after))
        unchanged_except_acl(before,after,lib_state == 'missing')
        if state == 'installed':
            require(after == before,'no-op package state changed')
        require(not run(['/usr/bin/dpkg','--audit']).strip(),'post dpkg audit not clean')
        current = chrony_state(after); record('chrony-after-package',current)
        require(current == baseline,'chrony changed across ACL package operation')
        native_acl_probe()
        final = snapshot(); record('packages-final',package_rows(final))
        require(final == after,'package state changed during ACL probe')
        current = chrony_state(final); record('chrony-final',current)
        require(current == baseline,'chrony changed during functional acceptance')
        guard()
        return 'BOOTSTRAP_NATIVE_FUNCTIONAL_READY'
    except BaseException:
        failure_capture()
        raise

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--packages', type=Path, required=True)
    p.add_argument('--install-approved', action='store_true')
    p.add_argument('--schedule',type=Path,required=True)
    p.add_argument('--schedule-sha256',required=True)
    p.add_argument('--evidence',type=Path,required=True)
    a = p.parse_args()
    require(sys.platform == 'linux' and os.geteuid() == 0, 'disposable Linux root required')
    global EVIDENCE
    require(a.evidence.is_absolute() and a.evidence.parent == Path('/srv'), 'evidence must be a new /srv child')
    a.evidence.mkdir(mode=0o700)
    EVIDENCE = a.evidence
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    import cutoff_v2 as cutoff
    trusted_path(a.schedule)
    schedule = cutoff.load_schedule(a.schedule,a.schedule_sha256)
    def guard():
        record('cutoff-verification',cutoff.verify_cutoff(schedule,run))
    guard()
    record('unit-context',cutoff.verify_acl_context(run,os.getpid(),Path('/proc/self/cgroup').read_text()))
    require(os.readlink('/proc/self/ns/net') != os.readlink('/proc/1/ns/net'), 'host network namespace')
    interfaces = json.loads(run(['/usr/sbin/ip','-j','link']))
    require({x['ifname'] for x in interfaces} == {'lo'},'non-loopback interface')
    require(run(['/usr/bin/dpkg', '--print-architecture']).strip() == 'amd64', 'wrong architecture')
    os_release = Path('/etc/os-release').read_text()
    require('\nID=ubuntu\n' in '\n' + os_release and '\nVERSION_ID="24.04"\n' in '\n' + os_release,
            'Ubuntu 24.04 required')
    for package, sha in PINS.items():
        path = a.packages / f'{package}_{VERSION}_amd64.deb'
        trusted_path(path)
        approved_bytes(path, sha)
        fields = run(['/usr/bin/dpkg-deb', '-f', str(path), 'Package', 'Version', 'Architecture'])
        require(fields.splitlines() == [f'Package: {package}', f'Version: {VERSION}', 'Architecture: amd64'],
                'package identity mismatch')
    deb = a.packages / f'acl_{VERSION}_amd64.deb'
    depends = run(['/usr/bin/dpkg-deb', '-f', str(deb), 'Depends']).strip()
    require(set(x.strip() for x in depends.split(',')) ==
            {f'libacl1 (= {VERSION})', 'libc6 (>= 2.38)'}, 'unexpected dependency declaration')
    require(not run(['/usr/bin/dpkg', '--audit']).strip(), 'dpkg audit not clean')
    before = snapshot()
    print(json.dumps({'installed_before': [[*k, *v] for k, v in sorted(before.items())]}, indent=2), flush=True)
    def compare(v, op, minimum):
        result = subprocess.run(['/usr/bin/dpkg', '--compare-versions', v, op, minimum], env=ENV, timeout=10)
        require(result.returncode in (0, 1), 'version comparison failed')
        return result.returncode == 0
    validate_dependencies(before, compare, allow_missing_libacl=True)
    result = qualify(deb,a.install_approved,guard,before,
                     a.packages / f'libacl1_{VERSION}_amd64.deb')
    record('result',{'status':result})
    if result == 'BOOTSTRAP_NATIVE_FUNCTIONAL_READY':
        receipt = {'status':result,'schedule_sha256':a.schedule_sha256,
                   'boot_id':Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
                   'packages_sha256':hashlib.sha256(json.dumps(package_rows(snapshot()),sort_keys=True).encode()).hexdigest()}
        with (EVIDENCE/'bootstrap-ready.json').open('x') as f:
            json.dump(receipt,f,indent=2);f.flush();os.fsync(f.fileno())
    print(result,flush=True)

if __name__ == '__main__':
    try:
        main()
    except BaseException as exc:
        record('result',{'status':'FAIL','error':repr(exc)})
        raise
