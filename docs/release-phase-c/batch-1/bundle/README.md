Future StruvoCivil Linux application trial — preparation only

**No Linux test has run from this bundle. Runtime results are PENDING. The sibling Batch 1 directory supplies 97 pinned/hash-verified Linux wheels and a transitive lock. Execution remains BLOCKED until native Linux loader/import and environment checks pass.** Public launch, deployment and engineering certification remain blocked.

The suite imports the original application source. It ports the existing genuine PostgreSQL harness composition, reuses `private_generated_checks.py` and `postcommit_checks.py`, applies the existing recovery SQL-role grant separation, and replaces the Windows byte fixture with actual `PrivateLocal`. No production application file is patched. A full, unmodified Alembic upgrade is a separate mandatory gate; no stamp or metadata workaround can make that gate pass.

Run only after separate approval on a disposable Ubuntu 24.04 amd64 environment, as a dedicated unprivileged account with no customer data or cloud credentials. This preparation does not authorize creating that environment. The runner never installs packages, changes services or host networking, uses sudo, or contacts cloud APIs. During a future approved run it creates its own child PostgreSQL and Redis processes on loopback; an occupied port is a blocker, never a reason to stop an existing service. Native faults and SIGKILL apply only to child PIDs held by this runner.

Target dependencies:

- Ubuntu 24.04 amd64; CPython 3.12.x and matching cp312/manylinux or py3 wheels. Exact Ubuntu Python package revision and all native library revisions must be recorded by the future operator. The current Windows Python 3.13 inventory is a reference, not a Linux lock.
- PostgreSQL **17.11**, server/client binaries at `/usr/lib/postgresql/17/bin`; PostGIS **3.6.4** extension installed for PG17. `initdb` must be executable by the restricted test user. Default test port 5547 is fixed by the existing application's synthetic selector.
- Redis **7.4.8** with TLS support at `/usr/bin/redis-server`; port 16379, no plaintext Redis listener. Earlier versions below 7.2 cannot provide WAITAOF. No existing Redis database or daemon is used.
- `/usr/bin/openssl`, `/usr/bin/strace` supporting `-yy` and syscall fault injection, and permission to trace the runner's own child. No ptrace/security setting is changed by the suite.
- Complete Python dependency closure for `backend/requirements.txt`, including pytest, redis-py, psycopg2, SQLAlchemy, Alembic, FastAPI, HTTPX, cryptography/JOSE, ReportLab, trimesh, NumPy/SciPy and GIS libraries. `requirements.linux.in` freezes direct versions observed locally; Linux-specific transitive dependencies, wheel hashes and native SONAMEs remain missing.
- Fonts usable by ReportLab, PROJ/GDAL/GEOS data and shared libraries required by the chosen Linux wheels, CA support and enough entropy for temporary test certificates. PROJ network access is disabled. No AI provider or solver is invoked.

Do not install into an existing production or pilot interpreter. On a separately approved offline host, install only into a fresh private venv using an independently completed lock:

```bash
/usr/bin/python3.12 -m venv /srv/struvocivil-qualification/venv
/srv/struvocivil-qualification/venv/bin/python -I -m pip install \
  --no-index --find-links /srv/struvocivil-qualification/wheelhouse \
  --require-hashes -r /srv/struvocivil-qualification/requirements.linux.lock
```

