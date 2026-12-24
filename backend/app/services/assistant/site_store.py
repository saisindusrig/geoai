"""Read-only legacy viewer for historical assistant tasks (`ASSISTANT_HISTORY_DB`).

All active assistant persistence and spend accounting now use Primary DB tables
(`pre_project_conversations`, `project_conversations`, `assistant_spend_reservations`).
Writes to `site_store` are retired; legacy read-only inspection and project delete
cleanup remain available.
"""
import json
import sqlite3
import time
from functools import wraps
from pathlib import Path
from contextlib import contextmanager
from decimal import Decimal, ROUND_CEILING
from fastapi import HTTPException
from app.core.config import settings
from app.core.startup_security import enforce_qualified_dependencies

MAX_ROUNDS = 12


def _money(*values):
    value = sum((Decimal(str(v)) for v in values), Decimal(0))
    return float(max(Decimal(0), value).quantize(Decimal("0.000000000001"), rounding=ROUND_CEILING))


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
    db_path = Path(settings.ASSISTANT_HISTORY_DB)
    if not db_path.exists():
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        try:
            db.execute(
                "CREATE TABLE IF NOT EXISTS tasks (id TEXT PRIMARY KEY, owner INTEGER NOT NULL, scope INTEGER NOT NULL, started REAL NOT NULL, status TEXT NOT NULL, model TEXT NOT NULL, reserved REAL NOT NULL, tokens INTEGER NOT NULL, payload TEXT NOT NULL)"
            )
            yield db
        finally:
            db.close()
        return
    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=5)
    db.row_factory = sqlite3.Row
    try:
        yield db
    finally:
        db.close()


def delete_project_history(owner: int, scope: int) -> None:
    """Remove persisted legacy assistant history when a project is deleted."""
    db_path = Path(settings.ASSISTANT_HISTORY_DB)
    if not db_path.exists():
        return
    db = sqlite3.connect(str(db_path), timeout=5)
    try:
        db.execute("BEGIN IMMEDIATE")
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "tasks" in tables:
            db.execute("DELETE FROM tasks WHERE owner=? AND scope=?", (owner, scope))
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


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
    raise HTTPException(
        410,
        detail={"code": "SITE_STORE_RETIRED", "message": "Legacy site_store writes are retired."},
    )


def reserve(owner, scope, task_id, model, amount, tokens, payload):
    raise HTTPException(
        410,
        detail={"code": "SITE_STORE_RETIRED", "message": "Legacy site_store writes are retired; use ai.billing."},
    )


def finish(owner, task_id, payload):
    raise HTTPException(
        410,
        detail={"code": "SITE_STORE_RETIRED", "message": "Legacy site_store writes are retired."},
    )


def _snapshot(db, owner):
    try:
        has_tasks = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='tasks'").fetchone()
    except Exception:
        has_tasks = None
    if not has_tasks:
        return {
            'accounted_usd': 0.0, 'daily_requests': 0, 'accounted_daily_tokens': 0,
            'active_global': 0, 'active_user': 0, 'recent_requests': 0, 'accounting_blocked': False,
        }
    now = time.time()
    daily = db.execute('SELECT COUNT(*), COALESCE(SUM(tokens),0) FROM tasks WHERE owner=? AND started>?', (owner, now - 86400)).fetchone()
    spent = sum((Decimal(str(r[0])) for r in db.execute('SELECT reserved FROM tasks')), Decimal(0))
    return {
        'accounted_usd': float(spent), 'daily_requests': daily[0], 'accounted_daily_tokens': daily[1],
        'active_global': db.execute("SELECT COUNT(*) FROM tasks WHERE status='RUNNING' AND started>?", (now - 300,)).fetchone()[0],
        'active_user': db.execute("SELECT COUNT(*) FROM tasks WHERE owner=? AND status='RUNNING' AND started>?", (owner, now - 300)).fetchone()[0],
        'recent_requests': db.execute('SELECT COUNT(*) FROM tasks WHERE owner=? AND started>?', (owner, now - 60)).fetchone()[0],
        'accounting_blocked': bool(db.execute("SELECT EXISTS(SELECT 1 FROM tasks WHERE json_extract(payload,'$.accounting_blocked')=1)").fetchone()[0]),
    }


def snapshot(owner):
    with connection() as db:
        return _snapshot(db, owner)


def reserve_next(owner, task_id, quote, task):
    raise HTTPException(
        410,
        detail={"code": "SITE_STORE_RETIRED", "message": "Legacy site_store writes are retired; use ai.billing."},
    )


def settle(owner, task_id, index, usage, task, *, not_sent=False):
    raise HTTPException(
        410,
        detail={"code": "SITE_STORE_RETIRED", "message": "Legacy site_store writes are retired; use ai.billing."},
    )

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
