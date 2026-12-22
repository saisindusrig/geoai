"""Persistent entity identity, monotonic DXF handle allocation, and STRUVO_CAD2D XDATA codec."""

from __future__ import annotations

import hashlib
import json
import math
from typing import Any
from uuid import uuid4

XDATA_APPID = "STRUVO_CAD2D"
XDATA_SCHEMA_VERSION = 1
_MIN_HANDLE_INT = 0x100
_MAX_DXF_STR_LEN = 255
_CHUNK_PAYLOAD_LEN = 200


def new_entity_id(prefix: str = "ent") -> str:
    """Generate a collision-resistant stable entity ID."""
    clean_prefix = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in (prefix or "ent")).strip("_") or "ent"
    return f"{clean_prefix}_{uuid4().hex[:12]}"


def make_stable_id(prefix: str, seed: str) -> str:
    """Generate a deterministic stable ID from a seed string."""
    clean_prefix = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in (prefix or "ent")).strip("_") or "ent"
    digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:12]
    return f"{clean_prefix}_{digest}"


def parse_hex_handle(handle: str | None) -> int | None:
    """Parse a hexadecimal DXF handle string into a positive integer."""
    if not handle or not isinstance(handle, str):
        return None
    cleaned = handle.strip().upper()
    if cleaned.startswith("0X"):
        cleaned = cleaned[2:]
    if not cleaned:
        return None
    try:
        val = int(cleaned, 16)
    except ValueError:
        return None
    return val if val > 0 else None


def format_hex_handle(value: int) -> str:
    """Format an integer handle as uppercase hex without 0x prefix."""
    if value < 1:
        raise ValueError("DXF handle integer must be >= 1.")
    return format(value, "X")


class HandleAllocator:
    """Monotonic hexadecimal DXF handle allocator starting at '100' (0x100)."""

    def __init__(self, start_hex: str = "100", used_handles: set[str] | None = None) -> None:
        start_val = parse_hex_handle(start_hex) or _MIN_HANDLE_INT
        self._next_int: int = max(_MIN_HANDLE_INT, start_val)
        self._used: set[str] = set()
        if used_handles:
            for h in used_handles:
                parsed = parse_hex_handle(h)
                if parsed is not None:
                    norm = format_hex_handle(parsed)
                    self._used.add(norm)
                    if parsed >= self._next_int:
                        self._next_int = parsed + 1

    @classmethod
    def from_document(cls, doc: Any) -> "HandleAllocator":
        """Initialize allocator scanning all handles present in a CadDocumentV1 or dict."""
        used: set[str] = set()
        if isinstance(doc, dict):
            collections = [
                doc.get("entities") or [],
                doc.get("walls") or [],
                doc.get("openings") or [],
                doc.get("rooms") or [],
                doc.get("underlays") or [],
            ]
        else:
            collections = [
                getattr(doc, "entities", []) or [],
                getattr(doc, "walls", []) or [],
                getattr(doc, "openings", []) or [],
                getattr(doc, "rooms", []) or [],
                getattr(doc, "underlays", []) or [],
            ]
        for items in collections:
            for item in items:
                h = item.get("dxf_handle") if isinstance(item, dict) else getattr(item, "dxf_handle", None)
                if isinstance(h, str) and h.strip():
                    used.add(h.strip().upper())
        return cls(start_hex="100", used_handles=used)

    @property
    def next_handle(self) -> str:
        return format_hex_handle(self._next_int)

    def register(self, handle: str) -> str:
        parsed = parse_hex_handle(handle)
        if parsed is None:
            raise ValueError(f"Invalid hex DXF handle: {handle!r}")
        norm = format_hex_handle(parsed)
        self._used.add(norm)
        if parsed >= self._next_int:
            self._next_int = parsed + 1
        return norm

    def allocate(self, preferred: str | None = None) -> str:
        """Return normalized preferred handle if valid and >= 0x100 and unused; otherwise allocate next."""
        if preferred is not None:
            parsed = parse_hex_handle(preferred)
            if parsed is not None and parsed >= _MIN_HANDLE_INT:
                norm = format_hex_handle(parsed)
                if norm not in self._used:
                    return self.register(norm)
        while format_hex_handle(self._next_int) in self._used:
            self._next_int += 1
        allocated = format_hex_handle(self._next_int)
        self._used.add(allocated)
        self._next_int += 1
        return allocated


def _sanitize_for_json(obj: Any) -> Any:
    if isinstance(obj, float):
        if not math.isfinite(obj):
            raise ValueError(f"Non-finite float {obj!r} cannot be encoded in STRUVO_CAD2D XDATA.")
        return obj
    if isinstance(obj, dict):
        return {str(k): _sanitize_for_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_sanitize_for_json(v) for v in obj]
    return obj


