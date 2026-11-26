import hashlib
import json
from pathlib import Path
import unittest
from unittest import mock
import cutoff_v2 as cutoff
import launch_bootstrap_v2 as launcher

HERE=Path(__file__).resolve().parent

class DraftSchedule(unittest.TestCase):
    def test_fixed_proposal_and_budget(self):
        p=HERE/'schedule.json'
        digest=hashlib.sha256(p.read_bytes()).hexdigest()
        self.assertEqual(digest,'0fcc9569eedcb04b64e9b911b03092ba74da6ab7fb36b15e8355ca197d10607c')
        schedule=cutoff.load_schedule(p,digest)
        self.assertEqual(launcher.SCHEDULE_SHA256,digest)
        self.assertEqual(schedule['start'],'2026-10-31T08:30:00Z')
        self.assertEqual(schedule['absence_by'],'2026-10-31T10:30:00Z')
        cutoff.check_budget(schedule,cutoff.epoch(schedule['start']))
        with self.assertRaises(ValueError):cutoff.check_budget(schedule,cutoff.epoch(schedule['start'])-1)
        with self.assertRaises(ValueError):cutoff.load_schedule(p,'0'*64)
        with mock.patch('sys.argv',['launcher','--schedule-sha256','0'*64,'--launch-approved']):
            with self.assertRaises(ValueError):launcher.main()

    def test_old_window_is_fixture_only(self):
        expired=json.loads((HERE/'schedule.expired-v3.json').read_text())
        self.assertNotEqual(expired,json.loads((HERE/'schedule.json').read_text()))
        shell=(HERE/'native_probe_v04b.sh').read_text()
        self.assertNotIn('a176003e46375d821fe2292f6edd18e012c4c40f4f90915ae3a78a5c7ce568a7',shell)
        self.assertIn('0fcc9569eedcb04b64e9b911b03092ba74da6ab7fb36b15e8355ca197d10607c',shell)

    def test_manual_only_runbook_has_no_cloud_termination_command(self):
        runbook=(HERE/'RUNBOOK.md').read_text()
        self.assertIn('no cloud-level automatic vm termination',runbook.lower())
        self.assertIn('CLOUD-COMMANDS-REVIEW.md',runbook)
        self.assertIn('gcloud compute instances create',(HERE/'CLOUD-COMMANDS-REVIEW.md').read_text())
        self.assertIn('--simulate --no-download --no-remove --no-install-recommends',runbook)

if __name__=='__main__':unittest.main()
