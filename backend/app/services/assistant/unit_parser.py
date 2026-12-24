"""Multilingual engineering dimension & unit parser (English + 9 Indian languages + Hinglish).

Converts user-entered dimensions, footprints, heights, spans, and areas across
English, Hindi, Telugu, Tamil, Kannada, Malayalam, Marathi, Gujarati, Bengali,
Punjabi, and Hinglish (including Unicode Indic digits and decimal separators) into
canonical SI metres / square metres using exact conversion factors (`1 ft = 0.3048 m`).

Strictly text-based: never requests voice or audio capture permissions.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Literal, Sequence

FT_TO_M: float = 0.3048
INCH_TO_M: float = 0.0254
YARD_TO_M: float = 0.9144
GAJ_TO_M: float = 0.9144
CM_TO_M: float = 0.01
MM_TO_M: float = 0.001
M_TO_M: float = 1.0

SQFT_TO_M2: float = FT_TO_M * FT_TO_M  # 0.09290304 exact
SQM_TO_M2: float = 1.0
SQYD_TO_M2: float = YARD_TO_M * YARD_TO_M  # 0.83612736 exact
CENT_TO_M2: float = 40.468564224  # 1/100 acre exact
GROUND_TO_M2: float = 2400.0 * SQFT_TO_M2  # 222.967296 m^2 (2400 sq ft)
GUNTHA_TO_M2: float = 1089.0 * SQFT_TO_M2  # 101.17141056 m^2 (33 x 33 ft)
ACRE_TO_M2: float = 43560.0 * SQFT_TO_M2  # 4046.8564224 m^2

# Unicode Indic digit blocks -> ASCII '0'..'9'
_INDIC_DIGIT_RANGES: tuple[int, ...] = (
    0x0966,  # Devanagari (Hindi / Marathi): ०-९
    0x0C66,  # Telugu: ౦-౯
    0x0BE6,  # Tamil: ௦-௯
    0x0CE6,  # Kannada: ೦-೯
    0x0D66,  # Malayalam: ൦-൯
    0x0AE6,  # Gujarati: ૦-૯
    0x09E6,  # Bengali: ০-৯
    0x0A66,  # Gurmukhi (Punjabi): ੦-੯
)

_DIGIT_TRANS_TABLE: dict[int, str] = {
    code_start + d: str(d)
    for code_start in _INDIC_DIGIT_RANGES
    for d in range(10)
}
# Fullwidth digits ０-９ (just in case)
for _d in range(10):
    _DIGIT_TRANS_TABLE[0xFF10 + _d] = str(_d)


LengthUnit = Literal["m", "ft", "mm", "cm", "in", "yd"]
AreaUnit = Literal["m2", "sqft", "sqyd", "cent", "ground", "guntha", "acre"]


@dataclass(frozen=True)
class ParsedDimensionPair:
    width_m: float
    depth_m: float
    height_m: float | None = None
    source_unit: LengthUnit = "m"
    raw_width: float = 0.0
    raw_depth: float = 0.0
    raw_height: float | None = None
    raw_text: str = ""


@dataclass(frozen=True)
class ParsedSingleDimension:
    field_key: str
    value_m: float
    source_unit: LengthUnit
    raw_value: float


@dataclass(frozen=True)
class ParsedArea:
    area_m2: float
    source_unit: AreaUnit
    raw_value: float


@dataclass(frozen=True)
class MultilingualEngineeringIntent:
    is_non_english_or_hinglish: bool
    has_design_intent: bool
    has_edit_intent: bool
    has_site_intent: bool
    has_cad2d_intent: bool
    has_delivery_intent: bool
    is_read_only_query: bool
    detected_studios: tuple[str, ...] = field(default_factory=tuple)
    dimension_pair: ParsedDimensionPair | None = None
    named_dimensions: dict[str, float] = field(default_factory=dict)
    areas_m2: tuple[float, ...] = field(default_factory=tuple)


# Unit token lookup tables (lowercased, stripped)
_LENGTH_UNIT_FACTORS: dict[str, tuple[LengthUnit, float]] = {
    # Metres
    "m": ("m", M_TO_M),
    "mtr": ("m", M_TO_M),
    "mtrs": ("m", M_TO_M),
    "meter": ("m", M_TO_M),
    "meters": ("m", M_TO_M),
    "metre": ("m", M_TO_M),
    "metres": ("m", M_TO_M),
    "मीटर": ("m", M_TO_M),
    "मी": ("m", M_TO_M),
    "मी.": ("m", M_TO_M),
    "మీటర్": ("m", M_TO_M),
    "మీటర్లు": ("m", M_TO_M),
    "మీ": ("m", M_TO_M),
    "மீட்டர்": ("m", M_TO_M),
    "மீ": ("m", M_TO_M),
    "ಮೀಟರ್": ("m", M_TO_M),
    "ಮೀ": ("m", M_TO_M),
    "മീറ്റർ": ("m", M_TO_M),
    "മീ": ("m", M_TO_M),
    "મીટર": ("m", M_TO_M),
    "મી": ("m", M_TO_M),
    "মিটার": ("m", M_TO_M),
    "মি": ("m", M_TO_M),
    "ਮੀਟਰ": ("m", M_TO_M),
    "ਮੀ": ("m", M_TO_M),
    # Feet
    "ft": ("ft", FT_TO_M),
    "feet": ("ft", FT_TO_M),
    "foot": ("ft", FT_TO_M),
    "fit": ("ft", FT_TO_M),
    "fut": ("ft", FT_TO_M),
    "f": ("ft", FT_TO_M),
    "'": ("ft", FT_TO_M),
    "′": ("ft", FT_TO_M),
    "फीट": ("ft", FT_TO_M),
    "फुट": ("ft", FT_TO_M),
    "फूट": ("ft", FT_TO_M),
    "फ़ीट": ("ft", FT_TO_M),
    "फ़ुट": ("ft", FT_TO_M),
    "అడుగు": ("ft", FT_TO_M),
    "అడుగులు": ("ft", FT_TO_M),
    "అ": ("ft", FT_TO_M),
    "அடி": ("ft", FT_TO_M),
    "அடிகள்": ("ft", FT_TO_M),
    "ಅಡಿ": ("ft", FT_TO_M),
    "ಅಡಿಗಳು": ("ft", FT_TO_M),
    "അടി": ("ft", FT_TO_M),
    "ફૂટ": ("ft", FT_TO_M),
    "ફુટ": ("ft", FT_TO_M),
    "ফুট": ("ft", FT_TO_M),
    "ਫੁੱਟ": ("ft", FT_TO_M),
    "ਫੁਟ": ("ft", FT_TO_M),
    # Millimetres
    "mm": ("mm", MM_TO_M),
    "millimeter": ("mm", MM_TO_M),
    "millimeters": ("mm", MM_TO_M),
    "millimetre": ("mm", MM_TO_M),
    "millimetres": ("mm", MM_TO_M),
    "मिलीमीटर": ("mm", MM_TO_M),
    "मिमी": ("mm", MM_TO_M),
    "మిమీ": ("mm", MM_TO_M),
    "మిల్లీమీటర్": ("mm", MM_TO_M),
    "மிமீ": ("mm", MM_TO_M),
    "ಮಿಮೀ": ("mm", MM_TO_M),
    "മിമി": ("mm", MM_TO_M),
    "મિમી": ("mm", MM_TO_M),
    "মিমি": ("mm", MM_TO_M),
    "ਮਿਮੀ": ("mm", MM_TO_M),
    # Centimetres
    "cm": ("cm", CM_TO_M),
    "centimeter": ("cm", CM_TO_M),
    "centimeters": ("cm", CM_TO_M),
    "centimetre": ("cm", CM_TO_M),
    "centimetres": ("cm", CM_TO_M),
    "सेमी": ("cm", CM_TO_M),
    "सेंटीमीटर": ("cm", CM_TO_M),
    "సెంమీ": ("cm", CM_TO_M),
    "செமீ": ("cm", CM_TO_M),
    "ಸೆಂಮೀ": ("cm", CM_TO_M),
    "സെമി": ("cm", CM_TO_M),
    "સેમી": ("cm", CM_TO_M),
    "সেমি": ("cm", CM_TO_M),
    "ਸੈਂਮੀ": ("cm", CM_TO_M),
    # Inches
    "in": ("in", INCH_TO_M),
    "inch": ("in", INCH_TO_M),
    "inches": ("in", INCH_TO_M),
    '"': ("in", INCH_TO_M),
    "″": ("in", INCH_TO_M),
    "इंच": ("in", INCH_TO_M),
    "ఇంచు": ("in", INCH_TO_M),
    "ఇంచులు": ("in", INCH_TO_M),
    "அங்குலம்": ("in", INCH_TO_M),
    "ಇಂಚು": ("in", INCH_TO_M),
    "ഇഞ്ച്": ("in", INCH_TO_M),
    "ઇંચ": ("in", INCH_TO_M),
    "ইঞ্চি": ("in", INCH_TO_M),
    "ਇੰਚ": ("in", INCH_TO_M),
    # Yards / Gaj
    "yd": ("yd", YARD_TO_M),
    "yds": ("yd", YARD_TO_M),
    "yard": ("yd", YARD_TO_M),
    "yards": ("yd", YARD_TO_M),
    "gaj": ("yd", GAJ_TO_M),
    "गज": ("yd", GAJ_TO_M),
    "గజం": ("yd", GAJ_TO_M),
    "గజాలు": ("yd", GAJ_TO_M),
    "கஜம்": ("yd", GAJ_TO_M),
    "ಗಜ": ("yd", GAJ_TO_M),
    "ગજ": ("yd", GAJ_TO_M),
    "গজ": ("yd", GAJ_TO_M),
    "ਗਜ਼": ("yd", GAJ_TO_M),
}

_AREA_UNIT_FACTORS: dict[str, tuple[AreaUnit, float]] = {
    "m2": ("m2", SQM_TO_M2),
    "m^2": ("m2", SQM_TO_M2),
    "m²": ("m2", SQM_TO_M2),
    "sqm": ("m2", SQM_TO_M2),
    "sq.m": ("m2", SQM_TO_M2),
    "sq m": ("m2", SQM_TO_M2),
    "square meter": ("m2", SQM_TO_M2),
    "square meters": ("m2", SQM_TO_M2),
    "square metre": ("m2", SQM_TO_M2),
    "square metres": ("m2", SQM_TO_M2),
    "वर्ग मीटर": ("m2", SQM_TO_M2),
    "చదరపు మీటర్": ("m2", SQM_TO_M2),
    "చదరపు మీటర్లు": ("m2", SQM_TO_M2),
    "சதுர மீட்டர்": ("m2", SQM_TO_M2),
    "ಚದರ ಮೀಟರ್": ("m2", SQM_TO_M2),
    "ചതുരശ്ര മീറ്റർ": ("m2", SQM_TO_M2),
    "ચોરસ મીટર": ("m2", SQM_TO_M2),
    "বর্গ মিটার": ("m2", SQM_TO_M2),
    "ਵਰਗ ਮੀਟਰ": ("m2", SQM_TO_M2),
    "sqft": ("sqft", SQFT_TO_M2),
    "sq.ft": ("sqft", SQFT_TO_M2),
    "sq ft": ("sqft", SQFT_TO_M2),
    "sft": ("sqft", SQFT_TO_M2),
    "ft2": ("sqft", SQFT_TO_M2),
    "ft^2": ("sqft", SQFT_TO_M2),
    "ft²": ("sqft", SQFT_TO_M2),
    "square feet": ("sqft", SQFT_TO_M2),
    "square foot": ("sqft", SQFT_TO_M2),
    "वर्ग फीट": ("sqft", SQFT_TO_M2),
    "वर्ग फुट": ("sqft", SQFT_TO_M2),
    "वर्ग फूट": ("sqft", SQFT_TO_M2),
    "स्क्वायर फीट": ("sqft", SQFT_TO_M2),
    "చదరపు అడుగులు": ("sqft", SQFT_TO_M2),
    "చదరపు అడుగు": ("sqft", SQFT_TO_M2),
    "சதுர அடி": ("sqft", SQFT_TO_M2),
    "ಚದರ ಅಡಿ": ("sqft", SQFT_TO_M2),
    "ചതുരശ്ര അടി": ("sqft", SQFT_TO_M2),
    "ચોરસ ફૂટ": ("sqft", SQFT_TO_M2),
    "বর্গ ফুট": ("sqft", SQFT_TO_M2),
    "ਵਰਗ ਫੁੱਟ": ("sqft", SQFT_TO_M2),
    "sqyd": ("sqyd", SQYD_TO_M2),
    "sq.yd": ("sqyd", SQYD_TO_M2),
    "sq yd": ("sqyd", SQYD_TO_M2),
    "sq gaj": ("sqyd", SQYD_TO_M2),
    "gaj": ("sqyd", SQYD_TO_M2),
    "square yard": ("sqyd", SQYD_TO_M2),
    "square yards": ("sqyd", SQYD_TO_M2),
    "वर्ग गज": ("sqyd", SQYD_TO_M2),
    "చదరపు గజాలు": ("sqyd", SQYD_TO_M2),
    "cent": ("cent", CENT_TO_M2),
    "cents": ("cent", CENT_TO_M2),
    "సెంట్": ("cent", CENT_TO_M2),
    "సెంట్లు": ("cent", CENT_TO_M2),
    "சென்ட்": ("cent", CENT_TO_M2),
    "ಸೆಂಟ್": ("cent", CENT_TO_M2),
    "സെന്റ്": ("cent", CENT_TO_M2),
    "ground": ("ground", GROUND_TO_M2),
    "grounds": ("ground", GROUND_TO_M2),
    "கிரவுண்ட்": ("ground", GROUND_TO_M2),
    "guntha": ("guntha", GUNTHA_TO_M2),
    "gunthas": ("guntha", GUNTHA_TO_M2),
    "gunta": ("guntha", GUNTHA_TO_M2),
    "गुंठा": ("guntha", GUNTHA_TO_M2),
    "ગુંઠા": ("guntha", GUNTHA_TO_M2),
    "acre": ("acre", ACRE_TO_M2),
    "acres": ("acre", ACRE_TO_M2),
    "एकड़": ("acre", ACRE_TO_M2),
    "ఎకరం": ("acre", ACRE_TO_M2),
    "ఎకరాలు": ("acre", ACRE_TO_M2),
    "ஏக்கர்": ("acre", ACRE_TO_M2),
}

# Build sorted token alternations (longest-first so 'millimetres' matches before 'm')
_LENGTH_TOKENS_SORTED = sorted(_LENGTH_UNIT_FACTORS.keys(), key=len, reverse=True)
_ASCII_LENGTH_TOKENS = [t for t in _LENGTH_TOKENS_SORTED if re.fullmatch(r"[a-z]+", t)]
_SYMBOL_LENGTH_TOKENS = [t for t in _LENGTH_TOKENS_SORTED if t in ("'", "′", '"', "″")]
_INDIC_LENGTH_TOKENS = [t for t in _LENGTH_TOKENS_SORTED if t not in _ASCII_LENGTH_TOKENS and t not in _SYMBOL_LENGTH_TOKENS]

_LENGTH_UNIT_PATTERN = (
    r"(?:"
    + "|".join(re.escape(t) for t in _SYMBOL_LENGTH_TOKENS)
    + r"|(?:(?<=[\d\s])(?:"
    + "|".join(re.escape(t) for t in _INDIC_LENGTH_TOKENS)
    + r")(?![\u0900-\u0DFF]))"
    + r"|(?:"
    + "|".join(rf"{re.escape(t)}\b" for t in _ASCII_LENGTH_TOKENS)
    + r"))"
)

_AREA_TOKENS_SORTED = sorted(_AREA_UNIT_FACTORS.keys(), key=len, reverse=True)
_AREA_UNIT_PATTERN = r"(?:" + "|".join(
    rf"{re.escape(t)}\b" if re.fullmatch(r"[a-z0-9. ]+", t) and not t.endswith(("²",)) else re.escape(t)
    for t in _AREA_TOKENS_SORTED
) + r")"

# Dimension separator: x, ×, *, by, गुणा, बाय, బై, பெருக்கல்
_DIM_SEP_PATTERN = r"(?:\s*(?:[x×*]|by|गुणा|बाय|బై)\s*)"


def normalize_numeric_text(text: str) -> str:
    """Normalize Indic digits, middle dots, commas used as decimal points, and whitespace."""
    if not text:
        return ""
    # 1. Translate Indic & fullwidth digits to ASCII 0-9
    out = text.translate(_DIGIT_TRANS_TABLE)
    # 2. Normalize middle dots used as decimal separators between digits
    out = re.sub(r"(?<=\d)[·•](?=\d)", ".", out)
    # 3. Normalize comma decimal separators like 30,5 -> 30.5 (while keeping 1,000 -> 1000)
    out = re.sub(r"(?<=\d),(?=\d{1,2}(?!\d))", ".", out)
    out = re.sub(r"(?<=\d),(?=\d{3}\b)", "", out)
    # 4. Normalize dashes/multiplication variants
    out = out.replace("—", " ").replace("–", " ")
    return out


def _resolve_length_unit(token: str | None, default_unit: LengthUnit = "m") -> tuple[LengthUnit, float]:
    if not token:
        if default_unit == "ft":
            return ("ft", FT_TO_M)
        return ("m", M_TO_M)
    cleaned = token.strip().lower()
    if cleaned in _LENGTH_UNIT_FACTORS:
        return _LENGTH_UNIT_FACTORS[cleaned]
    return (default_unit, FT_TO_M if default_unit == "ft" else M_TO_M)


def parse_dimension_pairs(text: str, *, default_unit: LengthUnit = "m") -> list[ParsedDimensionPair]:
    """Parse all W x D [x H] expressions in English, Hinglish, or Indian languages into metres."""
    norm = normalize_numeric_text(text)
    if not norm:
        return []

    num = r"(\d+(?:\.\d+)?)"
    opt_u = rf"(?:\s*({_LENGTH_UNIT_PATTERN}))?"
    pattern = re.compile(
        rf"(?<![a-z0-9.]){num}{opt_u}{_DIM_SEP_PATTERN}{num}{opt_u}"
        rf"(?:{_DIM_SEP_PATTERN}{num}{opt_u})?",
        re.IGNORECASE,
    )

    results: list[ParsedDimensionPair] = []
    for m in pattern.finditer(norm):
        raw_w = float(m.group(1))
        u_w_tok = m.group(2)
        raw_d = float(m.group(3))
        u_d_tok = m.group(4)
        raw_h_str = m.group(5)
        u_h_tok = m.group(6)

        # Shared trailing unit takes precedence for operands without their own unit:
        # e.g. "30 x 60 feet" -> u_w_tok=None, u_d_tok="feet" -> both are feet!
        trailing_tok = u_h_tok or u_d_tok or u_w_tok
        unit_name, trailing_factor = _resolve_length_unit(trailing_tok, default_unit=default_unit)
        w_unit, w_factor = _resolve_length_unit(u_w_tok, default_unit=unit_name) if u_w_tok else (unit_name, trailing_factor)
        d_unit, d_factor = _resolve_length_unit(u_d_tok, default_unit=unit_name) if u_d_tok else (unit_name, trailing_factor)

        w_m = round(raw_w * w_factor, 6)
        d_m = round(raw_d * d_factor, 6)
        h_m: float | None = None
        raw_h: float | None = None
        if raw_h_str is not None:
            raw_h = float(raw_h_str)
            _, h_factor = _resolve_length_unit(u_h_tok, default_unit=unit_name) if u_h_tok else (unit_name, trailing_factor)
            h_m = round(raw_h * h_factor, 6)

        # Pick canonical source unit
        src_unit = w_unit if u_w_tok else (d_unit if u_d_tok else unit_name)
        results.append(
            ParsedDimensionPair(
                width_m=w_m,
                depth_m=d_m,
                height_m=h_m,
                source_unit=src_unit,
                raw_width=raw_w,
                raw_depth=raw_d,
                raw_height=raw_h,
                raw_text=m.group(0).strip(),
            )
        )
    return results


_NAMED_FIELD_PATTERNS: tuple[tuple[str, str], ...] = (
    ("width_m", r"(?:building_width_m|deck_width_m|footprint_width_m|width|wide|चौड़ाई|चौडाई|చౌడల్పు|వెడల్పు|அகலம்|ಅಗಲ|വീതി|પહોળાઈ|প্রস্থ|ਚੌੜਾਈ)"),
    ("depth_m", r"(?:building_depth_m|footprint_depth_m|depth|deep|गहराई|లోతు|ஆழம்|ಆಳ|ആഴം|ઊંડાઈ|গভীরতা|ਡੂੰਘਾਈ)"),
    ("length_m", r"(?:total\s+length|length_m|length|long|लंबाई|लम्बाई|పొడవు|நீளம்|ಉದ್ದ|നീളം|લંબાઈ|দৈর্ঘ্য|ਲੰਬਾਈ)"),
    ("span_length_m", r"(?:clear\s+span|main\s+span|span(?:\s+length)?|स्पैन|స్పాన్|ஸ்பான்)"),
    ("floor_height_m", r"(?:floor[- ]to[- ]floor|floor\s+height|story\s+height|storey\s+height|मंजिल\s*ऊंचाई)"),
    ("clearance_m", r"(?:vertical\s+clearance|clear\s+inside\s+height|clear\s+eave\s+height|eave\s+height|clearance|headroom)"),
    ("height_m", r"(?:building\s+height|total\s+height|height|ऊंचाई|ऊँचाई|ఎత్తు|உயரம்|ಎತ್ತರ|ഉയരം|ઊંચાઈ|উচ্চতা|ਉਚਾਈ)"),
    ("bay_spacing_m", r"(?:bay\s+spacing|column\s+grid|grid\s+spacing)"),
    ("foundation_depth_m", r"(?:pile\s+depth|foundation\s+depth|embedment|नींव\s*गहराई)"),
    ("overhang_m", r"(?:overhang|cantilever(?:\s+eave|\s+length)?|eave\s+projection)"),
)


def parse_named_dimensions(text: str, *, default_unit: LengthUnit = "m") -> dict[str, ParsedSingleDimension]:
    """Parse named single dimensions (width, depth, length, height, span, clearance) in metres."""
    norm = normalize_numeric_text(text)
    if not norm:
        return {}
    found: dict[str, ParsedSingleDimension] = {}

    # 1. Explicit "<label> [: =]? <number> <unit?>"
    for field_key, label_pat in _NAMED_FIELD_PATTERNS:
        pat = re.compile(
            rf"(?<![a-z0-9]){label_pat}\s*[:=]?\s*(-?\s*\d+(?:\.\d+)?)\s*({_LENGTH_UNIT_PATTERN})?",
            re.IGNORECASE,
        )
        m = pat.search(norm)
        if m:
            raw_val = abs(float(m.group(1).replace(" ", "")))
            u_name, factor = _resolve_length_unit(m.group(2), default_unit=default_unit)
            found[field_key] = ParsedSingleDimension(
                field_key=field_key,
                value_m=round(raw_val * factor, 6),
                source_unit=u_name,
                raw_value=raw_val,
            )

    # 2. Prefix "<number> <unit> <adjective/role>" e.g. "10 ft tall", "30 feet wide", "8 मीटर ऊंचा"
    prefix_rules: tuple[tuple[str, str], ...] = (
        ("width_m", r"(?:wide|width|span|clear\s*span|चौड़ा|चौडा|వెడల్పు|அகலம்)"),
        ("depth_m", r"(?:long|length|deep|depth|लंबा|लम्बा|పొడవు|நீளம்)"),
        ("clearance_m", r"(?:clear|eave|clearance|headroom)"),
        ("height_m", r"(?:high|height|tall|ऊंचा|ऊँचा|ఎత్తు|உயரம்|ಎತ್ತರ|ഉയരം|ઊંચાઈ|উচ্চতা|ਉਚਾਈ)"),
        ("span_length_m", r"(?:span|clear\s+span)"),
        ("overhang_m", r"(?:overhangs?|cantilevers?)"),
    )
    for field_key, role_pat in prefix_rules:
        if field_key in found:
            continue
        pat = re.compile(
            rf"(?<![a-z0-9.])(\d+(?:\.\d+)?)\s*[-\s]*({_LENGTH_UNIT_PATTERN})\s+{role_pat}(?![a-z0-9])",
            re.IGNORECASE,
        )
        m = pat.search(norm)
        if m:
            raw_val = float(m.group(1))
            u_name, factor = _resolve_length_unit(m.group(2), default_unit=default_unit)
            found[field_key] = ParsedSingleDimension(
                field_key=field_key,
                value_m=round(raw_val * factor, 6),
                source_unit=u_name,
                raw_value=raw_val,
            )

    return found


def parse_areas(text: str) -> list[ParsedArea]:
    """Parse area expressions (sq ft, sq m, sq yd, gaj, cent, ground, guntha, acre) into m^2."""
    norm = normalize_numeric_text(text)
    if not norm:
        return []
    pat = re.compile(
        rf"(?<![a-z0-9.])(\d+(?:\.\d+)?)\s*({_AREA_UNIT_PATTERN})",
        re.IGNORECASE,
    )
    out: list[ParsedArea] = []
    for m in pat.finditer(norm):
        raw_val = float(m.group(1))
        tok = re.sub(r"\s+", " ", m.group(2).strip().lower())
        u_info = _AREA_UNIT_FACTORS.get(tok)
        if u_info is None:
            continue
        u_name, factor = u_info
        out.append(ParsedArea(area_m2=round(raw_val * factor, 6), source_unit=u_name, raw_value=raw_val))
    return out


def parse_floor_count(text: str) -> int | None:
    """Parse storey/floor counts across English, Hinglish, and Indic languages."""
    norm = normalize_numeric_text(text).lower()
    if not norm:
        return None
    m_bg = re.search(r"\b(?:(\d+)\s*)?b\s*\+\s*g\s*\+\s*(\d+)\b", norm)
    if m_bg:
        return max(1, min(60, int(m_bg.group(2)) + 1))
    m_g = re.search(r"\bg\s*\+\s*(\d+)\b", norm)
    if m_g:
        return max(1, min(60, int(m_g.group(1)) + 1))
    m_fl = re.search(
        r"(\d+)\s*[-\s]*(?:story|stories|storey|storeys|floor|floors|level|levels|tier|tiers|"
        r"मंजिल|मंजिला|मंज़िल|मंज़िला|तल्ला|अंतస్తు|అంతస్తులు|మాడి|மாடி|ಮಹಡಿ|നില|માળ|তলা|ਮੰਜ਼ਿਲ|manzil|talla)\b",
        norm,
    )
    if m_fl:
        return max(1, min(60, int(m_fl.group(1))))
    return None


def _fmt_num(val: float) -> str:
    if abs(val - round(val)) < 1e-6:
        return str(int(round(val)))
    return f"{val:.3f}".rstrip("0").rstrip(".")


def format_dual_unit(
    meters: float | Sequence[float],
    preferred_unit: LengthUnit = "ft",
) -> str:
    """Format canonical SI metres alongside preferred user unit.

    Examples:
        format_dual_unit((9.144, 18.288), "ft") -> "30 × 60 ft (9.144 × 18.288 m)"
        format_dual_unit(9.144, "ft") -> "30 ft (9.144 m)"
        format_dual_unit((9.144, 18.288), "m") -> "9.144 × 18.288 m (30 × 60 ft)"
    """
    vals = [float(v) for v in meters] if isinstance(meters, (tuple, list)) else [float(meters)]
    if not vals:
        return ""
    m_str = " × ".join(_fmt_num(round(v, 3)) for v in vals) + " m"
    if preferred_unit == "ft":
        ft_str = " × ".join(_fmt_num(round(v / FT_TO_M, 3)) for v in vals) + " ft"
        return f"{ft_str} ({m_str})"
    if preferred_unit == "mm":
        mm_str = " × ".join(_fmt_num(round(v / MM_TO_M, 1)) for v in vals) + " mm"
        return f"{mm_str} ({m_str})"
    if preferred_unit == "cm":
        cm_str = " × ".join(_fmt_num(round(v / CM_TO_M, 2)) for v in vals) + " cm"
        return f"{cm_str} ({m_str})"
    if preferred_unit == "yd":
        yd_str = " × ".join(_fmt_num(round(v / YARD_TO_M, 3)) for v in vals) + " yd"
        return f"{yd_str} ({m_str})"
    if preferred_unit == "in":
        in_str = " × ".join(_fmt_num(round(v / INCH_TO_M, 2)) for v in vals) + " in"
        return f"{in_str} ({m_str})"
    # preferred_unit == "m" -> show metres first, feet secondary
    ft_str = " × ".join(_fmt_num(round(v / FT_TO_M, 3)) for v in vals) + " ft"
    return f"{m_str} ({ft_str})"


_HAS_INDIC_SCRIPT_RE = re.compile(r"[\u0900-\u0D7F]")
_HINGLISH_MARKERS = (
    "banaye", "banao", "banani", "banana", "ghar", "makan", "manzil", "godam",
    "chhat", "kamra", "kamre", "naksha", "zameen", "plot", "fit", "fut", "gaj",
    "batao", "dikhao", "chahiye", "kitna", "kaunsa", "kaisa", "karo", "design karo",
)
_NON_ENGLISH_DESIGN_TOKENS = (
    "बनाओ", "बनाएं", "डिज़ाइन", "डिजाइन", "घर", "भवन", "गोदाम", "शेड", "इमारत", "मकान", "पुल", "सड़क",
    "నిర్మించు", "డిజైన్", "ఇల్లు", "భవనం", "గోదాము", "షెడ్", "వంతెన", "రోడ్డు",
    "வடிவமை", "கட்டு", "வீடு", "கட்டிடம்", "கிடங்கு", "பாலம்",
    "ವಿನ್ಯಾಸ", "ಮನೆ", "ಕಟ್ಟಡ", "ಗೋದಾಮು",
    "രൂപകൽപ്പന", "വീട്", "കെട്ടിടം",
    "बांधा", "इमारत", "घर",
    "ડિઝાઇન", "ઘર", "મકાન",
    "নকশা", "বাড়ি", "ভবন",
    "ਡਿਜ਼ਾਈਨ", "ਘਰ", "ਇਮਾਰਤ",
    "banaye", "banao", "banani", "banana", "ghar", "makan", "godam", "naksha", "design karo",
)
_NON_ENGLISH_CAD2D_TOKENS = (
    "नक्शा", "प्लान", "फ्लोर प्लान", "दीवार", "दरवाजा", "खिड़की", "कमरा",
    "ప్లాన్", "గోడ", "తలుపు", "కిటికీ", "గది",
    "வரைபடம்", "சுவர்", "கதவு", "ஜன்னல்",
    "naksha", "diwar", "darwaza", "khidki", "kamra",
)
_NON_ENGLISH_SITE_TOKENS = (
    "जमीन", "प्लॉट", "भूमि", "दिशा", "धूप", "ढलान",
    "స్థలం", "భూమి", "దిశ", "వాలు",
    "நிலம்", "மனை", "திசை",
    "zameen", "bhoomi", "disha", "dhalan",
)


def extract_engineering_intent(text: str) -> MultilingualEngineeringIntent:
    """Language-agnostic engineering intent detection across English, Hinglish, and 9 Indian scripts."""
    raw = text or ""
    low = normalize_numeric_text(raw).lower()
    has_indic_script = bool(_HAS_INDIC_SCRIPT_RE.search(raw))
    has_hinglish = any(tok in low for tok in _HINGLISH_MARKERS)
    is_non_english_or_hinglish = has_indic_script or has_hinglish

    pairs = parse_dimension_pairs(raw)
    dim_pair = pairs[0] if pairs else None
    named_dims = {k: v.value_m for k, v in parse_named_dimensions(raw).items()}
    areas = tuple(a.area_m2 for a in parse_areas(raw))

    has_design_kw = bool(
        re.search(
            r"\b(create|build|generate|design|brief|prepare|synthesize|simulate|plan|arch|pavilion|truss|bridge|"
            r"structure|steel|warehouse|peb|shed|crane|house|villa|building|office|hospital|school|hotel|floor|storey|story)\b",
            low,
        )
        or any(tok in low for tok in _NON_ENGLISH_DESIGN_TOKENS)
        or dim_pair is not None
        or bool(areas)
    )
    has_edit_kw = bool(
        re.search(r"\b(edit|patch|move|resize|rebar|explode|insert|existing model|selected|update|fix|repair|change|add|remove|delete)\b", low)
    )
    has_site_kw = bool(
        re.search(r"\b(site|parcel|plot|grading|earthwork|cut|fill|terrain|orientation|solar|sun|massing|trade-?offs?|options?|setback|far|mistake)\b", low)
        or any(tok in low for tok in _NON_ENGLISH_SITE_TOKENS)
    )
    has_cad2d_kw = bool(
        re.search(
            r"\b(2d|cad|cad2d|studio|architect\w*|plan|sheet|engine|draw\w*|line|polyline|arc|circle|wall|door|window|room|opening|"
            r"underlay|trace|calibrat\w*|export|publish|dxf|dwg|pdf|svg|ctb|bim|sync|ada|egress|callout|section|dimension|constraint\w*|xref)\b",
            low,
        )
        or any(tok in low for tok in _NON_ENGLISH_CAD2D_TOKENS)
    )
    has_delivery_kw = bool(
        re.search(r"\b(ifc|ids|cde|iso ?19650|publish|suitability|resolution|viewport|lod)\b", low)
    )
    is_read_only_query = (
        not is_non_english_or_hinglish
        and bool(re.match(r"^\s*(how (do|can|should)|explain|inspect|show|what|which|list|read)\b", low))
        and not has_edit_kw
        and not re.search(
            r"\b(create|build|generate|compare|design|brief|prepare|approve|approved|synthesize|simulate|plan|"
            r"arch|pavilion|truss|bridge|structure|steel|warehouse|peb|shed|crane|propagate|recalculate)\b",
            low,
        )
    )

    studios: list[str] = []
    if re.search(r"\b(architect\w*|room|daylight|facade|egress|wall|door|window|house|villa|ghar|makan)\b", low) or any(t in low for t in ("घर", "ఇల్లు", "வீடு", "ಮನೆ", "വീട്", "ઘર", "বাড়ি", "ਘਰ")):
        studios.append("architecture")
    if re.search(r"\b(structur\w*|steel|peb|shed|warehouse|column|beam|footing|rcc|timber|truss|godam|godown)\b", low) or any(t in low for t in ("गोदाम", "शेड", "स्टील", "గోదాము", "షెడ్", "கிடங்கு")):
        studios.append("structural")
    if re.search(r"\b(mepf|mep|hvac|electrical|plumbing|fire|sprinkler|chiller|duct)\b", low):
        studios.append("mepf")
    if re.search(r"\b(civil|highway|road|rail|bridge|geotech\w*|slope|culvert|dam|drainage)\b", low) or any(t in low for t in ("पुल", "सड़क", "వంతెన", "రోడ్డు", "பாலம்")):
        studios.append("civil")

    return MultilingualEngineeringIntent(
        is_non_english_or_hinglish=is_non_english_or_hinglish,
        has_design_intent=has_design_kw,
        has_edit_intent=has_edit_kw,
        has_site_intent=has_site_kw,
        has_cad2d_intent=has_cad2d_kw,
        has_delivery_intent=has_delivery_kw,
        is_read_only_query=is_read_only_query,
        detected_studios=tuple(studios),
        dimension_pair=dim_pair,
        named_dimensions=named_dims,
        areas_m2=areas,
    )


__all__ = [
    "ACRE_TO_M2",
    "CENT_TO_M2",
    "CM_TO_M",
    "FT_TO_M",
    "GAJ_TO_M",
    "GROUND_TO_M2",
    "GUNTHA_TO_M2",
    "INCH_TO_M",
    "MM_TO_M",
    "SQFT_TO_M2",
    "SQM_TO_M2",
    "SQYD_TO_M2",
    "YARD_TO_M",
    "AreaUnit",
    "LengthUnit",
    "MultilingualEngineeringIntent",
    "ParsedArea",
    "ParsedDimensionPair",
    "ParsedSingleDimension",
    "extract_engineering_intent",
    "format_dual_unit",
    "normalize_numeric_text",
    "parse_areas",
    "parse_dimension_pairs",
    "parse_floor_count",
    "parse_named_dimensions",
]
