# StruvoCivil Batch 1 frontend build execution admission

**1 November 2026 IST — NO-GO for an isolated Linux build.** This is the single execution-admission record following Batch 1 Frontend Execution Plan v3. It authorizes no download, installation, website or database startup, cloud action, spending, or build. The existing project tree and all historical packets remain untouched.

## Evidence and host readiness

The unchanged [frontend admission v2 packet](batch-1-frontend-admission-v2/ADMISSION-v2.json) passed its 22-row ZIP/member verifier: ZIP SHA-256 `8904cf5928a90f48af771e081959c98c5e34771eacbc120e495847b2fae26d2e`, `SHA256SUMS` SHA-256 `de816dbe2e8742428af50a4431fc1aa486a313a8651adf425ff0dd4c77a6ee96`, frontend source archive SHA-256 `18f2d4df0b0cd1442450e58e1ed4dfe338eecce0de07776ebd967c8d99dd4502`. The unchanged [execution plan v3 packet](batch-1-frontend-execution-plan-v3/READINESS.md) passed its 12-row ZIP/member verifier: ZIP SHA-256 `43329ee7b2b6f07bf0538a0417b7bf620e59fffa45a5b4692d153c064d7ea5a4`, `SHA256SUMS` SHA-256 `851c9107b8f51c8c4d7a0a769df733bea69735bc13da3d74b3a814f59f39e7c8`. The read-only historical preservation verifier matched 82/82 registered R4/Batch 1 manifest rows and five additional fixed R3/Batch 1 hashes. No historical byte was changed.

The eight future Bash command blocks passed **8/8 local Git Bash `-n` syntax parses** with no commands executed. This is a Windows syntax screen, not genuine Ubuntu execution or Bash qualification.

Current Windows inspection, without launching any Linux guest:

| Facility | Observed state | Build implication |
|---|---|---|
| WSL / Ubuntu | `wsl.exe --list --verbose` outside the sandbox reports **no installed distributions**. The sandboxed query returns access denied. WSL feature-state queries require elevation. | No usable Ubuntu 24.04 WSL2 instance is verified. WSL2 feature state is unknown. |
| Docker, Podman, QEMU, Multipass, Lima, Colima | No command found. | No accessible container or alternative guest was verified. |
| VirtualBox | Program directory contains `ExtensionPacks`; `VBoxManage.exe` is absent. | No manageable VirtualBox guest was verified. |
| Hyper-V | `Get-VM` is present but VM inventory access is denied. | Existing guest inventory is unknown. |
| Windows disk | C: 103,792,439,296 bytes free; D: 79,568,293,888 bytes free at inspection. | These are **not** Linux guest free-space measurements. |

There is **no currently verified accessible Ubuntu 24.04 amd64/glibc execution host**. Git Bash and Windows Node do not satisfy the genuine Linux build requirement. An existing isolated host can be considered only after its identity, version, architecture, isolation, permissions, available space, network boundary, and package state are checked read-only. This review did not start a VM, distro, service, or container.

## Exact input and publisher requirements

The unchanged [machine-readable binary manifest](batch-1-frontend-execution-plan-v3/BINARY-INPUTS-v2.json), SHA-256 `3dd7aa292280a888ca4affba9e20ca6891d84822d0975afc821cebfbff5ef7a6`, is the authoritative local pin for the URLs and SRI strings below. The frontend lock SHA-256 is `e605d53157e892817a7d06837f33547a4202982ed5afd2b8c7b0373d07c98416`.

