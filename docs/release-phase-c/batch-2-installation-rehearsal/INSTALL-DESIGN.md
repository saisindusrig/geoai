# Proposed Ubuntu 24.04 offline installation rehearsal â€” design, not executed

This procedure is limited to a separately approved disposable Ubuntu 24.04 amd64 VM with synthetic state, installed active chrony, no prior PostgreSQL/Redis application data and no production credentials. Its systemd install unit is distinct from the later unprivileged application suite unit. The installer must write `/etc`, `/usr` and `/var/lib/dpkg`; therefore the suite unit's `ProtectSystem=strict` and restricted `ReadWritePaths` cannot be copied into the installation unit. That difference is explicit and requires owner review. `PrivateNetwork=yes`, `PrivateTmp=yes`, `ProtectHome=yes`, `KillMode=control-group`, a hard deadline and PID 1 ownership remain required. Do not run on a shared host.

## Inputs and admission

- Original outer TAR SHA-256: `9d7f3aacf205b4e77b2a42160cac57415ac5afb1639b2fe167a9c9212ebef25c`.
- Original native archive is the `native/struvocivil-apt-fix-final-20261028.tar.gz` member. Check the outer and its embedded manifests before extracting. Its 277 package hashes and six root pins were verified locally on Windows; native signature/expiry verification remains required.
- Overlay source SHA-256 values: see `SHA256SUMS` beside this document. The original verifier is `5652ae9965fd483b98bcd96610016f7ae31a59ee08f343f3b17f0e82f70a27ef`; the patched verifier must be `363f5d0e031d2f92ef02dd4966254f2eb7dec4cf89a3ce57d3a0de9b3bd698a6`. The original frozen 486-file source record is historical and must not be reused for the changed verifier.
- Record exact hashes of the overlay files after admission. No overlay is in the historical 26-file transfer plan. A separately authorized, strictly named overlay transfer is required.

## Preflight and preparation commands

`NATIVE_WORK` below is the absolute extracted native directory, with private 0700 ownership, after the original archive hashes and `SHA256SUMS.final` pass. `RUN_ID` is a unique synthetic run identifier chosen before execution. Use `set -euo pipefail`, `umask 077`, and send all output to a new owned evidence directory. Stop if any path already exists. Do not run a second instance while APT/dpkg holds a lock.

```bash
NATIVE_WORK=/srv/struvocivil-qualification/native-data/struvocivil-apt-fix-20261028
cd "$NATIVE_WORK"
sha256sum -c SHA256SUMS.final
sha256sum /approved-overlay/patch_verifier.py /approved-overlay/build_install_config.py
python3 /approved-overlay/patch_verifier.py "$NATIVE_WORK/struvocivil-offline/verify.py"
sha256sum "$NATIVE_WORK/struvocivil-offline/verify.py"
python3 target_preflight.py
python3 prepare_repository.py
APT_CONFIG="$NATIVE_WORK/apt.conf" /usr/bin/apt-get update --error-on=any
python3 simulate.py target
python3 /approved-overlay/build_install_config.py "$NATIVE_WORK"
```

The patch must run only after the frozen manifest check; require its output hash exactly. The original `apt.conf` is simulation-only and binds `solver/status`. `build_install_config.py` accepts exactly five authenticated `file:` sources with keyrings and directories inside this new native worktree, requires the `systemd-timesyncd` deny pin and produces `install.conf` with **`Dir::State::status "/var/lib/dpkg/status";`**. It keeps the isolated local sources, preferences, lists and archive cache; it never runs APT. Confirm the new config is mode 0600 and its source/key paths still resolve under `NATIVE_WORK`.

Before any installation, run the following *real-status* simulation in the same network-isolated service context intended for installation. Use the six exact versions, with no glob of all 277 DEBs:

```bash
APT_CONFIG="$NATIVE_WORK/install.conf" /usr/bin/apt-get --simulate --no-download --no-remove --no-install-recommends install \
 'redis-server=6:7.4.8-1rl1~noble1' 'redis-tools=6:7.4.8-1rl1~noble1' \
 'postgresql-17=17.11-1.pgdg24.04+2' 'postgresql-client-17=17.11-1.pgdg24.04+2' \
 'postgresql-17-postgis-3=3.6.4+dfsg-2.pgdg24.04+1' \
 'postgresql-17-postgis-3-scripts=3.6.4+dfsg-2.pgdg24.04+1'
```

Compare this exact operation list and package versions to `simulate.py target` evidence and the real preflight status. Reject removals, any upgrade/downgrade, `systemd-timesyncd`, unexpected provider or origin, missing archive cache file, nonzero exit, signature/expiry warning or changed installed state. Review holds and ensure all selected package archives match the authenticated manifest. `--no-download` must not be removed. Check post-staging and projected installation capacity; reserve at least 8,589,934,592 bytes genuinely free after installation, plus fixture/log growth.

