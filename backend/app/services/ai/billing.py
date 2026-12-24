"""Primary-DB per-user AI spend reservation and settlement ledger (`assistant_spend_reservations`)."""

from __future__ import annotations

from collections import OrderedDict
from contextlib import contextmanager
from contextvars import ContextVar
import copy
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_CEILING
import hashlib
import json
import math
import threading
from typing import Any
import uuid

from fastapi import HTTPException
import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models import AssistantSpendReservation, User
from app.services.assistant import accounting
from .provider import AssistantProviderError

_actor = ContextVar("planner_actor", default=None)
MAX_ROUNDS = 12
_TASK_CACHE_LOCK = threading.Lock()
_TASK_CACHE: OrderedDict[tuple[int, int, str], dict[str, Any]] = OrderedDict()
_MAX_CACHED_TASKS = 500


def _bind_key(db: Session | None) -> int:
    if db is None:
        return 0
    try:
        bind = db.get_bind()
        return id(bind) if bind is not None else 0
    except Exception:
        return 0


def _cache_task(db: Session | None, user_id: int, request_id: str, task: dict[str, Any] | None) -> None:
    if task is None:
        return
    key = (_bind_key(db), int(user_id), str(request_id))
    snap = copy.deepcopy(task)
    with _TASK_CACHE_LOCK:
        _TASK_CACHE[key] = snap
        _TASK_CACHE.move_to_end(key)
        while len(_TASK_CACHE) > _MAX_CACHED_TASKS:
            _TASK_CACHE.popitem(last=False)


def get_cached_task(db: Session | None, user_id: int, request_id: str) -> dict[str, Any] | None:
    key = (_bind_key(db), int(user_id), str(request_id))
    with _TASK_CACHE_LOCK:
        val = _TASK_CACHE.get(key)
        return copy.deepcopy(val) if val is not None else None


def list_tasks(
    db: Session | None,
    user_id: int,
    project_id: int | None = None,
    *,
    thread_id: str | None = None,
    include_archived: bool = False,
) -> list[dict[str, Any]]:
    bkey = _bind_key(db)
    with _TASK_CACHE_LOCK:
        items = [copy.deepcopy(v) for (bk, uid, _), v in _TASK_CACHE.items() if bk == bkey and uid == int(user_id)]
    out: list[dict[str, Any]] = []
    for item in reversed(items):
        req = item.get("request") if isinstance(item.get("request"), dict) else {}
        if not include_archived and item.get("archived"):
            continue
        if project_id is not None and req.get("project_id") != project_id:
            continue
        if thread_id is not None and item.get("thread_id") != thread_id:
            continue
        out.append(item)
    return out


def list_threads(
    db: Session | None,
    user_id: int,
    project_id: int | None = None,
    *,
    include_archived: bool = False,
) -> list[dict[str, Any]]:
    bkey = _bind_key(db)
    with _TASK_CACHE_LOCK:
        items = [copy.deepcopy(v) for (bk, uid, _), v in _TASK_CACHE.items() if bk == bkey and uid == int(user_id)]
    by_tid: dict[str, dict[str, Any]] = {}
    for item in items:
        if not include_archived and item.get("archived"):
            continue
        req = item.get("request") if isinstance(item.get("request"), dict) else {}
        sc = req.get("project_id")
        if project_id is not None and sc != project_id:
            continue
        tid = str(item.get("thread_id") or f"legacy-{sc or 0}")
        by_tid[tid] = {
            "thread_id": tid,
            "project_id": sc,
            "title": str(req.get("message") or "")[:120],
            "archived": bool(item.get("archived")),
        }
    return list(by_tid.values())


