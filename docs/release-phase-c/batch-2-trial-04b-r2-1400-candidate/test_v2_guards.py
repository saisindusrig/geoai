"""Synthetic local tests only. Every native command/identity operation is mocked."""
import builtins
import contextlib
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import types
import unittest
from unittest import mock
import acl_bootstrap_v04b as b
import cutoff_v2 as c
import launch_bootstrap_v2 as launcher

HERE=Path(__file__).resolve().parent
SCHEDULE=json.loads((HERE/'schedule.synthetic-test-only.json').read_text())
NOW=c.epoch(SCHEDULE['start'])+60
CHRONY={'version':'4.5','unit':{'ActiveState':'active','MainPID':'10'},'configuration':{'a':'hash'}}
BASE={('chrony','amd64'):('4.5','install ok installed'),
      ('libacl1','amd64'):(b.VERSION,'install ok installed')}
INSTALLED={**BASE,('acl','amd64'):(b.VERSION,'install ok installed')}

class StateTests(unittest.TestCase):
    def test_two_clean_absence_forms(self):
        self.assertEqual(b.classify(BASE,'acl',b.VERSION),'missing')
        for arch in ('','amd64'):
            for version in ('',b.VERSION):
                rows=b.inventory(f'acl\t{arch}\t{version}\tunknown ok not-installed\n')
                self.assertEqual(b.classify(rows,'acl',b.VERSION),'missing')

    def test_absent_mismatch_is_not_missing(self):
        for arch,version in (('i386',''),('arm64',b.VERSION),('amd64','1.0'),('','1.0')):
            rows={('acl',arch):(version,'unknown ok not-installed')}
            self.assertEqual(b.classify(rows,'acl',b.VERSION),'mismatched')
        rows={('acl',''):('','unknown ok not-installed'),('acl','amd64'):('','unknown ok not-installed')}
        self.assertEqual(b.classify(rows,'acl',b.VERSION),'mismatched')

    def test_residual_partial_and_malformed_rejected(self):
        for status in ('deinstall ok config-files','purge ok not-installed','install ok unpacked',
                       'install reinstreq installed','hold ok half-configured'):
            self.assertNotIn(b.classify({('acl','amd64'):(b.VERSION,status)},'acl',b.VERSION),('missing','installed'))
        for line in ('acl\tamd64\t1\tunknown ok broken','acl\tamd64\t1\tunknown  ok not-installed',
                     'bad:name\tamd64\t1\tinstall ok installed','acl\t\t\tinstall ok installed',
                     'acl\tamd64\tnonsense\tinstall ok installed','acl\tamd64\t1\tinstall ok installed\textra'):
            with self.assertRaises(ValueError):b.inventory(line)

    def test_empty_or_failed_whole_inventory_is_not_absence(self):
        with mock.patch.object(b,'run',return_value=''):
            with self.assertRaises(ValueError):b.snapshot()
        with mock.patch.object(b,'run',side_effect=subprocess.CalledProcessError(1,['dpkg-query'])):
            with self.assertRaises(subprocess.CalledProcessError):b.snapshot()