def encode_struvo_xdata(
    payload: dict[str, Any],
    *,
    schema_version: int = XDATA_SCHEMA_VERSION,
) -> list[tuple[int, Any]]:
    """Encode a semantic entity payload into ezdxf-safe STRUVO_CAD2D XDATA tags.

    Uses DXF XDATA group codes:
    - 1070: 16-bit integer (schema version & chunk count)
    - 1040: IEEE-754 float64 (optional numeric scalar fast-path)
    - 1000: ASCII/UTF-8 string <= 255 chars (chunked JSON payload + ID/KIND tags)
    """
    clean = _sanitize_for_json(payload)
    tags: list[tuple[int, Any]] = [
        (1070, int(max(-32768, min(32767, schema_version)))),
    ]
    entity_id = clean.get("entity_id")
    if isinstance(entity_id, str) and entity_id:
        tags.append((1000, f"ID:{entity_id[:240]}"))
    kind = clean.get("kind")
    if isinstance(kind, str) and kind:
        tags.append((1000, f"KIND:{kind[:240]}"))
    dxf_handle = clean.get("dxf_handle")
    if isinstance(dxf_handle, str) and dxf_handle:
        tags.append((1000, f"HDL:{dxf_handle[:32]}"))

    # Optional numeric fast-path scalar (e.g., thickness_m or radius_m) using 1040
    for num_key in ("thickness_m", "radius_m", "height_m"):
        val = clean.get(num_key)
        if isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val)):
            tags.append((1040, float(val)))
            break

    raw_json = json.dumps(clean, separators=(",", ":"), sort_keys=True, ensure_ascii=True)
    chunks = [raw_json[i : i + _CHUNK_PAYLOAD_LEN] for i in range(0, max(1, len(raw_json)), _CHUNK_PAYLOAD_LEN)]
    tags.append((1070, len(chunks)))
    for idx, chunk in enumerate(chunks):
        entry = f"J{idx}:{chunk}"
        if len(entry) > _MAX_DXF_STR_LEN:
            raise ValueError(f"XDATA chunk exceeded {_MAX_DXF_STR_LEN} bytes.")
        tags.append((1000, entry))
    return tags


def decode_struvo_xdata(tags: list[Any]) -> dict[str, Any]:
    """Decode STRUVO_CAD2D XDATA tags (tuples or ezdxf DXFTag instances) into a dict."""
    json_chunks: dict[int, str] = {}
    fallback: dict[str, Any] = {}
    for tag in tags:
        if isinstance(tag, tuple) and len(tag) >= 2:
            code, value = int(tag[0]), tag[1]
        else:
            code = int(getattr(tag, "code", -1))
            value = getattr(tag, "value", None)
        if code == 1000 and isinstance(value, str):
            if value.startswith("ID:"):
                fallback["entity_id"] = value[3:]
            elif value.startswith("KIND:"):
                fallback["kind"] = value[5:]
            elif value.startswith("HDL:"):
                fallback["dxf_handle"] = value[4:]
            elif value.startswith("J") and ":" in value:
                prefix, body = value.split(":", 1)
                idx_str = prefix[1:]
                if idx_str.isdigit():
                    json_chunks[int(idx_str)] = body
    if json_chunks:
        ordered = "".join(json_chunks[idx] for idx in sorted(json_chunks.keys()))
        try:
            decoded = json.loads(ordered)
            if isinstance(decoded, dict):
                return decoded
        except json.JSONDecodeError:
            pass
    return fallback


def ensure_appid_registered(dxf_doc: Any, appid: str = XDATA_APPID) -> None:
    """Register XDATA APPID in an ezdxf Drawing if not already registered."""
    if appid not in dxf_doc.appids:
        dxf_doc.appids.add(appid)


def ensure_document_identities(doc: Any) -> Any:
    """Assign missing entity_id and monotonic hex dxf_handle on all document items."""
    allocator = HandleAllocator.from_document(doc)
    collections = (
        ("ent", getattr(doc, "entities", [])),
        ("wall", getattr(doc, "walls", [])),
        ("op", getattr(doc, "openings", [])),
        ("room", getattr(doc, "rooms", [])),
        ("ul", getattr(doc, "underlays", [])),
    )
    for prefix, items in collections:
        for item in items:
            if not getattr(item, "entity_id", None):
                item.entity_id = new_entity_id(prefix)
            item.dxf_handle = allocator.allocate(getattr(item, "dxf_handle", None))
    return doc
