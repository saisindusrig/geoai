"""Read-only closure gate; run only after native signature/update acceptance."""
import argparse
import json
from pathlib import Path
import re
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import acl_bootstrap_v04b as b
import repair_layout as r

def selections(text, rows):
    b.require(not re.search(r'(?im)^\s*[WE]:|warning|unsandboxed|permission denied|^Remv ', text),
              'simulation warning or removal')
    selected = {}
    for line in text.splitlines():
        if not line.startswith('Inst '):
            continue
        match = re.fullmatch(r'Inst ([a-z0-9+.-]+)(?::amd64)? \(([^ ]+) .+\)(?: \[\])?', line)
        b.require(match is not None, 'unexpected Inst syntax or upgrade')
        name, version = match.groups()
        b.require(name not in ('chrony', 'systemd-timesyncd') and name not in selected,
                  'forbidden or duplicate selection')
        b.require(not any(k[0] == name and v[1].split()[-1] != 'not-installed'
                          for k, v in rows.items()), 'existing/residual package operation')
        selected[name] = version
    summary = re.findall(r'(?m)^(\d+) upgraded, (\d+) newly installed, (\d+) to remove and \d+ not upgraded\.$', text)
    b.require(len(summary) == 1 and summary[0] == ('0', str(len(selected)), '0'),
              'missing/inconsistent simulation summary')
    return selected

def main():
    p = argparse.ArgumentParser()
    p.add_argument('--log', type=Path, required=True)
    p.add_argument('--exit-file', type=Path, required=True)
    p.add_argument('--baseline', type=Path, required=True)
    a = p.parse_args()
    b.require(a.exit_file.read_text().strip() == '0', 'simulation failed')
    baseline = b.inventory(a.baseline.read_text())
    b.require(b.snapshot() == baseline, 'package baseline changed')
    selected = selections(a.log.read_text(), baseline)
    for pin in r.PINS:
        name, version = pin.split('=', 1)
        b.require(selected.get(name) == version or b.classify(baseline, name, version) == 'installed',
                  'exact root pin not satisfied')
    inv = r.load_inventory(Path(__file__).with_name('apt-inputs.json'),
                          '6a7daade208534d5193735be1b020d041b3d5b3bcef2aa26bd1ab89daeb37db7')
    cache = {}
    for record in inv:
        if not record['path'].startswith('solver/cache/archives/'):
            continue
        path = r.checked_path(r.DEST, record['path'], True)
        data = path.read_bytes()
        b.require(len(data) == record['size'] and r.digest(data) == record['sha256'], 'cache hash/size mismatch')
        identity = b.run(['/usr/bin/dpkg-deb', '--show',
                         '--showformat=${Package}\t${Version}\t${Architecture}', str(path)]).split('\t')
        b.require(len(identity) == 3 and identity[2] in ('amd64', 'all'), 'bad cache identity')
        cache.setdefault(tuple(identity[:2]), []).append(record)
    evidence = []
    for name, version in sorted(selected.items()):
        matches = cache.get((name, version), [])
        b.require(len(matches) == 1, 'missing/ambiguous cached selection: ' + name + '=' + version)
        evidence.append({'package': name, 'version': version, **matches[0]})
    print(json.dumps({'status': 'CACHE_CLOSURE_PASS_REQUIRES_OWNER_OPERATION_REVIEW',
                      'operations': evidence}, indent=2))

if __name__ == '__main__':
    main()