class WorkflowTests(unittest.TestCase):
    def workflow(self,installed=True,approved=False,snapshots=None,chrony=None,probe_error=None,guard_error=None):
        events=[]
        before=INSTALLED if installed else BASE
        snaps=snapshots or ([before,before,before] if installed else [before,before,INSTALLED,INSTALLED])
        def run(args,**kw): events.append(('command',args));return ''
        def guard():
            events.append(('guard',None))
            if guard_error and events.count(('guard',None))==guard_error:raise ValueError('cutoff invalid')
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(b,'snapshot',side_effect=snaps))
            stack.enter_context(mock.patch.object(b,'chrony_state',side_effect=chrony or [CHRONY]*4))
            stack.enter_context(mock.patch.object(b,'approved_bytes',return_value=None))
            stack.enter_context(mock.patch.object(b,'run',side_effect=run))
            probe=stack.enter_context(mock.patch.object(b,'native_acl_probe',side_effect=probe_error))
            capture=stack.enter_context(mock.patch.object(b,'failure_capture'))
            records=stack.enter_context(mock.patch.object(b,'record'))
            try:
                result=b.qualify(Path('pinned-acl.deb'),approved,guard)
                return result,events,probe.call_count,capture.call_count,records.call_args_list
            except Exception as exc:
                return exc,events,probe.call_count,capture.call_count,records.call_args_list

    def test_noop_still_checks_chrony_and_native_acl(self):
        result,events,probes,_,records=self.workflow()
        self.assertEqual(result,'BOOTSTRAP_NATIVE_FUNCTIONAL_READY')
        self.assertEqual(probes,1)
        self.assertFalse(any('--install' in args for kind,args in events if kind=='command'))
        self.assertIn('chrony-final',[x.args[0] for x in records])

    def test_install_is_between_guard_and_acceptance(self):
        result,events,probes,_,_=self.workflow(False,True)
        self.assertEqual(result,'BOOTSTRAP_NATIVE_FUNCTIONAL_READY');self.assertEqual(probes,1)
        index=next(i for i,x in enumerate(events) if x[0]=='command' and '--install' in x[1])
        self.assertEqual(events[index-1],('guard',None));self.assertEqual(events[-1],('guard',None))
        self.assertEqual(events[index][1],['/usr/bin/dpkg','--install','pinned-acl.deb'])

    def test_missing_without_approval_never_ready(self):
        result,events,probes,_,_=self.workflow(False,False,snapshots=[BASE,BASE])
        self.assertEqual(result,'INSTALL_APPROVAL_REQUIRED_NOT_READY');self.assertEqual(probes,0)
        self.assertFalse(any(x[0]=='command' and '--install' in x[1] for x in events))

    def test_preinstall_chrony_failure_stops_install(self):
        for values in ([ValueError('chrony inactive')],[CHRONY,ValueError('chrony inactive')]):
            result,events,_,_,_=self.workflow(False,True,chrony=values)
            self.assertIsInstance(result,ValueError)
            self.assertFalse(any(x[0]=='command' and '--install' in x[1] for x in events))

    def test_chrony_change_fails_install_and_noop(self):
        for installed in (True,False):
            for key,value in (('version','9'),('unit',{'ActiveState':'inactive'}),('configuration',{'a':'changed'})):
                changed={**CHRONY,key:value}
                states=[CHRONY,changed] if installed else [CHRONY,CHRONY,changed]
                result,_,_,captures,_=self.workflow(installed,True,chrony=states)
                self.assertIsInstance(result,ValueError);self.assertEqual(captures,1)

    def test_final_chrony_change_after_probe_fails(self):
        result,_,probes,captures,_=self.workflow(chrony=[CHRONY,CHRONY,{**CHRONY,'version':'9'}])
        self.assertIsInstance(result,ValueError);self.assertEqual(probes,1);self.assertEqual(captures,1)

    def test_native_acl_failure_preserved_no_readiness(self):
        result,_,probes,captures,_=self.workflow(probe_error=PermissionError('traversal denied'))
        self.assertIsInstance(result,PermissionError);self.assertEqual(probes,1);self.assertEqual(captures,1)

    def test_guard_failures_stop_before_install(self):
        for call in (1,2):
            result,events,_,_,_=self.workflow(False,True,guard_error=call)
            self.assertIsInstance(result,ValueError)
            self.assertFalse(any(x[0]=='command' and '--install' in x[1] for x in events))

    def test_unrelated_package_change_and_partial_acl_fail(self):
        for after in ({**INSTALLED,('extra','amd64'):('1','install ok installed')},
                      {**INSTALLED,('acl','amd64'):(b.VERSION,'install ok unpacked')}):
            result,_,probes,_,_=self.workflow(False,True,snapshots=[BASE,BASE,after])
            self.assertIsInstance(result,ValueError);self.assertEqual(probes,0)

    def test_noop_acl_desired_state_change_is_rejected(self):
        after={**INSTALLED,('acl','amd64'):(b.VERSION,'hold ok installed')}
        result,_,probes,_,_=self.workflow(snapshots=[INSTALLED,after])
        self.assertIsInstance(result,ValueError);self.assertEqual(probes,0)

    def test_timeout_preserves_output(self):
        with mock.patch.object(b.subprocess,'run',side_effect=subprocess.TimeoutExpired(['dpkg'],120,output=b'partial',stderr=b'error')),mock.patch.object(b,'record') as record:
            with self.assertRaises(subprocess.TimeoutExpired):b.run(['dpkg'])
        self.assertEqual(record.call_args.args[0],'timeout')
        self.assertIn('partial',record.call_args.args[1]['stdout'])

