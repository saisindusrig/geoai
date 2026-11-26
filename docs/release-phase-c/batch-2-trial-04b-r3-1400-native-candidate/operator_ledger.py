#!/usr/bin/env python3
"""Read-only GCE resource identity recorder / delete guard for Trial 04B.

Only 'init', 'record', 'verify', 'guard-delete', 'absence' actions. Never creates,
modifies or deletes cloud resources. Does not grant authorization.
"""
import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

PROJECT = 'struvocivil-918c9'
ZONE = 'asia-south1-a'
REGION = 'asia-south1'
VM = 'struvocivil-b2i-20261031-04b-r3-1400'
DISK = VM+'-boot'
IAP = VM+'-iap22'
DENY = VM+'-deny-in'
SCHEDULE_SHA = '0fcc9569eedcb04b64e9b911b03092ba74da6ab7fb36b15e8355ca197d10607c'
IMAGE_NAME = 'ubuntu-2404-noble-amd64-v20261024'
IMAGE_ID = '4575951068918267275'
NETWORK = f'https://www.googleapis.com/compute/v1/projects/{PROJECT}/global/networks/default'
SUBNET = f'https://www.googleapis.com/compute/v1/projects/{PROJECT}/regions/{REGION}/subnetworks/default'
NAMES = {'vm':VM, 'disk':DISK, 'iap':IAP, 'deny':DENY}
REQUIRED_FIELDS = ('id','selfLink','creationTimestamp','name')

class Stop(Exception): pass

def need(test, reason):
    if not test: raise Stop(reason)

def utc(): return dt.datetime.now(dt.timezone.utc).isoformat()

def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def check_json_fields(obj, kind):
    need(isinstance(obj,dict),f'{kind} response not an object')
    for k in REQUIRED_FIELDS:
        need(str(obj.get(k,'')).strip(),f'{kind} missing {k}')
    need(obj['name']==NAMES[kind],f'{kind} unexpected name')
    scope=f'projects/{PROJECT}/' + (f'zones/{ZONE}/' if kind in ('vm','disk') else 'global/')
    resource=('instances/' if kind=='vm' else 'disks/' if kind=='disk' else 'firewalls/')
    need(obj['selfLink'].endswith('/'+scope+resource+NAMES[kind]),f'{kind} wrong resource link')
    need(str(obj['id']).isdigit(),f'{kind} numeric ID missing')
    try: dt.datetime.fromisoformat(obj['creationTimestamp'].replace('Z','+00:00'))
    except Exception: raise Stop(f'{kind} invalid creation time')


def validate(kind, obj):
    check_json_fields(obj,kind)
    if kind=='vm':
        need(str(obj.get('machineType','')).endswith('/machineTypes/e2-standard-8'),'wrong VM type')
        need(set(obj.get('tags',{}).get('items',[]))=={VM},'wrong VM network tags')
        need(not obj.get('serviceAccounts'), 'VM has an attached service account')
        ifaces=obj.get('networkInterfaces',[])
        need(len(ifaces)==1,'unexpected network interfaces')
        ni=ifaces[0]
        need(ni.get('network')==NETWORK and ni.get('subnetwork')==SUBNET,'wrong VPC/subnet')
        need(not ni.get('accessConfigs') and not ni.get('ipv6AccessConfigs'), 'VM has public IP config')
        need(ni.get('stackType','IPV4_ONLY')=='IPV4_ONLY','not IPv4-only')
        ds=obj.get('disks',[])
        need(len(ds)==1 and ds[0].get('boot') is True and ds[0].get('autoDelete') is True,'wrong boot disk/autoDelete')
        need(ds[0].get('source','').endswith('/disks/'+DISK),'wrong attached boot disk')
        metadata={x['key']:x.get('value') for x in obj.get('metadata',{}).get('items',[]) }
        need(metadata.get('enable-oslogin','').upper()=='TRUE' and metadata.get('block-project-ssh-keys','').upper()=='TRUE','OS Login metadata mismatch')
    elif kind=='disk':
        need(str(obj.get('type','')).endswith('/diskTypes/pd-balanced'), 'wrong disk type')
        need(str(obj.get('sizeGb'))=='100','wrong disk size')
        need(str(obj.get('sourceImageId'))==IMAGE_ID,'wrong pinned source image ID')
    elif kind in ('iap','deny'):
        need(obj.get('direction')=='INGRESS' and obj.get('disabled',False) is False,'wrong firewall direction/disabled')
        need(obj.get('network')==NETWORK and set(obj.get('targetTags',[]))=={VM},'wrong firewall network/target')
        need(not obj.get('sourceTags') and not obj.get('sourceServiceAccounts'),'unexpected alternate firewall source')
        if kind=='iap':
            need(obj.get('priority')==800 and obj.get('sourceRanges')==['35.235.240.0/20'],'wrong IAP priority/source')
            need(obj.get('allowed')==[{'IPProtocol':'tcp','ports':['22']}] and not obj.get('denied'),'wrong IAP protocol/action')
        else:
            need(obj.get('priority')==900 and obj.get('sourceRanges')==['0.0.0.0/0'],'wrong deny priority/source')
            need(obj.get('denied')==[{'IPProtocol':'all'}] and not obj.get('allowed'),'wrong deny protocol/action')
    return {k:str(obj[k]) for k in REQUIRED_FIELDS}


