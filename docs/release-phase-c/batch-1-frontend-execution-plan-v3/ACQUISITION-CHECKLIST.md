# Batch 1 exact binary acquisition checklist v3 — proposal only

No acquisition or installation is authorized here. The copied
`BINARY-INPUTS-v2.json` has SHA-256
`3dd7aa292280a888ca4affba9e20ca6891d84822d0975afc821cebfbff5ef7a6`.
It is the exact machine-readable list of every URL, version, integrity field,
browser path and 33 Linux dependency names; reject any byte or field change.

## Node and bundled npm

- **Node 24.12.0 Linux x64**: only the official
  `https://nodejs.org/download/release/v24.12.0/node-v24.12.0-linux-x64.tar.xz`.
  SHA-256 `bdebee276e58d0ef5448f3d5ac12c67daa963dd5e0a9bb621a53d1cefbc852fd`.
  The publisher lists bundled **npm 11.6.2**. Do not fetch a separate npm
  release or silently substitute a later Node minor.
- Acquire `SHASUMS256.txt.asc` from that *same versioned* Node release
  directory. Authenticate the releaser key against the Node.js release-key
  list through an independently reviewed channel, verify the OpenPGP
  signature, require the exact Linux x64 line above, then hash the archive.
  A bare TLS download or unsigned checksum page is insufficient. Record
  signer fingerprint, keyring hash, signature exit and archive size/hash.

## Eight Linux x64/glibc npm tarballs

The only approved tarball URLs and full SHA-512 SRI strings are the eight
`npm_linux_binaries` objects in `BINARY-INPUTS-v2.json`; all are under the
publisher registry host `registry.npmjs.org`. Their names and exact lock
versions are:

| Package | Version |
|---|---:|
| `@esbuild/linux-x64` | `0.27.7` |
| `@img/sharp-libvips-linux-x64` | `1.3.4` |
| `@img/sharp-linux-x64` | `0.35.5` |
| `@next/swc-linux-x64-gnu` | `16.4.2` |
| `@rollup/rollup-linux-x64-gnu` | `4.62.0` |
| `@tailwindcss/oxide-linux-x64-gnu` | `4.3.0` |
| `@unrs/resolver-binding-linux-x64-gnu` | `1.12.2` |
| `lightningcss-linux-x64-gnu` | `1.32.0` |

For each, require HTTPS origin matching the lock `resolved` URL, exact package
name/version, byte count, computed SHA-512 equal to its lock SRI and a newly
reviewed SHA-256 transfer pin. Preserve original tarballs; do not edit the
919-record lock SHA-256
`e605d53157e892817a7d06837f33547a4202982ed5afd2b8c7b0373d07c98416`.
The lock provides content integrity; it does not itself prove a publisher
signature. Record available registry signature/provenance evidence separately
and keep source trust pending if unavailable. Verify npm's offline cache index
actually resolves all Linux-applicable records before `npm ci`.

## Playwright browser revision 1228

The SRI-verified `playwright-core` 1.61.1 browser metadata and registry code
(SHA-256 `ee39bc924bc3d1bd895626c2910f1292d109bbfeeb5abd113acb45e1951cc942`
and `6be5c2ea035554e9b184b1dbc7aa5e7f1fb428dd1b5c202022858dcfae9bee27`)
select Chromium/headless shell version **149.0.7827.55**, revision **1228**.
The exact CDN URLs are in the copied binary manifest. Obtain **both** only
after separate approval. Neither ZIP's SHA-256 is present in the authenticated
local package. Leave both digest fields `null` until byte acquisition yields
independently reviewed pins and origin/transfer receipts; rehash on the Linux
target before extraction. Do not substitute the host browser, a newer
Playwright revision, or a fabricated upstream digest.

Playwright's code expects an isolated browser cache with executables under
`chromium-1228/chrome-linux64/chrome` and
`chromium_headless_shell-1228/chrome-headless-shell-linux64/chrome-headless-shell`.
The cache's `INSTALLATION_COMPLETE` marker must be genuine installation
evidence, never written merely to satisfy a presence test. Record a complete
extracted-file inventory and executable hashes. `PLAYWRIGHT_BROWSERS_PATH`
must point only to this admitted cache and `PLAYWRIGHT_CHANNEL` must be unset.

## OS package closure and approvals

Playwright's Ubuntu 24.04 x64 metadata lists **33** browser/runtime dependency
package names (12 tools/fonts and 21 Chromium libraries). The archived 277
DEBs include six names; **27** are absent from that archive. This is a
package-byte inventory, not a proof the target lacks them. On the approved
Linux host, capture `dpkg-query` installed version/architecture and loader
evidence for all 33. Any missing package requires a separately approved,
current signed-APT dependency and no-unapproved-upgrade plan. Do not run
`playwright install --with-deps` as an implicit package installer.

Owner approvals required before any fetch: source hosts and trust keys,
network/transfer route, exact acquisition scope and cost ceiling if any.
Separate approval is required for Linux package installation, npm lifecycle
scripts, browser extraction/installation and the actual isolated build.

Publisher references: [Node version archive](https://nodejs.org/en/download/archive/v24.12.0),
[Node release-signature procedure](https://github.com/nodejs/node/blob/main/README.md#verifying-binaries),
[npm lock integrity fields](https://docs.npmjs.com/cli/v6/configuring-npm/package-lock-json/),
[Playwright browser/dependency rules](https://playwright.dev/docs/browsers).
