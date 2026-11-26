"""Future disposable-Ubuntu backend for the R4 v3 coordinator. Not run locally.

All commands use argv arrays, fixed absolute binaries, bounded waits and exact
run names. Owner admission is an external signed/hash-pinned input, not inferred
from the existence of this script.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import time

import cutoff_helper_v4 as cutoff
import launch_registry_v1 as registry
import timer_binding_v1 as timer
import trial_coordinator_v1 as flow
import systemd_show_v1 as codec


ENV={'PATH':'/usr/sbin:/usr/bin:/sbin:/bin','LC_ALL':'C'}


def approved_package_delta(before,after):
    flow.need(isinstance(before,list) and isinstance(after,list),
              'package inventory not a list')
    for rows in (before,after):
        flow.need(all(isinstance(row,list) and len(row)==4 and
                      all(isinstance(x,str) and x for x in row) for row in rows),
                  'malformed package inventory row')
        flow.need(len({row[0] for row in rows})==len(rows),
                  'duplicate package inventory row')
    b={tuple(row) for row in before};a={tuple(row) for row in after}
    approved=('acl','amd64','2.3.2-1build1.1','install ok installed')
    flow.need((approved in b and a==b) or
              (approved not in b and a-b=={approved} and not b-a),
              'package inventory changed beyond approved ACL/no-op')
    return True


class LinuxBackend:
    def __init__(self, directory: Path, approved_path: Path, approved_sha256: str):
        flow.need(sys.platform=='linux' and os.geteuid()==0, 'requires disposable Linux root')
        self.directory=Path(directory)
        registry.private_dir(self.directory)
        self.approved_path=Path(approved_path)
        self.approved_sha256=approved_sha256
        self.handles={}
        self.sequence=0

    def now(self):
        return time.time()

    def record(self, label: str, value: dict):
        flow.need(re.fullmatch(r'[a-z0-9-]{2,60}',label) is not None,
                  'invalid evidence label')
        self.sequence+=1
        name=f'{self.sequence:04d}-{label}.json'
        return cutoff.durable_receipt(self.directory/name, value)

    def _run(self, argv, timeout=15):
        started=self.now()
        try:
            result=subprocess.run(argv,capture_output=True,text=True,timeout=timeout,
                                  check=False,env=ENV)
            value={'argv':argv,'started_epoch':started,'finished_epoch':self.now(),
                   'exit':result.returncode,'stdout':result.stdout,'stderr':result.stderr,
                   'timeout':False}
        except subprocess.TimeoutExpired as exc:
            value={'argv':argv,'started_epoch':started,'finished_epoch':self.now(),
                   'exit':None,'stdout':str(exc.stdout or ''),'stderr':str(exc.stderr or ''),
                   'timeout':True}
        self.record('command',value)
        flow.need(not value['timeout'] and value['exit']==0,
                  'native command failed or timed out: '+argv[0])
        return value

    def preflight(self, plan, config, binding):
        self._mode=plan['mode']
        registry.private_dir(self.directory)
        flow.need(str(self.directory)==binding['registry_dir'],
                  'private evidence path differs from timer binding')
        source=Path(__file__).absolute().parent
        flow.need(str(source)=='/srv/struvocivil-approved-'+config['run'],
                  'runtime source path differs from approved run')
        registry.private_dir(source)
        manifest=source/'RUNTIME-CODE-MANIFEST.json'
        cutoff.private_regular(manifest)
        code=cutoff.pinned_json(manifest,plan['packet_sha256'])
        required={'cutoff_helper_v4.py','launch_registry_v1.py','timer_binding_v1.py',
                  'systemd_show_v1.py','trial_coordinator_v1.py',
                  'linux_systemd_backend_v1.py','cache_receipt_v1.py',
                  'dummy_workload_v1.py'}
        flow.need(isinstance(code,dict) and code.get('schema')==1 and
                  isinstance(code.get('files'),dict) and set(code['files'])==required,
                  'runtime code manifest incomplete')
        for name,digest in code['files'].items():
            path=source/name
            cutoff.private_regular(path)
            flow.need(re.fullmatch(r'[0-9a-f]{64}',digest) is not None and
                      hashlib.sha256(path.read_bytes()).hexdigest()==digest,
                      'runtime code SHA mismatch: '+name)
        flow.need(self.approved_path==self.directory/'owner-admission.json',
                  'owner approval path not private/bound')
        cutoff.private_regular(self.approved_path)
        flow.need(self.approved_sha256==plan['owner_approval_sha256'],
                  'owner approval SHA not bound to plan')
        approval=cutoff.pinned_json(self.approved_path,self.approved_sha256)
        flow.need(approval=={'decision':'APPROVED_DISPOSABLE_SYSTEMD_TEST',
                             'mode':plan['mode'],'run':plan['run'],
                             'schedule_sha256':plan['schedule_sha256'],
                             'packet_sha256':plan['packet_sha256']},
                  'owner approval scope mismatch')
        for name,digest in (('cutoff-config.json',plan['config_sha256']),
                            ('timer-binding.json',plan['binding_sha256'])):
            path=self.directory/name
            cutoff.private_regular(path)
            cutoff.pinned_json(path,digest)
        timer.validate(binding,config,Path(__file__).with_name('cutoff_helper_v4.py').read_bytes())
        flow.need(cutoff.LinuxAdapter().boot_id()==config['boot_id'],
                  'boot identity differs from approval')
        return {'status':'OWNER_ADMITTED_DISPOSABLE_TEST','mode':plan['mode'],
                'run':plan['run'],'schedule_sha256':plan['schedule_sha256']}

    def arm_timer(self, config, binding):
        command=timer.timer_command(binding,config,
                                    Path(__file__).with_name('cutoff_helper_v4.py').read_bytes())
        result=self._run(command,timeout=20)
        observed=timer.read_live(binding,config,
                                 Path(__file__).with_name('cutoff_helper_v4.py').read_bytes())
        self.record('timer-live-raw',observed)
        action=command[command.index('/usr/bin/python3'):]
        arm={'run':config['run'],'schedule_sha256':config['schedule_sha256'],
             'timer_unit':binding['timer_unit'],'helper_sha256':binding['helper_sha256'],
             'config_sha256':binding['config_sha256'],'timer_state':'active/waiting',
             'action_argv':action,'next_elapse_utc':config['work_stop_utc']}
        timer.validate_arm_receipt(binding,config,arm,
                                   Path(__file__).with_name('cutoff_helper_v4.py').read_bytes())
        cutoff.durable_receipt(self.directory/'timer-armed.json',arm)
        return {'status':'TIMER_ARMED_VERIFIED','run':config['run'],
                'schedule_sha256':config['schedule_sha256'], 'command_exit':result['exit'],
                'raw_properties_sha256':hashlib.sha256(json.dumps(observed,sort_keys=True).encode()).hexdigest()}

    def _worker_command(self,unit,workload_sha256,config,binding):
        role='acl' if unit.endswith('-acl.service') else 'prep'
        flow.need(unit==config['run']+'-'+role+'.service','wrong worker unit')
        workload=self.directory/(role+'-workload.json')
        cutoff.private_regular(workload)
        cutoff.pinned_json(workload,workload_sha256)
        source='/srv/struvocivil-approved-'+config['run']+'/launch_registry_v1.py'
        flow.need(hashlib.sha256(Path(__file__).with_name('launch_registry_v1.py').read_bytes()).hexdigest()==
                  binding['registry_generator_sha256'],'registry generator changed')
        return ['/usr/bin/systemd-run','--unit='+unit,'--service-type=exec','--wait',
                '--property=User=root','--property=Group=root','--property=UMask=0077',
                '--property=PrivateNetwork=yes','--property=PrivateTmp=yes',
                '--property=ProtectHome=yes','--property=ProtectSystem=strict',
                '--property=ReadWritePaths='+str(self.directory),
                '--property=NoNewPrivileges=yes','--property=KillMode=control-group',
                '--property=SendSIGKILL=yes','--property=RuntimeMaxSec=1800',
                '--property=TimeoutStopSec=30','/usr/bin/python3','-I','-B',source,
                'worker','--config',str(self.directory/'cutoff-config.json'),
                '--config-sha256',binding['config_sha256'],
                '--binding',str(self.directory/'timer-binding.json'),
                '--binding-sha256',hashlib.sha256((json.dumps(binding,sort_keys=True,separators=(',',':'))+'\n').encode()).hexdigest(),
                '--directory',str(self.directory),'--unit',unit,
                '--workload-json',str(workload),'--workload-sha256',workload_sha256]

    def start_worker(self,unit,workload_sha256,config,binding):
        command=self._worker_command(unit,workload_sha256,config,binding)
        flow.need(unit not in self.handles,'worker already launched')
        process=subprocess.Popen(command,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                                 text=True,env=ENV)
        self.handles[unit]={'process':process,'argv':command,'started_epoch':self.now()}
        return {'unit':unit,'started':True,'launcher_pid':process.pid,
                'command_sha256':hashlib.sha256((json.dumps(command,separators=(',',':'))+'\n').encode()).hexdigest()}

    def wait_registrations(self,units,by_epoch):
        while self.now()<by_epoch:
            if any(self.handles[u]['process'].poll() is not None for u in units):
                raise flow.CoordinationFailure('worker exited before both registrations')
            if all((self.directory/(u+'.fragment.json')).is_file() for u in units):
                for u in units:
                    registry.read_fragment(self.directory,u)
                states={u:cutoff.LinuxAdapter().unit(u) for u in units}
                return {'units':set(units),'all_live':all(
                    states[u]['LoadState']=='loaded' and states[u]['ActiveState']=='active'
                    for u in units)}
            time.sleep(.1)
        raise flow.CoordinationFailure('registration absolute deadline exceeded')

    def seal_registry(self,config,binding):
        return registry.seal_linux(config,binding,self.directory)

    def release_acl(self,config,binding):
        registry.release_unit(config,binding,self.directory,config['run']+'-acl.service',None)

    def release_prep(self,config,binding,ready,mode):
        name='bootstrap-ready.json' if mode=='qualification' else 'dummy-acl-ready.json'
        path=self.directory/name
        cutoff.private_regular(path)
        raw=cutoff.pinned_json(path,ready['raw_receipt_sha256'])
        registry.release_unit(config,binding,self.directory,config['run']+'-prep.service',
                              raw,dummy_only=(mode=='dummy_control_only'))

    def wait_unit(self,unit,by_epoch):
        item=self.handles[unit]
        remaining=by_epoch-self.now()
        flow.need(remaining>0,'unit completion deadline exceeded')
        try:
            stdout,stderr=item['process'].communicate(timeout=remaining)
        except subprocess.TimeoutExpired as exc:
            raise flow.CoordinationFailure('unit completion timeout: '+unit) from exc
        shown=self._run(['/usr/bin/systemctl','show',unit,'--no-pager',
                         '--property=Id','--property=LoadState',
                         '--property=ActiveState','--property=Result',
                         '--property=ExecMainCode','--property=ExecMainStatus',
                         '--property=InvocationID'],timeout=10)
        props=codec.properties(shown['stdout'],('Id','LoadState','ActiveState',
            'Result','ExecMainCode','ExecMainStatus','InvocationID'))
        fragment=self.directory/(unit+'.fragment.json')
        cutoff.private_regular(fragment)
        row=json.loads(fragment.read_text())
        flow.need(props['Id']==unit and props['InvocationID']==row['invocation_id'],
                  'completed unit invocation identity changed/unavailable')
        journal=self._journal(unit,item['started_epoch'])
        value={'unit':unit,'launcher_exit':item['process'].returncode,
               'service_result':props['Result'] if props['LoadState']=='loaded' else 'UNKNOWN',
               'main_exit':0 if props['ExecMainCode']=='1' and
                   props['ExecMainStatus']=='0' and props['ActiveState']=='inactive' else None,
               'stdout_sha256':hashlib.sha256(stdout.encode()).hexdigest(),
               'stderr_sha256':hashlib.sha256(stderr.encode()).hexdigest(),
               'journal_sha256':hashlib.sha256(journal.encode()).hexdigest(),
               'stdout':stdout,'stderr':stderr,'journal':journal,
               'raw_service':shown['stdout']}
        self.record('unit-completion',value)
        return value

    def _journal(self,unit,since):
        since_text=str(int(since)-1)
        result=self._run(['/usr/bin/journalctl','--no-pager','--output=short-iso-precise',
                          '--unit='+unit,'--since=@'+since_text],timeout=15)
        flow.need(bool(result['stdout'].strip()),'unit journal missing: '+unit)
        return result['stdout']

    def verify_acl_ready(self,config,mode):
        name='bootstrap-ready.json' if mode=='qualification' else 'dummy-acl-ready.json'
        path=self.directory/name
        cutoff.private_regular(path)
        raw=path.read_bytes();data=json.loads(raw)
        digest=hashlib.sha256(raw).hexdigest()
        flow.need(data.get('schedule_sha256')==config['schedule_sha256'] and
                  data.get('boot_id')==config['boot_id'],'ACL readiness binding mismatch')
        if mode=='dummy_control_only':
            flow.need(data=={'status':'DUMMY_ACL_READY_NOT_QUALIFIED',
                             'schedule_sha256':config['schedule_sha256'],
                             'boot_id':config['boot_id'],'dummy_workload':True},
                      'dummy readiness receipt mismatch')
            return {**data,'raw_receipt_sha256':digest}
        flow.need(data.get('status')=='BOOTSTRAP_NATIVE_FUNCTIONAL_READY' and
                  re.fullmatch(r'[0-9a-f]{64}',data.get('packages_sha256','')),
                  'ACL bootstrap status/packet mismatch')
        functional=self.directory/'acl-functional-pass.json'
        cutoff.private_regular(functional)
        func_raw=functional.read_bytes();func=json.loads(func_raw)
        flow.need(set(func)=={'path','uid','stdout','setfacl_exit','getfacl_exit','apt_probe_exit'}
                  and func.get('uid')==42 and func.get('setfacl_exit')==0 and
                  func.get('getfacl_exit')==0 and func.get('apt_probe_exit')==0 and
                  isinstance(func.get('path'),str) and func['path'].startswith('/srv/') and
                  isinstance(func.get('stdout'),str) and
                  func['stdout'].startswith('ACL_UID_READ_TRAVERSE_DENIAL_PASS 42 '),
                  'named _apt ACL functional output missing')
        package_query=self._run(['/usr/bin/dpkg-query','-W',
                                 '-f=${Package}\t${Architecture}\t${Version}\t${Status}',
                                 'acl:amd64'],timeout=10)
        chrony=self._run(['/usr/bin/systemctl','is-active','chrony'],timeout=10)
        flow.need(package_query['stdout'].strip()==
                  'acl\tamd64\t2.3.2-1build1.1\tinstall ok installed' and
                  chrony['stdout'].strip()=='active','actual ACL/chrony state mismatch')
        before=self.directory/'packages-before.json';after=self.directory/'packages-after.json'
        for file in (before,after):cutoff.private_regular(file)
        approved_package_delta(json.loads(before.read_text()),json.loads(after.read_text()))
        chrony_before=self.directory/'chrony-before.json'
        chrony_after=self.directory/'chrony-after.json'
        for file in (chrony_before,chrony_after):cutoff.private_regular(file)
        flow.need(chrony_before.read_bytes()==chrony_after.read_bytes() and
                  json.loads(chrony_after.read_text()).get('ActiveState')=='active',
                  'chrony changed during ACL bootstrap')
        return {**data,'raw_receipt_sha256':digest,
                'raw_functional_sha256':hashlib.sha256(func_raw).hexdigest(),
                'named_apt_access':True,'chrony_unchanged':True,
                'package_delta_only_acl':True}

    def wait_cutoff(self,config,binding,by_epoch):
        stop=cutoff.utc_epoch(config['work_stop_utc'])
        while self.now()<stop:
            time.sleep(min(.25,stop-self.now()))
        while self.now()<by_epoch:
            path=self.directory/'cutoff-fire.json'
            if path.is_file():
                cutoff.private_regular(path)
                raw=path.read_bytes();value=json.loads(raw)
                flow.need(value.get('schema')==2 and value.get('run')==config['run'] and
                          value.get('boot_id')==config['boot_id'] and
                          value.get('schedule_sha256')==config['schedule_sha256'],
                          'cutoff receipt run/boot/schedule binding mismatch')
                service=self._run(['/usr/bin/systemctl','show',binding['timer_unit']+'.service',
                                   '--no-pager','--property=Result','--property=ExecMainCode',
                                   '--property=ExecMainStatus'],timeout=10)
                props=codec.properties(service['stdout'],('Result','ExecMainCode','ExecMainStatus'))
                flow.need(props['ExecMainCode'] == '1' and
                          re.fullmatch(r'\d+',props['ExecMainStatus']) is not None,
                          'cutoff service exit fields unavailable')
                journal=self._journal(binding['timer_unit']+'.service',stop-1)
                return {'service_result':props['Result'],'service_exit':int(props['ExecMainStatus']),
                        'receipt_status':value.get('status'),'run':value.get('run'),
                        'boot_id':value.get('boot_id'),
                        'schedule_sha256':value.get('schedule_sha256'),
                        'surviving_processes':value.get('process_check',{}).get('survivors'),
                        'cgroup_pids':[pid for x in value.get('cgroups',{}).values()
                                       for pid in x.get('pids',[])],
                        'fired_epoch':value.get('fired_utc_epoch'),
                        'journal_sha256':hashlib.sha256(journal.encode()).hexdigest(),
                        'receipt_sha256':hashlib.sha256(raw).hexdigest(),
                        'mode':self._mode,'raw_service':service['stdout'],'journal':journal}
            time.sleep(.1)
        raise flow.CoordinationFailure('cutoff result missing/late')

    def recover_exact(self,started,plan,config,binding):
        """Best effort only; failed verification stays UNKNOWN and blocks admission."""
        observations=[]
        adapter=cutoff.LinuxAdapter()
        for unit in started:
            try:
                fragment=self.directory/(unit+'.fragment.json')
                cutoff.private_regular(fragment)
                row=json.loads(fragment.read_text())
                flow.need(row.get('unit')==unit and
                          row.get('boot_id')==config['boot_id'] and
                          row.get('schedule_sha256')==config['schedule_sha256'],
                          'recovery fragment binding mismatch')
                state=adapter.unit(unit)
                flow.need(state['Id']==unit,'recovery unit name mismatch')
                if state['LoadState']=='loaded' and state['ActiveState']=='active':
                    flow.need(state['ControlGroup']=='/system.slice/'+unit and
                              state['InvocationID']==row['invocation_id'] and
                              state['MainPID']==row['pid'],
                              'recovery unit identity mismatch')
                    observations.append({'unit':unit,'stop':self._run(
                        ['/usr/bin/systemctl','stop',unit],timeout=20)})
                else:
                    flow.need(state['LoadState']=='not-found' and
                              state['ActiveState']=='inactive' or
                              state['LoadState']=='loaded' and
                              state['ActiveState']=='inactive',
                              'recovery unit state unavailable')
                post=adapter.unit(unit)
                observations.append({'unit':unit,'post':post,
                  'cgroup':adapter.cgroup('/system.slice/'+unit)})
            except Exception as exc:
                observations.append({'unit':unit,'error':str(exc)})
        timer_unit=binding['timer_unit']+'.timer'
        try:
            result=self._run(['/usr/bin/systemctl','show',timer_unit,'--no-pager',
                              '--property=Id','--property=LoadState',
                              '--property=ActiveState','--property=Transient',
                              '--property=Triggers'],timeout=10)
            props=codec.properties(result['stdout'],
                ('Id','LoadState','ActiveState','Transient','Triggers'))
            flow.need(props['Id']==timer_unit,'timer identity changed')
            row={'timer':timer_unit,'before':props}
            if props['LoadState']=='loaded' and props['ActiveState']=='active':
                flow.need(props['Transient']=='yes' and
                          props['Triggers']==binding['timer_unit']+'.service',
                          'active timer not the approved transient timer')
                row['stop']=self._run(['/usr/bin/systemctl','stop',timer_unit],timeout=10)
            else:
                flow.need(props['LoadState'] in ('loaded','not-found') and
                          props['ActiveState']=='inactive',
                          'timer state unavailable')
            final=self._run(['/usr/bin/systemctl','show',timer_unit,'--no-pager',
                             '--property=Id','--property=LoadState',
                             '--property=ActiveState'],timeout=10)
            row['after']=codec.properties(final['stdout'],
                ('Id','LoadState','ActiveState'))
            flow.need(row['after']['Id']==timer_unit and
                      row['after']['ActiveState']=='inactive' and
                      row['after']['LoadState'] in ('loaded','not-found'),
                      'timer not quiescent after cleanup')
            observations.append(row)
        except Exception as exc:
            observations.append({'timer':timer_unit,'error':str(exc)})
        survivors=[p for p in adapter.processes() if config['run'] in p['cmdline'] or
                   any(p['cgroup'].startswith('/system.slice/'+u) for u in started)]
        observations.append({'surviving_processes':survivors})
        self.record('partial-launch-recovery',{'observations':observations})
        units_quiet=not survivors and all('error' not in x and
            ('post' not in x or (x['post']['ActiveState']=='inactive' and not x['cgroup']['pids']))
            for x in observations if 'unit' in x)
        timer_quiet=not any('timer' in x and 'error' in x for x in observations)
        result={'units_quiescent':units_quiet,'timer_quiescent':timer_quiet,
                'raw_evidence_sha256':hashlib.sha256(json.dumps(observations,sort_keys=True).encode()).hexdigest()}
        return result

    def cleanup_exact(self,started,plan,config,binding):
        return self.recover_exact(started,plan,config,binding)

    def set_mode(self,mode):
        self._mode=mode
