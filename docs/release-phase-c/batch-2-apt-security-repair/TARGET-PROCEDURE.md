# Future Ubuntu procedure — not execution authorization

No command below was run against Ubuntu in this task. Run only with separately approved infrastructure, transfer and preparation scope. Installation and suites have separate gates.

## Proposed resources and bounds

Candidate run/VM/tag `b2i-20261029-02` / `struvocivil-b2i-20261029-02`; disk `struvocivil-b2i-20261029-02-boot`; firewall names `struvocivil-b2i-20261029-02-iap22` and `struvocivil-b2i-20261029-02-deny-in`. Recheck uniqueness before approval. Project struvocivil-918c9; asia-south1-a; e2-standard-8 (8vCPU/32GiB); Ubuntu24.04amd64 pinned approved image;100GiB pd-balanced auto-delete; no externalIP, service account/scopes or IPv6; OS Login/IAP access verified separately. Proposed tag-scoped allow TCP22 from35.235.240.0/20 priority900, deny other IPv4 ingress priority1000. No rule is created here; review effective existing rules and actual network before approving.

Installation-only envelope: T0 is confirmed VM creation time recorded externally as UTC. By T+20 verify historical staging/extraction; +35 exact-context probe and repair; +45 secure update; +55 real-status simulation/review; stop installation at+75; verify exported evidence+90; operator exact-ID cleanup+105; fixed automatic DELETE+115; independently verify absence by+120. Never restart the clock or use a relative timer that resets on session reconnect. Delay/failure shortens the run; it does not authorize extension. Specify absolute UTC deadlines and a named human cleanup operator before VM creation. PID1/cgroup installation runtime3600s does not replace the external absolute+75 cutoff.

The two-hour envelope cannot include seven suites. A later separately authorized application environment needs the recorded minimum11101s, alarm allocation14580s (startup300; native-files300; migration-chain300; postgres-domain300; postgres-roles180; application-http300; process-recovery900; redis-runtime12000),16200s service watchdog plus60s kill grace, and approximately six-hour total preparation/export/cleanup envelope. See batch-2-cleanup/watchdog.md and batch-2-readiness-review/report.md. Do not attempt that work under the installation-only115-minute deadline.

Cost exposure must be approved using fresh account INR quotes: installation trial up to(115/60 × hourly VM price)+(100 ×115/(60×730) × INR/GiB-month)+other usage+applicable tax; quote120minutes as contingency. A later6-hour trial uses6hours and600/730GiB-month. Historical pricing/GST estimates are not current quotes. Approval remains blocked until owner cap, applicable tax and cleanup operator are recorded. This document neither authorizes spending nor provisions resources.

## Admission and initial probe

1. Independently verify historical26 payloads and approved controls at source and destination. Keep historical manifests unchanged. Validate outer/nested archive paths, duplicate names, allowed contained hardlinks, exact sizes/hashes before safe extraction. Never extract over existing paths or preserve untrusted ownership/modes.
2. Admit the historical six-file rehearsal overlay and this separate repair-overlay manifest with out-of-band SHA256 pins. No recursive project transfer. Use private root-owned `/srv/struvocivil-approved-repair` for the new overlay, with only manifest-listed regular files; no links. This task has not transferred them.
3. The immutable native copy for repair input is `/srv/struvocivil-qualification/native-input/struvocivil-apt-fix-20261028`. Create source files0600/root and directories0700/root while safely extracting. Do not patch or regenerate this copy's `sources.list`: repair expects the exact archived bytes and rebases them itself. On a distinct private verification copy, verify SHA256SUMS.final, apply the previously admitted verifier patch, check its expected hash, run verifier/preflight without optimization. Archives remain unchanged. Do not run simulate.py against the new dedicated tree; it is not a relocated native script workspace.
4. Before any repository operation, the no-package probe in the **exact intended unit** records id, effective groups, unit properties, mountinfo, namespace IDs, namei/stat for source/new destination parents, writable private/tmp fsync and `dpkg-deb --show` on a hash-admitted DEB. The verified DEB and scripts must already exist; no missing wrapper is assumed. Require `/usr/bin/setfacl`, `/usr/bin/getfacl`, `/usr/bin/python3`, apt-get, apt-config, gpgv, dpkg-deb, systemd and ACL support. Do not install missing tools under preparation approval.

## Layout command and native permission acceptance

Within the approved root preparation unit, preserve `PrivateNetwork=yes`, `PrivateTmp=yes`, `ProtectHome=yes`, `KillMode=control-group`, `SendSIGKILL=yes`, bounded RuntimeMaxSec and TimeoutStopSec. Use the reviewed preparation-unit protections; if its filesystem restrictions prohibit writing the dedicated tree or creating a synthetic private probe under/srv, STOP for review rather than removing restrictions. Do not inherit PYTHONOPTIMIZE/APT_CONFIG/TMPDIR from an operator shell. Set LC_ALL=C and TMPDIR=/tmp explicitly in the unit.

```bash
# INVENTORY_SHA is the literal apt-inputs.json SHA from the separately admitted overlay-manifest.
# Do not derive trust merely by hashing an untrusted replacement on the target.
python3 -I -B /srv/struvocivil-approved-repair/repair_layout.py \
  --inventory /srv/struvocivil-approved-repair/apt-inputs.json \
  --inventory-sha256 "$INVENTORY_SHA" \
  --source /srv/struvocivil-qualification/native-input/struvocivil-apt-fix-20261028 --apply
```

