"""Windows-safe tests of the verifier overlay. No package install or cloud access."""
import ast
import hashlib
import os
import pathlib
from pathlib import Path
import stat
import subprocess
import sys
import tarfile
import tempfile
import types
from unittest import TestCase, mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from patch_verifier import ORIGINAL_SHA256, patch_file, patched_bytes
from build_install_config import build, write

ARCHIVE = Path(__file__).resolve().parents[1] / 'batch-2-cleanup' / 'transfer-payload.tar'

def original_verifier():
    with tarfile.open(ARCHIVE) as outer:
        with tarfile.open(fileobj=outer.extractfile('native/struvocivil-apt-fix-final-20261028.tar.gz'), mode='r|gz') as inner:
            for member in inner:
                if member.name == 'struvocivil-apt-fix-20261028/struvocivil-offline/verify.py':
                    return inner.extractfile(member).read()
    raise AssertionError('verifier absent')

class TestVerifierOverlay(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = original_verifier()

    def test_original_pin_and_single_change(self):
        self.assertEqual(hashlib.sha256(self.original).hexdigest(), ORIGINAL_SHA256)
        result = patched_bytes(self.original)
        self.assertIn(b"env['TMPDIR']=td", result)
        self.assertIn(b"dir='/tmp'", result)
        self.assertIn(b"subprocess.run(['gpgv'", result)
        self.assertIn(b"require(h==x['sha256']", result)
        self.assertFalse(any(isinstance(n, ast.Assert) for n in ast.walk(ast.parse(result))))
        self.assertIn(b"print('PASS:',len(manifest)", result)

    def test_mismatch_fails_without_touching_file(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / 'verify.py'
            path.write_bytes(self.original + b'\n# changed\n')
            with self.assertRaisesRegex(ValueError, 'hash mismatch'):
                patch_file(path)
            self.assertEqual(path.read_bytes(), self.original + b'\n# changed\n')
            self.assertFalse(path.with_name('verify.py.new').exists())

    def test_private_temp_and_failure_propagation_with_synthetic_package(self):
        patched = patched_bytes(self.original).decode()
        tree = ast.parse(patched)
        function = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'private_dpkg_fields')
        scope = dict(tempfile=tempfile, os=os, stat=__import__('stat'), pathlib=pathlib, subprocess=subprocess)
        # Adapt only Linux /tmp and POSIX uid/mode checks for a Windows synthetic run.
        source = ast.get_source_segment(patched,function)
        source = source.replace("dir='/tmp'",'dir=None')
        source = source.replace("require(stat.S_ISDIR(s.st_mode) and stat.S_IMODE(s.st_mode)==0o700 and s.st_uid==os.getuid(), 'unsafe private temporary directory')", "require(pathlib.Path(td).is_dir(), 'missing temp')")
        scope['require'] = lambda condition,message: None if condition else (_ for _ in ()).throw(RuntimeError(message))
        exec(compile(source, 'synthetic-helper', 'exec'), scope)
        package = Path('synthetic.deb')
        def fake(args, **kwargs):
            self.assertEqual(args[0:2], ['dpkg-deb', '--show'])
            td = Path(kwargs['env']['TMPDIR'])
            self.assertTrue(td.is_dir())
            self.assertEqual(kwargs['env']['TMPDIR'],str(td))
            self.assertNotIn('write-probe', [p.name for p in td.iterdir()])
            return 'synthetic 1.0 all'
        with mock.patch.dict(os.environ, {'TMPDIR': r'Z:\untrusted-readonly'}, clear=False), mock.patch.object(subprocess,'check_output',side_effect=fake):
            self.assertEqual(scope['private_dpkg_fields'](package),['synthetic','1.0','all'])
        with mock.patch.object(subprocess,'check_output',side_effect=subprocess.CalledProcessError(2,['dpkg-deb'])):
            with self.assertRaises(subprocess.CalledProcessError):
                scope['private_dpkg_fields'](package)

    def test_copy_patch_and_original_preservation(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / 'verify.py'
            path.write_bytes(self.original)
            new_sha = patch_file(path)
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),new_sha)
            self.assertFalse(path.with_name('verify.py.new').exists())
            self.assertEqual(hashlib.sha256(self.original).hexdigest(),ORIGINAL_SHA256)

    def test_unsafe_temp_and_failed_patching(self):
        patched = patched_bytes(self.original).decode()
        function = next(n for n in ast.parse(patched).body if isinstance(n,ast.FunctionDef) and n.name=='private_dpkg_fields')
        source = ast.get_source_segment(patched,function).replace("dir='/tmp'",'dir=None')
        unsafe_os = types.SimpleNamespace(
            stat=lambda *args,**kwargs: types.SimpleNamespace(st_mode=stat.S_IFDIR|0o777,st_uid=42),
            getuid=lambda: 42)
        def require(condition,message):
            if not condition: raise RuntimeError(message)
        scope=dict(tempfile=tempfile,os=unsafe_os,stat=stat,pathlib=pathlib,subprocess=subprocess,require=require)
        exec(compile(source,'synthetic-unsafe-temp','exec'),scope)
        with self.assertRaisesRegex(RuntimeError,'unsafe private temporary directory'):
            scope['private_dpkg_fields'](Path('synthetic.deb'))
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'verify.py';p.write_bytes(self.original)
            p.with_name('verify.py.new').write_text('existing evidence')
            with self.assertRaises(FileExistsError):patch_file(p)
            self.assertEqual(p.read_bytes(),self.original)
            self.assertEqual(p.with_name('verify.py.new').read_text(),'existing evidence')

    def test_optimized_python_rejects_invalid_package(self):
        code="""import ast,sys
sys.path.insert(0,sys.argv[1])
from patch_verifier import patched_bytes
s=patched_bytes(bytes.fromhex(sys.argv[2])).decode()
t=ast.parse(s)
assertions=[n for n in ast.walk(t) if isinstance(n,ast.Assert)]
if assertions:raise RuntimeError('assert survived')
f=next(n for n in t.body if isinstance(n,ast.FunctionDef) and n.name=='require')
scope={}
exec(compile(ast.Module(body=[f],type_ignores=[]),'require-only','exec'),scope)
try:scope['require'](False,'synthetic bad package hash')
except RuntimeError:sys.exit(0)
sys.exit(7)
"""
        result=subprocess.run([sys.executable,'-O','-c',code,str(Path(__file__).resolve().parent),self.original.hex()],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_install_config_binds_real_status_and_local_sources(self):
        with tempfile.TemporaryDirectory() as td:
            w=Path(td);(w/'solver').mkdir()
            suites=['noble-pgdg','noble','noble-updates','noble','noble-security']
            for i in range(5):
                (w/f'key{i}.gpg').write_bytes(b'synthetic')
                (w/f'repo{i}').mkdir()
            (w/'sources.list').write_text(''.join(f'deb [arch=amd64 by-hash=no signed-by={(w/f"key{i}.gpg").as_posix()}] file:{(w/f"repo{i}").as_posix()} {suite} main\n' for i,suite in enumerate(suites)))
            (w/'preferences').write_text('Package: systemd-timesyncd\nPin: version *\nPin-Priority: -1\n')
            (w/'apt.conf').write_text(f'Dir::Etc::sourcelist "{(w / "sources.list").as_posix()}";\nDir::Etc::preferences "{(w / "preferences").as_posix()}";\nDir::State::status "{(w / "solver/status").as_posix()}";\n')
            result=build(w)
            self.assertIn('Dir::State::status "/var/lib/dpkg/status";',result)
            self.assertNotIn((w/'solver/status').as_posix(),result)
            target=write(w)
            self.assertEqual(target.read_text(),result)
            with self.assertRaises(FileExistsError):write(w)
            (w/'sources.list').write_text((w/'sources.list').read_text().replace('file:'+str((w/'repo0').as_posix()),'https://untrusted.example'))
            with self.assertRaisesRegex(ValueError,'local file sources'):build(w)
