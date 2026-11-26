"""Read-only replay of the pinned, captured 77-operation APT simulation."""

import collections
import hashlib
from pathlib import Path, PurePosixPath
import re
import tarfile
import unittest
from urllib.parse import unquote

import acl_bootstrap_v04b as bootstrap
import cache_closure_v04b as closure
import gate_update
import repair_layout


ARCHIVE = Path(__file__).with_name('CAPTURED-R2-EVIDENCE.tgz')
ARCHIVE_SHA256 = '4352d4549595c3867393b77786b948819b183dd4dc8e554fc3ee708b328b5c02'
LOG_SHA256 = '360fade8740eb61d2a2380a4627431e6abeb3f3f450de5d365d5ec668bad5f1e'
BASELINE_SHA256 = 'd1a59cf8aa3540d4118df2eef343239563e44970c3c048e14b581403d3f86c1e'
INPUTS_SHA256 = '6a7daade208534d5193735be1b020d041b3d5b3bcef2aa26bd1ab89daeb37db7'
PREFIX = 'struvocivil-evidence-b2i-20261030-04b-r2-1400-apt/'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def captured():
    with tarfile.open(ARCHIVE, 'r:gz') as archive:
        members = archive.getmembers()
        names = [member.name for member in members]
        if len(names) != 100 or len(names) != len(set(names)):
            raise ValueError('unexpected/duplicate evidence members')
        for member in members:
            path = PurePosixPath(member.name)
            if (path.is_absolute() or '..' in path.parts or
                    not (member.isfile() or member.isdir()) or member.size > 1_000_000):
                raise ValueError('unsafe evidence member')

        def read(name):
            member = archive.getmember(PREFIX + name)
            if not member.isfile():
                raise ValueError('expected regular evidence file: ' + name)
            return archive.extractfile(member).read()

        return {name: read(name) for name in
                ('simulation.log', 'simulation.exit', 'apt-update.log', 'apt-update.exit',
                 'packages.before.tsv', 'cache-closure.json')}


class CapturedSimulationReplay(unittest.TestCase):
    def test_archive_and_exact_failure_provenance(self):
        self.assertEqual(digest(ARCHIVE.read_bytes()), ARCHIVE_SHA256)
        files = captured()
        self.assertEqual(digest(files['simulation.log']), LOG_SHA256)
        self.assertEqual(digest(files['packages.before.tsv']), BASELINE_SHA256)
        self.assertEqual(files['simulation.exit'].strip(), b'0')
        self.assertEqual(files['apt-update.exit'].strip(), b'0')
        gate_update.check(files['apt-update.log'].decode('utf-8'), 0)
        self.assertEqual(files['cache-closure.json'], b'')
        log = files['simulation.log'].decode('utf-8')
        lines = [line for line in log.splitlines() if line.startswith('Inst ')]
        self.assertEqual(len(lines), 77)
        self.assertEqual(sum(line.endswith(' []') for line in lines), 1)
        self.assertEqual(sum(re.fullmatch(
            r'Inst ([a-z0-9+.-]+)(?::amd64)? \(([^ ]+) .+\)', line) is None
            for line in lines), 1)
        self.assertIn('0 upgraded, 77 newly installed, 0 to remove and '
                      '1 not upgraded.', log)

    def test_all_77_selections_match_pinned_cache_index(self):
        files = captured()
        baseline = bootstrap.inventory(files['packages.before.tsv'].decode('utf-8'))
        selected = closure.selections(files['simulation.log'].decode('utf-8'), baseline)
        self.assertEqual(len(selected), 77)
        for pin in repair_layout.PINS:
            name, version = pin.split('=', 1)
            self.assertTrue(selected.get(name) == version or
                            bootstrap.classify(baseline, name, version) == 'installed', pin)

        inventory = repair_layout.load_inventory(
            Path(__file__).with_name('apt-inputs.json'), INPUTS_SHA256)
        cache = collections.defaultdict(list)
        for record in inventory:
            if not record['path'].startswith('solver/cache/archives/'):
                continue
            filename = unquote(PurePosixPath(record['path']).name)
            parts = filename[:-4].rsplit('_', 2)
            self.assertEqual(len(parts), 3)
            self.assertIn(parts[2], ('amd64', 'all'))
            cache[(parts[0], parts[1])].append(record)
        for key in selected.items():
            self.assertEqual(len(cache.get(key, ())), 1, key)


if __name__ == '__main__':
    unittest.main()
