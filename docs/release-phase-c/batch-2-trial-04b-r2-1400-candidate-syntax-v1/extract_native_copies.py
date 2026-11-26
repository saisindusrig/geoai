"""Safely materialize two separate native source copies before paid creation."""
import argparse
import json
import os
from pathlib import Path
import shutil
import tarfile

from offline_preflight import NESTED, PINS, ROOT, pinned_file, require, safe_name, verify_nested
from stage_verifier import manifest_clean


def extract_one(outer, destination):
    destination = Path(destination)
    require(destination.is_absolute() and destination.parent.is_dir() and not destination.exists(),
            'destination must be a fresh absolute path')
    if os.name != 'nt':
        require(destination.parent.stat().st_mode & 0o022 == 0, 'writable extraction parent')
    destination.mkdir(mode=0o700)
    links = []
    with tarfile.open(fileobj=outer.extractfile(NESTED), mode='r|gz') as inner:
        seen = set()
        for member in inner:
            name = member.name
            safe_name(name)
            require(name == ROOT.rstrip('/') or name.startswith(ROOT), 'unexpected native root')
            require(name not in seen, 'duplicate native member')
            seen.add(name)
            if name == ROOT.rstrip('/'):
                require(member.isdir(), 'invalid native root')
                continue
            rel = Path(name[len(ROOT):])
            target = destination / rel
            require(destination in target.parents, 'destination traversal')
            if member.isdir():
                target.mkdir(mode=0o700, parents=True, exist_ok=False)
            elif member.isfile():
                target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                with target.open('xb') as f:
                    source = inner.extractfile(member)
                    remaining = member.size
                    while remaining:
                        block = source.read(min(1024 * 1024, remaining))
                        require(bool(block), 'truncated archive member')
                        f.write(block)
                        remaining -= len(block)
                    f.flush()
                    os.fsync(f.fileno())
                target.chmod(0o600)
            elif member.islnk():
                safe_name(member.linkname)
                require(member.linkname.startswith(ROOT), 'hardlink escapes native root')
                links.append((target, destination / member.linkname[len(ROOT):]))
            else:
                raise ValueError('unsupported native member type')
    for path, target in links:
        require(target.is_file() and target.is_relative_to(destination), 'unresolved hardlink')
        if os.name == 'nt':
            # Windows operator staging may forbid hardlink creation. Materialize
            # equivalent bytes; the archived link identity was checked above.
            shutil.copyfile(target, path, follow_symlinks=False)
        else:
            path.hardlink_to(target)
    result = manifest_clean(destination)
    result['hardlinks'] = len(links)
    result['hardlink_materialization'] = 'independent-regular-copies' if os.name == 'nt' else 'contained-hardlinks'
    return result


def extract_both(payload, source, verification):
    pinned_file(payload, PINS['payload'])
    source, verification = Path(source), Path(verification)
    require(source != verification and not source.is_relative_to(verification) and
            not verification.is_relative_to(source), 'overlapping extraction destinations')
    with tarfile.open(payload) as outer:
        archived = verify_nested(outer)
        first = extract_one(outer, source)
        second = extract_one(outer, verification)
    require(first == second and first['manifest_sha256'] == archived['native_manifest_sha256'] and
            first['hardlinks'] == 461, 'independent copy differs')
    a = (source / 'struvocivil-offline/verify.py').stat()
    b = (verification / 'struvocivil-offline/verify.py').stat()
    require((a.st_dev, a.st_ino) != (b.st_dev, b.st_ino), 'copies share verifier inode')
    return {'status':'TWO_CLEAN_INDEPENDENT_COPIES', 'source': str(source),
            'verification': str(verification), 'manifest': first}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--payload', required=True, type=Path)
    p.add_argument('--source', required=True, type=Path)
    p.add_argument('--verification', required=True, type=Path)
    a = p.parse_args()
    print(json.dumps(extract_both(a.payload, a.source, a.verification), indent=2))


if __name__ == '__main__':
    main()
