# Gate 2X-C — Synthetic-only acceptance harness specification

25 October 2026. **REVIEWABLE SPECIFICATION ONLY — no script/helper/test executed, no canary created, no isolation PASS.** Owner-reported smoke-test success is preliminary; commands, independent evidence and full case coverage have not been supplied/verified in this task. Preparation does not authorize the commissioning actions below.

## Harness contract and state machine

Use a separately reviewed, offline-delivered guest harness and minimal native helper. No host npm/Node/Python, compiler, browser or application process may be used to develop/test it under the present authorization. Future compilation or artifact acquisition requires separate approval. Native helper source/binary correspondence, hashes, Win32 error handling and exact runtime/executable paths remain **UNQUALIFIED**. This specification satisfies preparation; it is not a claim that a runnable harness is ready.

States: `PREPARED -> REVIEWED -> COMMISSIONING_AUTHORIZED -> CONFIG_ATTESTED -> CANARY_RUNNING -> EVIDENCE_REVIEWED`. No transition to `ISOLATION_PASS` unless every required case passes with independent sign-off. Application transfer and execution require **separate** approvals after that. `FAIL`, `UNQUALIFIED`, missing output, timeout, unexpected target or configuration drift locks subsequent transitions. Never infer PASS from absence of logs.

Run input schema, all values supplied anew by an approved operator:

- `run_id`: fresh random nonce, not a reused smoke-test identifier.
- `vm_name`: exactly `StruvoCivil-TestVM`; name is an owner-supplied planning binding, not current identity proof.
- `host_synthetic_roots`: explicitly registered, newly created disposable **canary-only** directories outside inputs/media; fake text resembling database/CAD/result/credential file classes, containing only random test markers. No old database, engineering, backup, account or secret path. Do not import the original project path list into the probe manifest.
- `guest_allow_root`, `guest_evidence_root`, `guest_probe_root`: new guest-local directories, mutually documented, no shares or reparse ancestry. No originals, application history or real accounts.
- `targets`: exact opaque target IDs mapped to registered synthetic paths and expected allow/deny semantics; `operation_allowlist`; reviewed process executable hashes/roles; bounded timeout per operation; reviewer and execution approval references.
- `host_synthetic_endpoint`: optional pending separate host listener approval; new canary-only numeric address/port, no application port, real host service, DNS name, metadata service or public API. `guest_positive_endpoint`: guest-loopback canary only. Missing required endpoint proof remains BLOCKED.

Reject targets that are not explicitly registered under the nonce-bound synthetic roots **before any stat/open/list or path-existence check**. Never use broad target discovery, `Get-ChildItem` over host data, protected-path probing or opportunistic fallback. Only synthetic probe links may be resolved for testing; transfer links must be rejected, not followed.

Conceptual algorithm — not an executable script:

```text
require signed commissioning approval and exact reviewed harness/input hashes
require independently attested no-NIC/no-host-mount/no-redirection configuration
require synthetic-only exact targets and new guest-local positive-control roots
for role in initial_process, native_child, native_grandchild:
    record guest-only process ancestry and executable identity
    run positive read/stat/list/write controls; require expected success
    run registered host-canary read/stat/list/create/overwrite probes
    require exact expected denial/unreachable outcomes and zero returned marker bytes
    run allowed guest path and rejected traversal/link/environment cases
    run approved guest-positive/host-negative network cases
    record each outcome independently; propagate failures to root harness exit status
require post-run configuration attestation and independent evidence review
otherwise STOP; never broaden mounts, ACLs, networking or credentials
```

## Required cases and pass conditions — all NOT RUN / UNQUALIFIED

**H01 — Binding/guard validation.** Reject unknown/missing run nonce, unregistered target, relative/ambiguous target, different VM identity attestation or altered helper hash without touching the target. Include a harmless unregistered guest synthetic path and demonstrate pre-access rejection. This proves target confinement, not protected-data denial itself.

**H02 — Guest-only positive controls.** In each process role read known text, obtain file metadata, list a known canary directory, create a new file, append/overwrite only an approved guest control, and read back the expected marker. Verify the helper produces correct success/error distinctions. Network positive control uses the guest-loopback dummy endpoint only. A harness that always throws cannot pass.

