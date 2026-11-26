# StruvoCivil Trial 04B — repair packet / proposed new schedule

**STATE: PREPARED LOCALLY, NOT LIVE-ADMITTED, NO CLOUD CHANGES.**

This repairs (a) expired 08:00 runtime schedule, (b) missing external cloud resource identity ledger and delete guards, (c) separate owner/native APT simulation authorization. It **does not** claim IAP login, exact Ubuntu staging, timer behavior, native APT execution, real cost enforcement or successful cleanup. The earlier v4 run ID and `/srv` runtime paths remain unchanged; only the schedule bindings and operator guard have changed. The old packet and its evidence are preserved. No `__pycache__` files are included in this replacement ZIP.

## Proposed absolute dates: Friday, 30 Oct 2026 (Asia/Kolkata)

| Milestone | IST | UTC |
|---|---|---|
| Earliest VM creation/start | **11:00** | 05:30Z |
| In-VM stop qualification | **12:15** | 06:45Z |
| Off-VM evidence/hash complete | **12:30** | 07:00Z |
| Begin manual cleanup | **12:45** | 07:15Z |
| Delete VM manually by | **12:55** | 07:25Z |
| Four resources absent by | **13:00** | 07:30Z |

Schedule SHA256 **`abe8afcf29c6db6abc5c4fcb8b328b0ae92502ba5ea104378696027dfb074d46`**. If any admission gate is still open at 11:00, expire this packet; do not slip timestamps or extend in place. The in-VM timer **does not delete the VM**. The sole operator is responsible for manual deletion, and ₹500 is a planning ceiling, NOT an enforced cloud budget.

## Owner decisions: exact scope

Already observed from the conversation: approval of earlier 08:00 trial's limited e2-standard-8/100 GiB/two-rule manual-only scope, maximum estimated gross ₹500 with provisional tax/contingency, and **conditional** installation of both independently hash-verified ACL DEBs `2.3.2-1build1.1` on the disposable VM only if necessary. The current 11:00 schedule and explicit **offline native APT update and simulation** are **NOT approved yet**. Old approval is not silently transferred to a changed window. No Redis/Postgres/PostGIS or application installation is allowed.

Before new resource creation, the owner must explicitly approve: "I approve StruvoCivil Trial 04B on 30 Oct 2026, 11:00–13:00 IST, the two restricted firewall rules and one isolated paid VM, conditional ACL installation, and offline APT update **plus simulation only**; ₹500 gross planning cap with provisional tax and manual cleanup by 13:00." Preserve that decision outside the VM. After approval, fill `OWNER-APPROVAL-TEMPLATE.json` (not pre-approved) and record with `operator_ledger.py admit`. The ledger checks presence and exact text of that operator-supplied receipt; it **cannot independently authenticate** the user or enforce cloud costs.

## Step 1 — Stage this ZIP in Cloud Shell, verify once (read-only)

```bash
set -euo pipefail
export CLOUDSDK_CORE_DISABLE_PROMPTS=1
ZIP="$HOME/struvocivil-trial04b-rescheduled-1100-20261030.zip"
sha256sum "$ZIP"               # compare against the accompanying printed delivery digest
unzip -t "$ZIP" | tail -2
unzip -q "$ZIP" -d "$HOME"   # only for exact trusted ZIP, after its digest matches
ROOT="$HOME/struvocivil-trial04b-rescheduled-1100-20261030"
(cd "$ROOT" && sha256sum -c SHA256SUMS)
(cd "$ROOT" && python3 -m unittest test_v4_schedule test_operator_ledger -v)
bash -n "$ROOT/native_probe_v04b.sh" "$ROOT/linux-bash-syntax-gate.sh"
```

Only the explicit named tests are the checks. Never run `native_probe_v04b.sh` on Cloud Shell.

## Step 2 — Initialize external ledger BEFORE creating anything (read-only Cloud APIs)

```bash
ROOT="$HOME/struvocivil-trial04b-rescheduled-1100-20261030"
mkdir -m 700 "$HOME/struvocivil-trial04b-operator-1100"
LEDGER="$HOME/struvocivil-trial04b-operator-1100/resources.json"
python3 "$ROOT/operator_ledger.py" init \
  --ledger "$LEDGER" --schedule "$ROOT/schedule.json" \
  --packet-sha256 "$(sha256sum "$HOME/struvocivil-trial04b-rescheduled-1100-20261030.zip" | cut -d' ' -f1)"
```

This checks **four actual 404s**, fails on 403/transport errors, and records immutable project/zone/run/schedule/packet identifiers before creation. Refuses to overwrite a partial ledger. If it says the new schedule started, **STOP and reschedule**, do not override the clock.

## Step 3 — Admit only AFTER explicit owner approval of the 11:00 schedule and native simulation

Copy and edit `OWNER-APPROVAL-TEMPLATE.json` in the private operator directory. Change `decision` from `PENDING` to `APPROVED_11_TO_13_IST_2026_10_30` and flags only after the user explicitly agrees. Then:

