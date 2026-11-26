# Gate 2X — Safe full-application verification

24 October 2026. **BLOCKED at the OS/process-tree isolation gate.** No application build, TypeScript check, test runner, browser, application service or native application child was launched. No synthetic-canary success, production-build pass, browser result or screenshot is claimed.

The requested [master results](../master-completion/RESULTS.md) and [remaining blockers](../master-completion/REMAINING-LAUNCH-BLOCKERS.md) were read first. This gate does not reuse the earlier cooperative JavaScript/Python guards as OS isolation. No engineering, solver, authentication or application implementation changed.

## A. Safe source review and execution requirements

Review used explicitly named source/configuration files, not a recursive repository/data inventory:

- `frontend/package.json`: normal `npm run build` invokes `prebuild`, then `next build`; the existing standard build system remains unchanged.
- `frontend/scripts/sync-asset-catalogue.js`: prebuild reads the static `backend/app/core/asset-types.json` source catalogue and may update the generated frontend catalogue. An isolated copy must retain this relative source layout without exposing the backend data directory.
- `frontend/scripts/copy-cesium.js`: reads installed Cesium assets and may copy them to `public/cesium`. Only guest/disposable outputs can be writable. Required package binaries, native compiler/worker processes, temporary files and browser profiles must stay inside the same enforceable boundary.
- `frontend/next.config.ts`: existing default output is `.next`; other local/fresh outputs are selected by existing flags. Local-review rewrites can target loopback8001. The isolated application must never reach the running host backend. No flag/configuration was changed.
- `frontend/tsconfig.json` and `next-env.d.ts`: unrestricted checking includes tests/e2e and generated Next declarations. Historical relative JSON fixture imports must be replaced by demonstrably synthetic equivalents in a guest-only workspace, without excluding test files or accessing historical engineering evidence. Existing generated declarations cannot be represented as fresh generation.
- `frontend/playwright.config.ts`: default baseURL is localhost3001, default webServer command is `npm run dev`, existing-server reuse is allowed outside CI and an auth flag defaults false. Running this configuration against the host could reuse the normal website or introduce unintended development behavior. It was not run. Production verification requires a guest-only production server, no host service reuse, explicit synthetic routing and unchanged auth boundaries.
- `frontend/vitest.config.ts`: tests can use workers/native transforms. A preload hook does not constrain their full native filesystem/process tree. Normal launchers were read as source only and never executed.

Build/browser requirements therefore include safe source/dependency transfer with no whole-repository mount, a sanitized environment, guest-only caches/TEMP/browser profile, denied host credentials/data/service access, controlled networking, child-inherited restrictions, and a proven canary test before any application execution. No `.env` or credential file was read. No original CAD/result/database fixture was inspected or copied.

## B. OS capability observations

The two read-only command groups are recorded in [READONLY-PREFLIGHT.ps1](READONLY-PREFLIGHT.ps1); they were executed inline through the existing PowerShell tool, not by launching that saved script. [preflight-observations.json](preflight-observations.json) records the returned observations. No discovered executable was invoked.

- PowerShell7.6.5/Core,64-bit OS/process. Current token is not Administrator and is not a member of Hyper-V Administrators.
- `Get-Command docker` / `podman`: not found on PATH. This does not prove absence from every disk location; no broad installation/data search was attempted.
- `Get-Command WindowsSandbox`: not found; `Test-Path C:\Windows\System32\WindowsSandbox.exe`: false.
- `wsl.exe` exists, but current-user Lxss registry inspection found **zero registered distributions**. No WSL process, distribution filesystem, setup/install or drive mount was started. This is HKCU evidence, not an all-user inventory or proof that WSL itself is a safe boundary.
- `Get-VM` is available, but its read-only inventory failed with `Microsoft.HyperV.PowerShell.VirtualizationException`, category `NotSpecified`, error ID `Unspecified,Microsoft.HyperV.PowerShell.Commands.GetVM`. The exact cause is **not established**; lack of role membership is separately observed, not asserted as exclusive cause. No VM was started, created or modified.
- Existing vmcompute/vmms/WslService/hns services report Running. Docker service and LxssManager were not found. Existing service status does not establish an accessible isolated execution environment. No service was started, stopped or restarted.

