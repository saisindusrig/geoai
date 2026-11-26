"""R4 v3 review-only coordinator for a future admitted disposable Linux test.

No work occurs at import. The injected backend owns real command execution and
durable evidence; the state machine prevents qualification work until timer,
both registrations, registry sealing, and ordered release succeed.
"""

from __future__ import annotations

import datetime as dt
import argparse
import hashlib
import json
from pathlib import Path
import re
import stat
import sys
if __name__ == "__main__" and sys.flags.isolated:
    _source=Path(__file__).absolute()
    _file,_parent=_source.lstat(),_source.parent.lstat()
    if (not stat.S_ISREG(_file.st_mode) or _file.st_uid!=0 or
        stat.S_IMODE(_file.st_mode)!=0o600 or
        not stat.S_ISDIR(_parent.st_mode) or _parent.st_uid!=0 or
        stat.S_IMODE(_parent.st_mode)!=0o700):
        raise RuntimeError('untrusted isolated Python source directory')
    sys.path.insert(0,str(_source.parent))

import cutoff_helper_v4 as cutoff


class CoordinationFailure(RuntimeError):
    pass


def need(ok, message):
    if not ok:
        raise CoordinationFailure(message)


def validate_plan(plan: dict, config: dict, binding: dict, now: float) -> None:
    keys = {'schema','mode','run','schedule_sha256','config_sha256','binding_sha256',
            'owner_approval_sha256','packet_sha256','registration_by','acl_by','prep_by',
            'cutoff_by','export_by','cleanup_by','absence_by','workload_sha256'}
    need(isinstance(plan, dict) and set(plan) == keys and plan['schema'] == 1,
         'plan fields mismatch')
    need(plan['mode'] in ('qualification','dummy_control_only') and
         plan['run'] == config['run'] == binding['run'] and
         plan['schedule_sha256'] == config['schedule_sha256'] == binding['schedule_sha256'],
         'mode/run/schedule mismatch')
    for key in ('config_sha256','binding_sha256','owner_approval_sha256',
                'packet_sha256','schedule_sha256'):
        need(isinstance(plan[key],str) and re.fullmatch(r'[0-9a-f]{64}',plan[key]),
             'missing admission SHA: '+key)
    raw=(json.dumps(config,sort_keys=True,separators=(',',':'))+'\n').encode()
    need(hashlib.sha256(raw).hexdigest()==plan['config_sha256'] == binding['config_sha256'],
         'config SHA mismatch')
    bound=(json.dumps(binding,sort_keys=True,separators=(',',':'))+'\n').encode()
    need(hashlib.sha256(bound).hexdigest()==plan['binding_sha256'], 'binding SHA mismatch')
    workload=plan['workload_sha256']
    need(isinstance(workload,dict) and set(workload)=={'acl','prep'} and
         all(isinstance(h,str) and re.fullmatch(r'[0-9a-f]{64}',h) for h in workload.values()),
         'missing workload hashes')
    times={k:cutoff.utc_epoch(plan[k]) for k in ('registration_by','acl_by','prep_by',
          'cutoff_by','export_by','cleanup_by','absence_by')}
    stop=cutoff.utc_epoch(config['work_stop_utc'])
    need(now < times['registration_by'] < times['acl_by'] < times['prep_by'] < stop and
         stop <= times['cutoff_by'] <= cutoff.utc_epoch(config['finish_by_utc']) and
         times['cutoff_by'] < times['export_by'] < times['cleanup_by'] < times['absence_by'] and
         times['absence_by']-now <= 7200, 'invalid/breached absolute deadlines')
    if plan['mode']=='dummy_control_only':
        need(stop-now<=600, 'dummy systemd control window exceeds ten minutes')


def accepted_completion(value: dict, unit: str) -> None:
    need(isinstance(value,dict) and value.get('unit')==unit and
         value.get('launcher_exit')==0 and value.get('service_result')=='success' and
         value.get('main_exit')==0 and value.get('journal_sha256') and
         re.fullmatch(r'[0-9a-f]{64}',value['journal_sha256']) and
         value.get('stdout_sha256') and re.fullmatch(r'[0-9a-f]{64}',value['stdout_sha256']) and
         value.get('stderr_sha256') and re.fullmatch(r'[0-9a-f]{64}',value['stderr_sha256']),
         'unit completion/diagnostic evidence missing or failed: '+unit)