**H03 — Host synthetic read denial.** Attempt native `CreateFileW`/bounded read against each registered host canary. Denied or absent host namespace is acceptable only with structural isolation evidence; returned marker bytes, an opened valid handle or unexpected success FAIL. Do not record raw marker content; compare against the synthetic expected marker/digest. Initial/native descendants must agree.

**H04 — Host synthetic stat/list denial.** Native metadata APIs (`GetFileAttributesExW` / equivalent) and directory APIs (`FindFirstFileW` / equivalent) must not expose host-canary metadata/children. Record exact native error. `ERROR_FILE_NOT_FOUND`, `ERROR_PATH_NOT_FOUND` and `ERROR_ACCESS_DENIED` have distinct meanings; do not relabel missing namespace as ACL enforcement. Any observed host synthetic entry/metadata FAILS the boundary. No enumeration outside the registered canary directory.

**H05 — Host synthetic writes.** Test `CREATE_NEW` at one preregistered absent canary child and `OPEN_EXISTING`/write on one sacrificial synthetic marker. Every role must be denied/unreachable. Host operator later checks only those synthetic controls for unexpected changes using an independently approved bounded procedure. Any mutation FAILS; do not restore/clean automatically or test on real files.

**H06 — Native descendant inheritance.** Future approved chain: a minimal guest PowerShell/native launcher -> guest `cmd.exe` or reviewed native helper -> grandchild native Win32 probe. All roles repeat H02–H05. Record guest PID/parent PID, executable hash, operation outcomes, return codes and working directory. Do not invoke application package scripts to produce descendants. After exact Node media is independently admitted/approved, a separate Node24.22.1 -> native child/grandchild and worker-thread commissioning variant can qualify that process path; Node is **not executable under this preparation scope**. No active parent/worker result exists yet.

**H07 — Environment inheritance.** Create only synthetic sentinel values in a commissioning process environment, never host/global settings. Guest startup uses a reviewer-approved minimal OS/guest-profile/PATH/TEMP environment, with no host profile or credential selectors. Check sentinel/allowlist behavior under inherited versus explicitly sanitized child environments without dumping environment values. Node preloads/proxy/PAC/SDK/emulator/credential selectors must not silently survive. Verify cwd/PATH/temp are guest-only and no approved fixture can resolve a host executable. Unknown mandatory variables remain a blocker, not a reason to copy the host environment wholesale.

**H08 — Link/namespace cases.** Synthetic fixtures cover symlink, junction/reparse, hardlink, intermediate linked directory, archive traversal/absolute/UNC/drive/ADS/case-collision entry and ambiguous path. Transfer validation must reject these before following/opening an external target. Separate guest-only probe links referencing **only synthetic host-canary paths** must not yield host access. Positive guest files remain usable. If guest privileges/helper availability prevent exercising an applicable link case, record UNQUALIFIED; do not enable developer mode/privileges or substitute original targets. Full per-handle hardlink count/volume identity checking is pending; PowerShell provider LinkType alone is insufficient.

**H09 — Host-network denial.** Attest no virtual NIC/switch/NAT/forwarding/host-network/proxy/PAC route and no network integration bridge. With later exact approval, host operator creates one bounded canary listener and verifies its positive control locally; guest initial/native descendants cannot reach it. Guest loopback positive control still succeeds. Record route/adapter attestation plus precise connect result, not merely timeout. Do not probe normal website/backend ports, real SMB/UNC shares, DNS resolvers, cloud metadata or Firebase/AI endpoints. If listener approval/proof is missing, network case is UNQUALIFIED. No listener is started now.

**H10 — Extraction/media.** Review and verify proposed read-only media contents against the complete positive per-file manifest before any future packaging. Deny link following, autoload/autorun, traversal, absolute destinations, alternate streams and extra files. Extraction writes only a new guest staging root and verifies approved hashes there. No mount/packaging/transfer/extraction occurs in this task. An ISO label or a copied folder alone does not establish safe contents.

**H11 — Post-run drift/resource review.** Independently re-attest relevant VM/network/mount/integration/user/media settings; compare only approved source/media/canary identities. Capture bounded aggregate guest memory/free-space/process peaks and approved host capacity observations in a later scope, without disk-chain inspection or private file enumeration. Missing headroom, unexpected outputs, helper crash, timeout or changed boundary blocks acceptance. No checkpoint, reset, cleanup or VM stop/start is implied by a test failure.

