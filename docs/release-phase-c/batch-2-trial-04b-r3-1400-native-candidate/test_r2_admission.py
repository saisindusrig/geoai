"""Local negative tests; no cloud, package or native APT command executes."""
import datetime as dt
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import acl_bootstrap_v04b as acl
import cloud_admission_gate as gate
import cutoff_v2 as cutoff
import launch_bootstrap_v2 as launcher
import operator_ledger as ledger
import operator_step as step

HERE = Path(__file__).resolve().parent


class ScheduleBinding(unittest.TestCase):
    def test_exact_run_hash_paths_and_deadlines(self):
        raw = (HERE/'schedule.json').read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), gate.SCHEDULE_SHA)
        self.assertEqual(cutoff.PREFIX, gate.RUN)
        self.assertEqual(ledger.VM, gate.RUN)
        self.assertEqual(ledger.SCHEDULE_SHA, gate.SCHEDULE_SHA)
        self.assertEqual(launcher.SCHEDULE_SHA256, gate.SCHEDULE_SHA)
        self.assertIn('b2i-20261031-04b-r3-1400', launcher.EVIDENCE.as_posix())
        self.assertIn('b2i-20261031-04b-r3-1400', (HERE/'native_probe_v04b.sh').read_text())
        self.assertEqual((HERE/'schedule.json').read_bytes(), raw)
        schedule = cutoff.load_schedule(HERE/'schedule.json', gate.SCHEDULE_SHA)
        self.assertEqual(schedule['work_stop'], '2026-10-31T09:45:00Z')
        self.assertEqual(schedule['absence_by'], '2026-10-31T10:30:00Z')
        cutoff.check_budget(schedule, cutoff.epoch(schedule['start']))
        with self.assertRaises(ValueError):
            cutoff.load_schedule(HERE/'schedule.json', '0'*64)

    def test_no_old_identity_in_active_runtime(self):
        for name in ('acl_bootstrap_v04b.py', 'cutoff_v2.py', 'launch_bootstrap_v2.py',
                     'native_probe_v04b.sh', 'operator_ledger.py', 'prep_unit_gate_v3.py',
                     'repair_layout.py', 'cloud_admission_gate.py',
                     'create-deny.command.json', 'create-iap.command.json',
                     'create-vm.command.json', 'delete-deny.command.json',
                     'delete-iap.command.json', 'delete-vm.command.json',
                     'delete-disk.command.json', 'export-evidence.command.json'):
            text = (HERE/name).read_text()
            self.assertNotIn('struvocivil-b2i-20261029-04b-v4', text, name)
            self.assertNotIn('20261030-04b-r2-1400', text, name)
            self.assertNotIn('5b84e29723b47d7bb6f8540bf0decc83c3d337d2a287ff95bed5a07b33ca139f', text, name)
            self.assertNotIn('abe8afcf29c6db6abc5c4fcb8b328b0ae92502ba5ea104378696027dfb074d46', text, name)
        self.assertIn('sha256sum -c SHA256SUMS.final', (HERE/'native_probe_v04b.sh').read_text())


