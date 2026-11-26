# Batch 1 frontend admission correction v2 — local results

**Scope:** review-only local candidate, 1 November 2026 IST. No download,
dependency installation, cloud action, protected service, production website,
engineering calculation or Ubuntu qualification was performed.

## Candidate and exact source set

`frontend-source-v2.tar.gz` SHA-256
`18f2d4df0b0cd1442450e58e1ed4dfe338eecce0de07776ebd967c8d99dd4502`
contains 778 authenticated source members plus its manifest SHA-256
`e8c4aa24b47575c784358746f51de5dd2641be7dfec90e484bda885179c1b8eb`.
The v1 baseline is 776 members, archive SHA-256
`d12bcbcce6dec0ebdd57dd80088fea67271fdf8d2b07e9109569d8032c7962dd`.
Exactly two existing members change: `frontend/package.json` gains exact Node
and npm engines plus `packageManager`, and `frontend/scripts/copy-cesium.js`
becomes fail closed. Exactly two members are added: `frontend/.node-version`
and `frontend/.npmrc`. All other original members are byte identical; the
lock remains SHA-256
`e605d53157e892817a7d06837f33547a4202982ed5afd2b8c7b0373d07c98416`.
The CI proposal is a separate inactive `ci-frontend-v2.yml`, with both jobs
pinned to Node 24.12.0/npm 11.6.2. The active workflow was not changed.

Node's publisher archive lists npm 11.6.2 in Node 24.12.0 and SHA-256
`bdebee276e58d0ef5448f3d5ac12c67daa963dd5e0a9bb621a53d1cefbc852fd`
for Linux x64. That distribution is **not present locally** and its signed
checksum provenance has not been verified locally. Exact version constraints
pass for all **803 Linux amd64/glibc applicable** nonroot lock records. Of the
full 919, optional Windows 32-bit `@img/sharp-win32-ia32` requires Node
`^20.9.0` while nonoptional Firebase records require `>=24.12.0`: no single
Node version satisfies all 919 engine ranges literally. The requested target
is Linux amd64/glibc, where the conflicting record is inapplicable.

`BINARY-ACQUISITION.json` records the eight absent Linux binary packages with
exact lock version, registry URL and SHA-512 SRI. No byte was fetched. The
SRI-verified Playwright core 1.61.1 package identifies Chromium/headless-shell
revision 1228, browser version 149.0.7827.55, and their CDN URL paths. It
does **not** embed the ZIP SHA-256 digests; both browser ZIP hashes remain
pending independent acquisition. Of 33 Ubuntu 24.04 browser dependencies in
the Playwright metadata, six package names occur in the archived DEB set;
27 are absent there. The future target may already contain some, but this has
not been checked.

The Cesium candidate rejects missing source, stale destination, incomplete
copy and hash mismatch; it also rejects a wrong Cesium version or symlink.
The exact-copy acceptance and four requested negative cases passed in local
fixtures. The symlink fixture skipped on Windows because local symlink creation
was unavailable; the code path remains pending genuine Linux validation.

## Existing-key OpenPGP verification

`verify_archived_signatures_v2.py` rechecked the unchanged archived offline
tarball SHA-256 `b4893cd2b342baa0f59f38d7ca4cc3845d6324ef6bca022223468b12331c4937`
and used local `gpgv` with archived keyrings. **Five of five InRelease
signatures passed**: Ubuntu noble, noble-updates, noble-security (signer
`F6ECB3762474EDA9D21B7022871920D1991BC93C`), PGDG noble-pgdg (signer
`B97B0AFCAA1A47F044F244A07FCC7D46ACCC4CF8`), and Redis noble (signer
`54318FA4052D1E61A6B6F7BB5F4349D6BF53AA0C`). Per-release hashes,
keyring hashes, signer status and exits are in `SIGNATURE-VERIFICATION.json`.
Ubuntu and PGDG fingerprints match publisher documentation. Redis's official
install page names its key URL, but an independent primary published
fingerprint was not established. These archived signatures do not establish
current repository freshness, key rotation state, target APT trust, installed
status or no-upgrade closure. Those remain PENDING.

## Native-result binding

`native_invocation_gate_v2.py` is a review-only adapter. It pins the existing
probe, semantic gate and native audit hashes; rejects unadmitted unit identity;
captures probe stdout/stderr and exit directly; applies the v1 semantic gate
in memory; and writes a private invocation-bound receipt. It has no
caller-supplied PASS-file argument. Local tests reject forged input and bad
unit identity. `LAUNCHER-BINDING-REVIEW.md` states the future main-process
systemd integration order. The actual launcher has **not** adopted the
adapter; disposable Ubuntu systemd testing, timeout/interruption receipts,
evidence-parent ownership and directory durability remain required before
admission. A semantic native PASS still leaves signed packages and seven
suites pending.

## Tests and preservation

- Final Node test run: **12 executions, 11 pass, 0 fail, 1 skip** (Windows
  symlink fixture). It covers Cesium copy and lock/toolchain/binary pins.
- New Python admission tests: **6/6 normal, 6/6 optimized**, zero skips or
  failures. Optimized mode explicitly rejects the native adapter.
- Historical dependency-closure tests: **12/12 normal, 12/12 optimized**,
  zero skips or failures.
- Final total: **48 executions, 47 pass, 0 fail, 1 skip**. During development,
  a wrong 796 target-applicable count and optimized-mode test expectation
  caused initial failing runs; both test assertions were corrected and the
  final runs above passed. No production test suite or frontend build ran.
- Read-only preservation: **14/14 R4 v1, 19/19 R4 v2, 27/27 R4 v3,
  16/16 Batch 1 admission v1 and 6/6 dependency-closure v1 manifest rows**;
  five additional fixed hashes (R3 outer archive/index and native-candidate
  ZIP, two Batch 1 source archives) match. No historical artifact was edited.

## Decision

**NO-GO for Ubuntu or application execution. GO for owner review of this
local candidate.** Missing Node/binary/browser bytes, unpublished browser
ZIP pins, browser-library closure, Redis key provenance, target signed APT
freshness and package inventory, actual Linux build/browser results, and
launcher integration/systemd evidence are the principal blockers. See
`GO-NOGO.md` and `BUILD-ADMISSION.md`.