def archive_thread(
    db: Session | None,
    user_id: int,
    project_id: int,
    thread_id: str,
) -> dict[str, Any]:
    bkey = _bind_key(db)
    count = 0
    with _TASK_CACHE_LOCK:
        for (bk, uid, _), item in _TASK_CACHE.items():
            if bk != bkey or uid != int(user_id):
                continue
            req = item.get("request") if isinstance(item.get("request"), dict) else {}
            if item.get("thread_id") == thread_id and req.get("project_id") == project_id:
                item["archived"] = True
                count += 1
    return {"threadId": thread_id, "archivedCount": count, "accountingPreserved": True}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_utc(dt: datetime | None) -> datetime:
    if dt is None:
        return _utcnow()
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _money(*values: Any) -> float:
    total = sum((Decimal(str(v)) for v in values), Decimal(0))
    return float(max(Decimal(0), total).quantize(Decimal("0.000000000001"), rounding=ROUND_CEILING))


@contextmanager
def planner_actor(owner):
    token = _actor.set(owner)
    try:
        yield
    finally:
        _actor.reset(token)


def prices(provider, model):
    if provider == "gemini":
        return accounting.MODELS.get(model)
    if provider not in ("openai", "anthropic"):
        return None
    rates = tuple(getattr(settings, f"{provider.upper()}_PLANNER_{kind}_USD") for kind in ("INPUT", "OUTPUT"))
    if all(math.isfinite(rate) and rate > 0 for rate in rates):
        return rates
    return None


def approved():
    if settings.is_gemini_local_unlimited:
        return True
    return (
        settings.ASSISTANT_INFERENCE_APPROVED
        and math.isfinite(settings.ASSISTANT_BUDGET_USD)
        and settings.ASSISTANT_BUDGET_USD > 0
    )


def lock_user_spend(db: Session, user_id: int) -> None:
    """Serialize spend ledger mutations per user without a global PG advisory lock."""
    bind = db.get_bind()
    if bind is not None and getattr(getattr(bind, "dialect", None), "name", None) == "postgresql":
        db.execute(sa.text("SELECT id FROM users WHERE id = :uid FOR UPDATE"), {"uid": int(user_id)}).first()
        return
    db.execute(sa.update(User).where(User.id == int(user_id)).values(id=User.id))


def reap_stale_reservations(
    db: Session,
    *,
    now: datetime | None = None,
    stale_seconds: int = 300,
) -> int:
    """Transition stale RESERVED rows older than `stale_seconds` (300s default / 600s extended) -> INTERRUPTED."""
    eff_now = _ensure_utc(now)
    cutoff = eff_now - timedelta(seconds=max(1, int(stale_seconds)))
    stale_rows = (
        db.query(AssistantSpendReservation)
        .filter(AssistantSpendReservation.status == "RESERVED")
        .all()
    )
    reaped = 0
    for row in stale_rows:
        if _ensure_utc(row.created_at) < cutoff:
            row.status = "INTERRUPTED"
            if row.actual_usd is None:
                row.actual_usd = float(row.reserved_usd)
            if row.actual_tokens is None:
                row.actual_tokens = int(row.reserved_tokens)
            reaped += 1
    if reaped:
        db.flush()
    return reaped


