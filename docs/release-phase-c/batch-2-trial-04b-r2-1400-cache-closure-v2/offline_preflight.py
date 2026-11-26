"""Read-only operator preflight. A static GO is never cloud or native approval."""
import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import tarfile
import zipfile

import patch_verifier

PINS = {
    'packet': 'cfc0520f537a909611c6bd7c9e42d0072fab43645a9d6ca06434558d97504a81',
    'payload': '9d7f3aacf205b4e77b2a42160cac57415ac5afb1639b2fe167a9c9212ebef25c',
    'acl': '0beec20d005bb4b3138ac9c99ab7c10a06acaf1ea1ad4e10ad760e56561edd58',
    'libacl1': 'f2bfd3f8f00413d5f1f04fc723063803c56ac0f1e0efae3bc41f2d7276972ec3',
    'patcher': 'a84bdfffdf4432110af19ac8e51cd74a3ff2ea19d24b4d7f6c3496c896edf5b1',
    'original_verifier': patch_verifier.ORIGINAL_SHA256,
    'patched_verifier': '363f5d0e031d2f92ef02dd4966254f2eb7dec4cf89a3ce57d3a0de9b3bd698a6',
}
NESTED = 'native/struvocivil-apt-fix-final-20261028.tar.gz'
ROOT = 'struvocivil-apt-fix-20261028/'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def pinned_file(path, expected):
    path = Path(path)
    require(path.is_file() and not path.is_symlink(), f'missing or linked input: {path}')
    if os.name != 'nt':
        require(path.stat().st_mode & 0o022 == 0, f'group/world-writable input: {path}')
    actual = digest(path)
    require(actual == expected, f'wrong SHA-256: {path}')
    return {'path': str(path.resolve()), 'sha256': actual, 'bytes': path.stat().st_size}


def verify_deb(path, package):
    require(Path(path).name == f'{package}_2.3.2-1build1.1_amd64.deb',
            'ACL package name/version/architecture mismatch')
    return pinned_file(path, PINS[package])


def safe_name(name):
    p = PurePosixPath(name)
    require(bool(name) and not p.is_absolute() and '\\' not in name and
            all(part not in ('', '.', '..') for part in name.split('/')) and
            not re.match(r'^[A-Za-z]:', name), f'unsafe archive member: {name}')


def sum_rows(raw):
    rows = {}
    for line in raw.decode('utf-8').splitlines():
        match = re.fullmatch(r'([0-9a-f]{64})  (.+)', line)
        require(match is not None, 'malformed SHA256SUMS')
        name = match[2]
        safe_name(name)
        require(name not in rows, 'duplicate SHA256SUMS name')
        rows[name] = match[1]
    require(bool(rows), 'empty SHA256SUMS')
    return rows


def verify_packet(path):
    result = pinned_file(path, PINS['packet'])
    with zipfile.ZipFile(path) as z:
        require(z.testzip() is None, 'ZIP CRC failure')
        names = z.namelist()
        require(len(names) == len(set(names)) and len(names) == 56, 'ZIP extra/duplicate/missing member')
        prefix = 'struvocivil-trial04b-rescheduled-1100-20261030/'
        require(all(n.startswith(prefix) and not n.endswith('/') for n in names), 'unexpected ZIP root')
        relative = {n[len(prefix):] for n in names}
        require({'launch_bootstrap_v2.py', 'cutoff_v2.py', 'native_probe_v04b.sh',
                 'acl_bootstrap_v04b.py', 'prep_unit_gate_v3.py',
                 'test_operator_ledger.py', 'test_v2_guards.py', 'test_v3_hardening.py',
                 'test_v4_schedule.py'} <= relative, 'historical launcher/control/test missing')
        for n in relative:
            safe_name(n)
            require('/' not in n, 'unexpected nested ZIP member')
        rows = sum_rows(z.read(prefix + 'SHA256SUMS'))
        require(set(rows) == relative - {'SHA256SUMS'}, 'ZIP manifest coverage mismatch')
        for n, expected in rows.items():
            require(hashlib.sha256(z.read(prefix + n)).hexdigest() == expected,
                    'ZIP member hash mismatch: ' + n)
    result['manifest_entries'] = len(rows)
    return result