**Node:** [Node's versioned archive](https://nodejs.org/en/download/archive/v24.12.0) identifies `node-v24.12.0-linux-x64.tar.xz` and bundled npm **11.6.2**. The approved URL is `https://nodejs.org/download/release/v24.12.0/node-v24.12.0-linux-x64.tar.xz`; SHA-256 `bdebee276e58d0ef5448f3d5ac12c67daa963dd5e0a9bb621a53d1cefbc852fd`. No Node archive or trusted release-key bundle is present in the admitted local inputs. Before use, obtain the same release's `SHASUMS256.txt.asc`, verify its OpenPGP signer against [Node's independently authenticated release keys and verification procedure](https://github.com/nodejs/node/blob/main/README.md#verifying-binaries), then require the exact archive checksum and `node --version = v24.12.0`, `npm --version = 11.6.2`. The web listing corroborates the pin; it is not a local signature result.

**Eight missing Linux x64/glibc npm tarballs:** each exact `resolved` URL and SHA-512 SRI below comes from the authenticated lock. The allowed publisher endpoint is the lock's `registry.npmjs.org` HTTPS URL. A computed SRI match establishes byte integrity against the lock; it does **not** by itself prove independent publisher signing. Record HTTPS origin, byte length, SHA-512 SRI match, package name/version from the tarball, and a new SHA-256 transfer pin for every acquisition. [npm documents the meaning of `resolved`, `integrity`, platform selectors and `hasInstallScript`.](https://docs.npmjs.com/cli/v11/configuring-npm/package-lock-json/)

| Package and version | Exact `resolved` URL | Lock SRI |
|---|---|---|
| `@esbuild/linux-x64` 0.27.7 | `https://registry.npmjs.org/@esbuild/linux-x64/-/linux-x64-0.27.7.tgz` | `sha512-hzznmADPt+OmsYzw1EE33ccA+HPdIqiCRq7cQeL1Jlq2gb1+OyWBkMCrYGBJ+sxVzve2ZJEVeePbLM2iEIZSxA==` |
| `@img/sharp-libvips-linux-x64` 1.3.4 | `https://registry.npmjs.org/@img/sharp-libvips-linux-x64/-/sharp-libvips-linux-x64-1.3.4.tgz` | `sha512-GJ//SSXbnwSDes02umB3nDJLFcQzw8a18V8fyhqr6tV515tOEMdImjjxj1AoafMRz56F3PHgftnj1QEKSU1zkw==` |
| `@img/sharp-linux-x64` 0.35.5 | `https://registry.npmjs.org/@img/sharp-linux-x64/-/sharp-linux-x64-0.35.5.tgz` | `sha512-SxFtLTeJInhAA9Q836kux2vZNeOBQEx658qvbboZScr0wIARym3IcGmW7KpVD5sbVg0Ojy+udFQdayYIZyoNog==` |
| `@next/swc-linux-x64-gnu` 16.4.2 | `https://registry.npmjs.org/@next/swc-linux-x64-gnu/-/swc-linux-x64-gnu-16.4.2.tgz` | `sha512-N9cDUOCGtkJG5PNKDFZUF3xXndrJJcpLp121uAGjIGvO/U2p9tfdNOM9htj7+5f72l0m8rMw/cvYacUJBQoudg==` |
| `@rollup/rollup-linux-x64-gnu` 4.62.0 | `https://registry.npmjs.org/@rollup/rollup-linux-x64-gnu/-/rollup-linux-x64-gnu-4.62.0.tgz` | `sha512-7SDIalKeIpG0Ifogbbdn58HmSotYMlf23K3dCJEmiVd9Fg36Vmni82iPQec27N3wY4Bvbxftkxz6vSx9OcouTg==` |
| `@tailwindcss/oxide-linux-x64-gnu` 4.3.0 | `https://registry.npmjs.org/@tailwindcss/oxide-linux-x64-gnu/-/oxide-linux-x64-gnu-4.3.0.tgz` | `sha512-DRNdQRpSGzRGfARVuVkxvM8Q12nh19l4BF/G7zGA1oe+9wcC6saFBHTISrpIcKzhiXtSrlSrluCfvMuledoCTQ==` |
| `@unrs/resolver-binding-linux-x64-gnu` 1.12.2 | `https://registry.npmjs.org/@unrs/resolver-binding-linux-x64-gnu/-/resolver-binding-linux-x64-gnu-1.12.2.tgz` | `sha512-mPsUhunKKDih5O96Y6enDQyHc1SqBPlY1E/SfMWDM3EdJ95Z9CArPeCVwCCqbP45ljvivdEk8Fxn+SIb1rDAJQ==` |
| `lightningcss-linux-x64-gnu` 1.32.0 | `https://registry.npmjs.org/lightningcss-linux-x64-gnu/-/lightningcss-linux-x64-gnu-1.32.0.tgz` | `sha512-V7Qr52IhZmdKPVr+Vtw8o+WLsQJYCTd8loIfpDaMRWGUZfBOYEJeyJIkqGIDMZPwPx24pUMfwSxxI8phr/MbOA==` |

The lock has **919** nonroot records: **803** apply to Linux amd64/glibc; **116** are platform-inapplicable optional packages. The earlier SRI-verified local cache has 795 applicable records, leaving exactly the eight above; 115 other missing tarballs are optional for other platforms. The Windows ia32 `@img/sharp-win32-ia32` engine conflict does not apply to this Linux target. Do not fetch the 115 merely to fill every lock record. Offline npm cache **index resolution** and transferred-cache integrity still require target proof.

**Lifecycle scripts:** four target-applicable lock entries have `hasInstallScript`: `@firebase/util` 1.15.3, nested `protobufjs` 7.6.6, `esbuild` 0.27.7 and `unrs-resolver` 1.12.2. Their exact SRI-pinned scripts, file writes, subprocesses and network behavior require review and explicit admission before `npm ci`; two `fsevents` entries are macOS-only optional. [npm `ci` can run lifecycle scripts](https://docs.npmjs.com/cli/v11/commands/npm-ci/), and `--offline` does not confine arbitrary script execution. Admit only a nonprivileged isolated account, private disposable filesystem, no project/production mounts or secrets, and enforced network egress denial. `--ignore-scripts` would not prove the normal build path.

**Playwright:** the SRI-verified `playwright-core` 1.61.1 metadata selects Chromium **149.0.7827.55**, revision **1228**, with Linux ZIP URLs `https://cdn.playwright.dev/builds/cft/149.0.7827.55/linux64/chrome-linux64.zip` and `https://cdn.playwright.dev/builds/cft/149.0.7827.55/linux64/chrome-headless-shell-linux64.zip`. Both URLs are derived from the authenticated package's registry code; their current response bytes and publisher provenance are unverified. **Neither ZIP has an established SHA-256 in the local evidence.** Do not invent one or install either ZIP until a separately reviewed acquisition receipt binds origin, exact bytes, size, SHA-256, extracted inventory and target transfer. Keep `PLAYWRIGHT_CHANNEL` unset and set a private `PLAYWRIGHT_BROWSERS_PATH`; [Playwright distinguishes Chromium from its headless shell and documents the cache override](https://playwright.dev/docs/browsers). Do not use `playwright install --with-deps`, which can install OS packages and download browsers.

The authenticated Playwright Ubuntu 24.04 x64 dependency metadata names **33** OS packages: tools/fonts `xvfb`, `fonts-noto-color-emoji`, `fonts-unifont`, `libfontconfig1`, `libfreetype6`, `xfonts-cyrillic`, `xfonts-scalable`, `fonts-liberation`, `fonts-ipafont-gothic`, `fonts-wqy-zenhei`, `fonts-tlwg-loma-otf`, `fonts-freefont-ttf`; Chromium libraries `libasound2t64`, `libatk-bridge2.0-0t64`, `libatk1.0-0t64`, `libatspi2.0-0t64`, `libcairo2`, `libcups2t64`, `libdbus-1-3`, `libdrm2`, `libgbm1`, `libglib2.0-0t64`, `libnspr4`, `libnss3`, `libpango-1.0-0`, `libx11-6`, `libxcb1`, `libxcomposite1`, `libxdamage1`, `libxext6`, `libxfixes3`, `libxkbcommon0`, `libxrandr2`. The authenticated 277-DEB archive contains six of these names; **27** are absent from that archive, but may already be installed on a future host. Require `dpkg-query` installed status/version/architecture and loader results for all 33, then current signed APT origin/dependency and no-unapproved-upgrade closure for any missing package. No OS package installation is admitted here.

## Disk and source-boundary requirements

The authenticated frontend archive is **41,489,067 compressed bytes** and contains **88,369,527 uncompressed member bytes**. The authenticated application source archive is **898,389 compressed bytes** and contains **3,375,202 uncompressed member bytes**. The latter provides `backend/app/core/asset-types.json`, SHA-256 `76b59357ea1257732bbf21ac5615c95c1b83cd3c54600a10b477c4940dcc4cd9`, required by frontend `prebuild`; do not copy the live backend file. Its whole archive SHA-256 is `c33c2dbb6127d58539767e732aeaa167b2547cbc5fd59bd12b4c868d836bac7a`.

Exact Node/browser ZIP sizes, complete npm cache size, `node_modules`, `.next` and evidence growth are not yet measured. Set a **conservative admission floor of 16 GiB free inside the isolated Linux filesystem**, after input transfer and before extraction/install; recheck before the build and stop if below 8 GiB. This is a planning floor, not a measured peak. Reserve separate space for an exported evidence copy. Do not infer guest capacity from C:/D: free space. Require at least 8 GiB guest RAM or an explicitly reviewed lower-memory plan; current guest resources are unknown.

## Future approved isolated sequence — commands, exits and evidence

These commands are **not to be run now**. They assume an owner-identified Ubuntu 24.04 x86_64 guest, a nonprivileged operator, host-enforced egress denial, no production/Windows project mounts, and a private immutable `/opt/struvocivil-b1-inputs` transfer containing the *entire* Batch 1 application admission v1, dependency closure v1, frontend admission v2, and frontend execution plan v3 directories, both v2/v3 ZIPs, signed Node material, a complete authenticated npm cache, and separately admitted browser bytes. `INPUT` and `EXPORT` must be bound to actual owner-approved paths in the execution receipt; do not use an unverified remote mount. Stop before any install if a prerequisite fails.

```bash
set -Eeuo pipefail
umask 077
INPUT=/opt/struvocivil-b1-inputs       # approved immutable transfer, never production
EXPORT=/opt/struvocivil-b1-export       # separately approved evidence destination
test "$(id -u)" -ne 0
test "$(uname -s)" = Linux && test "$(uname -m)" = x86_64
. /etc/os-release
test "$ID" = ubuntu && test "$VERSION_ID" = 24.04
test ! -L "$INPUT" && test -d "$INPUT"
test -d "$EXPORT" && test ! -L "$EXPORT"
RUN_ID=$(python3 -c 'import uuid; print(uuid.uuid4().hex)')
ROOT="/var/tmp/struvocivil-b1-frontend-$RUN_ID"
mkdir -m 700 -- "$ROOT"
printf '%s\n' "$RUN_ID" > "$ROOT/.owned-run-id"
mkdir -m 700 "$ROOT/evidence"
test "$(df -B1 --output=avail "$ROOT" | tail -n 1 | tr -d ' ')" -ge 17179869184
```

Verify admitted inputs **before extraction**. The v2 test imports the historical native gate, so stage all three packet directories, not only the two source archives. These checks are read-only:

```bash
test "$(sha256sum "$INPUT/struvocivil-batch1-frontend-admission-v2.zip" | cut -d' ' -f1)" = 8904cf5928a90f48af771e081959c98c5e34771eacbc120e495847b2fae26d2e
test "$(sha256sum "$INPUT/batch-1-frontend-admission-v2/SHA256SUMS" | cut -d' ' -f1)" = de816dbe2e8742428af50a4431fc1aa486a313a8651adf425ff0dd4c77a6ee96
test "$(sha256sum "$INPUT/struvocivil-batch1-frontend-execution-plan-v3.zip" | cut -d' ' -f1)" = 43329ee7b2b6f07bf0538a0417b7bf620e59fffa45a5b4692d153c064d7ea5a4
python3 -B "$INPUT/batch-1-frontend-execution-plan-v3/verify_v3.py" > "$ROOT/evidence/execution-plan-verifier.json"
(cd "$INPUT/batch-1-dependency-closure-v1" && sha256sum -c SHA256SUMS) > "$ROOT/evidence/closure-verifier.log"
python3 -B "$INPUT/batch-1-application-admission-v1/verify_packet_v1.py" "$INPUT/batch-1-application-admission-v1" > "$ROOT/evidence/application-verifier.json"
python3 -B "$INPUT/batch-1-frontend-admission-v2/verify_candidate_v2.py" > "$ROOT/evidence/frontend-verifier.json"
python3 -B "$INPUT/batch-1-frontend-admission-v2/test_admission_v2.py" > "$ROOT/evidence/frontend-admission-tests.log" 2>&1
test "$(sha256sum "$INPUT/batch-1-application-admission-v1/application-source-v1.tar.gz" | cut -d' ' -f1)" = c33c2dbb6127d58539767e732aeaa167b2547cbc5fd59bd12b4c868d836bac7a
test "$(sha256sum "$INPUT/batch-1-frontend-admission-v2/frontend-source-v2.tar.gz" | cut -d' ' -f1)" = 18f2d4df0b0cd1442450e58e1ed4dfe338eecce0de07776ebd967c8d99dd4502
tar -xzf "$INPUT/batch-1-application-admission-v1/application-source-v1.tar.gz" -C "$ROOT"
tar -xzf "$INPUT/batch-1-frontend-admission-v2/frontend-source-v2.tar.gz" -C "$ROOT"
test "$(sha256sum "$ROOT/backend/app/core/asset-types.json" | cut -d' ' -f1)" = 76b59357ea1257732bbf21ac5615c95c1b83cd3c54600a10b477c4940dcc4cd9
test "$(sha256sum "$ROOT/frontend/package-lock.json" | cut -d' ' -f1)" = e605d53157e892817a7d06837f33547a4202982ed5afd2b8c7b0373d07c98416
test "$(sha256sum "$ROOT/frontend/lib/asset-types.generated.json" | cut -d' ' -f1)" = 76b59357ea1257732bbf21ac5615c95c1b83cd3c54600a10b477c4940dcc4cd9
test ! -e "$ROOT/frontend/public/cesium"
test ! -L "$ROOT/frontend/public/cesium"
findmnt -rn -o SOURCE,TARGET,FSTYPE,OPTIONS > "$ROOT/evidence/mounts-before.tsv"
dpkg-query -W -f='${Package}\t${Version}\t${Architecture}\t${Status}\n' \
  > "$ROOT/evidence/os-packages-before.tsv"
```

Before the next commands, verify the Node OpenPGP receipt, its archive SHA-256, eight npm SRIs and cache index closure, two approved browser ZIP hashes, current signed OS package state, and the four lifecycle-script reviews. Store immutable receipts in `$ROOT/evidence`; any missing receipt is a stop. The following checks assume the owner-approved transfer uses the exact file names shown. The Node keyring's SHA-256 and signer fingerprint must already be approved independently. The eight tarballs are named by replacing `/` in each lock package name with `__`, then appending `-<version>.tgz`; that mapping must appear in the acquisition receipt. These checks do not authorize fetching the files:

```bash
NODE_TAR="$INPUT/node/node-v24.12.0-linux-x64.tar.xz"
test -f "$INPUT/node/SHASUMS256.txt.asc" && test -f "$INPUT/node/trusted-release-keys.gpg"
gpgv --keyring "$INPUT/node/trusted-release-keys.gpg" \
  --output "$ROOT/evidence/SHASUMS256.txt" "$INPUT/node/SHASUMS256.txt.asc" \
  2> "$ROOT/evidence/node-signature.log"
grep -Fx 'bdebee276e58d0ef5448f3d5ac12c67daa963dd5e0a9bb621a53d1cefbc852fd  node-v24.12.0-linux-x64.tar.xz' \
  "$ROOT/evidence/SHASUMS256.txt"
test "$(sha256sum "$NODE_TAR" | cut -d' ' -f1)" = bdebee276e58d0ef5448f3d5ac12c67daa963dd5e0a9bb621a53d1cefbc852fd
python3 - "$INPUT/batch-1-frontend-execution-plan-v3/BINARY-INPUTS-v2.json" "$INPUT/npm-tarballs" <<'PY' > "$ROOT/evidence/npm-sri.tsv"
import base64, hashlib, json, pathlib, sys, tarfile, io
pins = json.load(open(sys.argv[1], encoding='utf-8'))['npm_linux_binaries']
if len(pins) != 8: raise SystemExit('wrong npm binary count')
for item in pins:
    path = pathlib.Path(sys.argv[2]) / (item['name'].replace('/', '__') + '-' + item['version'] + '.tgz')
    raw = path.read_bytes()
    expected = base64.b64decode(item['sri_sha512'].removeprefix('sha512-'), validate=True)
    if hashlib.sha512(raw).digest() != expected: raise SystemExit('SRI mismatch: ' + item['name'])
    with tarfile.open(fileobj=io.BytesIO(raw), mode='r:gz') as tar:
        package = json.load(tar.extractfile('package/package.json'))
    if (package.get('name'), package.get('version')) != (item['name'], item['version']):
        raise SystemExit('package identity mismatch: ' + item['name'])
    print(item['name'], item['version'], len(raw), hashlib.sha256(raw).hexdigest(), sep='\t')
PY
test "$(wc -l < "$ROOT/evidence/npm-sri.tsv")" -eq 8
mkdir -m 700 "$ROOT/toolchain"
tar -xJf "$NODE_TAR" -C "$ROOT/toolchain"
NODE_HOME="$ROOT/toolchain/node-v24.12.0-linux-x64"
NPM_CACHE="$ROOT/npm-cache"  # separately authenticated complete cache copy
test ! -e "$NPM_CACHE"
cp -a -- "$INPUT/npm-cache" "$NPM_CACHE"
test -x "$NODE_HOME/bin/node" && test -d "$NPM_CACHE"
```

The eight-tarball SRI check is separate from the npm cache's index closure. A cache copy and every install-script source must be hash-admitted before `npm ci`; a content blob without a resolvable cache index is not sufficient. Exact browser ZIP SHA-256 values must be supplied by a separately reviewed acquisition receipt before browser extraction; they are intentionally not filled into this command block. With egress blocked and `PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1`, the bounded install/build commands are:

```bash
run_step() {
  local label=$1 limit=$2 start finish rc
  shift 2
  start=$(date -u +%Y-%m-%dT%H:%M:%SZ)
  set +e
  timeout --signal=TERM --kill-after=30s "$limit" "$@" \
    > "$ROOT/evidence/$label.stdout" 2> "$ROOT/evidence/$label.stderr"
  rc=$?
  set -e
  finish=$(date -u +%Y-%m-%dT%H:%M:%SZ)
  printf '%s\t%s\t%s\t%s\n' "$label" "$start" "$finish" "$rc" >> "$ROOT/evidence/steps.tsv"
  return "$rc"
}
export PATH="$NODE_HOME/bin:$PATH"
test "$(node --version)" = v24.12.0
test "$(npm --version)" = 11.6.2
export npm_config_cache="$NPM_CACHE" npm_config_offline=true
export PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 NEXT_TELEMETRY_DISABLED=1
cd "$ROOT/frontend"
run_step npm-ci 45m npm ci --offline --no-audit --no-fund --include=optional --foreground-scripts
test "$(sha256sum package-lock.json | cut -d' ' -f1)" = e605d53157e892817a7d06837f33547a4202982ed5afd2b8c7b0373d07c98416
test "$(node -p 'require("cesium/package.json").version')" = 1.142.0
test ! -e public/cesium
test ! -L public/cesium
run_step prebuild 20m npm run prebuild
node scripts/copy-cesium.js > "$ROOT/evidence/cesium-exact.json"
grep -q '"status":"PASS_EXISTING_EXACT"' "$ROOT/evidence/cesium-exact.json"
test "$(df -B1 --output=avail "$ROOT" | tail -n 1 | tr -d ' ')" -ge 8589934592
run_step build 45m npm run build
node scripts/copy-cesium.js > "$ROOT/evidence/cesium-postbuild.json"
grep -q '"status":"PASS_EXISTING_EXACT"' "$ROOT/evidence/cesium-postbuild.json"
test -d .next
run_step lint 20m npm run lint
run_step npm-tree 10m npm ls --all --json --offline
dpkg-query -W -f='${Package}\t${Version}\t${Architecture}\t${Status}\n' \
  > "$ROOT/evidence/os-packages-after.tsv"
cmp -s "$ROOT/evidence/os-packages-before.tsv" "$ROOT/evidence/os-packages-after.tsv"
python3 - "$ROOT/frontend" <<'PY' > "$ROOT/evidence/frontend-assets.tsv"
import hashlib, pathlib, sys
root = pathlib.Path(sys.argv[1])
for rel in ('node_modules/cesium/Build/Cesium', 'public/cesium', '.next'):
    base = root / rel
    if not base.is_dir() or base.is_symlink(): raise SystemExit('missing or linked asset root: ' + rel)
    for p in sorted(base.rglob('*')):
        if p.is_symlink(): raise SystemExit('linked asset: ' + str(p))
        if p.is_file():
            raw = p.read_bytes()
            print(p.relative_to(root).as_posix(), len(raw), hashlib.sha256(raw).hexdigest(), sep='\t')
PY
```

`run_step` records each bounded operation, including a nonzero or timeout exit, before `set -e` stops the session. The whole session remains manually supervised; on any failure, preserve `$ROOT` for evidence export. Capture `dpkg-query` version/architecture/status for all 33 browser packages, `node`/`npm` versions, npm installed-package inventory, SHA-256 and size inventory of Cesium source/destination and `.next`, build/lint output, and before/after package state. Reject any hidden fetch, npm cache miss, changed lock, missing catalogue, stale/incomplete Cesium copy, unexpected script, timeout, or nonzero exit. `npm run build` invokes `prebuild` a second time; the v2 copy helper must accept only exact existing assets. A successful build still does not qualify the application.

The browser stage is separately gated by both approved revision-1228 ZIP hashes, verified extraction/cache contents and 33 OS package results. The future acquisition receipt must provide the exact two approved digests and cache inventory. The following read-only package-status check makes missing/partially installed packages a stop; a signed-origin and dependency-closure review remains separate:

```bash
python3 - "$INPUT/batch-1-frontend-execution-plan-v3/BINARY-INPUTS-v2.json" <<'PY' > "$ROOT/evidence/browser-packages.list"
import json, sys
data = json.load(open(sys.argv[1], encoding='utf-8'))['ubuntu_browser_dependencies']
names = sorted(set(data['tools'] + data['chromium']))
if len(names) != 33: raise SystemExit('wrong browser dependency set')
print(*names, sep='\n')
PY
missing=0
while IFS= read -r package; do
  if record=$(dpkg-query -W -f='${Status}\t${Version}\t${Architecture}' "$package" 2>/dev/null); then
    printf '%s\t%s\n' "$package" "$record" >> "$ROOT/evidence/browser-package-status.tsv"
    [[ "$record" == "install ok installed"$'\t'* ]] || missing=1
  else
    printf '%s\tMISSING\n' "$package" >> "$ROOT/evidence/browser-package-status.tsv"
    missing=1
  fi
done < "$ROOT/evidence/browser-packages.list"
test "$missing" -eq 0
```

After the approved receipt and cache transfer, compare each ZIP's SHA-256 to its **reviewed receipt**, check the extracted inventory and exact executable hashes, and require both Playwright cache paths. The receipt must be an owner-admitted JSON object with `chromium_sha256` and `headless_shell_sha256` fields, each a reviewed 64-character lowercase hex digest; its own SHA-256 must be in the owner's approval record. The staged filenames are exactly `chrome-linux64.zip` and `chrome-headless-shell-linux64.zip`:

```bash
python3 - "$INPUT/browser-acquisition-receipt.json" "$INPUT/browser-zips" <<'PY' > "$ROOT/evidence/browser-zip-hashes.tsv"
import hashlib, json, pathlib, re, sys
receipt = json.load(open(sys.argv[1], encoding='utf-8'))
base = pathlib.Path(sys.argv[2])
for key, name in (('chromium_sha256', 'chrome-linux64.zip'),
                  ('headless_shell_sha256', 'chrome-headless-shell-linux64.zip')):
    pin = receipt.get(key)
    if not isinstance(pin, str) or not re.fullmatch('[0-9a-f]{64}', pin):
        raise SystemExit('missing approved ZIP digest: ' + key)
    raw = (base / name).read_bytes()
    actual = hashlib.sha256(raw).hexdigest()
    if actual != pin: raise SystemExit('browser ZIP mismatch: ' + name)
    print(name, len(raw), actual, sep='\t')
PY
PW_CACHE="$ROOT/pw-cache"
test ! -e "$PW_CACHE"
cp -a -- "$INPUT/browser-cache" "$PW_CACHE"
(cd "$PW_CACHE" && sha256sum -c SHA256SUMS) > "$ROOT/evidence/browser-cache-verifier.log"
test -z "$(find "$PW_CACHE" -type l -print -quit)"
```

The cache `SHA256SUMS` must itself be admitted in the owner-reviewed browser receipt, including the true installation marker; never create a marker just to pass presence checks. A **no-site** browser smoke test may then run with `PLAYWRIGHT_BROWSERS_PATH` bound to that verified private cache and `PLAYWRIGHT_CHANNEL` unset:

```bash
export PLAYWRIGHT_BROWSERS_PATH="$PW_CACHE"
unset PLAYWRIGHT_CHANNEL
test -x "$PW_CACHE/chromium-1228/chrome-linux64/chrome"
test -x "$PW_CACHE/chromium_headless_shell-1228/chrome-headless-shell-linux64/chrome-headless-shell"
run_step browser-smoke 5m node - <<'NODE'
const { chromium } = require('playwright');
(async () => {
  const browser = await chromium.launch({ headless: true });
  try {
    if (browser.version() !== '149.0.7827.55') throw Error('wrong browser');
    const page = await browser.newPage();
    await page.goto('about:blank');
    console.log(JSON.stringify({status:'PASS_BROWSER_BINARY_ONLY',version:browser.version()}));
  } finally { await browser.close(); }
})().catch(e => { console.error(e); process.exitCode = 1; });
NODE
grep -q '"status":"PASS_BROWSER_BINARY_ONLY"' "$ROOT/evidence/browser-smoke.stdout"
```

Do **not** run all Playwright E2E specs at this stage. The authenticated config starts `npm run dev` by default; some specs require backend port 8001, fixtures and external evidence paths. Later application browser testing requires separate approval for isolated frontend/backend/fixture startup and an explicit spec list. Only then set `PLAYWRIGHT_SKIP_WEBSERVER=true` and a reviewed loopback `PLAYWRIGHT_BASE_URL`; never point a browser test at the existing website or production data.

Evidence export comes before cleanup. The future operator must also collect the package-state/asset inventories into `$ROOT/evidence`; the receipt below covers those files. Create a manifest, archive only evidence, and compare the exact source and exported archive bytes. Preserve failure evidence as well as success evidence. Cleanup is limited to the one owned disposable tree; do not remove `INPUT`, `EXPORT`, the project, or any VM. The owner-approved export and cleanup commands are:

```bash
test -z "$(find "$ROOT/evidence" -type l -print -quit)"
(cd "$ROOT" && find evidence -type f -print0 | sort -z | xargs -0 sha256sum > evidence-manifest.sha256)
tar -C "$ROOT" -czf "$ROOT/$RUN_ID-evidence.tgz" evidence evidence-manifest.sha256
test ! -e "$EXPORT/$RUN_ID-evidence.tgz"
install -m 0600 "$ROOT/$RUN_ID-evidence.tgz" "$EXPORT/$RUN_ID-evidence.tgz"
cmp -s "$ROOT/$RUN_ID-evidence.tgz" "$EXPORT/$RUN_ID-evidence.tgz"
sha256sum "$ROOT/$RUN_ID-evidence.tgz" "$EXPORT/$RUN_ID-evidence.tgz" \
  > "$EXPORT/$RUN_ID-export-receipt.sha256"
[[ "$ROOT" =~ ^/var/tmp/struvocivil-b1-frontend-[0-9a-f]{32}$ ]]
test "$(realpath -e "$ROOT")" = "$ROOT"
test "$(stat -c %u "$ROOT")" = "$(id -u)"
test "$(cat "$ROOT/.owned-run-id")" = "$RUN_ID"
test -f "$EXPORT/$RUN_ID-evidence.tgz"
test -s "$EXPORT/$RUN_ID-export-receipt.sha256"
test -z "$(findmnt -rn -o TARGET | grep -F -- "$ROOT/" || true)"
rm -rf --one-file-system -- "$ROOT"
test ! -e "$ROOT"
```

The export path, receipt hashes and cleanup command require review against the actual host before use. An interruption or failed build must leave the private evidence tree intact until export is verified. The Windows project tree and production services are outside this workflow.

## Stop conditions, approvals, and next operation

Stop on an unverified host, insufficient guest disk/RAM, missing/invalid source or signature, unknown browser ZIP digest, missing npm byte/SRI, incomplete npm cache index, unreviewed lifecycle script, OS package drift, network egress, unexpected website/backend startup, nonzero exit, timeout, or failed evidence export. Node and npm package downloads, both browser ZIP downloads, any OS package acquisition/installation, local WSL2/Ubuntu installation or VM creation, npm install-script execution, frontend build, browser launch, and any fixture/site startup **each require separate explicit owner approval at their relevant gate**. None is approved by this document.

**Exact next approved operation:** the owner must identify an *existing* suitable Ubuntu 24.04 amd64/glibc host and authorize a **read-only host preflight** (identity, isolation, disk/RAM, installed packages and network boundary), or separately approve installation of a new local Ubuntu environment. Because no usable host is currently verified, do **not** acquire binaries or run `npm ci` yet. Once a host passes, submit a concrete acquisition receipt/approval request for Node, the eight tarballs, both browser ZIPs and any missing signed OS packages; then proceed through the gates above. **Verdict: NO-GO for the isolated frontend build.**