The Batch 1 sibling wheelhouse and hash lock, when completed, are separate artifacts. Target native validation remains mandatory; consult ../report.md and ../wheel-results.json. Produce the complete lock and wheelhouse on a matching clean Ubuntu 24.04/Python 3.12 build system before transfer; resolve Linux environment markers there, download every dependency, and record wheel SHA-256, tags, licenses and native dependencies. Do not copy Windows site-packages or treat the Windows inventory as portable. pip documents the cross-target restrictions in [pip download](https://pip.pypa.io/en/stable/cli/pip_download/). No package download or installation was performed by this preparation.

Place the extracted source at `/srv/struvocivil-qualification/source`. The account must own a **0700** `/srv/struvocivil-qualification` and **0700** scratch parent `/srv/struvocivil-qualification/runs`; all ancestors must be root- or test-user-owned with no group/world write. `/tmp`, shared mounts, symlinks and writable ancestors are unsuitable for `PrivateLocal`. The workspace supplied to `--run` must not exist. The bundle's source `.local-development` directory must also be new/private and contain no previous data. No `.env` is included or admitted.

Allow **at least 8 GiB free scratch space**, in addition to the OS, native packages, wheelhouse, installed venv and extracted source. This is a conservative planning allowance, not a measured peak. Initial PostgreSQL data/WAL, Redis AOF, traces, generated GLB/PDF files, six crash cases and retained logs all consume disk. Disk-full testing uses syscall injection in an owned child; it does not fill the host volume. Measure `du` and free bytes before/after the actual run and keep a reserve. The archive contains source and dependency specifications; the original native package archives are external artifacts listed by hash.

Exact plan command (read only; safe without Linux):

```bash
cd /srv/struvocivil-qualification/source
/srv/struvocivil-qualification/venv/bin/python -I -B scripts/linux_qualification/runner.py \
  --manifest qualification/source-manifest.json
```

Exact future execution command, only after dependency verification and separate environment approval:

```bash
cd /srv/struvocivil-qualification/source
/srv/struvocivil-qualification/venv/bin/python -I -B scripts/linux_qualification/runner.py \
  --manifest qualification/source-manifest.json --run \
  --dependency-manifest /srv/struvocivil-qualification/linux-environment.json \
  --workspace /srv/struvocivil-qualification/runs/trial-20261028-01 \
  --pg-bin /usr/lib/postgresql/17/bin --redis-bin /usr/bin/redis-server
```

The future `linux-environment.json` must have `status: "COMPLETE"`, `target: {"os":"Ubuntu 24.04","architecture":"amd64","python":"3.12"}`, `lock_sha256` for the adjacent `requirements.linux.lock`, and a `packages` array. Every entry supplies `name`, exact `version`, wheel filename under the adjacent `wheelhouse/`, and `sha256`. The runner verifies wheel/lock bytes and installed distribution versions, then runs `pip check`. The current bundle deliberately supplies no false COMPLETE manifest. Native OS package inventory and linkage verification are additional prerequisites.

Reserve **over three hours**, plus setup/diagnosis/cleanup margin, with an independently approved resource deadline. The real admission cooldown is 3600 seconds, restart/re-admission adds another 3600, and natural admission expiry adds about another hour. Accounting lease recovery uses a real 301-second age and overlaps initial cooldown. The suite never rewrites SQL admission timestamps, changes the clock, injects a fake Redis client or skips the waiting period to claim runtime acceptance. A shorter trial must report unexecuted long cases PENDING.

TLS and authentication boundaries:

- Generate an ephemeral synthetic CA/server key pair inside the private run directory. Redis requires verified server certificates/hostname plus an ACL username/password; plaintext port is disabled. Client certificates are not required in this test; this is server-authenticated TLS plus password authentication, not an mTLS claim. [Redis WAITAOF](https://redis.io/docs/latest/commands/waitaof/) acknowledges preceding writes on that connection, so the suite uses dedicated clients and checks the actual EVAL/WAITAOF path.
- `SQLBackedLimiter` runs with its default real client, not an injected factory. Its process trust anchor is the ephemeral CA via `SSL_CERT_FILE`; TLS verification is never disabled. A bad CA, wrong hostname, wrong password, cross-namespace key, forbidden administrative command and denied WAITAOF must fail.
- PostgreSQL host connections require TLS and SCRAM. Controlled test-only `PGSSLMODE=verify-full` and `PGSSLROOTCERT` are set after all ambient environment is discarded. This preserves the existing synthetic URL selector's prohibition on query parameters. [PostgreSQL libpq TLS](https://www.postgresql.org/docs/17/libpq-ssl.html) describes hostname verification. The Unix bootstrap socket is inside a 0700 directory in the fresh cluster; local trust is restricted to this synthetic cluster/OS user, never applied to host configuration.
- Application accounts, projects, files, rates and JWT secrets are synthetic. Actual project-ownership checks and original routes run unchanged. Operator and runtime SQL connections use distinct restricted logins. The test operator callback is a fixed synthetic identity; production operator identity approval, Firebase, IAM, ingress and protected runtime factories are separate blocked gates. Tests do not turn a runtime qualification flag on.

Expected evidence and results:

- `results.json` contains each suite's actual PASS/FAIL, versions and owned-child cleanup status. No suites are pre-marked PASS. `progress.json` records real wait progress. `application-http-checks.json`, `redis-runtime-checks.json`, `process-recovery-checks.json` and native `strace-*.log` contain actual assertions/syscalls/PIDs. Worker process termination uses SIGKILL after a durable boundary marker; verifier PID must differ.
- Native cases test real 0700/0600 permissions, ownership, directory descriptors/O_NOFOLLOW, file/directory symlinks, hardlinks, FIFO refusal, exclusive writes, kernel RLIMIT short writes and real fsync. `strace` injects EIO/ENOSPC only into native calls in a child; this is labelled fault injection, not power-loss evidence.
- Migration-chain success requires actual `alembic upgrade head` reaching 013. Migration 013 now validates and reuses compatible existing recovery tables. Genuine Windows PostgreSQL fresh/012 compatibility and drift-rejection checks pass. Target Linux migration execution remains PENDING; any failing chain remains FAIL. The separately reused metadata-plus-013 application setup cannot erase it.
- Domain checks compare synthetic PostGIS transforms against production pyproj helpers and persist/query synthetic rates used by production cost/timeline calculations. This is bounded domain integration, not a full engineering dataset/solver benchmark.
- Redis uses real TLS, SQL recovery admission, EVAL, TTL, WAITAOF, actual daemon SIGKILL/AOF restart, run-ID rejection, preserved epoch/data, real review cooldown and natural lease expiry. Local-only `[1,0]` acknowledgements do not establish replication or power-loss durability.
- Six independent-process cases: uncommitted/committed accounting; uncommitted file reservation; committed PENDING without bytes; partial bytes; complete bytes before publication. After SIGKILL, a fresh interpreter must show rollback or retained hold, hide incomplete files and reconcile only complete hash-bound bytes.

The runner stops every child it owns even after test failure. It retains the stopped synthetic cluster/files for private diagnosis; it does not silently delete forensic state. `context.json`, private keys, config/ACL files, database contents and raw logs may contain **synthetic secrets** and must stay private. Export only reviewed assertion JSON, sanitized version/cleanup records and hashes. Delete the dedicated private run/source data only under the separately approved environment's cleanup procedure. Do not package runtime contexts back into this source bundle.

Remaining gates: complete Linux wheel/native dependency closure; actual approved Linux execution; full migration-chain success; all seven suites passing with cleanup evidence; separate production identity/ingress/operator/factory review; and any separately scoped replication/power-loss/extended-load qualification. Public launch and engineering certification remain blocked even if this synthetic suite eventually passes.