class ChronyTests(unittest.TestCase):
    def test_configuration_add_change_remove_detected(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);p=root/'chrony.conf';p.write_text('first')
            a=b.config_hashes(root,[]);p.write_text('second');d=b.config_hashes(root,[])
            self.assertNotEqual(a,d)
            (root/'extra.conf').write_text('new');self.assertNotEqual(d,b.config_hashes(root,[]))
            p.unlink()
            with self.assertRaises(ValueError):b.config_hashes(root,[p])

    def test_chrony_snapshot_requires_active_running_and_config(self):
        props='ActiveState=active\nSubState=running\nMainPID=10\nUnitFileState=enabled\nFragmentPath=/usr/lib/systemd/system/chrony.service\n'
        responses=['active\n',props,' /etc/chrony/chrony.conf '+'a'*32+'\n']
        with mock.patch.object(b,'run',side_effect=responses),mock.patch.object(b,'config_hashes',return_value={'x':'hash'}):
            self.assertEqual(b.chrony_state(BASE)['version'],'4.5')
        for responses in (['inactive\n'],['active\n',props.replace('running','dead')],['active\n',props,'']):
            with mock.patch.object(b,'run',side_effect=responses),mock.patch.object(b,'config_hashes',return_value={}):
                with self.assertRaises(ValueError):b.chrony_state(BASE)

