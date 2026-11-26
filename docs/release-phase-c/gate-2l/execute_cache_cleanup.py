"""Gate 2L: delete exact approved cache files only, holding exclusive Windows handles."""
import ctypes as c
from ctypes import wintypes as w
import hashlib
import json
import os
from pathlib import Path
import time

ROOT=Path(r'D:\layout project')
OUT=ROOT/'docs/release-phase-c/gate-2l'
MANIFEST=ROOT/'docs/release-phase-c/gate-2k/deletion-list-for-separate-approval.json'
EXPECTED_MANIFEST='cb2da8d4225cd74767eb554d296ca5e067fed0554adf8f2f2c4b3619e868089e'
assert os.name=='nt' and hashlib.sha256(MANIFEST.read_bytes()).hexdigest()==EXPECTED_MANIFEST
rows=json.loads(MANIFEST.read_text())['files']
assert len(rows)==125 and len({r['path'] for r in rows})==125
BASE=ROOT/'.local-tooling/node-24.22.1-validation/work/gate1b/frontend'
ALLOWED=[BASE/name/'cache' for name in ('.next-gate2a','.next-gate2f','.next-gate2f-ui-fixture','.next-gate2h')]
def norm(value):return os.path.normcase(os.path.normpath(str(value).removeprefix('\\\\?\\')))
def check_path(row):
 p=ROOT/row['path']
 if Path(row['path']).is_absolute() or '..' in Path(row['path']).parts:raise ValueError('unexpected_relative_path')
 if norm(p)!=norm(row['absolute_path']):raise ValueError('absolute_path_mismatch')
 if not any(p.is_relative_to(root) and p!=root for root in ALLOWED):raise ValueError('outside_approved_cache_roots')
 if not p.resolve().is_relative_to(ROOT.resolve()) or norm(p.resolve())!=norm(p):raise ValueError('resolved_path_mismatch')
 for ancestor in [p,*p.parents]:
  if ancestor.is_symlink() or ancestor.is_junction() or (ancestor.exists() and ancestor.lstat().st_file_attributes&0x400):raise ValueError('reparse_path')
  if ancestor==ROOT:break
 if p.exists() and not p.is_file():raise ValueError('not_a_regular_file')
 return p

kernel=c.WinDLL('kernel32',use_last_error=True)
rm=c.WinDLL('rstrtmgr',use_last_error=True)
class UniqueProcess(c.Structure):_fields_=[('pid',w.DWORD),('started',w.FILETIME)]
class ProcessInfo(c.Structure):
 _fields_=[('process',UniqueProcess),('app',w.WCHAR*256),('service',w.WCHAR*64),('kind',c.c_int),('status',w.ULONG),('session',w.DWORD),('restartable',w.BOOL)]
class StandardInfo(c.Structure):
 _fields_=[('allocation',c.c_longlong),('size',c.c_longlong),('links',w.DWORD),('delete_pending',c.c_ubyte),('directory',c.c_ubyte)]
class DispositionInfo(c.Structure):_fields_=[('delete_file',c.c_ubyte)]
kernel.CreateFileW.argtypes=[w.LPCWSTR,w.DWORD,w.DWORD,c.c_void_p,w.DWORD,w.DWORD,w.HANDLE];kernel.CreateFileW.restype=w.HANDLE
kernel.CloseHandle.argtypes=[w.HANDLE];kernel.CloseHandle.restype=w.BOOL
kernel.GetFileInformationByHandleEx.argtypes=[w.HANDLE,c.c_int,c.c_void_p,w.DWORD];kernel.GetFileInformationByHandleEx.restype=w.BOOL
kernel.GetFinalPathNameByHandleW.argtypes=[w.HANDLE,w.LPWSTR,w.DWORD,w.DWORD];kernel.GetFinalPathNameByHandleW.restype=w.DWORD
kernel.ReadFile.argtypes=[w.HANDLE,c.c_void_p,w.DWORD,c.POINTER(w.DWORD),c.c_void_p];kernel.ReadFile.restype=w.BOOL
kernel.SetFileInformationByHandle.argtypes=[w.HANDLE,c.c_int,c.c_void_p,w.DWORD];kernel.SetFileInformationByHandle.restype=w.BOOL
kernel.GetDiskFreeSpaceExW.argtypes=[w.LPCWSTR,c.POINTER(c.c_ulonglong),c.POINTER(c.c_ulonglong),c.POINTER(c.c_ulonglong)];kernel.GetDiskFreeSpaceExW.restype=w.BOOL
rm.RmStartSession.argtypes=[c.POINTER(w.DWORD),w.DWORD,w.LPWSTR]
rm.RmRegisterResources.argtypes=[w.DWORD,w.UINT,c.POINTER(w.LPCWSTR),w.UINT,c.c_void_p,w.UINT,c.c_void_p]
rm.RmGetList.argtypes=[w.DWORD,c.POINTER(w.UINT),c.POINTER(w.UINT),c.POINTER(ProcessInfo),c.POINTER(w.DWORD)]
rm.RmEndSession.argtypes=[w.DWORD]
def users(path):
 session=w.DWORD();key=c.create_unicode_buffer(33)
 code=rm.RmStartSession(c.byref(session),0,key)
 if code:raise OSError(code,'process_check_start_failed')
 try:
  files=(w.LPCWSTR*1)(str(path));code=rm.RmRegisterResources(session,1,files,0,None,0,None)
  if code:raise OSError(code,'process_check_register_failed')
  needed=w.UINT();count=w.UINT();reason=w.DWORD()
  code=rm.RmGetList(session,c.byref(needed),c.byref(count),None,c.byref(reason))
  if code not in (0,234):raise OSError(code,'process_check_failed')
  if not needed.value:return []
  for _ in range(3):
   info=(ProcessInfo*needed.value)();count=w.UINT(needed.value)
   code=rm.RmGetList(session,c.byref(needed),c.byref(count),info,c.byref(reason))
   if code==0:return [info[i].process.pid for i in range(count.value) if info[i].process.pid!=os.getpid()]
   if code!=234:raise OSError(code,'process_check_failed')
  raise RuntimeError('process_list_unstable')
 finally:rm.RmEndSession(session)
