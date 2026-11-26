Independent Linux containment — DESIGN ONLY, native acceptance PENDING.

After separate owner approval on an isolated host, prepare a dedicated unprivileged struvoqual account and private /srv/struvocivil-qualification source/runs paths. Do not run this procedure on production. A systemd system service creates a PID-1-owned cgroup; the watchdog is outside the runner's process tree. No daemon, cgroup, account or configuration was created during local validation.

Proposed command, executed ONLY by the separately authorized operator after native dependencies and the environment manifest have genuinely passed:

```bash
sudo systemd-run --unit=struvocivil-qualification-batch2-01 --service-type=exec \
  --uid=struvoqual --gid=struvoqual --property=UMask=0077 \
  --property=RuntimeMaxSec=16200 --property=TimeoutStopSec=60 \
  --property=KillMode=control-group --property=SendSIGKILL=yes \
  --property=Delegate=no --property=NoNewPrivileges=yes \
  --property=PrivateNetwork=yes --property=ProtectHome=yes \
  --property=ProtectSystem=strict \
  --property=ReadWritePaths='/srv/struvocivil-qualification/runs /srv/struvocivil-qualification/source/.local-development' \
  --working-directory=/srv/struvocivil-qualification/source \
  /srv/struvocivil-qualification/venv/bin/python -I -B scripts/linux_qualification/runner.py \
  --manifest qualification/source-manifest.json \
  --dependency-manifest /srv/struvocivil-qualification/linux-environment.json \
  --run --workspace /srv/struvocivil-qualification/runs/trial-batch2-01
```

The two writable directories must be explicitly provisioned privately before launch. Confirm systemd/cgroup v2 availability and the exact property support first. PrivateNetwork preserves in-service loopback for PostgreSQL/Redis and forbids network egress; no external port exposure is needed. A 4.5-hour unit cutoff covers the 14,580-second alarm allocation plus bounded stop grace; the proposed six-hour environment window also budgets preparation and export. These are planning allocations, not measured runtime acceptance.

Native acceptance procedure: use a separately named SYNTHETIC containment test unit; record its exact unit ID, cgroup path, boot ID and process start identities. Spawn controlled child/grandchild workers, kill only that unit's main PID through systemd, and confirm its cgroup becomes empty. Separately test RuntimeMaxSec expiry and TimeoutStopSec escalation using a short-lived disposable test unit, including a child that ignores SIGTERM. Keep an unrelated sentinel OUTSIDE the test cgroup and verify it survives. Verify systemd show MainPID, ControlGroup, Result and ExecMainStatus plus cgroup.events populated=0. Require no surviving descendants before acceptance. Do not infer success from the main PID alone or from Windows job tests.

Harness exceptions and SIGTERM now enter owned cleanup; POSIX process groups reduce orphan risk, but PID reuse/races, native uninterruptible I/O, parent SIGKILL, power loss and PID-1 failure cannot be certified by Windows. PID-1 cgroup containment is the independent layer. Existing scratch is retained for private diagnosis, never recursively removed by the runner. No production service may share the test cgroup.

Separate infrastructure cleanup remains the owner's job: after sanitized evidence export, independently verify exact resource IDs/creation time and no protected workloads, delete only separately authorized trial VM/disks, and re-query their absence. Stopping a service or VM does not prove disk deletion. No cloud cleanup command was executed or authorized by this document.
