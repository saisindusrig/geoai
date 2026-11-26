# Future isolated Ubuntu frontend build acceptance sequence

**Review-only commands. Do not execute without separate owner approval.** The
environment must already be an approved, disposable Ubuntu 24.04 x86_64
glibc host with no production mounts, credentials or network egress. The
owner must approve its identity, duration, package inventory, evidence path,
cleanup and any cost before the first write. All inputs are transferred as
immutable, authenticated bytes; no package or browser download occurs during
this sequence.

## 0. Input and target admission

Admit the unchanged v2 packet ZIP SHA-256
`8904cf5928a90f48af771e081959c98c5e34771eacbc120e495847b2fae26d2e`,
the unchanged Batch 1 application source archive SHA-256
`c33c2dbb6127d58539767e732aeaa167b2547cbc5fd59bd12b4c868d836bac7a`,
the Node release signature/checksum, every required npm tarball SRI, both
newly reviewed browser ZIP SHA-256 values, and the current signed APT and
installed-package closure. Stop if any input or target fact is unavailable.

Set up a private, disposable root (future command):

```bash
set -euo pipefail
umask 077
test "$(uname -s)" = Linux
test "$(uname -m)" = x86_64
. /etc/os-release
test "$ID" = ubuntu && test "$VERSION_ID" = 24.04
ROOT=$(mktemp -d /var/tmp/struvocivil-b1-frontend.XXXXXXXX)
printf 'ROOT=%s\n' "$ROOT"
```

Transfer the **entire** v1 and v2 review packets to
`$ROOT/docs/release-phase-c/` under their original directory names, and the
v2 ZIP beside them. Verify both packets before extracting any source:

```bash
python3 -B "$ROOT/docs/release-phase-c/batch-1-application-admission-v1/verify_packet_v1.py" \
  "$ROOT/docs/release-phase-c/batch-1-application-admission-v1"
python3 -B "$ROOT/docs/release-phase-c/batch-1-frontend-admission-v2/verify_candidate_v2.py"
python3 -B "$ROOT/docs/release-phase-c/batch-1-frontend-admission-v2/test_admission_v2.py"
tar -xzf "$ROOT/docs/release-phase-c/batch-1-application-admission-v1/application-source-v1.tar.gz" -C "$ROOT"
tar -xzf "$ROOT/docs/release-phase-c/batch-1-frontend-admission-v2/frontend-source-v2.tar.gz" -C "$ROOT"
test "$(sha256sum "$ROOT/backend/app/core/asset-types.json" | cut -d' ' -f1)" = \
  76b59357ea1257732bbf21ac5615c95c1b83cd3c54600a10b477c4940dcc4cd9
test "$(sha256sum "$ROOT/frontend/package-lock.json" | cut -d' ' -f1)" = \
  e605d53157e892817a7d06837f33547a4202982ed5afd2b8c7b0373d07c98416
test ! -e "$ROOT/frontend/public/cesium"
```

The original v1 verifier checks its full 486-member application source set;
the v2 verifier checks all 22 packet files and its ZIP; the v2 admission
test checks all 778 frontend source members. Capture exits and verifier output.
The source tree must have no unadmitted files or symlinks.

## 1. Toolchain, offline npm and lifecycle scripts

After separate binary acquisition approval, transfer the signed-manifest
verified Node archive, the npm cache with all 803 applicable entries, and
reviewed browser cache to private input locations. Inspect and admit the four
Linux-applicable install-script packages named in `LINUX-RUNTIME-AND-HOST.md`
before allowing `npm ci`. Set `NODE_HOME` to the verified extracted Node
24.12.0 directory, `NPM_CACHE` to the authenticated cache, and `PW_CACHE` to
the admitted browser cache. Then, with host egress blocked:

```bash
export PATH="$NODE_HOME/bin:$PATH"
test "$(node --version)" = v24.12.0
test "$(npm --version)" = 11.6.2
export npm_config_cache="$NPM_CACHE"
export npm_config_offline=true
export PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1
export NEXT_TELEMETRY_DISABLED=1
cd "$ROOT/frontend"
timeout 45m npm ci --offline --no-audit --no-fund --include=optional \
  2>&1 | tee "$ROOT/npm-ci.log"
test "$(sha256sum package-lock.json | cut -d' ' -f1)" = \
  e605d53157e892817a7d06837f33547a4202982ed5afd2b8c7b0373d07c98416
test "$(node -p 'require("cesium/package.json").version')" = 1.142.0
```

