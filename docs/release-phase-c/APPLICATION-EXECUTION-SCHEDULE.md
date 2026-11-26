# Batch 1 application execution schedule proposal — 31 October 2026

**Unapproved relative schedule.** No calendar date, VM, host identity, spending or absolute time is authorized. `T0` means the future owner-approved start **after** a separate signed resource/cost packet, target preflight and an independently verified cutoff control. This application qualification cannot fit R4 v3's ≤10-minute dummy window or two-hour horizon.

The archived runner declares a hard minimum of **11,101 seconds = 3 h 5 min 1 s**, from three real ~3600-second Redis phases and a 301-second lease. Its seven suite alarms total **14,280 seconds = 3 h 58 min**; startup has a further 300-second alarm, making the test-process planning ceiling **14,580 seconds = 4 h 3 min**. These alarms are process bounds, not guaranteed cleanup or export time.

| Phase | Maximum allocation | Relative deadline | Required stop/evidence |
|---|---:|---:|---|
| Cutoff/identity gate and isolated setup | 90 min | `T0 + 1 h 30 min` | Arm/verify external cutoff **before** any trial work. Check source/wheel/OS hashes, signed origins, exact versions, UID/paths, ≥8 GiB additional scratch, ports 5547/16379 free, imports and environment manifest. Abort before suites on any gap. |
| Seven native suites including startup | 243 min | `T0 + 5 h 33 min` | Seven actual results, raw exits/PIDs/versions and progress. Preserve FAIL/PENDING; never compress real waits. Stop initiation if remaining time cannot cover test, export and cleanup. |
| Bounded diagnosis / receipt review | 30 min | `T0 + 6 h 03 min` | Classify failures without rerunning long cases or changing host packages. |
| Sanitized evidence export and received-hash check | 45 min | `T0 + 6 h 48 min` | Copy only reviewed evidence; hash source and received bytes, exclude `context.json`, keys, private PG/Redis data and synthetic secrets. Export failure is NO-GO. |
| Identity-guarded process/resource cleanup | 45 min | `T0 + 7 h 33 min` | Confirm owned PIDs/process starts/cgroups before stop, verify child termination, delete only approved exact resource IDs, obtain final absence receipts. |
| Emergency margin to hard cutoff | 30 min | `T0 + 8 h 03 min` | Independently armed hard stop remains live; if normal cleanup misses its deadline, invoke approved recovery, preserve failure receipts and verify absence. |

The **minimum useful allocation is 8 h 03 min from T0**, with cleanup expected by T0+7 h 33 min and a hard boundary at T0+8 h 03 min. This is a planning envelope, not a guarantee; setup or diagnosis that exceeds its slot must cause a stop, not a silent deadline extension. A future packet must convert every offset to immutable UTC and IST timestamps, bind the schedule hash to launcher/cutoff/evidence/cleanup instructions, and receive separate owner approval. Gross cost including taxes, quota, access, VM image/boot identity and deletion controls must be verified for that exact window. No earlier Trial 04B schedule or resource identity carries over.

**Preflight blockers:** signed native service/OS graph, actual target loader/import/data/font closure, a cutoff capable of this application duration, independent evidence export and cleanup plan, exact owner-approved resource and gross-cost ceiling. Frontend build and protected runtime admission need separate schedules. No application trial was started.
