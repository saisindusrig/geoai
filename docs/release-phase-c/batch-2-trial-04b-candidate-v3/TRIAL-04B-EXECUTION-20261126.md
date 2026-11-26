# Trial 04B Candidate v3 — Live GCP Execution Record (26 November 2026)

## Cloud Resource & Cleanup Ledger
- **Project / Zone:** `struvocivil-918c9` / `asia-south1-a`
- **VM:** `struvocivil-b2i-20261029-04b-v3` (`id: 8573741288441378977`, `e2-standard-8`, `100 GB pd-balanced`, Ubuntu 24.04 LTS `7.0.0-1017-gcp`)
- **Network Isolation:** `--no-address` (verified `networkIP: 10.160.0.11`, no `accessConfigs` / public IP), IAP-only SSH (`35.235.240.0/20` tcp:22), deny-all ingress (`priority 65000`), `--no-service-account --no-scopes`.
- **Runtime Window:** Created `2026-11-26T14:46:38Z`, deleted `2026-11-26T15:02:34Z` (~16 minutes total).
- **Post-Deletion Verification:**
  - `gcloud compute instances list --project=struvocivil-918c9` → `Listed 0 items.`
  - `gcloud compute disks list --project=struvocivil-918c9` → `Listed 0 items.`
  - `gcloud compute firewall-rules list --project=struvocivil-918c9 --filter="name~'struvocivil-b2i-20261029-04b-v3'"` → 0 items.

## Evidence Archive
- **Archive:** `evidence-20261126/struvocivil-trial04b-v3-evidence-20261126.tar.gz`
- **SHA-256 (verified identical on VM and locally):** `fd8d91dbf216c01e90ea62e750c10fde703a4ca81d2f7068862e5c14eb2db09f`
- **Live Schedule SHA-256 (2-hour window):** `eac05fb978b0d43556c58a2bb7c66422aed68f95e914d09a93b61e9d9c64f719`

## Native Gate Results
| Gate | Result | Notes |
| :--- | :--- | :--- |
| `linux-bash-syntax-gate.sh` | **PASS** | `LINUX_BASH_SYNTAX_PASS` |
| `launch_bootstrap_v2.py --launch-approved --install-approved` | **PASS** | Cutoff timer armed; `acl.service` exited 0 in `3.011s`; `BOOTSTRAP_NATIVE_FUNCTIONAL_READY` |
| `prep_unit_gate_v3.py` | **PASS** | `prep-isolation-pass.json` recorded strict unit/namespace boundaries |
| `verify.py` (patched SHA `363f5d0e...`) | **PASS** | `PASS: 277 packages, official signature/index/package chain and exact requested pins` |
| `repair_layout.py` (2 repetitions) + `_apt` sandbox | **PASS** | `uid 42 gid 65534 groups []` |
| `apt-get update --error-on=any` | **PASS** | `apt-update.exit = 0`, `LOG_GATE_PASS` |
| `apt-get install --simulate` | **PASS** | `simulation.exit = 0` |
| `cache_closure_v04b.py` | **STOPPED (Regex Gap)** | `ValueError: unexpected Inst syntax or upgrade` on `Inst libheif-plugin-aomdec (1.17.6-1ubuntu4.9 Ubuntu:24.04/noble-updates, Ubuntu:24.04/noble-security [amd64]) []` (trailing ` []` on new package line) |
