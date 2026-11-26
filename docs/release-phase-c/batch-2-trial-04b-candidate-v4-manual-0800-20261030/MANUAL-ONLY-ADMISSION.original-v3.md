# StruvoCivil Trial 04B — manual-only cleanup candidate

**NOT YET ADMITTED OR EXECUTED. No cloud resources have been created by this artifact.**

The owner explicitly prefers manual cleanup, without automatic VM deletion. This is a safety downgrade from the previous fixed cloud-DELETE runbook and is a **new, separately versioned candidate**. The original v3 packet remains immutable.

## Proposed fixed operational deadlines (IST, 30 October 2026)

- Start (if all preflight gates pass): **00:30**
- In-VM timer stops qualification work: **01:45**
- Export/verify evidence: **02:00**
- Start manual cleanup: **02:15**
- Manually delete exact VM by **02:25**
- Independently verify VM, boot disk and 2 owned firewall rules are all absent by **02:30**

Only the VM **boot disk attachment** may use `autoDelete=true` when manually deleting VM. Do **not** pass cloud instance auto-termination flags. This does NOT provide unattended VM charge protection. If the terminal/network closes, the owner or specifically authorized backup MUST reconnect promptly and complete cleanup; otherwise charges may continue. A billing budget alert is not a guaranteed cap.

## Strict boundaries

- Approved **gross** amount, before credits and including taxes: **₹500**; approval does not enforce a technical billing limit. Confirm current gross estimate and any additional resources before creation.
- The SHA-pinned `vm_delete` field persists solely because the unchanged signed internal cutoff schema expects it; it now denotes **manual VM deletion deadline**, not an auto DELETE mechanism.
- Keep **in-VM absolute work-stop timer and systemd restrictions**; do not remove other safety gates, network protections or `--simulate` for APT.
- All package/install privileges remain separate: exact acl/libacl1 on disposable VM only if expressly approved; no Redis/Postgres/PostGIS actual install under Trial 04B.
- Before creating resources, approve the change in cleanup risk, identify primary and (if available) backup operator, capture expected resource settings, verify cloud active state and image ID, record exact numeric resource IDs and firewall targets, then create only the approved resources.
- At cleanup, independently re-describe each owned resource and compare project, zone, numeric ID, tags and creation times to the external ledger. Delete only those matching the ledger. A missing resource must be confirmed NOT_FOUND; command/network failure is not proof of deletion.
- If the listed work-start/deadline becomes impractical, **stop and create a new SHA-pinned schedule**. No implicit extension, no retry on partially created resources.

## Changes compared with original v3

Changed: schedule.json; native_probe_v04b.sh (only two occurrences of the schedule SHA); test_v2_guards.py (mock timer expectation); RUNBOOK.md; regenerated candidate-manifest-v3.json/SHA256SUMS; added this addendum. Executable security logic is unchanged.
Original schedule SHA: `d5c522f601b52385a7d157b527bd35328eaed8d261475dd776a3aa61bfc2e33f`
Manual-only schedule SHA: `a176003e46375d821fe2292f6edd18e012c4c40f4f90915ae3a78a5c7ce568a7`

The original candidate's historical local-test claims and Linux static-syntax review are retained as historical evidence only. This modification needs new admission and owner acceptance before any paid cloud operation.
