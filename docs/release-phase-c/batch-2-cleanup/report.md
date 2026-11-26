Cleanup hardening readiness — local PASS / genuine Linux BLOCKED.

Seven disposable Windows ownership tests passed, including abrupt controller death (kill-on-close job), command timeout, setup interruption, unowned-handle rejection, failed disposal, and a surviving unrelated sentinel. Ten preparation tests passed. Existing offline backend regression: 81 passed, 2 HTTP tests skipped, 5 passing subtests. No Linux acceptance is claimed.

Harness-only changes: command and service children are registered in one owner; Windows commands are gated until assignment to private kill-on-close jobs, and Linux children use dedicated process groups. Normal/timeout/interrupted commands clean their owned tree. Test fixture SIGKILL goes through ownership and releases reaped handles. Constructor setup is inside the runner cleanup boundary. Processes are stopped before pool disposal; dispose(close=False) avoids synchronous network closes, and resource failures are recorded independently. Cleanup resource failures prevent a PASS. Production backend code, migration 013 and previously qualified business behavior are unchanged.

Remaining BLOCKED/PENDING: all genuine Ubuntu process-group and cgroup tests; parent SIGKILL/power-loss guarantees outside the process require the independent supervisor procedure in watchdog.md. This is not an unconditional cleanup guarantee. The same five missing native DEBs and genuine loader/GIS/font/TLS/environment checks from admission/missing-prerequisites.json remain outstanding. No candidate manifest was promoted to COMPLETE.

Exact local regression commands (from D:\layout project):

```
backend/.venv/Scripts/python.exe -I -B scripts/linux_qualification/test_owned_process.py
backend/.venv/Scripts/python.exe -I -B scripts/linux_qualification/test_preparation.py
backend/.venv/Scripts/python.exe -I -B scripts/run_application_qualification.py
```

The independent native command and acceptance steps are in watchdog.md; do not execute before separate environment, package installation/validation and trial authorization. No cloud operations, download, installation, transfer, paid service or Linux suite execution occurred. Prior packet remains byte-verified but HISTORICAL: do not execute it against the changed harness. The replacement transfer-manifest.json, transfer-payload.tar and SHA256SUMS cover the new source, revised documents and unchanged dependency inputs. Public launch and engineering certification stay blocked.