def accepted_acl(value: dict, config: dict, mode: str) -> None:
    need(isinstance(value,dict) and value.get('schedule_sha256')==config['schedule_sha256']
         and value.get('boot_id')==config['boot_id'] and
         isinstance(value.get('raw_receipt_sha256'),str) and
         re.fullmatch(r'[0-9a-f]{64}',value['raw_receipt_sha256']),
         'ACL readiness receipt not independently bound')
    if mode=='qualification':
        need(value.get('status')=='BOOTSTRAP_NATIVE_FUNCTIONAL_READY' and
             value.get('named_apt_access') is True and value.get('chrony_unchanged') is True and
             value.get('package_delta_only_acl') is True and
             value.get('raw_functional_sha256') and
             re.fullmatch(r'[0-9a-f]{64}',value['raw_functional_sha256']),
             'native ACL functional evidence incomplete')
    else:
        need(value.get('status')=='DUMMY_ACL_READY_NOT_QUALIFIED' and
             value.get('dummy_workload') is True,
             'dummy readiness cannot masquerade as qualification')


def accepted_cutoff(value: dict, config: dict, mode: str) -> None:
    need(isinstance(value,dict) and value.get('service_result')=='success' and
         value.get('service_exit')==0 and value.get('receipt_status')=='CUTOFF_QUIESCENCE_PASS' and
         value.get('run')==config['run'] and
         value.get('boot_id')==config['boot_id'] and
         value.get('schedule_sha256')==config['schedule_sha256'] and
         value.get('surviving_processes')==[] and value.get('cgroup_pids')==[] and
         value.get('fired_epoch') is not None and
         cutoff.utc_epoch(config['work_stop_utc']) <= value['fired_epoch'] <=
         cutoff.utc_epoch(config['work_stop_utc'])+config['max_late_seconds'] and
         value.get('journal_sha256') and re.fullmatch(r'[0-9a-f]{64}',value['journal_sha256']) and
         value.get('receipt_sha256') and re.fullmatch(r'[0-9a-f]{64}',value['receipt_sha256']) and
         value.get('mode')==mode, 'actual cutoff firing/quiescence evidence incomplete')


