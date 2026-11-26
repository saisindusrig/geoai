"""Disposable process tests. No application, cloud, database or network access."""
import ctypes,os,subprocess,sys,tempfile,time,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
from owned_process import Owner,cleanup
ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'docs/release-phase-c/batch-2-cleanup'
OUT.mkdir(exist_ok=True)
CODE="import subprocess,sys,time; p=subprocess.Popen([sys.executable,'-I','-B','-c','import time;time.sleep(120)']);print(p.pid,flush=True);time.sleep(120)"
def alive(pid):
    if os.name=='nt':
        k=ctypes.WinDLL('kernel32');k.OpenProcess.restype=ctypes.c_void_p
        h=k.OpenProcess(0x1000,False,pid)
        if not h:return False
        code=ctypes.c_ulong();k.GetExitCodeProcess(ctypes.c_void_p(h),ctypes.byref(code));k.CloseHandle(ctypes.c_void_p(h));return code.value==259
    try:os.kill(pid,0);return True
    except ProcessLookupError:return False
class Owned(unittest.TestCase):
    def setUp(self):self.owner=Owner();self.addCleanup(self.owner.stop)
    def test_capture_and_reap(self):
        r=self.owner.command([sys.executable,'-I','-B','-c','print(17)'],text=True,timeout=10)
        self.assertEqual(r.stdout.strip(),'17');self.assertEqual(self.owner.children,[])
    def test_tree_and_unrelated_survivor(self):
        other=Owner();self.addCleanup(other.stop)
        survivor=other.spawn([sys.executable,'-I','-B','-c','import time;time.sleep(120)'])
        p=self.owner.spawn([sys.executable,'-I','-B','-c',CODE],stdout=subprocess.PIPE,text=True)
        grandchild=int(p.stdout.readline());self.assertTrue(alive(grandchild))
        p.stdout.close()
        result=self.owner.stop();self.assertTrue(result['all_owned_children_stopped'])
        for _ in range(40):
            if not alive(grandchild):break
            time.sleep(.05)
        self.assertFalse(alive(grandchild));self.assertIsNone(survivor.poll())
    def test_timeout_reaps_tree(self):
        marker=Path(tempfile.mktemp(dir=OUT))
        code=CODE.replace('print(p.pid,flush=True)',f'open({str(marker)!r},"w").write(str(p.pid))')
        with self.assertRaises(subprocess.TimeoutExpired):self.owner.command([sys.executable,'-I','-B','-c',code],timeout=2)
        self.assertFalse(alive(int(marker.read_text())))
    def test_unowned_rejected(self):
        with self.assertRaises(ValueError):self.owner.kill(object())
    @unittest.skipUnless(os.name=='nt','Windows job close acceptance only')
    def test_abrupt_controller_death_closes_owned_job(self):
        code="import sys,time;sys.path.insert(0,"+repr(str(Path(__file__).parent))+ ");from owned_process import Owner;o=Owner();o.spawn([sys.executable,'-I','-B','-c',"+repr(CODE)+"]);time.sleep(120)"
        p=subprocess.Popen([sys.executable,'-I','-B','-c',code],stdout=subprocess.PIPE,text=True)
        try:
            descendant=int(p.stdout.readline());self.assertTrue(alive(descendant))
            p.kill();p.wait(timeout=10)
            for _ in range(40):
                if not alive(descendant):break
                time.sleep(.05)
            self.assertFalse(alive(descendant))
        finally:
            if p.poll() is None:p.kill();p.wait(timeout=10)
            p.stdout.close()
    def test_failed_disposal_does_not_prevent_child_stop(self):
        p=self.owner.spawn([sys.executable,'-I','-B','-c','import time;time.sleep(120)'])
        class Bad:
            def dispose(self,**kwargs):raise RuntimeError('SYNTHETIC disposal failure')
        result=cleanup(self.owner,[Bad()],[])
        self.assertIsNotNone(p.poll());self.assertEqual(result['resource_cleanup_errors'],['RuntimeError'])
    def test_setup_interruption_cleanup(self):
        try:
            p=self.owner.spawn([sys.executable,'-I','-B','-c','import time;time.sleep(120)'])
            raise KeyboardInterrupt('SYNTHETIC setup interruption')
        except KeyboardInterrupt:result=cleanup(self.owner,[],[])
        self.assertTrue(result['all_owned_children_stopped']);self.assertIsNotNone(p.poll())
if __name__=='__main__':unittest.main(verbosity=2)
