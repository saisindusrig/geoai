"""Privacy-Scrubbed Assistant Telemetry, OSNAP/CAD2D SLA Gates & Staged Rollout Monitor."""

from __future__ import annotations

from collections import deque
from datetime import datetime, timezone
import math
import re
from threading import Lock
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.config import settings

OSNAP_P50_SLA_MS = 8.0
OSNAP_P95_SLA_MS = 16.0
CAD2D_BG_P50_SLA_MS = 250.0
CAD2D_BG_P95_SLA_MS = 500.0
PHASE_B_COMMIT_P50_SLA_MS = 150.0
PHASE_B_COMMIT_P95_SLA_MS = 300.0
DRAFT_STAGE_P95_SLA_MS = 1500.0

_SENSITIVE_KEYS = frozenset(
    {
        "email",
        "user_email",
        "author_email",
        "phone",
        "mobile",
        "name",
        "user_name",
        "display_name",
        "displayname",
        "owner_name",
        "author",
        "full_name",
        "password",
        "password_hash",
        "token",
        "access_token",
        "refresh_token",
        "api_key",
        "apikey",
        "secret",
        "authorization",
        "cookie",
        "license_number",
        "raw_bytes",
        "payload_bytes",
        "attached_image",
        "viewport_image",
        "file_content",
        "content",
    }
)

_RE_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_RE_DATA_URI = re.compile(r"data:[A-Za-z0-9/+.\-]+;base64,[A-Za-z0-9+/=]+")
_RE_JWT = re.compile(r"\beyJ[A-Za-z0-9_\-]{6,}\.[A-Za-z0-9_\-]{6,}\.[A-Za-z0-9_\-]{6,}\b")
_RE_API_TOKEN = re.compile(r"(?:Bearer\s+[A-Za-z0-9._\-~+/=]+|AIza[0-9A-Za-z_\-]{20,}|sk-[0-9A-Za-z_\-]{16,})")
_RE_HOME_PATH = re.compile(r"(?:[A-Za-z]:\\Users\\[^\\\s]+|/(?:Users|home)/[^/\s]+)")


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class TelemetryEventRecord(_StrictModel):
    timestamp: str
    category: Literal["assistant_turn", "draft_stage", "phase_b_commit", "outbox", "cad2d_bg_check", "recovery_drill"]
    status: Literal["ok", "error", "retrying", "paused"]
    project_id: int | None = None
    duration_ms: float | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)


class Cad2dBackgroundSlaStats(_StrictModel):
    osnap_p50_ms: float = 0.0
    osnap_p95_ms: float = 0.0
    bg_check_p50_ms: float = 0.0
    bg_check_p95_ms: float = 0.0
    sample_count: int = 0
    flag_enabled: bool = False
    proactive_cad2d_allowed: bool = False
    pause_reason: str | None = None


class StagedRolloutGateStatus(_StrictModel):
    gate_passed: bool
    current_error_rate: float
    previous_error_rate: float
    draft_stage_p95_ms: float
    phase_b_lock_p95_ms: float
    outbox_dead_letter_count: int
    reasons: list[str] = Field(default_factory=list)


class AssistantTelemetrySnapshot(_StrictModel):
    schema_version: str = "assistant-telemetry/1"
    generated_at: str
    total_events: int
    pii_scrubbed_fields: int
    draft_stage_p50_ms: float
    draft_stage_p95_ms: float
    phase_b_lock_p50_ms: float
    phase_b_lock_p95_ms: float
    outbox_retry_count: int
    outbox_dead_letter_count: int
    cad2d_sla: Cad2dBackgroundSlaStats
    staged_rollout_gate: StagedRolloutGateStatus
    recent_events: list[TelemetryEventRecord] = Field(default_factory=list)


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    if len(s) == 1:
        return round(s[0], 4)
    rank = (pct / 100.0) * (len(s) - 1)
    lo = int(math.floor(rank))
    hi = int(math.ceil(rank))
    frac = rank - lo
    return round(s[lo] * (1.0 - frac) + s[hi] * frac, 4)


