"""Exactly five authorized DEBs, only after current repository authentication."""
import datetime,email.utils,gzip,hashlib,json,lzma,os,re,subprocess,sys,tarfile,urllib.request,urllib.parse
from pathlib import Path
R=Path(__file__).resolve().parents[3];O=Path(sys.argv[1]).resolve()
assert O.parent==Path(__file__).parent and O.is_dir() and not O.is_symlink()
def sha(b):return hashlib.sha256(b).hexdigest()
def write(n,v):(O/n).write_text(json.dumps(v,indent=2)+'\n',encoding='utf-8')
plan=R/'docs/release-phase-c/batch-2-readiness-review';records=[];acquired=[];failure=None
meta=O/'metadata';meta.mkdir(exist_ok=True);deb=O/'debs';deb.mkdir(exist_ok=True);home=O/'gpg-home';home.mkdir(exist_ok=True)
gpg=Path('C:/Program Files/Git/usr/bin/gpg.exe')
trusted={'F6ECB3762474EDA9D21B7022871920D1991BC93C','790BC7277767219C42C86F933B4FE6ACC0B21F32'}
now=datetime.datetime.now(datetime.timezone.utc)
base='https://archive.ubuntu.com/ubuntu/'
def fetch(url,path):
    parsed=urllib.parse.urlsplit(url)
    if parsed.scheme!='https' or parsed.hostname not in {'archive.ubuntu.com','keyserver.ubuntu.com'}:raise RuntimeError('Unapproved HTTPS source')
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(url,timeout=90) as response:
        final=urllib.parse.urlsplit(response.url)
        if final.scheme!='https' or final.hostname!=parsed.hostname:raise RuntimeError('Unapproved redirect')
        data=response.read(150*1024*1024+1)
    if len(data)>150*1024*1024:raise RuntimeError('Metadata/file bound exceeded')
    path.write_bytes(data);return data
def run(*args):
    def gp(value):
        value=str(value).replace('\\','/')
        return '/'+value[0].lower()+value[2:] if re.match(r'^[A-Za-z]:/',value) else value
    result=subprocess.run([str(gpg),'--no-options','--homedir',gp(home),'--batch','--no-autostart','--no-auto-key-retrieve',*map(gp,args)],capture_output=True,text=True,timeout=60)
    with (O/'gpg-diagnostics.txt').open('a') as log:log.write(result.stdout+result.stderr+'\n')
    return result