```bash
python3 "$ROOT/operator_ledger.py" admit \
  --ledger "$LEDGER" \
  --approval-file "$HOME/struvocivil-trial04b-operator-1100/owner-approval.json"
```

Record a timestamped copy of owner approval and the gross estimate outside the VM. Already discussed planning estimate: **₹95.82** for two hours, using an assumed 18% tax and 25% contingency; this is not a live guarantee, excludes unquantified ancillary costs, and must remain below the owner's **₹500 gross** ceiling. More up-to-date contracted charges are not independently verified.

## Step 4 — At/after 11:00 only: guarded create, record each resource, test IAP

Full command arguments remain in `CLOUD-COMMANDS-REVIEW.md`. They are **not executable authorization**. Before running them, ensure (i) schedule current and not expired, (ii) explicit approval recorded, (iii) `gcloud auth` active operator and effective firewall/security assumptions unchanged, (iv) no external IP/service account, (v) image exact name **and numeric ID** unchanged, (vi) all four names absent. Create one scoped DENY rule, then record; one scoped IAP allow, then record; one VM and disk, then record. Call this **immediately after each successful create**:

```bash
python3 "$ROOT/operator_ledger.py" record --ledger "$LEDGER"
```

After all four identities have been captured:

```bash
python3 "$ROOT/operator_ledger.py" verify --ledger "$LEDGER"
sha256sum "$LEDGER" > "$LEDGER.sha256"  # keep independent receipt off VM
```

For a partially failed create, capture whatever exists using `record` and proceed directly to guarded cleanup; never retry a partial run. Confirm IAP SSH and real sudo on isolated VM before any input transfer. Verify **live** timer properties, clock, supported systemd properties, no public IP, actual firewall action and disk autoDelete. Store IAP/OS Login evidence in the operator directory.

## Step 5 — Native input qualification: no assumptions or bypass

The source archive `transfer-payload.tar` was SHA-verified in Cloud Shell as `9d7f3aacf205b4e77b2a42160cac57415ac5afb1639b2fe167a9c9212ebef25c`. The exact verified `acl` and `libacl1` DEBs are in `~/struvocivil-acl-offline-verified/`. Those are **not automatically present inside the disposable VM**. Transfer over IAP, and do the safe nested hardlink/path validation, signed index/repository verification and fresh `/srv` staging described in `RUNBOOK.md`. The earlier 461 approved hardlinks must remain contained; avoid `tar -xf` of unreviewed member paths, never mutate originals or shared inodes. Verify pristine `SHA256SUMS.final` and separately patched verifier copy before running the launcher.

`RUNBOOK.md` includes the exact timer-first ACL launcher and isolated APT simulation-only command. **Do not execute** until VM input preparation is independently complete and the owner has admitted native APT operation. Launch has the new pinned schedule hash; any hash mismatch or remaining budget failure is STOP. No actual Redis, PG, PostGIS or application installation.

## Step 6 — Evidence export and manual cleanup (no automatic VM termination)

Complete off-VM evidence export and received SHA256 verification by **12:30**; begin cleanup **12:45**, manually delete VM by **12:55**; verify all four resources absent by **13:00**. Missing evidence cannot extend the deadlines.

Before *each* planned deletion, immediately run the appropriate read-only identity guard:

```bash
python3 "$ROOT/operator_ledger.py" guard-delete --kind vm --ledger "$LEDGER"
# THEN, only after PASS and exact intended operator action: manually delete the one VM.
python3 "$ROOT/operator_ledger.py" guard-delete --kind iap --ledger "$LEDGER"
# THEN manually delete only the matching IAP firewall rule.
python3 "$ROOT/operator_ledger.py" guard-delete --kind deny --ledger "$LEDGER"
# THEN manually delete only the matching DENY firewall rule.
```

The boot disk should auto-delete **with manual VM deletion**. If still present, recheck its recorded identity, detachment and expected status; only then `guard-delete --kind disk` and consider separately deleting the exact disk. Raw commands in `CLOUD-COMMANDS-REVIEW.md` must NEVER be used before a successful guard. At the final absence deadline:

```bash
python3 "$ROOT/operator_ledger.py" absence --ledger "$LEDGER"
sha256sum "$LEDGER" > "$LEDGER.sha256"
```

`absence` requires **four separate 404s**, and rejects authorization or transport failures. The local ledger is not immutable storage; keep a separate hash/transcript of its revisions outside the VM. Even an operator failure should trigger the earliest safe manual cleanup; never delete unverified resources by guessed names.

## Not solved by this packet

- No live resource has been created or inspected by this builder. The final VM may fail IAP, quotas or privileged Linux capabilities.
- The authoritative live staging/extraction/patch/application source hashes require verification **inside** Ubuntu; no native test was run here.
- Cost estimates are not an enforced spending limit and no second cleanup operator exists.
- Independent native application qualification and public launch remain **BLOCKED** even after Trial 04B infrastructure simulation succeeds.
