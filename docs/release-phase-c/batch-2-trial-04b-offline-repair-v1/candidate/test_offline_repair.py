"""Synthetic regression tests only; no cloud, package or native APT execution."""
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest import mock

import offline_preflight as p
import operator_step as o
import stage_verifier as s

HERE = Path(__file__).resolve().parent


class RepairTests(unittest.TestCase):
    def test_cutoff_first_order_and_fail_closed(self):
        path = HERE.parent / 'baseline-1100' / 'cutoff_v2.py'
        spec = importlib.util.spec_from_file_location('historical_cutoff', path)
        cutoff = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cutoff)
        schedule = cutoff.load_schedule(HERE.parent/'baseline-1100'/'schedule.json',
                                        'abe8afcf29c6db6abc5c4fcb8b328b0ae92502ba5ea104378696027dfb074d46')
        now = cutoff.epoch(schedule['start'])
        events = []
        def run(command):
            events.append('timer-create')
            return ''
        with mock.patch.object(cutoff, 'verify_cutoff', return_value={'timer':{'ActiveState':'active'}}):
            cutoff.arm_then_launch(schedule, run, lambda: events.append('acl-launch'), now=now,
                                   persist=lambda proof: events.append('proof-fsync'))
        self.assertEqual(events, ['timer-create', 'proof-fsync', 'acl-launch'])
        events.clear()
        with mock.patch.object(cutoff, 'verify_cutoff', side_effect=ValueError('timer inactive')):
            with self.assertRaisesRegex(ValueError, 'timer inactive'):
                cutoff.arm_then_launch(schedule, run, lambda: events.append('acl-launch'), now=now)
        self.assertEqual(events, ['timer-create'])
        events.clear()
        with mock.patch.object(cutoff, 'verify_cutoff', return_value={}):
            with self.assertRaisesRegex(RuntimeError, 'receipt failure'):
                cutoff.arm_then_launch(schedule, run, lambda: events.append('acl-launch'), now=now,
                                       persist=lambda proof: (_ for _ in ()).throw(RuntimeError('receipt failure')))
        self.assertEqual(events, ['timer-create'])

    def test_baseline_apt_and_conditional_acl_guards_retained(self):
        baseline = HERE.parent/'baseline-1100'
        probe = (baseline/'native_probe_v04b.sh').read_text()
        acl = (baseline/'acl_bootstrap_v04b.py').read_text()
        self.assertLess(probe.index('prep_unit_gate_v3.py'), probe.index('apt-get'))
        self.assertLess(probe.index('cutoff.verify_cutoff') if 'cutoff.verify_cutoff' in probe else probe.index('c.verify_cutoff'), probe.index('apt-get'))
        self.assertIn('update --error-on=any', probe)
        self.assertIn('--simulate --no-download --no-remove --no-install-recommends', probe)
        self.assertNotIn('apt-get install', probe.replace('apt-get --simulate', ''))
        self.assertIn("state == 'missing' and not install_approved", acl)
        self.assertIn("if state == 'installed':", acl)
        self.assertIn('native_acl_probe()', acl)

    def test_historical_patch_and_source_pin(self):
        original = (HERE / 'historical-verify-original.py').read_bytes()
        patched = (HERE / 'historical-verify-patched.py').read_bytes()
        self.assertEqual(hashlib.sha256(original).hexdigest(), p.PINS['original_verifier'])
        self.assertEqual(hashlib.sha256(patched).hexdigest(), p.PINS['patched_verifier'])
        self.assertEqual(p.patch_verifier.patched_bytes(original), patched)
        with self.assertRaisesRegex(ValueError, 'hash mismatch'):
            p.patch_verifier.patched_bytes(original + b'\n')

    def test_missing_and_wrong_patch_fail(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / 'patch.py'
            with self.assertRaisesRegex(ValueError, 'missing or linked'):
                p.pinned_file(path, p.PINS['patcher'])
            path.write_bytes(b'wrong')
            with self.assertRaisesRegex(ValueError, 'wrong SHA'):
                p.pinned_file(path, p.PINS['patcher'])

    def test_wrong_acl_pin_and_version_fail(self):
        with tempfile.TemporaryDirectory() as td:
            wrong = Path(td) / 'acl_2.3.2-1build1.2_amd64.deb'
            wrong.write_bytes(b'wrong')
            with self.assertRaisesRegex(ValueError, 'name/version'):
                p.verify_deb(wrong, 'acl')
            right_name = Path(td) / 'acl_2.3.2-1build1.1_amd64.deb'
            right_name.write_bytes(b'wrong')
            with self.assertRaisesRegex(ValueError, 'wrong SHA'):
                p.verify_deb(right_name, 'acl')

    def test_expired_and_unpinned_schedule_fail(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / 'schedule.json'
            data = {'run':'future-unique-04b','start':'2026-10-30T05:30:00Z',
                    'work_stop':'2026-10-30T06:45:00Z','export_by':'2026-10-30T07:00:00Z',
                    'cleanup_by':'2026-10-30T07:15:00Z','vm_delete':'2026-10-30T07:25:00Z',
                    'absence_by':'2026-10-30T07:30:00Z'}
            path.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, 'not SHA-pinned'):
                p.check_schedule(path)
            h = p.digest(path)
            with self.assertRaisesRegex(ValueError, 'stale'):
                p.check_schedule(path, now=1793350000, expected_sha256=h)
            data['run'] = 'struvocivil-b2i-20261029-04b-v4'
            path.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, 'reused historical run'):
                p.check_schedule(path, now=0, expected_sha256=p.digest(path))

    def test_source_copy_and_hardlink_protection(self):
        with tempfile.TemporaryDirectory() as td:
            src, dst = Path(td)/'source', Path(td)/'verify'
            for tree in (src, dst):
                (tree/'struvocivil-offline').mkdir(parents=True)
                (tree/s.REL).write_bytes((HERE/'historical-verify-original.py').read_bytes())
                (tree/'SHA256SUMS.final').write_text(p.PINS['original_verifier']+'  struvocivil-offline/verify.py\n')
            with self.assertRaisesRegex(ValueError, 'verification copy is source'):
                s.stage(src, src, Path(td)/'same.json')
            real_stat = Path.stat
            source_stat = real_stat(src/s.REL)
            def shared_inode(path, *a, **kw):
                if path == dst/s.REL:
                    return source_stat
                return real_stat(path, *a, **kw)
            with mock.patch.object(Path, 'stat', shared_inode):
                with self.assertRaisesRegex(ValueError, 'share an inode'):
                    s.stage(src, dst, Path(td)/'linked.json')
            self.assertEqual(p.digest(src/s.REL), p.PINS['original_verifier'])

    def test_stage_verified_copy_only(self):
        with tempfile.TemporaryDirectory() as td:
            src, dst = Path(td)/'source', Path(td)/'verify'
            for tree in (src, dst):
                (tree/'struvocivil-offline').mkdir(parents=True)
                (tree/s.REL).write_bytes((HERE/'historical-verify-original.py').read_bytes())
                (tree/'SHA256SUMS.final').write_text(p.PINS['original_verifier']+'  struvocivil-offline/verify.py\n')
            receipt = Path(td)/'receipt.json'
            self.assertEqual(s.stage(src, dst, receipt)['patched_sha256'], p.PINS['patched_verifier'])
            self.assertEqual(p.digest(src/s.REL), p.PINS['original_verifier'])
            self.assertEqual(p.digest(dst/s.REL), p.PINS['patched_verifier'])
            self.assertTrue(receipt.is_file())

    def test_partial_staging_fails(self):
        with tempfile.TemporaryDirectory() as td:
            tree = Path(td)
            (tree/'SHA256SUMS.final').write_text('0'*64+'  absent\n')
            with self.assertRaisesRegex(ValueError, 'coverage mismatch'):
                s.manifest_clean(tree)

    def test_terminal_failure_and_no_retry(self):
        with tempfile.TemporaryDirectory() as td:
            rc = o.capture(td, 'synthetic-failure', [sys.executable, '-c', 'raise SystemExit(7)'])
            self.assertEqual(rc, 7)
            receipt = json.loads((Path(td)/'synthetic-failure.json').read_text())
            self.assertEqual((receipt['status'], receipt['exit']), ('FAIL', 7))
            with self.assertRaisesRegex(ValueError, 'already attempted'):
                o.capture(td, 'synthetic-failure', [sys.executable, '-c', 'pass'])

    def test_cutoff_status_fail_closed(self):
        self.assertEqual(o.assessment(), 'SCHEDULE_NOT_ADMITTED')
        with tempfile.TemporaryDirectory() as td:
            path = Path(td)/'schedule.json'
            data = {'run':'future-unique-04b','start':'2030-10-30T05:30:00Z',
                    'work_stop':'2030-10-30T06:45:00Z','export_by':'2030-10-30T07:00:00Z',
                    'cleanup_by':'2030-10-30T07:15:00Z','vm_delete':'2030-10-30T07:25:00Z',
                    'absence_by':'2030-10-30T07:30:00Z'}
            path.write_text(json.dumps(data))
            self.assertEqual(o.assessment(path, now=1919568000), 'NOT_ATTEMPTED')
            self.assertEqual(o.assessment(path, timer_state='inactive', now=1919568000), 'TIMER_INACTIVE')
            proof = Path(td)/'proof.json'
            proof.write_text(json.dumps({'work_stop_utc':data['work_stop'],
                                         'timer':{'ActiveState':'active','SubState':'waiting'}}))
            self.assertEqual(o.assessment(path, proof, 'active', now=1919568000), 'TIMER_ARMED')
            proof.write_text(json.dumps({'work_stop_utc':'wrong',
                                         'timer':{'ActiveState':'active','SubState':'waiting'}}))
            with self.assertRaisesRegex(ValueError, 'deadline mismatch'):
                o.assessment(path, proof, 'active', now=1919568000)
            self.assertEqual(o.assessment(path, now=1919575000), 'CLEANUP_DUE')

    def test_forbidden_names(self):
        for name in ('../escape', '/absolute', 'C:/drive', 'x\\y', 'x//y'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                p.safe_name(name)


if __name__ == '__main__':
    unittest.main()
