# StruvoCivil Trial 04B R3 — independent static review

**Review-only assessment, 30 October 2026.** The independent receipt reports a genuine Debian Linux GNU Bash 5.2.37 syntax pass for the exact two R3 shell files. This closes the R3 candidate's pending **Linux Bash syntax** check. It does not establish Ubuntu 24.04 runtime, APT, ACL, package integrity, cloud, cost or owner admission.

## Receipt and exact binding

The original supplied receipt at `C:\Users\ADMIN\Downloads\StruvoCivil-R3-independent-static-verification-20261030.txt` has SHA-256 `b973dfc5d069f9fc67c326f5491f19228b299a0ab88dc7c23931140fdc600be5`. A byte-identical copy is retained beside this review. Local recomputation matches every reported binding:

| Item | SHA-256 |
|---|---|
| R3 candidate ZIP | `ce81c777fba033b4a601abb86f9aa7a8bc4f62c82589229d626d4ca21dfc0812` |
| R3 readiness report | `a7ee484fe3e63e7d771736f69f93964408962de88d8dac9bfa08e7c6bd5e853b` |
| R3 candidate manifest | `b04f7ee380fc8f65983dd643753b2f54adf07c047bfd05fe6c255750068cf02a` |
| R3 schedule | `0fcc9569eedcb04b64e9b911b03092ba74da6ab7fb36b15e8355ca197d10607c` |
| `native_probe_v04b.sh` | `d2ab8f30c86db63655f176e4f4afe1814780f0c48683e75ef6fd75d454e51f62` |
| `linux-bash-syntax-gate.sh` | `6ae1a255420508adde4b87b68bde74e7d301dfe72253fbb8569d064e4c0f303d` |

The ZIP passes CRC inspection. Its 61 file members match the candidate folder byte-for-byte, and all 60 `SHA256SUMS` entries match. The independent environment reported `/bin/bash linux-bash-syntax-gate.sh` exiting 0 with `LINUX_BASH_SYNTAX_PASS`, plus 85/85 normal and 85/85 optimized Python tests with zero skips or errors. These results are independently reported; local hash binding and archive integrity were recomputed here. No native qualification was run here.

## Reproducibility dependency and remaining gates

The independent receipt notes that `test_retained_contracts.py` needs the historical `batch-2-apt-security-repair/repair_layout.py` **outside** the R3 ZIP. The local file matches its stated SHA-256 `e3c7d23744d65f595f8f84c561466a04253e90e569b254c2ee7f3798664f27c2`; the historical `batch-2-trial-04b-offline-repair-v1.zip` matches `8c38390d9a5691829a08ed0e1f98894f521100897a384009a827319d4ad97ec4`. Thus the independent test pass required a pinned external fixture. A recipient given only the R3 ZIP cannot reproduce all 85 tests. Retain and authenticate the historical fixture alongside any owner review packet, or prepare a separately versioned self-contained packet before claiming standalone test reproducibility.

**Execution remains NO-GO.** Genuine Ubuntu verification of all 169 cache DEBs and package identities, fresh cloud/IAP/firewall/quota and resource-absence preflight, gross cost evidence within ₹500, and explicit owner approval for the proposed schedule and scope remain open. The original R3 ZIP, readiness report, manifests, scripts and historical evidence were not changed. No cloud resources, packages, production systems or billing settings were touched.
