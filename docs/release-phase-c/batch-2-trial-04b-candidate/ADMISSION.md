# Trial 04B candidate v1 — not execution authorization

This directory is a NEW candidate, not an amendment to historical manifests.
`SHA256SUMS` covers its payload and `candidate-manifest.json`; transmit the digest
of SHA256SUMS through the owner's independent trusted channel. Verify all sizes,
hashes, exact names and no extra files/symlinks before transfer and again at target.
The manifest is an allowlist, not its own trust anchor. Local evidence files are
retained locally; only manifest records with a target path are target inputs.

The owner supplied these previously authenticated pins in this chat on 2026-10-29:

| Package | Version / architecture | SHA-256 |
|---|---|---|
| acl | 2.3.2-1build1.1 / amd64 | 0beec20d005bb4b3138ac9c99ab7c10a06acaf1ea1ad4e10ad760e56561edd58 |
| libacl1 | 2.3.2-1build1.1 / amd64 | f2bfd3f8f00413d5f1f04fc723063803c56ac0f1e0efae3bc41f2d7276972ec3 |

Require installed libacl1 at that exact version and fully installed libc6 >= 2.38.
Do not install libacl1 or libc6. Mismatch is STOP, even if the approved libacl1 DEB
is available. ACL is the only package the bootstrap can install. An already fully
installed matching ACL is a no-op; any other ACL version/architecture is STOP.
Residual config-only/not-installed records are reported separately and stopped;
partial/unpacked/half-configured/triggers-pending/reinstreq states cannot be waived.
Read the whole successful dpkg inventory: query failure is never treated as absence.

The bootstrap is reconstructed from requirements. Its local tests are not proof
of equivalence to Trial 03. Retrieve these source files READ ONLY, without a VM or
resource change, and preserve/hash them as a separate admission before execution:

- `/home/geoaiplan/struvocivil-b2i-20261029-03/acl-native.sh`
- `/home/geoaiplan/struvocivil-b2i-20261029-03/acl-native-v2.sh`
- `/home/geoaiplan/struvocivil-acl-offline-verified/SHA256SUMS` and authentication proof.

Compare candidate checks against v2, review differences, reissue a new candidate
version if needed. Never overwrite this candidate's pins after owner admission.
The ACL DEB was not present in the searched local project; its digest here is an
owner-provided trust anchor, not a newly independently verified repository result.
The libacl1 pin also matches the existing apt-inputs inventory.

The historical outer archive, native archive, 26-file payload, verifier overlay,
repair manifest and SHA256SUMS remain immutable. Original archive/source manifests
must pass BEFORE patching only the separate native-verify-04b working copy. Apply
the historical admitted patch_verifier.py to that copy and require output hash
363f5d0e031d2f92ef02dd4966254f2eb7dec4cf89a3ce57d3a0de9b3bd698a6.
Do not run prepare_repository.py against native-input: its regeneration changes
the source bytes that the repair inventory intentionally authenticates.

No script here retrieves packages or creates infrastructure. Future native runs
require admitted candidate hashes, retrieved bootstrap review, approved immutable
Ubuntu image ID, resource/cost approval, named cleanup operator acceptance and
absolute deadlines. `--install-approved` is not authorization by itself: it may
only be used after separate explicit approval for this exact ACL operation.
No service package installation is in Trial 04B scope.
