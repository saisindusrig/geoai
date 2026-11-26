"""Only future trial-owned local children, databases, roles, files and secrets."""
import hashlib,json,os,pwd,secrets,shutil,socket,stat,subprocess,sys,time,uuid
from pathlib import Path

def trusted(path,private=False):
    p=Path(path)
    if not p.is_absolute() or '..' in p.parts or p.resolve()!=p:raise RuntimeError('Untrusted path')
    for ancestor in [*reversed(p.parents),p]:
        s=ancestor.lstat()
        if not stat.S_ISDIR(s.st_mode) or s.st_uid not in (0,os.geteuid()) or s.st_mode&0o022:
            raise RuntimeError('Writable/linked/unowned ancestor')
    if private and (p.stat().st_uid!=os.geteuid() or stat.S_IMODE(p.stat().st_mode)!=0o700):raise RuntimeError('0700 private root required')
    return p

class Trial:
    def __init__(self,root,workspace,pg_bin,redis_bin):
        self.root=root;self.work=Path(workspace);self.pg_bin=pg_bin;self.redis_bin=redis_bin
        trusted(self.work.parent,private=True)
        trusted(root)
        if self.work.exists():raise RuntimeError('Workspace must be new')
        self.work.mkdir(mode=0o700);trusted(self.work,private=True)
        self.tag=uuid.uuid4().hex[:16];self.children=[];self.handles=[];self.versions={};self.engines=[];self.extra_dbs=[]
        self.db='struvocivil_'+self.tag
        self.roles={k:'struvocivil_'+k+'_'+self.tag for k in ('migrate','app','operator')}
        self.passwords={k:secrets.token_hex(32) for k in self.roles}
        self.redis_password=secrets.token_hex(32);self.bootstrap=pwd.getpwuid(os.geteuid()).pw_name
        self.data=self.work/'pgdata';self.sockets=self.work/'pgsocket';self.sockets.mkdir(mode=0o700)
        # App selector is fixed by existing production source; reserve it without
        # touching/stopping any listener already present on the host.
        self.pg_port=5547;self.redis_port=16379
        for port in (self.pg_port,self.redis_port):
            with socket.socket() as probe:probe.bind(('127.0.0.1',port))
        self.env={'PATH':'/usr/bin:/bin','HOME':str(self.work),'TMPDIR':str(self.work),'LC_ALL':'C.UTF-8',
            'PYTHONDONTWRITEBYTECODE':'1','PYTEST_DISABLE_PLUGIN_AUTOLOAD':'1','PROJ_NETWORK':'OFF'}
        # Before any libpq/Redis/settings import: no ambient HOME, PG*, proxy,
        # cloud, provider, dotenv or default credential discovery is inherited.
        os.environ.clear();os.environ.update(self.env)
        self.context=self.work/'context.json'
    def write_json(self,name,value):
        target=self.work/name
        target.write_text(json.dumps(value,indent=2));target.chmod(0o600)
    def command(self,argv,**kwargs):
        return subprocess.run([str(x) for x in argv],env=self.env,cwd=self.root,check=True,capture_output=True,text=True,timeout=90,**kwargs)
    def spawn(self,argv,name):
        log=(self.work/(name+'.log')).open('ab');self.handles.append(log)
        child=subprocess.Popen([str(x) for x in argv],env=self.env,cwd=self.root,stdout=log,stderr=log,start_new_session=True)
        self.children.append(child);return child
    def start(self):
        release=dict(line.split('=',1) for line in Path('/etc/os-release').read_text().splitlines() if '=' in line)
        if release.get('ID','').strip('"')!='ubuntu' or release.get('VERSION_ID','').strip('"')!='24.04':raise RuntimeError('Ubuntu 24.04 required')
        if os.uname().machine!='x86_64' or sys.version_info[:2]!=(3,12):raise RuntimeError('Target Python 3.12 amd64 required')
        for executable in [self.pg_bin/'initdb',self.pg_bin/'postgres',self.redis_bin,Path('/usr/bin/openssl'),Path('/usr/bin/strace')]:
            if not executable.is_file():raise RuntimeError('Missing native dependency')
        self.command([sys.executable,'-I','-B','-m','pip','check'])
        pg_version=self.command([self.pg_bin/'postgres','--version']).stdout.strip()
        redis_version=self.command([self.redis_bin,'--version']).stdout.strip()
        if '17.11' not in pg_version or 'v=7.4.8 ' not in redis_version:raise RuntimeError('Pinned server versions required')
        self.versions.update(postgresql_binary=pg_version,redis_binary=redis_version,python=sys.version.split()[0])
        self.make_tls()
        self.command([self.pg_bin/'initdb','-D',self.data,'--username',self.bootstrap,'--auth-local=trust','--auth-host=scram-sha-256','--no-locale','--encoding=UTF8'])
        self.data.chmod(0o700)
        with (self.data/'postgresql.conf').open('a') as f:f.write(
            f"\nlisten_addresses='127.0.0.1'\nport={self.pg_port}\nunix_socket_directories='{self.sockets}'\n"
            f"ssl=on\nssl_cert_file='{self.work/'server.crt'}'\nssl_key_file='{self.work/'server.key'}'\n"
            "ssl_min_protocol_version='TLSv1.2'\nfsync=on\nfull_page_writes=on\nsynchronous_commit=on\nmax_connections=30\n")
        (self.data/'pg_hba.conf').write_text('local all all trust\nhostnossl all all 127.0.0.1/32 reject\nhostssl all all 127.0.0.1/32 scram-sha-256\n')
        self.pg=self.spawn([self.pg_bin/'postgres','-D',self.data],'postgres')
        import psycopg2
        for attempt in range(150):
            try:
                with self.admin() as c:pass
                break
            except psycopg2.OperationalError:
                if self.pg.poll() is not None:raise RuntimeError('Owned PostgreSQL failed to start')
                time.sleep(.2)
        else:raise RuntimeError('PostgreSQL readiness timeout')
        from psycopg2 import sql
        c=self.admin();c.autocommit=True
        try:
            with c.cursor() as q:
                for kind,role in self.roles.items():q.execute(sql.SQL('CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOINHERIT PASSWORD %s').format(sql.Identifier(role)),(self.passwords[kind],))
                q.execute(sql.SQL('CREATE DATABASE {} OWNER {}').format(sql.Identifier(self.db),sql.Identifier(self.roles['migrate'])))
                q.execute(sql.SQL('REVOKE ALL ON DATABASE {} FROM PUBLIC').format(sql.Identifier(self.db)))
                for kind in ('app','operator'):q.execute(sql.SQL('GRANT CONNECT ON DATABASE {} TO {}').format(sql.Identifier(self.db),sql.Identifier(self.roles[kind])))
        finally:c.close()
        with self.admin(self.db) as c:
            with c.cursor() as q:
                q.execute('CREATE EXTENSION postgis');q.execute('SELECT postgis_lib_version()');self.versions['postgis']=q.fetchone()[0]
                if self.versions['postgis']!='3.6.4':raise RuntimeError('PostGIS 3.6.4 required')
        self.start_redis()
        # Settings never see normal dotenv or credentials: use the existing
        # explicitly isolated local selector, confined to this bundled source.
        synthetic_parent=self.root/'.local-development'
        synthetic_parent.mkdir(mode=0o700,exist_ok=True);trusted(synthetic_parent,private=True)
        self.app_root=synthetic_parent/('synthetic_'+self.tag);self.app_root.mkdir(mode=0o700)
        (self.app_root/'private-files').mkdir(mode=0o700)
        self.env.update(ENVIRONMENT='development',LOCAL_SYNTHETIC_DATA_ROOT=str(self.app_root),
            LOCAL_STORAGE_DIR=str(self.app_root/'private-files'),ASSISTANT_HISTORY_DB=str(self.app_root/'assistant.sqlite'),
            AUTH_REQUIRE_JWT='true',FIREBASE_AUTH_ENABLED='false',APP_SECRET=secrets.token_hex(32),USE_ARQ_WORKER='false',
            ASSISTANT_INFERENCE_APPROVED='false',ENGINEERING_AI_BUDGET_APPROVED='false',GEOAI_OFFLINE_PLATFORM_DEMO='false',
            RATE_LIMITING_ENABLED='false',USAGE_LIMITS_ENABLED='false',AI_PROVIDER='mock',ENGINEERING_AI_MODE='mock',
            DATABASE_URL=self.url('app'),SSL_CERT_FILE=str(self.work/'ca.crt'),PGSSLMODE='verify-full',PGSSLROOTCERT=str(self.work/'ca.crt'))
        os.environ.clear();os.environ.update(self.env)
        sys.dont_write_bytecode=True;sys.path[:0]=[str(self.root/'backend'),str(self.root/'scripts')]
        # Frozen manifests and OS ownership are the trust boundary. Deny accidental
        # .env, existing databases or outbound Python sockets before app imports.
        def audit(event,args):
            if event=='sqlite3.connect':raise PermissionError('SQLite forbidden in Linux integration gate')
            if event=='open' and isinstance(args[0],(str,bytes,os.PathLike)):
                p=Path(os.fsdecode(args[0])).resolve()
                write=bool(args[2]&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC))
                if p.name.startswith('.env') or p.is_relative_to(self.root/'backend/storage') or p.name=='dev.db':raise PermissionError('Protected source denied')
                if write and not (p.is_relative_to(self.work) or p.is_relative_to(self.app_root)):raise PermissionError('Out-of-trial write denied')
            if event in {'socket.connect','socket.bind'}:
                addr=args[1]
                if isinstance(addr,tuple) and addr[0] not in {'127.0.0.1','::1'}:raise PermissionError('Outbound socket denied')
            if event=='socket.getaddrinfo' and args[0] not in {'127.0.0.1','::1','localhost'}:raise PermissionError('Outbound DNS denied')
        sys.addaudithook(audit)
        packet=dict(root=str(self.root),work=str(self.work),app_root=str(self.app_root),tag=self.tag,db=self.db,roles=self.roles,
            passwords=self.passwords,bootstrap=self.bootstrap,pgsocket=str(self.sockets),pgdata=str(self.data),redis_port=self.redis_port,redis_password=self.redis_password,env=self.env)
        self.write_json('context.json',packet) # synthetic secrets: never export
        from database import prepare_application,make_store
        prepare_application(self)
        self.store=make_store(self,'struvocivil_linux_'+self.tag)
        self.held_store=make_store(self,'struvocivil_hold_'+self.tag,require_admission=False)
        redis=self.redis()
        try:
            run=redis.info('server')['run_id']
            self.write_json('initial-review-evidence.json',dict(versions=self.versions,namespace=self.store.namespace,redis_run_id=run,timestamp=time.time(),scope='Synthetic local trial'))
            self.review_evidence=hashlib.sha256((self.work/'initial-review-evidence.json').read_bytes()).hexdigest()
            self.review=self.store.begin_recovery(run,'synthetic-reviewed-operator',self.review_evidence)
            self.held_store.begin_recovery(run,'synthetic-reviewed-operator',self.review_evidence)
        finally:redis.close()
        packet.update(identities=self.identities,namespace=self.store.namespace)
        self.write_json('context.json',packet)
    def admin(self,database='postgres'):
        if database not in {'postgres',self.db,*self.extra_dbs}:raise RuntimeError('Unexpected database')
        import psycopg2
        c=psycopg2.connect(host=str(self.sockets),port=self.pg_port,dbname=database,user=self.bootstrap,connect_timeout=2)
        with c.cursor() as q:
            q.execute("SELECT current_database(),current_user,current_setting('data_directory')")
            name,user,data=q.fetchone()
            if (name,user)!=(database,self.bootstrap) or Path(data)!=self.data:c.close();raise RuntimeError('Cluster identity mismatch')
        c.commit();return c
    def url(self,kind,database=None):
        from sqlalchemy.engine import URL
        return URL.create('postgresql+psycopg2',username=self.roles[kind],password=self.passwords[kind],host='127.0.0.1',port=self.pg_port,database=database or self.db).render_as_string(hide_password=False)
    def engine(self,kind,database=None):
        import sqlalchemy as sa
        e=sa.create_engine(self.url(kind,database),connect_args={'connect_timeout':3,'sslmode':'verify-full','sslrootcert':str(self.work/'ca.crt')},pool_pre_ping=True);self.engines.append(e);return e
    def make_tls(self):
        openssl=Path('/usr/bin/openssl')
        for label in ('ca','wrong-ca'):
            self.command([openssl,'req','-x509','-newkey','rsa:2048','-nodes','-days','2','-subj','/CN=Synthetic '+label,'-keyout',self.work/(label+'.key'),'-out',self.work/(label+'.crt')])
            (self.work/(label+'.key')).chmod(0o600)
        self.command([openssl,'req','-newkey','rsa:2048','-nodes','-subj','/CN=localhost','-keyout',self.work/'server.key','-out',self.work/'server.csr'])
        (self.work/'server.key').chmod(0o600)
        (self.work/'server.ext').write_text('subjectAltName=DNS:localhost,IP:127.0.0.1\nextendedKeyUsage=serverAuth\n')
        self.command([openssl,'x509','-req','-days','2','-in',self.work/'server.csr','-CA',self.work/'ca.crt','-CAkey',self.work/'ca.key','-CAcreateserial','-extfile',self.work/'server.ext','-out',self.work/'server.crt'])
    def start_redis(self):
        data=self.work/'redis';data.mkdir(mode=0o700,exist_ok=True)
        acl=self.work/'redis.acl'
        grants=' ~{struvocivil_*}:* +ping +set +get +incr +expire +ttl +eval +info +config|get +client|id +client|setinfo'
        acl.write_text('user default off\nuser trial on >'+self.redis_password+grants+' +waitaof\nuser noack on >'+self.redis_password+grants+'\n');acl.chmod(0o600)
        config=self.work/'redis.conf'
        config.write_text(f'bind 127.0.0.1\nport 0\ntls-port {self.redis_port}\ntls-cert-file {self.work/"server.crt"}\ntls-key-file {self.work/"server.key"}\ntls-ca-cert-file {self.work/"ca.crt"}\ntls-auth-clients no\ntls-protocols "TLSv1.2 TLSv1.3"\naclfile {acl}\ndir {data}\nappendonly yes\nappendfsync always\nmaxmemory-policy noeviction\nsave ""\ndaemonize no\n')
        config.chmod(0o600);self.redis_process=self.spawn([self.redis_bin,config],'redis')
        for attempt in range(150):
            try:
                r=self.redis();r.ping();r.close();return
            except Exception:
                if self.redis_process.poll() is not None:raise RuntimeError('Owned Redis failed to start')
                time.sleep(.2)
        raise RuntimeError('Redis readiness timeout')
    def redis(self,**kwargs):
        from redis import Redis
        from redis.retry import Retry
        from redis.backoff import NoBackoff
        options=dict(host='127.0.0.1',port=self.redis_port,username='trial',password=self.redis_password,ssl=True,
            ssl_ca_certs=str(self.work/'ca.crt'),ssl_cert_reqs='required',ssl_check_hostname=True,
            decode_responses=True,single_connection_client=True,socket_timeout=3,socket_connect_timeout=3,retry=Retry(NoBackoff(),0))
        options.update(kwargs);return Redis(**options)
    def stop(self):
        for e in self.engines:e.dispose()
        for child in reversed(self.children):
            if child.poll() is None:
                child.terminate()
                try:child.wait(timeout=15)
                except subprocess.TimeoutExpired:child.kill();child.wait(timeout=10)
        for handle in self.handles:handle.close()
        result=dict(all_owned_children_stopped=all(c.poll() is not None for c in self.children),owned_pids=[c.pid for c in self.children],
            retained_synthetic_cluster_and_secrets='PRIVATE; exclude context.json, pgdata, keys, configs and logs from public evidence export',services_modified=False)
        self.write_json('cleanup.json',result);return result
