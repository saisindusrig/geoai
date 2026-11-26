"""One-shot external evidence capture and read-only interruption assessment.

This helper never creates resources or retries a command. The operator must
admit a future schedule and review the exact command before invoking `run`.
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

from offline_preflight import check_schedule, digest, require


def capture(external_dir, step, command):
    external_dir = Path(external_dir).resolve(strict=True)
    require(external_dir.is_dir() and not str(external_dir).startswith('/srv/'),
            'external operator evidence directory required')
    if os.name != 'nt':
        require(external_dir.stat().st_mode & 0o077 == 0, 'operator evidence directory is not private')
    require(re.fullmatch(r'[a-z0-9][a-z0-9-]{0,60}', step), 'unsafe step name')
    require(command and all(isinstance(x, str) and x for x in command), 'empty command')
    log = external_dir / (step + '.log')
    receipt = external_dir / (step + '.json')
    require(not receipt.exists(), 'step already attempted; no retry')
    started = dt.datetime.now(dt.timezone.utc).isoformat()
    status = 'INTERRUPTED'
    rc = 130
    with log.open('xb') as out:
        try:
            proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            while True:
                block = proc.stdout.read(65536)
                if not block:
                    break
                out.write(block)
                out.flush()
                os.fsync(out.fileno())
                sys.stdout.buffer.write(block)
                sys.stdout.buffer.flush()
            rc = proc.wait()
            status = 'PASS' if rc == 0 else 'FAIL'
        except KeyboardInterrupt:
            if 'proc' in locals() and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            raise
        except OSError:
            status, rc = 'FAIL', 127
            raise
        finally:
            if 'proc' in locals() and proc.stdout is not None:
                proc.stdout.close()
            out.flush()
            os.fsync(out.fileno())
            with receipt.open('x', encoding='utf-8') as f:
                json.dump({'step': step, 'command': command, 'started_utc': started,
                           'ended_utc': dt.datetime.now(dt.timezone.utc).isoformat(),
                           'status': status, 'exit': rc, 'log': str(log)}, f, indent=2)
                f.write('\n')
                f.flush()
                os.fsync(f.fileno())
    return rc


def command_from_file(path, expected_sha256):
    path = Path(path)
    require(path.is_file() and not path.is_symlink() and
            isinstance(expected_sha256, str) and len(expected_sha256) == 64,
            'hash-pinned command file required')
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == expected_sha256, 'command file hash mismatch')
    command = json.loads(raw)
    require(isinstance(command, list) and command and all(isinstance(x, str) and x for x in command),
            'invalid command argv')
    return command


def creation_guard(command, receipt, now=None):
    if command[:2] != ['gcloud', 'compute'] or 'create' not in command[:5]:
        return
    from cloud_admission_gate import EARLIEST, LATEST, RUN, SCHEDULE_SHA
    now = dt.datetime.now(dt.timezone.utc) if now is None else now
    require(EARLIEST <= now <= LATEST, 'outside exact cloud creation window')
    require(receipt is not None and Path(receipt).is_file(), 'external admission receipt missing')
    data = json.loads(Path(receipt).read_text())
    require(data.get('status') == 'LOCAL_ADMISSION_CHECK_PASS_LIVE_CLOUD_RECHECK_REQUIRED' and
            data.get('run') == RUN and data.get('schedule_sha256') == SCHEDULE_SHA,
            'admission receipt mismatch')
    checked = dt.datetime.fromisoformat(data['checked_utc'])
    require(dt.timedelta(0) <= now - checked <= dt.timedelta(minutes=5),
            'admission receipt stale/future')
    expected = ({'create-deny': [], 'create-iap': ['deny'],
                 'create-vm': ['deny', 'iap']})
    if command[2:4] == ['firewall-rules', 'create']:
        action = ('create-deny' if command[4].endswith('-deny-in') else
                  'create-iap' if command[4].endswith('-iap22') else '')
    elif command[2:4] == ['instances', 'create']:
        action = 'create-vm'
    else:
        action = ''
    require(action in expected and data.get('expected_resources') == expected[action],
            'admission receipt does not match create stage')


def deletion_guard(command, ledger_path):
    if command[:2] != ['gcloud', 'compute'] or 'delete' not in command[:5]:
        return
    import operator_ledger as ledger
    require(ledger_path is not None, 'external resource ledger required for deletion')
    kind = None
    for candidate, expected in ledger.NAMES.items():
        resource = ('instances' if candidate == 'vm' else 'disks' if candidate == 'disk'
                    else 'firewall-rules')
        if command[2:5] == [resource, 'delete', expected]:
            kind = candidate
    require(kind is not None, 'delete target is not an exact trial resource')
    saved = ledger.saved(Path(ledger_path))
    require(kind in saved['resources'], 'resource has no recorded creation identity')
    observed = ledger.fetch(kind)
    require(observed is not None and
            ledger.validate(kind, observed) == saved['resources'][kind],
            'deletion identity/configuration mismatch')
    if kind == 'disk':
        require(not observed.get('users'), 'boot disk still attached')


def assessment(schedule=None, cutoff_proof=None, timer_state=None, now=None):
    if schedule is None:
        return 'SCHEDULE_NOT_ADMITTED'
    check_schedule(schedule, now=0, expected_sha256=digest(schedule))  # structure only
    data = json.loads(Path(schedule).read_text())
    def epoch(key):
        return dt.datetime.strptime(data[key], '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc).timestamp()
    now = dt.datetime.now(dt.timezone.utc).timestamp() if now is None else now
    if now >= epoch('cleanup_by'):
        return 'CLEANUP_DUE'
    if now >= epoch('work_stop'):
        return 'WORK_STOPPED'
    if timer_state == 'inactive':
        return 'TIMER_INACTIVE'
    if cutoff_proof is None:
        return 'NOT_ATTEMPTED'
    proof = json.loads(Path(cutoff_proof).read_text())
    timer = proof.get('timer', {})
    require(proof.get('work_stop_utc') == data['work_stop'], 'cutoff proof deadline mismatch')
    require(timer.get('ActiveState') == 'active' and timer.get('SubState') == 'waiting',
            'cutoff proof is not armed')
    require(timer_state == 'active', 'current timer state unavailable or inactive')
    return 'TIMER_ARMED'


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest='action', required=True)
    run = sub.add_parser('run')
    run.add_argument('--external-dir', required=True, type=Path)
    run.add_argument('--step', required=True)
    run.add_argument('--command-json', type=Path)
    run.add_argument('--command-sha256')
    run.add_argument('--admission-receipt', type=Path)
    run.add_argument('--ledger', type=Path)
    run.add_argument('command', nargs=argparse.REMAINDER)
    status = sub.add_parser('resume-assessment')
    status.add_argument('--schedule', type=Path)
    status.add_argument('--cutoff-proof', type=Path)
    status.add_argument('--timer-state', choices=['active', 'inactive'])
    a = p.parse_args()
    if a.action == 'run':
        require(not a.command_json or not a.command, 'choose command JSON or inline argv')
        command = (command_from_file(a.command_json, a.command_sha256) if a.command_json else
                   a.command[1:] if a.command and a.command[0] == '--' else a.command)
        if command[:2] == ['gcloud', 'compute'] and any(x in command[:5] for x in ('create','delete')):
            require(a.command_json is not None, 'cloud mutation requires pinned staged command JSON')
        creation_guard(command, a.admission_receipt)
        deletion_guard(command, a.ledger)
        sys.exit(capture(a.external_dir, a.step, command))
    print(assessment(a.schedule, a.cutoff_proof, a.timer_state))


if __name__ == '__main__':
    main()
