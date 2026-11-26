"""Prepared durable recovery callback for existing SharedLimiter.

No epoch creation/reset, SQL writes, Redis connection, app import or admission
flag. SQL read_record must be wired to a reviewed persisted recovery record;
the runtime factory remains blocked. Mocked records are not recovery evidence.
"""
import re
import math
class RecoveryUnavailable(RuntimeError):pass
class RedisRecoveryGate:
    def __init__(self,client,read_record,clock):self.client,self.read_record,self.clock=client,read_record,clock
    def __call__(self):
        try:
            # WAITAOF must acknowledge the same connection's preceding EVAL.
            # A pooled client can acknowledge a different connection's offset.
            if getattr(self.client,'_single_connection_client',False) is not True:
                raise RecoveryUnavailable('DEDICATED_CONNECTION_REQUIRED')
            row=dict(self.read_record());now=self.clock()
            if (row.get('status')!='ADMITTED' or not re.fullmatch(r'[a-f0-9]{64}',row.get('epoch',''))
                or not re.fullmatch(r'[a-f0-9]{40}',row.get('redis_run_id',''))
                or type(row.get('not_before')) not in (int,float) or not 0<=row['not_before']<=now
                or not math.isfinite(row['not_before']) or not math.isfinite(now)
                or type(row.get('expires_at')) not in (int,float) or not math.isfinite(row['expires_at'])
                or not now<row['expires_at'] or row['expires_at']<=row['not_before']
                or type(row.get('unresolved_reservations')) is not int or row['unresolved_reservations']!=0):raise RecoveryUnavailable('RECOVERY_NOT_ADMITTED')
            config=self.client.config_get('appendonly','appendfsync','maxmemory-policy');server=self.client.info('server');p=self.client.info('persistence')
            if (config.get('appendonly')!='yes' or config.get('appendfsync')!='always' or config.get('maxmemory-policy')!='noeviction'
                or server.get('run_id')!=row['redis_run_id'] or p.get('aof_enabled')!=1
                or p.get('aof_last_write_status')!='ok' or p.get('aof_last_bgrewrite_status')!='ok'):
                raise RecoveryUnavailable('DURABLE_REDIS_REQUIRED')
            # Redis >=7.2: acknowledgement must follow the preceding increment.
            ack=self.client.execute_command('WAITAOF',1,0,1000)
            if not isinstance(ack,(list,tuple)) or len(ack)!=2 or type(ack[0]) is not int or ack[0]!=1:
                raise RecoveryUnavailable('DURABLE_ACK_REQUIRED')
            if self.client.info('server').get('run_id')!=row['redis_run_id']:raise RecoveryUnavailable('REDIS_RESTARTED')
            if dict(self.read_record())!=row:raise RecoveryUnavailable('RECOVERY_CHANGED')
            after=self.clock()
            if not math.isfinite(after) or not row['not_before']<=after<row['expires_at']:raise RecoveryUnavailable('ADMISSION_EXPIRED_DURING_CHECK')
            return {'admitted':True,'epoch':row['epoch']}
        except RecoveryUnavailable:raise
        except Exception:raise RecoveryUnavailable('RECOVERY_UNAVAILABLE') from None
