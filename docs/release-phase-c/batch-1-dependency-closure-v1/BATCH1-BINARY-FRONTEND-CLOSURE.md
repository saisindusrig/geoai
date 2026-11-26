# StruvoCivil Batch 1 binary and frontend closure review

**1 November 2026 IST — local read-only review. NO-GO for genuine Ubuntu application qualification.** This review uses the unchanged [Batch 1 admission v1](../batch-1-application-admission-v1/README.md) and its ZIP SHA-256 `200073a52009b0fcaf9bac745dfa2c26675a3031ed424192f5e5b7a1f70980e4`. The detailed 97-wheel and 919-lock-record results are in [LOCAL-INVENTORY.json](LOCAL-INVENTORY.json). No installer, service, browser or application suite ran.

## Binary bytes independently checked

- **97/97 original Linux wheels present and valid**, zero missing or mismatched bytes, total **238,281,804 bytes**. Each file's size and SHA-256 matches `batch-1/wheel-results.json`; all 97 names/versions/hashes occur in `requirements.linux.lock` SHA-256 `288aa4e43e05779f20a59d53009dcf449b582c26f1c707d3ea54986778fd8dd1`. This is static byte closure, not Ubuntu loader/import acceptance.
- `C:\Users\ADMIN\Downloads\struvocivil-noble-amd64-offline.tar.gz` is present, **233,860,982 bytes**, SHA-256 `b4893cd2b342baa0f59f38d7ca4cc3845d6324ef6bca022223468b12331c4937`, matching the Batch 1 external-artifact record. All **325/325** internal `SHA256SUMS` rows pass. It contains **277 DEBs**; all 277 exact DEB hashes and sizes match records in **15/15** package indexes whose hashes/sizes match the corresponding archived InRelease SHA-256 sections. These checks independently establish a byte chain *conditional on the InRelease signatures and key trust*.
- Five archived InRelease files and historical `gpgv` “Good signature” logs are present for Ubuntu noble, noble-updates, noble-security, PGDG noble-pgdg and Redis noble. The signatures were **not independently revalidated this turn**: Git for Windows `gpgv` and `gpg` both failed in the sandbox with `NtCreateDirectoryObject` before returning signature status. Thus current cryptographic signature authentication is a **blocker**, despite consistent historical signature logs. Release dates are 25 Apr 2024 (immutable noble), 26 Oct 2026 (Redis), 27 Oct (PGDG/security) and 28 Oct (updates). Freshness and any expiry must be checked again at future admission; these dates are not a standing authorization.
- The separate approved five-DEB acquisition supplement has **30/30** `SHA256SUMS` entries matching current files, including `python3.12-venv` and `strace`; its recorded repository-verification status is PASS at the historical acquisition time. It does not prove target installed-state closure.

### Available service package pins in the offline archive

| Package | Exact archive version | SHA-256 |
|---|---|---|
| `postgresql-17` | `17.11-1.pgdg24.04+2` | `d5b58058a82a3f344f832aea2cc54badc4f6265c25c960752cb1f5df5d2180ee` |
| `postgresql-client-17` | `17.11-1.pgdg24.04+2` | `b3b071b67a814a382516d6f6241b529c52f909672457e2f48083acce047b634f` |
| `postgresql-17-postgis-3` | `3.6.4+dfsg-2.pgdg24.04+1` | `5e8ce76354591ab1f3fd59702965868cda61ed0c7f056c5788edf05c69d03eed` |
| `postgresql-17-postgis-3-scripts` | `3.6.4+dfsg-2.pgdg24.04+1` | `ccb8c8f8dde6326b521abbf67219f7b462ebca45aed4c73f62841a2eccf0d7d2` |
| `redis-server` | `6:7.4.8-1rl1~noble1` | `0f3684d81fe02a8da079eb0b0ac02b7572d1c86e2012178f7c5f2289ef6523e2` |
| `redis-tools` | `6:7.4.8-1rl1~noble1` | `ecaa51442caf2a095b67d4806c43d3ddbb078a16d9038ff36fb9e0dcdbfe1fca` |
| `proj-data` | `9.8.1-1.pgdg24.04+1` | `d762544f4a659ac825666f10ae9fc181ce8d0b0af256541d4f9960ebc3eaa14d` |
| `gdal-data` | `3.13.2+dfsg-1.pgdg24.04+1` | `a831d179947f57c5e2010764846d83a59a25b9bed38f93ffd278b20c8e964e60` |
| `fonts-dejavu-core` | `2.37-8` | `40049660c194f3b8a2541fc7369efebb10e9f94bdac836a2f38fafedd10fa73a` |

The archive also contains OpenSSL, CA certificates, Python 3.12, `libstdc++6`, `libexpat1` and `zlib1g`; the supplement contains `python3.12-venv` and `strace`. Availability of bytes does **not** establish that a selected Ubuntu image can install them without unapproved upgrades, that PostGIS raster loads, or that Redis has the required TLS build. The target's installed package inventory, signed origin/freshness, entire dependency graph and zero-drift plan remain PENDING.

## Frontend toolchain and offline cache

The frontend lock has 919 nonroot records. The local npm content-addressed cache holds **796** exact SHA-512-matching tarballs, **123 absent**, **0 corrupt**. Among the absent records, **eight** are the Linux amd64/glibc binary variants needed for a credible Ubuntu build: `@esbuild/linux-x64`, `@img/sharp-libvips-linux-x64`, `@img/sharp-linux-x64`, `@next/swc-linux-x64-gnu`, `@rollup/rollup-linux-x64-gnu`, `@tailwindcss/oxide-linux-x64-gnu`, `@unrs/resolver-binding-linux-x64-gnu`, `lightningcss-linux-x64-gnu`. The other 115 absent records are platform-specific variants outside Linux amd64/glibc. Cache-content presence alone does not prove npm's index can satisfy `npm ci --offline`; no install was attempted.

