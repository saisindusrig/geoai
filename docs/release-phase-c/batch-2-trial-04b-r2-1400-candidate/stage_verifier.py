"""Patch only a distinct, fully verified native verification copy."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re

from offline_preflight import PINS, digest, require, sum_rows
import patch_verifier

REL = Path('struvocivil-offline/verify.py')


def manifest_clean(tree):
    tree = Path(tree)
    require(tree.is_dir() and not tree.is_symlink(), 'native tree missing/linked')
    manifest = tree / 'SHA256SUMS.final'
    require(manifest.is_file() and not manifest.is_symlink(), 'native manifest missing/linked')
    rows = sum_rows(manifest.read_bytes())
    actual = set()
    for path in tree.rglob('*'):
        require(not path.is_symlink(), 'linked native path')
        if path.is_file():
            relative = path.relative_to(tree).as_posix()
            if relative != 'SHA256SUMS.final':
                actual.add(relative)
    require(actual == set(rows), 'native manifest coverage mismatch')
    for name, expected in rows.items():
        require(digest(tree / name) == expected, 'native checksum mismatch: ' + name)
    return {'manifest_sha256': digest(manifest), 'entries': len(rows)}


def stage(source, verification, receipt):
    receipt = Path(receipt)
    require(receipt.is_absolute() and receipt.parent.is_dir() and not receipt.exists(),
            'fresh external receipt path required')
    source = Path(source).resolve(strict=True)
    verification = Path(verification).resolve(strict=True)
    require(source != verification, 'verification copy is source')
    require(not source.is_relative_to(verification) and not verification.is_relative_to(source),
            'overlapping source and verification trees')
    source_state = manifest_clean(source)
    verification_state = manifest_clean(verification)
    require(source_state == verification_state, 'independent copy manifest differs')
    original = source / REL
    target = verification / REL
    srcstat, dststat = original.stat(), target.stat()
    require((srcstat.st_dev, srcstat.st_ino) != (dststat.st_dev, dststat.st_ino),
            'source and verifier share an inode')
    require(dststat.st_nlink == 1, 'verifier has additional hardlinks')
    require(digest(original) == PINS['original_verifier'] and
            digest(target) == PINS['original_verifier'], 'original verifier mismatch')
    require(digest(Path(patch_verifier.__file__)) == PINS['patcher'], 'historical patcher mismatch')
    require(not target.with_name(target.name + '.new').exists(), 'partial prior patch exists')
    patched = patch_verifier.patch_file(target)
    require(patched == PINS['patched_verifier'] and digest(target) == patched,
            'patched verifier mismatch')
    require(digest(original) == PINS['original_verifier'], 'source verifier mutated')
    for name, expected in sum_rows((verification / 'SHA256SUMS.final').read_bytes()).items():
        if name != REL.as_posix():
            require(digest(verification / name) == expected, 'other copy member changed: ' + name)
    result = {'status': 'VERIFIER_COPY_PATCHED_ONLY', 'source': str(source),
              'verification': str(verification), 'source_manifest': source_state,
              'original_sha256': PINS['original_verifier'], 'patched_sha256': patched,
              'historical_patcher_sha256': PINS['patcher'],
              'native_signed_repository_verification': 'NOT_RUN'}
    with receipt.open('x', encoding='utf-8') as f:
        json.dump(result, f, indent=2)
        f.write('\n')
        f.flush()
        os.fsync(f.fileno())
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source', required=True, type=Path)
    p.add_argument('--verification', required=True, type=Path)
    p.add_argument('--receipt', required=True, type=Path)
    a = p.parse_args()
    print(json.dumps(stage(a.source, a.verification, a.receipt), indent=2))


if __name__ == '__main__':
    main()
