# Trial 04B R2 cache-closure parser repair — review only

**Verdict: offline replay PASS; execution NO-GO.** The parser defect is fixed in this separately versioned candidate, and the complete captured 77-package simulation has now been replayed. This is a read-only post-trial check. The 30 October 2026 14:00–16:00 IST schedule is expired; this candidate does not extend it or authorize a new trial.

## Root cause and minimal code change

The previous `re.fullmatch` required each `Inst` line to end at `)`. APT emitted an exact trailing space and empty list, ` []`, after the closing parenthesis for `libheif-plugin-aomdec`. The validator therefore rejected that one line despite an exit-zero simulation and a captured summary of 0 upgraded, 77 newly installed, 0 removed and 1 not upgraded. The original regex fails on exactly one of the 77 captured `Inst` lines.

```diff
- match = re.fullmatch(r'Inst ([a-z0-9+.-]+)(?::amd64)? \(([^ ]+) .+\)', line)
+ match = re.fullmatch(r'Inst ([a-z0-9+.-]+)(?::amd64)? \(([^ ]+) .+\)(?: \[\])?', line)
```

Only the exact optional trailing ` []` is admitted. The original form remains valid. The same baseline and summary checks still reject upgrades, removals, warnings, duplicate packages, existing or residual package operations, and malformed suffixes. The signed-index, exact cache hash/size/identity, six-root pin and chrony controls are unchanged.

The baseline validator SHA-256 is `c5f9e3b5e4b9fbe823f2bfbba45926fa88cd3743591d540af912c593ef664d9a`; patched validator SHA-256 is `134a7b580f69d3ef05a81195939fd89840e325d151bd572fb2c253e3e76d613b`. The new focused test file SHA-256 is `63d28494ef8b418ed8c6b7bb22ebc8dba257794f95bf076ae00d8cf6c6658126`.

## Offline checks

| Suite | Normal | Python optimized | Failures | Errors | Skips |
|---|---:|---:|---:|---:|---:|
| Entire candidate suite, including 11 focused tests and 2 captured-replay tests | 76 | 76 | 0 | 0 | 0 |

**152/152 executions passed.** The focused tests use the exact supplied `libheif-plugin-aomdec` line, the original unannotated form, and negative cases for altered annotation spacing/content, genuine upgrade syntax, installed/residual packages, removal, warning/root fallback, duplicates, chrony/timesyncd, malformed `Inst` lines, and missing/inconsistent summaries. The new `test_captured_r2_simulation.py` replays the pinned evidence archive in both modes. `TEST-cache-closure-v2-normal.log`, `TEST-cache-closure-v2-optimized.log` and `CACHE-CLOSURE-V2-TEST-RESULTS.json` preserve the current transcripts and counts. Historical test results in the inherited packet were not represented as new runs.

The user-provided `struvocivil-04b-r2-1400-evidence.tgz` is preserved byte-for-byte as `CAPTURED-R2-EVIDENCE.tgz`, SHA-256 `4352d4549595c3867393b77786b948819b183dd4dc8e554fc3ee708b328b5c02`. It contains 100 unique safe regular files/directories with no links or traversal paths. `simulation.log` SHA-256 is `360fade8740eb61d2a2380a4627431e6abeb3f3f450de5d365d5ec668bad5f1e`; `packages.before.tsv` SHA-256 is `d1a59cf8aa3540d4118df2eef343239563e44970c3c048e14b581403d3f86c1e`. Both `simulation.exit` and `apt-update.exit` contain `0`. The captured APT update log passes the existing warning/root-fallback gate.

The repaired parser accepts all 77 captured `Inst` lines, with exactly one ` []` annotation, against 595 baseline package rows. It rejects no captured line and satisfies all six exact root pins. All 77 selected name/version pairs have exactly one record in the SHA-pinned `apt-inputs.json` cache inventory; `%3a` in archive filenames is decoded only for this static name comparison. `CAPTURED-R2-REPLAY.json` records the checks. The inventory has 169 cache archive records, including the `libheif-plugin-aomdec` DEB pin `d5494f16d0e51b897a653a1f91e6bbdce4917476d7be40867cb214462cbd4fb2`.

## Remaining limits and admission blockers

The original `cache-closure.json` in the captured archive is empty: the native validator stopped before producing a success record. This offline replay does **not** prove actual on-VM DEB byte hashes, sizes or `dpkg-deb` identities, nor does it rerun signed metadata verification or Ubuntu package/service checks. The archive arrived without a separately authenticated source digest; the SHA-256 above pins the supplied bytes for this review, not their cloud origin. Those runtime controls still require separately approved native qualification or independently authenticated historical evidence.

The schedule SHA-256 remains `5b84e29723b47d7bb6f8540bf0decc83c3d337d2a287ff95bed5a07b33ca139f`; no deadline is extended. New owner admission, a separately pinned future schedule, current cloud/IAP/firewall/quota/identity checks, and verified gross cost within ₹500 are required before any future execution. No cloud resource, package, service, production data or billing setting was changed.
