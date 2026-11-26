# StruvoCivil Trial 04B R3 — cutoff enforcement defect

**Disposition: DEFECT OPEN.** This is a local post-trial finding and a future-version-only repair plan. It does not patch historical R3 runtime, create a replacement timer, or approve another VM.

## Observation and evidence limit

The R3 cutoff was armed and verified before ACL bootstrap for **31 October 2026 09:45:00 UTC (15:15:00 IST)**. The archived `control/0005-cutoff-armed-before-bootstrap.json` and repeated bootstrap cutoff receipts show `LoadState=loaded`, `ActiveState=active`, `SubState=waiting`, one-second accuracy, zero randomized delay and the intended `systemctl stop` action. Their exact paths and hashes are in [R3-ARCHIVE-INDEX.tsv](R3-ARCHIVE-INDEX.tsv). The handoff and prior local review report that the timer fired on time, but the service exited **5/NOTINSTALLED** after both transient ACL and preparation units were no longer loaded. The finalized TAR **does not include the raw cutoff service journal or status-at-fire response**, so the exit-5 event is a reported observation, not independently rederived from this backup.

The archived `operator/cutoff-postfire-review.log` (indexed SHA in the TSV) was captured at **09:55:27 UTC (15:25:27 IST)**. It shows both unit names `LoadState=not-found`, `ActiveState=inactive`, `MainPID=0`, with no matching running trial services or apt/dpkg/gpgv process names. That is a read-only point-in-time quiescence observation. It does **not** show a successful stop action at 09:45 or prove absence throughout the intervening ten minutes. VM deletion later exited 1 on a 300-second API timeout; the in-VM cutoff was never a cloud deletion control.

## Design mechanism and test gap

Pinned candidate `cutoff_v2.py` SHA-256 `e393fb08c5440ff00593f7e449ed1dfd2f6535e323a9c2d4666249975bbe20b4`, `timer_command` lines 61–67, configures the timer service to run one unconditional command:

```text
/usr/bin/systemctl stop struvocivil-b2i-20261031-04b-r3-1400-acl.service struvocivil-b2i-20261031-04b-r3-1400-prep.service
```

Both trial services were transient `systemd-run` units. The archived bootstrap and preparation launcher logs report they finished successfully before work stop. If completed transient units have been unloaded, `systemctl stop` on their names returns a nonzero not-loaded result; the timer service therefore reports failure even when there is nothing left to stop. That mechanism is consistent with the reported exit 5 and later `not-found` states. It is not proof that every process was absent at the deadline.

`test_v2_guards.py::CutoffTests` covers schedule hash/budget, timer creation before launch, arming/property and target-command verification, creation failure, wrong timer properties, and evidence-persistence failure. Its `timer_run` mock always returns a loaded, active timer and loaded, inactive action; it does not execute the action or model absent target units at fire time. No R3 test asserts successful final cutoff service result plus actual PID/cgroup/process quiescence after a completed transient service has unloaded. This explains why 85/85 local tests and a correctly armed timer coexisted with the field defect.

## Future-version-only repair plan

1. In a **new, separately versioned candidate**, replace the bare multi-unit stop action with a small SHA-pinned, audit-producing cutoff helper. Bind its exact path, hash, timer unit, schedule and target unit names in a new manifest; keep the historical R3 timer and hashes untouched.
2. At fire time, capture trusted unit identity, load/active state, MainPID, control group, actual process/cgroup membership and deadline time before and after the action. Stop each loaded active target independently, then require inactive state, no member processes, and a durable receipt. For an already unloaded unit, emit `NO_ACTIVE_UNIT` only after a positive, identity-bound quiescence check; a name-only `not-found` must not hide a surviving process or cgroup.
3. Treat unreadable properties, ambiguous identity, a failed stop, PID/cgroup residue, package process still running, missing receipt, helper nonzero exit, absent timer firing or a deadline overrun as **STOP/UNKNOWN**. Never turn a nonzero systemd result into success merely by ignoring errors. Preserve the absolute work/export/cleanup deadlines and external manual cloud cleanup controls.
4. Add deterministic regression cases for both units active, one active/one unloaded, both unloaded and quiescent, unit disappearing during stop, stop failure, incorrect unit identity, unloaded unit with surviving trial process/cgroup, missing properties, timer not fired, helper failure, evidence write failure and late execution. A passing test must check the *post-fire* service result and receipt, not only preflight arming. Add a genuine Linux systemd transient-unit test in a disposable, separately approved environment before any future trial admission.

**Current acceptance:** timer arming is supported by raw archived receipts; cutoff enforcement success is **BLOCKED**. Obtain and authenticate the original journal/status-at-fire record for the R3 history. No replacement timer, cloud action, package installation or application change was performed in this review.
