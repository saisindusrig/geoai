"""Reject nonzero APT updates and warnings, including exit-zero root fallback.
This log gate alone does not prove signatures, permissions or installation.
"""
import argparse
from pathlib import Path
import re

def check(text, exit_code):
    if exit_code != 0:
        raise ValueError('APT update failed')
    if not text.strip():
        raise ValueError('APT evidence missing')
    if re.search(r'(?im)^\s*[WE]:|unsandboxed|permission denied|warning|NO_PUBKEY|EXPKEYSIG|BADSIG|not signed|expired', text):
        raise ValueError('APT security warning/error: reject even with exit zero')
    if 'Reading package lists' not in text:
        raise ValueError('incomplete APT update evidence')

if __name__ == '__main__':
    p=argparse.ArgumentParser();p.add_argument('log');p.add_argument('exit_file');a=p.parse_args()
    check(Path(a.log).read_text(),int(Path(a.exit_file).read_text().strip()))
    print('LOG_GATE_PASS; retain independent signature, namespace and sandbox evidence')
