import hashlib
import contextlib
import io
from pathlib import Path
import tempfile
import subprocess
import unittest
from unittest import mock
import acl_bootstrap_v04b as b
import cache_closure_v04b as c
import repair_layout as r

class Trial04B(unittest.TestCase):
    def row(self, status='install ok installed', version=b.VERSION, arch='amd64'):
        return {('acl', arch): (version, status)}

    def test_missing_and_installed(self):
        self.assertEqual(b.classify({}, 'acl', b.VERSION), 'missing')
        for status in ('install ok installed', 'hold ok installed'):
            self.assertEqual(b.classify(self.row(status), 'acl', b.VERSION), 'installed')

    def test_partial_and_error_states(self):
        for state in ('unpacked', 'half-installed', 'half-configured', 'triggers-awaited', 'triggers-pending'):
            self.assertEqual(b.classify(self.row('install ok '+state), 'acl', b.VERSION), 'partial')
        self.assertEqual(b.classify(self.row('install reinstreq installed'), 'acl', b.VERSION), 'partial')
        self.assertEqual(b.classify(self.row('deinstall ok installed'), 'acl', b.VERSION), 'partial')

    def test_residual_and_mismatch(self):
        for state in ('config-files', 'not-installed'):
            self.assertEqual(b.classify(self.row('deinstall ok '+state), 'acl', b.VERSION), 'residual')
        for rows in (self.row(version='9'), self.row(arch='arm64'),
                     {**self.row(), **self.row(arch='i386')}):
            self.assertEqual(b.classify(rows, 'acl', b.VERSION), 'mismatched')

    def test_inventory_query_is_fail_closed(self):
        with mock.patch.object(b, 'run', side_effect=RuntimeError('query failure')):
            with self.assertRaises(RuntimeError): b.snapshot()
        for text in ('acl\tamd64\t1', 'acl\tamd64\t1\tbad',
                     'acl\tamd64\t1\tinstall ok installed\n'*2):
            with self.assertRaises(ValueError): b.inventory(text)
        output=io.StringIO()
        with mock.patch.object(b.subprocess,'run',return_value=subprocess.CompletedProcess(
                ['dpkg'],2,stdout='partial operation evidence',stderr='failure evidence')), \
                contextlib.redirect_stdout(output),contextlib.redirect_stderr(output):
            with self.assertRaises(subprocess.CalledProcessError): b.run(['dpkg'])
        self.assertIn('partial operation evidence',output.getvalue())
        self.assertIn('failure evidence',output.getvalue())

    def test_exact_dependencies(self):
        rows = {('libacl1','amd64'):(b.VERSION,'install ok installed'),
                ('libc6','amd64'):('2.39','install ok installed')}
        b.validate_dependencies(rows, lambda *args: True)
        with self.assertRaises(ValueError): b.validate_dependencies(rows, lambda *args: False)
        for value in [('2.3.2-1','install ok installed'), (b.VERSION,'install ok unpacked')]:
            with self.assertRaises(ValueError):
                b.validate_dependencies({**rows, ('libacl1','amd64'):value}, lambda *args: True)

    def test_hash_rejection(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'fixture';p.write_bytes(b'fixture')
            b.approved_bytes(p,hashlib.sha256(b'fixture').hexdigest())
            with self.assertRaises(ValueError): b.approved_bytes(p,b.PINS['acl'])

    def test_only_acl_may_change(self):
        baseline={('chrony','amd64'):('1','install ok installed')}
        b.unchanged_except_acl(baseline,{**baseline, **self.row()})
        with self.assertRaises(ValueError): b.unchanged_except_acl(baseline,self.row())
        with self.assertRaises(ValueError): b.unchanged_except_acl({},self.row('install ok unpacked'))

    def test_closure_rejects_upgrade_warning_removal_or_missing_summary(self):
        good='Inst foo (1.0 origin [amd64])\n0 upgraded, 1 newly installed, 0 to remove and 0 not upgraded.\n'
        self.assertEqual(c.selections(good,{}),{'foo':'1.0'})
        for text in (good.replace('foo (','foo [0.9] ('), good+'W: warning',
                     good+'Remv bar\n',good.splitlines()[0],good.replace('foo','chrony')):
            with self.assertRaises(ValueError): c.selections(text,{})
        with self.assertRaises(ValueError):
            c.selections(good,{('foo','amd64'):('1.0','install ok installed')})

    def test_relocation_is_only_layout_source_change(self):
        here=Path(__file__).resolve().parent
        old=(here.parent/'batch-2-apt-security-repair/repair_layout.py').read_bytes()
        self.assertEqual((here/'repair_layout.py').read_bytes(),old.replace(
            b'/srv/struvocivil-apt-b2i-20261029-02',b'/srv/struvocivil-apt-b2i-20261031-04b-r3-1400'))
        self.assertEqual(r.DEST.as_posix(),'/srv/struvocivil-apt-b2i-20261031-04b-r3-1400')

if __name__ == '__main__': unittest.main()