def spend_snapshot(
    db: Session,
    user_id: int,
    *,
    now: datetime | None = None,
    reap_stale: bool = True,
) -> dict[str, Any]:
    """Compute accounting snapshot from Primary DB `assistant_spend_reservations`."""
    eff_now = _ensure_utc(now)
    if reap_stale:
        reaped = reap_stale_reservations(db, now=eff_now, stale_seconds=300)
        if reaped:
            db.flush()

    all_rows = db.query(AssistantSpendReservation).all()
    day_cutoff = eff_now - timedelta(seconds=86400)
    active_cutoff = eff_now - timedelta(seconds=300)
    recent_cutoff = eff_now - timedelta(seconds=60)

    total_usd = Decimal(0)
    daily_req_ids: set[str] = set()
    daily_tokens = 0
    active_global_keys: set[tuple[int, str]] = set()
    active_user_keys: set[str] = set()
    recent_req_ids: set[str] = set()
    blocked = False

    for r in all_rows:
        created = _ensure_utc(r.created_at)
        is_owner = int(r.user_id) == int(user_id)
        if r.status != "RELEASED":
            usd_val = r.actual_usd if r.actual_usd is not None else r.reserved_usd
            total_usd += Decimal(str(usd_val or 0.0))

        if (
            r.status == "INTERRUPTED"
            and (
                (r.actual_usd is not None and float(r.actual_usd) > float(r.reserved_usd))
                or (r.actual_tokens is not None and int(r.actual_tokens) > int(r.reserved_tokens))
            )
        ):
            blocked = True

        if r.status == "RESERVED" and created > active_cutoff:
            active_global_keys.add((int(r.user_id), r.request_id))
            if is_owner:
                active_user_keys.add(r.request_id)

        if is_owner and created > day_cutoff and r.status != "RELEASED":
            daily_req_ids.add(r.request_id)
            tok_val = r.actual_tokens if r.actual_tokens is not None else r.reserved_tokens
            daily_tokens += max(0, int(tok_val or 0))

        if is_owner and created > recent_cutoff:
            recent_req_ids.add(r.request_id)

    return {
        "accounted_usd": float(max(Decimal(0), total_usd).quantize(Decimal("0.000000000001"), rounding=ROUND_CEILING)),
        "daily_requests": len(daily_req_ids),
        "accounted_daily_tokens": daily_tokens,
        "active_global": len(active_global_keys),
        "active_user": len(active_user_keys),
        "recent_requests": len(recent_req_ids),
        "accounting_blocked": blocked,
    }


def enforce_limits(
    db: Session,
    user_id: int,
    amount: float,
    tokens: int,
    *,
    new_turn: bool,
) -> dict[str, Any]:
    if settings.is_gemini_local_unlimited:
        return spend_snapshot(db, user_id)
    state = spend_snapshot(db, user_id)
    code: str | None = None
    if state["accounting_blocked"]:
        code = "ACCOUNTING_REVIEW_REQUIRED"
    elif new_turn and (state["active_global"] >= 2 or state["active_user"] > 0):
        code = "CONCURRENCY_LIMIT"
    elif new_turn and state["recent_requests"] >= 10:
        code = "RATE_LIMITED"
    elif new_turn and state["daily_requests"] >= settings.ASSISTANT_DAILY_REQUESTS:
        code = "DAILY_REQUEST_LIMIT"
    elif state["accounted_daily_tokens"] + int(tokens) > settings.ASSISTANT_DAILY_TOKENS:
        code = "TOKEN_LIMIT"
    elif Decimal(str(state["accounted_usd"])) + Decimal(str(amount)) > Decimal(str(settings.ASSISTANT_BUDGET_USD)):
        code = "BUDGET_LIMIT"

    if code:
        message = (
            "Inference disabled: review provider identity and accounting before any further request."
            if code == "ACCOUNTING_REVIEW_REQUIRED"
            else f'Assistant {code.lower().replace("_", " ")} reached. No further inference requested. Retry manually after reviewing the allowance.'
        )
        raise HTTPException(
            503 if code == "ACCOUNTING_REVIEW_REQUIRED" else 429,
            {
                "code": code,
                "message": message,
                "availability": "DISABLED" if code == "ACCOUNTING_REVIEW_REQUIRED" else "RATE_LIMITED",
            },
        )
    return state