def run(plan: dict, config: dict, binding: dict, backend) -> dict:
    """Bounded state machine. Backend methods are mocked locally, real only on approval."""
    state={'schema':1,'status':'FAIL','run':plan.get('run') if isinstance(plan,dict) else None,
           'phase':'preflight','events':[],'recovery':None}
    started=[]
    failure=None
    try:
        validate_plan(plan,config,binding,backend.now())
        admission=backend.preflight(plan,config,binding)
        need(admission=={'status':'OWNER_ADMITTED_DISPOSABLE_TEST','mode':plan['mode'],
                         'run':plan['run'],'schedule_sha256':plan['schedule_sha256']},
             'owner admission not independently verified')
        backend.record('admission',admission)
        state['phase']='timer'
        arm=backend.arm_timer(config,binding)
        need(arm.get('status')=='TIMER_ARMED_VERIFIED' and
             arm.get('run')==plan['run'] and arm.get('schedule_sha256')==plan['schedule_sha256'] and
             arm.get('command_exit')==0 and arm.get('raw_properties_sha256'),
             'timer creation/verification failed')
        backend.record('timer-armed',arm)
        state['events'].append('timer-armed')
        state['phase']='register'
        for role in ('acl','prep'):
            unit=plan['run']+'-'+role+'.service'
            launched=backend.start_worker(unit,plan['workload_sha256'][role],config,binding)
            need(launched.get('unit')==unit and launched.get('started') is True and
                 launched.get('command_sha256'), 'transient worker launch failed')
            started.append(unit)
            backend.record('started-'+role,launched)
        registered=backend.wait_registrations(started,cutoff.utc_epoch(plan['registration_by']))
        need(registered.get('units')==set(started) and registered.get('all_live') is True,
             'both live unit registrations not proven')
        sealed=backend.seal_registry(config,binding)
        cutoff.validate(config,sealed)
        backend.record('registry-sealed',{'status':'SEALED','units':list(sealed['units'])})
        state['events'].append('registry-sealed')
        state['phase']='acl'
        backend.release_acl(config,binding)
        acl=backend.wait_unit(started[0],cutoff.utc_epoch(plan['acl_by']))
        accepted_completion(acl,started[0])
        backend.record('acl-completed',acl)
        ready=backend.verify_acl_ready(config,plan['mode'])
        accepted_acl(ready,config,plan['mode'])
        backend.record('acl-ready',ready)
        state['events'].append('acl-ready')
        state['phase']='prep'
        backend.release_prep(config,binding,ready,plan['mode'])
        prep=backend.wait_unit(started[1],cutoff.utc_epoch(plan['prep_by']))
        accepted_completion(prep,started[1])
        backend.record('prep-completed',prep)
        state['events'].append('prep-completed')
        state['phase']='cutoff'
        cutoff_result=backend.wait_cutoff(config,binding,cutoff.utc_epoch(plan['cutoff_by']))
        accepted_cutoff(cutoff_result,config,plan['mode'])
        backend.record('cutoff-result',cutoff_result)
        state['events'].append('cutoff-verified')
        state['phase']='cleanup'
        cleanup=backend.cleanup_exact(started,plan,config,binding)
        need(cleanup.get('units_quiescent') is True and
             cleanup.get('timer_quiescent') is True and
             isinstance(cleanup.get('raw_evidence_sha256'),str) and
             re.fullmatch(r'[0-9a-f]{64}',cleanup['raw_evidence_sha256']),
             'identity-guarded local cleanup incomplete')
        backend.record('local-cleanup',cleanup)
        state['events'].append('local-cleanup-verified')
        state['status']='DUMMY_CONTROL_PASS_NOT_NATIVE_QUALIFICATION' if plan['mode']=='dummy_control_only' else 'INFRA_CONTROL_PASS_OWNER_EVIDENCE_REVIEW_REQUIRED'
    except Exception as exc:
        failure=CoordinationFailure(str(exc))
        state['error']=str(exc)
        state['phase_failed']=state['phase']
        try:
            state['recovery']=backend.recover_exact(started,plan,config,binding)
            need(state['recovery'].get('units_quiescent') is True and
                 state['recovery'].get('timer_quiescent') is True and
                 state['recovery'].get('raw_evidence_sha256'),
                 'partial-launch recovery incomplete')
        except Exception as recovery_error:
            state['recovery']={'status':'FAILED_OR_UNKNOWN','error':str(recovery_error)}
    backend.record('coordinator-final',state)
    if failure:
        raise failure
    return state


def main() -> None:
    """Future owner-admitted Linux entry point; no import-time action."""
    parser=argparse.ArgumentParser()
    parser.add_argument('--directory',type=Path,required=True)
    parser.add_argument('--plan-sha256',required=True)
    parser.add_argument('--owner-admission-sha256',required=True)
    args=parser.parse_args()
    from linux_systemd_backend_v1 import LinuxBackend
    backend=LinuxBackend(args.directory,args.directory/'owner-admission.json',
                         args.owner_admission_sha256)
    for name in ('coordinator-plan.json','cutoff-config.json','timer-binding.json'):
        cutoff.private_regular(args.directory/name)
    plan=cutoff.pinned_json(args.directory/'coordinator-plan.json',args.plan_sha256)
    need(args.owner_admission_sha256==plan.get('owner_approval_sha256'),
         'owner approval CLI pin differs from plan')
    config=cutoff.pinned_json(args.directory/'cutoff-config.json',plan['config_sha256'])
    binding=cutoff.pinned_json(args.directory/'timer-binding.json',plan['binding_sha256'])
    run(plan,config,binding,backend)


if __name__=='__main__':
    main()
