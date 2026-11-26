"""Reconstructed candidate, NOT the retrieved/verified Trial 03 bootstrap.

Default: read-only Linux precheck. --install-approved is a separate owner gate.
Never downloads, resolves dependencies, upgrades dependencies or repairs dpkg.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys

VERSION = '2.3.2-1build1.1'
PINS = {
    'acl': '0beec20d005bb4b3138ac9c99ab7c10a06acaf1ea1ad4e10ad760e56561edd58',
    'libacl1': 'f2bfd3f8f00413d5f1f04fc723063803c56ac0f1e0efae3bc41f2d7276972ec3',
}
ENV = {'PATH': '/usr/sbin:/usr/bin:/sbin:/bin', 'LC_ALL': 'C', 'TMPDIR': '/tmp'}

def require(ok, message):
    if not ok:
        raise ValueError(message)

def run(args):
    result = subprocess.run(args, env=ENV, text=True, capture_output=True,
                            check=False, timeout=120)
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
        key = (package, arch)
        require(key not in result, 'duplicate dpkg row')
        require(len(status.split()) == 3, 'malformed dpkg status')
        result[key] = (version, status)
    return result

def snapshot():
    # Query all rows successfully: rc=1 is never guessed to mean absent.
    return inventory(run(['/usr/bin/dpkg-query', '-W',
        '-f=${Package}\t${Architecture}\t${Version}\t${Status}\n']))

def classify(rows, package, version):
    matches = [(arch, value) for (name, arch), value in rows.items() if name == package]
    if not matches:
        return 'missing'
    if len(matches) != 1 or matches[0][0] != 'amd64':
        return 'mismatched'
    actual, status = matches[0][1]
    want, error, state = status.split()
    if error != 'ok':
        return 'partial'
    if state in ('not-installed', 'config-files'):
        return 'residual'  # distinct from a clean absence; no automatic reinstall
    if state != 'installed':
        return 'partial'
    if want not in ('install', 'hold'):
        return 'partial'
    return 'installed' if actual == version else 'mismatched'

def validate_dependencies(rows, compare):
    require(classify(rows, 'libacl1', VERSION) == 'installed',
            'libacl1 must already be fully installed at the approved exact version')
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

def unchanged_except_acl(before, after):
    require(classify(after, 'acl', VERSION) == 'installed', 'acl not fully installed')
    strip = lambda rows: {k: v for k, v in rows.items() if k[0] != 'acl'}
    require(strip(before) == strip(after), 'another package state changed')

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--packages', type=Path, required=True)
    p.add_argument('--install-approved', action='store_true')
    a = p.parse_args()
    require(sys.platform == 'linux' and os.geteuid() == 0, 'disposable Linux root required')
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
    validate_dependencies(before, compare)
    state = classify(before, 'acl', VERSION)
    print('ACL_STATE', state, flush=True)
    require(state in ('missing', 'installed'), 'stop: residual, partial or mismatched acl; no repair/upgrade')
    if state == 'missing' and not a.install_approved:
        print('PRECHECK_PASS_INSTALLATION_REQUIRES_SEPARATE_APPROVAL')
        return
    if state == 'missing':
        # One exact local package. dpkg cannot fetch or install missing dependencies.
        approved_bytes(deb, PINS['acl'])
        require(snapshot() == before, 'installed state changed since precheck')
        print(run(['/usr/bin/dpkg', '--install', str(deb)]), flush=True)
    after = snapshot()
    print(json.dumps({'installed_after': [[*k, *v] for k, v in sorted(after.items())]}, indent=2), flush=True)
    unchanged_except_acl(before, after)
    require(not run(['/usr/bin/dpkg', '--audit']).strip(), 'post dpkg audit not clean')
    for tool in ('setfacl', 'getfacl'):
        require(Path('/usr/bin', tool).is_file(), 'missing ACL binary')
        print(run(['/usr/bin/' + tool, '--version']), flush=True)
    print('PACKAGE_STATE_PASS; native ACL probe and chrony/service comparison still required')

if __name__ == '__main__':
    main()
