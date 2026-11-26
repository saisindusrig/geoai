import importlib.util
from pathlib import Path
import unittest

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('prep_unit_gate_v3',HERE/'prep_unit_gate_v3.py')
gate=importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)

def good():
    p={key:'x' for key in gate.FIELDS}
    p.update(LoadState='loaded',ActiveState='active',MainPID='123',
             ControlGroup='/system.slice/'+gate.UNIT,User='root',Group='root',
             PrivateNetwork='yes',PrivateTmp='yes',ProtectHome='yes',ProtectSystem='strict',
             ReadWritePaths='/srv',NoNewPrivileges='yes',Delegate='no',
             KillMode='control-group',SendSIGKILL='yes',RuntimeMaxUSec='30min',
             TimeoutStopUSec='30s',WorkingDirectory=gate.SOURCE)
    return p

def check(p=None,pid=123,cgroup=None,unit_ns='net:[22]',host_ns='net:[11]',interfaces=None):
    return gate.validate(p or good(),pid,cgroup or '0::/system.slice/'+gate.UNIT,
                         unit_ns,host_ns,interfaces if interfaces is not None else [{'ifname':'lo'}])

class Hardening(unittest.TestCase):
    def test_all_linux_shell_scripts_are_lf_only(self):
        scripts=list(HERE.rglob('*.sh'))
        self.assertTrue(scripts)
        for path in scripts:
            with self.subTest(path=path):
                data=path.read_bytes()
                self.assertNotIn(b'\r\n',data)
                self.assertNotIn(b'\r',data)
                self.assertIn(b'\n',data)

    def test_gate_precedes_repository_and_apt(self):
        shell=(HERE/'native_probe_v04b.sh').read_text()
        guard=shell.index('prep_unit_gate_v3.py')
        for marker in ('repair_layout.py','gpgv --status-fd','apt-get -o','apt-get --simulate'):
            self.assertLess(guard,shell.index(marker))
        self.assertIn('PREP_ISOLATION_PASS', (HERE/'prep_unit_gate_v3.py').read_text())

    def test_valid_isolation(self):
        self.assertEqual(check()['status'],'PREP_ISOLATION_PASS')

    def test_every_required_property_fails_closed(self):
        for key in gate.FIELDS:
            with self.subTest(key=key):
                p=good();p[key]='wrong'
                with self.assertRaises(ValueError):check(p)
                p=good();del p[key]
                with self.assertRaises((ValueError,KeyError)):check(p)

    def test_wrong_pid_cgroup_namespace_and_interfaces(self):
        variants=[{'pid':999},{'cgroup':'0::/system.slice/other.service'},
                  {'unit_ns':'net:[11]'},{'host_ns':'unavailable'},
                  {'interfaces':[{'ifname':'lo'},{'ifname':'eth0'}]}]
        for kw in variants:
            with self.subTest(kw=kw),self.assertRaises(ValueError):check(**kw)

    def test_property_output_rejects_missing_duplicate_unknown_malformed(self):
        text='\n'.join(k+'='+v for k,v in good().items())
        self.assertEqual(gate.parse(text),good())
        for bad in (text+'\nMainPID=123',text+'\nUnknown=1',text.replace('MainPID=123','MainPID'),text.replace('MainPID=123','')):
            with self.assertRaises(ValueError):gate.parse(bad)

    def test_cache_closure_allows_trailing_empty_brackets_and_rejects_upgrades(self):
        cc_spec=importlib.util.spec_from_file_location('cache_closure_v04b',HERE/'cache_closure_v04b.py')
        cc=importlib.util.module_from_spec(cc_spec)
        cc_spec.loader.exec_module(cc)
        log='Inst libheif-plugin-aomdec (1.17.6-1ubuntu4.9 Ubuntu:24.04/noble-updates, Ubuntu:24.04/noble-security [amd64]) []\n0 upgraded, 1 newly installed, 0 to remove and 0 not upgraded.\n'
        self.assertEqual(cc.selections(log,{}),{'libheif-plugin-aomdec':'1.17.6-1ubuntu4.9'})
        upgrade_log='Inst libssl3 [3.0.13-0ubuntu3.1] (3.0.13-0ubuntu3.4 Ubuntu:24.04/noble-updates [amd64])\n1 upgraded, 0 newly installed, 0 to remove and 0 not upgraded.\n'
        with self.assertRaises(ValueError):
            cc.selections(upgrade_log,{})

if __name__=='__main__':unittest.main()