def verify_candidate(directory, expected_sha256):
    directory = Path(directory)
    manifest = directory / 'SHA256SUMS'
    require(bool(expected_sha256), 'candidate manifest pin required')
    pinned_file(manifest, expected_sha256)
    rows = sum_rows(manifest.read_bytes())
    require(all(x.is_file() and not x.is_symlink() for x in directory.iterdir()),
            'candidate forbidden path or subdirectory')
    actual = {x.name for x in directory.iterdir()}
    require(actual == set(rows) | {'SHA256SUMS'}, 'candidate extra/missing file')
    require({'offline_preflight.py', 'extract_native_copies.py', 'stage_verifier.py',
             'operator_step.py', 'patch_verifier.py', 'historical-verify-original.py',
             'historical-verify-patched.py', 'historical-verifier.patch',
             'schedule.template.json', 'schedule.json', 'test_r2_admission.py',
             'cloud_admission_gate.py', 'cutoff_v2.py', 'launch_bootstrap_v2.py',
             'acl_bootstrap_v04b.py', 'native_probe_v04b.sh', 'operator_ledger.py',
             'RUNBOOK.md', 'CLOUD-COMMANDS-REVIEW.md', 'START-HERE.md'} <= actual,
            'candidate required file missing')
    for name, expected in rows.items():
        require(digest(directory / name) == expected, 'candidate file hash mismatch: ' + name)
    template = json.loads((directory / 'schedule.template.json').read_text())
    require(template.get('status') == 'SCHEDULE_NOT_ADMITTED' and
            template.get('run') == 'OWNER_SELECTED_NEW_UNIQUE_RUN_ID',
            'future schedule template changed/admitted')
    return {'sha256sums_sha256': expected_sha256, 'manifest_entries': len(rows)}


def verify_nested(outer):
    with tarfile.open(fileobj=outer.extractfile(NESTED), mode='r|gz') as inner:
        seen, hashes, links = set(), {}, {}
        final = None
        original = None
        for m in inner:
            if m.name == ROOT.rstrip('/') and m.isdir():
                seen.add(m.name)
                continue
            safe_name(m.name)
            require(m.name.startswith(ROOT), 'unexpected native root')
            require(m.name not in seen, 'duplicate native member')
            seen.add(m.name)
            if m.isfile():
                data = inner.extractfile(m).read()
                require(len(data) == m.size, 'truncated native member')
                hashes[m.name[len(ROOT):]] = hashlib.sha256(data).hexdigest()
                if m.name == ROOT + 'SHA256SUMS.final':
                    final = data
                if m.name == ROOT + 'struvocivil-offline/verify.py':
                    original = data
            elif m.islnk():
                safe_name(m.linkname)
                require(m.linkname.startswith(ROOT), 'hardlink escapes native root')
                links[m.name[len(ROOT):]] = m.linkname[len(ROOT):]
            else:
                require(m.isdir(), 'unsupported native member type')
        require(len(seen) == 1221 and len(links) == 461, 'native member/hardlink count mismatch')
        for name, target in links.items():
            require(target in hashes, 'missing hardlink target: ' + name)
            hashes[name] = hashes[target]
        require(final is not None and original is not None, 'missing native verifier/manifest')
        rows = sum_rows(final)
        require(set(rows) == set(hashes) - {'SHA256SUMS.final'}, 'native manifest coverage mismatch')
        for name, expected in rows.items():
            require(hashes[name] == expected, 'native source hash mismatch: ' + name)
        require(hashlib.sha256(original).hexdigest() == PINS['original_verifier'], 'original verifier mismatch')
        output = patch_verifier.patched_bytes(original)
        require(hashlib.sha256(output).hexdigest() == PINS['patched_verifier'], 'historical patch output mismatch')
        return {'members': len(seen), 'hardlinks': len(links), 'manifest_entries': len(rows),
                'original_verifier_sha256': PINS['original_verifier'],
                'patched_verifier_sha256': PINS['patched_verifier'],
                'native_manifest_sha256': hashlib.sha256(final).hexdigest()}


def verify_payload(path):
    result = pinned_file(path, PINS['payload'])
    with tarfile.open(path) as outer:
        members = outer.getmembers()
        require(len({m.name for m in members}) == len(members), 'duplicate outer member')
        for m in members:
            safe_name(m.name)
            require(m.isfile(), 'unexpected outer member type')
        require(NESTED in outer.getnames() and 'TRANSFER-SHA256SUMS' in outer.getnames(),
                'missing outer input')
        rows = sum_rows(outer.extractfile('TRANSFER-SHA256SUMS').read())
        require(set(rows) == set(outer.getnames()) - {'TRANSFER-SHA256SUMS'},
                'outer manifest coverage mismatch')
        for name, expected in rows.items():
            h = hashlib.sha256()
            f = outer.extractfile(name)
            for block in iter(lambda: f.read(1024 * 1024), b''):
                h.update(block)
            require(h.hexdigest() == expected, 'outer payload hash mismatch: ' + name)
        result['outer_manifest_entries'] = len(rows)
        result['native'] = verify_nested(outer)
    return result