try:
    for parent in [plan,R/'docs/release-phase-c/batch-2-cleanup']:
        for line in (parent/'SHA256SUMS').read_text().splitlines():
            expected,name=line.split('  ',1);assert '..' not in Path(name).parts
            assert sha((parent/name).read_bytes())==expected,name
    p=json.loads((plan/'acquisition-plan.json').read_text());approved=p['missing_roots']
    expected={'python3.12-venv':'3.12.3-1ubuntu0.17','python3-pip-whl':'24.0+dfsg-1ubuntu1.3','python3-setuptools-whl':'68.1.2-2ubuntu1.2','strace':'6.8-0ubuntu2','libunwind8':'1.6.2-3build1.1'}
    assert {x['Package']:x['Version'] for x in approved}==expected and len(approved)==5
    write('authorized-packages.json',approved)
    # Fingerprints independently published by Ubuntu Security FAQ, read this turn.
    for fingerprint in sorted(trusted):
        key=meta/(fingerprint+'.asc')
        fetch('https://keyserver.ubuntu.com/pks/lookup?op=get&search=0x'+fingerprint,key)
        shown=run('--with-colons','--import-options','show-only','--import',key)
        assert shown.returncode==0,'GPG public-key inspection failed; see diagnostics'
        fingerprints=[l.split(':')[9] for l in shown.stdout.splitlines() if l.startswith('fpr:')]
        assert fingerprints and fingerprints[0]==fingerprint
        binary=meta/(fingerprint+'.gpg')
        if binary.exists():binary.unlink()
        converted=run('--output',binary,'--dearmor',key);assert converted.returncode==0,'Public-key dearmor failed'
        records.append(dict(type='key',fingerprint=fingerprint,sha256=sha(key.read_bytes()),trust_reference='https://wiki.ubuntu.com/Security/FAQ',scope='Ubuntu archive signing key; no secret key imported'))
    keyring=meta/'ubuntu-archive.gpg'
    keyring.write_bytes(b''.join((meta/(f+'.gpg')).read_bytes() for f in sorted(trusted)))
    releases={};indexes={}
    for suite in ['noble-updates','noble']:
        file=meta/(suite+'-InRelease');fetch(base+'dists/'+suite+'/InRelease',file)
        def msys(p):
            v=str(p).replace('\\','/');return '/'+v[0].lower()+v[2:] if re.match(r'^[A-Za-z]:/',v) else v
        verified=subprocess.run(['C:/Program Files/Git/usr/bin/gpgv.exe','--homedir',msys(home),'--keyring',msys(keyring),'--status-fd','1',msys(file)],capture_output=True,text=True,timeout=60)
        (meta/(suite+'-gpg-status.txt')).write_text(verified.stdout+verified.stderr)
        valid=[l for l in verified.stdout.splitlines() if l.startswith('[GNUPG:] VALIDSIG ')]
        assert verified.returncode==0 and len(valid)==1 and valid[0].split()[2] in trusted,'Signature authentication failed'
        if any(token in verified.stdout for token in ['EXPKEYSIG','REVKEYSIG','BADSIG','ERRSIG','EXPSIG']):raise RuntimeError('Expired/revoked/bad signature')
        text=file.read_text();body=text.split('\n\n',1)[1].split('-----BEGIN PGP SIGNATURE-----')[0]
        fields={};last=None
        for line in body.splitlines():
            if line.startswith('- '):line=line[2:]
            if line.startswith((' ','\t')) and last:fields[last]+='\n'+line
            elif ':' in line:last,value=line.split(':',1);fields[last]=value.lstrip()
        assert fields['Origin']=='Ubuntu' and fields['Label']=='Ubuntu' and fields['Suite']==suite and fields['Codename']=='noble'
        date=email.utils.parsedate_to_datetime(fields['Date']);expiry=email.utils.parsedate_to_datetime(fields['Valid-Until']) if 'Valid-Until' in fields else None
        freshness=dict(now_utc=now.isoformat(),date=date.isoformat(),valid_until=expiry.isoformat() if expiry else None,
            policy='Signed Date <= now+10min; updates <=7days old if no Valid-Until; immutable noble base may be older. Explicit expiry always enforced.')
        record=dict(type='release',suite=suite,sha256=sha(file.read_bytes()),signature='VALID',signer=valid[0].split()[2],freshness=freshness)
        records.append(record)
        if date>now+datetime.timedelta(minutes=10) or expiry and now>expiry or suite=='noble-updates' and expiry is None and now-date>datetime.timedelta(days=7):
            record['freshness_result']='FAIL';raise RuntimeError('Repository metadata freshness failed')
        record['freshness_result']='PASS';releases[suite]=fields
    # Only three package indexes needed for these five pins; hash BEFORE parse.
    for suite,component in [('noble-updates','main'),('noble-updates','universe'),('noble','main')]:
        assert component in releases[suite]['Components'].split() and 'amd64' in releases[suite]['Architectures'].split()
        entries={line.split()[2]:(line.split()[0],int(line.split()[1])) for line in releases[suite]['SHA256'].splitlines() if line.strip()}
        relative=component+'/binary-amd64/Packages.xz';expected_hash,size=entries[relative]
        file=meta/(suite+'-'+component+'-Packages.xz');data=fetch(base+'dists/'+suite+'/'+relative,file)
        assert len(data)==size and sha(data)==expected_hash,'Index hash mismatch'
        plain=lzma.decompress(data);uncompressed=component+'/binary-amd64/Packages'
        if uncompressed in entries:assert (sha(plain),len(plain))==entries[uncompressed]
        rows=[]
        for paragraph in plain.decode().split('\n\n'):
            row={};last=None
            for line in paragraph.splitlines():
                if line.startswith(' ') and last:row[last]+=' '+line.strip()
                elif ': ' in line:last,value=line.split(': ',1);row[last]=value
            if row.get('Package') in expected:rows.append(row)
        indexes[suite,component]=rows
        records.append(dict(type='index',suite=suite,component=component,path=relative,sha256=expected_hash,bytes=size,authenticated=True,matching_package_records=rows))
    for item in approved:
        suite='noble' if item['Package']=='strace' else 'noble-updates';component='universe' if item['Package'].startswith('python') else 'main'
        matches=[row for row in indexes[suite,component] if row.get('Package')==item['Package'] and row.get('Version')==item['Version'] and row.get('Architecture')==item['Architecture']]
        if len(matches)!=1:raise RuntimeError('Exact pinned version unavailable in authenticated metadata: '+item['Package']+' '+item['Version'])
        row=matches[0]
        for key in ('Filename','SHA256','Size'):assert row[key]==item[key],item['Package']+' plan/index '+key+' mismatch'
    write('repository-verification.json',dict(status='PASS_METADATA',records=records))
    # No DEB is fetched until ALL five pinned metadata records pass.
    for item in approved:
        path=deb/Path(item['Filename']).name
        data=fetch(base+urllib.parse.quote(item['Filename'],safe='/+.-_~'),path)
        assert len(data)==int(item['Size']) and sha(data)==item['SHA256'],'Package size/hash mismatch'
        # Safe ar framing; payload compression inspection may require a decoder.
        assert data[:8]==b'!<arch>\n';pos=8;members={}
        while pos<len(data):
            header=data[pos:pos+60];assert len(header)==60 and header[-2:]==b'`\n'
            name=header[:16].decode().strip().rstrip('/');size=int(header[48:58]);pos+=60
            assert name not in members and '/' not in name and 0<=size<=len(data)-pos
            members[name]=data[pos:pos+size];pos+=size
            if size%2:assert data[pos:pos+1]==b'\n';pos+=1
        assert pos==len(data) and members.get('debian-binary')==b'2.0\n' and len(members)==3
        control=next(n for n in members if n.startswith('control.tar.'));payload=next(n for n in members if n.startswith('data.tar.'))
        import io
        def inspect(name):
            content=members[name]
            if name.endswith('.zst'):
                import ctypes
                dll=R/'.local-tooling/postgresql-17.11-local/pgsql/bin/libzstd.dll'
                z=ctypes.CDLL(str(dll))
                z.ZSTD_decompressBound.argtypes=[ctypes.c_void_p,ctypes.c_size_t];z.ZSTD_decompressBound.restype=ctypes.c_ulonglong
                z.ZSTD_decompress.argtypes=[ctypes.c_void_p,ctypes.c_size_t,ctypes.c_void_p,ctypes.c_size_t];z.ZSTD_decompress.restype=ctypes.c_size_t
                z.ZSTD_isError.argtypes=[ctypes.c_size_t];z.ZSTD_isError.restype=ctypes.c_uint
                source=ctypes.create_string_buffer(content);bound=z.ZSTD_decompressBound(source,len(content))
                assert 0<bound<=64*1024*1024,'Compressed archive bound rejected'
                output=ctypes.create_string_buffer(bound);size=z.ZSTD_decompress(output,bound,source,len(content))
                assert not z.ZSTD_isError(size),'Zstandard decompression error'
                content=output.raw[:size]
            with tarfile.open(fileobj=io.BytesIO(content),mode='r:*') as t:
                listing=t.getmembers();names=set()
                for m in listing:
                    normalized=m.name.removeprefix('./');assert not normalized.startswith('/') and '..' not in Path(normalized).parts and normalized not in names
                    names.add(normalized);assert m.isfile() or m.isdir() or m.issym() or m.islnk()
                    if m.issym() or m.islnk():
                        import posixpath
                        target=posixpath.normpath(posixpath.join(posixpath.dirname(normalized),m.linkname) if m.issym() else m.linkname)
                        assert not m.linkname.startswith('/') and target!='..' and not target.startswith('../')
                if name==control:
                    c=next(m for m in listing if m.name in {'control','./control'})
                    return dict(line.split(': ',1) for line in t.extractfile(c).read().decode().splitlines() if ': ' in line and not line.startswith(' '))
                return len(listing)
        identity=inspect(control)
        for key in ('Package','Version','Architecture'):assert identity[key]==item[key]
        count=inspect(payload)
        acquired.append(dict(**item,path=str(path),verified_sha256=sha(data),verified_size=len(data),archive_members=list(members),payload_entries=count,identity=identity,status='PASS'))
    assert len(list(deb.glob('*.deb')))==len(acquired)==5
