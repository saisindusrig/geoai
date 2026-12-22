"""Zero-Jargon Plain-English Linter for Non-Engineer Clarifications & Owner Summaries."""

from __future__ import annotations

import re
from typing import Final

from pydantic import BaseModel, ConfigDict, Field


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class JargonLintError(ValueError):
    """Raised when non-engineer text contains forbidden structural/engineering jargon."""


class JargonLintViolation(_StrictModel):
    term: str
    matched_text: str
    plain_alternative: str
    start_index: int = Field(ge=0)
    end_index: int = Field(ge=0)


class JargonLintResult(_StrictModel):
    passed: bool
    violations: list[JargonLintViolation] = Field(default_factory=list)
    forbidden_terms_found: list[str] = Field(default_factory=list)
    checked_length: int = Field(ge=0)
    summary: str


# (canonical_label, compiled_pattern, plain_english_replacement)
_FORBIDDEN_JARGON_PATTERNS: Final[tuple[tuple[str, re.Pattern[str], str], ...]] = (
    ("C1", re.compile(r"(?<![A-Za-z0-9])c[_\-\s]?1(?![A-Za-z0-9])", re.IGNORECASE), "beam stability factor"),
    ("prying", re.compile(r"(?<![A-Za-z0-9])prying(?:[_\-\s]+(?:force|q|action))?(?![A-Za-z0-9])", re.IGNORECASE), "bolt tension allowance"),
    ("lambda_LT", re.compile(r"(?:lambda|λ)[_\-\s]*lt(?![A-Za-z0-9])", re.IGNORECASE), "beam slenderness"),
    ("panel zone", re.compile(r"\bpanel[_\-\s]+zone\b", re.IGNORECASE), "column-beam joint"),
    ("Vpz", re.compile(r"(?<![A-Za-z0-9])v[_\-\s]?pz(?![A-Za-z0-9])", re.IGNORECASE), "joint shear check"),
    ("Ld", re.compile(r"(?<![A-Za-z0-9])l[_\-\s]?d(?![A-Za-z0-9])", re.IGNORECASE), "steel bar anchorage length"),
    ("development length", re.compile(r"\bdevelopment[_\-\s]+length\b", re.IGNORECASE), "steel bar anchorage length"),
    ("buckling class", re.compile(r"\bbuckling[_\-\s]+class\b", re.IGNORECASE), "column strength category"),
    ("Perry-Robertson", re.compile(r"\bperry[_\-\s]+robertson\b", re.IGNORECASE), "column strength calculation"),
    ("Timoshenko", re.compile(r"\btimoshenko\b", re.IGNORECASE), "3D frame analysis"),
    ("Bredt-Batho", re.compile(r"\bbredt[_\-\s]+batho\b", re.IGNORECASE), "torsion calculation"),
    ("von Karman", re.compile(r"\bvon[_\-\s]+k[aá]rm[aá]n\b", re.IGNORECASE), "thin-plate strength check"),
    ("gamma_m0", re.compile(r"(?:gamma|γ)[_\-\s]*m[_\-\s]?0(?![A-Za-z0-9])", re.IGNORECASE), "material safety factor"),
    ("CCD cone", re.compile(r"\bccd[_\-\s]+cone\b", re.IGNORECASE), "anchor concrete pull-out check"),
    ("hsfg", re.compile(r"(?<![A-Za-z0-9])h\.?\s*s\.?\s*f\.?\s*g\.?(?![A-Za-z0-9])", re.IGNORECASE), "high-strength structural bolts"),
    ("slab base", re.compile(r"\bslab[_\-\s]+base\b", re.IGNORECASE), "steel column base plate"),
    ("duct friction rate", re.compile(r"\bduct[_\-\s]+friction[_\-\s]+rate\b", re.IGNORECASE), "airflow sizing"),
    ("psychrometric enthalpy", re.compile(r"\bpsychrometric[_\-\s]+enthalpy\b", re.IGNORECASE), "air cooling energy"),
    ("subgrade modulus", re.compile(r"\bsubgrade[_\-\s]+modulus\b", re.IGNORECASE), "soil stiffness"),
    ("clothoid parameter", re.compile(r"\bclothoid[_\-\s]+parameter\b", re.IGNORECASE), "road curve transition"),
    ("short-circuit mva", re.compile(r"\bshort[_\-\s]+circuit[_\-\s]+mva\b", re.IGNORECASE), "electrical fault level"),
    ("incident energy", re.compile(r"\bincident[_\-\s]+energy\b", re.IGNORECASE), "arc flash heat level"),
)


def lint_plain_english(text: str) -> JargonLintResult:
    """Inspect user-facing text for forbidden technical jargon and return a strict JargonLintResult."""
    content = str(text or "")
    violations: list[JargonLintViolation] = []
    seen_spans: set[tuple[int, int, str]] = set()

    for canonical_term, pattern, plain_alt in _FORBIDDEN_JARGON_PATTERNS:
        for match in pattern.finditer(content):
            span = (match.start(), match.end(), canonical_term)
            if span in seen_spans:
                continue
            seen_spans.add(span)
            violations.append(
                JargonLintViolation(
                    term=canonical_term,
                    matched_text=match.group(0),
                    plain_alternative=plain_alt,
                    start_index=match.start(),
                    end_index=match.end(),
                )
            )

    violations.sort(key=lambda v: (v.start_index, v.end_index))
    terms_found = list(dict.fromkeys(v.term for v in violations))
    passed = len(violations) == 0
    summary = (
        "Plain-English check passed with zero technical jargon."
        if passed
        else f"Detected {len(violations)} forbidden technical jargon term(s): {', '.join(terms_found)}."
    )
    return JargonLintResult(
        passed=passed,
        violations=violations,
        forbidden_terms_found=terms_found,
        checked_length=len(content),
        summary=summary,
    )


def assert_plain_english(text: str, *, context_label: str = "non-engineer output") -> str:
    """Validate text with `lint_plain_english` and raise `JargonLintError` if any jargon is present."""
    res = lint_plain_english(text)
    if not res.passed:
        raise JargonLintError(f"{context_label} failed plain-English jargon lint: {res.summary}")
    return text


def sanitize_plain_english(text: str) -> str:
    """Replace any forbidden engineering jargon terms with plain-English equivalents."""
    cleaned = str(text or "")
    for _term, pattern, plain_alt in _FORBIDDEN_JARGON_PATTERNS:
        cleaned = pattern.sub(plain_alt, cleaned)
    return cleaned
