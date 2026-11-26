# UNAPPROVED proposal — source/static review only

Review date: 2026-10-26. No compilation, helper execution, commissioning, network operations or VM operations performed. No transfer or independent security acceptance granted.

## Original evidence
Only the original canary.cpp and source-manifest.json were read for this review. The source is 24,512 bytes and matches its recorded SHA-256:
3db388ca7b3d3788a420570e1b41c50a6c3606bd2563c5e8fe5dbffaa1d7c32c

Original source-manifest.json SHA-256:
9700801765f0aba180b92749cc7c33ab505063ffb38e38d6ca1a3a18559e50b5

The other 11 entries remain recorded evidence; their files were not reopened or rehashed. Original source and manifest are unchanged. The separate proposal manifest does not replace any existing admission.

## Corrections
1. Confirmed: environment(false) formerly checked the expected constant map, so it could not detect actual hostile environment variables. Both modes now acquire GetEnvironmentStringsW. False mode examines actual normalized names for NODE_OPTIONS, HTTP_PROXY and GOOGLE_APPLICATION_CREDENTIALS, including empty values. Full mode retains the existing exact allowlist/value/count policy. Allocation failure or malformed entries returns false, and the environment block is freed on normal failure paths.
2. Confirmed: ascii() formerly narrowed wchar_t without checking representability. It now checks every code unit is <= 0x7f before explicit char conversion. Non-ASCII fails through the existing require/abort boundary. require is declared before ascii. No code-page or locale conversion is introduced.

The false mode is only the three-name deny check, not a replacement for full mode. Existing startup environment() and H07 environment() && environment(false) calls remain intact. Full mode continues rejecting any other unexpected variables. No environment values are logged.

## Complete ascii argument audit
There are 16 call sites, all listed with proposed line numbers in static-review.json:
- nonce: proposed lines 60, 178, 214, 264. Entry checks enforce exactly 32 lowercase hexadecimal characters before operational calls. The catch path replaces invalid nonce with a fixed 32-zero ASCII value before emit.
- role: line 61. Entry checks permit only initial/child/grandchild; catch sanitizes invalid values before emit.
- probe id: lines 185, 190, 195, 196, 205, 210, 213, 225. probe first requires membership in registry and an exact registered path. Registry keys are fixed ASCII literals combined only with fixed role literals.
- links id: lines 231, 232, 235. The loop contains only link-file, link-parent and hardlink ASCII literals.

No ascii caller receives an arbitrary path, environment string or TSV value. Current output tokens contain no quote, backslash or control character. The new conversion guard enforces ASCII only; it is intentionally NOT a general JSON encoder. Future call sites still need token/JSON escaping review.

## Boundary preservation and limitations
The diff changes only ascii/require placement and environment implementation. Registered targets, file access flags, reparse/hardlink gates, nonce/hash/ancestry checks, network address/port restrictions, job limits, child creation, output schema and abort classification remain unchanged.

Source review is not proof of runtime containment. Existing limitations are not resolved here:
- Full environment mode uses entry count rather than uniqueness; malformed duplicate-key environment blocks need separately reviewed hardening/tests if that case is required.
- GetEnvironmentStringsW snapshots used by full and false checks are separate; no assumption is made that concurrent environment mutation is prevented.
- Native metadata/parent ABI, link-race controls, network/timeout behavior, resource supervision and H01–H11 independent acceptance remain unqualified.
- Standard allocation failures inside environment processing retain existing exception/abort behavior; this patch does not refactor resource management.
- ASCII 0x00..0x7f is representable, but the runtime callers' stronger token restrictions are necessary for safe evidence output.

## Static verification and future tests
Original manifest binding, no-reparse input ancestry checks, all 16 conversion call sites, two-hunk diff reconstruction, exact proposed-source derivation and original fingerprint preservation were checked using file operations only. No C++ compilation, runtime tests or synthetic probes were performed.

Required future isolated tests:
- Each forbidden variable absent/present, case variations, empty values; absent full-mode keys and unexpected keys.
- Environment API failure, malformed/duplicate entries, initial/inherited/rebuilt descendant environments.
- ASCII 0x7f acceptance, 0x80/surrogate rejection and unchanged nonce/role/registered-ID JSON output.
- Existing fail-closed abort and boundary regressions under independently approved commissioning.

## Build instructions — future approval required; NOT executed
First qualify the host compiler process-tree containment and exact MSVC 14.51.36231 x64 / Windows SDK 10.0.26100.0 inputs. Merely opening a developer prompt does not establish containment. Use an approved disposable output directory and explicit admitted compiler/tool paths. Review any compiler diagnostics without weakening /WX.

Example from a separately approved, sanitized x64 compiler environment (replace the output placeholder with the approved directory; do not execute as part of this review):

cl.exe /nologo /std:c++17 /W4 /WX /O2 /MT /EHsc /Fo"<approved-output>\canary.obj" /Fd"<approved-output>\canary.pdb" /Fe"<approved-output>\canary.exe" "D:\layout project\docs\release-phase-c\isolation-harness\review-proposal-20261026\canary.cpp" /link bcrypt.lib ws2_32.lib psapi.lib /DYNAMICBASE /NXCOMPAT /HIGHENTROPYVA /INCREMENTAL:NO

Only the proposed canary.cpp is an application translation unit. SDK headers/libraries, compiler/linker/runtime binaries and their provenance must be separately admitted. Capture exact command, exit code, complete diagnostics and tool identities.

After a successful separately authorized build, use admitted read-only PE inspection tools (for example dumpbin /headers and /dependents) and SHA-256 hashing on the output. Verify x64 machine 8664, mitigation flags and actual imports; /MT does not imply zero Windows DLL dependencies. Do not run the executable.

A changed binary requires renewed source/binary approval and updates to separately approved commissioning inputs. Do not edit the original recorded manifest or use its old binary/source identity for this proposal.

Status: UNAPPROVED. Compilation, execution, VM commissioning and independent review remain BLOCKED pending their respective approvals and qualified boundaries.