**Conclusion:** no accessible, qualified container/VM or reviewed restrictive process launcher was established with the inspected mechanisms. This is not a claim that Windows isolation is impossible in general. A new custom AppContainer/restricted-token launcher was not invented or treated as qualified without review/proof. No account, role, system feature, firewall, filesystem ACL or host runtime setting was changed.

## C. Isolation proof and stop decision

**NOT PROVEN / BLOCKED.** No candidate boundary was available to validate with synthetic canaries, so no canary child or application process was launched. No canary denied-access assertion is fabricated. No original protected filename was used as a probe, including via `Test-Path`, stat, hash or connection.

The owner explicitly requires stopping if robust isolation cannot be established. Consequently no source/dependency copy, synthetic application workspace, native worker exemption, host-backed shared project mount or broader data-read allowance was introduced to force progress. Only this documentation/evidence directory was created.

## D–G. Execution outcomes

- **Unrestricted application TypeScript:** NOT RUN — blocked before execution. Prior scoped checking is historical evidence only.
- **Normal production build:** NOT RUN — no npm/Node/Next/native child launched. No Webpack substitution, config change, ignored type errors or package operation.
- **Production server and desktop/mobile browser checks:** NOT RUN — no homepage/login/workspace/map/3D/result/error visit, host-loopback request, browser profile, download or screenshot. The already-running normal website and fresh preview were not restarted or used as fixtures.
- **Regression tests:** NOT RUN — no reinterpretation of earlier57/78 passes as current Gate2X results. No solver, inference, real Firebase, metadata, cloud or accounting operation.
- **Regressions/fixes:** no application regression established and no application fix made. The blocker is unavailable/unproven execution isolation, not evidence of an application build defect.

## H. Source/launcher preservation

[preservation-comparison.json](preservation-comparison.json) compares12 explicitly allowlisted non-data source/launcher files with `master-completion/preservation-after.json`: **12 unchanged;0 changed;0 skipped**. Scope: three normal/fresh launchers; frontend package/lock/config; beam provenance and schema readiness; managed Firebase, Firebase adapter, infrastructure and startup-security source.

Comparison used the following inline PowerShell sequence (the expanded12-path allowlist is retained in the JSON):

1. Read the prior non-data manifest with `Get-Content -LiteralPath ... -Raw | ConvertFrom-Json`.
2. For each explicitly selected source/launcher path, validate its baseline SHA-256 entry; inspect only its directory ancestors/source file with `Get-Item -LiteralPath ... -Force`; skip reparse points or size mismatches before reading file contents.
3. `Get-FileHash -LiteralPath <validated-source-path> -Algorithm SHA256`; compare with the prior hash and record the result using `ConvertTo-Json | Set-Content` in this gate directory.

No manifest-driven unfiltered recursive hash walk was used. No original database, CAD, private engineering result, environment secret, credential, fresh-store record or accounting file was accessed, statted, copied, connected to or hashed. This is **source preservation**, not a new original-data content/integrity proof. The Gate2R-I exception remains unresolved; no original database investigation or restore was attempted.

## Files created / modified

Only new Gate2X evidence files:

- `docs/release-phase-c/gate-2x/RESULTS.md`
- `docs/release-phase-c/gate-2x/READONLY-PREFLIGHT.ps1`
- `docs/release-phase-c/gate-2x/preflight-observations.json`
- `docs/release-phase-c/gate-2x/preservation-comparison.json`

No application source, dependency, production build configuration, normal/fresh launcher or original data changed through this task’s actions.

## Smallest prerequisite for future verification

An operator must provide an accessible, reviewed isolated VM/container or qualified process sandbox, with no host data/credential mounts or inherited secrets and no route to running development services. Installation/feature activation, account/role changes or VM provisioning were not performed or assumed approved. A working WSL/VM command alone would still not qualify its configuration.

Before application execution, use newly created synthetic canaries only to demonstrate denied host/private reads, writes and metadata access from both the initial test process and representative native descendants, while guest-only synthetic fixtures remain usable. Validate mount/junction/symlink handling, environment inheritance and network/service denial. Capture exact results and stop on any escape. Original paths must never be probed. Then run unchanged full TypeScript/production-build commands and guest-only production browser/regression checks; retain failures instead of weakening isolation or declaring fixtures to be real authentication/backend acceptance.

**Gate2X local full-application verification: BLOCKED.** No engineering compliance, real authentication, protected staging or public launch readiness follows. Stopped at the requested isolation boundary; no next phase started.
