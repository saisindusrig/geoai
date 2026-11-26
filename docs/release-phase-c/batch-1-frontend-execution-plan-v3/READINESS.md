# Batch 1 frontend execution preparation v3 — local review

**1 November 2026 IST. Review-only. No acquisition, install, website,
browser, build, service or cloud trial was run.**

## Baseline and change

The unchanged frontend admission v2 ZIP remains SHA-256
`8904cf5928a90f48af771e081959c98c5e34771eacbc120e495847b2fae26d2e`;
its 22-entry `SHA256SUMS` remains
`de816dbe2e8742428af50a4431fc1aa486a313a8651adf425ff0dd4c77a6ee96`.
The original v2 native adapter and binary manifest remain pinned at
`ec8b4106cc20f13da5f22cd53bf216f17280f7c7949b7cd3a4507ddc40193e01`
and `3dd7aa292280a888ca4affba9e20ca6891d84822d0975afc821cebfbff5ef7a6`.
The v2 packet verifier passed; the copied acquisition manifest matched v2
byte-for-byte. No v2 file was edited.

The v2 binding instructions combined `systemctl show --value` with parsing
properties by name. `--value` removes those names. The separate
`systemctl_identity_v3.py` callback now requests named properties, parses
without order assumptions and rejects invalid/missing output. The
`INTEGRATION-PATCH-REVIEW.md` splice is not active. Local parser tests passed
**13/13 normal and 13/13 optimized**; four separate binding tests passed
**4/4 normal and 4/4 optimized**. No genuine systemd fixture was available.

## Exact acquisition and target separation

The SHA-pinned `BINARY-INPUTS-v2.json` copy lists Node 24.12.0/npm 11.6.2,
eight missing Linux npm tarballs and both Playwright revision-1228 URLs.
`ACQUISITION-CHECKLIST.md` defines official sources and future cryptographic
receipts. Node release signature/key provenance and its archive bytes remain
unverified locally. Each npm package must match lock SHA-512 SRI. Browser ZIP
SHA-256 values remain **unknown**; no publisher hash was invented. Do not
promote observed download hashes without separately reviewed origin and
transfer evidence.

Of 919 lock records, **803 apply** to Ubuntu amd64/glibc and **116 are
platform-inapplicable optional**. The eight missing Linux tarballs are in
the applicable set; 115 other absent tarballs are for other platforms. Four
applicable install-script packages require code review and approval before
offline `npm ci`. The 33 named Playwright Linux OS dependencies have only
six names in the archived DEB set; target installed state and 27 other
package sources remain pending. The authenticated frontend `prebuild` also
requires the backend catalogue from the pinned Batch 1 application archive;
that member's exact SHA-256 was verified locally and is included in the
future isolated-tree plan.

## Linux host and execution boundary

The local WSL inventory has **no installed distributions**; Docker/Podman
commands and VirtualBox manager are absent. Hyper-V VM inventory is not
readable with current permission. Thus an existing accessible Ubuntu 24.04
amd64/glibc host has not been verified. No VM or container was started.

`ISOLATED-LINUX-BUILD-ACCEPTANCE.md` gives the gated future source transfer,
offline `npm ci`, catalogue/Cesium verification, production build, lint and
browser-binary smoke sequence. Playwright's config otherwise starts `npm run
dev`; the future browser-test stage must set `PLAYWRIGHT_SKIP_WEBSERVER=true`
and use separately approved isolated frontend/backend fixtures. Some existing
specs hardcode backend loopback port 8001 and write files outside frontend,
so a blanket full E2E run is not admitted by this packet.

## Remaining blockers and owner approvals

1. Owner approval to acquire and transfer Node, eight npm tarballs, two
   browser ZIPs and any missing signed OS packages. Verify Node's OpenPGP
   release manifest and each npm SRI; establish and review both browser ZIP
   hashes before target use. No acquisition was made.
2. Identify and authorize an existing genuine isolated Ubuntu 24.04 host, or
   separately propose a new one with its own resource/cost approval. Check
   CPU architecture, glibc, available disk, package inventory, current signed
   APT, repository/key freshness and no unapproved upgrades.
3. Approve the four applicable npm lifecycle scripts, offline `npm ci`, the
   isolated production build and evidence retention. No install or build was
   run, so all runtime outcomes remain PENDING.
4. Separately approve any isolated site/backend/fixture startup and a
   reviewed browser spec list. Browser binary smoke and app browser tests
   remain PENDING.
5. Bind and hash-admit the reviewed parser in the future launcher, then prove
   actual systemd unit output and cgroup/PID identity on disposable Ubuntu.
   The v2 adapter's timeout/interruption receipts, root-owned evidence
   parent and durable directory write remain unresolved. Do not activate it.

**Decision: NO-GO for acquisition or Linux execution without those separate
approvals and prerequisite evidence. READY FOR OWNER REVIEW of this local
execution plan and parsing correction.**