def scrub_telemetry_string(text: str) -> tuple[str, int]:
    """Scrub emails, tokens, data URIs, and local home paths from strings."""
    scrubs = 0
    out = str(text)
    for pat, repl in (
        (_RE_DATA_URI, "[REDACTED_DATA_URI]"),
        (_RE_JWT, "[REDACTED_SECRET]"),
        (_RE_API_TOKEN, "[REDACTED_SECRET]"),
        (_RE_EMAIL, "[REDACTED_EMAIL]"),
        (_RE_HOME_PATH, "[REDACTED_PATH]"),
    ):
        out, n = pat.subn(repl, out)
        scrubs += n
    return out, scrubs


def scrub_telemetry_payload(value: Any, *, _depth: int = 0) -> tuple[Any, int]:
    """Recursively strip PII, secrets, raw bytes, and base64 blobs from telemetry attributes."""
    if _depth > 8:
        return "[TRUNCATED]", 1
    if isinstance(value, (bytes, bytearray, memoryview)):
        return f"[REDACTED_BYTES:{len(value)}]", 1
    if value is None or isinstance(value, bool):
        return value, 0
    if isinstance(value, int):
        return value, 0
    if isinstance(value, float):
        return (value if math.isfinite(value) else None), (0 if math.isfinite(value) else 1)
    if isinstance(value, str):
        return scrub_telemetry_string(value)
    if isinstance(value, (list, tuple)):
        items: list[Any] = []
        total = 0
        for item in list(value)[:50]:
            cleaned, n = scrub_telemetry_payload(item, _depth=_depth + 1)
            items.append(cleaned)
            total += n
        return items, total
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        total = 0
        for k, v in list(value.items())[:80]:
            k_str = str(k)
            if k_str.lower() in _SENSITIVE_KEYS:
                out[k_str] = "[REDACTED]"
                total += 1
            else:
                cleaned, n = scrub_telemetry_payload(v, _depth=_depth + 1)
                out[k_str] = cleaned
                total += n
        return out, total
    return scrub_telemetry_string(str(value))


