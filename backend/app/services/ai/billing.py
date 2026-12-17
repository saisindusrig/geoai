"""Charge each application planner dispatch to the existing assistant ledger."""
import hashlib
import json
import math
import uuid
from contextlib import contextmanager
from contextvars import ContextVar

from app.core.config import settings
from app.services.assistant import accounting, site_store
from .provider import AssistantProviderError

_actor = ContextVar("planner_actor", default=None)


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
    return (settings.ASSISTANT_INFERENCE_APPROVED and math.isfinite(settings.ASSISTANT_BUDGET_USD)
            and settings.ASSISTANT_BUDGET_USD > 0)


@contextmanager
def reserve(provider, body):
    """Persist before I/O. Unknown consumption keeps the full reservation."""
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
    quote = dict(model=model, provider=provider, input_token_bound=bound, output_token_cap=cap,
                 input_usd_per_million=rates[0], output_usd_per_million=rates[1],
                 request_sha256=hashlib.sha256(encoded).hexdigest(), tokens=bound + cap,
                 reserved_usd=amount, state="RESERVED", actual_charge="UNKNOWN")
    task_id = str(uuid.uuid4())
    task = dict(id=task_id, request={"hash":quote["request_sha256"]}, requests=[quote],
                provider=provider, model=model, status="RUNNING", reserved_usd=amount)
    # Negative scope excludes this accounting-only record from conversation history.
    if site_store.reserve(owner, -1, task_id, model, amount, quote["tokens"], task) is not None:
        raise AssistantProviderError("DUPLICATE_REQUEST")
    outcome = {}
    try:
        yield outcome
        task["status"] = "COMPLETE"
    finally:
        if task["status"] == "RUNNING":
            task["status"] = "FAILED"
        usage = outcome.get("usage")
        if accounting.reported_accounting(quote, usage) is None:
            usage = None
        else:
            usage = {k:v for k,v in usage.items() if k in ("prompt_tokens","completion_tokens","total_tokens")}
        site_store.settle(owner, task_id, 0, usage, task)
        if task.get("accounting_blocked"):
            task["status"] = "FAILED"
        site_store.finish(owner, task_id, task)
    if task.get("accounting_blocked"):
        raise AssistantProviderError("ACCOUNTING_REVIEW_REQUIRED")
