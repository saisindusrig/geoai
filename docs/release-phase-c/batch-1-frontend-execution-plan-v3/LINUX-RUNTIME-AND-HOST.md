# Linux-target dependency and host assessment

**Target:** isolated Ubuntu 24.04 amd64/glibc. No local Linux build was run.

The authenticated lock has 919 nonroot records. Filtering its `os`, `cpu`
and `libc` selectors for the target yields **803 applicable** and **116
platform-inapplicable optional** records; none of the 116 is required on
Linux x64/glibc. The optional Windows ia32 `@img/sharp-win32-ia32` Node
`^20.9.0` engine conflict is therefore outside the target. Node 24.12.0/npm
11.6.2 satisfies the engine ranges of all 803 applicable records. The v2
review found **796/919** exact tarballs in the local cache: 795 target
applicable and one inapplicable. **Eight target-applicable Linux binary
tarballs** are absent; the other 115 absent tarballs are optional for other
platforms. Do not acquire those 115 solely to satisfy a raw 919 count.

Four applicable lock entries declare install scripts: `@firebase/util`,
`@grpc/proto-loader`'s `protobufjs`, `esbuild` and `unrs-resolver`. Their
SRI-pinned scripts must be inspected and separately admitted before `npm ci`;
the two `fsevents` install-script entries are macOS-only optional packages.
An offline flag alone does not make an unreviewed lifecycle script safe.

The runtime also needs the **33** named Playwright Ubuntu dependencies in
`BINARY-INPUTS-v2.json`, exact Node/npm bytes, the eight npm binaries and
the revision-1228 browser cache. Only six of the 33 browser package names
occur in the archived DEB set; target installed state is unknown. Signed
APT provenance, current freshness, exact versions, loader resolution and no
unapproved upgrades remain target gates.

The frontend's `prebuild` invokes `scripts/sync-asset-catalogue.js`, which
reads `../backend/app/core/asset-types.json`. The frontend-only archive
cannot run it alone. The **authenticated Batch 1 application source v1**
archive SHA-256
`c33c2dbb6127d58539767e732aeaa167b2547cbc5fd59bd12b4c868d836bac7a`
provides that member, 166,081 bytes, SHA-256
`76b59357ea1257732bbf21ac5615c95c1b83cd3c54600a10b477c4940dcc4cd9`.
Its internal source manifest SHA-256 is
`31bbbe5b11177c9ab657744d3d1147e39629d9f7020554044222460167770bde`.
Extract it beside the frontend archive only after both archives pass their
existing verifier. Never copy the live backend file into the build tree.

## Existing isolated Linux availability

- `wsl --list --verbose` (read-only, outside sandbox): **no installed WSL
  distributions**.
- `docker` and `podman`: command absent. VirtualBox program directory has
  only `ExtensionPacks`; `VBoxManage.exe` is absent. No local container or
  VirtualBox Linux guest was verified.
- `Get-VM` is available but Hyper-V returned **required permission denied**.
  Its VM inventory remains unknown. No host was started or changed.
- Git Bash and Windows Node are not genuine Ubuntu/glibc build evidence.

**Conclusion:** No currently accessible isolated Ubuntu 24.04 amd64/glibc
environment is verified for the build. A pre-existing authorized host may
be proposed by the owner, but its identity, isolation, package state and
cost/permission boundaries must first be proven. This packet does not request
or authorize a new VM or cloud resource.
