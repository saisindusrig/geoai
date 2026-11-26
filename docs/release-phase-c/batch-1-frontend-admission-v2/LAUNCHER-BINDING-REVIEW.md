# Native result binding review patch (not deployed)

The future admitted `batch1-qualification-<id>.service` launcher must invoke
`run_bound_probe()` directly as its main Python process before any suite release.
Its `systemctl_show(unit)` callback must execute
`systemctl show --property=InvocationID,ControlGroup,MainPID --value` for the
approved, hash-bound unit and parse each property by **name** (do not rely on
the order of `--value` output). Pass the resulting dictionary directly, with
no JSON/result-file arguments accepted from the operator. The wrapper checks
the actual invocation ID, MainPID, `/proc/self/cgroup`, admitted source hashes,
probe exit and complete semantic result. It creates private evidence with
raw stdout/stderr and a receipt bound to the invocation and byte hashes.

Required launcher order: verify signed packages and source admission; verify
its own systemd identity; call this wrapper; require return status
`PROBE_EVIDENCE_ACCEPTED_ONLY`; only then consider releasing the seven suites
under separate approval. A zero-exit `PENDING_GENUINE_UBUNTU` result raises
and leaves a `BLOCKED` receipt. A caller-supplied PASS JSON file is not an
input to this interface. Do not use a receipt from a previous invocation.

**Review status:** locally testable binding candidate only. The application
launcher does not yet incorporate it, and no genuine Ubuntu/systemd behavior
has been exercised. The approved launcher must additionally pin the checksum
of this adapter and its pins file, use a root-owned evidence parent, prohibit
symlinks/mount substitution, durably sync the evidence directory, and prove
timeout/interruption receipts in a disposable systemd integration test.