## Installation unit and service-start gate

Only after the above review and separate installation authorization, a root-owned **installation** unit may run this exact APT command with `--simulate` removed. Its filesystem access must permit dpkg to write the disposable VM's real OS directories. Do not insert the old simulation APT_CONFIG. Unit stdout/stderr and exit must be captured before cleanup.

```bash
sudo systemd-run --unit=struvocivil-b2-install-RUN_ID --service-type=exec --wait --pipe \
 --property=PrivateNetwork=yes --property=PrivateTmp=yes --property=ProtectHome=yes \
 --property=KillMode=control-group --property=SendSIGKILL=yes \
 --property=RuntimeMaxSec=3600 --property=TimeoutStopSec=60 \
 --working-directory="$NATIVE_WORK" \
 /usr/bin/env APT_CONFIG="$NATIVE_WORK/install.conf" \
 /usr/bin/apt-get --yes --no-download --no-remove --no-install-recommends install \
 'redis-server=6:7.4.8-1rl1~noble1' 'redis-tools=6:7.4.8-1rl1~noble1' \
 'postgresql-17=17.11-1.pgdg24.04+2' 'postgresql-client-17=17.11-1.pgdg24.04+2' \
 'postgresql-17-postgis-3=3.6.4+dfsg-2.pgdg24.04+1' \
 'postgresql-17-postgis-3-scripts=3.6.4+dfsg-2.pgdg24.04+1'
```

`RUN_ID` is a literal placeholder: replace it with the recorded unique run identifier, then save the fully expanded command. `systemd-run` creation/execution, service property support, `PrivateTmp` write access, real dpkg status binding and package script behavior are **PENDING NATIVE VALIDATION**. Before installing, run a no-package read-only probe unit with these same containment properties and workdir. Record `systemctl show` properties, effective UID, `findmnt`, executable permissions, temp write probe and `dpkg-deb --show` success. The previous preparation unit failed with EACCES; its definition was not preserved, so do not assert that this proposed unit fixes it. Abort on any failed probe, without modifying unit protections to force it through.

On the disposable VM, preserve an existing `/usr/sbin/policy-rc.d` if present and stop for review; do not overwrite it. If absent and separately approved, install a root-owned 0755 policy script returning 101 before APT to suppress package-triggered service starts. Record its hash, inode and creation marker. Remove only that exact created script after the unit stops and its ownership/hash still match; interruption cleanup must run independently. This policy covers `invoke-rc.d`/`deb-systemd-invoke`, but direct maintainer-script service calls may bypass it. Check unit journal and service status before accepting the rehearsal. Chrony must remain installed, active and at its original version with matching configuration hashes; `systemd-timesyncd` must remain absent. If any service starts unexpectedly or chrony changes, mark FAIL and stop.

The exact policy file bytes, if its creation is approved, are `#!/bin/sh\nexit 101\n` (SHA-256 `c2bcd9decf63ff2c0d9f473f38bc3607900530aad80f99139855d56678456230`). Create it with an exclusive `open(..., O_CREAT|O_EXCL|O_NOFOLLOW, 0755)` as root only after confirming absence; record its inode and hash. On normal or interrupted completion, the outside watcher must first confirm all install-unit processes stopped, then compare the inode, owner and hash before unlinking this one owned file. A pre-existing policy file, mismatch or race is a STOP requiring owner review. The policy must be in place **before** the install unit starts and cannot be made visible only inside its private `/tmp`.

PrivateNetwork must be observed via distinct host/unit network namespace IDs and only loopback interfaces. All five sources must remain `file:` and signed, with no host sourceparts/trusted key fallback. Record `APT_CONFIG`, command, environment variables relevant to APT and `TMPDIR` (redact unrelated secrets), source list, preferences, signed index verification, package hashes, APT logs, pre/post dpkg status hash and selections, `dpkg --audit`, chrony state/config hashes, service state, free bytes and unit result. PID 1's `RuntimeMaxSec`/cgroup kill is the independent deadline. A separate watcher outside that cgroup must record status and ensure no owned descendants survive; it must not kill unrelated processes. A timeout, interruption, nonzero APT exit, dpkg audit finding or missing evidence is FAIL, never PASS. Preserve the failed state and exported evidence, then use the separately authorized VM/disk deletion procedure; do not attempt in-place rollback on a shared or protected system.

The later application suite watchdog has a separate 16,200-second limit and seven-suite timeline. No application suite may start until this installation gate and the environment checks pass. This design is ready for owner review; actual Ubuntu installation acceptance remains pending.