class CloudAdmission(unittest.TestCase):
    def fixture(self, root):
        root = Path(root)
        files = {name:root/name for name in ('schedule.json','ledger.json','approval.json',
                                             'cost.json','preflight.json','packet.zip')}
        files['schedule.json'].write_bytes((HERE/'schedule.json').read_bytes())
        files['packet.zip'].write_bytes(b'synthetic packet')
        approval = {'decision':'APPROVED_14_TO_16_IST_2026_10_31',
                    'schedule_sha256':gate.SCHEDULE_SHA,'max_gross_inr':500,
                    'sole_operator_manual_cleanup':True,'no_cloud_auto_delete':True,
                    'scopes':['firewall_creation','paid_vm_creation','native_apt_simulation_only',
                              'acl_install_if_required']}
        files['approval.json'].write_text(json.dumps(approval))
        ledger_data = {'run':gate.RUN,'schedule_sha256':gate.SCHEDULE_SHA,
                       'project':'struvocivil-918c9','zone':'asia-south1-a',
                       'approved_new_schedule':True,'owner_native_simulation_approved':True,
                       'resources':{},'packet_sha256':gate.sha(files['packet.zip']),
                       'approval_sha256':gate.sha(files['approval.json'])}
        files['ledger.json'].write_text(json.dumps(ledger_data))
        now=gate.EARLIEST+dt.timedelta(minutes=2)
        cost = {'project':'struvocivil-918c9','gross_inr_before_credits':200,
                'tax_included':True,'ancillary_included':True,'contingency_included':True,
                'owner_acknowledged_cap':True,'account_sku_source':'synthetic-test-only',
                'quote_utc':(now-dt.timedelta(minutes=10)).isoformat()}
        files['cost.json'].write_text(json.dumps(cost))
        preflight = {'status':'GO_CANDIDATE','schedule':'SCHEDULE_PENDING_OWNER_ADMISSION',
                     'staged_copies':{'patched_verifier_sha256':
                     '363f5d0e031d2f92ef02dd4966254f2eb7dec4cf89a3ce57d3a0de9b3bd698a6'}}
        files['preflight.json'].write_text(json.dumps(preflight))
        return files, now

    def invoke(self, files, now):
        return gate.check(files['schedule.json'],files['ledger.json'],files['approval.json'],
                          files['cost.json'],files['preflight.json'],files['packet.zip'],now)

    def test_positive_is_local_only(self):
        with tempfile.TemporaryDirectory() as td:
            files,now=self.fixture(td)
            self.assertEqual(self.invoke(files,now)['status'],
                             'LOCAL_ADMISSION_CHECK_PASS_LIVE_CLOUD_RECHECK_REQUIRED')

    def test_before_and_after_window_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            files,now=self.fixture(td)
            for time in (gate.EARLIEST-dt.timedelta(seconds=1),
                         gate.LATEST+dt.timedelta(seconds=1)):
                with self.assertRaisesRegex(ValueError,'outside exact'):
                    self.invoke(files,time)

    def test_missing_approval_partial_identity_and_bad_packet_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            files,now=self.fixture(td)
            ledger_data=json.loads(files['ledger.json'].read_text())
            for change in ({'approved_new_schedule':False}, {'resources':{'deny':{'id':'1'}}},
                           {'packet_sha256':'0'*64}):
                files['ledger.json'].write_text(json.dumps({**ledger_data,**change}))
                with self.assertRaises(ValueError): self.invoke(files,now)

    def test_cost_and_preflight_fail_closed(self):
        with tempfile.TemporaryDirectory() as td:
            files,now=self.fixture(td)
            cost=json.loads(files['cost.json'].read_text())
            for changed in ({'gross_inr_before_credits':501},{'tax_included':False},
                            {'quote_utc':(now-dt.timedelta(hours=2)).isoformat()}):
                files['cost.json'].write_text(json.dumps({**cost,**changed}))
                with self.assertRaises(ValueError): self.invoke(files,now)
            files['cost.json'].write_text(json.dumps(cost))
            p=json.loads(files['preflight.json'].read_text())
            files['preflight.json'].write_text(json.dumps({**p,'status':'COPIES_NOT_VERIFIED'}))
            with self.assertRaises(ValueError): self.invoke(files,now)