except Exception as exc:failure=str(exc) or type(exc).__name__
finally:
    status='BLOCKED' if failure else 'PASS'
    write('repository-verification.json',dict(status=status,records=records,failure=failure,checked_at_utc=now.isoformat(),TLS_verification=True,signature_bypass=False))
    write('acquired-packages.json',dict(status=status,downloaded_debs=len(list(deb.glob('*.deb'))),verified_debs=len(acquired),packages=acquired,failure=failure))
    (O/'remaining-blockers.md').write_text('Genuine Ubuntu installed-state APT simulation/version constraints, native loader/import/GIS/font/TLS checks, watchdog/cgroup acceptance, authorized transfer/environment/install/execution and exact-resource cleanup remain PENDING. No installation or transfer authorized.\n'+('Acquisition failure: '+failure if failure else 'Five-file acquisition does not prove full offline installability.'),encoding='utf-8')
    (O/'report.md').write_text(f'Ubuntu five-package acquisition: **{status}**\n\nDownloaded DEBs: {len(list(deb.glob("*.deb")))}. Fully verified DEBs: {len(acquired)}.\n\n'+('Critical failure: '+failure+'. No substitutions or security bypasses attempted. Stop gate reached; no further downloads performed.\n' if failure else 'All five pinned identities, sizes, hashes, repository chains and archive structures verified.\n')+'\nSee repository-verification.json for actual signature/freshness/index evidence. Private staging was created with inheritance disabled and only the current Windows user granted access. Historical manifests/archives were preserved. Transfer readiness: '+('BLOCKED' if failure else 'Artifact acquisition PASS; separate transfer authorization still required')+'. No packages installed, no Linux suites or cloud operations run.\n',encoding='utf-8')
    paths=[p for p in sorted(O.rglob('*')) if p.is_file() and p.name!='SHA256SUMS']
    (O/'SHA256SUMS').write_text(''.join(sha(p.read_bytes())+'  '+p.relative_to(O).as_posix()+'\n' for p in paths))
    print(json.dumps(dict(status=status,failure=failure,downloaded=len(list(deb.glob('*.deb'))),verified=len(acquired),report=str(O/'report.md'))))
raise SystemExit(1 if failure else 0)