Capture exit/stdout/stderr. Repeat the identical command before APT and require success with unchanged content and ACLs. Run `getfacl -cpn`/`namei -l` on each ancestor and approved tree; verify group/other empty in the tree, root immutable inputs and _apt-owned0700 partial dirs. The script's child performs real read/write-denial/private-sentinel checks. Require actual uid/group evidence and verify no supplementary privileges. Exercise interrupted staging and symlink/tamper rejection only in a separate synthetic fixture/run, never against the admitted production-like copy. A stale fixed destination is a stop, not an automatic removal instruction.

## Secure update, target simulation and installation gate

Set `APT_TREE=/srv/struvocivil-apt-b2i-20261029-02`. Record/hash generated sources, preferences and install.conf. Inspect effective `apt-config dump` under the same sanitized environment: sandbox _apt; real status; only five signed file sources; empty fragments/global trust; no insecure/freshness override or hooks. Capture network namespace evidence: distinct from host and loopback only. No fallback to host networking.

Run these **inside the approved isolated unit**, with stdout/stderr redirected to a new root-private evidence directory. Preserve the exit even if nonzero; do not allow a pipe/tee to hide it:

```bash
set +e
/usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C TMPDIR=/tmp \
 APT_CONFIG="$APT_TREE/install.conf" /usr/bin/apt-get update --error-on=any \
 >"$EVIDENCE/apt-update.log" 2>&1
rc=$?
printf '%s\n' "$rc" >"$EVIDENCE/apt-update.exit"
set -e
python3 -I -B /srv/struvocivil-approved-repair/gate_update.py \
 "$EVIDENCE/apt-update.log" "$EVIDENCE/apt-update.exit"
```

Require exit0 and zero warnings/root fallback. Independently record authenticated InRelease fingerprints, index/hash chain, validity/identity/component, cached package hashes and actual `_apt` acquisition behavior. A clean synthetic log or the log gate alone cannot prove this. Expired metadata, missing keys, inaccessible files or changed pinned bytes STOP; no downloads or authentication bypass.

Capture real dpkg status hash, holds, audit, chrony version/active state/config hashes and systemd-timesyncd absence. The target simulation command is:

```bash
/usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C TMPDIR=/tmp \
 APT_CONFIG="$APT_TREE/install.conf" /usr/bin/apt-get \
 --simulate --no-download --no-remove --no-install-recommends install \
 'redis-server=6:7.4.8-1rl1~noble1' 'redis-tools=6:7.4.8-1rl1~noble1' \
 'postgresql-17=17.11-1.pgdg24.04+2' 'postgresql-client-17=17.11-1.pgdg24.04+2' \
 'postgresql-17-postgis-3=3.6.4+dfsg-2.pgdg24.04+1' \
 'postgresql-17-postgis-3-scripts=3.6.4+dfsg-2.pgdg24.04+1'
```

No solver/status binding is permitted. Review every selected operation/version/origin against authenticated manifests and actual cache; the169 cached DEBs are not an assertion of target closure. Stop on removals, unapproved upgrade/downgrade, chrony change, timesyncd/provider conflict, missing cached archive, unexpected source, nonzero exit, warning or changed status baseline. Five supplemental DEBs and application wheelhouse remain separately admitted historical inputs, not automatically included or installed by this repair. If required, their exact installation/closure needs its own reviewed command; never add an unreviewed package list.

**STOP FOR EXPLICIT INSTALLATION AUTHORIZATION** after evidence review. Only then may the identical approved command drop `--simulate`, under the installation unit and absolute cutoff. Require exclusive policy-rc.d creation only if absent with the historical pinned101 script, pre/post status/hash and service observations, chrony preservation, dpkg audit, exact Redis/PG/PostGIS versions, no unexpected services, and policy removal only by matching inode/owner/hash after owned processes stop. Historical INSTALL-DESIGN.md defines these controls. Direct maintainer-script service calls remain an observation/stop gate. No application suites start in this installation-only trial.

## Capacity, evidence and cleanup

The extra APT tree copies about460MB independently of existing archive/extraction/cache copies. Measure actual filesystem free bytes after staging and estimated selected Installed-Size/unpack/log growth; require at least8589934592bytes genuinely free after installation, plus growth allowance. 100GiB allocation alone is not proof. No existing evidence is removed for space.

Capture all command text, overlay/generated hashes, ACLs, uid/groups, unit properties/cgroup/network namespace, signed metadata results, update/simulation/installation exit and logs, dpkg/chrony/service before-after evidence, free bytes and cleanup observations. Export sanitized evidence and verify SHA256 before deletion; never export production credentials, private keys or protected records.

Independent external cleanup operator retains run ID, numeric VM/disk IDs, zone/project, firewall identities, absolute deadlines and evidence destination outside VM/session. On disconnect, reconnect through a separate authorized session immediately; do not wait beyond105minutes. Verify each resource still matches the run's recorded ID/creation time, then delete only that authorized VM, auto-delete boot disk (verify actual absence) and exact tagged firewall rules; verify no owned resources remain. Fixed115-minute VM deletion is a backstop, not firewall cleanup or guaranteed disk deletion. No wildcard/project-wide cleanup. Stop only the named cgroup and confirm no descendants before policy cleanup. On any failed gate preserve evidence, mark FAIL and perform this separately approved cleanup; do not weaken sandboxing or restart the clock.
