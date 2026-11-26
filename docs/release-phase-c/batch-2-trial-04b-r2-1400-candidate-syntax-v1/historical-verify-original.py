import pathlib,json,hashlib,subprocess,sys
b=pathlib.Path(__file__).resolve().parent;ev=b/'evidence';NL=chr(10)
proof=json.loads((ev/'index-proof.json').read_text()); manifest=json.loads((b/'manifest.json').read_text());requested=json.loads((ev/'requested.json').read_text())
expected_key_hashes={'redis.gpg': '6d0e38c45f40666f507fb21ccdb9a5c164efe98d551434c57cad9765ea1bd1c3', 'pgdg.gpg': '8ca1b2fb3a2533cc44b87ee146a03858f6e8ea31c1f165dfd38dc270c04ada0f', 'ubuntu.gpg': '80a36b0a6de2f69f49d2df75ef473ccde121e9e190b9ea01d20a4f63778d5c31'}
for name,digest in expected_key_hashes.items():
 assert hashlib.sha256((ev/'keys'/name).read_bytes()).hexdigest()==digest,name
signed={};records={}
for x in proof:
 rel=x['inrelease']
 if rel not in signed:
  subprocess.run(['gpgv','--keyring',str(ev/'keys'/x['key']),str(ev/'apt-lists'/rel)],check=True)
  signed[rel]=(ev/'apt-lists'/rel).read_text()
 ix=ev/'apt-lists'/x['index']
 data=subprocess.check_output(['/usr/lib/apt/apt-helper','cat-file',str(ix)]) if ix.suffix=='.lz4' else ix.read_bytes()
 h=hashlib.sha256(data).hexdigest()
 assert any(l.strip().split()==[h,str(len(data)),x['path']] for l in signed[rel].splitlines()),ix.name
 for para in data.decode().split(NL+NL):
  f={}
  for l in para.splitlines():
   if l and not l.startswith(' ') and ': ' in l:
    k,v=l.split(': ',1);f[k]=v
  if all(k in f for k in ['Package','Version','Architecture','SHA256']):records[(ix.name,f['Package'],f['Version'],f['Architecture'])]=f
seen={}
for x in manifest:
 p=b/x['file'];h=hashlib.sha256(p.read_bytes()).hexdigest();key=(x['index'],x['package'],x['version'],x['architecture'])
 assert h==x['sha256']==records[key]['SHA256'],p.name
 assert p.stat().st_size==x['size_bytes']
 fields=subprocess.check_output(['dpkg-deb','--show','--showformat='+ '$'+'{Package} '+ '$'+'{Version} '+ '$'+'{Architecture}',str(p)],text=True).split()
 assert fields==[x['package'],x['version'],x['architecture']],p.name
 seen[x['package']]=x['version']
for p,v in requested.items():assert seen[p]==v,p
print('PASS:',len(manifest),'packages, official signature/index/package chain and exact requested pins. Rehearsal status is separate.')

