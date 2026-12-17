"""Owner-scoped assistant history and durable conservative spending reservations.

Separate operational store: never migrates or writes engineering databases.
SQLite transactions serialize reservations across local workers; restart retains
unknown-cost reservations. Protected mode dispatches to the SQL backend only
after independent startup/recovery qualification; no old records are imported.
A killed request's lease expires after five minutes.
"""
import json
import sqlite3
import time
from functools import wraps
from pathlib import Path
from contextlib import contextmanager
from decimal import Decimal,ROUND_CEILING
from fastapi import HTTPException
from app.core.config import settings
from app.core.startup_security import enforce_qualified_dependencies


def _money(*values):
    value=sum((Decimal(str(v)) for v in values),Decimal(0))
    return float(max(Decimal(0),value).quantize(Decimal('0.000000000001'),rounding=ROUND_CEILING))


class _PgRow:
    def __init__(self, row, keys):
        self._row = row
        self._keys = list(keys)
        self._map = dict(zip(self._keys, row))

    def __getitem__(self, key):
        if isinstance(key, int):
            return self._row[key]
        return self._map[key]


class _PgResult:
    def __init__(self, rows, keys=()):
        self._rows = [_PgRow(r, keys) for r in rows]

    def __iter__(self):
        return iter(self._rows)

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._rows[0] if self._rows else None


class _PgConnection:
    """Minimal sqlite3-compatible wrapper over SQLAlchemy PostgreSQL Session."""

    def __init__(self, session):
        self._session = session

    def execute(self, sql: str, params: tuple | list = ()):
        import sqlalchemy as sa

        stripped = sql.strip()
        if stripped.upper().startswith("BEGIN IMMEDIATE"):
            self._session.execute(sa.text("SELECT pg_advisory_xact_lock(918273645)"))
            return _PgResult([])
        pg_sql = (
            stripped.replace("FROM tasks", "FROM assistant_history_tasks")
            .replace("INTO tasks", "INTO assistant_history_tasks")
            .replace("UPDATE tasks", "UPDATE assistant_history_tasks")
            .replace("TABLE IF NOT EXISTS tasks", "TABLE IF NOT EXISTS assistant_history_tasks")
            .replace(
                "json_extract(payload,'$.accounting_blocked')=1",
                "(payload::jsonb->>'accounting_blocked') IN ('1','true')",
            )
            .replace("started REAL", "started DOUBLE PRECISION")
            .replace("reserved REAL", "reserved DOUBLE PRECISION")
        )
        bind_params = {}
        if params:
            parts = pg_sql.split("?")
            rebuilt = []
            for idx, part in enumerate(parts[:-1]):
                key = f"p{idx}"
                rebuilt.append(f"{part}:{key}")
                bind_params[key] = params[idx]
            rebuilt.append(parts[-1])
            pg_sql = "".join(rebuilt)
        res = self._session.execute(sa.text(pg_sql), bind_params)
        if res.returns_rows:
            return _PgResult(res.fetchall(), res.keys())
        return _PgResult([])


def _touch_activity(payload: dict) -> None:
    if isinstance(payload, dict):
        payload["last_activity_at"] = time.time()


def _is_stale_running(row_started: float, value: dict, now: float) -> bool:
    started_val = float(row_started or 0)
    if started_val <= 0:
        return True
    last_active = value.get("last_activity_at") if isinstance(value, dict) else None
    if isinstance(last_active, (int, float)) and float(last_active) > 0:
        return (now - float(last_active) > 600) or (now - started_val > 1800)
    return started_val < (now - 300)


