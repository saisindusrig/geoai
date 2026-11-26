# StruvoCivil Trial 04B v4 — independent Linux syntax evidence review

30 October 2026 IST. **Verdict: BLOCKED for Trial 04B execution.** The independent report closes the Linux Bash syntax evidence gap for the exact current v4 shell bytes. It does not establish Ubuntu 24.04 runtime, systemd, ACL or APT behavior. Owner admission, cloud checks, gross cost and native authorization remain pending. No VM, cloud setting, package, live service or production system was changed.

## Evidence and exact matching

The original user-supplied report at `C:/Users/ADMIN/Downloads/StruvoCivil_Trial04B_v4_Linux_Syntax_Verification_20261030.json` is 2,199 bytes, SHA-256 `816019aab5bebeed8c62c693af1cd7e955af97e7bdfd3d1a2d26a85abf3e6150`. A byte-identical copy is retained beside this assessment as `independent-linux-syntax-report.json`. The report says inspection occurred at **2026-10-29 19:30:24.877254 UTC** in a Linux x86_64 container with **GNU Bash 5.2.37(1)-release**. It records `/bin/bash -n` exit 0, empty stderr and zero CR/NUL bytes for both scripts. This is a report of an independent check, not a Linux check rerun by this workstation.

| File | Reported SHA-256 | Current candidate SHA-256 | Result |
|---|---|---|---|
| `linux-bash-syntax-gate.sh` | `6ae1a255420508adde4b87b68bde74e7d301dfe72253fbb8569d064e4c0f303d` | same | MATCH |
| `native_probe_v04b.sh` | `cfc10cda0b78103bf91b85bb06c731d508b4277f91280fa3686adaeb8adc211d` | same | MATCH |

All six reported key hashes match the current candidate: `READINESS.md` `e68d4e7367ab8bfd65dbf8327607a8460934f130682f9ff3c48db24f6b2797fb`; `candidate-manifest-v4.json` `9088ede01c7e8fabd9f16b24b59b03332a1b46afa7f9eee1e431dd287127297a`; `SHA256SUMS` `c4d2fe43b48d5736684e9d88759b0827efc60201d268c05d0e0147461a7c726f`; `schedule.json` `3ffcd2f0e527ed85c58bb8ca13691dfe3e9ed5792446c7569add10e0bf7fe350`; plus the native probe and launcher (`b4b5d5b00543a234a122cb3d5c49af00987068a49cd9cb182d711a79b0431499`). Each current shell script still has zero CR/NUL bytes.

The referenced original v4 ZIP is present at `D:/layout project/docs/release-phase-c/batch-2-trial-04b-candidate-v4-manual-draft.zip`, 144,511 bytes. Its SHA-256 is exactly the report's `40eb226fb493dab9ab075d1645792cb15417005a18e6aa2471279d378512a14c`; ZIP CRC passes. All **44/44** internal SHA256SUMS entries match ZIP contents, and all **45/45** ZIP files, including SHA256SUMS, match current candidate files byte-for-byte. The current candidate's 43 manifest records and 44 SHA256SUMS lines also pass local size/hash/coverage checks. This binds the report's script hashes and packet hashes to the current candidate. Co-packaged checksums establish consistency; independent provenance still depends on trusted delivery/admission of the report digest.

The candidate's prior local record remains **326 Python test executions, zero failures, zero skips** in normal and optimized modes, with **93/93 historical preservation checks passed**. Those tests were not rerun for this read-only evidence review because no candidate bytes changed. The v4 ZIP, candidate directory, prior readiness report, historical v3 packet and Trial 03 evidence remain unchanged; this assessment is a separately hashed companion.

## Readiness status and remaining gates

**Resolved technical evidence gap:** genuine Linux Bash 5.2.37 syntax passes for the exact two v4 shell-script hashes above. This verifies parseability only. It is not native Ubuntu qualification or a claim that the preparation unit, ACL installation, named `_apt` access, chrony preservation, signed offline APT update, root-fallback rejection, simulation or cache closure succeeded.

**Still blocking admission/execution:** current `asia-south1-a` VM/vCPU/disk quota and capacity; selected immutable Ubuntu 24.04 amd64 image ID; exact existing network/subnet; effective target-scoped IAP-only SSH firewall and OS Login/IAP permissions; an account-specific **gross INR estimate including taxes and contingency <=₹500** before credits; owner acceptance of the sole-operator manual cleanup exposure and exact resource ledger; authenticated admission of the v4 packet and this companion; and separate approval for any cloud creation, transfer and ACL installation if needed. The workstation had no `gcloud` command, and read-only console access was unavailable in the preceding review, so those cloud facts remain unverified.

The proposed manual-only window is **30 October 2026 02:00–04:00 IST**: work stop 03:15, off-VM evidence hash 03:30, cleanup start 03:45, manual VM deletion 03:55, all four resources absent 04:00. It is **not approved**. If any preflight gate remains open at 02:00 IST, the schedule expires and needs a separately versioned, newly hashed proposal; no deadline extension or late creation. The in-VM cutoff does not automatically delete the VM.

**Final verdict: BLOCKED.** Linux syntax evidence is accepted for these exact bytes; cloud readiness, cost, owner authorization and future native Ubuntu acceptance are unresolved. Trial 04B has not started.
