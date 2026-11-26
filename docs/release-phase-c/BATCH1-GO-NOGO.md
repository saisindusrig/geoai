# Batch 1 application preflight — GO/NO-GO

**31 October 2026. NO-GO for native application qualification or release. GO for review of the local preflight evidence only.**

| Status | Finding |
|---|---|
| **Verified PASS locally** | Corrected migration 013 byte identity/static reuse guard; 496-member safe archive; 484/484 manifest hashes; 458/458 backend/frontend live comparisons; 97/97 wheel bytes/lock/identity/CRC; 357/357 static ELF dynamic records; archived plan-only runner; 10/10 archived preparation tests; 10/10 local auth-contract tests. |
| **Expected fail-closed result** | Live qualification harness differs in five files from the authenticated archive, so the live runner refuses the archived manifest. Use only the selected archived set on a future target. |
| **Local test unavailable** | Migration unit import failed in this Windows Python 3.13 environment because Alembic is absent. No package was installed; the prior Windows PG17.11 migration assertions remain historical evidence, not a new PASS. |
| **Pending native checks** | Signed exact PostgreSQL 17.11/PostGIS 3.6.4/Redis 7.4.8 and OS package closure; 11 target-provided ELF SONAMEs, symbol versions and SciPy absolute RUNPATH; PROJ/GDAL/GEOS data, fonts, loader/import/pip checks; full migration and seven genuine Ubuntu suites. |
| **Execution blockers** | No owner-approved ≥8 h 03 min application window, duration-capable cutoff, exact resource/cost/identity packet or export/identity-guarded cleanup receipts. Existing R4 dummy-systemd control is shorter and is not an application admission. |
| **Separate gates** | Frontend lock/source/build/browser pack, protected identity/ingress/factory acceptance, engineering standards and independent structural sign-off. |

Sources and exact pins: [preflight](BATCH1-APPLICATION-PREFLIGHT.md), [native gaps](BATCH1-NATIVE-DEPENDENCY-GAPS.md), [schedule](APPLICATION-EXECUTION-SCHEDULE.md). Batch 1 archive SHA-256 `23a3a9c91bb85b11d8e3259ebc11c8d2e85bbc64ada694bf497598f54772be1e`; source manifest `cce35b53044a691d921d2519dc70056a41bb09eb938545d63eb0a97c011328fd`; wheel lock `288aa4e43e05779f20a59d53009dcf449b582c26f1c707d3ea54986778fd8dd1`. The preflight changed only these four new reports; historical R3/R4/Batch 1 artifacts remain untouched.
