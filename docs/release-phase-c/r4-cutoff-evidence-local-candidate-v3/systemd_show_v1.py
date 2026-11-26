"""Strict parser for selected real `systemctl show` property formats.

Unknown serialization fails closed; a disposable Ubuntu integration test must
capture the actual target version before this packet can be admitted.
"""

import datetime as dt
import re


class ShowError(ValueError):
    pass


def need(ok, message):
    if not ok:
        raise ShowError(message)


def properties(raw: str, expected: tuple[str, ...]) -> dict[str, str]:
    need(isinstance(raw, str) and raw and not ('\r' in raw or '\0' in raw),
         'empty/control-character systemctl output')
    lines = raw.splitlines()
    need(len(lines) == len(expected), 'missing/extra systemctl property')
    result = {}
    for line in lines:
        need('=' in line and not line.startswith((' ', '\t')), 'malformed property')
        key, value = line.split('=', 1)
        need(key in expected and key not in result, 'duplicate/unknown property')
        result[key] = value
    need(set(result) == set(expected), 'missing systemctl property')
    return result


def utc_deadline(value: str) -> str:
    need(isinstance(value, str), 'missing timer deadline')
    match = re.fullmatch(r'([A-Za-z]{3}) (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) UTC', value)
    need(match is not None, 'unexpected timer deadline format')
    try:
        moment = dt.datetime.strptime(match.group(2), '%Y-%m-%d %H:%M:%S')
    except ValueError as exc:
        raise ShowError('invalid timer deadline') from exc
    need(match.group(1) == moment.strftime('%a'), 'timer weekday/date mismatch')
    return moment.strftime('%Y-%m-%dT%H:%M:%SZ')


def execstart(value: str, expected_argv: list[str]) -> list[str]:
    """Parse systemd's `{ path=... ; argv[]=... ; ... }` serialization.

    Paths/arguments in this admitted command are ASCII and contain no spaces,
    quotes, backslashes or semicolons. Any escaped/quoted variant is rejected
    until tested on the exact native systemd version.
    """
    need(isinstance(value, str) and value.startswith('{ ') and value.endswith(' }'),
         'unexpected ExecStart envelope')
    chunks = value[2:-2].split(' ; ')
    fields = {}
    for chunk in chunks:
        need('=' in chunk, 'malformed ExecStart field')
        key, item = chunk.split('=', 1)
        need(key not in fields, 'duplicate ExecStart field')
        fields[key] = item
    need({'path', 'argv[]', 'ignore_errors'} <= set(fields)
         and fields['path'] == '/usr/bin/python3'
         and fields['ignore_errors'] == 'no', 'wrong ExecStart identity')
    argv = fields['argv[]']
    need(bool(argv) and not re.search(r'[\\"\';\t\r\n]', argv)
         and '  ' not in argv, 'ambiguous ExecStart argv')
    parts = argv.split(' ')
    need(parts == expected_argv and parts[0] == fields['path'], 'wrong ExecStart argv')
    return parts