def fetch(kind):
    name=NAMES[kind]
    verb={'vm':['instances','describe',name,f'--zone={ZONE}'],
          'disk':['disks','describe',name,f'--zone={ZONE}'],
          'iap':['firewall-rules','describe',name],
          'deny':['firewall-rules','describe',name]}[kind]
    cmd=['gcloud','compute',*verb,f'--project={PROJECT}','--format=json','--quiet']
    p=subprocess.run(cmd,capture_output=True,text=True,timeout=45)
    if p.returncode:
        e=p.stderr
        if re.search(r'(?i)(?:\b404\b|\bnot found\b)',e) and name in e and not re.search(r'\b403\b|PERMISSION_DENIED',e):
            return None
        raise Stop(f'{kind} gcloud query failed (not verified absence): {e.strip()[:300]}')
    try: return json.loads(p.stdout)
    except json.JSONDecodeError: raise Stop(f'{kind} response invalid JSON')


def saved(path):
    need(path.is_file() and not path.is_symlink(),'ledger file missing or symlinked')
    obj=json.loads(path.read_text())
    need(obj.get('project')==PROJECT and obj.get('zone')==ZONE and obj.get('schedule_sha256')==SCHEDULE_SHA,'ledger plan mismatch')
    need(obj.get('run')==VM and isinstance(obj.get('resources'),dict),'invalid ledger')
    return obj


def record_event(data, action, detail):
    data['audit'].append({'at_utc':utc(),'action':action,'detail':detail})