class CutoffTests(unittest.TestCase):
    def timer_run(self,changes=None,action=None,deadline=None):
        values={'LoadState':'loaded','ActiveState':'active','SubState':'waiting','Triggers':c.CUTOFF+'.service',
                'NextElapseUSecRealtime':'Thu 2026-10-29 20:15:00 UTC','AccuracyUSec':'1s','RandomizedDelayUSec':'0'}
        values.update(changes or {})
        command=action or '{ path=/usr/bin/systemctl ; argv[]=/usr/bin/systemctl stop '+c.ACL_UNIT+' '+c.PREP_UNIT+' ; ignore_errors=no ; }'
        def run(args):
            if args[0]=='/usr/bin/systemd-run':return ''
            if args[0]=='/usr/bin/date':return str(deadline or c.epoch(SCHEDULE['work_stop']))
            if args[2].endswith('.timer'):return '\n'.join(k+'='+v for k,v in values.items())
            return 'LoadState=loaded\nActiveState=inactive\nExecStart='+command
        return run

    def test_schedule_hash_and_cleanup_budgets(self):
        p=HERE/'schedule.synthetic-test-only.json';sha=hashlib.sha256(p.read_bytes()).hexdigest()
        self.assertEqual(c.load_schedule(p,sha),SCHEDULE)
        with self.assertRaises(ValueError):c.load_schedule(p,'0'*64)
        for key,value in [('export_by',SCHEDULE['work_stop']),('cleanup_by',SCHEDULE['export_by']),
                          ('vm_delete',SCHEDULE['cleanup_by']),('absence_by',SCHEDULE['vm_delete']),
                          ('run','wrong'),('work_stop','2026-10-29T20:15:00+00:00')]:
            with tempfile.TemporaryDirectory() as td:
                p=Path(td)/'schedule';p.write_text(json.dumps({**SCHEDULE,key:value}))
                with self.assertRaises(ValueError):c.load_schedule(p,hashlib.sha256(p.read_bytes()).hexdigest())

    def test_remaining_execution_budget_and_expiry(self):
        c.check_budget(SCHEDULE,NOW)
        for now in (c.epoch(SCHEDULE['start'])-1,c.epoch(SCHEDULE['work_stop'])-359,c.epoch(SCHEDULE['work_stop'])+1):
            with self.assertRaises(ValueError):c.check_budget(SCHEDULE,now)

    def test_timer_creation_and_verification_precede_launch(self):
        events=[];fake=self.timer_run()
        def run(args):events.append(args[0]);return fake(args)
        c.arm_then_launch(SCHEDULE,run,lambda:events.append('launch'),NOW)
        self.assertEqual(events[0],'/usr/bin/systemd-run');self.assertEqual(events[-1],'launch')
        self.assertIn('/usr/bin/date',events[:-1])

    def test_creation_failure_never_launches(self):
        launch=mock.Mock()
        with self.assertRaises(RuntimeError):c.arm_then_launch(SCHEDULE,mock.Mock(side_effect=RuntimeError('timer failed')),launch,NOW)
        launch.assert_not_called()

    def test_timer_verification_failures_never_launch(self):
        for changes in ({'ActiveState':'inactive'},{'SubState':'dead'},{'Triggers':'unrelated.service'},
                        {'NextElapseUSecRealtime':'n/a'},{'AccuracyUSec':'1min'},{'RandomizedDelayUSec':'5s'}):
            launch=mock.Mock()
            with self.assertRaises(ValueError):c.arm_then_launch(SCHEDULE,self.timer_run(changes),launch,NOW)
            launch.assert_not_called()
        for fake in (self.timer_run(deadline=c.epoch(SCHEDULE['work_stop'])+60),
                     self.timer_run(action='{ path=/usr/bin/systemctl ; argv[]=/usr/bin/systemctl stop unrelated.service ; }')):
            with self.assertRaises(ValueError):c.verify_cutoff(SCHEDULE,fake,NOW)

    def test_bootstrap_command_is_isolated_and_pinned(self):
        cmd=launcher.bootstrap_command('a'*64,True)
        for option in ('--property=PrivateNetwork=yes','--property=PrivateTmp=yes','--property=ProtectHome=yes',
                       '--property=KillMode=control-group','--property=RuntimeMaxSec=300','--property=TimeoutStopSec=30'):
            self.assertIn(option,cmd)
        self.assertIn('--install-approved',cmd);self.assertNotIn('--install-approved',launcher.bootstrap_command('a'*64,False))

    def test_context_rejects_wrong_pid_cgroup_or_isolation(self):
        state={'MainPID':'123','ControlGroup':'/system.slice/'+c.ACL_UNIT,'User':'root','Group':'root',
               'PrivateNetwork':'yes','PrivateTmp':'yes','ProtectHome':'yes','KillMode':'control-group',
               'SendSIGKILL':'yes','RuntimeMaxUSec':'5min','TimeoutStopUSec':'30s','NoNewPrivileges':'yes','Delegate':'no'}
        def rendered(d):return '\n'.join(k+'='+v for k,v in d.items())
        cg='0::'+state['ControlGroup']
        c.verify_acl_context(lambda args:rendered(state),123,cg)
        for k,value in [('MainPID','1'),('PrivateNetwork','no'),('KillMode','process'),('RuntimeMaxUSec','infinity'),('ControlGroup','/other')]:
            with self.assertRaises(ValueError):c.verify_acl_context(lambda args:rendered({**state,k:value}),123,cg)

    def test_evidence_persistence_failure_prevents_launch(self):
        launch=mock.Mock()
        with self.assertRaises(OSError):
            c.arm_then_launch(SCHEDULE,self.timer_run(),launch,NOW,persist=mock.Mock(side_effect=OSError('full evidence disk')))
        launch.assert_not_called()

