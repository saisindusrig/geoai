# StruvoCivil R4 v3 launcher integration — local implementation report

**31 October 2026 IST. Review-only candidate. No systemd unit, VM, package, service or application was started.** This version extends the verified R4 v2 design without changing any R3, R4 v1 or R4 v2 source/evidence. A new owner-approved schedule and disposable target are not present.

## Changes and sequence

`trial_coordinator_v1.py` is a fail-closed state machine and guarded future Linux CLI. It validates canonical config/binding/workload hashes, owner approval scope and seven absolute deadlines, with a ten-minute maximum for dummy control; verifies timer creation and action before starting either worker; waits for both real registration fragments; seals the registry; releases ACL first; verifies ACL completion and a separate native functional-readiness receipt; only then releases preparation. It records numbered durable command, unit, journal, cutoff and cleanup evidence. Any launch, timeout, evidence, receipt, cutoff or cleanup error remains failure and attempts exact-resource recovery. Qualification and dummy-control modes have different receipt schemas and result labels.

`linux_systemd_backend_v1.py` implements that contract for a future disposable Ubuntu host. It requires root-owned private `0700` source/control directories, regular `0600` files, an externally supplied owner approval, a SHA-pinned runtime code manifest, matching boot ID and exact `/srv` run paths. It uses argument arrays, bounded command waits and no shell. Transient workers run under `PrivateNetwork`, `PrivateTmp`, `ProtectHome`, `ProtectSystem=strict`, `ReadWritePaths`, `NoNewPrivileges`, control-group kill and runtime/stop limits. It preserves raw exits/stdout/stderr, `systemctl show` properties and journals. Cleanup stops a live unit only after matching its registered invocation, PID and cgroup, then checks post-state, recursive cgroup and `/proc`; missing identity remains UNKNOWN. This code was not exercised against genuine systemd.

`systemd_show_v1.py` strictly parses the selected `systemctl show` key/value, `ExecStart` and UTC timer deadline shapes. The v3 copies of `timer_binding_v1.py` and `cutoff_helper_v4.py` use it; unknown native output fails closed. The v3 registry records the coordinator PID/start tick/cgroup in the sealed registry so the cutoff's run-name process scan exempts only that exact controller. PID reuse, changed cgroup or a controller in a worker cgroup fails. `dummy_workload_v1.py` writes only clearly marked dummy receipts for the proposed bounded systemd control test. The three `-I` Python entry points verify root/private script staging before admitting sibling-module imports; this isolation behavior itself still needs native confirmation.

The inherited cache receipt, evidence-capture contract and Linux application plan are copied unchanged. The 169-record native cache, signed APT, chrony/zero-drift and application requirements are retained as acceptance gates; no new evidence is claimed for them. `DISPOSABLE-SYSTEMD-DUMMY-PLAN.md` and `ACCEPTANCE-AND-EXPORT.md` give a bounded dummy-only procedure and an objective export checklist.

## Hashes and local evidence

The runtime-code manifest SHA-256 is `bb94b9c33adb1ded3de28838196c3e627d9371e878395bbb4455fac28d27bfcd`. It binds the eight runtime modules. The exact ZIP hash is recorded in the separately delivered `R4-V3-DELIVERY.json`. All code, tests, documents and logs are individually listed in `SHA256SUMS` and `CANDIDATE-MANIFEST.json`.

| Runtime file | SHA-256 |
|---|---|
| `cutoff_helper_v4.py` | `ea04b43a903b762ddea70bda81e5d458ad83f3f19d838dd6921dce37e839fafa` |
| `launch_registry_v1.py` | `441723442c403c4b120e57afd3fdea83a6acdc62be688491966734fd851f7c5a` |
| `timer_binding_v1.py` | `43945ab176b9a3d2476dd96881cb9e8ec092f421a250545264837406acd3231c` |
| `systemd_show_v1.py` | `a5ebdfae9c8f902b69d7da3508ac2d7e1122daa3b1355fd29e68aeefbc5b6b3d` |
| `trial_coordinator_v1.py` | `cdbe8ed58d50d88f28d340dd1dbadf8a2535a53056b69932f7179bd70ba58700` |
| `linux_systemd_backend_v1.py` | `308c7323c011bc4d4e6176608e0f85783953a16dec8590e2d5c1fab7d74edc89` |
| `cache_receipt_v1.py` | `46a14bc17548d37a65343a4a8314cbb065bae01072524a925b04ac6af6511259` |
| `dummy_workload_v1.py` | `397136f1835211178a74be0d30c9018b6c649ab40fb0c0c6f88cbed8817d3c03` |

