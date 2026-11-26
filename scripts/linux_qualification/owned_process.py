"""Qualification-only process ownership. No PID enumeration or name-based killing."""
import ctypes,os,signal,subprocess,sys

class Owner:
    def __init__(self):self.children=[];self.jobs=[]
    def spawn(self,argv,**kwargs):
        if os.name=='nt':
            # The trusted launcher cannot spawn descendants until assignment.
            k=ctypes.WinDLL('kernel32',use_last_error=True)
            k.CreateJobObjectW.restype=ctypes.c_void_p
            job=k.CreateJobObjectW(None,None)
            if not job:raise ctypes.WinError(ctypes.get_last_error())
            class Basic(ctypes.Structure):
                _fields_=[('times',ctypes.c_longlong*2),('flags',ctypes.c_ulong),('minimum',ctypes.c_size_t),('maximum',ctypes.c_size_t),('active',ctypes.c_ulong),('affinity',ctypes.c_size_t),('priority',ctypes.c_ulong),('scheduling',ctypes.c_ulong)]
            class Extended(ctypes.Structure):
                _fields_=[('basic',Basic),('io',ctypes.c_ulonglong*6),('memory',ctypes.c_size_t*4)]
            info=Extended();info.basic.flags=0x2000 # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            k.SetInformationJobObject.argtypes=[ctypes.c_void_p,ctypes.c_int,ctypes.c_void_p,ctypes.c_ulong]
            if not k.SetInformationJobObject(job,9,ctypes.byref(info),ctypes.sizeof(info)):
                ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(job));raise ctypes.WinError(ctypes.get_last_error())
            k.AssignProcessToJobObject.argtypes=[ctypes.c_void_p,ctypes.c_void_p]
            k.CloseHandle.argtypes=[ctypes.c_void_p]
            k.TerminateJobObject.argtypes=[ctypes.c_void_p,ctypes.c_uint]
            original_stdin=kwargs.pop('stdin',None)
            if original_stdin is not None:raise ValueError('Qualification commands must not accept stdin')
            p=subprocess.Popen([sys.executable,'-I','-B',__file__,'--launcher',*map(str,argv)],stdin=subprocess.PIPE,**kwargs)
            if not k.AssignProcessToJobObject(job,int(p._handle)):
                p.kill();p.wait();k.CloseHandle(job);raise ctypes.WinError(ctypes.get_last_error())
            self.children.append(p);self.jobs.append((p,k,job))
            p.stdin.write('G' if p.text_mode else b'G');p.stdin.flush();p.stdin.close();p.stdin=None
        else:
            p=subprocess.Popen(list(map(str,argv)),start_new_session=True,**kwargs)
            self.children.append(p)
        return p
    def kill(self,p,force=True):
        if p not in self.children:raise ValueError('Unowned process')
        if os.name=='nt':
            for child,k,job in self.jobs:
                if child is p:
                    if not k.TerminateJobObject(job,1):raise ctypes.WinError(ctypes.get_last_error())
                    return
        else:
            # A process group retains its ID while descendants exist. Do not
            # signal an already reaped group after successful cleanup.
            try:os.killpg(p.pid,signal.SIGKILL if force else signal.SIGTERM)
            except ProcessLookupError:pass
    def command(self,argv,timeout=90,**kwargs):
        p=self.spawn(argv,stdout=subprocess.PIPE,stderr=subprocess.PIPE,**kwargs)
        try:
            out,err=p.communicate(timeout=timeout)
            if p.returncode:raise subprocess.CalledProcessError(p.returncode,argv,out,err)
            return subprocess.CompletedProcess(argv,p.returncode,out,err)
        finally:
            self.kill(p);p.wait(timeout=10)
            # Groups/jobs are cleaned while the original handle is retained.
            self.release(p)
    def release(self,p):
        for child,k,job in list(self.jobs):
            if child is p:k.CloseHandle(job);self.jobs.remove((child,k,job))
        if p in self.children:self.children.remove(p)
    def stop(self):
        errors=[];pids=[p.pid for p in self.children]
        for p in list(reversed(self.children)):
            try:
                self.kill(p,False)
                try:p.wait(timeout=3)
                except subprocess.TimeoutExpired:pass
                self.kill(p,True);p.wait(timeout=10)
            except Exception as exc:errors.append(type(exc).__name__)
            finally:self.release(p)
        return dict(all_owned_children_stopped=not errors,owned_pids=pids,process_cleanup_errors=errors)

def cleanup(owner,engines,handles):
    result=owner.stop();errors=[]
    # Do not synchronously close network connections during teardown. Child
    # termination is already attempted before pool disposal, even if it fails.
    for engine in engines:
        try:engine.dispose(close=False)
        except Exception as exc:errors.append(type(exc).__name__)
    for handle in handles:
        try:handle.close()
        except Exception as exc:errors.append(type(exc).__name__)
    result['resource_cleanup_errors']=errors
    return result

if __name__=='__main__':
    if sys.argv[1:2]!=['--launcher'] or sys.stdin.buffer.read(1)!=b'G':raise SystemExit(2)
    raise SystemExit(subprocess.call(sys.argv[2:],stdin=subprocess.DEVNULL))
