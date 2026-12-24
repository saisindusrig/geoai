"""Committed PostgreSQL recovery state and existing assistant-store contract.

No runtime bootstrap, reset, inferred provider charge or cloud activation.
Operator mutations require an injected reviewed authorization boundary.
"""
import re,time,uuid,math,json,hashlib
from decimal import Decimal,ROUND_CEILING
from contextlib import contextmanager
import sqlalchemy as sa
from fastapi import HTTPException
from app.db.recovery_schema import tables
from app.services.redis_recovery_gate import RecoveryUnavailable,RedisRecoveryGate

def money(value):
    try:
        d=Decimal(str(value))
        if not d.is_finite() or d<0:raise ValueError()
        return d.quantize(Decimal('0.000000000001'),rounding=ROUND_CEILING)
    except Exception:raise HTTPException(422,'Invalid conservative spending amount') from None

class SQLRecoveryStore:
    def __init__(self,sessions,namespace,limits,*,schema=None,authorize=None,clock=time.time,operator=None,operator_sessions=None,require_admission=True):
        if not re.fullmatch(r'struvocivil_[a-z][a-z0-9_]{2,48}',namespace):raise RecoveryUnavailable('NAMESPACE')
        self.sessions,self.namespace,self.limits=sessions,namespace,limits
        self.admissions,self.events,self.tasks,self.settlements=tables(schema=schema)
        self.authorize,self.clock,self.operator=authorize,clock,operator
        self.require_admission=require_admission
        self.operator_sessions=operator_sessions

    def uncertain(self,row):
        return bool(row['status']=='INTERRUPTED' or row['payload'].get('accounting_blocked') or
            row['status']=='RUNNING' and row['started']<=self.clock()-300 or
            any(q.get('state') in ('USAGE_UNKNOWN','BOUND_EXCEEDED') or
                q.get('state')=='RESERVED' and row['status']!='RUNNING' for q in row['payload'].get('requests',[])))

    @contextmanager
    def transaction(self,operator=False):
        factory=self.operator_sessions if operator else self.sessions
        if factory is None:raise RecoveryUnavailable('OPERATOR_SESSION_REQUIRED')
        with factory() as db:
            if db.get_bind().dialect.name!='postgresql':raise RecoveryUnavailable('POSTGRES_REQUIRED')
            durability=db.execute(sa.text("SELECT current_setting('fsync'),current_setting('full_page_writes'),current_setting('synchronous_commit')")).one()
            if durability[0]!='on' or durability[1]!='on' or durability[2] not in ('on','remote_apply'):
                raise RecoveryUnavailable('DURABLE_POSTGRES_COMMIT_REQUIRED')
            # Serializes global budget, user concurrency and epoch mutations;
            # collision only reduces availability, never weakens isolation.
            db.execute(sa.text('SELECT pg_advisory_xact_lock(:key)'),{'key':int(hashlib.sha256(self.namespace.encode()).hexdigest()[:15],16)})
            try:yield db;db.commit()
            except BaseException:db.rollback();raise

    def rows(self,db):return db.execute(sa.select(self.tasks).where(self.tasks.c.namespace==self.namespace)).mappings().all()
    def owned(self,db,owner,scope):
        if not callable(self.authorize):raise HTTPException(503,'Verified account/project authorization required')
        self.authorize(db,owner,scope)
    def task(self,db,owner,task_id):
        row=db.execute(sa.select(self.tasks).where(self.tasks.c.namespace==self.namespace,self.tasks.c.id==task_id)).mappings().first()
        if not row or row['owner']!=owner:raise HTTPException(404,'Task not found')
        self.owned(db,owner,row['scope'])
        return row
    def update(self,db,row,**values):db.execute(self.tasks.update().where(self.tasks.c.namespace==self.namespace,self.tasks.c.id==row['id']).values(**values))

    def _snapshot(self,db,owner):
        rows=self.rows(db);now=self.clock();own=[r for r in rows if r['owner']==owner]
        return dict(accounted_usd=float(sum((r['reserved'] for r in rows),Decimal(0))),daily_requests=sum(r['started']>now-86400 for r in own),
            accounted_daily_tokens=sum(r['tokens'] for r in own if r['started']>now-86400),
            active_global=sum(r['status']=='RUNNING' and r['started']>now-300 for r in rows),
            active_user=sum(r['status']=='RUNNING' and r['started']>now-300 for r in own),
            recent_requests=sum(r['started']>now-60 for r in own),
            accounting_blocked=any(self.uncertain(r) for r in rows))

    def _enforce(self,db,owner,amount,tokens,new_turn):
        if self.require_admission:
            row=db.execute(sa.select(self.admissions).where(self.admissions.c.namespace==self.namespace)).mappings().first()
            if not row or row['status']!='ADMITTED' or not row['not_before']<=self.clock()<row['expires_at']:
                raise HTTPException(503,'Committed Redis recovery admission required')
        s=self._snapshot(db,owner)
        if s['accounting_blocked']:raise HTTPException(503,'ACCOUNTING_REVIEW_REQUIRED')
        if (new_turn and (s['active_global']>=2 or s['active_user'] or s['daily_requests']>=self.limits['daily_requests'] or s['recent_requests']>=10)
            or s['accounted_daily_tokens']+tokens>self.limits['daily_tokens']
            or sum((r['reserved'] for r in self.rows(db)),Decimal(0))+amount>money(self.limits['budget_usd'])):
            raise HTTPException(429,'Conservative assistant allowance exhausted')

    def reserve(self,owner,scope,task_id,model,amount,tokens,payload):
        amount=money(amount)
        if type(tokens) is not int or tokens<0 or not isinstance(task_id,str) or not 1<=len(task_id)<=128:raise HTTPException(422,'Invalid reservation')
        quotes=payload.get('requests',[])
        if (payload.get('status')!='RUNNING' or len(quotes)!=1 or quotes[0].get('state')!='RESERVED' or money(quotes[0].get('reserved_usd'))!=amount
                or quotes[0].get('tokens')!=tokens or quotes[0].get('model')!=model):raise HTTPException(422,'Reservation quote mismatch')
        with self.transaction() as db:
            self.owned(db,owner,scope)
            old=db.execute(sa.select(self.tasks).where(self.tasks.c.namespace==self.namespace,self.tasks.c.id==task_id)).mappings().first()
            if old:
                if old['owner']!=owner or old['scope']!=scope:raise HTTPException(404,'Task not found')
                if old['payload'].get('request')!=payload.get('request'):raise HTTPException(409,'Request identity conflict')
                return old['payload']
            self._enforce(db,owner,amount,tokens,True)
            db.execute(self.tasks.insert().values(namespace=self.namespace,id=task_id,owner=owner,scope=scope,started=self.clock(),status='RUNNING',model=model,reserved=amount,tokens=tokens,payload=payload))

    def history(self,owner,scope=None,*,thread_id=None,include_archived=False):
        with self.transaction() as db:
            self.owned(db,owner,scope or 0)
            rows=[r for r in self.rows(db) if r['owner']==owner and (scope is None or r['scope']==scope)]
            matched=[]
            for r in sorted(rows,key=lambda r:r['started'],reverse=True):
                payload=r['payload']
                if not include_archived and payload.get('archived'):
                    continue
                tid=payload.get('thread_id') or f"legacy-{(payload.get('request') or {}).get('project_id') or r['scope'] or 0}"
                if thread_id is not None and str(tid) != thread_id:
                    continue
                matched.append(payload)
                if len(matched)>=30:
                    break
            return matched[::-1]
    def list_threads(self,owner,scope=None,*,include_archived=False):
        with self.transaction() as db:
            self.owned(db,owner,scope or 0)
            rows=[r for r in self.rows(db) if r['owner']==owner and (scope is None or r['scope']==scope)]
            groups={}
            for r in sorted(rows,key=lambda r:r['started']):
                payload=r['payload']
                if not include_archived and payload.get('archived'):
                    continue
                tid=str(payload.get('thread_id') or f"legacy-{(payload.get('request') or {}).get('project_id') or r['scope'] or 0}")
                groups.setdefault(tid,[]).append((r,payload))
            summaries=[]
            for tid,items in groups.items():
                first_msg=str(((items[0][1].get('request') or {}).get('message')) or '').strip()
                summaries.append({
                    'thread_id':tid,'project_id':items[-1][0]['scope'],
                    'title':(first_msg[:72]+'…') if len(first_msg)>72 else (first_msg or 'Engineering Thread'),
                    'last_updated':float(items[-1][0]['started']),'turn_count':len(items),
                    'last_status':items[-1][0]['status'],'total_tokens':sum(int(it[0]['tokens'] or 0) for it in items),
                    'has_plan':False,'has_verification':False,
                })
            summaries.sort(key=lambda s:s['last_updated'],reverse=True)
            return summaries
    def archive_thread(self,owner,scope,thread_id):
        count=0
        with self.transaction() as db:
            self.owned(db,owner,scope)
            rows=[r for r in self.rows(db) if r['owner']==owner and r['scope']==scope]
            for r in rows:
                payload=dict(r['payload'])
                tid=str(payload.get('thread_id') or f"legacy-{(payload.get('request') or {}).get('project_id') or r['scope'] or 0}")
                if tid==thread_id and not payload.get('archived'):
                    payload['archived']=True;payload['archived_at']=self.clock()
                    self.update(db,r,payload=payload);count+=1
        return {'threadId':thread_id,'projectId':scope,'archivedCount':count,'accountingPreserved':True}
    def snapshot(self,owner):
        with self.transaction() as db:
            self.owned(db,owner,0)
            return self._snapshot(db,owner)
    def finish(self,owner,task_id,payload):
        if payload.get('status') not in ('RUNNING','SUCCEEDED','FAILED','CANCELLED','CANCELED','INTERRUPTED'):raise HTTPException(409,'Unsupported task state')
        with self.transaction() as db:
            row=self.task(db,owner,task_id);stored=dict(row['payload'])
            if row['status']!='RUNNING' and payload['status']=='RUNNING':raise HTTPException(409,'Terminal task cannot resume')
            # A stale caller cannot replace settled accounting or refund holds.
            stored.update({k:v for k,v in payload.items() if k not in {'requests','reserved_usd','budget_accounted_usd','accounted_tokens','accounting_blocked','request'}})
            self.update(db,row,status=payload['status'],payload=stored)
    def reserve_next(self,owner,task_id,quote,task):
        amount=money(quote['reserved_usd']);tokens=quote['tokens']
        if type(tokens) is not int or tokens<0:raise HTTPException(422,'Invalid token allowance')
        with self.transaction() as db:
            row=self.task(db,owner,task_id);stored=dict(row['payload']);quotes=list(stored.get('requests',[]))
            if quote.get('state')!='RESERVED' or quote.get('model')!=row['model']:raise HTTPException(422,'Continuation quote mismatch')
            if row['status']!='RUNNING' or len(quotes)!=1:raise HTTPException(409,'Continuation unavailable/already reserved')
            self._enforce(db,owner,amount,tokens,False);quotes.append(quote)
            total=row['reserved']+amount;stored.update(requests=quotes,reserved_usd=float(total),budget_accounted_usd=float(total))
            self.update(db,row,reserved=total,tokens=row['tokens']+tokens,payload=stored)
        task.update(stored)
    def settle(self,owner,task_id,index,usage,task,*,not_sent=False):
        from app.services.assistant.accounting import reported_accounting
        with self.transaction() as db:
            row=self.task(db,owner,task_id);stored=dict(row['payload']);quotes=[dict(q) for q in stored.get('requests',[])]
            if type(index) is not int or not 0<=index<len(quotes):raise HTTPException(409,'Unknown reserved request')
            q=quotes[index]
            if q['state']!='RESERVED':task.update(stored);return
            accounting=reported_accounting(q,usage);cost=money(q['reserved_usd']);tokens=q['tokens']
            # Refund of NOT_SENT needs independent evidence in protected staging;
            # a client boolean cannot prove the provider never received a call.
            if not_sent:raise HTTPException(503,'Audited not-sent reconciliation required')
            if accounting is None:q['state']='USAGE_UNKNOWN';stored['accounting_blocked']=True
            elif accounting['within_bound']:
                cost=money(accounting['estimated_usd']);tokens=accounting['tokens'];q.update(state='REPORTED_ESTIMATE',reported_usage=usage,estimated_usd=float(cost))
            else:
                cost=max(cost,money(accounting['estimated_usd']));tokens=max(tokens,accounting['tokens'])
                q.update(state='BOUND_EXCEEDED',reported_usage=usage,estimated_usd=accounting['estimated_usd']);stored['accounting_blocked']=True
            total=max(Decimal(0),row['reserved']-money(q['reserved_usd'])+cost)
            quotes[index]=q;stored.update(requests=quotes,reserved_usd=float(total),budget_accounted_usd=float(total),accounted_tokens=row['tokens']-q['tokens']+tokens)
            db.execute(self.settlements.insert().values(namespace=self.namespace,task_id=task_id,request_index=index,state=q['state'],accounted_usd=cost,accounted_tokens=tokens,created=self.clock()))
            self.update(db,row,reserved=total,tokens=stored['accounted_tokens'],payload=stored)
        task.update(stored)

    def reconcile_interrupted(self,limit=50):
        if type(limit) is not int or not 1<=limit<=100:raise RecoveryUnavailable('BOUNDED_RECONCILIATION_REQUIRED')
        with self.transaction() as db:
            rows=db.execute(sa.select(self.tasks).where(self.tasks.c.namespace==self.namespace,self.tasks.c.status=='RUNNING',self.tasks.c.started<=self.clock()-300).order_by(self.tasks.c.started,self.tasks.c.id).limit(limit)).mappings().all()
            for row in rows:
                payload={**row['payload'],'status':'INTERRUPTED','accounting_blocked':True,'error':'Interrupted operation; conservative hold retained for review'}
                self.update(db,row,status='INTERRUPTED',payload=payload)
            return len(rows)
    def read_record(self):
        with self.transaction() as db:
            row=db.execute(sa.select(self.admissions).where(self.admissions.c.namespace==self.namespace)).mappings().one()
            unresolved=sum(self.uncertain(r) for r in self.rows(db))
            return {**dict(row),'unresolved_reservations':int(unresolved)}

    def _operator(self,actor,evidence):
        if (self.operator_sessions is None or not isinstance(actor,str) or not 1<=len(actor)<=128
            or not callable(self.operator) or self.operator(actor) is not True
            or not isinstance(evidence,str) or not re.fullmatch('[a-f0-9]{64}',evidence)):raise RecoveryUnavailable('OPERATOR_APPROVAL_REQUIRED')
    def review_hold(self,owner,task_id,actor,evidence):
        """Audited acceptance of an UNKNOWN conservative hold; never a refund."""
        self._operator(actor,evidence)
        with self.transaction(operator=True) as db:
            row=self.task(db,owner,task_id)
            if not self.uncertain(row):raise RecoveryUnavailable('NO_UNCERTAIN_OPERATION')
            payload=dict(row['payload']);quotes=[dict(q) for q in payload.get('requests',[])]
            for q in quotes:
                if q.get('state') in ('RESERVED','USAGE_UNKNOWN','BOUND_EXCEEDED'):q['state']='CONSERVATIVE_HOLD'
            payload.update(requests=quotes,status='REVIEWED_HOLD',accounting_blocked=False)
            self.update(db,row,status='REVIEWED_HOLD',payload=payload)
            admission=db.execute(sa.select(self.admissions).where(self.admissions.c.namespace==self.namespace)).mappings().one()
            self._event(db,admission,'CONSERVATIVE_HOLD_REVIEW',actor,evidence)
    def _event(self,db,row,action,actor,evidence):
        db.execute(self.events.insert().values(id=str(uuid.uuid4()),namespace=self.namespace,epoch=row['epoch'],action=action,actor=actor,evidence_sha256=evidence,created=self.clock()))
    def begin_recovery(self,run_id,actor,evidence):
        self._operator(actor,evidence)
        if not re.fullmatch('[a-f0-9]{40}',run_id):raise RecoveryUnavailable('REDIS_IDENTITY_REQUIRED')
        with self.transaction(operator=True) as db:
            old=db.execute(sa.select(self.admissions).where(self.admissions.c.namespace==self.namespace)).mappings().first()
            row=dict(namespace=self.namespace,epoch=old['epoch'] if old else uuid.uuid4().hex+uuid.uuid4().hex,redis_run_id=run_id,status='REVIEW',
                not_before=self.clock()+3600,expires_at=self.clock()+7200,version=old['version']+1 if old else 1,evidence_sha256=evidence)
            if old:db.execute(self.admissions.update().where(self.admissions.c.namespace==self.namespace).values(**row))
            else:db.execute(self.admissions.insert().values(**row))
            self._event(db,row,'RECOVERY_REVIEW',actor,evidence)
        return row
    def admit(self,client,actor,evidence):
        self._operator(actor,evidence)
        # SQL review is already committed. No counter deletion/reset/flush.
        row=self.read_record()
        if row['status']!='REVIEW' or self.clock()<row['not_before'] or self.clock()>=row['expires_at'] or row['unresolved_reservations']:
            raise RecoveryUnavailable('RECOVERY_REVIEW_INCOMPLETE')
        key='{'+self.namespace+'}:recovery-epoch'
        if getattr(client,'_single_connection_client',False) is not True:raise RecoveryUnavailable('DEDICATED_CONNECTION_REQUIRED')
        client.set(key,row['epoch'],nx=True)
        if client.get(key)!=row['epoch']:raise RecoveryUnavailable('EPOCH_MISMATCH_NO_RESET')
        probe={**row,'status':'ADMITTED'}
        RedisRecoveryGate(client,lambda:probe,self.clock)()
        with self.transaction(operator=True) as db:
            current=db.execute(sa.select(self.admissions).where(self.admissions.c.namespace==self.namespace)).mappings().one()
            if dict(current)!={k:v for k,v in row.items() if k!='unresolved_reservations'}:raise RecoveryUnavailable('SQL_RECOVERY_CHANGED')
            if not current['not_before']<=self.clock()<current['expires_at']:raise RecoveryUnavailable('ADMISSION_EXPIRED')
            if any(self.uncertain(r) or r['status']=='RUNNING' for r in self.rows(db)):
                raise RecoveryUnavailable('RESERVATIONS_REQUIRE_REVIEW')
            db.execute(self.admissions.update().where(self.admissions.c.namespace==self.namespace).values(status='ADMITTED',version=current['version']+1))
            self._event(db,current,'ADMITTED',actor,evidence)
        RedisRecoveryGate(client,self.read_record,self.clock)()
        return self.read_record()

def runtime_store():
    from app.core.config import settings
    from app.core.startup_security import enforce_qualified_dependencies
    enforce_qualified_dependencies(settings)  # Never bypass the independent gates.
    from app.db.session import SessionLocal
    from app.services.shared_limiter import runtime_limiter
    runtime_limiter().recovery_state()  # Must validate actual Redis + SQL epoch.
    from app.db.models import User
    from app.core.project_access import require_project_access
    def authorize(db,owner,scope):
        if db.get(User,owner) is None:raise HTTPException(404,'Account unavailable')
        if scope:require_project_access(db,scope,owner,min_role='viewer')
    return SQLRecoveryStore(SessionLocal,settings.SECURE_DATA_NAMESPACE,
        dict(budget_usd=settings.ASSISTANT_BUDGET_USD,daily_requests=settings.ASSISTANT_DAILY_REQUESTS,daily_tokens=settings.ASSISTANT_DAILY_TOKENS),authorize=authorize)
