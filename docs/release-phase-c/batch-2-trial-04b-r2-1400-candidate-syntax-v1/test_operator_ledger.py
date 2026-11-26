import unittest
from unittest.mock import patch
from types import SimpleNamespace
from pathlib import Path
import operator_ledger as l

class LedgerSafety(unittest.TestCase):
    def test_404_is_not_found(self):
        name=l.NAMES['vm']
        p=SimpleNamespace(returncode=1,stderr=f"Could not fetch resource projects/{l.PROJECT}/instances/{name} was not found",stdout='')
        with patch.object(l.subprocess,'run',return_value=p) as run:
            self.assertIsNone(l.fetch('vm'))
            args=run.call_args.args[0]
            self.assertIn(f'--project={l.PROJECT}',args)
            self.assertNotIn('create',args)
            self.assertNotIn('delete',args)
    def test_permission_error_never_absence(self):
        p=SimpleNamespace(returncode=1,stderr=f"HTTPError 403: permission denied {l.VM}",stdout='')
        with patch.object(l.subprocess,'run',return_value=p):
            with self.assertRaises(l.Stop): l.fetch('vm')
    def test_404_other_resource_name_never_absence(self):
        p=SimpleNamespace(returncode=1,stderr="HTTPError 404: another resource was not found",stdout='')
        with patch.object(l.subprocess,'run',return_value=p):
            with self.assertRaises(l.Stop): l.fetch('vm')
    def test_firewall_identity_and_action(self):
        fw={'id':'1234','selfLink':f'{l.NETWORK.split("/global/networks")[0]}/global/firewalls/{l.IAP}',
            'creationTimestamp':'2026-10-30T05:31:00Z','name':l.IAP,'direction':'INGRESS',
            'disabled':False,'network':l.NETWORK,'priority':800,
            'sourceRanges':['35.235.240.0/20'],'targetTags':[l.VM],
            'allowed':[{'IPProtocol':'tcp','ports':['22']}]}
        self.assertEqual(l.validate('iap',fw)['id'],'1234')
        wrong=dict(fw,sourceRanges=['0.0.0.0/0'])
        with self.assertRaises(l.Stop): l.validate('iap',wrong)
    def test_bind_schedule(self):
        here=Path(__file__).resolve().parent
        self.assertEqual(l.sha(here/'schedule.json'),l.SCHEDULE_SHA)

if __name__=='__main__': unittest.main()