class AssistantTelemetryRecorder:
    """Thread-safe bounded recorder for assistant, draft, outbox, and CAD2D telemetry."""

    def __init__(self, *, max_events: int = 500) -> None:
        self._lock = Lock()
        self._events: deque[TelemetryEventRecord] = deque(maxlen=max_events)
        self._draft_stage_ms: deque[float] = deque(maxlen=max_events)
        self._phase_b_ms: deque[float] = deque(maxlen=max_events)
        self._osnap_ms: deque[float] = deque(maxlen=max_events)
        self._cad2d_bg_ms: deque[float] = deque(maxlen=max_events)
        self._total_events = 0
        self._pii_scrubbed_fields = 0
        self._outbox_retry_count = 0
        self._outbox_dead_letter_count = 0
        self._previous_error_rate = 0.02

    def reset(self) -> None:
        with self._lock:
            self._events.clear()
            self._draft_stage_ms.clear()
            self._phase_b_ms.clear()
            self._osnap_ms.clear()
            self._cad2d_bg_ms.clear()
            self._total_events = 0
            self._pii_scrubbed_fields = 0
            self._outbox_retry_count = 0
            self._outbox_dead_letter_count = 0
            self._previous_error_rate = 0.02

    def set_previous_error_rate(self, rate: float) -> None:
        with self._lock:
            self._previous_error_rate = max(0.0, min(1.0, float(rate)))

    def record_event(
        self,
        *,
        category: Literal["assistant_turn", "draft_stage", "phase_b_commit", "outbox", "cad2d_bg_check", "recovery_drill"],
        status: Literal["ok", "error", "retrying", "paused"] = "ok",
        project_id: int | None = None,
        duration_ms: float | None = None,
        attributes: dict[str, Any] | None = None,
    ) -> TelemetryEventRecord:
        cleaned_attrs, scrub_n = scrub_telemetry_payload(attributes or {})
        dur_val = round(float(duration_ms), 4) if (duration_ms is not None and math.isfinite(float(duration_ms))) else None
        rec = TelemetryEventRecord(
            timestamp=_utcnow_iso(),
            category=category,
            status=status,
            project_id=project_id,
            duration_ms=dur_val,
            attributes=cleaned_attrs if isinstance(cleaned_attrs, dict) else {},
        )
        with self._lock:
            self._events.append(rec)
            self._total_events += 1
            self._pii_scrubbed_fields += scrub_n
        return rec

    def record_draft_stage_latency(
        self,
        duration_ms: float,
        *,
        project_id: int | None = None,
        stage: str = "draft",
        status: Literal["ok", "error"] = "ok",
    ) -> TelemetryEventRecord:
        if math.isfinite(duration_ms) and duration_ms >= 0.0:
            with self._lock:
                self._draft_stage_ms.append(float(duration_ms))
        return self.record_event(
            category="draft_stage",
            status=status,
            project_id=project_id,
            duration_ms=duration_ms,
            attributes={"stage": stage},
        )

    def record_phase_b_lock(
        self,
        duration_ms: float,
        *,
        project_id: int | None = None,
        status: Literal["ok", "error"] = "ok",
    ) -> TelemetryEventRecord:
        if math.isfinite(duration_ms) and duration_ms >= 0.0:
            with self._lock:
                self._phase_b_ms.append(float(duration_ms))
        return self.record_event(
            category="phase_b_commit",
            status=status,
            project_id=project_id,
            duration_ms=duration_ms,
        )

    def record_outbox_outcome(
        self,
        state: str,
        *,
        project_id: int | None = None,
        retry_count: int = 0,
    ) -> TelemetryEventRecord:
        norm = str(state or "").upper()
        with self._lock:
            if norm in ("FAILED_RETRYABLE", "RETRYING") or retry_count > 0:
                self._outbox_retry_count += max(1, int(retry_count))
            if norm == "DEAD_LETTER":
                self._outbox_dead_letter_count += 1
        status: Literal["ok", "error", "retrying"] = (
            "error" if norm == "DEAD_LETTER" else ("retrying" if norm in ("FAILED_RETRYABLE", "RETRYING") else "ok")
        )
        return self.record_event(
            category="outbox",
            status=status,
            project_id=project_id,
            attributes={"outbox_state": norm, "retry_count": int(retry_count)},
        )

    def record_cad2d_background_check(
        self,
        *,
        bg_check_ms: float,
        osnap_ms: float | None = None,
        project_id: int | None = None,
        segment_count: int = 0,
    ) -> TelemetryEventRecord:
        with self._lock:
            if math.isfinite(bg_check_ms) and bg_check_ms >= 0.0:
                self._cad2d_bg_ms.append(float(bg_check_ms))
            if osnap_ms is not None and math.isfinite(osnap_ms) and osnap_ms >= 0.0:
                self._osnap_ms.append(float(osnap_ms))
        return self.record_event(
            category="cad2d_bg_check",
            status="paused" if bg_check_ms > CAD2D_BG_P95_SLA_MS else "ok",
            project_id=project_id,
            duration_ms=bg_check_ms,
            attributes={"osnap_ms": osnap_ms, "segment_count": int(segment_count)},
        )

    def evaluate_proactive_cad2d_gate(self) -> Cad2dBackgroundSlaStats:
        flag_on = bool(getattr(settings, "ASSISTANT_PROACTIVE_CAD2D_CHECKS_ENABLED", False))
        with self._lock:
            osnap_vals = list(self._osnap_ms)
            bg_vals = list(self._cad2d_bg_ms)
        osnap_p50 = _percentile(osnap_vals, 50.0)
        osnap_p95 = _percentile(osnap_vals, 95.0)
        bg_p50 = _percentile(bg_vals, 50.0)
        bg_p95 = _percentile(bg_vals, 95.0)
        samples = max(len(osnap_vals), len(bg_vals))

        pause_reason: str | None = None
        allowed = flag_on
        if osnap_vals and osnap_p95 > OSNAP_P95_SLA_MS:
            allowed = False
            pause_reason = f"OSNAP p95 {osnap_p95:.2f} ms exceeds {OSNAP_P95_SLA_MS} ms SLA; proactive CAD2D checks paused."
        elif bg_vals and bg_p95 > CAD2D_BG_P95_SLA_MS:
            allowed = False
            pause_reason = f"CAD2D background check p95 {bg_p95:.2f} ms exceeds {CAD2D_BG_P95_SLA_MS} ms SLA; auto-check paused."
        elif not flag_on:
            pause_reason = "ASSISTANT_PROACTIVE_CAD2D_CHECKS_ENABLED is disabled."

        return Cad2dBackgroundSlaStats(
            osnap_p50_ms=osnap_p50,
            osnap_p95_ms=osnap_p95,
            bg_check_p50_ms=bg_p50,
            bg_check_p95_ms=bg_p95,
            sample_count=samples,
            flag_enabled=flag_on,
            proactive_cad2d_allowed=allowed,
            pause_reason=pause_reason,
        )

    def evaluate_staged_rollout_gate(self) -> StagedRolloutGateStatus:
        with self._lock:
            events = list(self._events)
            draft_p95 = _percentile(list(self._draft_stage_ms), 95.0)
            phase_b_p95 = _percentile(list(self._phase_b_ms), 95.0)
            dead_letters = self._outbox_dead_letter_count
            prev_err = self._previous_error_rate

        err_count = sum(1 for e in events if e.status == "error")
        err_rate = round(err_count / max(1, len(events)), 4) if events else 0.0
        reasons: list[str] = []
        if dead_letters > 0:
            reasons.append(f"outbox dead-letter count is {dead_letters} (> 0)")
        if phase_b_p95 > PHASE_B_COMMIT_P95_SLA_MS:
            reasons.append(f"phase B commit p95 {phase_b_p95:.2f} ms > {PHASE_B_COMMIT_P95_SLA_MS} ms")
        if draft_p95 > DRAFT_STAGE_P95_SLA_MS:
            reasons.append(f"draft stage p95 {draft_p95:.2f} ms > {DRAFT_STAGE_P95_SLA_MS} ms")
        if events and err_rate > prev_err + 0.02:
            reasons.append(f"error rate {err_rate:.4f} regressed vs baseline {prev_err:.4f}")

        return StagedRolloutGateStatus(
            gate_passed=len(reasons) == 0,
            current_error_rate=err_rate,
            previous_error_rate=prev_err,
            draft_stage_p95_ms=draft_p95,
            phase_b_lock_p95_ms=phase_b_p95,
            outbox_dead_letter_count=dead_letters,
            reasons=reasons,
        )

    def snapshot(self, *, recent_limit: int = 20) -> AssistantTelemetrySnapshot:
        cad2d_sla = self.evaluate_proactive_cad2d_gate()
        rollout_gate = self.evaluate_staged_rollout_gate()
        with self._lock:
            draft_vals = list(self._draft_stage_ms)
            phase_b_vals = list(self._phase_b_ms)
            recent = list(self._events)[-recent_limit:]
            total = self._total_events
            scrubbed = self._pii_scrubbed_fields
            retries = self._outbox_retry_count
            dead_letters = self._outbox_dead_letter_count

        return AssistantTelemetrySnapshot(
            generated_at=_utcnow_iso(),
            total_events=total,
            pii_scrubbed_fields=scrubbed,
            draft_stage_p50_ms=_percentile(draft_vals, 50.0),
            draft_stage_p95_ms=_percentile(draft_vals, 95.0),
            phase_b_lock_p50_ms=_percentile(phase_b_vals, 50.0),
            phase_b_lock_p95_ms=_percentile(phase_b_vals, 95.0),
            outbox_retry_count=retries,
            outbox_dead_letter_count=dead_letters,
            cad2d_sla=cad2d_sla,
            staged_rollout_gate=rollout_gate,
            recent_events=recent,
        )


_TELEMETRY_RECORDER = AssistantTelemetryRecorder()


def get_telemetry_recorder() -> AssistantTelemetryRecorder:
    return _TELEMETRY_RECORDER
