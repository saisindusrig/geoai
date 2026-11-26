"""Absolute, fail-closed systemd cutoff controls. No actions at import."""
import datetime as dt
import hashlib
import json
from pathlib import Path
import re
import time

PREFIX = 'struvocivil-b2i-20261031-04b-r3-1400'
ACL_UNIT = PREFIX + '-acl.service'
PREP_UNIT = PREFIX + '-prep.service'
CUTOFF = PREFIX + '-cutoff'
EXECUTION_SECONDS = 300
STOP_SECONDS = 30
MIN_REMAINING = EXECUTION_SECONDS + STOP_SECONDS + 30

def require(ok, message):
    if not ok:
        raise ValueError(message)

def epoch(value):
    require(isinstance(value, str) and re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ', value),
            'explicit UTC timestamp required')
    return int(dt.datetime.strptime(value, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc).timestamp())

def load_schedule(path, digest):
    raw = Path(path).read_bytes()
    require(re.fullmatch('[0-9a-f]{64}', digest) and hashlib.sha256(raw).hexdigest() == digest,
            'schedule hash mismatch')
    data = json.loads(raw)
    require(set(data) == {'run', 'start', 'work_stop', 'export_by', 'cleanup_by', 'vm_delete', 'absence_by'},
            'unexpected schedule fields')
    require(data['run'] == PREFIX, 'wrong schedule run')
    values = {k: epoch(v) for k, v in data.items() if k != 'run'}
    require(values['work_stop'] > values['start'], 'invalid start/stop')
    require(values['export_by'] - values['work_stop'] >= 900, 'insufficient evidence budget')
    require(values['cleanup_by'] - values['export_by'] >= 900, 'insufficient cleanup budget')
    require(values['vm_delete'] - values['cleanup_by'] >= 600, 'insufficient deletion backstop budget')
    require(values['absence_by'] - values['vm_delete'] >= 300, 'insufficient absence-verification budget')
    require(values['absence_by'] - values['start'] <= 7200, 'schedule exceeds two-hour envelope')
    return data

def check_budget(schedule, now=None):
    now = time.time() if now is None else now
    require(epoch(schedule['start']) <= now, 'before approved start window')
    require(epoch(schedule['work_stop']) - now >= MIN_REMAINING, 'insufficient remaining execution budget')

def properties(text):
    result = {}
    for line in text.splitlines():
        require('=' in line, 'malformed systemd property')
        k, v = line.split('=', 1)
        require(k not in result, 'duplicate systemd property')
        result[k] = v
    return result

def show(run, unit, fields):
    return properties(run(['/usr/bin/systemctl', 'show', unit, '--no-pager',
                           *['--property=' + field for field in fields]]))

def timer_command(schedule):
    calendar = schedule['work_stop'].replace('T', ' ').replace('Z', ' UTC')
    return ['/usr/bin/systemd-run', '--unit=' + CUTOFF, '--service-type=exec',
            '--on-calendar=' + calendar, '--timer-property=AccuracySec=1s',
            '--timer-property=RandomizedDelaySec=0', '--timer-property=Persistent=false',
            '--property=RuntimeMaxSec=60', '--property=TimeoutStopSec=10',
            '/usr/bin/systemctl', 'stop', ACL_UNIT, PREP_UNIT]

def verify_cutoff(schedule, run, now=None):
    check_budget(schedule, now)
    timer = show(run, CUTOFF + '.timer', ['LoadState', 'ActiveState', 'SubState', 'Triggers',
                                        'NextElapseUSecRealtime', 'AccuracyUSec', 'RandomizedDelayUSec'])
    for key, value in {'LoadState':'loaded', 'ActiveState':'active', 'SubState':'waiting',
                       'Triggers':CUTOFF + '.service', 'AccuracyUSec':'1s', 'RandomizedDelayUSec':'0'}.items():
        require(timer.get(key) == value, 'cutoff timer mismatch: ' + key)
    timestamp = timer.get('NextElapseUSecRealtime', '')
    require(timestamp and timestamp != 'n/a', 'missing next cutoff firing')
    actual = run(['/usr/bin/date', '--utc', '--date=' + timestamp, '+%s']).strip()
    require(actual == str(epoch(schedule['work_stop'])), 'wrong absolute timer deadline')
    service = show(run, CUTOFF + '.service', ['LoadState', 'ActiveState', 'ExecStart'])
    require(service.get('LoadState') == 'loaded' and service.get('ActiveState') == 'inactive',
            'cutoff action unavailable/already active')
    command = service.get('ExecStart', '')
    require(command.count('argv[]=') == 1 and command.count('path=') == 1,
            'ambiguous cutoff action')
    require('path=/usr/bin/systemctl ;' in command and
            'argv[]=/usr/bin/systemctl stop ' + ACL_UNIT + ' ' + PREP_UNIT + ' ;' in command,
            'wrong cutoff action or target units')
    check_budget(schedule, now)
    return {'timer': timer, 'action': service}

def arm_then_launch(schedule, run, launch, now=None, persist=None):
    check_budget(schedule, now)
    run(timer_command(schedule))  # Any creation error propagates BEFORE launch.
    verification = verify_cutoff(schedule, run, now)
    if persist is not None:
        persist(verification)
    launch()  # Only reached after actual timer/action/deadline verification.
    return verification

def verify_acl_context(run, pid, cgroup_text):
    fields = ['MainPID', 'ControlGroup', 'User', 'Group', 'PrivateNetwork', 'PrivateTmp',
              'ProtectHome', 'KillMode', 'SendSIGKILL', 'RuntimeMaxUSec', 'TimeoutStopUSec',
              'NoNewPrivileges', 'Delegate']
    state = show(run, ACL_UNIT, fields)
    expected = {'MainPID':str(pid), 'User':'root', 'Group':'root', 'PrivateNetwork':'yes',
                'PrivateTmp':'yes', 'ProtectHome':'yes', 'KillMode':'control-group',
                'SendSIGKILL':'yes', 'RuntimeMaxUSec':'5min', 'TimeoutStopUSec':'30s',
                'NoNewPrivileges':'yes', 'Delegate':'no'}
    for k, v in expected.items():
        require(state.get(k) == v, 'ACL unit isolation mismatch: ' + k)
    cg = state.get('ControlGroup', '')
    require(cg.endswith('/' + ACL_UNIT) and '0::' + cg in cgroup_text.splitlines(),
            'bootstrap is not in its own approved cgroup')
    return state
