# StruvoCivil Trial 04B — final hardening review

29 October 2026. **READY FOR OWNER APPROVAL** of candidate v3 admission. The independent review reports real Linux x86_64 GNU Bash 5.2.37 `/bin/bash -n` passes for both exact shell-script hashes. Local Git for Windows Bash checking remains supplemental. No Trial 04B execution, cloud operation, package installation, spending authorization, production access or native qualification occurred.

A separately versioned [candidate v3](docs/release-phase-c/batch-2-trial-04b-candidate-v3/) contains the corrections. Its [runbook](docs/release-phase-c/batch-2-trial-04b-candidate-v3/RUNBOOK.md) is the future procedure. The candidate v3 manifest and SHA256SUMS are new; candidate v2 and every established pin are unchanged. The current readiness report is included as a separately hashed companion record in the v3 approval packet. RUNBOOK.md lines 1 and 48 now identify v3 and candidate-manifest-v3.json; no other RUNBOOK lines changed.

## Findings and correction

1. V2 `native_probe_v04b.sh` had 145 CRLF endings. V3 converts the complete script to LF and contains no CR byte. The new byte-level regression scans **all `.sh` files in v3** and rejects CRLF or bare CR. `linux-bash-syntax-gate.sh` requires `uname -s = Linux` and invokes `/bin/bash -n` for every shell script. The independent Linux review reports this gate passed for both scripts with zero CR/NUL bytes. Its source is `C:/Users/ADMIN/Downloads/struvocivil-trial04b-v3-linux-review.txt`, SHA-256 `eea8e30de6e15457701edad0d068d9a9e23ba0f99f185d85917cb3eb9be714b8`. The reviewed shell hashes match the current local files. The review also reports 21/21 pre-correction SHA256SUMS entries passed. After the two RUNBOOK corrections, the manifest and checksum records were regenerated locally; this revised packet has not been independently Linux rechecked.
2. V2 printed systemd properties without enforcing the preparation unit boundary. V3 runs `prep_unit_gate_v3.py` immediately after creating the private evidence directory and before repository staging, signature checks, APT update or simulation. It reads the **actual** `systemctl show` output and checks exact loaded/active unit, Bash MainPID, `/system.slice/<unit>` cgroup membership, root identity, PrivateNetwork/PrivateTmp/ProtectHome, ProtectSystem=strict, ReadWritePaths=/srv, NoNewPrivileges, Delegate=no, KillMode=control-group, SendSIGKILL, 30-minute runtime, 30-second stop, exact working directory and a private loopback-only network namespace. Missing, malformed, duplicate, unavailable or wrong values fail closed. Raw systemctl and interface stdout/stderr remain in the evidence directory even when validation fails; no repository/APT command can proceed.
3. The approval packet includes this current report through `candidate-manifest-v3.json` as a **companion** with its own SHA-256. The v3 `SHA256SUMS` covers its manifest and packet files. The SHA256SUMS digest must reach the owner through an independent trusted channel. A co-delivered manifest alone does not establish provenance.

## Test and syntax evidence

`local-tests-v3.json` records exact commands, interpreter, stdout/stderr and exits. Normal and optimized runs passed:

| Suite | Normal | Optimized | Executions | Failures/errors | Skips |
|---|---:|---:|---:|---:|---:|
| Historical APT repair | 15 | 15 | 30 | 0 | 0 |
| Historical installation rehearsal | 7 | 7 | 14 | 0 | 0 |
| Candidate v1 | 9 | 9 | 18 | 0 | 0 |
| Candidate v2 | 39 | 39 | 78 | 0 | 0 |
| Candidate v3 | 45 | 45 | 90 | 0 | 0 |
| **Total** | **115** | **115** | **230** | **0** | **0** |