def save_existing(path, data):
    # Never alter recorded identities; history is appended. Local permissions are
    # protective but this is not a write-once or offsite attestation system.
    tmp=path.with_name(path.name+'.tmp')
    fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    try:
        with os.fdopen(fd,'w') as out:
            json.dump(data,out,indent=2,sort_keys=True)
            out.write('\n');out.flush();os.fsync(out.fileno())
        os.replace(tmp,path)
    finally:
        if tmp.exists(): tmp.unlink()


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('command', choices=['init','admit','record','verify','guard-delete','absence'])
    ap.add_argument('--ledger',type=Path,required=True)
    ap.add_argument('--schedule',type=Path)
    ap.add_argument('--packet-sha256')
    ap.add_argument('--approval-file',type=Path)
    ap.add_argument('--kind',choices=list(NAMES))
    a=ap.parse_args()
    path=a.ledger.expanduser().absolute()
    need(path.parent.is_dir() and not path.parent.is_symlink(),'ledger parent directory missing/symlink')
    if a.command=='init':
        need(a.schedule is not None,'schedule path is required')
        need(re.fullmatch(r'[0-9a-f]{64}', a.packet_sha256 or ''),'packet sha256 required')
        need(sha(a.schedule)==SCHEDULE_SHA,'schedule SHA mismatch')
        schedule=json.loads(a.schedule.read_text())
        need(schedule['run']==VM and schedule['start']=='2026-10-31T08:30:00Z' and schedule['absence_by']=='2026-10-31T10:30:00Z','schedule contents mismatch')
        start=dt.datetime.fromisoformat(schedule['start'].replace('Z','+00:00'))
        need(dt.datetime.now(dt.timezone.utc)<start,'proposed schedule has already started/expired; no new ledger')
        for kind in NAMES:
            need(fetch(kind) is None,kind+' already exists; do not claim ownership')
        data={'schema':1,'project':PROJECT,'zone':ZONE,'run':VM,
              'schedule_sha256':SCHEDULE_SHA,'schedule':schedule,
              'packet_sha256':a.packet_sha256,
              'cloud_owner':'sole operator, manual deletion, no cloud auto termination',
              'owner_native_simulation_approved':False,
              'approved_new_schedule':False,
              'resources':{},'audit':[]}
        record_event(data,'init','four genuine 404 pre-creation checks; owner approval of NEW schedule not inferred')
        fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,'w') as out:
            json.dump(data,out,indent=2,sort_keys=True);out.write('\n');out.flush();os.fsync(out.fileno())
        print('PASS: fresh external ledger initialized; no resources created or approved')
        return
    data=saved(path)
    if a.command=='admit':
        need(a.approval_file is not None,'explicit owner approval receipt is required')
        need(not data['approved_new_schedule'],'approval already recorded')
        need(dt.datetime.now(dt.timezone.utc) < dt.datetime.fromisoformat(data['schedule']['start'].replace('Z','+00:00')),
             'new start already reached; cannot admit expired packet')
        receipt=json.loads(a.approval_file.read_text())
        need(receipt.get('decision')=='APPROVED_14_TO_16_IST_2026_10_31','new schedule approval missing')
        need(receipt.get('schedule_sha256')==SCHEDULE_SHA, 'approval not bound to current schedule')
        need(receipt.get('max_gross_inr')==500 and receipt.get('tax_estimate_provisional') is True,
             'budget/tax owner acknowledgment missing')
        need(receipt.get('sole_operator_manual_cleanup') is True and receipt.get('no_cloud_auto_delete') is True,
             'manual risk acknowledgment missing')
        need(set(receipt.get('scopes',[]))=={'firewall_creation','paid_vm_creation','native_apt_simulation_only','acl_install_if_required'},
             'native operation authorization incomplete or overbroad')
        need(not data['resources'],'cannot admit after resource creation')
        data['approved_new_schedule']=True
        data['owner_native_simulation_approved']=True
        data['approval_sha256']=sha(a.approval_file)
        record_event(data,'admit','operator-supplied new schedule/scope approval receipt; authenticity must be checked against owner chat')
        save_existing(path,data)
        print('PASS: operator-supplied owner approval receipt recorded; independent identity and cloud checks still required')
        return
    if a.command=='record':
        newly=[]
        for kind in NAMES:
            obj=fetch(kind)
            if obj is None:
                need(kind not in data['resources'],f'{kind} previously recorded but now absent; STOP')
                continue
            identity=validate(kind,obj)
            prior=data['resources'].get(kind)
            if prior is None:
                data['resources'][kind]=identity
                newly.append(kind)
            else:
                need(prior==identity,f'{kind} immutable identity changed')
        need(newly,'no new owned resource to record')
        record_event(data,'record',','.join(newly))
        save_existing(path,data)
        print('PASS: captured immutable resource identities:', ', '.join(newly))
        if not data['approved_new_schedule']: print('WARNING: no owner approval receipt; stop and clean up any accidental resources')
    elif a.command in ('verify','guard-delete'):
        if a.command=='guard-delete': need(a.kind is not None, '--kind required for deletion guard')
        kinds=[a.kind] if a.command=='guard-delete' else list(NAMES)
        for kind in kinds:
            need(kind in data['resources'],f'{kind} has no recorded creation identity')
            obj=fetch(kind)
            need(obj is not None,f'{kind} absent: cannot authorize deletion')
            need(validate(kind,obj)==data['resources'][kind], f'{kind} immutable identity mismatch')
        print('PASS: exact identity and configuration',','.join(kinds), '(read-only guard; no deletion performed)')
    elif a.command=='absence':
        for kind in NAMES:
            need(fetch(kind) is None, f'{kind} still exists; absence NOT proved')
        record_event(data,'absence','four independent 404 checks, including any never-created resources')
        save_existing(path,data)
        print('PASS: four explicit not-found responses verified (check ledger audit)')

if __name__=='__main__':
    try: main()
    except (Stop,ValueError,KeyError,OSError,subprocess.TimeoutExpired) as e:
        print('STOP:',str(e), file=sys.stderr)
        sys.exit(2)
