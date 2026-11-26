"""Read wheel bytes/ELF dependencies without executing native Linux code."""
import hashlib,json,struct,zipfile
from pathlib import Path
from packaging.tags import cpython_tags,compatible_tags,parse_tag
from packaging.specifiers import SpecifierSet
import email
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'docs/release-phase-c/batch-1'
platforms=['manylinux_2_'+str(i)+'_x86_64' for i in range(39,4,-1)]+['manylinux2014_x86_64','manylinux2010_x86_64','manylinux1_x86_64']
target_tags=set(cpython_tags((3,12),platforms=platforms))|set(compatible_tags((3,12),interpreter='cp312',platforms=platforms))
def dynamic(data):
    if data[:4]!=b'\x7fELF':return None
    if data[4:6]!=b'\x02\x01':raise RuntimeError('Non ELF64 little-endian native artifact')
    h=struct.unpack_from('<16sHHIQQQIHHHHHH',data)
    if h[2]!=62:raise RuntimeError('Non x86_64 native artifact')
    headers=[struct.unpack_from('<IIQQQQQQ',data,h[5]+i*h[9]) for i in range(h[10])]
    dyn=next((p for p in headers if p[0]==2),None)
    if dyn is None:return dict(needed=[],soname=None)
    entries=[]
    for pos in range(dyn[2],dyn[2]+dyn[5],16):
        tag,value=struct.unpack_from('<qQ',data,pos)
        if tag==0:break
        entries.append((tag,value))
    address=next((value for tag,value in entries if tag==5),None)
    if address is None:return dict(needed=[],soname=None)
    load=next(p for p in headers if p[0]==1 and p[3]<=address<p[3]+p[5]);base=load[2]+address-load[3]
    def string(offset):return data[base+offset:data.index(b'\0',base+offset)].decode()
    return dict(needed=[string(v) for tag,v in entries if tag==1],soname=next((string(v) for tag,v in entries if tag==14),None))
records=[];native=[];bundled=set();needed=set()
for path in sorted((OUT/'wheelhouse').glob('*.whl')):
    records.append(dict(file=path.name,bytes=path.stat().st_size,sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
    with zipfile.ZipFile(path) as archive:
        wheel_info=[n for n in archive.namelist() if n.endswith('.dist-info/WHEEL')]
        metadata=[n for n in archive.namelist() if n.endswith('.dist-info/METADATA')]
        assert len(wheel_info)==len(metadata)==1
        tags=set()
        for line in archive.read(wheel_info[0]).decode().splitlines():
            if line.startswith('Tag: '):tags.update(parse_tag(line[5:]))
        assert tags&target_tags
        meta=email.message_from_bytes(archive.read(metadata[0]))
        assert SpecifierSet(meta.get('Requires-Python') or '').contains('3.12.0')
        for member in archive.namelist():
            if '.so' not in member:continue
            result=dynamic(archive.read(member))
            if result:
                native.append(dict(wheel=path.name,member=member,**result));needed.update(result['needed'])
                if result['soname']:bundled.add(result['soname'])
(OUT/'native-library-audit.json').write_text(json.dumps(dict(status='STATIC_ELF_INVENTORY_ONLY',wheels=records,native_objects=native,
    external_sonames=sorted(needed-bundled),native_loader_validation='BLOCKED: requires target Linux loader, ldd/readelf/auditwheel and import checks',
    linux_tests='PENDING'),indent=2))
print(json.dumps(dict(wheels=len(records),native_objects=len(native),external_sonames=sorted(needed-bundled))))
