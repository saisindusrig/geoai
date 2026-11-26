# V2 native isolation-helper build record

Recorded: 26 October 2026. Build time and precise guest identity were not supplied.

**PROVISIONAL BUILD COMPLETE; RUNTIME UNTESTED; FORMAL ISOLATION QUALIFICATION BLOCKED.**

## Evidence origin and authority

This is an append-only-style documentary record of owner-supplied guest-console output. Codex did not inspect the guest, logs, object, executable, build-evidence.csv, compiler installation or PE inspection output. Evidence is not independently inspected, authenticated, signed or independently signed off. The PASS labels below are guest-reported observations, not fresh test results or isolation acceptance.

This report is created without overwriting existing records. No read-only ACL, cryptographic signature or tamper-proof storage is established; the file is not technically immutable. Earlier UNAPPROVED source/proposal records remain unchanged. This later provisional build observation neither rewrites their historical status nor approves execution.

## User-reported source and build evidence

| Item | Owner-supplied guest observation |
| --- | --- |
| Corrected source SHA-256 | 0C1581EFA119E9D1D7E7848CF514E07269E5D5D656D06D51C00A35970A520C72 |
| Guest source verification | PASS |
| Compiler | MSVC x64, Visual Studio 2026 |
| Reported compilation flags | /std:c++17 /EHsc /W4 /WX |
| compile.log | canary.cpp; no diagnostic errors or warnings |
| link.log | Empty; executable present; subsequent PE inspections succeeded |
| canary.exe size | 380416 bytes |
| canary.exe SHA-256 | 859737343ABC4ED60E906F0ABB4F7F56202018EEF20D59FC8E7A01BC261AF56B |
| canary.obj SHA-256 | 35715973ABF2BC3417654EA6B7247F771C41027E32C5E6CD842142EB9EAF8107 |
| PE architecture/flags | x64; Dynamic Base; NX compatible; High Entropy VA |
| Reported dependencies | WS2_32.dll; bcrypt.dll; KERNEL32.dll |
| V2 BUILD ARTIFACTS VERIFIED | PASS — guest-reported |
| V2 BUILD EVIDENCE | PASS — guest-reported |
| build-evidence.csv | Reported created inside VM; contents/path not independently inspected |
| Executable execution | Owner reports executable was NOT executed |

The exact complete command lines, compiler/SDK binary identities, exit codes, build timestamp, link flags and raw evidence are not supplied. The flags above must not be expanded into an invented complete command. An empty link.log alone is not proof of linker success; the owner also reports executable presence and successful PE inspections. No reproducibility, signature, runtime dependency loading or containment conclusion follows from this record.

## Existing local source evidence

The prior static review documents the actual-environment check correction and checked ASCII conversion, all 16 conversion call sites, two-hunk diff reconstruction and preserved source/manifest identities. The owner-reported corrected-source digest matches the previously recorded proposal digest. This identity agreement does not independently bind the guest executable to that source or qualify the guest build process.

See REVIEW.md, proposal.diff, static-review.json and proposal-manifest.json in this directory. They remain UNAPPROVED historical review artifacts, not a binary admission.

## Unchanged gates and remaining acceptance

1. Independent reviewer must examine the admitted source/toolchain provenance, exact build commands and raw build/PE/hash evidence before binary admission.
2. Separately approved commissioning must establish management-channel, filesystem, native child/grandchild, environment, network, link/race and resource controls using synthetic targets only.
3. Source-level limitations from REVIEW.md remain, including duplicate environment-entry handling and separate environment snapshots.
4. Helper execution, commissioning, transfer, application integration and GPU acceptance are not authorized by recording a build.
5. Real authentication, engineering sign-off, protected staging and public launch remain BLOCKED.

## Preservation and activity scope

Only this report and NEXT-ENGINEERING-PRIORITIES.md were created for this task. Original canary.cpp, source-manifest.json, proposed canary.cpp and proposal-manifest.json fingerprints were checked before/after the documentation write; none was modified. No existing historical hash was replaced. Protected data was not read, enumerated or fingerprinted.

No tests, compiler, executable, commissioning script, probe, service, network request or VM operation was run. No ISO/VHDX, authentication, application source or production system was touched.
