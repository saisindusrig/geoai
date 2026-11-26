"""Fail-closed check of the live preparation unit before any repository/APT work."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

UNIT = 'struvocivil-b2i-20261031-04b-r3-1400-prep.service'
FIELDS = ('LoadState','ActiveState','MainPID','ControlGroup','User','Group',
          'PrivateNetwork','PrivateTmp','ProtectHome','ProtectSystem','ReadWritePaths',
          'NoNewPrivileges','Delegate','KillMode','SendSIGKILL','RuntimeMaxUSec',
          'TimeoutStopUSec','WorkingDirectory')
SOURCE = '/srv/struvocivil-qualification-r3-1400/native-input/struvocivil-apt-fix-20261028'

def require(ok, message):
    if not ok:
        raise ValueError(message)

def parse(text):
    result = {}
    for line in text.splitlines():
        require('=' in line, 'malformed systemd property')
        key,value=line.split('=',1)
        require(key in FIELDS and key not in result, 'unexpected/duplicate systemd property')
        result[key]=value
    require(set(result)==set(FIELDS), 'missing systemd property')
    return result

def validate(values, pid, cgroup, unit_ns, host_ns, interfaces):
    require(values['LoadState']=='loaded' and values['ActiveState']=='active', 'unit inactive/unloaded')
    require(values['MainPID']==str(pid) and pid>1, 'wrong preparation MainPID')
    expected_cgroup='/system.slice/'+UNIT
    require(values['ControlGroup']==expected_cgroup and
            cgroup.splitlines()==['0::'+expected_cgroup], 'wrong preparation cgroup')
    expected={'User':'root','Group':'root','PrivateNetwork':'yes','PrivateTmp':'yes',
              'ProtectHome':'yes','ProtectSystem':'strict','ReadWritePaths':'/srv',
              'NoNewPrivileges':'yes','Delegate':'no','KillMode':'control-group',
              'SendSIGKILL':'yes','RuntimeMaxUSec':'30min','TimeoutStopUSec':'30s',
              'WorkingDirectory':SOURCE}
    for key,value in expected.items():
        require(values[key]==value, 'unsafe preparation property: '+key)
    require(unit_ns.startswith('net:[') and host_ns.startswith('net:[') and unit_ns!=host_ns,
            'private network namespace absent')
    require(isinstance(interfaces,list) and {x.get('ifname') for x in interfaces}=={'lo'},
            'non-loopback interface in preparation namespace')
    return {'unit':UNIT,'pid':pid,'cgroup':expected_cgroup,'network_namespace':unit_ns,
            'host_network_namespace':host_ns,'status':'PREP_ISOLATION_PASS'}

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--evidence',type=Path,required=True)
    p.add_argument('--host-netns',type=Path,required=True)
    args=p.parse_args()
    evidence=args.evidence
    require(evidence.is_dir(),'evidence directory missing')
    result=subprocess.run(['/usr/bin/systemctl','show',UNIT,'--no-pager',
                           *['--property='+key for key in FIELDS]],capture_output=True,text=True,timeout=15)
    (evidence/'unit-properties.stdout').write_text(result.stdout)
    (evidence/'unit-properties.stderr').write_text(result.stderr)
    require(result.returncode==0,'systemctl show failed')
    values=parse(result.stdout)
    cgroup=Path('/proc/self/cgroup').read_text()  # Python process shares Bash unit cgroup.
    unit_ns=os.readlink('/proc/self/ns/net')
    host_ns=args.host_netns.read_text().strip()
    ip=subprocess.run(['/usr/sbin/ip','-j','link'],capture_output=True,text=True,timeout=15)
    (evidence/'interfaces.stdout').write_text(ip.stdout)
    (evidence/'interfaces.stderr').write_text(ip.stderr)
    require(ip.returncode==0,'interface probe failed')
    receipt=validate(values,os.getppid(),cgroup,unit_ns,host_ns,json.loads(ip.stdout))
    (evidence/'prep-isolation-pass.json').write_text(json.dumps(receipt,indent=2)+'\n')
    print('PREP_ISOLATION_PASS')

if __name__=='__main__':
    try:main()
    except BaseException as exc:
        print('PREP_ISOLATION_FAIL',repr(exc),file=sys.stderr)
        raise