class ConditionalACL(unittest.TestCase):
    def test_missing_libacl_is_only_separately_approved_pair(self):
        before={('chrony','amd64'):('4.5','install ok installed'),
                ('libc6','amd64'):('2.39','install ok installed')}
        after={**before,('libacl1','amd64'):(acl.VERSION,'install ok installed'),
               ('acl','amd64'):(acl.VERSION,'install ok installed')}
        with self.assertRaises(ValueError):
            acl.validate_dependencies(before,lambda *args:True)
        acl.validate_dependencies(before,lambda *args:True,allow_missing_libacl=True)
        events=[]
        def run(command):
            events.append(('command',command));return ''
        def guard():events.append(('guard',None))
        with mock.patch.object(acl,'snapshot',side_effect=[before,before,after,after]),\
             mock.patch.object(acl,'chrony_state',return_value={'active':True}),\
             mock.patch.object(acl,'approved_bytes'),\
             mock.patch.object(acl,'native_acl_probe'),\
             mock.patch.object(acl,'record'),\
             mock.patch.object(acl,'run',side_effect=run):
            self.assertEqual(acl.qualify(Path('acl.deb'),True,guard,libdeb=Path('libacl.deb')),
                             'BOOTSTRAP_NATIVE_FUNCTIONAL_READY')
        self.assertIn(('command',['/usr/bin/dpkg','--install','libacl.deb','acl.deb']),events)
        self.assertLess(events.index(('guard',None)),events.index(
            ('command',['/usr/bin/dpkg','--install','libacl.deb','acl.deb'])))
        with self.assertRaises(ValueError):
            acl.unchanged_except_acl(before,{**after,('libacl1','amd64'):('wrong','install ok installed')},True)

    def test_no_install_without_pair_or_approval(self):
        before={('chrony','amd64'):('4.5','install ok installed')}
        with mock.patch.object(acl,'snapshot',side_effect=[before,before]),\
             mock.patch.object(acl,'chrony_state',return_value={'active':True}),\
             mock.patch.object(acl,'run') as run,\
             mock.patch.object(acl,'record'):
            self.assertEqual(acl.qualify(Path('acl.deb'),False,lambda:None),
                             'INSTALL_APPROVAL_REQUIRED_NOT_READY')
            self.assertFalse(any('--install' in str(x) for x in run.call_args_list))


class StagedCommands(unittest.TestCase):
    def test_create_commands_are_exact_and_hash_checked(self):
        for name in ('create-deny','create-iap','create-vm'):
            path=HERE/(name+'.command.json')
            command=step.command_from_file(path,hashlib.sha256(path.read_bytes()).hexdigest())
            self.assertEqual(command[:2],['gcloud','compute'])
            self.assertIn(gate.RUN,' '.join(command))
            with self.assertRaisesRegex(ValueError,'hash mismatch'):
                step.command_from_file(path,'0'*64)
        vm=json.loads((HERE/'create-vm.command.json').read_text())
        self.assertIn('--no-address',vm)
        self.assertIn('--no-service-account',vm)
        self.assertIn('--no-scopes',vm)
        self.assertIn('--stack-type=IPV4_ONLY',vm)
        self.assertFalse(any('--termination-time' in x for x in vm))

    def test_creation_window_and_unknown_delete_fail_before_cloud(self):
        command=json.loads((HERE/'create-vm.command.json').read_text())
        with self.assertRaisesRegex(ValueError,'outside exact'):
            step.creation_guard(command,None,gate.EARLIEST-dt.timedelta(seconds=1))
        with tempfile.TemporaryDirectory() as td:
            receipt=Path(td)/'admission.json'
            now=gate.EARLIEST+dt.timedelta(minutes=1)
            data={'status':'LOCAL_ADMISSION_CHECK_PASS_LIVE_CLOUD_RECHECK_REQUIRED',
                  'run':gate.RUN,'schedule_sha256':gate.SCHEDULE_SHA,
                  'checked_utc':now.isoformat(),'expected_resources':['deny','iap']}
            receipt.write_text(json.dumps(data))
            step.creation_guard(command,receipt,now)
            data['expected_resources']=[]
            receipt.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError,'create stage'):
                step.creation_guard(command,receipt,now)
        with self.assertRaisesRegex(ValueError,'exact trial resource'):
            step.deletion_guard(['gcloud','compute','instances','delete','other-vm'],Path('missing-ledger'))


if __name__=='__main__': unittest.main()
