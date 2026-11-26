StruvoCivil future Linux application trial — 28 October 2026

**BLOCKED for offline execution. Suite/source bundle prepared for review; every Linux runtime result remains PENDING.**

Prepared seven executable suites: native PrivateLocal; full Alembic chain; genuine PostgreSQL/PostGIS domain and accounting integration; SQL-role restrictions; original application HTTP/publication checks using native files; six SIGKILL/separate-interpreter recovery cases; and genuine TLS Redis/SQL admission, EVAL, WAITAOF, epochs, outage/AOF restart, real cooldown and lease expiry. Runtime acceptance uses no mocked Redis or SQLite. Explicit fault injection is labelled in the filesystem/publication/commit tests.

The bundle contains allowlisted production backend source/resources/migrations, reusable existing PostgreSQL harness/check sources, the new Linux runner/worker suites, prior evidence references and dependency specifications. It includes no `.env`, dev.db, user files, production credentials, runtime contexts, database files, venv or Windows binaries. Source and archive member manifests verify exact bytes. Existing native package archives remain separate inputs, with archive and individual DEB hashes listed in `external-artifacts.json`.

Safe checks actually executed on Windows:

- **PASS:** 10 preparation tests, including syntax, manifest corruption/traversal/protected-file denial, incomplete dependency rejection, default plan-only behavior and owned-process control inspection.
- **PASS:** 81 existing offline backend tests; five passing subtests. Two existing HTTP tests skipped because this was the restricted offline runner, not an HTTP/Linux trial. Actual JUnit: `../application-qualification/offline-gt2az2bn/results.xml`; local output: `local-backend-regression.log`.
- **PASS:** previous source manifest and all 83 entries in the previous evidence manifest still match. Original application behavior/source and earlier evidence files are unchanged.
- **PASS (packaging only):** allowlisted archive bytes re-read and verified against member hashes. See `bundle-verification.json` and `SHA256SUMS` for final counts, archive size and digest.
- **PENDING:** all Linux, real Redis, native syscall and new separate-process acceptance tests. No Linux service or process-recovery scenario was executed during preparation. No cloud/service/network configuration, installation or deployment occurred.

Missing dependencies/gates:

1. Complete Ubuntu 24.04/Python 3.12 wheelhouse, hashed transitive lock and COMPLETE `linux-environment.json`. Current `requirements.linux.in` is a direct-version candidate from Windows; Windows inventory is not a Linux lock. Every package must match its wheel identity/ABI/platform and installed version, satisfy application requirements, and pass `pip check`.
2. Verified PostgreSQL 17.11/PostGIS 3.6.4/Redis 7.4.8 TLS binaries, native shared-library/data/font closure, exact Ubuntu Python/OpenSSL/strace revisions and child ptrace/injection permission. Existing infrastructure archives do not establish the expanded application dependency closure.
3. Separately approved disposable Linux environment, dedicated restricted account, trusted private source/scratch paths, unused local test ports and enough disk. Reserve at least 8 GiB scratch in addition to OS/dependencies/source, and over three hours plus margin for real clocks and cleanup. No VM creation is authorized or attempted by this package.
4. Actual execution of all seven suites. Fresh-chain source inspection identifies a likely migration 001/013 recovery-table collision. The suite deliberately does not modify, stamp or bypass that chain. Resolve any resulting failure only through a separately reviewed targeted change.
5. Separate protected-runtime identity/ingress/operator/factory review, and any further load/replication/power-loss scope. Synthetic integration success cannot approve public launch or engineering certification.

Exact future commands are in `README.md`; the source archive expects its manifest at `qualification/source-manifest.json`. The default command only verifies source and prints PENDING. `--run` requires Linux, a verified complete dependency manifest and an explicit fresh workspace. No missing dependency is silently installed or replaced.

Preservation and scope: only new suite/bundle documents and test code were added. Existing application, original test harnesses, frontend, pilot and production configuration were not edited. Synthetic test output was added in a fresh directory; previous evidence remains intact. The offline bundle is intentionally **not represented as dependency-complete or runtime-qualified**.