Normal offline `unittest` discovery: **52/52 passed, 0 failures, 0 errors, 0 skips**. Optimized `python -O -B`: **52/52 passed, 0 failures, 0 errors, 0 skips**. Total **104/104 local executions**. The suite covers active/unloaded/failed-stop helper behavior, cgroup descendants and PID reuse, timer action/deadline parsing, interrupted launch, failed registration, missing/bad ACL receipt, disappearing unit, survivor and late-cutoff rejection, exact controller exemption, cleanup failure, already-installed ACL/no-op versus unapproved package drift and all 169 synthetic cache records. All **14 Python files** passed AST parsing. See `TEST-normal.log`, `TEST-optimized.log` and `TEST-RESULTS.json`. No native Ubuntu syntax/runtime claim is made from Windows AST and synthetic tests.

`PRESERVATION-BEFORE.json` and `PRESERVATION-AFTER.json` contain **39 identical path/size/SHA-256 rows**; `PRESERVATION-COMPARISON.json` reports no mismatch. This includes the R3 final TAR `93272b714c09880f92c927205cfface5c94de7fd10303f755431016f46f98f2d`, R3 candidate ZIP `ce81c777fba033b4a601abb86f9aa7a8bc4f62c82589229d626d4ca21dfc0812`, R4 v1 ZIP `ba4d8ec83d96fbb1f9bed5d668b503bd7f8c8fb7f89cd835b9936b2fe209acb0`, and R4 v2 ZIP `117043c2a8ee9d5326710c160aaa76a21d5fdab7867f641756d6a5cb44add212`. The R4 v2 report remains SHA-256 `581d23b11f73a23c3754b230ccbb1321903f8068c53e3bfcee1b81d858e7c817`.

## Remaining blockers

1. **Genuine disposable Ubuntu systemd integration is pending.** Actual `systemctl show` `ExecStart`, deadline, invocation and completed/unloaded service formats, `systemd-run --wait` behavior, `-I` imports, transient unit cleanup, namespace/cgroup observations and fsync failure paths are unverified. A native mismatch requires a new reviewed version. The dummy plan is deliberately not executed here.
2. **No admitted runtime packet.** A fresh owner-approved absolute schedule, run/boot/image identity, exact root-owned staging, canonical config/binding/workload JSON and their hashes, owner approval file, resource identity and cost/cleanup budget are missing. The test coordinator must not be run until these are provided and independently checked. It cannot authorize spending.
3. **The qualification workload is not supplied.** The proposed dummy workload does no ACL, APT, cache or application verification. A later native qualification must supply separately reviewed, SHA-pinned ACL and preparation workloads and prove the named `_apt` functional access, chrony continuity, only-approved ACL package delta, signed APT provenance and 169/169 byte/size/identity records. The backend's current functional-receipt interpretation must be checked against those actual workload outputs before admission.
4. **Failure recovery has an honest unknown state.** If launch is interrupted before a unit writes its authenticated fragment, this candidate refuses name-only stopping. The operator needs a separately approved, identity-verified manual recovery path and must preserve the partial-launch journal. Missing/failed evidence writes cannot be converted into PASS. The completed R3 trial's omitted cache transcripts, cutoff journal, signed metadata, image ID and final cloud absence evidence remain unrecoverable from this candidate.
5. **Application and external controls remain.** PostgreSQL 17/PostGIS 3.6.4, Redis durability/TLS, file publication, process-restart recovery and structural sign-off still need genuine dependency-complete Linux qualification. Fresh cloud quota/IAP/firewall, gross spending including taxes, evidence export and exact-resource deletion/absence checks require separate review and owner admission.

**GO for review of the local R4 v3 candidate; NO-GO for genuine systemd test or Trial 04B execution.** Stop after local preparation.
