# Batch 2 local transfer attempt — 2026-10-28T17:10:21.120861+00:00

**PASS — Windows source access and artifact integrity. BLOCKED — direct transfer (CLI unavailable).**

Fresh verification passed for all **26 original files / 751,288,139 bytes**, exact source/destination mapping, all ten final SHA256SUMS records, and all five separately pinned control documents (34937 bytes). The original 743,219,200-byte TAR has 122 regular entries; all 121 embedded checksum records and 120 manifest payload entries passed the existing read-only verifier. No protected database or engineering data was opened.

`gcloud`/`gcloud.cmd` was not found in PATH. Bounded checks also found no executable in standard per-user/Program Files Cloud SDK locations, common Scoop/Chocolatey paths and specified alternate SDK roots. This is not an exhaustive whole-drive search. Authentication could not be queried through an installed CLI; no credential files were inspected. Google's documented cloud-shell scp mechanism therefore cannot run in this environment. No SDK installation, dependency retrieval or alternative transfer channel was attempted.

- Windows source verification: **PASS — 26/26**.
- Control-document integrity: **PASS — 5/5** against independently pinned local hashes.
- Cloud Shell authenticated access / project / permissions: **BLOCKED — not inspected**.
- Cloud Shell actual capacity / quota: **BLOCKED — unmeasured**. Nominal HOME storage is documented as 5 GB, not a measured free-space result.
- Transfer count: **0/26** payloads; **0/5** controls; **0 bytes** uploaded.
- Destination size/SHA-256 verification: **0/26**; controls **0/5**.
- Exact uploaded paths: **none**.
- Proposed destination only: `$HOME/struvocivil-final-admission/incoming/<destination_relative>`; controls in `$HOME/struvocivil-final-admission/control/`.
- Remaining remote storage: **UNKNOWN**.
- Remote extras, links, ownership and partial files: **NOT INSPECTED**; no remote connection was made by this attempt.

The previous Work source-access blocker is resolved by local Windows access. The new blocker is an unavailable local Cloud SDK executable. The historical transfer_authorized:false fields are unchanged: the current owner message authorizes precisely this allowlist plus five named controls. Nothing was uploaded; this packet is locally TRANSFER READY, not remotely admitted or LINUX QUALIFIED.

`verification.json` records exact source paths, sizes and hashes for all payload/control files. `browser-upload.md` supplies the requested user-assisted alternative with read-only identity/storage preflight, private fresh directories, independently pinned controls, 26 exact UI source/destination mappings, per-file no-overwrite verification, complete destination verification and exact-tree audit. These snippets were syntax-checked locally only; they were NOT executed on Linux or against Cloud Shell. No new file in this attempt directory is added to the approved upload allowlist.

Minimum conservative pre-upload headroom in the manual procedure is **2,031,413,188 bytes**: payload + controls + one archive-sized partial/browser allowance + 512 MiB reserve. Actual HOME/filesystem/quota usage must pass before any upload, with no deletion of old evidence. At finish retain at least 512 MiB effective reserve. The later Ubuntu >=8 GiB free scratch gate remains separate and pending.

Manual action: the owner may use an already accessible authorized Cloud Shell browser session and the prepared procedure. Stop if it would require a new environment, auth/API/IAM changes, insufficient capacity, overwrite, unavailable Python or a failed security check. No further transfer authorization is needed for the exact existing scope, but expanded artifacts/channels or installing a local CLI need separate authorization.

No cloud resource changes, package installs/downloads, Cloud Shell/IAP transfers, application execution or production code changes occurred. Public launch, engineering certification and all genuine Ubuntu qualification gates remain blocked/pending. This attempt is stopped.

Sources: [official transfer mechanism](https://docs.cloud.google.com/sdk/gcloud/reference/cloud-shell/scp), [browser upload](https://docs.cloud.google.com/shell/docs/uploading-and-downloading-files), [HOME limits](https://docs.cloud.google.com/shell/docs/quotas-limits).
