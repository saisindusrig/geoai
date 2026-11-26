"""Offline state-machine regressions. All backends are in-memory fakes."""
import copy
import datetime as dt
import hashlib
import json
import unittest

import trial_coordinator_v1 as flow
import cutoff_helper_v4 as cutoff
from test_cutoff_helper_v4 import CONFIG, REGISTRY, RUN, DEADLINE, UNITS, FakeAdapter
from test_r4_registry_timer import BINDING


def utc(epoch):
    return dt.datetime.fromtimestamp(epoch,dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def plan(mode='qualification'):
    return {'schema':1,'mode':mode,'run':RUN,'schedule_sha256':CONFIG['schedule_sha256'],
            'config_sha256':BINDING['config_sha256'],
            'binding_sha256':hashlib.sha256((json.dumps(BINDING,sort_keys=True,separators=(',',':'))+'\n').encode()).hexdigest(),
            'owner_approval_sha256':'b'*64,'packet_sha256':'c'*64,
            'registration_by':utc(DEADLINE-400),'acl_by':utc(DEADLINE-300),
            'prep_by':utc(DEADLINE-200),'cutoff_by':utc(DEADLINE+5),
            'export_by':utc(DEADLINE+300),'cleanup_by':utc(DEADLINE+600),
            'absence_by':utc(DEADLINE+900),
            'workload_sha256':{'acl':'d'*64,'prep':'e'*64}}


class FakeBackend:
    def __init__(self, mode='qualification', fail=None):
        self.mode=mode;self.fail=fail;self.calls=[];self.recovered=False
        self.ready={'schedule_sha256':CONFIG['schedule_sha256'],'boot_id':CONFIG['boot_id'],
                    'raw_receipt_sha256':'a'*64}
        if mode=='qualification':
            self.ready.update(status='BOOTSTRAP_NATIVE_FUNCTIONAL_READY',named_apt_access=True,
                chrony_unchanged=True,package_delta_only_acl=True,raw_functional_sha256='b'*64)
        else:
            self.ready.update(status='DUMMY_ACL_READY_NOT_QUALIFIED',dummy_workload=True)
    def step(self,name):
        self.calls.append(name)
        if self.fail==name:raise OSError('injected '+name)
    def now(self):return DEADLINE-500
    def preflight(self,p,c,b):
        self.step('preflight')
        return {'status':'OWNER_ADMITTED_DISPOSABLE_TEST','mode':p['mode'],
                'run':p['run'],'schedule_sha256':p['schedule_sha256']}
    def record(self,label,value):self.step('record-'+label)
    def arm_timer(self,c,b):
        self.step('arm-timer')
        return {'status':'TIMER_ARMED_VERIFIED','run':RUN,
                'schedule_sha256':c['schedule_sha256'],'command_exit':0,
                'raw_properties_sha256':'f'*64}
    def start_worker(self,unit,digest,c,b):
        self.step('start-'+unit)
        return {'unit':unit,'started':True,'command_sha256':'f'*64}
    def wait_registrations(self,started,by):
        self.step('register')
        return {'units':set(started),'all_live':True}
    def seal_registry(self,c,b):
        self.step('seal');return copy.deepcopy(REGISTRY)
    def release_acl(self,c,b):self.step('release-acl')
    def release_prep(self,c,b,r,m):self.step('release-prep')
    def wait_unit(self,u,by):
        self.step('wait-'+u)
        return {'unit':u,'launcher_exit':0,'service_result':'success','main_exit':0,
                'journal_sha256':'1'*64,'stdout_sha256':'2'*64,'stderr_sha256':'3'*64}
    def verify_acl_ready(self,c,m):
        self.step('acl-ready');return copy.deepcopy(self.ready)
    def wait_cutoff(self,c,b,by):
        self.step('wait-cutoff')
        return {'service_result':'success','service_exit':0,
                'receipt_status':'CUTOFF_QUIESCENCE_PASS','run':c['run'],
                'boot_id':c['boot_id'],
                'schedule_sha256':c['schedule_sha256'],'surviving_processes':[],
                'cgroup_pids':[],'fired_epoch':DEADLINE+1,'journal_sha256':'4'*64,
                'receipt_sha256':'5'*64,'mode':self.mode}
    def cleanup_exact(self,*args):
        self.step('cleanup')
        return {'units_quiescent':True,'timer_quiescent':True,'raw_evidence_sha256':'6'*64}
    def recover_exact(self,*args):
        self.recovered=True;self.step('recover')
        return {'units_quiescent':True,'timer_quiescent':True,'raw_evidence_sha256':'7'*64}


class CoordinatorTests(unittest.TestCase):
    def test_timer_registry_acl_then_prep_then_cutoff_cleanup(self):
        b=FakeBackend();result=flow.run(plan(),CONFIG,BINDING,b)
        self.assertEqual(result['status'],'INFRA_CONTROL_PASS_OWNER_EVIDENCE_REVIEW_REQUIRED')
        order=('arm-timer','start-'+UNITS[0],'start-'+UNITS[1],'register','seal',
               'release-acl','wait-'+UNITS[0],'acl-ready','release-prep',
               'wait-'+UNITS[1],'wait-cutoff','cleanup')
        self.assertEqual([x for x in b.calls if x in order],list(order))
    def test_dummy_mode_never_claims_native_qualification(self):
        b=FakeBackend('dummy_control_only')
        self.assertEqual(flow.run(plan('dummy_control_only'),CONFIG,BINDING,b)['status'],
                         'DUMMY_CONTROL_PASS_NOT_NATIVE_QUALIFICATION')
        b=FakeBackend('dummy_control_only');b.now=lambda:DEADLINE-601
        with self.assertRaisesRegex(flow.CoordinationFailure,'ten minutes'):
            flow.run(plan('dummy_control_only'),CONFIG,BINDING,b)
        self.assertNotIn('arm-timer',b.calls)
    def test_interrupted_launch_and_failed_registration_recover(self):
        for failure in ('start-'+UNITS[1],'register','seal'):
            with self.subTest(failure=failure):
                b=FakeBackend(fail=failure)
                with self.assertRaises(flow.CoordinationFailure):flow.run(plan(),CONFIG,BINDING,b)
                self.assertTrue(b.recovered)
                self.assertNotIn('release-acl',b.calls)
    def test_bad_receipt_hash_blocks_prep(self):
        b=FakeBackend();b.ready['raw_receipt_sha256']='bad'
        with self.assertRaisesRegex(flow.CoordinationFailure,'ACL readiness'):
            flow.run(plan(),CONFIG,BINDING,b)
        self.assertNotIn('release-prep',b.calls)
    def test_disappearing_unit_blocks_prep(self):
        b=FakeBackend(fail='wait-'+UNITS[0])
        with self.assertRaises(flow.CoordinationFailure):flow.run(plan(),CONFIG,BINDING,b)
        self.assertNotIn('release-prep',b.calls)
    def test_survivors_and_late_cutoff_rejected(self):
        value=FakeBackend().wait_cutoff(CONFIG,BINDING,DEADLINE+5)
        for mutation in ({'surviving_processes':[123]}, {'cgroup_pids':[123]},
                         {'fired_epoch':DEADLINE+6},{'service_exit':1},
                         {'run':'wrong'}):
            with self.subTest(mutation=mutation),self.assertRaises(flow.CoordinationFailure):
                flow.accepted_cutoff({**value,**mutation},CONFIG,'qualification')
    def test_cleanup_failure_never_reports_pass(self):
        b=FakeBackend(fail='cleanup')
        with self.assertRaises(flow.CoordinationFailure):flow.run(plan(),CONFIG,BINDING,b)
        self.assertTrue(b.recovered)
    def test_expired_deadline_and_wrong_binding_stop_before_timer(self):
        p=plan();p['registration_by']=utc(DEADLINE-501)
        b=FakeBackend()
        with self.assertRaises(flow.CoordinationFailure):flow.run(p,CONFIG,BINDING,b)
        self.assertNotIn('arm-timer',b.calls)
        p=plan();p['binding_sha256']='0'*64
        b=FakeBackend()
        with self.assertRaises(flow.CoordinationFailure):flow.run(p,CONFIG,BINDING,b)
        self.assertNotIn('arm-timer',b.calls)

    def test_exact_controller_identity_is_exempt_but_reuse_fails(self):
        r=copy.deepcopy(REGISTRY)
        marker='/srv/struvocivil-approved-'+RUN+'/trial_coordinator_v1.py'
        r['controller']={'pid':909,'start_ticks':808,'cgroup':'/user.slice/session-4.scope',
                         'cmd_marker':marker}
        adapter=FakeAdapter()
        adapter.procs=[{'pid':909,'start_ticks':808,'cgroup':r['controller']['cgroup'],
                        'cmdline':'/usr/bin/python3 -I -B '+marker}]
        self.assertEqual(cutoff.execute(CONFIG,r,adapter,lambda value:'a'*64)['status'],
                         'CUTOFF_QUIESCENCE_PASS')
        adapter.procs=[{**adapter.procs[0],
            'pid':909,'start_ticks':809,'cgroup':r['controller']['cgroup'],
            'cmdline':'/usr/bin/python3 -I -B '+marker}]
        with self.assertRaisesRegex(cutoff.CutoffFailure,'controller PID reused'):
            cutoff.execute(CONFIG,r,adapter,lambda value:'a'*64)


if __name__=='__main__':unittest.main()