V3 adds six focused tests: LF-only shell bytes; gate ordering before repository/APT work; valid unit; every missing/wrong required property; wrong PID/cgroup/namespace/interfaces; malformed/duplicate systemd output. The 39 inherited candidate tests also pass unchanged in v3. All are local mocks/static checks, not native isolation or ACL acceptance. Supplemental Git Bash syntax checks passed, and Python sources compile. The independent real Linux Bash 5.2.37 syntax result is **PASS for the unchanged executable shell scripts**. `linux-review-admission.json` records the report digest, scope and matched script hashes. Native Ubuntu systemd, ACL and APT qualification remains PENDING.

## Source hashes and preservation

| Source | SHA-256 |
|---|---|
| Trial 03 recovered bootstrap archive | `38cff68fd88795a8efc1b8bcec160ad1e92f55be169928787a8c4ce01e29fcc8` |
| Original `acl-native-v2.sh` | `09d18c44fe4e95e60c1e4f0a196d201fbc59628db91e40892ac0b2682d54780b` |
| Recovered package SHA256SUMS | `d8fa7f86b33aea2e72c65b2ae835112f3761560356705d5b90114a83a6e325f5` |
| Exact approved ACL DEB | `0beec20d005bb4b3138ac9c99ab7c10a06acaf1ea1ad4e10ad760e56561edd58` |
| Exact approved libacl1 DEB | `f2bfd3f8f00413d5f1f04fc723063803c56ac0f1e0efae3bc41f2d7276972ec3` |
| Original outer transfer archive | `9d7f3aacf205b4e77b2a42160cac57415ac5afb1639b2fe167a9c9212ebef25c` |
| V3 LF native probe | `eb46758b3e153455bbe21a0162a6b525e6764bfd843d0a8e901d0f2f00b629d5` |
| V3 preparation isolation gate | `e6e27d905424d85b808590933d9d8f0a7f405d10bac76b14050e57505570d896` |
| V3 Linux syntax gate | `6ae1a255420508adde4b87b68bde74e7d301dfe72253fbb8569d064e4c0f303d` |
| V3 proposed schedule | `d5c522f601b52385a7d157b527bd35328eaed8d261475dd776a3aa61bfc2e33f` |

`preservation-verification.json` rehashes **62 historical and v1/v2 files** against `preservation-baseline.json`; all match. The previous root report is preserved byte-for-byte in `TRIAL-04B-READINESS.pre-v3.md`, and earlier report snapshots and historical manifests retain their original hashes. The authenticated package archive, recovered Trial 03 evidence and signed pins were not modified. New v3 paths use `/srv/struvocivil-approved-04b-v3`, run/unit prefix `struvocivil-b2i-20261029-04b-v3`, v3 APT tree and v3 schedule hash consistently. The archived source-path comparator remains exact by design.

## Admission sequence and remaining blockers

The Linux syntax blocker is closed for the unchanged executable scripts by the independent report. The owner must now admit the regenerated v3 SHA256SUMS/manifest/report hashes, exact signed offline package bytes/provenance, immutable Ubuntu image and resource/transfer scope, current gross cost/tax cap, named primary/backup cleanup operators, absolute schedule and independent deletion backstop. Exact ACL installation, if missing, needs separate approval; service installation and seven application suites remain excluded.

V3 retains v2's full package inventory, clean-absence detection, exact hashes/dependency checks, chrony and `_apt` functional gates, absolute cutoff before ACL work, signed five-source offline APT update, root-fallback rejection, real-status simulation and cache closure. The preparation gate adds an earlier fail-closed unit check. Any failed property, namespace, metadata, hash, package/chrony/ACL, warning, timeout or missing evidence stops the run. Preserve diagnostics; never relax protections, retry into a partial tree, remove `--simulate`, install an unapproved service or reset deadlines. Cleanup is limited to exact authorized trial resources after external ledger identity checks; evidence is exported and SHA-verified before normal deletion. The proposed two-hour resource estimate and fixed deadlines remain in RUNBOOK.md; no price or spending cap was invented.

**Final verdict: READY FOR OWNER APPROVAL.** The independent Linux syntax gate passed for the unchanged shell scripts. Owner admission and authorization, plus native Ubuntu systemd/ACL/APT qualification, remain pending. Trial 04B has not started.