def reserve_spend(
    db: Session,
    user_id: int,
    *,
    request_id: str,
    round_index: int,
    model: str,
    reserved_usd: float,
    reserved_tokens: int,
    project_id: int | None = None,
    pre_conversation_id: str | None = None,
    new_turn: bool = True,
    commit: bool = True,
    task: dict[str, Any] | None = None,
) -> tuple[AssistantSpendReservation, bool]:
    """Atomically reserve spend in `assistant_spend_reservations` with per-user row locking."""
    lock_user_spend(db, user_id)
    existing = (
        db.query(AssistantSpendReservation)
        .filter(
            AssistantSpendReservation.user_id == int(user_id),
            AssistantSpendReservation.request_id == request_id,
            AssistantSpendReservation.round_index == int(round_index),
        )
        .first()
    )
    if existing is not None:
        if task is not None:
            cached = get_cached_task(db, user_id, request_id)
            if cached is not None and cached.get("request") is not None and task.get("request") is not None:
                if cached.get("request") != task.get("request"):
                    raise HTTPException(409, "request_id was already used with a different request.")
        return existing, True

    if not new_turn:
        max_rounds = 100 if settings.is_gemini_local_unlimited else MAX_ROUNDS
        if int(round_index) >= max_rounds:
            raise HTTPException(409, "Continuation limit reached")

    enforce_limits(db, user_id, float(reserved_usd), int(reserved_tokens), new_turn=new_turn)
    row = AssistantSpendReservation(
        id=f"sres-{uuid.uuid4().hex[:16]}",
        user_id=int(user_id),
        project_id=int(project_id) if project_id is not None else None,
        pre_conversation_id=pre_conversation_id,
        request_id=request_id,
        round_index=int(round_index),
        model=model,
        status="RESERVED",
        reserved_usd=_money(reserved_usd),
        actual_usd=None,
        reserved_tokens=int(reserved_tokens),
        actual_tokens=None,
        created_at=_utcnow(),
        settled_at=None,
    )
    db.add(row)
    if commit:
        db.commit()
        db.refresh(row)
    else:
        db.flush()
    _cache_task(db, user_id, request_id, task)
    return row, False


def settle_round(
    db: Session,
    user_id: int,
    *,
    request_id: str,
    round_index: int,
    quote: dict[str, Any],
    usage: dict[str, Any] | None,
    not_sent: bool = False,
    blocked: bool = False,
    commit: bool = True,
) -> dict[str, Any]:
    """Idempotently settle a reserved round via `accounting.reported_accounting()`."""
    lock_user_spend(db, user_id)
    row = (
        db.query(AssistantSpendReservation)
        .filter(
            AssistantSpendReservation.user_id == int(user_id),
            AssistantSpendReservation.request_id == request_id,
            AssistantSpendReservation.round_index == int(round_index),
        )
        .first()
    )
    if row is None:
        raise HTTPException(404, "Spend reservation not found")
    if row.status != "RESERVED":
        return {
            "idempotent": True,
            "status": row.status,
            "actual_usd": row.actual_usd,
            "actual_tokens": row.actual_tokens,
            "accounting_blocked": bool(
                row.status == "INTERRUPTED"
                and (
                    (row.actual_usd is not None and row.actual_usd > row.reserved_usd)
                    or (row.actual_tokens is not None and row.actual_tokens > row.reserved_tokens)
                )
            ),
        }

    now = _utcnow()
    acc = accounting.reported_accounting(quote, usage)
    res_usd = float(row.reserved_usd)
    res_tokens = int(row.reserved_tokens)
    accounting_blocked = bool(blocked)
    quote_state = "USAGE_UNKNOWN"

    if not_sent and not blocked:
        row.status = "RELEASED"
        row.actual_usd = 0.0
        row.actual_tokens = 0
        row.settled_at = now
        quote_state = "NOT_SENT"
    elif acc is None:
        row.actual_usd = res_usd
        row.actual_tokens = (res_tokens + 1) if accounting_blocked else res_tokens
        row.status = "INTERRUPTED" if accounting_blocked else "SETTLED"
        row.settled_at = now
        quote_state = "USAGE_UNKNOWN"
    elif acc["within_bound"] and not accounting_blocked:
        row.actual_usd = float(acc["estimated_usd"])
        row.actual_tokens = int(acc["tokens"])
        row.status = "SETTLED"
        row.settled_at = now
        quote_state = "REPORTED_ESTIMATE"
    else:
        row.actual_usd = max(res_usd, float(acc["estimated_usd"]))
        row.actual_tokens = max(res_tokens + 1, int(acc["tokens"]))
        row.status = "INTERRUPTED"
        row.settled_at = now
        accounting_blocked = True
        quote_state = "BOUND_EXCEEDED"

    if commit:
        db.commit()
    else:
        db.flush()

    return {
        "idempotent": False,
        "status": row.status,
        "quote_state": quote_state,
        "actual_usd": row.actual_usd,
        "actual_tokens": row.actual_tokens,
        "accounting_blocked": accounting_blocked,
    }