@contextmanager
def connection():
    enforce_qualified_dependencies(settings)
    if str(settings.DATABASE_URL).startswith("postgresql"):
        from app.db.session import IS_POSTGRES, SessionLocal

        if IS_POSTGRES:
            session = SessionLocal()
            db = _PgConnection(session)
            try:
                db.execute(
                    "CREATE TABLE IF NOT EXISTS tasks (id TEXT PRIMARY KEY, owner INTEGER NOT NULL, scope INTEGER NOT NULL, started REAL NOT NULL, status TEXT NOT NULL, model TEXT NOT NULL, reserved REAL NOT NULL, tokens INTEGER NOT NULL, payload TEXT NOT NULL)"
                )
                db.execute("BEGIN IMMEDIATE")
                now = time.time()
                for row in db.execute(
                    "SELECT id,started,payload FROM tasks WHERE status='RUNNING' AND started<?",
                    (now - 300,),
                ).fetchall():
                    value = json.loads(row["payload"])
                    if not _is_stale_running(row["started"], value, now):
                        continue
                    value["status"] = "INTERRUPTED"
                    value["error"] = "Previous request interrupted. Reservation retained; retry requires a new explicit request."
                    db.execute("UPDATE tasks SET status=?,payload=? WHERE id=?", ("INTERRUPTED", json.dumps(value), row["id"]))
                yield db
                session.commit()
            except BaseException:
                session.rollback()
                raise
            finally:
                session.close()
            return

    db_path = Path(settings.ASSISTANT_HISTORY_DB)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(db_path), timeout=5)
    db.row_factory = sqlite3.Row
    try:
        db.execute('CREATE TABLE IF NOT EXISTS tasks (id TEXT PRIMARY KEY, owner INTEGER NOT NULL, scope INTEGER NOT NULL, started REAL NOT NULL, status TEXT NOT NULL, model TEXT NOT NULL, reserved REAL NOT NULL, tokens INTEGER NOT NULL, payload TEXT NOT NULL)')
        db.execute('BEGIN IMMEDIATE')
        now = time.time()
        for row in db.execute("SELECT id,started,payload FROM tasks WHERE status='RUNNING' AND started<?", (now - 300,)).fetchall():
            value=json.loads(row['payload'])
            if not _is_stale_running(row['started'], value, now):
                continue
            value['status']='INTERRUPTED'
            value['error']='Previous request interrupted. Reservation retained; retry requires a new explicit request.'
            db.execute('UPDATE tasks SET status=?,payload=? WHERE id=?', ('INTERRUPTED',json.dumps(value),row['id']))
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def delete_project_history(owner: int, scope: int) -> None:
    """Remove persisted assistant history when a project is deleted so reused IDs start clean."""
    with connection() as db:
        db.execute('DELETE FROM tasks WHERE owner=? AND scope=?', (owner, scope))


def _resolved_thread_id(payload: dict, row_scope: int | None = None) -> str:
    tid = payload.get('thread_id')
    if isinstance(tid, str) and tid.strip():
        return tid.strip()[:64]
    req = payload.get('request') if isinstance(payload.get('request'), dict) else {}
    sc = req.get('project_id') if req.get('project_id') is not None else (row_scope or 0)
    return f'legacy-{sc or 0}'


def _thread_title(tasks_for_thread: list[dict]) -> str:
    for task in reversed(tasks_for_thread):
        for ev in task.get('events') or []:
            if isinstance(ev, dict):
                res = ev.get('result') if ev.get('type') == 'tool_result' else ev.get('plan')
                if isinstance(res, dict) and res.get('kind') == 'engineering_plan' and isinstance(res.get('title'), str) and res['title'].strip():
                    return res['title'].strip()[:80]
    first = tasks_for_thread[0] if tasks_for_thread else {}
    req = first.get('request') if isinstance(first.get('request'), dict) else {}
    msg = str(req.get('message') or '').strip()
    if msg:
        return (msg[:72] + '…') if len(msg) > 72 else msg
    return 'Engineering Thread'


def history(owner, scope=None, *, thread_id=None, include_archived=False):
    with connection() as db:
        query='SELECT scope, payload FROM tasks WHERE owner=? AND scope>=0'
        args=(owner,)
        if scope is not None:
            query+=' AND scope=?';args=(owner,scope)
        rows = db.execute(query+' ORDER BY started DESC LIMIT 150', args).fetchall()
        matched=[]
        for row in rows:
            payload=json.loads(row['payload'])
            if not include_archived and payload.get('archived'):
                continue
            if thread_id is not None and _resolved_thread_id(payload, row['scope']) != thread_id:
                continue
            matched.append(payload)
            if len(matched) >= 30:
                break
        return matched[::-1]


def list_threads(owner, scope=None, *, include_archived=False):
    with connection() as db:
        query='SELECT id, scope, started, status, tokens, payload FROM tasks WHERE owner=? AND scope>=0'
        args=(owner,)
        if scope is not None:
            query+=' AND scope=?';args=(owner,scope)
        rows = db.execute(query+' ORDER BY started ASC', args).fetchall()
        groups: dict[str, list[tuple[dict, int, float, str, int]]] = {}
        for row in rows:
            payload=json.loads(row['payload'])
            if not include_archived and payload.get('archived'):
                continue
            tid = _resolved_thread_id(payload, row['scope'])
            groups.setdefault(tid, []).append((payload, int(row['scope']), float(row['started']), str(row['status']), int(row['tokens'] or 0)))
        summaries=[]
        for tid, items in groups.items():
            payloads=[it[0] for it in items]
            has_plan=any(
                isinstance(ev, dict) and ((ev.get('type') == 'engineering_plan') or (ev.get('type') == 'tool_result' and ev.get('ok') and isinstance(ev.get('result'), dict) and ev['result'].get('kind') == 'engineering_plan'))
                for p in payloads for ev in (p.get('events') or [])
            )
            has_ver=any(
                isinstance(ev, dict) and ((ev.get('type') == 'verification_report') or (ev.get('type') == 'tool_result' and ev.get('ok') and isinstance(ev.get('result'), dict) and ev['result'].get('kind') in ('universal_blueprint_simulation', 'universal_structure_synthesized')))
                for p in payloads for ev in (p.get('events') or [])
            )
            summaries.append({
                'thread_id': tid,
                'project_id': items[-1][1],
                'title': _thread_title(payloads),
                'last_updated': items[-1][2],
                'turn_count': len(items),
                'last_status': items[-1][3],
                'total_tokens': sum(it[4] for it in items),
                'has_plan': has_plan,
                'has_verification': has_ver,
            })
        summaries.sort(key=lambda s: s['last_updated'], reverse=True)
        return summaries


