import pathlib,json,hashlib,subprocess,sys,os,tempfile,stat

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

b=pathlib.Path(__file__).resolve().parent;ev=b/'evidence';NL=chr(10)
proof=json.loads((ev/'index-proof.json').read_text()); manifest=json.loads((b/'manifest.json').read_text());requested=json.loads((ev/'requested.json').read_text())
expected_key_hashes={'redis.gpg': '6d0e38c45f40666f507fb21ccdb9a5c164efe98d551434c57cad9765ea1bd1c3', 'pgdg.gpg': '8ca1b2fb3a2533cc44b87ee146a03858f6e8ea31c1f165dfd38dc270c04ada0f', 'ubuntu.gpg': '80a36b0a6de2f69f49d2df75ef473ccde121e9e190b9ea01d20a4f63778d5c31'}
for name,digest in expected_key_hashes.items():
 require(hashlib.sha256((ev/'keys'/name).read_bytes()).hexdigest()==digest, str(name)+' key hash mismatch')
signed={};records={}
for x in proof:
 rel=x['inrelease']
 if rel not in signed:
  subprocess.run(['gpgv','--keyring',str(ev/'keys'/x['key']),str(ev/'apt-lists'/rel)],check=True)
  signed[rel]=(ev/'apt-lists'/rel).read_text()
 ix=ev/'apt-lists'/x['index']
 data=subprocess.check_output(['/usr/lib/apt/apt-helper','cat-file',str(ix)]) if ix.suffix=='.lz4' else ix.read_bytes()
 h=hashlib.sha256(data).hexdigest()
 require(any(l.strip().split()==[h,str(len(data)),x['path']] for l in signed[rel].splitlines()), str(ix.name)+' signed index hash mismatch')
 for para in data.decode().split(NL+NL):
  f={}
  for l in para.splitlines():
   if l and not l.startswith(' ') and ': ' in l:
    k,v=l.split(': ',1);f[k]=v
  if all(k in f for k in ['Package','Version','Architecture','SHA256']):records[(ix.name,f['Package'],f['Version'],f['Architecture'])]=f
seen={}
for x in manifest:
 p=b/x['file'];h=hashlib.sha256(p.read_bytes()).hexdigest();key=(x['index'],x['package'],x['version'],x['architecture'])
 require(h==x['sha256']==records[key]['SHA256'], str(p.name)+' package hash mismatch')
 require(p.stat().st_size==x['size_bytes'], str(p.name)+' package size mismatch')
 fields=private_dpkg_fields(p)
 require(fields==[x['package'],x['version'],x['architecture']], str(p.name)+' package identity mismatch')
 seen[x['package']]=x['version']
for p,v in requested.items():require(seen[p]==v, str(p)+' requested version mismatch')
print('PASS:',len(manifest),'packages, official signature/index/package chain and exact requested pins. Rehearsal status is separate.')