def finish_spend(
    db: Session,
    user_id: int,
    *,
    request_id: str,
    interrupted: bool = False,
    commit: bool = True,
    task: dict[str, Any] | None = None,
) -> None:
    """Ensure no RESERVED rounds remain open once a request terminates."""
    _cache_task(db, user_id, request_id, task)
    lock_user_spend(db, user_id)
    open_rows = (
        db.query(AssistantSpendReservation)
        .filter(
            AssistantSpendReservation.user_id == int(user_id),
            AssistantSpendReservation.request_id == request_id,
            AssistantSpendReservation.status == "RESERVED",
        )
        .all()
    )
    now = _utcnow()
    for row in open_rows:
        row.status = "INTERRUPTED" if interrupted else "SETTLED"
        if row.actual_usd is None:
            row.actual_usd = float(row.reserved_usd)
        if row.actual_tokens is None:
            row.actual_tokens = int(row.reserved_tokens)
        row.settled_at = now
    if open_rows:
        if commit:
            db.commit()
        else:
            db.flush()


@contextmanager
def reserve(provider, body):
    """Persist before I/O in `assistant_spend_reservations`. Unknown consumption keeps the full reservation."""
    if settings.is_gemini_local_unlimited:
        yield {}
        return
    owner = _actor.get()
    if type(owner) is not int or owner <= 0 or not approved():
        raise AssistantProviderError("BUDGET_REQUIRED")
    model = body["model"]
    rates = prices(provider, model)
    if not rates:
        raise AssistantProviderError("MODEL_PRICE_REQUIRED")
    encoded = json.dumps(body, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    cap = body["max_tokens"]
    if len(encoded) > 900000 or type(cap) is not int or not 0 < cap <= 12000:
        raise AssistantProviderError("REQUEST_LIMIT")
    items = body.get("messages") or body.get("contents") or []
    bound = len(encoded) + 1024 + 64 * len(items)
    amount = accounting.estimate_at_rates(rates, bound, cap)
    quote = dict(
        model=model,
        provider=provider,
        input_token_bound=bound,
        output_token_cap=cap,
        input_usd_per_million=rates[0],
        output_usd_per_million=rates[1],
        request_sha256=hashlib.sha256(encoded).hexdigest(),
        tokens=bound + cap,
        reserved_usd=amount,
        state="RESERVED",
        actual_charge="UNKNOWN",
    )
    request_id = str(uuid.uuid4())
    from app.db.session import SessionLocal

    db = SessionLocal()
    try:
        try:
            _, replayed = reserve_spend(
                db,
                owner,
                request_id=request_id,
                round_index=0,
                model=model,
                reserved_usd=amount,
                reserved_tokens=quote["tokens"],
                project_id=None,
                new_turn=True,
            )
            if replayed:
                raise AssistantProviderError("DUPLICATE_REQUEST")
        except HTTPException as exc:
            detail = exc.detail if isinstance(exc.detail, dict) else {}
            code = detail.get("code") or "BUDGET_REQUIRED"
            raise AssistantProviderError(str(code)) from None

        outcome: dict[str, Any] = {}
        failed = False
        try:
            yield outcome
        except BaseException:
            failed = True
            raise
        finally:
            usage = outcome.get("usage")
            if accounting.reported_accounting(quote, usage) is None:
                usage = None
            else:
                usage = {k: v for k, v in usage.items() if k in ("prompt_tokens", "completion_tokens", "total_tokens")}
            settled = settle_round(
                db,
                owner,
                request_id=request_id,
                round_index=0,
                quote=quote,
                usage=usage,
                not_sent=False,
                blocked=False,
            )
            finish_spend(db, owner, request_id=request_id, interrupted=failed)
        if settled.get("accounting_blocked"):
            raise AssistantProviderError("ACCOUNTING_REVIEW_REQUIRED")
    finally:
        db.close()
