"""Recorded-shape systemd parsing tests; genuine Ubuntu output remains pending."""
import unittest
from unittest import mock
from types import SimpleNamespace

import systemd_show_v1 as codec
import timer_binding_v1 as timer
import cutoff_helper_v4 as helper
from test_r4_registry_timer import BINDING, HELPER
from test_cutoff_helper_v4 import CONFIG, RUN


class ShowTests(unittest.TestCase):
    def test_real_style_execstart_and_deadline(self):
        argv = ['/usr/bin/python3', '-I', '-B', '/srv/private/cutoff_helper_v4.py',
                '--config', '/srv/private/config.json']
        value = ('{ path=/usr/bin/python3 ; argv[]=' + ' '.join(argv) +
                 ' ; ignore_errors=no ; start_time=[n/a] ; stop_time=[n/a] ; '
                 'pid=0 ; code=(null) ; status=0/0 }')
        self.assertEqual(codec.execstart(value, argv), argv)
        self.assertEqual(codec.utc_deadline('Sat 2026-10-31 09:45:00 UTC'),
                         '2026-10-31T09:45:00Z')

    def test_reject_ambiguous_action(self):
        expected = ['/usr/bin/python3', '-I']
        for value in ('', '{ path=/usr/bin/python3 ; argv[]=/usr/bin/python3 -I ; '
                      'argv[]=/usr/bin/true ; ignore_errors=no }',
                      '{ path=/usr/bin/python3 ; argv[]=/usr/bin/python3 -I ; ignore_errors=yes }',
                      '{ path=/usr/bin/python3 ; argv[]=/usr/bin/python3 -c evil ; '
                      'ignore_errors=no }',
                      '{ path=/usr/bin/python3 ; argv[]=/usr/bin/python3 \\x20-I ; '
                      'ignore_errors=no }'):
            with self.subTest(value=value), self.assertRaises(codec.ShowError):
                codec.execstart(value, expected)

    def test_reject_wrong_weekday_na_timezone_and_malformed_properties(self):
        for value in ('n/a', 'Fri 2026-10-31 09:45:00 UTC',
                      'Sat 2026-10-31 09:45:00 IST',
                      'Sat 2026-10-31 99:45:00 UTC'):
            with self.subTest(value=value), self.assertRaises(codec.ShowError):
                codec.utc_deadline(value)
        for value in ('MainPID=1\nMainPID=2\n', 'MainPID=1\nControlGroup=/x\n',
                      ' MainPID=1\n', 'MainPID=1\r\n'):
            with self.subTest(value=value), self.assertRaises(codec.ShowError):
                codec.properties(value, ('MainPID',))

    def test_properties_accept_order_independent_exact_set(self):
        raw = 'ControlGroup=/system.slice/example.service\nMainPID=2459\nInvocationID=' + 'a'*32 + '\n'
        result = codec.properties(raw, ('MainPID','ControlGroup','InvocationID'))
        self.assertEqual(result['MainPID'], '2459')

    def test_read_live_uses_real_style_show_serialization(self):
        action=timer.timer_command(BINDING,CONFIG,HELPER)
        argv=action[action.index('/usr/bin/python3'):]
        raw_timer=('LoadState=loaded\nActiveState=active\nSubState=waiting\n'
            'Triggers='+BINDING['timer_unit']+'.service\n'
            'NextElapseUSecRealtime=Thu 2026-11-05 09:45:00 UTC\n'
            'AccuracyUSec=1s\nRandomizedDelayUSec=0\n')
        raw_action=('LoadState=loaded\nActiveState=inactive\nExecStart={ '
            'path=/usr/bin/python3 ; argv[]='+' '.join(argv)+
            ' ; ignore_errors=no ; start_time=[n/a] ; stop_time=[n/a] ; '
            'pid=0 ; code=(null) ; status=0/0 }\n')
        outputs=[SimpleNamespace(stdout=raw_timer,stderr='',returncode=0),
                 SimpleNamespace(stdout=raw_action,stderr='',returncode=0)]
        with mock.patch.object(timer.subprocess,'run',side_effect=outputs) as call:
            observed=timer.read_live(BINDING,CONFIG,HELPER)
        self.assertEqual(call.call_count,2)
        self.assertEqual(observed['action']['ExecStartArgv'],argv)
        self.assertEqual(observed['timer']['NextElapseUSecRealtime'],CONFIG['work_stop_utc'])
        bad=SimpleNamespace(stdout=raw_timer.replace('SubState=waiting','SubState=running'),
                            stderr='',returncode=0)
        with mock.patch.object(timer.subprocess,'run',side_effect=[bad,outputs[1]]):
            with self.assertRaises(helper.CutoffFailure):
                timer.read_live(BINDING,CONFIG,HELPER)

    def test_live_unit_rejects_missing_or_duplicate_identity(self):
        name=RUN+'-acl.service'
        raw=('Id='+name+'\nLoadState=loaded\nActiveState=active\nMainPID=123\n'
             'ControlGroup=/system.slice/'+name+'\nInvocationID='+'a'*32+'\n')
        with mock.patch.object(helper.sys,'platform','linux'),mock.patch.object(
                helper.os,'geteuid',create=True,return_value=0):
            with mock.patch.object(helper.subprocess,'run',return_value=SimpleNamespace(
                stdout=raw,stderr='',returncode=0)):
                self.assertEqual(helper.LinuxAdapter().unit(name)['MainPID'],123)
            for changed in (raw.replace('InvocationID='+'a'*32+'\n',''),
                            raw+'MainPID=456\n',raw.replace('MainPID=123','MainPID=n/a')):
                with self.subTest(changed=changed),mock.patch.object(helper.subprocess,'run',
                    return_value=SimpleNamespace(stdout=changed,stderr='',returncode=0)):
                    with self.assertRaises((codec.ShowError,helper.CutoffFailure)):
                        helper.LinuxAdapter().unit(name)


if __name__ == '__main__':
    unittest.main()
