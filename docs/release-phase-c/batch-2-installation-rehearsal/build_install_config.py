"""Generate a separate APT config that uses the real target dpkg status.

Data-only preparation. This module never invokes APT or installs packages.
"""
import argparse
import os
from pathlib import Path
import re

def build(work):
    work = Path(work).resolve(strict=True)
    source = work / 'apt.conf'
    sources = work / 'sources.list'
    prefs = work / 'preferences'
    if any(not p.is_file() or p.is_symlink() for p in (source, sources, prefs)):
        raise ValueError('missing or linked local APT input')
    lines = [line.strip() for line in sources.read_text().splitlines() if line.strip()]
    pattern = re.compile(r'deb \[arch=amd64 by-hash=no signed-by=([^\]]+)\] file:([^ ]+) (noble(?:-updates|-security|-pgdg)?) ([a-z ]+)')
    matches = [pattern.fullmatch(line) for line in lines]
    if len(lines) != 5 or any(match is None for match in matches):
        raise ValueError('expected exactly five authenticated local file sources')
    if {m.group(3) for m in matches} != {'noble', 'noble-updates', 'noble-security', 'noble-pgdg'}:
        raise ValueError('unexpected source suites')
    for match in matches:
        key, repo = (Path(match.group(i)) for i in (1, 2))
        if any('..' in path.parts or not path.is_absolute() or not path.is_relative_to(work) or path.is_symlink() for path in (key, repo)):
            raise ValueError('unsafe local source')
        if not key.is_file() or not repo.is_dir() or not key.resolve().is_relative_to(work) or not repo.resolve().is_relative_to(work):
            raise ValueError('missing or escaped local source')
    pref = prefs.read_text()
    if 'Package: systemd-timesyncd\nPin: version *\nPin-Priority: -1' not in pref:
        raise ValueError('chrony conflict guard absent')
    config = source.read_text()
    status_line = 'Dir::State::status "' + (work / 'solver/status').as_posix() + '";'
    if config.count(status_line) != 1 or config.count('Dir::State::status ') != 1:
        raise ValueError('isolated status binding absent or ambiguous')
    if 'Dir::Etc::sourcelist "' + sources.as_posix() + '";' not in config or 'Dir::Etc::preferences "' + prefs.as_posix() + '";' not in config:
        raise ValueError('local APT source/preference binding absent')
    for unsafe in ('AllowUnauthenticated', 'Allow-Insecure', 'Check-Valid-Until "false"', 'Check-Date "false"'):
        if unsafe in config:
            raise ValueError('unsafe APT option')
    result = config.replace(status_line, 'Dir::State::status "/var/lib/dpkg/status";')
    if result.count('Dir::State::status "/var/lib/dpkg/status";') != 1:
        raise ValueError('real dpkg status binding failed')
    return result

def write(work):
    work = Path(work).resolve(strict=True)
    result = build(work)
    target = work / 'install.conf'
    descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, 'w') as handle:
        handle.write(result)
        handle.flush()
        os.fsync(handle.fileno())
    return target

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('fresh_native_work_directory', type=Path)
    args = parser.parse_args()
    print('INSTALL_CONFIG', write(args.fresh_native_work_directory))
