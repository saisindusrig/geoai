# Gate 2R — distributed rate-limiter readiness

24 October 2026. **Shared boundary prepared; actual Redis/recovery admission NOT QUALIFIED.** No Redis connection, namespace/epoch creation, secret read or cloud action.

`backend/app/services/shared_limiter.py` adds an explicit injected-client SharedLimiter. It consumes a trusted durable-recovery callback, not a browser/configuration ready flag. `runtime_limiter()` retains Gate 2P's hard infrastructure guard; no client/epoch is automatically created. Existing `services/rate_limit.py` selects this protected boundary before touching cached development/job Redis. Development retains its current implementation.

## Atomic request path

One Lua operation checks the operator-owned recovery epoch, increments a namespace-and-hash-scoped counter, sets TTL only on first increment, reads TTL and rejects missing/invalid expiry. Counter and epoch keys share a Redis hash tag, avoiding cross-slot behavior on a future clustered service. The script never creates/changes the recovery marker. Window is bounded to 1–3600 seconds; count/TTL replies are strictly checked. Namespace separates fresh staging; raw account/key text is hashed in counter keys. Existing account-aware login protection still HMACs normalized email with the server secret before this layer, preserving its confidentiality and independent IP behavior.

Trusted recovery state is snapshotted before the operation and reread after it. Missing admission, invalid epoch, epoch mismatch/change, script error, timeout, malformed counter or TTL returns sanitized 503 with no per-process fallback. Protected unknown scopes and disabled limiting also refuse rather than return unlimited success. Existing per-scope limits and Retry-After behavior remain. Rejected requests do not extend TTL; no arbitrary permanent lockout was added.

## Recovery is a separate security property

Redis replication/RDB snapshots are not exact durable accounting and can restore stale counters. A surviving or restored epoch alone does NOT prove continuity. The future durable callback must reside in separately qualified SQL/operator recovery state and prevent admission across instance loss, recreation, stale restore or unverified failover. It must quarantine requests for at least the longest active window or reconstruct counters with a new approved epoch, using generation/heartbeat evidence that detects rollback. The callback is **not implemented** here; tests inject synthetic state. No automatic epoch bootstrap/reset or environment escape hatch is provided.

The script's atomicity follows the intended Redis execution contract, but actual EVAL/ACL/version/TTL/failover behavior was not executed against a Redis server. Mocked replies and script inspection do not prove real Lua operation or durability. Existing development Redis pipeline remains covered by regressions; do not use those tests to claim the new production Lua was exercised on Redis.

## Future service qualification

Require dedicated NEW namespace/instance, private connectivity, TLS with certificate verification, approved AUTH/ACL secret delivery outside source/logs and no developer fallback. Scope runtime ACL to epoch GET, namespaced counters and necessary EVAL/INCR/EXPIRE/TTL commands; deny administrative FLUSH/CONFIG, arbitrary unrelated keys, shutdown and recovery-marker writes. An EVAL permission does not override Redis ACL; test exact version/managed-service capability. No secrets/clients are provisioned by this code.

Run real synthetic two-client concurrency, fixed-expiry rejection/cooldown, unknown scope, account/IP abuse, script failure, TLS/AUTH failure, outage, failover, stale snapshot, reset/recreation and durable-quarantine tests before startup qualification. Prove no accepted allowance is silently recreated. Rate limiting is not an exact AI-spending ledger; durable monetary reservation remains independently blocked. Firebase direct browser login bypasses old password endpoints and requires separately qualified provider abuse controls.

Gate 2P still blocks LIMITER_RECOVERY_NOT_QUALIFIED and all independent auth/database/storage/history requirements. Normal website limiting and launchers were not switched.
