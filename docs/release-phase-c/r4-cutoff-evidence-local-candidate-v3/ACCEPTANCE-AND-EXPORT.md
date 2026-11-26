# R4 v3 objective acceptance and evidence export contract

## Local candidate acceptance

- Historical R3, R4 v1 and R4 v2 pins match before/after; the v3 ZIP has only allowlisted regular members with Unix `0600` metadata and all `SHA256SUMS` entries verify.
- Both normal and optimized offline tests pass, including timer-first ordering, sealed registration, ACL-first and receipt-gated prep release, interruption recovery, bad receipts, unavailable systemd properties, survivors, late cutoffs, controller PID reuse and cleanup failure. Python AST parsing passes. This is synthetic evidence only.

## Future disposable Ubuntu acceptance

1. Owner-signed scope and SHA-pinned new schedule, boot/image identity, exact run/resource names, runtime code manifest, config/binding/workload JSON and absolute export/cleanup budgets are verified before launching. Admission must explicitly distinguish `dummy_control_only` from genuine `qualification`.
2. The actual timer is waiting at the exact UTC cutoff and its parsed `ExecStart` equals the approved helper argv. The timer arm exit, raw stdout/stderr/properties and fsynced receipt are archived before worker creation. Any unparseable native serialization is failure, not assumed equivalence.
3. Two transient services have actual invocation IDs, MainPIDs, start ticks and cgroups recorded before work. Both live properties match the sealed registry. The ACL gate is first; prep gate follows an independently verified functional ACL readiness receipt in qualification mode. An installed package alone is insufficient.
4. Each `systemd-run --wait` process has a raw exit, stderr/stdout, exact unit identity and journal. The actual service Result/ExecMainCode/ExecMainStatus must show success/0. Missing or unloaded properties before verification require a new validated mechanism and block admission under this candidate.
5. The cutoff service itself fires no later than the approved maximum lateness, exits 0, writes an fsynced `CUTOFF_QUIESCENCE_PASS` receipt, and proves empty recursive cgroups and no surviving registered/run processes. The exact controller exemption must have the same PID, start tick and cgroup. Local timer and worker cleanup must be independently verified; a failed cleanup is NO-GO.
6. For any later full qualification, separately verify all 169 cache DEB sizes, SHA-256 and `dpkg-deb` identities, signed repository metadata/key/freshness and selected origins, chrony and zero package drift, plus the application dependency/restart tests in the inherited R4 evidence and application plans. The dummy control test supplies none of these results.

## Export checklist

- Admission JSON and approval signature, source archive/manifest/checksum files, extraction inventory with uid/mode/inode and hashes, approved schedule/config/binding/plan/workload JSON, VM image numeric ID and boot ID.
- Every numbered coordinator command and receipt file; raw timer/action `systemctl show`; timer arm argv/exit/stdout/stderr; both fragments, registry SHA sidecar, release tickets, unit show and journals, ACL functional receipt and actual package/chrony evidence when qualification mode is authorized.
- Cutoff helper receipt and hash, helper service show/journal/exit, pre/post unit states, recursive `cgroup.procs`, bounded `/proc` scan and controller identity evidence; local cleanup commands and post states.
- Source/received evidence bundle hashes from separate machines, manifest of missing evidence, raw exact-resource deletion outputs and final identity-bound absent responses, with UTC timestamps and operator sign-off. Export failure or missing cleanup evidence remains NO-GO even if local controls report success.
