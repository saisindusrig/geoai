"""Patch only a verified, newly extracted copy of the offline verifier."""
import argparse
import hashlib
import os
from pathlib import Path

ORIGINAL_SHA256 = '5652ae9965fd483b98bcd96610016f7ae31a59ee08f343f3b17f0e82f70a27ef'
OLD_IMPORT = 'import pathlib,json,hashlib,subprocess,sys\n'
NEW_IMPORT = 'import pathlib,json,hashlib,subprocess,sys,os,tempfile,stat\n'
OLD_CALL = "fields=subprocess.check_output(['dpkg-deb','--show','--showformat='+ '$'+'{Package} '+ '$'+'{Version} '+ '$'+'{Architecture}',str(p)],text=True).split()"
NEW_CALL = "fields=private_dpkg_fields(p)"
HELPER = '''
def require(condition, message):
 if not condition: raise RuntimeError(message)

def private_dpkg_fields(package):
 # /tmp must be writable inside the exact service namespace used for verification.
 # A private mode-0700 directory prevents a hostile inherited TMPDIR from being used.
 with tempfile.TemporaryDirectory(prefix='struvocivil-dpkg-',dir='/tmp') as td:
  s=os.stat(td,follow_symlinks=False)
  require(stat.S_ISDIR(s.st_mode) and stat.S_IMODE(s.st_mode)==0o700 and s.st_uid==os.getuid(), 'unsafe private temporary directory')
  probe=pathlib.Path(td)/'write-probe'
  with probe.open('xb') as f:
   f.write(b'probe');f.flush();os.fsync(f.fileno())
  probe.unlink()
  env=os.environ.copy();env['TMPDIR']=td
  return subprocess.check_output(['dpkg-deb','--show','--showformat='+ '$'+'{Package} '+ '$'+'{Version} '+ '$'+'{Architecture}',str(package)],text=True,env=env).split()

# Fail before signature and package loops if this namespace cannot supply a private temp.
with tempfile.TemporaryDirectory(prefix='struvocivil-dpkg-preflight-',dir='/tmp') as td:
 s=os.stat(td,follow_symlinks=False)
 require(stat.S_ISDIR(s.st_mode) and stat.S_IMODE(s.st_mode)==0o700 and s.st_uid==os.getuid(), 'unsafe private temporary directory')
 with (pathlib.Path(td)/'write-probe').open('xb') as f:
  f.write(b'probe');f.flush();os.fsync(f.fileno())

'''

SAFETY_REPLACEMENTS = {
    "assert hashlib.sha256((ev/'keys'/name).read_bytes()).hexdigest()==digest,name":
        "require(hashlib.sha256((ev/'keys'/name).read_bytes()).hexdigest()==digest, str(name)+' key hash mismatch')",
    "assert any(l.strip().split()==[h,str(len(data)),x['path']] for l in signed[rel].splitlines()),ix.name":
        "require(any(l.strip().split()==[h,str(len(data)),x['path']] for l in signed[rel].splitlines()), str(ix.name)+' signed index hash mismatch')",
    "assert h==x['sha256']==records[key]['SHA256'],p.name":
        "require(h==x['sha256']==records[key]['SHA256'], str(p.name)+' package hash mismatch')",
    "assert p.stat().st_size==x['size_bytes']":
        "require(p.stat().st_size==x['size_bytes'], str(p.name)+' package size mismatch')",
    "assert fields==[x['package'],x['version'],x['architecture']],p.name":
        "require(fields==[x['package'],x['version'],x['architecture']], str(p.name)+' package identity mismatch')",
    "for p,v in requested.items():assert seen[p]==v,p":
        "for p,v in requested.items():require(seen[p]==v, str(p)+' requested version mismatch')",
}

def patched_bytes(original):
    if hashlib.sha256(original).hexdigest() != ORIGINAL_SHA256:
        raise ValueError('source verifier hash mismatch; no modification')
    text = original.decode('utf-8')
    if text.count(OLD_IMPORT) != 1 or text.count(OLD_CALL) != 1:
        raise ValueError('source verifier shape mismatch; no modification')
    text = text.replace(OLD_IMPORT, NEW_IMPORT + HELPER).replace(OLD_CALL, NEW_CALL)
    for before, after in SAFETY_REPLACEMENTS.items():
        if text.count(before) != 1:
            raise ValueError('source verifier safety check mismatch; no modification')
        text = text.replace(before, after)
    if 'assert ' in text:
        raise ValueError('unconverted assert remains; no modification')
    compile(text, 'verify.py', 'exec')
    return text.encode('utf-8')

def patch_file(path):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError('expected regular extracted verifier')
    updated = patched_bytes(path.read_bytes())
    candidate = path.with_name(path.name + '.new')
    with candidate.open('xb') as f:
        f.write(updated)
        f.flush()
        os.fsync(f.fileno())
    os.replace(candidate, path)
    return hashlib.sha256(updated).hexdigest()

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('fresh_extracted_verify_py', type=Path)
    args = parser.parse_args()
    print('PATCHED_VERIFIER_SHA256', patch_file(args.fresh_extracted_verify_py))
