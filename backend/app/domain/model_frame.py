"""Exact numeric frame comparison, independent of JSON number spelling."""
from math import isfinite

FIELDS = frozenset({'lng', 'lat', 'elevation_m', 'heading_deg'})


def same_model_frame(left, right):
    # No tolerance, coordinate conversion, heading wrapping or default values.
    # Reject booleans (Python otherwise equates False and 0), strings and NaN.
    return (isinstance(left, dict) and isinstance(right, dict)
            and left.keys() == right.keys() == FIELDS
            and all(type(left[k]) in (int, float) and type(right[k]) in (int, float)
                    and isfinite(left[k]) and isfinite(right[k])
                    and left[k] == right[k] for k in FIELDS))


def browser_json_numbers(value):
    """Copy newly generated JSON with integral floats in browser wire form.

    JSON.parse/stringify drops '.0'. Normalize before issuing candidate hashes,
    rather than weakening a digest check when Save comes back from the browser.
    Never rewrite historical records or round any nonintegral coordinates.
    """
    if isinstance(value, dict):
        return {k: browser_json_numbers(v) for k, v in value.items()}
    if isinstance(value, list):
        return [browser_json_numbers(v) for v in value]
    if type(value) is float and isfinite(value) and abs(value) <= 2**53 and value.is_integer():
        return int(value)
    return value
