"""Future approved Ubuntu launcher. Default is PLAN ONLY; never provisions cloud."""
import argparse
import os
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import acl_bootstrap_v04b as b
import cutoff_v2 as c

OVERLAY = Path('/srv/struvocivil-approved-04b-r3-1400')
EVIDENCE = Path('/srv/struvocivil-evidence-b2i-20261031-04b-r3-1400-bootstrap')
CONTROL = Path('/srv/struvocivil-control-b2i-20261031-04b-r3-1400')
PACKAGES = Path('/srv/struvocivil-acl-offline-verified-r3-1400')
SCHEDULE_SHA256 = '0fcc9569eedcb04b64e9b911b03092ba74da6ab7fb36b15e8355ca197d10607c'

def bootstrap_command(schedule_sha, install_approved):
    command = ['/usr/bin/systemd-run','--unit='+c.ACL_UNIT,'--service-type=exec','--wait',
               '--property=User=root','--property=Group=root','--property=UMask=0077',
               '--property=PrivateNetwork=yes','--property=PrivateTmp=yes','--property=ProtectHome=yes',
               '--property=KillMode=control-group','--property=SendSIGKILL=yes',
               '--property=RuntimeMaxSec=300','--property=TimeoutStopSec=30',
               '--property=NoNewPrivileges=yes','--property=Delegate=no','--working-directory=/srv',
               '/usr/bin/env','-i','PATH=/usr/sbin:/usr/bin:/sbin:/bin','LC_ALL=C','TMPDIR=/tmp',
               '/usr/bin/python3','-I','-B',str(OVERLAY/'acl_bootstrap_v04b.py'),
               '--packages',str(PACKAGES),'--schedule',str(OVERLAY/'schedule.json'),
               '--schedule-sha256',schedule_sha,'--evidence',str(EVIDENCE)]
    if install_approved:
        command.append('--install-approved')
    return command

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--schedule-sha256',required=True)
    parser.add_argument('--launch-approved',action='store_true')
    parser.add_argument('--install-approved',action='store_true')
    args=parser.parse_args()
    b.require(args.schedule_sha256 == SCHEDULE_SHA256,'schedule admission digest mismatch')
    if not args.launch_approved:
        print('PLAN_ONLY; flags do not constitute owner authorization')
        print(bootstrap_command(args.schedule_sha256,args.install_approved))
        return
    b.require(sys.platform=='linux' and os.geteuid()==0,'disposable Ubuntu root only')
    b.require(Path(__file__).resolve().parent==OVERLAY,'wrong admitted overlay location')
    b.trusted_path(OVERLAY/'schedule.json')
    schedule=c.load_schedule(OVERLAY/'schedule.json',args.schedule_sha256)
    c.check_budget(schedule)
    CONTROL.mkdir(mode=0o700)
    b.EVIDENCE=CONTROL
    # No install unit exists until arm_then_launch has verified the real timer/action.
    command=bootstrap_command(args.schedule_sha256,args.install_approved)
    c.arm_then_launch(schedule,b.run,lambda:b.run(command,timeout=360),
                      persist=lambda proof:b.record('cutoff-armed-before-bootstrap',proof))
    b.record('launcher-complete',{'note':'Review bootstrap result; precheck is not readiness.'})

if __name__=='__main__':
    try:
        main()
    except BaseException as exc:
        b.record('launcher-failed',{'error':repr(exc),'action':'retain timer and evidence; do not retry or reset deadlines'})
        raise
