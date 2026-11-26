"""Build a separate, pinned APT-only tree. Never invokes APT or installs packages.

Linux apply requires root, setfacl/getfacl and an otherwise idle disposable host.
The fixed destination is never reused after APT has run; repeat before APT is
idempotent verification, not permission repair of arbitrary existing content.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import sys
import tempfile

DEST = Path('/srv/struvocivil-apt-b2i-20261031-04b-r3-1400')
OLD = '/home/geoaiplan/struvocivil-apt-fix-20261028'
PINS = (
    'redis-server=6:7.4.8-1rl1~noble1', 'redis-tools=6:7.4.8-1rl1~noble1',
    'postgresql-17=17.11-1.pgdg24.04+2', 'postgresql-client-17=17.11-1.pgdg24.04+2',
    'postgresql-17-postgis-3=3.6.4+dfsg-2.pgdg24.04+1',
    'postgresql-17-postgis-3-scripts=3.6.4+dfsg-2.pgdg24.04+1')
PARTIAL = ('solver/state/lists/partial', 'solver/cache/archives/partial')

def require(ok, message):
    if not ok:
        raise ValueError(message)

def digest(data):
    return hashlib.sha256(data).hexdigest()

def relative(name):
    p = PurePosixPath(name)
    require(bool(name) and not p.is_absolute() and '..' not in p.parts
            and str(p) == name and '\\' not in name and ':' not in name,
            'unsafe relative path')
    return p

def allowed(name):
    relative(name)
    return (name.startswith('repos/') or name in (
        'struvocivil-offline/evidence/keys/pgdg.gpg',
        'struvocivil-offline/evidence/keys/redis.gpg',
        'struvocivil-offline/evidence/keys/ubuntu.gpg',
        'sources.list', 'preferences') or
        (name.startswith('solver/cache/archives/') and name.endswith('.deb')
         and len(PurePosixPath(name).parts) == 4))

def load_inventory(path, expected):
    raw = Path(path).read_bytes()
    require(digest(raw) == expected, 'inventory hash mismatch')
    records = json.loads(raw)['files']
    require(len(records) > 5, 'empty inventory')
    names = set()
    for r in records:
        require(allowed(r['path']) and r['path'] not in names, 'unapproved/duplicate member')
        require(re.fullmatch('[0-9a-f]{64}', r['sha256']) is not None
                and isinstance(r['size'], int) and r['size'] > 0, 'bad inventory record')
        names.add(r['path'])
    require({'sources.list', 'preferences'} <= names, 'missing config inputs')
    return records

def checked_path(root, name, linux=False):
    relative(name)
    p = root
    for part in PurePosixPath(name).parts:
        p = p / part
        s = p.lstat()
        require(not stat.S_ISLNK(s.st_mode), 'linked path')
        require(stat.S_ISDIR(s.st_mode) or stat.S_ISREG(s.st_mode), 'special path')
        if linux:
            require(s.st_uid == 0 and not s.st_mode & 0o022, 'untrusted source ownership/mode')
    return p

def sources(text, destination):
    # Exact archived source text is hash-pinned by the inventory before rebasing.
    lines = text.splitlines()
    expected = [
        ('pgdg', 'apt.postgresql.org_pub_repos_apt', 'noble-pgdg', 'main'),
        ('ubuntu', 'archive.ubuntu.com_ubuntu', 'noble', 'main multiverse restricted universe'),
        ('ubuntu', 'archive.ubuntu.com_ubuntu', 'noble-updates', 'main multiverse restricted universe'),
        ('redis', 'packages.redis.io_deb', 'noble', 'main'),
        ('ubuntu', 'security.ubuntu.com_ubuntu', 'noble-security', 'main multiverse restricted universe')]
    wanted = [f'deb [arch=amd64 by-hash=no signed-by={OLD}/struvocivil-offline/evidence/keys/{k}.gpg] file:{OLD}/repos/{r} {s} {c}' for k,r,s,c in expected]
    require(lines == wanted, 'source configuration differs from five approved signed repositories')
    return '\n'.join(lines).replace(OLD, destination.as_posix()) + '\n'

def config(destination):
    w = destination.as_posix()
    bindings = {
        'Dir::Etc::sourcelist': w+'/sources.list', 'Dir::Etc::sourceparts': w+'/empty',
        'Dir::Etc::preferences': w+'/preferences', 'Dir::Etc::preferencesparts': w+'/empty',
        'Dir::Etc::parts': w+'/empty', 'Dir::Etc::main': '/dev/null',
        'Dir::Etc::trusted': '/dev/null', 'Dir::Etc::trustedparts': w+'/empty',
        'Dir::State': w+'/solver/state', 'Dir::State::status': '/var/lib/dpkg/status',
        'Dir::State::extended_states': w+'/solver/extended_states',
        'Dir::Cache': w+'/solver/cache', 'Dir::Log': w+'/solver/log',
        'Dir::Cache::pkgcache': '', 'Dir::Cache::srcpkgcache': '',
        'APT::Sandbox::User': '_apt', 'APT::Architecture': 'amd64',
        'Acquire::Languages': 'none', 'APT::Get::List-Cleanup': 'false',
        'Acquire::IndexTargets::deb::Packages::CompressionTypes': 'uncompressed',
        'Acquire::IndexTargets::deb::DEP-11::DefaultEnabled': 'false',
        'Acquire::IndexTargets::deb::DEP-11-icons-small::DefaultEnabled': 'false',
        'Acquire::IndexTargets::deb::DEP-11-icons::DefaultEnabled': 'false'}
    return ''.join(f'{k} "{v}";\n' for k,v in bindings.items()) + 'APT::Architectures { "amd64"; };\n'

def run(args, **kwargs):
    return subprocess.run(args, check=True, timeout=60, capture_output=True,
                          text=True, env={'PATH':'/usr/sbin:/usr/bin:/sbin:/bin','LC_ALL':'C'}, **kwargs)

def acl(path, uid, directory):
    perms = 'r-x' if directory else 'r--'
    owner = 'rwx' if directory else 'rw-'
    return f'user::{owner},user:{uid}:{perms},group::---,mask::{perms},other::---'

def stage_payload(payload, uid):
    """Internal staging boundary; apply validates platform, source and ancestors first."""
    directories = {'empty','solver/state/lists','solver/log',*PARTIAL}
    for name in list(payload)+list(directories):
        directories.update(str(p) for p in PurePosixPath(name).parents if str(p) != '.')
    repeat = DEST.exists() or DEST.is_symlink()
    if not repeat:
        DEST.mkdir(mode=0o700)  # exclusive; a partial failure must be reconstructed, never waived
        for d in sorted(directories, key=lambda x:(len(PurePosixPath(x).parts),x)):
            (DEST/d).mkdir(mode=0o700)
        for name, data in payload.items():
            fd = os.open(DEST/name, os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd,'wb') as f:
                f.write(data); f.flush(); os.fsync(f.fileno())
        for p in [DEST]+[DEST/d for d in sorted(directories)]+[DEST/f for f in sorted(payload)]:
            rel = p.relative_to(DEST).as_posix()
            if rel in PARTIAL:
                os.chown(p, uid, 0); os.chmod(p, 0o700)
            else:
                run(['/usr/bin/setfacl','--set='+acl(p,uid,p.is_dir()),'--',str(p)])
    # Strict repeat verification: reject links, hardlinks, unexpected files and ACL changes.
    require(not DEST.is_symlink(), 'linked destination')
    actual = set()
    for base, dirs, files in os.walk(DEST, followlinks=False):
        for name in dirs+files:
            p = Path(base)/name
            require(not p.is_symlink(), 'linked destination member')
            actual.add(p.relative_to(DEST).as_posix())
    require(actual == set(payload)|directories, 'unexpected/missing destination entries; reconstruct')
    for p in [DEST]+[DEST/d for d in sorted(directories)]+[DEST/f for f in sorted(payload)]:
        rel = p.relative_to(DEST).as_posix(); s = p.lstat(); directory = rel not in payload
        require(stat.S_ISDIR(s.st_mode) if directory else stat.S_ISREG(s.st_mode), 'wrong target type')
        require(s.st_uid == (uid if rel in PARTIAL else 0) and s.st_gid == 0, 'target ownership mismatch')
        require(directory or s.st_nlink == 1, 'hardlinked destination')
        got = [l for l in run(['/usr/bin/getfacl','-cpn',str(p)]).stdout.splitlines() if l]
        expected = ['user::rwx','group::---','other::---'] if rel in PARTIAL else acl(p,uid,directory).split(',')
        require(got == expected, 'target ACL mismatch: '+rel)
        if not directory:
            require(p.read_bytes() == payload[rel], 'target content mismatch')

def apply(source, records):
    require(sys.platform == 'linux' and os.geteuid() == 0, 'requires disposable Linux root')
    import pwd
    account = pwd.getpwnam('_apt')
    uid = account.pw_uid
    require(uid != 0, 'invalid sandbox uid')
    for tool in ('/usr/bin/setfacl', '/usr/bin/getfacl'):
        require(Path(tool).is_file(), 'missing ACL tool: '+tool)
    source = Path(source)
    require(source.is_absolute() and '..' not in source.parts, 'absolute source required')
    checked_path(Path('/'), source.as_posix()[1:], True)
    for p in (Path('/'), Path('/srv')):
        s = p.lstat()
        require(stat.S_ISDIR(s.st_mode) and s.st_uid == 0 and not s.st_mode & 0o022,
                'unsafe destination ancestor')
        entries = run(['/usr/bin/getfacl','-cpn',str(p)]).stdout
        require(not any(line.startswith('default:') or re.match(r'(user|group):[^:]+:', line)
                        for line in entries.splitlines()), 'unexpected ancestor ACL')
    payload = {}
    for r in records:
        p = checked_path(source, r['path'], True)
        require(p.is_file(), 'source not regular')
        data = p.read_bytes()
        require(len(data) == r['size'] and digest(data) == r['sha256'], 'source digest mismatch: '+r['path'])
        payload[r['path']] = data
    payload['sources.list'] = sources(payload['sources.list'].decode(), DEST).encode()
    prefs = payload['preferences'].decode()
    require('Package: systemd-timesyncd\nPin: version *\nPin-Priority: -1' in prefs, 'timesyncd deny missing')
    for pin in PINS:
        package, version = pin.split('=',1)
        require(f'Package: {package}\nPin: version {version}\nPin-Priority: 990' in prefs, 'pin missing')
    payload['install.conf'] = config(DEST).encode()
    stage_payload(payload, uid)
    # Real child credentials, no supplementary groups; parent retains root.
    probe = """import os,sys,pathlib