def archive_thread(owner: int, scope: int, thread_id: str) -> dict:
    """Soft-archive a thread inside payload JSON without deleting accounting rows or altering reservations."""
    now = time.time()
    archived_count = 0
    with connection() as db:
        rows = db.execute('SELECT id, scope, payload FROM tasks WHERE owner=? AND scope=?', (owner, scope)).fetchall()
        for row in rows:
            payload = json.loads(row['payload'])
            if _resolved_thread_id(payload, row['scope']) != thread_id:
                continue
            if not payload.get('archived'):
                payload['archived'] = True
                payload['archived_at'] = now
                db.execute('UPDATE tasks SET payload=? WHERE id=? AND owner=?', (json.dumps(payload), row['id'], owner))
                archived_count += 1
    return {'threadId': thread_id, 'projectId': scope, 'archivedCount': archived_count, 'accountingPreserved': True}


def reserve(owner, scope, task_id, model, amount, tokens, payload):
    now = time.time()
    with connection() as db:
        old = db.execute('SELECT * FROM tasks WHERE id=?', (task_id,)).fetchone()
        if old:
            if old['owner'] != owner or old['scope'] != scope:
                raise HTTPException(404, 'Task not found')
            if json.loads(old['payload'])['request'] != payload['request']:
                raise HTTPException(409, 'Request identity already used with different context')
            return json.loads(old['payload'])
        _enforce(db,owner,amount,tokens,new_turn=True)
        db.execute('INSERT INTO tasks VALUES (?,?,?,?,?,?,?,?,?)', (task_id,owner,scope,now,'RUNNING',model,amount,tokens,json.dumps(payload)))
    return None


def finish(owner, task_id, payload):
    # Accounting columns are changed only by atomic reservation/settlement below.
    _touch_activity(payload)
    with connection() as db:
        db.execute('UPDATE tasks SET status=?, payload=? WHERE id=? AND owner=?', (payload['status'],json.dumps(payload),task_id,owner))


def _snapshot(db,owner):
    now=time.time()
    daily=db.execute('SELECT COUNT(*), COALESCE(SUM(tokens),0) FROM tasks WHERE owner=? AND started>?',(owner,now-86400)).fetchone()
    spent=sum((Decimal(str(r[0])) for r in db.execute('SELECT reserved FROM tasks')),Decimal(0))
    return {'accounted_usd':float(spent),'daily_requests':daily[0],'accounted_daily_tokens':daily[1],
            'active_global':db.execute("SELECT COUNT(*) FROM tasks WHERE status='RUNNING' AND started>?",(now-300,)).fetchone()[0],
            'active_user':db.execute("SELECT COUNT(*) FROM tasks WHERE owner=? AND status='RUNNING' AND started>?",(owner,now-300)).fetchone()[0],
            'recent_requests':db.execute('SELECT COUNT(*) FROM tasks WHERE owner=? AND started>?',(owner,now-60)).fetchone()[0],
            'accounting_blocked':bool(db.execute("SELECT EXISTS(SELECT 1 FROM tasks WHERE json_extract(payload,'$.accounting_blocked')=1)").fetchone()[0])}


def snapshot(owner):
    with connection() as db:
        return _snapshot(db,owner)


