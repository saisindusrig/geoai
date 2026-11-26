"""Portable contract tests. Mocked POSIX metadata is NOT native acceptance."""
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import tarfile
import types
import unittest
from unittest import mock

import repair_layout as r
from gate_update import check

HERE = Path(__file__).resolve().parent

class RepairContracts(unittest.TestCase):
    def test_create_repeat_tamper_and_interruption_mocked_posix(self):
        # Real synthetic bytes, mocked ownership/ACL operations only. No host ACL changes.
        with tempfile.TemporaryDirectory() as td:
            dest=Path(td)/'apt'; acl_state={}; owners={}; linked=set()
            original_lstat=Path.lstat
            def lstat(p,*a,**kw):
                s=original_lstat(p,*a,**kw)
                return types.SimpleNamespace(st_mode=s.st_mode,st_uid=owners.get(str(p),0),st_gid=0,st_nlink=2 if str(p) in linked else s.st_nlink)
            def fake_run(args,**kw):
                p=args[-1]
                if 'setfacl' in args[0]:acl_state[p]=args[1].removeprefix('--set=').replace(',','\n')+'\n'
                return types.SimpleNamespace(stdout=acl_state.get(p,'user::rwx\ngroup::---\nother::---\n'))
            with mock.patch.object(r,'DEST',dest), mock.patch.object(Path,'lstat',lstat), \
                 mock.patch.object(r,'run',side_effect=fake_run), \
                 mock.patch.object(os,'chown',side_effect=lambda p,u,g:owners.update({str(p):u}),create=True), \
                 mock.patch.object(os,'O_NOFOLLOW',0,create=True):
                payload={'install.conf':b'synthetic','repos/index':b'authenticated fixture'}
                r.stage_payload(payload,42)
                before={p.relative_to(dest).as_posix():p.read_bytes() for p in dest.rglob('*') if p.is_file()}
                with mock.patch.object(os,'open',side_effect=AssertionError('repeat must not write')):
                    r.stage_payload(payload,42)
                self.assertEqual(before,{p.relative_to(dest).as_posix():p.read_bytes() for p in dest.rglob('*') if p.is_file()})
                linked.add(str(dest/'repos/index'))
                with self.assertRaisesRegex(ValueError,'hardlinked'):r.stage_payload(payload,42)
                linked.clear()
                (dest/'repos/index').write_bytes(b'tampered')
                with self.assertRaisesRegex(ValueError,'content mismatch'):r.stage_payload(payload,42)
                (dest/'repos/index').write_bytes(payload['repos/index'])
                (dest/'unexpected').write_bytes(b'preserve')
                with self.assertRaisesRegex(ValueError,'entries'):r.stage_payload(payload,42)
                self.assertEqual((dest/'unexpected').read_bytes(),b'preserve')
                interrupted=Path(td)/'interrupted';interrupted.mkdir()
                with mock.patch.object(r,'DEST',interrupted):
                    with self.assertRaisesRegex(ValueError,'entries'):r.stage_payload(payload,42)

    def test_inventory_coverage(self):
        p = HERE/'apt-inputs.json'
        rows = r.load_inventory(p,r.digest(p.read_bytes()))
        self.assertTrue(any(x['path'].endswith('/InRelease') for x in rows))
        self.assertEqual(sum(x['path'].endswith('.gpg') for x in rows),3)
        self.assertTrue(any(x['path'].startswith('solver/cache/archives/') for x in rows))

    def test_inventory_bad_hash(self):
        with self.assertRaisesRegex(ValueError,'hash mismatch'):
            r.load_inventory(HERE/'apt-inputs.json','0'*64)

    def test_unexpected_paths(self):
        for name in ('../secret','/etc/shadow','repos/../secret','repos//file','repos\\file','C:/secret'):
            with self.subTest(name=name), self.assertRaises(ValueError): r.relative(name)
        self.assertFalse(r.allowed('target-preflight/status'))
        self.assertFalse(r.allowed('solver/status'))

    def test_acl_least_privilege(self):
        self.assertEqual(r.acl(None,42,False),'user::rw-,user:42:r--,group::---,mask::r--,other::---')
        self.assertEqual(r.acl(None,42,True),'user::rwx,user:42:r-x,group::---,mask::r-x,other::---')
        self.assertNotIn('default',r.acl(None,42,True))

    def test_explicit_real_status_and_no_host_sources(self):
        cfg = r.config(r.DEST)
        self.assertEqual(cfg.count('Dir::State::status "/var/lib/dpkg/status";'),1)
        self.assertIn('APT::Sandbox::User "_apt";',cfg)
        for key in ('parts','sourceparts','preferencesparts','trustedparts'):
            self.assertIn(f'Dir::Etc::{key} "{r.DEST.as_posix()}/empty";',cfg)
        for bad in ('trusted=yes','AllowUnauthenticated','Allow-Insecure','http:','https:', 'Check-Valid-Until', 'Check-Date', 'DPkg::Pre-Invoke'):
            self.assertNotIn(bad,cfg)
        self.assertNotIn('solver/status',cfg)

    def test_pins_and_timesyncd_not_requested(self):
        self.assertEqual(len(r.PINS),6)
        self.assertIn('redis-server=6:7.4.8-1rl1~noble1',r.PINS)
        self.assertIn('postgresql-17=17.11-1.pgdg24.04+2',r.PINS)
        self.assertIn('postgresql-17-postgis-3=3.6.4+dfsg-2.pgdg24.04+1',r.PINS)
        self.assertFalse(any('chrony' in x or 'timesyncd' in x for x in r.PINS))

    def test_external_or_insecure_sources_rejected(self):
        for text in ('deb https://example.invalid noble main','deb [trusted=yes] file:/tmp noble main',''):
            with self.assertRaisesRegex(ValueError,'five approved'): r.sources(text,r.DEST)

    def test_archived_signed_sources_legitimate_control(self):
        archive=HERE.parent/'batch-2-cleanup/transfer-payload.tar'
        with tarfile.open(archive) as outer:
            with tarfile.open(fileobj=outer.extractfile('native/struvocivil-apt-fix-final-20261028.tar.gz'),mode='r|gz') as inner:
                for member in inner:
                    if member.name=='struvocivil-apt-fix-20261028/sources.list':
                        data=inner.extractfile(member).read();break
                else:self.fail('archived source list missing')
        record=next(x for x in json.loads((HERE/'apt-inputs.json').read_text())['files'] if x['path']=='sources.list')
        self.assertEqual(r.digest(data),record['sha256'])
        rebased=r.sources(data.decode(),r.DEST)
        self.assertEqual(len(rebased.splitlines()),5)
        self.assertNotIn(r.OLD,rebased)
        self.assertEqual(rebased.count('signed-by='),5)
        with self.assertRaises(ValueError):r.sources(data.decode().replace('by-hash=no','trusted=yes'),r.DEST)

    def test_symlink_and_special_file_rejected_mock(self):
        for mode in (stat.S_IFLNK|0o777,stat.S_IFIFO|0o600):
            with mock.patch.object(Path,'lstat',return_value=types.SimpleNamespace(st_mode=mode)):
                with self.assertRaises(ValueError):r.checked_path(Path('/synthetic'),'repos')

    def test_untrusted_ownership_rejected_mock(self):
        for uid,mode in ((1000,0o700),(0,0o777)):
            fake=types.SimpleNamespace(st_uid=uid,st_mode=stat.S_IFDIR|mode)
            with mock.patch.object(Path,'lstat',return_value=fake):
                with self.assertRaisesRegex(ValueError,'ownership/mode'):
                    r.checked_path(Path('/synthetic'),'repos',True)

    def test_subprocess_failure_propagates(self):
        with mock.patch.object(r.subprocess,'run',side_effect=subprocess.CalledProcessError(1,['getfacl'])):
            with self.assertRaises(subprocess.CalledProcessError):r.run(['getfacl'])

    def test_windows_cannot_apply(self):
        with mock.patch.object(r.sys,'platform','win32'):
            with self.assertRaisesRegex(ValueError,'Linux root'):r.apply('/synthetic',[])

    def test_exit_zero_root_fallback_is_rejected(self):
        with self.assertRaises(ValueError):
            check("Reading package lists... Done\nW: Download is performed unsandboxed as root ... couldn't be accessed by user '_apt'. - pkgAcquire::Run (13: Permission denied)",0)
        check('Reading package lists... Done',0)
        with self.assertRaises(ValueError):check('Reading package lists... Done',1)
        with self.assertRaises(ValueError):check('',0)

    def test_optimized_validation(self):
        code='import repair_layout as r\ntry:r.relative("../escape")\nexcept ValueError:raise SystemExit(0)\nraise SystemExit(8)'
        result=subprocess.run([sys.executable,'-O','-B','-c',code],cwd=HERE,capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)

if __name__ == '__main__': unittest.main()
