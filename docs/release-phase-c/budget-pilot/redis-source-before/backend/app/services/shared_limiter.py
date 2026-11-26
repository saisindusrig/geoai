"""Prepared Redis boundary: atomic limit + TTL + operator-owned recovery epoch.

No runtime creation/epoch bootstrap/reset. No claim that Redis snapshots give
durable counters. Qualification must establish a SQL recovery gate/epoch before
an attached client can be admitted; current runtime factory refuses admission.
"""
import hashlib
import re
from fastapi import HTTPException
from app.core.config import settings
from app.core.startup_security import enforce_qualified_dependencies

SCRIPT = '''
if redis.call('GET', KEYS[1]) ~= ARGV[1] then return {-1, -1} end
local count = redis.call('INCR', KEYS[2])
if count == 1 then redis.call('EXPIRE', KEYS[2], ARGV[2]) end
local ttl = redis.call('TTL', KEYS[2])
if ttl < 0 then return {-2, ttl} end
return {count, ttl}
'''


def runtime_limiter():
    enforce_qualified_dependencies(settings)
    raise HTTPException(503, 'Shared limiter identity and recovery are not qualified')


class SharedLimiter:
    def __init__(self, client, namespace, recovery_state):
        if not re.fullmatch(r'struvocivil_[a-z][a-z0-9_]{2,48}', namespace):
            raise HTTPException(503, 'Isolated limiter namespace is required')
        self.client, self.namespace, self.recovery_state = client, namespace, recovery_state

    def increment(self, key, window_seconds):
        if not isinstance(key, str) or not key or len(key) > 1024 or type(window_seconds) is not int or not 1 <= window_seconds <= 3600:
            raise HTTPException(503, 'Invalid shared limiter operation')
        try:
            # Must come from a future audited durable recovery admission, not a
            # user/env flag or the Redis instance being checked.
            before = self.recovery_state()
            if (not isinstance(before, dict) or before.get('admitted') is not True
                    or not re.fullmatch(r'[a-f0-9]{64}', before.get('epoch', ''))):
                raise HTTPException(503, 'Shared limiter recovery is not qualified')
            before = dict(before)  # Snapshot: callback may return a mutable dict.
            tag = '{' + self.namespace + '}'
            bucket = tag + ':rl:' + hashlib.sha256(key.encode()).hexdigest()
            result = self.client.eval(SCRIPT, 2, tag + ':recovery-epoch', bucket, before['epoch'], window_seconds)
            if (not isinstance(result, (list, tuple)) or len(result) != 2
                    or type(result[0]) is not int or type(result[1]) is not int
                    or result[0] < 1 or not 0 <= result[1] <= window_seconds
                    or self.recovery_state() != before):
                raise HTTPException(503, 'Shared limiter recovery or operation failed')
            return result[0]
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(503, 'Shared limiter unavailable; request refused') from None