def _enforce(db,owner,amount,tokens,*,new_turn):
    if settings.is_gemini_local_unlimited:
        return
    state=_snapshot(db,owner)
    code=None
    if state['accounting_blocked']:code='ACCOUNTING_REVIEW_REQUIRED'
    elif new_turn and (state['active_global']>=2 or state['active_user']):code='CONCURRENCY_LIMIT'
    elif new_turn and state['recent_requests']>=10:code='RATE_LIMITED'
    elif new_turn and state['daily_requests']>=settings.ASSISTANT_DAILY_REQUESTS:code='DAILY_REQUEST_LIMIT'
    elif state['accounted_daily_tokens']+tokens>settings.ASSISTANT_DAILY_TOKENS:code='TOKEN_LIMIT'
    elif sum((Decimal(str(r[0])) for r in db.execute('SELECT reserved FROM tasks')),Decimal(0))+Decimal(str(amount))>Decimal(str(settings.ASSISTANT_BUDGET_USD)):code='BUDGET_LIMIT'
    if code:
        message='Inference disabled: review provider identity and accounting before any further request.' if code=='ACCOUNTING_REVIEW_REQUIRED' else f'Assistant {code.lower().replace("_"," ")} reached. No further inference requested. Retry manually after reviewing the allowance.'
        raise HTTPException(503 if code=='ACCOUNTING_REVIEW_REQUIRED' else 429,{'code':code,'message':message,
                            'availability':'DISABLED' if code=='ACCOUNTING_REVIEW_REQUIRED' else 'RATE_LIMITED'})


MAX_ROUNDS = 12


def reserve_next(owner,task_id,quote,task):
    """Reserve a continuation only after its exact tool results exist."""
    _touch_activity(task)
    with connection() as db:
        row=db.execute('SELECT * FROM tasks WHERE id=? AND owner=?',(task_id,owner)).fetchone()
        if not row or row['status']!='RUNNING':raise HTTPException(409,{'code':'TASK_NOT_ACTIVE','message':'Task expired due to inactivity or is no longer active.'})
        stored=json.loads(row['payload'])
        max_rounds = 100 if settings.is_gemini_local_unlimited else MAX_ROUNDS
        if len(stored.get('requests',[]))>=max_rounds:raise HTTPException(409,'Continuation limit reached')
        _enforce(db,owner,quote['reserved_usd'],quote['tokens'],new_turn=False)
        task['requests'].append(quote)
        task['reserved_usd']=_money(row['reserved'],quote['reserved_usd'])
        task['budget_accounted_usd']=task['reserved_usd']
        _touch_activity(task)
        db.execute('UPDATE tasks SET reserved=?,tokens=?,payload=? WHERE id=? AND owner=?',
                   (task['reserved_usd'],row['tokens']+quote['tokens'],json.dumps(task),task_id,owner))


def settle(owner,task_id,index,usage,task,*,not_sent=False):
    """Reported token costs are estimates, never actual provider charges."""
    from app.services.assistant.site_provider import reported_accounting
    with connection() as db:
        row=db.execute('SELECT * FROM tasks WHERE id=? AND owner=?',(task_id,owner)).fetchone()
        if not row:raise HTTPException(404,'Task not found')
        stored=json.loads(row['payload'])
        quote=stored['requests'][index]
        if quote['state']!='RESERVED':
            return  # Exactly once: duplicate terminal/usage events cannot refund twice.
        accounting=reported_accounting(quote,usage)
        cost=quote['reserved_usd'];tokens=quote['tokens']
        if not_sent:
            quote['state']='NOT_SENT';cost=0;tokens=0
        elif accounting is None:
            quote['state']='USAGE_UNKNOWN'
        elif accounting['within_bound']:
            cost=accounting['estimated_usd'];tokens=accounting['tokens']
            quote.update(state='REPORTED_ESTIMATE',reported_usage=usage,estimated_usd=cost)
        else:
            cost=max(cost,accounting['estimated_usd']);tokens=max(tokens,accounting['tokens'])
            quote.update(state='BOUND_EXCEEDED',reported_usage=usage,estimated_usd=accounting['estimated_usd'])
            task['accounting_blocked']=True
        total_cost=_money(row['reserved'],-quote['reserved_usd'],cost)
        total_tokens=max(0,row['tokens']-quote['tokens']+tokens)
        task['requests'][index]=quote
        task['reserved_usd']=total_cost
        task['budget_accounted_usd']=total_cost
        task['accounted_tokens']=total_tokens
        _touch_activity(task)
        db.execute('UPDATE tasks SET reserved=?,tokens=?,payload=? WHERE id=? AND owner=?',
                   (total_cost,total_tokens,json.dumps(task),task_id,owner))

def _protected_backend(name,local):
    @wraps(local)
    def dispatch(*args,**kwargs):
        from app.core.startup_security import is_secure_environment, staging_cloud_run_admitted
        if is_secure_environment(settings.ENVIRONMENT) and not staging_cloud_run_admitted(settings):
            from app.services.sql_recovery import runtime_store
            return getattr(runtime_store(),name)(*args,**kwargs)
        return local(*args,**kwargs)
    return dispatch

for _name in ('history','list_threads','archive_thread','snapshot','reserve','reserve_next','settle','finish'):
    globals()[_name]=_protected_backend(_name,globals()[_name])
