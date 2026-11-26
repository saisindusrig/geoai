"""Harmless disposable-systemd control workload; no package or app operations."""
import argparse
import json
import os
from pathlib import Path
import stat
import sys

if __name__ == '__main__' and sys.flags.isolated:
    source=Path(__file__).absolute()
    file,parent=source.lstat(),source.parent.lstat()
    if (not stat.S_ISREG(file.st_mode) or file.st_uid!=0 or
        stat.S_IMODE(file.st_mode)!=0o600 or not stat.S_ISDIR(parent.st_mode) or
        parent.st_uid!=0 or stat.S_IMODE(parent.st_mode)!=0o700):
        raise RuntimeError('untrusted isolated source directory')
    sys.path.insert(0,str(source.parent))

import cutoff_helper_v4 as cutoff
import launch_registry_v1 as registry


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('role',choices=('acl','prep'))
    parser.add_argument('--directory',type=Path,required=True)
    parser.add_argument('--config-sha256',required=True)
    args=parser.parse_args()
    if sys.platform!='linux' or os.geteuid()!=0:
        raise RuntimeError('disposable Linux root required')
    registry.private_dir(args.directory)
    config_path=args.directory/'cutoff-config.json'
    cutoff.private_regular(config_path)
    config=cutoff.pinned_json(config_path,args.config_sha256)
    if args.role=='prep':
        ready=args.directory/'dummy-acl-ready.json'
        cutoff.private_regular(ready)
        expected={'status':'DUMMY_ACL_READY_NOT_QUALIFIED',
                  'schedule_sha256':config['schedule_sha256'],
                  'boot_id':config['boot_id'],'dummy_workload':True}
        if json.loads(ready.read_bytes())!=expected:
            raise RuntimeError('dummy ACL receipt changed before prep')
        receipt='dummy-prep-complete.json'
        value={'status':'DUMMY_PREP_COMPLETE_NOT_QUALIFIED',
               'schedule_sha256':config['schedule_sha256'],'boot_id':config['boot_id']}
    else:
        receipt='dummy-acl-ready.json'
        value={'status':'DUMMY_ACL_READY_NOT_QUALIFIED',
               'schedule_sha256':config['schedule_sha256'],
               'boot_id':config['boot_id'],'dummy_workload':True}
    cutoff.durable_receipt(args.directory/receipt,value)


if __name__=='__main__':main()
