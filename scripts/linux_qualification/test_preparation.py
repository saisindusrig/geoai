"""Local preparation tests only: no app imports, sockets, services or installs."""
import ast,hashlib,importlib.util,json,os,sys,tempfile,unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'docs/release-phase-c/linux-application-bundle'
OUT.mkdir(exist_ok=True)
WORK=Path(tempfile.mkdtemp(prefix='preparation-',dir=OUT))
def audit(event,args):
    if event in {'socket.connect','socket.bind','subprocess.Popen','os.system','sqlite3.connect'}:raise RuntimeError('Local preparation is offline')
    if event=='open' and isinstance(args[0],(str,bytes,os.PathLike)):
        p=Path(os.fsdecode(args[0])).resolve()
        if p.name.startswith('.env') or p.name=='dev.db' or p.is_relative_to(ROOT/'backend/storage'):raise RuntimeError('Protected input')
sys.addaudithook(audit)
spec=importlib.util.spec_from_file_location('linux_trial_runner',Path(__file__).with_name('runner.py'))
runner=importlib.util.module_from_spec(spec);spec.loader.exec_module(runner)

class Preparation(unittest.TestCase):
    def test_all_suite_files_parse(self):
        for path in Path(__file__).parent.glob('*.py'):ast.parse(path.read_text())
    def test_default_cli_does_not_execute(self):
        tree=ast.parse(Path(__file__).with_name('runner.py').read_text())
        self.assertIn("if not args.run",ast.unparse(tree))
        self.assertIn("sys.platform != 'linux'",ast.unparse(tree))
    def test_manifest_accepts_exact_bytes(self):
        source=WORK/'synthetic.py';source.write_text('# synthetic fixture\n')
        manifest=WORK/'manifest.json';manifest.write_text(json.dumps([dict(path=source.relative_to(ROOT).as_posix(),sha256=hashlib.sha256(source.read_bytes()).hexdigest())]))
        self.assertEqual(runner.verify_manifest(manifest),1)
    def test_manifest_rejects_modified_bytes(self):
        p=WORK/'changed.py';p.write_text('# changed')
        m=WORK/'changed-manifest.json';m.write_text(json.dumps([dict(path=p.relative_to(ROOT).as_posix(),sha256='0'*64)]))
        with self.assertRaises(RuntimeError):runner.verify_manifest(m)
    def test_manifest_rejects_traversal(self):
        m=WORK/'bad-manifest.json';m.write_text(json.dumps([dict(path='../outside',sha256='0'*64)]))
        with self.assertRaises(RuntimeError):runner.verify_manifest(m)
    def test_manifest_rejects_absolute_path(self):
        m=WORK/'absolute-manifest.json';m.write_text(json.dumps([dict(path=str(ROOT/'README.md'),sha256='0'*64)]))
        with self.assertRaises(RuntimeError):runner.verify_manifest(m)
    def test_manifest_rejects_protected_database_before_read(self):
        m=WORK/'protected-manifest.json';m.write_text(json.dumps([dict(path='backend/dev.db',sha256='0'*64)]))
        with self.assertRaises(RuntimeError):runner.verify_manifest(m)
    def test_incomplete_dependency_manifest_cannot_admit_runtime(self):
        m=WORK/'dependency-manifest.json';m.write_text(json.dumps(dict(status='PENDING',packages=[])))
        with self.assertRaises(RuntimeError):runner.verify_dependencies(m)
    def test_linux_runtime_results_are_not_prepopulated(self):
        source=Path(__file__).with_name('runner.py').read_text()
        self.assertIn("suites={s:'PENDING'",source)
    def test_processes_are_owned_handles_not_service_controls(self):
        source=Path(__file__).with_name('suites.py').read_text()
        self.assertIn('t.owner.kill(child)',source)
        for word in ('systemctl','gcloud','docker','firebase_admin'):self.assertNotIn(word,source)

if __name__=='__main__':unittest.main(verbosity=2)
