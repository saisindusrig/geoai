Final local transfer admission — 28 October 2026 (Asia/Calcutta)

**PASS — TRANSFER READY. BLOCKED — genuine target capacity and Linux execution acceptance.** Nothing was transferred.

All five DEBs exist at their recorded private Windows staging paths. Their complete SHA-256 and sizes match the acquisition pins, supplemental manifest, and records reparsed directly from the stored compressed Ubuntu indexes. Stored index and signed InRelease hashes match the prior authenticated provenance. This review did not fetch metadata or rerun signature verification; it preserved the acquisition's successful signature/freshness evidence.

The five verified files total **3,068,032 bytes**. None is missing or mismatched. `acquired-packages.reconciled.json` and `presence-corrections.json` separately supersede the copied `artifact_present:false` and “file absent” fields. Those stale fields described pre-acquisition state and contradicted the later verified file fields. The original JSON, acquisition SHA256SUMS and historical evidence remain byte-identical.

The original application TAR measures **743,219,200 bytes** in this final check; SHA-256 `9d7f3aacf205b4e77b2a42160cac57415ac5afb1639b2fe167a9c9212ebef25c`. Use this measured size and hash rather than historical rounded or prose byte counts. All original file paths/hashes and the TAR contents were rechecked. Its **120 manifest entries + embedded manifest + embedded checksum file = 122 regular TAR entries**. The embedded checksum file uses LF; the loose Windows version uses CRLF. Use the embedded file after authorized extraction; do not transform payload bytes.

`transfer-plan.json` strictly allowlists **26 existing files**, totaling **751,288,139 bytes**, including the original TAR, five DEBs, authenticated metadata/provenance and separate corrections. Each entry gives its exact Windows source, byte count, SHA-256 and proposed Ubuntu, Work and Cloud Shell destination. The plan contains no gpg-home, runtime credentials, customer records, backend/dev.db or live database files. The original TAR includes the already-reviewed synthetic-only source/package allowlist. No additional files may be recursively included. The control documents `transfer-plan.json`, `DESTINATION-SHA256SUMS`, this report, `verify-destination.py` and `SHA256SUMS` must accompany a later authorized handoff as control documents, verified against their out-of-band hashes; they are not extra self-referential entries in the 26-file payload plan. The 122-entry original TAR is not rebuilt.

Disk capacity conclusion

The records contain only a **historical 40 decimal GB** budget-pilot reference, not a confirmed Batch 2 Ubuntu disk. Measured/planned regular-file content for transfer plus extracted nested payload, expanded native archives, source and wheel install content is **3,222,818,595 bytes**. This deliberately counts retained outer and inner archives plus expanded copies. A planning cap of 20 GiB for OS/native installation/other target use, plus that staged content and an 8 GiB reserve, leaves approximately **6.25 GiB additional headroom on a 40 GB filesystem before filesystem overhead**. These are conditional estimates, not an installed-size or free-space measurement. Wheel ZIP expansion does not account for block allocation or all install-time files. Base image use, native installation growth, filesystem reserves, logs and existing contents remain unmeasured. See `disk-capacity.json` for exact arithmetic.

Therefore **artifact transport fits the historical planning envelope conditionally; >=8 GiB genuinely free after installation is NOT verified**. No target allocation can be accepted from Windows hashes. An approved operator must measure available bytes on the actual writable run filesystem after all source/native packages/venv/wheels are staged and installed, immediately before suites, and during execution. Stop below 8,589,934,592 available bytes and reserve additional growth for fixtures/traces/evidence. A larger provisioned disk alone does not prove this condition. No VM/disk creation or filesystem change occurred.

Precise later transfer and verification procedure — NOT executed

1. Obtain owner authorization naming the exact destination, channel and 26-file allowlist plus control documents. Current remote availability is unverified. Use an approved authenticated channel; no transfer command was executed here. Do not transfer the entire private acquisition directory or gpg-home.
2. Establish a new private staging root, for example `/srv/struvocivil-qualification/incoming`, owned by the approved restricted account, with trusted ancestors and mode 0700. Check target free capacity before transfer. Copy each payload file exactly to its `destination_relative` beneath that root. Preserve bytes, not Windows absolute paths or ACLs. Do not overwrite previous staging paths.
3. Independently compare control-document hashes against this local SHA256SUMS via the trusted owner channel. Do not trust a checksum solely because it arrived beside untrusted bytes. At destination run the commands below. `verify-destination.py` only reads files/TAR headers and hashes; it performs no extraction, installation or application execution.

```bash
# Control documents were separately hash-verified and placed outside payload root.
python3 /approved/control/verify-destination.py \
  --plan /approved/control/transfer-plan.json \
  --root /srv/struvocivil-qualification/incoming
cd /srv/struvocivil-qualification/incoming
sha256sum --check --strict /approved/control/DESTINATION-SHA256SUMS
```

4. Only after artifact admission and separate extraction/setup authorization, validate nested source/package archive paths and their own manifests before extracting into a new restricted source directory. Never run package installer scripts automatically. Installation/native validation are separate approvals; do not mark the Linux environment candidate COMPLETE based on this report.
5. After separately authorized installation and before suites, check the exact run filesystem (replace runs path only with the approved real path):

```bash
df -B1 --output=source,size,used,avail,target /srv/struvocivil-qualification/runs
python3 -c 'import shutil; p="/srv/struvocivil-qualification/runs"; n=shutil.disk_usage(p).free; print("available_bytes",n); raise SystemExit(0 if n>=8589934592 else 1)'
```

These free-byte commands must run on the genuine target after installation; they were NOT run here. Confirm the path is the runner's writable mount, not a different filesystem or read-only systemd view.

Remaining gates: genuine Ubuntu APT installed-state dependency solving, loader/import/GIS/font/TLS verification, independent watchdog/cgroup acceptance, measured disk reserve, reviewed COMPLETE environment manifest, and separate suite/resource-cleanup authorization. Public launch and engineering certification remain blocked. Local review changed only new final-transfer preparation documents, not production code, package evidence, archives or earlier manifests. No downloads, transfers, installations, cloud changes or Linux suites occurred. Stopped after verification.