class ACLTests(unittest.TestCase):
    def child(self,groups=None,uid=42,read=b'ACL_READ_PROBE',write=False,create=False,traverse=True):
        moves=[]
        class FakePath:
            def __init__(self,name):self.name=name
            def __truediv__(self,name):return FakePath(self.name+'/'+name)
            def read_bytes(self):return read
            def open(self,mode):
                if (mode=='ab' and write) or (mode=='xb' and create):return object()
                raise PermissionError('synthetic denial')
        def chdir(path):
            moves.append(path.name)
            if not traverse:raise PermissionError('synthetic traversal denial')
        fake_os=types.SimpleNamespace(getuid=lambda:uid,geteuid=lambda:uid,getgid=lambda:65534,
            getegid=lambda:65534,getgroups=lambda:groups or [],chdir=chdir)
        modules={'os':fake_os,'pathlib':types.SimpleNamespace(Path=FakePath),
                 'sys':types.SimpleNamespace(argv=['child','/probe','42','65534'])}
        def importer(name,*a,**kw):return modules[name]
        output=io.StringIO()
        with mock.patch.object(builtins,'__import__',side_effect=importer),contextlib.redirect_stdout(output):
            exec(compile(b.ACL_CHILD,'synthetic-acl-child','exec'),{})
        return moves,output.getvalue()

    def test_acl_child_traverses_reads_and_denies_writes(self):
        moves,output=self.child();self.assertEqual(moves,['/probe/traverse'])
        self.assertIn('ACL_UID_READ_TRAVERSE_DENIAL_PASS 42 65534 []',output)

    def test_acl_child_rejects_root_groups_and_permission_failures(self):
        for kw in ({'uid':0},{'groups':[0]},{'read':b'wrong'},{'write':True},{'create':True},{'traverse':False}):
            with self.assertRaises((RuntimeError,PermissionError)):self.child(**kw)

    def test_acl_listing_requires_named_identity_and_effective_traversal(self):
        text='user::rwx\nuser:42:r-x\ngroup::---\nmask::r-x\nother::---\n'
        b.check_acl_text(text,42,True)
        for invalid in (text.replace('42','0'),text.replace('mask::r-x','mask::---'),text.replace('user:42:r-x','user:42:r--'),text+'default:user::rwx\n'):
            with self.assertRaises(ValueError):b.check_acl_text(invalid,42,True)

    def test_failed_probe_retains_owned_directory_and_evidence(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)/'probe';root.mkdir()
            fake_pwd=types.SimpleNamespace(getpwnam=lambda name:types.SimpleNamespace(pw_uid=42,pw_gid=65534))
            with mock.patch.dict('sys.modules',{'pwd':fake_pwd}),mock.patch.object(b.tempfile,'mkdtemp',return_value=str(root)),\
                 mock.patch.object(b.os,'O_NOFOLLOW',0,create=True),mock.patch.object(b,'run',side_effect=RuntimeError('setfacl failure')),\
                 mock.patch.object(b,'record') as record:
                with self.assertRaises(RuntimeError):b.native_acl_probe()
            self.assertTrue(root.exists());self.assertEqual(record.call_args_list[0].args[0],'acl-probe-owned-path')

    def test_native_probe_uses_named_acl_and_dropped_credentials(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)/'probe';root.mkdir();acl={};calls=[]
            fake_pwd=types.SimpleNamespace(getpwnam=lambda name:types.SimpleNamespace(pw_uid=42,pw_gid=65534))
            def run(args,**kw):
                calls.append((args,kw))
                if args[0].endswith('/setfacl'):
                    acl[args[-1]]=args[1].removeprefix('--set=').replace(',','\n')+'\n';return ''
                if args[0].endswith('/getfacl'):return acl[args[-1]]
                self.assertEqual(kw,{'user':42,'group':65534,'extra_groups':[]})
                return 'ACL_UID_READ_TRAVERSE_DENIAL_PASS 42 65534 []\n'
            with mock.patch.dict('sys.modules',{'pwd':fake_pwd}),mock.patch.object(b.tempfile,'mkdtemp',return_value=str(root)),\
                 mock.patch.object(b.os,'O_NOFOLLOW',0,create=True),mock.patch.object(b,'run',side_effect=run),mock.patch.object(b,'record') as record:
                b.native_acl_probe()
            self.assertEqual(len([x for x in calls if x[0][0].endswith('/setfacl')]),3)
            self.assertEqual(record.call_args_list[-1].args[0],'acl-functional-pass')

if __name__=='__main__':unittest.main()