def free_bytes():
 available=c.c_ulonglong();total=c.c_ulonglong();free=c.c_ulonglong()
 if not kernel.GetDiskFreeSpaceExW(str(ROOT),c.byref(available),c.byref(total),c.byref(free)):return None
 return free.value

start=time.monotonic();before=free_bytes();removed=[];skipped=[]
def publish():
 after=free_bytes()
 report=dict(gate='2L',authorization='Human approval of exact 125-file Gate 2K list; backup qualification explicitly waived for this disposable-cache scope only',
  manifest_sha256=EXPECTED_MANIFEST,approved_count=125,removed_count=len(removed),skipped_count=len(skipped),
  removed_logical_bytes=sum(x['bytes'] for x in removed),removed_allocated_bytes=sum(x['allocated_bytes'] for x in removed),
  volume_free_bytes_before=before,volume_free_bytes_after=after,observed_volume_free_change=(after-before if before is not None and after is not None else None),
  volume_change_may_include_other_processes=True,removed=removed,skipped=skipped,
  exclusive_handles_and_process_checks=True,directories_deleted=0,backups_verified=False,tests_run=False,
  fresh_stores_targeted=False,normal_builds_targeted=False,normal_runtime_switched=False,
  elapsed_seconds=round(time.monotonic()-start,2))
 (OUT/'cleanup-result.json').write_text(json.dumps(report,indent=2))
for row in rows:
 handle=None
 try:
  path=check_path(row)
  if not path.exists():raise ValueError('missing_before_cleanup')
  # DELETE + GENERIC_READ, share mode zero: other readers/writers cannot race verification.
  handle=kernel.CreateFileW(str(path),0x80000000|0x00010000,0,None,3,0x00200000,None)
  if handle==c.c_void_p(-1).value:handle=None;raise c.WinError(c.get_last_error())
  final=c.create_unicode_buffer(32768);length=kernel.GetFinalPathNameByHandleW(handle,final,len(final),0)
  if not length or length>=len(final) or norm(final.value)!=norm(path):raise ValueError('opened_path_mismatch')
  info=StandardInfo()
  if not kernel.GetFileInformationByHandleEx(handle,1,c.byref(info),c.sizeof(info)):raise c.WinError(c.get_last_error())
  if info.directory or info.delete_pending or info.links!=1:raise ValueError('unexpected_file_type_or_links')
  if info.size!=row['bytes']:raise ValueError('size_changed')
  digest=hashlib.sha256();buffer=c.create_string_buffer(1024*1024);read=w.DWORD()
  while True:
   if not kernel.ReadFile(handle,buffer,len(buffer),c.byref(read),None):raise c.WinError(c.get_last_error())
   if not read.value:break
   digest.update(buffer.raw[:read.value])
  if digest.hexdigest()!=row['sha256']:raise ValueError('hash_changed')
  # Restart Manager checks other processes while our exclusive handle prevents new users.
  pids=users(path)
  if pids:skipped.append(dict(path=row['path'],reason='in_use',process_ids=pids));continue
  disposition=DispositionInfo(True)
  if not kernel.SetFileInformationByHandle(handle,4,c.byref(disposition),c.sizeof(disposition)):raise c.WinError(c.get_last_error())
  kernel.CloseHandle(handle);handle=None
  removed.append(dict(path=row['path'],sha256=row['sha256'],bytes=row['bytes'],allocated_bytes=info.allocation,process_users=[],path_reappeared_after_close=path.exists()))
 except Exception as error:
  skipped.append(dict(path=row['path'],reason=type(error).__name__+': '+str(error)))
 finally:
  if handle is not None:kernel.CloseHandle(handle)
  publish()
assert len(removed)+len(skipped)==125
publish()
print(json.dumps(dict(removed=len(removed),skipped=len(skipped),logical_bytes=sum(x['bytes'] for x in removed),allocated_bytes=sum(x['allocated_bytes'] for x in removed)),indent=2))
