# Trial 04B R2 cache-closure parser repair — review only

**Verdict: BLOCKED for admission and complete evidence replay.** The parser defect is fixed in this separately versioned candidate. The complete captured 77-package simulation log and its exit-code file are not present in the local project or approved Downloads location, so the actual 77-line replay has not been performed. The 30 October 2026 14:00–16:00 IST schedule is expired; this candidate does not extend it or authorize a new trial.

## Root cause and minimal code change

The previous `re.fullmatch` required each `Inst` line to end at `)`. APT emitted an exact trailing space and empty list, ` []`, after the closing parenthesis for `libheif-plugin-aomdec`. The validator therefore rejected that one line despite an exit-zero simulation and the user-reported summary of 0 upgraded, 77 newly installed, 0 removed and 1 not upgraded.

```diff
- match = re.fullmatch(r'Inst ([a-z0-9+.-]+)(?::amd64)? \(([^ ]+) .+\)', line)
+ match = re.fullmatch(r'Inst ([a-z0-9+.-]+)(?::amd64)? \(([^ ]+) .+\)(?: \[\])?', line)
```

Only the exact optional trailing ` []` is admitted. The original form remains valid. The same baseline and summary checks still reject upgrades, removals, warnings, duplicate packages, existing or residual package operations, and malformed suffixes. The signed-index, exact cache hash/size/identity, six-root pin and chrony controls are unchanged.

The baseline validator SHA-256 is `c5f9e3b5e4b9fbe823f2bfbba45926fa88cd3743591d540af912c593ef664d9a`; patched validator SHA-256 is `134a7b580f69d3ef05a81195939fd89840e325d151bd572fb2c253e3e76d613b`. The new focused test file SHA-256 is `63d28494ef8b418ed8c6b7bb22ebc8dba257794f95bf076ae00d8cf6c6658126`.

## Offline checks

| Suite | Normal | Python optimized | Failures | Errors | Skips |
|---|---:|---:|---:|---:|---:|
| Entire candidate suite, including 11 new focused tests | 74 | 74 | 0 | 0 | 0 |

**148/148 executions passed.** The focused tests use the exact supplied `libheif-plugin-aomdec` line, the original unannotated form, and negative cases for altered annotation spacing/content, genuine upgrade syntax, installed/residual packages, removal, warning/root fallback, duplicates, chrony/timesyncd, malformed `Inst` lines, and missing/inconsistent summaries. `TEST-cache-closure-normal.log`, `TEST-cache-closure-optimized.log` and `CACHE-CLOSURE-TEST-RESULTS.json` preserve the transcripts and counts. Historical test results in the inherited packet were not represented as new runs.

The local `apt-inputs.json` contains 169 pinned cache archive records, including `libheif-plugin-aomdec_1.17.6-1ubuntu4.9_amd64.deb` with archived DEB SHA-256 `d5494f16d0e51b897a653a1f91e6bbdce4917476d7be40867cb214462cbd4fb2`. That inventory is not a substitute for the missing captured 77-operation log or native on-disk cache verification.

## Evidence still required

Provide the complete, unmodified Trial 04B R2 APT simulation log plus its exit-code evidence and package baseline inventory. Pin each file by SHA-256, count and parse all 77 `Inst` operations, compare them against the unchanged baseline and pinned cache records, and retain the replay transcript. The one line and summary supplied in the request cannot establish the other 76 selections. The live Linux package cache, signed APT metadata, installed package state, chrony and native ACL/security behavior remain subject to separately approved Ubuntu qualification.

The schedule SHA-256 remains `5b84e29723b47d7bb6f8540bf0decc83c3d337d2a287ff95bed5a07b33ca139f`; no deadline is extended. New owner admission, a separately pinned future schedule, current cloud/IAP/firewall/quota/identity checks, and verified gross cost within ₹500 are required before any future execution. No cloud resource, package, service, production data or billing setting was changed.
