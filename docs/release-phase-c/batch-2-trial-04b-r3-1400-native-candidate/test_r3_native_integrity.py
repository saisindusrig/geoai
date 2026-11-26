"""Synthetic fail-closed checks of the unchanged native cache-closure gate."""

import contextlib
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

import acl_bootstrap_v04b as bootstrap
import cache_closure_v04b as closure
import repair_layout


HERE = Path(__file__).resolve().parent


class NativeCacheContract(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.cache = self.root / 'cache'
        self.cache.mkdir()
        self.records = []
        for i in range(169):
            name = f'p{i:03d}'
            path = self.cache / f'{name}_1_amd64.deb'
            data = f'cached-package-{i}'.encode()
            path.write_bytes(data)
            self.records.append({
                'path': 'solver/cache/archives/' + path.name,
                'size': len(data),
                'sha256': hashlib.sha256(data).hexdigest(),
            })
        self.log = self.root / 'simulation.log'
        self.log.write_text('Inst p000 (1 origin [amd64])\n'
                            '0 upgraded, 1 newly installed, 0 to remove and '
                            '0 not upgraded.\n')
        self.exit_file = self.root / 'simulation.exit'
        self.exit_file.write_text('0\n')
        self.baseline = self.root / 'packages.before.tsv'
        self.baseline.write_text('')

    def run_gate(self, identity=None, snapshot=None):
        def fake_identity(command):
            if identity is not None:
                return identity(command)
            name = Path(command[-1]).name.split('_', 1)[0]
            return name + '\t1\tamd64'

        with mock.patch.object(repair_layout, 'load_inventory', return_value=self.records), \
             mock.patch.object(repair_layout, 'checked_path',
                               side_effect=lambda _dest, name, _regular: self.cache / Path(name).name), \
             mock.patch.object(repair_layout, 'PINS', ('p000=1',)), \
             mock.patch.object(bootstrap, 'snapshot', return_value={} if snapshot is None else snapshot), \
             mock.patch.object(bootstrap, 'run', side_effect=fake_identity) as query, \
             mock.patch.object(sys, 'argv', ['closure', '--log', str(self.log),
                                             '--exit-file', str(self.exit_file),
                                             '--baseline', str(self.baseline)]), \
             contextlib.redirect_stdout(io.StringIO()) as output:
            closure.main()
            return json.loads(output.getvalue()), query.call_count

    def test_exact_pins_and_all_169_records(self):
        self.assertEqual(hashlib.sha256((HERE / 'cache_closure_v04b.py').read_bytes()).hexdigest(),
                         '134a7b580f69d3ef05a81195939fd89840e325d151bd572fb2c253e3e76d613b')
        self.assertEqual(hashlib.sha256((HERE / 'apt-inputs.json').read_bytes()).hexdigest(),
                         '6a7daade208534d5193735be1b020d041b3d5b3bcef2aa26bd1ab89daeb37db7')
        actual = repair_layout.load_inventory(HERE / 'apt-inputs.json',
                         '6a7daade208534d5193735be1b020d041b3d5b3bcef2aa26bd1ab89daeb37db7')
        self.assertEqual(sum(x['path'].startswith('solver/cache/archives/') for x in actual), 169)
        result, queries = self.run_gate()
        self.assertEqual(queries, 169)
        self.assertEqual(result['status'], 'CACHE_CLOSURE_PASS_REQUIRES_OWNER_OPERATION_REVIEW')
        self.assertEqual([(x['package'], x['version']) for x in result['operations']], [('p000', '1')])

    def test_last_record_hash_or_size_mismatch_stops(self):
        last = self.cache / 'p168_1_amd64.deb'
        last.write_bytes(b'tampered')
        with self.assertRaisesRegex(ValueError, 'cache hash/size mismatch'):
            self.run_gate()
        last.write_bytes(b'cached-package-168')
        self.records[-1]['size'] += 1
        with self.assertRaisesRegex(ValueError, 'cache hash/size mismatch'):
            self.run_gate()

    def test_missing_cache_record_stops(self):
        (self.cache / 'p168_1_amd64.deb').unlink()
        with self.assertRaises(FileNotFoundError):
            self.run_gate()

    def test_dpkg_deb_identity_error_stops(self):
        with self.assertRaisesRegex(ValueError, 'bad cache identity'):
            self.run_gate(identity=lambda _command: 'p000\t1\tarm64')
        with self.assertRaisesRegex(ValueError, 'missing/ambiguous cached selection'):
            self.run_gate(identity=lambda command:
                          ('wrong' if Path(command[-1]).name.startswith('p000_')
                           else Path(command[-1]).name.split('_', 1)[0]) + '\t1\tamd64')
        def failed_query(_command):
            raise RuntimeError('dpkg-deb failed')
        with self.assertRaisesRegex(RuntimeError, 'dpkg-deb failed'):
            self.run_gate(identity=failed_query)

    def test_duplicate_selected_identity_stops(self):
        def duplicate(command):
            name = Path(command[-1]).name.split('_', 1)[0]
            return ('p000' if name == 'p001' else name) + '\t1\tamd64'
        with self.assertRaisesRegex(ValueError, 'missing/ambiguous cached selection'):
            self.run_gate(identity=duplicate)

    def test_bad_simulation_exit_and_package_drift_stop(self):
        self.exit_file.write_text('1\n')
        with self.assertRaisesRegex(ValueError, 'simulation failed'):
            self.run_gate()
        self.exit_file.write_text('0\n')
        with self.assertRaisesRegex(ValueError, 'package baseline changed'):
            self.run_gate(snapshot={('chrony', 'amd64'): ('4.5', 'install ok installed')})

    def test_post_closure_evidence_order_is_retained(self):
        script = (HERE / 'native_probe_v04b.sh').read_text()
        self.assertLess(script.index('cache_closure_v04b.py'),
                        script.index('packages.after.tsv'))
        self.assertLess(script.index('packages.after.tsv'),
                        script.index('sha256sum -c "$E/status.before.sha256"'))
        self.assertLess(script.index('sha256sum -c "$E/status.before.sha256"'),
                        script.index('chrony.after.active'))
        self.assertIn('cmp "$E/chrony.before.sha256" "$E/chrony.after.sha256"', script)


if __name__ == '__main__':
    unittest.main()
