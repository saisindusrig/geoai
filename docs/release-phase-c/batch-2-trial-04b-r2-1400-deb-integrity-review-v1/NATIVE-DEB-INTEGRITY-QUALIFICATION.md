# StruvoCivil Trial 04B R2 — DEB integrity qualification packet (review only)

**Decision: source-byte check PASS; native cache acceptance PENDING.** This packet makes no executable change and carries no schedule approval. It preserves the prior cache-closure v2 ZIP and `CACHE-CLOSURE-FIX-RESULTS.md` byte-for-byte. No cloud resource, package, service, application or billing setting was touched.

## Inputs and local result

| Input | SHA-256 |
|---|---|
| Historical cache-closure v2 ZIP | `75821589803db2cc0f4b8f07e43f8f3ad830382beeaba11039b55c5335a641c5` |
| Historical v2 result report | `032d3b0f708f96fb76a34e6a1be583a92ae7f1de6c89cab80390e38e560da1e4` |
| Pinned outer transfer payload TAR | `9d7f3aacf205b4e77b2a42160cac57415ac5afb1639b2fe167a9c9212ebef25c` |
| Captured R2 evidence TGZ | `4352d4549595c3867393b77786b948819b183dd4dc8e554fc3ee708b328b5c02` |
| Captured `simulation.log` | `360fade8740eb61d2a2380a4627431e6abeb3f3f450de5d365d5ec668bad5f1e` |
| Pinned `apt-inputs.json` | `6a7daade208534d5193735be1b020d041b3d5b3bcef2aa26bd1ab89daeb37db7` |

The completed v2 replay selected **77** new package/version pairs with no upgrades or removals. For each selected pair, this local check found exactly one cache archive record in the SHA-pinned inventory, streamed the matching regular DEB member from the SHA-pinned historical transfer TAR, and compared its actual size and SHA-256 to that record. **77/77 archived source DEBs passed; zero were missing or mismatched.** `SELECTED-77-SOURCE-DEB-INTEGRITY.json` lists every exact path, package, version, filename architecture, size and digest. The local comparison decoded `%3a` in an archive filename only to match the Debian version epoch; it did not alter any package bytes or established pin.

This proves the preserved *source archive* contains the expected bytes. It does not prove that the retired VM's APT cache held those bytes. The captured `cache-closure.json` is empty because the original parser stopped before the native cache check. The evidence TGZ contains no cached DEB payloads or successful `dpkg-deb --show` output. This Windows preparation environment has no native Ubuntu `dpkg-deb`/zstd control decoder, and no package identity was inferred from filename alone.

## Required native acceptance, only in a separately approved future trial

The already repaired `cache_closure_v04b.py` is the required validator; keep its SHA-256 `134a7b580f69d3ef05a81195939fd89840e325d151bd572fb2c253e3e76d613b` and its exact `apt-inputs.json` pin. It validates the unchanged real dpkg baseline and simulation, hashes and size-checks **all 169** pinned cache archive records in the actual `/srv` APT tree, obtains package/version/architecture from `/usr/bin/dpkg-deb --show`, and requires exactly one cached identity for every selected version. The owner must review every selected operation and signed origin separately. Do not replace these gates with the 77-entry source archive comparison.

After a *new* schedule-bound candidate, independent owner authorization, and live cutoff-first/systemd/ACL/signed-APT gates, the admitted native probe may run its existing cache-closure invocation. Preserve raw stdout, stderr, exact exit code, the 77-entry JSON output, pre/post package inventory and status hash, chrony state, signed metadata/update/simulation logs, and evidence export SHA-256. A native PASS requires exit 0, `CACHE_CLOSURE_PASS_REQUIRES_OWNER_OPERATION_REVIEW`, 77 unique operations matching the captured selection and authenticated index, all 169 actual cache records byte/size/identity verified, zero package/service drift, and intact cutoff/isolation evidence. Empty JSON, a missing exit receipt, any warning, or a failed `dpkg-deb` query is STOP.

The old R2 path `/srv/struvocivil-apt-b2i-20261030-04b-r2-1400` and 30 October 2026 14:00–16:00 IST schedule are expired. Do not run the old packet on a new VM. Any future execution needs a separately versioned schedule/path rebinding, new hashes and tests, fresh IAP/firewall/quota/resource-identity preflight, a verified gross cost within ₹500, and explicit owner approval. Service installation remains outside scope.

## Remaining blockers

1. No authenticated bytes or successful identity receipt from the retired VM's actual APT cache. The 77-source-byte result cannot close native cache acceptance retrospectively.
2. No successful native `cache-closure.json` or complete post-check package/chrony/status receipt in the supplied R2 evidence.
3. Expired schedule and pending future owner/cloud/cost admission. Native Ubuntu qualification has not been rerun.

**Verdict: READY FOR REVIEW of the source-byte evidence; BLOCKED for native acceptance or trial execution.**