root=pathlib.Path(sys.argv[1])
for name in sys.argv[2:]:
 p=root/name
 with p.open('rb') as f: f.read(1)
for name in ('solver/state/lists/partial','solver/cache/archives/partial'):
 p=root/name/'apt-access-probe'
 fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
 os.write(fd,b'probe');os.fsync(fd);os.close(fd);p.unlink()
try: (root/'install.conf').open('ab')
except PermissionError: pass
else: raise RuntimeError('sandbox can modify config')
try: pathlib.Path(os.environ['PRIVATE_SENTINEL']).read_bytes()
except PermissionError: pass
else: raise RuntimeError('sandbox can read unrelated private file')
"""
    with tempfile.TemporaryDirectory(prefix='struvocivil-private-probe-', dir='/srv') as private:
        sentinel = Path(private)/'synthetic-private'
        sentinel.write_bytes(b'synthetic private data')
        os.chmod(private,0o700); os.chmod(sentinel,0o600)
        subprocess.run(['/usr/bin/python3','-I','-c',probe,str(DEST),*sorted(payload)],
            user=uid, group=account.pw_gid, extra_groups=[], check=True, timeout=60,
            capture_output=True, text=True,
            env={'PATH':'/usr/bin:/bin','LC_ALL':'C','PRIVATE_SENTINEL':str(sentinel)})
    print('LAYOUT_ACCESS_PASS; APT acceptance remains PENDING', DEST)

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--inventory', required=True)
    parser.add_argument('--inventory-sha256', required=True)
    parser.add_argument('--source', required=True)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    records = load_inventory(args.inventory,args.inventory_sha256)
    if args.apply:
        apply(args.source, records)
    else:
        print('PLAN_ONLY',len(records),'allowlisted files',DEST)