def check_schedule(path, now=None, expected_sha256=None):
    if path is None:
        return 'SCHEDULE_NOT_ADMITTED'
    require(bool(expected_sha256) and re.fullmatch(r'[0-9a-f]{64}', expected_sha256) and
            digest(path) == expected_sha256, 'schedule not SHA-pinned')
    data = json.loads(Path(path).read_bytes())
    required = {'run', 'start', 'work_stop', 'export_by', 'cleanup_by', 'vm_delete', 'absence_by'}
    require(set(data) == required, 'schedule fields mismatch')
    require(isinstance(data['run'], str) and re.fullmatch(r'[a-z0-9][a-z0-9-]{5,60}', data['run']),
            'new run ID invalid')
    require(data['run'] != 'struvocivil-b2i-20261029-04b-v4', 'reused historical run')
    def epoch(key):
        value = data[key]
        require(isinstance(value, str) and re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ', value),
                'schedule timestamp invalid: ' + key)
        return dt.datetime.strptime(value, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc).timestamp()
    t = {k: epoch(k) for k in required - {'run'}}
    now = dt.datetime.now(dt.timezone.utc).timestamp() if now is None else now
    require(t['start'] > now and t['work_stop'] > t['start'], 'stale or invalid deadline')
    require(t['export_by'] - t['work_stop'] >= 900 and t['cleanup_by'] - t['export_by'] >= 900 and
            t['vm_delete'] - t['cleanup_by'] >= 600 and t['absence_by'] - t['vm_delete'] >= 300 and
            t['absence_by'] - t['start'] <= 7200, 'insufficient fixed cleanup budget')
    return 'SCHEDULE_PENDING_OWNER_ADMISSION'


def verify_staged_copies(receipt_path):
    require(Path(receipt_path).is_file() and not Path(receipt_path).is_symlink(),
            'staging receipt missing or linked')
    receipt = json.loads(Path(receipt_path).read_bytes())
    require(receipt.get('status') == 'VERIFIER_COPY_PATCHED_ONLY' and
            receipt.get('original_sha256') == PINS['original_verifier'] and
            receipt.get('patched_sha256') == PINS['patched_verifier'] and
            receipt.get('historical_patcher_sha256') == PINS['patcher'],
            'verifier staging receipt mismatch')
    source, verification = Path(receipt['source']).resolve(strict=True), Path(receipt['verification']).resolve(strict=True)
    if os.name != 'nt':
        require(source.stat().st_mode & 0o077 == 0 and verification.stat().st_mode & 0o077 == 0,
                'staged tree is not private')
    require(source != verification and not source.is_relative_to(verification) and
            not verification.is_relative_to(source), 'staged trees overlap')
    original = source / 'struvocivil-offline/verify.py'
    patched = verification / 'struvocivil-offline/verify.py'
    require(digest(original) == PINS['original_verifier'] and
            digest(patched) == PINS['patched_verifier'], 'staged verifier hash mismatch')
    a, b = original.stat(), patched.stat()
    require((a.st_dev, a.st_ino) != (b.st_dev, b.st_ino), 'staged verifier shares source inode')
    manifests = [(source / 'SHA256SUMS.final').read_bytes(), (verification / 'SHA256SUMS.final').read_bytes()]
    require(manifests[0] == manifests[1] and
            hashlib.sha256(manifests[0]).hexdigest() == receipt['source_manifest']['manifest_sha256'],
            'staged source manifest mismatch')
    rows = sum_rows(manifests[0])
    require(len(rows) == 881, 'staged native manifest count mismatch')
    for tree in (source, verification):
        require(all(not x.is_symlink() for x in tree.rglob('*')), 'staged symlink')
        actual = {x.relative_to(tree).as_posix() for x in tree.rglob('*') if x.is_file()}
        require(actual == set(rows) | {'SHA256SUMS.final'}, 'staged extra/missing file')
    for name, expected in rows.items():
        require(digest(source / name) == expected, 'staged source member changed: ' + name)
        if name != 'struvocivil-offline/verify.py':
            require(digest(verification / name) == expected, 'staged verification member changed: ' + name)
    return {'source': str(source), 'verification': str(verification), 'entries': len(rows),
            'patched_verifier_sha256': PINS['patched_verifier']}


def preflight(args):
    result = {'candidate': verify_candidate(Path(__file__).resolve().parent, args.candidate_sha256sums_sha256),
              'packet': verify_packet(args.packet), 'payload': verify_payload(args.payload),
              'acl': verify_deb(args.acl, 'acl'),
              'libacl1': verify_deb(args.libacl1, 'libacl1'),
              'patcher': pinned_file(args.patcher, PINS['patcher'])}
    result['schedule'] = check_schedule(args.schedule, expected_sha256=args.schedule_sha256)
    result['staged_copies'] = verify_staged_copies(args.stage_receipt) if args.stage_receipt else 'COPIES_NOT_VERIFIED'
    result['status'] = ('GO_CANDIDATE' if args.schedule is not None and args.stage_receipt else
                        'SCHEDULE_NOT_ADMITTED' if args.schedule is None else 'COPIES_NOT_VERIFIED')
    result['native_ubuntu_qualification'] = 'NOT_RUN'
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('packet', 'payload', 'acl', 'libacl1', 'patcher'):
        p.add_argument('--' + name, required=True, type=Path)
    p.add_argument('--schedule', type=Path)
    p.add_argument('--schedule-sha256')
    p.add_argument('--candidate-sha256sums-sha256', required=True)
    p.add_argument('--stage-receipt', type=Path)
    a = p.parse_args()
    print(json.dumps(preflight(a), indent=2))


if __name__ == '__main__':
    main()
