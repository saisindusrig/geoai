"""Pinned Linux/cp312 closure from HTTPS PyPI; download only, never install."""
import concurrent.futures as cf,email,hashlib,json,re,sys,urllib.request,urllib.parse,zipfile
from pathlib import Path
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name,parse_wheel_filename
from packaging.version import Version
from packaging.specifiers import SpecifierSet
from packaging.tags import cpython_tags,compatible_tags
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'docs/release-phase-c/batch-1';WH=OUT/'wheelhouse';WH.mkdir(exist_ok=True)
platforms=['manylinux_2_'+str(i)+'_x86_64' for i in range(39,4,-1)]+['manylinux2014_x86_64','manylinux2010_x86_64','manylinux1_x86_64']
tags=list(cpython_tags((3,12),platforms=platforms))+list(compatible_tags((3,12),interpreter='cp312',platforms=platforms));rank={x:i for i,x in enumerate(tags)}
reference=json.loads((ROOT/'docs/release-phase-c/linux-application-bundle/windows-python-reference.json').read_text())
versions={canonicalize_name(x['name']):x['version'] for x in reference['distributions']}
env=dict(implementation_name='cpython',implementation_version='3.12.0',os_name='posix',platform_machine='x86_64',platform_python_implementation='CPython',platform_release='',platform_system='Linux',platform_version='',python_full_version='3.12.0',python_version='3.12',sys_platform='linux',extra='')
def read(url):
    if urllib.parse.urlsplit(url).hostname not in {'pypi.org','files.pythonhosted.org'}:raise RuntimeError('Unapproved source')
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(url,timeout=120) as response:
        if urllib.parse.urlsplit(response.url).hostname not in {'pypi.org','files.pythonhosted.org'}:raise RuntimeError('Unapproved redirect')
        return response.read()
requirements={};extras={};done={};records=[]
def require(text):
    r=Requirement(text);name=canonicalize_name(r.name)
    requirements.setdefault(name,[])
    if str(r.specifier) not in requirements[name]:requirements[name].append(str(r.specifier))
    extras.setdefault(name,set()).update(r.extras)
for line in (ROOT/'docs/release-phase-c/linux-application-bundle/requirements.linux.in').read_text().splitlines():
    if line.strip() and not line.startswith('#'):require(line)
def download(name):
    version=versions.get(name)
    if version is None:
        index=json.loads(read('https://pypi.org/pypi/'+name+'/json'));version=index['info']['version']
    spec=SpecifierSet(','.join(requirements[name]))
    if not spec.contains(version):raise RuntimeError('Pinned dependency conflict: '+name)
    info=json.loads(read('https://pypi.org/pypi/'+name+'/'+version+'/json'))
    candidates=[]
    for row in info['urls']:
        if row['packagetype']!='bdist_wheel' or row.get('yanked') or not SpecifierSet(row.get('requires_python') or '').contains('3.12.0'):continue
        _,_,_,supported=parse_wheel_filename(row['filename']);matches=supported&rank.keys()
        if matches:candidates.append((min(rank[x] for x in matches),row))
    if not candidates:raise RuntimeError('No compatible Linux wheel: '+name)
    row=min(candidates,key=lambda x:x[0])[1];path=WH/row['filename'];expected=row['digests']['sha256']
    data=path.read_bytes() if path.exists() else read(row['url'])
    if hashlib.sha256(data).hexdigest()!=expected:raise RuntimeError('Publisher hash mismatch: '+name)
    if not path.exists():path.write_bytes(data)
    with zipfile.ZipFile(path) as wheel:
        metadata=[n for n in wheel.namelist() if n.endswith('.dist-info/METADATA')]
        assert len(metadata)==1
        meta=email.message_from_bytes(wheel.read(metadata[0]));deps=meta.get_all('Requires-Dist',[])
        assert canonicalize_name(meta['Name'])==name and Version(meta['Version'])==Version(version)
    return name,dict(name=name,version=version,wheel=path.name,sha256=expected,url=row['url'],bytes=len(data)),deps
try:
    for iteration in range(25):
        pending=set(requirements)-set(done)
        if pending:
            with cf.ThreadPoolExecutor(max_workers=8) as pool:
                for name,row,deps in pool.map(download,sorted(pending)):
                    done[name]=(row,deps);print('VERIFIED',name,row['version'],flush=True)
        before={k:(tuple(v),tuple(sorted(extras[k]))) for k,v in requirements.items()}
        for name,(row,deps) in list(done.items()):
            if not SpecifierSet(','.join(requirements[name])).contains(row['version']):raise RuntimeError('Dependency conflict '+name)
            for dep in deps:
                req=Requirement(dep)
                if req.marker is None or any(req.marker.evaluate({**env,'extra':extra}) for extra in {'',*extras[name]}):require(str(req))
        after={k:(tuple(v),tuple(sorted(extras[k]))) for k,v in requirements.items()}
        if before==after and set(requirements)==set(done):break
    else:raise RuntimeError('Closure did not converge')
    packages=[done[n][0] for n in sorted(done)]
    lock='\n'.join(p['name']+'=='+p['version']+' --hash=sha256:'+p['sha256'] for p in packages)+'\n'
    (OUT/'requirements.linux.lock').write_text(lock)
    status=dict(status='HASHED_CROSS_TARGET_CLOSURE',target=env,packages=packages,lock_sha256=hashlib.sha256(lock.encode()).hexdigest(),
        linux_marker_closure_verified=True,native_linker_verification='BLOCKED: no Linux execution environment',linux_runtime='PENDING',installation_performed=False)
    (OUT/'wheel-results.json').write_text(json.dumps(status,indent=2));print('CLOSURE',len(packages),flush=True)
except Exception as exc:
    (OUT/'wheel-results.json').write_text(json.dumps(dict(status='BLOCKED',error_type=type(exc).__name__,reason=str(exc),verified=[x[0] for x in done.values()],linux_runtime='PENDING'),indent=2));raise
