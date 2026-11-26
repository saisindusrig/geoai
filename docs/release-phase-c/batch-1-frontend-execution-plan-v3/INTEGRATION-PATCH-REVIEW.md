# Reviewed systemd identity integration correction v3

This is a separate review patch; the v2 launcher binding document and native
adapter remain byte-for-byte unchanged. The v2 document's instruction to run
`systemctl show --property=InvocationID,ControlGroup,MainPID --value` and then
parse fields **by name** is contradictory: systemd's `--value` removes the
names and `=` signs. The v3 callback in `systemctl_identity_v3.py` uses:

```text
systemctl show --no-pager --all --property=InvocationID,ControlGroup,MainPID batch1-qualification-<id>.service
```

The request is one argv vector with no shell. It rejects a bad unit name,
nonzero exit, timeout, malformed output, duplicate/unknown/missing/empty
properties, invalid invocation ID, nonpositive/noncanonical PID, and foreign
cgroup. It parses `name=value` records in any order and passes the resulting
dictionary to the unchanged v2 `run_bound_probe(systemctl_show=...)` callback.
This follows [systemd's `systemctl --value` definition](https://www.freedesktop.org/software/systemd/man/259/systemctl.html).

**Future launcher splice, review only:**

```python
from systemctl_identity_v3 import read_identity
from native_invocation_gate_v2 import run_bound_probe

# Only inside the approved transient unit's MainPID, after package/source
# admission and before any application suite release:
receipt = run_bound_probe(private_new_evidence_dir,
                          unit=approved_current_unit,
                          systemctl_show=read_identity)
if receipt["semantic"]["status"] != "PROBE_EVIDENCE_ACCEPTED_ONLY":
    raise RuntimeError("native evidence rejected")
```

At deployment, authenticate SHA-256 of this parser, v2 native adapter
`ec8b4106cc20f13da5f22cd53bf216f17280f7c7949b7cd3a4507ddc40193e01`,
v2 binding pins, the launcher and approved unit definition in one admission
manifest. Do not load this review file as live code or allow an operator to
submit a PASS JSON path. Unit `InvocationID`, MainPID and cgroup must be read
from the same currently running service. Preserve the raw named `show` output,
command exit and invocation receipt for audit.

**Remaining integration gaps:** No genuine Ubuntu `systemctl show` fixture
was captured; unit naming and cgroup path require disposable systemd proof.
The unchanged v2 adapter still lacks durable timeout/interruption receipts,
root-owned evidence-parent enforcement and directory `fsync`. Those require
a separately admitted implementation before launcher activation. No launcher
was changed or activated in this packet.
