"""One JSON decoder for provider envelopes, tools and structured plans."""
import json
import math


def _pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def _finite(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("Nonfinite JSON number")
    return number


def strict_json(text):
    try:
        return json.loads(text, object_pairs_hook=_pairs, parse_constant=_finite, parse_float=_finite)
    except RecursionError as exc:
        raise ValueError("JSON nesting limit exceeded") from exc


def object_json(text, *, fenced=False):
    if fenced and isinstance(text, str):
        text = text.strip()
        if text.startswith("```") and text.endswith("```"):
            header, _, rest = text.partition("\n")
            if header.lower().strip() in ("```", "```json"):
                text = rest[:-3]
    value = strict_json(text)
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object")
    return value
