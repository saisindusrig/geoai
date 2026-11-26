# Gate 2K — in-place fresh local data preparation

24 October 2026, Asia/Calcutta. **New empty stores PREPARED and INACTIVE. Cleanup and runtime cutover BLOCKED. Public launch remains BLOCKED. Stop after Gate 2K.**

## Prepared in the original project

No project was copied or relocated. The only new data namespace is:

- `D:\layout project\.fresh-local\gate2k\application.db`: **62 application/security tables, all zero rows**. This includes users, projects, drawings/revisions/results, usage/audit records and explicit UID-link metadata. Existing ORM schema/indexes/immutable guards were reused; there are 326 triggers and 165 indexes.
- `D:\layout project\.fresh-local\gate2k\assistant-history.db`: the existing assistant tasks/accounting table definition, **zero rows**.
- `D:\layout project\.fresh-local\gate2k\private-files\cad`, `drawings`, `results`: **zero files**.

The inactive [fresh-local.profile.review.json](fresh-local.profile.review.json) records exact paths, Firebase/inference disabled, enforced auth requirement, no legacy auth, no database fallback, no seed policy and blocked startup. It is **not a drop-in `.env` file or a usable server launcher**. Normal environment files, launchers, backend authentication/ADC and running services were not changed. Google/Email login interfaces, branding, 3D tools and engineering source remain intact.

`prepare_fresh_local.py` used the existing Python environment and ORM metadata directly, without `app.main`, `init_db`, seeds, jobs or solvers. Inherited environment was cleared and dotenv loading disabled. A SQLite audit hook rejected access outside the two new database paths, and network calls were blocked. No original records were copied. The utility refuses an existing namespace, and `--check-startup` always rejects before application imports; it cannot open legacy login or silently select `backend/dev.db`.

This is a **local SQLite schema preparation**, not a PostgreSQL/PostGIS/Alembic migration qualification or full runtime isolation claim. No Alembic head was falsely stamped. Actual fresh-backend serving, restricted OS/database permissions, no-original-read enforcement and full UI/functionality acceptance remain unqualified. Do not point the normal launcher at this profile.

## Backup finding — unresolved

The owner identified `E:\backup\layout project`. It was read only; nothing was written there. The bounded comparison read **at least 62,077 files (1,203,046,978 source logical bytes)** at its last checkpoint before stopping after two confirmed content differences:

- `.gitignore`: current source 1,685 bytes; backup 1,484 bytes.
- `github-update.bat`: current source 4,731 bytes; backup 4,515 bytes.

These are not merely CRLF/LF differences. Current/backup SHA-256 values are recorded in `backup-verification.json`; contents were not executed or repaired. The scan was **not completed**, so other differences may remain. This backup is **not qualified as a complete current-folder snapshot**, and no full recovery guarantee is asserted. `backup-comparison.jsonl` and `backup-progress.json` retain partial read-only evidence.

An additional targeted check confirms **all 161 pre-existing database files exactly match the owner's backup**, recorded in `original-database-backup-comparison.json`. This protects the database comparison claim; it does not resolve full-folder/source completeness. Existing engineering files were independently checked against retained preservation manifests.

No cleanup or cutover was performed. Strictly new empty data files were prepared independently because this is non-destructive and does not change any existing store; the unresolved backup gate still blocks cleanup/cutover. The earlier preparation hold is recorded as a checkpoint in the backup evidence, not a current claim that no new stores exist.

## Exact cleanup list — still no deletion

[deletion-list-for-separate-approval.json](deletion-list-for-separate-approval.json) lists every absolute/relative file path, size and SHA-256 for the **125 Gate 2J cache files, 762,566,248 logical bytes (727.24 MiB)**. All still match their Gate 2J hashes and remain within the four documented isolated `cache` directories, without reparse ancestors. No normal `.next` tree, original asset, database or security evidence was added to the scope.

Ownership, exclusions and regeneration methods remain in [Gate 2J CLEANUP-REPORT.md](../gate-2j/CLEANUP-REPORT.md). Preserve compiled output/source/lockfiles and qualification evidence; only cache regeneration is proposed. Any future deletion needs a qualified backup, repeat process/hash checks and explicit approval of the exact list. No deletion command was run or supplied as an authorized next step.

## Tests and preservation

**Seven focused checks passed** in `fresh-tests.log`: in-place/no-copy namespace, 62 empty application tables, empty history/accounting/storage, required indexes/triggers/foreign-key definitions, inactive profile flags, blocked startup and refusal to overwrite existing stores. SQLite integrity and foreign-key checks passed. The final tests close read-only connections; the initial harmless test connection warning is retained in `initial-test-connection-warning.log`.

`preservation-comparison.json` verifies existing row/schema baselines: **10,283 original application rows and 3 history records unchanged**, including historical usage/audits; all 30 tracked application/dependency/launcher inputs unchanged. Existing source/public assets remain unchanged during Gate 2K, and all 125 cache files are intact. All 161 old database files match the owner's pre-existing backup.

Historical-baseline qualification: `github-update.bat` had already changed since Gate 2J. Its current hash was captured by the backup comparison **before** new data creation and remains unchanged. `backend/dev.db`'s raw file hash differs from the older Gate 2J byte snapshot, but matches the owner's backup exactly and its original row/schema fingerprints remain identical. Neither file was reverted or modified to force a match.

Fresh retained-manifest verification confirms **55,296 original storage and 2,090 proof entries**, 66 live schemas, 198 archive-only fingerprints and **21 solver artifacts** unchanged. The old archive's 10,269 rows plus 14 documented pre-Milestone-12 additions remain the same 10,283-row application baseline. No archive was extracted/restored or historical file overwritten.

No frontend code or production build was changed. Prior Gate 2F/2H browser/build results remain prior evidence; **a fresh website/3D interaction run against the new stores was not performed**, because the new profile intentionally cannot start. Saved engineering functionality and numerical methods were preserved, not recalculated. That functional acceptance remains a cutover prerequisite, not a passing Gate 2K claim.

## Remaining cutover requirements

1. Resolve the confirmed backup differences and complete a readable, current full-folder verification. The backup itself was not updated here. Any overwrite of that backup requires its separately authorized scope; do not silently replace it or treat this partial scan as success.
2. Review an executable fresh-local admission path before application imports, with no seeding, original DB access, inherited dotenv, development identity or legacy JWT fallback. The present blocked profile is not such a running backend. Keep live Firebase/ADC disabled until its separately approved qualification.
3. Qualify required schema/migration compatibility, no-original-read permissions and real fresh-runtime source/build/3D/security behavior with synthetic tests that leave the final stores empty. No paid inference or solver execution is part of that work.
4. Obtain explicit approval before switching the normal website to the new stores or deleting any of the 125 cache files. No original users, databases, CAD, evidence, history/accounting or Firebase identities need deletion for this preparation.

No Git commands, package installation, cloud/billing/deployment, real Firebase access, account creation/linking, paid inference or numerical execution occurred. **Stop after Gate 2K. No automatic cleanup, runtime switch or public launch.**