Preserve package inventory, install-script stdout/stderr, exit status and
cache/SRI receipts. `--offline` plus host egress denial must fail if the cache
is incomplete; no network retry or lock rewrite is permitted. `npm ci` runs
install scripts, so this step is blocked until their exact SRI-pinned code is
reviewed and separately approved. The command is **not** an authorization to
install dependencies now.

## 2. Cesium and production build

Use the candidate script from the admitted v2 source, never the live project.
The `prebuild` script also syncs the authenticated backend catalogue above.
Capture the complete source and destination relative-path/size/SHA-256
inventories and the script's JSON status:

```bash
test ! -e public/cesium
timeout 20m npm run prebuild 2>&1 | tee "$ROOT/prebuild.log"
node scripts/copy-cesium.js | tee "$ROOT/cesium-exact.json"
grep -q '"status":"PASS_EXISTING_EXACT"' "$ROOT/cesium-exact.json"
timeout 45m npm run build 2>&1 | tee "$ROOT/next-build.log"
node scripts/copy-cesium.js | tee "$ROOT/cesium-postbuild.json"
grep -q '"status":"PASS_EXISTING_EXACT"' "$ROOT/cesium-postbuild.json"
test -d .next
timeout 20m npm run lint 2>&1 | tee "$ROOT/lint.log"
```

Because `npm run build` invokes `prebuild` again, the second copy must accept
only exact existing bytes. Reject missing source, stale destination,
incomplete copy, hash mismatch, symlink, wrong Cesium version, changed backend
catalogue, nonzero command, unreviewed build-time network request or missing
production output. Record `.next` asset inventory and hashes. A passing build
is **PENDING** until this sequence is run on the genuine target.

## 3. Browser binary smoke, then application browser tests

Before any site startup, verify both approved revision-1228 ZIP transfer
hashes, extracted browser-cache inventory, executable paths and all 33 OS
package identities. Set `PLAYWRIGHT_BROWSERS_PATH="$PW_CACHE"` and leave
`PLAYWRIGHT_CHANNEL` **unset**. With egress denied, the limited no-site smoke
test is:

```bash
export PLAYWRIGHT_BROWSERS_PATH="$PW_CACHE"
unset PLAYWRIGHT_CHANNEL
node - <<'NODE'
const { chromium } = require('playwright');
(async () => {
  const browser = await chromium.launch({ headless: true });
  try {
    if (browser.version() !== '149.0.7827.55') throw Error('browser version drift');
    const page = await browser.newPage();
    await page.goto('about:blank');
    console.log(JSON.stringify({ status: 'PASS_BROWSER_BINARY_ONLY', version: browser.version() }));
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
NODE
```

This checks a real headless launch but does **not** pass application browser
qualification. The authenticated `playwright.config.ts` otherwise starts
`npm run dev` automatically. Full E2E must use
`PLAYWRIGHT_SKIP_WEBSERVER=true` and an independently admitted, isolated
frontend **and** backend fixture on loopback. Some specs hardcode
`127.0.0.1:8001` and write evidence outside `frontend`, so their fixture,
data and write paths must be reviewed individually. Only after separate
website/backend/fixture approval may an explicit spec list be executed with
`npm run test:e2e -- --project=chromium --workers=1 <approved-specs>` and
`PLAYWRIGHT_BASE_URL` bound to the isolated service. No production URL,
database or implicit webserver is allowed. Capture browser logs, trace,
screenshots, test count/exits, input fixture hashes and cleanup receipts.

**Acceptance:** all prerequisite hashes and signatures pass; zero unapproved
target package drift; zero npm cache misses/network use; exact Cesium copy;
production build/lint exits zero; real revision-1228 browser launch passes;
and only separately admitted E2E specs pass against isolated services.
Any missing evidence is NO-GO. No step in this document has been executed.