**No exact Node or npm version is pinned** by root `package.json`, lockfile or an `.nvmrc`/`.node-version` file. The lock's ten Firebase subpackages require **Node ≥24.12.0**, Cesium 1.142.0 requires ≥22.0.0, and Next 16.4.2 requires ≥20.9.0. Therefore the complete lock's observed lower bound is **Node 24.12.0**. The CI workflow selects Node **20**, and this workstation has Node **22.18.0** / npm **10.9.3**; neither Node selection meets the current lock. Several lock entries require npm ≥8.1.0, but no exact npm pin is established. A future packet must select, hash and approve an exact compatible Node/npm distribution before build.

The lock pins `@playwright/test`/`playwright-core` **1.61.1**. I verified the cached `playwright-core` tarball against its lock SRI and read its `browsers.json` directly: Chromium and headless shell **149.0.7827.55**, revision **1228**; embedded browser metadata SHA-256 `ee39bc924bc3d1bd895626c2910f1292d109bbfeeb5abd113acb45e1951cc942`. The local Playwright browser cache has revisions 1148/1234/1243 but **no 1228**. A Linux browser binary and its exact hash/installation evidence remain missing. `PLAYWRIGHT_CHANNEL` is unpinned and can override the browser selection; it must be fixed for a future run.

### Build-input and Cesium checks

The v1 frontend archive contains `package.json`, the lock, build scripts/config, source and non-generated public assets; `public/cesium` is intentionally excluded for fresh generation from locked Cesium 1.142.0. The backend source archive contains `backend/app/core/asset-types.json`; its current bytes equal `frontend/lib/asset-types.generated.json` (SHA-256 `76b59357ea1257732bbf21ac5615c95c1b83cd3c54600a10b477c4940dcc4cd9`). The Cesium 1.142.0 npm tarball is in the valid local cache, and the current installed package supplies 392 `Build/Cesium` files.

The existing `copy-cesium.js` returns success when Cesium is missing and skips copying whenever destination `Cesium.js` exists. In the current working tree, source and destination each have 392 files, but the destination has **57 missing names, 57 extra names and 58 hash mismatches among common names**. This is a stale local asset copy. The new read-only [frontend asset gate](frontend_asset_gate_v1.py) rejects a nonempty destination before copying and requires exact package-to-public byte equality afterward; it rejected the current tree in both phases. A fresh isolated build can use the gate without modifying production source. `npm run prebuild`/`next build`, TypeScript/lint and browser flows remain unexecuted.

## Native probe and execution boundary

The unchanged v1 native probe currently returns process exit **0** on `PENDING_GENUINE_UBUNTU`; exit code alone must never admit execution. The separate [probe-result gate](native_probe_result_gate_v1.py) rejects PENDING even with exit 0 and requires complete 11-SONAME, 29-import, 357-ELF, SciPy RUNPATH, GIS/font and audit-hash evidence for `PASS_NATIVE_PROBE_ONLY`. Its success still reports signed packages and seven suites PENDING. The future owner-approved launcher must bind this result gate before any suite release; the v1 runner does not already enforce that binding. [Local gate tests](TEST-RESULTS.json) exercise positive and negative cases only.
The launcher must capture JSON and exit directly from the hash-admitted probe into private evidence and bind their hashes to the same invocation; an arbitrary caller-supplied JSON file is not authenticated native evidence.

The new synthetic gate tests passed **12/12 normal and 12/12 optimized**, with **0 failures, errors or skips** in either mode. Three new Python files passed local AST parsing. Read-only final preservation checks matched **39/39** R3/R4 registered pins, **16/16** admission v1 `SHA256SUMS` entries, its unchanged ZIP SHA-256, and **4/4** Batch 1 source/manifest/lock/audit pins. Historical source and evidence were not edited.

## Realistic execution admission checklist

1. Reverify v1 ZIP, both source archives/manifests, 97 wheels and transferred bytes on a fresh restricted Ubuntu 24.04 amd64 host. Keep the exact 486-file source set; reject mixed harness files and optimized Python.
2. Independently authenticate approved Ubuntu/PGDG/Redis keys and fresh signed InRelease/index/package hashes on that host. Resolve full OS graph against **actual installed status**, require zero unapproved upgrades and signed package origin. Verify exact PostgreSQL/PostGIS/Redis versions, PostGIS raster, Redis TLS/WAITAOF, 11 system SONAMEs, 357 ELF links, SciPy RUNPATH, GIS data and fonts. The read-only probe is supporting evidence, never a package installer or suite PASS.
3. Pin and supply exact Node ≥24.12.0/npm bytes, the eight absent Linux/glibc npm tarballs and Playwright Chromium/headless-shell revision 1228 Linux binary with hashes. Confirm complete offline npm cache/index or separately admitted tarballs. Run a fresh isolated `npm ci` only after separate approval; fail if Cesium source is absent, destination is stale, or post-copy hashes differ. Capture production build and browser evidence separately from the seven Python suites.
4. Obtain a separate application schedule of at least the prior **8 h 03 min** planning envelope, gross-cost/resource identity, independently verified cutoff, evidence export and exact-resource cleanup. Bind the new semantic native-result gate in the launcher; a PENDING result, even exit 0, stops before suite work. The seven genuine Ubuntu suites, protected identity/ingress and structural sign-off remain independent gates.

**Decision: NO-GO for native application execution. GO for review of this local dependency evidence and the separate read-only gates.**