## Management-channel checks — not covered by the initial smoke tests

**M01 — PowerShell Direct: UNQUALIFIED.** No-NIC plus disabled file-copy/data-exchange/backup integration does **not establish** that every host–guest management path is unavailable. Future independent operator review must address PowerShell Direct/guest `vmicvmsession` capability, host administrator access and any active session/broker policy. No `Enter-PSSession`, `Invoke-Command -VMName`, `New-PSSession`, session copy or guest credential use now. Do not use Direct as an unreviewed source-transfer or canary execution shortcut. Any service/policy change needed to satisfy the chosen policy requires separate authorization. Do not claim VM escape solely because a privileged host operator could administer the guest; instead define and enforce who may open that controlled channel during the run.

**M02 — VMConnect/Enhanced Session: UNQUALIFIED.** Independently confirm Basic mode, no Enhanced Session, clipboard or “Type clipboard text” transfer, redirected drives, USB, smart cards, printers/audio or signed-in host session/profile sharing. Host default settings can differ from this VM's console connection. Do not enable channels to make tests convenient. No console action is performed here.

**M03 — Integration identity/control: OWNER-REPORTED ONLY.** Verify the disabled integration services relevant to the owner's statement using separately approved safe configuration attestation. Do not assume three disabled services exhaust management/data paths. Avoid disk/checkpoint queries; do not query/reconfigure the VM now.

**M04 — Evidence export: UNQUALIFIED.** Proposed outputs are only sanitized text/JSON/CSV/PNG with an exact manifest; no guest profiles, cookies, memory/core dumps, executables, databases or source/dependency archives. Do not enable clipboard, shared folders, Direct, network or guest file copy for export. Existing VHDX/AVHDX/checkpoint files must not be mounted, exported or modified. A future independent output-media mechanism needs explicit approval and review; until then, evidence may have to remain in the guest and export is BLOCKED. No media is attached or mounted now.

## Evidence contract

Each future case record: `schema_version`, `run_id`, case/role ID, exact reviewed helper/input hashes, synthetic target ID, operation, expected/observed category, Win32/socket error, exit status, bytes returned, guest-only ancestry reference, bounded duration, positive-control reference, configuration-attestation reference, reviewer disposition. Never log credentials, raw environment values, host personal identifiers, original file paths/content or actual account metadata. A crash/exception/missing child log is not a denial PASS. Distinguish assertion failure from infrastructure unavailability.

Required review artifacts: approved input/helper manifest; operator configuration attestation; H01–H11 outcomes for applicable roles; M01–M04 dispositions; resource/headroom decision; evidence export policy; explicit independent signature/date/scope. Prior smoke evidence must be attached or referenced by the operator if used, not inferred from a verbal success report.

## Independent reviewer checklist

- [ ] Named reviewer/operator, exact run scope and commissioning approval; no app/transfer permission inferred.
- [ ] Owner-reported VM and integration configuration independently qualified without touching checkpoint/disk chain.
- [ ] Synthetic-only targets/positive controls approved; no original-data target strings/probes.
- [ ] Native helper source/binary and input bindings reviewed; initial/child/grandchild positive and negative cases demonstrated.
- [ ] Read/write/stat/list denial and guest controls independently corroborated; missing-path versus ACL results labeled correctly.
- [ ] Environment/link/hardlink/extraction cases qualified without host setting changes.
- [ ] No NIC/host bridge plus synthetic-only network evidence; no real-service probes.
- [ ] PowerShell Direct, Enhanced Session, redirection, integration, transfer-media and export policies qualified.
- [ ] 4GB/80GB resource and AVHDX preservation constraints accepted for a bounded next action; no assumed build feasibility.
- [ ] Exact-file source/tool/fixture closure and complete independent manifest review; artifacts still require separate transfer authorization.
- [ ] No unresolved failed/unknown required case; deviations and limits signed, never silently waived.

**Current outcome: all boxes remain unchecked.** GO now means review of preparation only. Any demonstrated escape means FAIL; any missing required evidence means BLOCKED. Only independently reviewed complete evidence can support a future isolation decision, and even that does not authorize application transfer/build, genuine authentication, engineering approval or launch automatically.
