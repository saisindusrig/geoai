"""Read-only final local gate before a separately authorized cloud create.

This never creates, changes or deletes a cloud resource. Its PASS is only an
operator decision aid; live cloud identity/security checks remain mandatory.
"""
import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path

SCHEDULE_SHA = '0fcc9569eedcb04b64e9b911b03092ba74da6ab7fb36b15e8355ca197d10607c'
RUN = 'struvocivil-b2i-20261031-04b-r3-1400'
EARLIEST = dt.datetime(2026, 10, 31, 8, 30, tzinfo=dt.timezone.utc)
LATEST = dt.datetime(2026, 10, 31, 8, 45, tzinfo=dt.timezone.utc)


def need(condition, message):
    if not condition:
        raise ValueError(message)


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def when(value):
    return dt.datetime.fromisoformat(value.replace('Z', '+00:00')).astimezone(dt.timezone.utc)


def check(schedule, ledger, approval, cost, preflight, packet, now=None, expected_resources=()):
    now = dt.datetime.now(dt.timezone.utc) if now is None else now
    need(EARLIEST <= now <= LATEST, 'outside exact 14:00–14:15 IST create window')
    need(sha(schedule) == SCHEDULE_SHA, 'schedule hash mismatch')
    s = json.loads(Path(schedule).read_text())
    need(s['run'] == RUN and s['start'] == '2026-10-31T08:30:00Z' and
         s['work_stop'] == '2026-10-31T09:45:00Z' and
         s['absence_by'] == '2026-10-31T10:30:00Z', 'schedule content mismatch')
    l = json.loads(Path(ledger).read_text())
    need(l.get('run') == RUN and l.get('schedule_sha256') == SCHEDULE_SHA and
         l.get('project') == 'struvocivil-918c9' and l.get('zone') == 'asia-south1-a',
         'external ledger identity mismatch')
    need(l.get('approved_new_schedule') is True and
         l.get('owner_native_simulation_approved') is True and
         isinstance(l.get('resources'), dict) and
         set(l['resources']) == set(expected_resources),
         'approval missing or unexpected partial creation state')
    if expected_resources:
        import operator_ledger as live
        for kind in expected_resources:
            observed = live.fetch(kind)
            need(observed is not None and live.validate(kind, observed) == l['resources'][kind],
                 'previous resource identity changed: ' + kind)
    need(l.get('packet_sha256') == sha(packet), 'packet delivery hash differs from ledger')
    a = json.loads(Path(approval).read_text())
    need(a.get('decision') == 'APPROVED_14_TO_16_IST_2026_10_31' and
         a.get('schedule_sha256') == SCHEDULE_SHA and
         l.get('approval_sha256') == sha(approval), 'owner approval receipt mismatch')
    need(a.get('max_gross_inr') == 500 and a.get('sole_operator_manual_cleanup') is True and
         a.get('no_cloud_auto_delete') is True and
         set(a.get('scopes', [])) == {'firewall_creation', 'paid_vm_creation',
                                    'native_apt_simulation_only', 'acl_install_if_required'},
         'scope/cost/manual cleanup approval mismatch')
    c = json.loads(Path(cost).read_text())
    need(c.get('project') == 'struvocivil-918c9' and
         c.get('gross_inr_before_credits') is not None and
         0 < float(c['gross_inr_before_credits']) <= 500 and
         all(c.get(x) is True for x in ('tax_included', 'ancillary_included',
                                       'contingency_included', 'owner_acknowledged_cap')) and
         bool(c.get('account_sku_source')), '₹500 gross cost evidence incomplete')
    quote = when(c['quote_utc'])
    need(dt.timedelta(0) <= now - quote <= dt.timedelta(hours=1), 'cost quote stale/future')
    p = json.loads(Path(preflight).read_text(encoding='utf-8-sig'))
    need(p.get('status') == 'GO_CANDIDATE' and p.get('schedule') == 'SCHEDULE_PENDING_OWNER_ADMISSION' and
         p.get('staged_copies', {}).get('patched_verifier_sha256') ==
         '363f5d0e031d2f92ef02dd4966254f2eb7dec4cf89a3ce57d3a0de9b3bd698a6',
         'offline source/verifier preflight incomplete')
    return {'status': 'LOCAL_ADMISSION_CHECK_PASS_LIVE_CLOUD_RECHECK_REQUIRED',
            'run': RUN, 'schedule_sha256': SCHEDULE_SHA,
            'checked_utc': now.isoformat(),
            'expected_resources': sorted(expected_resources),
            'latest_create_utc': LATEST.isoformat()}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('schedule', 'ledger', 'approval', 'cost', 'preflight', 'packet'):
        p.add_argument('--' + name, type=Path, required=True)
    p.add_argument('--expected-resource', action='append', choices=['deny', 'iap'])
    a = p.parse_args()
    print(json.dumps(check(a.schedule, a.ledger, a.approval, a.cost, a.preflight, a.packet,
                           expected_resources=a.expected_resource or ()), indent=2))


if __name__ == '__main__':
    main()
