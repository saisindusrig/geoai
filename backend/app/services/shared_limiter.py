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
    from app.db.session import SessionLocal
    from app.services.sql_recovery import SQLRecoveryStore
    store=SQLRecoveryStore(SessionLocal,settings.SECURE_DATA_NAMESPACE,dict(
        budget_usd=settings.ASSISTANT_BUDGET_USD,daily_requests=settings.ASSISTANT_DAILY_REQUESTS,daily_tokens=settings.ASSISTANT_DAILY_TOKENS))
    return SQLBackedLimiter(store,settings.REDIS_URL)

def client_options(raw):
    from urllib.parse import urlsplit,unquote
    try:
        parsed=urlsplit(raw)
        if (parsed.scheme!='rediss' or not parsed.hostname or parsed.query or parsed.fragment
                or not re.fullmatch(r'/[0-9]{1,3}|',parsed.path)):
            raise ValueError()
        return dict(host=parsed.hostname,port=parsed.port or 6379,db=int(parsed.path[1:] or '0'),
                    username=unquote(parsed.username) if parsed.username else None,
                    password=unquote(parsed.password) if parsed.password else None,
                    ssl=True,ssl_cert_reqs='required',ssl_check_hostname=True,
                    socket_timeout=2,socket_connect_timeout=2,decode_responses=True,
                    single_connection_client=True,retry_on_timeout=False,retry_on_error=[])
    except (ValueError,TypeError):raise HTTPException(503,'Explicit non-overridable TLS Redis configuration required') from None

class SQLBackedLimiter:
    """A dedicated connection per operation, always closed; no pooled offset ACK.
    Startup qualification remains mandatory before runtime_limiter constructs it.
    """
    def __init__(self,store,url,client_factory=None):
        self.store,self.options,self.client_factory=store,client_options(url),client_factory
    def _call(self,operation):
        import time
        from app.services.redis_recovery_gate import RedisRecoveryGate
        if self.client_factory is None:
            from redis import Redis
            from redis.retry import Retry
            from redis.backoff import NoBackoff
            client=Redis(**self.options,retry=Retry(NoBackoff(),0))
        else:client=self.client_factory(**self.options)
        try:
            gate=RedisRecoveryGate(client,self.store.read_record,time.time)
            return operation(SharedLimiter(client,self.store.namespace,gate))
        finally:client.close()
    def increment(self,key,window_seconds):return self._call(lambda limiter:limiter.increment(key,window_seconds))
    def recovery_state(self):return self._call(lambda limiter:limiter.recovery_state())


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
