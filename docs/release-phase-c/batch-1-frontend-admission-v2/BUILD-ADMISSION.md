# Batch 1 frontend build admission v2 — future approved isolated run

This sequence is a proposal. None of the acquisition, installation, build,
browser, service or Ubuntu steps below was executed in this local preparation.

1. Admit the v1 and v2 archive SHA-256 values in `ADMISSION-v2.json`, the
   778-row v2 internal manifest, and the exact unchanged lock SHA-256. Extract
   only into a **new, disposable, nonproduction** directory. Reject duplicate,
   linked, traversal, extra, missing, size-mismatched or hash-mismatched archive
   members. Do not merge with the working tree or v1 source.
2. Separately approve and obtain official Node 24.12.0 Linux x64. Verify its
   official SHASUMS256 line and signature/provenance, then the archive SHA-256
   in `BINARY-ACQUISITION.json`; verify `node --version = v24.12.0` and bundled
   `npm --version = 11.6.2` before `npm ci`. The inactive CI copy pins both jobs.
3. Separately approve acquisition of the eight absent Linux amd64/glibc npm
   tarballs at the exact lock `resolved` URLs. Verify each SHA-512 SRI over its
   exact bytes, preserve a new acquisition receipt, and prove the npm cache
   index can supply every Linux-applicable record. Preserve the other 919 lock
   records; do not rewrite the lock. `npm ci --offline` must have network
   disabled at the host level and must fail on any missing tarball or engine
   mismatch. Capture npm inventory, exit, and exact installed package versions.
4. The candidate source includes `.node-version`, `engine-strict=true`, and
   the fail-closed `scripts/copy-cesium.js`. Start with no `public/cesium`.
   `npm run build` triggers `prebuild`, including asset catalogue sync and
   Cesium copy, then `next build`. Capture pre/post Cesium file inventories,
   sizes and SHA-256, the 1.142.0 Cesium package identity, every command exit,
   Next build output and production asset list. Reject missing source, stale
   destination, incomplete copy, byte mismatch, symlink or wrong Cesium version.
   Run lint and the admitted frontend tests under the same isolated source.
5. Separately approve acquisition of Chromium and headless shell revision
   1228 from the exact Playwright 1.61.1-derived URLs in the binary manifest.
   Neither ZIP has a locally established publisher digest. A reviewed
   acquisition receipt must establish both SHA-256 pins **before transfer**;
   verify bytes again on the target. Fix `PLAYWRIGHT_CHANNEL` to the bundled
   Chromium selection and an isolated `PLAYWRIGHT_BROWSERS_PATH`. Verify the
   33 Ubuntu 24.04 browser dependency package identities; 27 are absent from
   the archived 277-DEB set and require target installed-state or new approved
   signed-repository closure. Run browser tests only after this admission.
6. For application suites, the future approved launcher must incorporate
   `LAUNCHER-BINDING-REVIEW.md` and the pinned direct-capture native gate.
   A `PENDING_GENUINE_UBUNTU` result, including exit 0, stops before suites.
   Genuine Ubuntu, signed current APT, native wheel/ELF/GIS/font checks and
   the seven application suites remain separate qualification gates.

Stop on any missing byte, unknown publisher pin, engine mismatch, package
drift, unsigned/stale APT metadata, native probe PENDING, unverifiable systemd
identity or incomplete evidence. Preserve the private evidence and perform
identity-guarded cleanup under a separately approved execution schedule.
