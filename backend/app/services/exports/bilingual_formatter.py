"""Bilingual Indic Typography, ReportLab Font Registry, Dual-Audience Translation & Label Collision Avoidance.

Supports all 10 UserLanguage codes (en, hi, te, ta, kn, ml, mr, gu, bn, pa) using the
frozen 26 SIL OFL TTF fonts in ``backend/app/services/exports/assets/fonts/manifest.json``.
"""

from __future__ import annotations

from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
import re
from typing import Any, Literal
from xml.sax.saxutils import escape as xml_escape

from fontTools.ttLib import TTFont
from pydantic import BaseModel, ConfigDict, Field

from app.domain.user_preferences import UserLanguage

FONTS_DIR = Path(__file__).resolve().parent / "assets" / "fonts"
FONT_MANIFEST_PATH = FONTS_DIR / "manifest.json"

SUPPORTED_LANGUAGES: tuple[UserLanguage, ...] = (
    "en",
    "hi",
    "te",
    "ta",
    "kn",
    "ml",
    "mr",
    "gu",
    "bn",
    "pa",
)

LANGUAGE_DISPLAY_NAMES: dict[UserLanguage, str] = {
    "en": "English",
    "hi": "हिन्दी (Hindi)",
    "te": "తెలుగు (Telugu)",
    "ta": "தமிழ் (Tamil)",
    "kn": "ಕನ್ನಡ (Kannada)",
    "ml": "മലയാളം (Malayalam)",
    "mr": "मराठी (Marathi)",
    "gu": "ગુજરાતી (Gujarati)",
    "bn": "বাংলা (Bengali)",
    "pa": "ਪੰਜਾਬੀ (Gurmukhi Punjabi)",
}

LANGUAGE_FONT_FAMILY: dict[UserLanguage, str] = {
    "en": "NotoSans",
    "hi": "NotoSansDevanagari",
    "mr": "NotoSansDevanagari",
    "te": "NotoSansTelugu",
    "ta": "NotoSansTamil",
    "kn": "NotoSansKannada",
    "ml": "NotoSansMalayalam",
    "gu": "NotoSansGujarati",
    "bn": "NotoSansBengali",
    "pa": "NotoSansGurmukhi",
}

_SCRIPT_REGEX_BY_LANG: dict[UserLanguage, str] = {
    "en": r"[A-Za-z]",
    "hi": r"[\u0900-\u097F]",
    "mr": r"[\u0900-\u097F]",
    "te": r"[\u0C00-\u0C7F]",
    "ta": r"[\u0B80-\u0BFF]",
    "kn": r"[\u0C80-\u0CFF]",
    "ml": r"[\u0D00-\u0D7F]",
    "gu": r"[\u0A80-\u0AFF]",
    "bn": r"[\u0980-\u09FF]",
    "pa": r"[\u0A00-\u0A7F]",
}


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class FontRegistryEntry(_StrictModel):
    family: str
    weight: int
    weightName: str
    style: str
    license: str
    scripts: list[str]
    languages: list[str]
    source: str
    filename: str
    format: str
    bytes: int
    sha256: str


class FontManifestValidationResult(_StrictModel):
    manifest_path: str
    total_fonts: int
    verified_fonts: int
    registered_reportlab_fonts: list[str]
    missing_files: list[str]
    checksum_mismatches: list[str]
    passed: bool


class FontCoverageResult(_StrictModel):
    language: UserLanguage
    primary_font_name: str
    fallback_font_name: str
    checked_codepoints: int
    missing_codepoints: list[str]
    passed: bool


class BilingualFormatOptions(_StrictModel):
    language: UserLanguage = "en"
    bilingual_drawing_labels: bool = False
    bilingual_section_headers: bool = True
    show_dual_units: bool = True


class TextBox2D(_StrictModel):
    label_id: str
    primary_text: str
    translated_text: str | None = None
    combined_text: str
    x: float
    y: float
    width: float
    height: float
    kind: Literal["room", "title", "annotation", "dimension"] = "annotation"
    offset_applied: bool = False


class BilingualDrawingLabelPlan(_StrictModel):
    language: UserLanguage
    bilingual_drawing_labels: bool
    items: list[TextBox2D] = Field(default_factory=list)
    overlap_count: int = 0
    dimension_labels: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Manifest Loading, Checksum Validation & ReportLab Registration
# ---------------------------------------------------------------------------


@lru_cache(maxsize=1)
def load_font_manifest() -> list[FontRegistryEntry]:
    if not FONT_MANIFEST_PATH.is_file():
        raise FileNotFoundError(f"Frozen font manifest missing at {FONT_MANIFEST_PATH}")
    payload = json.loads(FONT_MANIFEST_PATH.read_text(encoding="utf-8"))
    raw_fonts = payload.get("fonts") or []
    return [FontRegistryEntry.model_validate(item) for item in raw_fonts]


def reportlab_font_name(family: str, weight_name: str = "regular") -> str:
    w = weight_name.strip().lower()
    suffix = {
        "regular": "Regular",
        "medium": "Medium",
        "semibold": "SemiBold",
        "bold": "Bold",
    }.get(w, "Regular")
    return f"{family}-{suffix}"


def validate_font_manifest(*, verify_sha256: bool = True) -> FontManifestValidationResult:
    entries = load_font_manifest()
    missing: list[str] = []
    mismatches: list[str] = []
    verified = 0
    for entry in entries:
        fpath = FONTS_DIR / entry.filename
        if not fpath.is_file():
            missing.append(entry.filename)
            continue
        if verify_sha256:
            digest = hashlib.sha256(fpath.read_bytes()).hexdigest()
            if digest != entry.sha256:
                mismatches.append(entry.filename)
                continue
        verified += 1
    return FontManifestValidationResult(
        manifest_path=str(FONT_MANIFEST_PATH),
        total_fonts=len(entries),
        verified_fonts=verified,
        registered_reportlab_fonts=[],
        missing_files=missing,
        checksum_mismatches=mismatches,
        passed=(len(missing) == 0 and len(mismatches) == 0 and verified == len(entries)),
    )


def register_reportlab_bilingual_fonts(*, verify_sha256: bool = False) -> FontManifestValidationResult:
    """Register all 26 frozen TTFs from manifest.json in ReportLab (idempotent)."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    entries = load_font_manifest()
    missing: list[str] = []
    mismatches: list[str] = []
    registered: list[str] = []
    already = set(pdfmetrics.getRegisteredFontNames())
    verified = 0

    for entry in entries:
        fpath = FONTS_DIR / entry.filename
        if not fpath.is_file():
            missing.append(entry.filename)
            continue
        if verify_sha256:
            digest = hashlib.sha256(fpath.read_bytes()).hexdigest()
            if digest != entry.sha256:
                mismatches.append(entry.filename)
                continue
        verified += 1
        rl_name = reportlab_font_name(entry.family, entry.weightName)
        if rl_name not in already:
            pdfmetrics.registerFont(TTFont(rl_name, str(fpath)))
            already.add(rl_name)
        registered.append(rl_name)

    for fam in ("Inter", "JetBrainsMono"):
        reg = f"{fam}-Regular"
        bold = f"{fam}-Bold"
        if reg in already and bold in already:
            try:
                pdfmetrics.registerFontFamily(
                    fam,
                    normal=reg,
                    bold=bold,
                    italic=reg,
                    boldItalic=bold,
                )
            except Exception:
                pass
    for fam in set(LANGUAGE_FONT_FAMILY.values()):
        reg = f"{fam}-Regular"
        bold = f"{fam}-Bold"
        if reg in already and bold in already:
            try:
                pdfmetrics.registerFontFamily(
                    fam,
                    normal=reg,
                    bold=bold,
                    italic=reg,
                    boldItalic=bold,
                )
            except Exception:
                pass

    return FontManifestValidationResult(
        manifest_path=str(FONT_MANIFEST_PATH),
        total_fonts=len(entries),
        verified_fonts=verified,
        registered_reportlab_fonts=registered,
        missing_files=missing,
        checksum_mismatches=mismatches,
        passed=(len(missing) == 0 and len(mismatches) == 0 and verified == len(entries)),
    )


# ---------------------------------------------------------------------------
# fontTools cmap Verification & Zero-Tofu Text Segmentation
# ---------------------------------------------------------------------------


@lru_cache(maxsize=32)
def _load_font_cmap(filename: str) -> frozenset[int]:
    fpath = FONTS_DIR / filename
    if not fpath.is_file():
        return frozenset()
    tt = TTFont(str(fpath), lazy=True)
    try:
        cmap = tt.getBestCmap() or {}
        return frozenset(int(cp) for cp in cmap.keys())
    finally:
        tt.close()


def primary_font_filename_for_language(language: UserLanguage, *, bold: bool = False) -> str:
    family = LANGUAGE_FONT_FAMILY.get(language, "NotoSans")
    weight = "Bold" if bold else "Regular"
    return f"{family}-{weight}.ttf"


def primary_reportlab_font_for_language(language: UserLanguage, *, bold: bool = False) -> str:
    family = LANGUAGE_FONT_FAMILY.get(language, "NotoSans")
    weight = "Bold" if bold else "Regular"
    return f"{family}-{weight}"


def verify_font_glyph_coverage(
    text: str,
    language: UserLanguage = "en",
    *,
    bold: bool = False,
) -> FontCoverageResult:
    """Verify every printable codepoint in ``text`` exists in primary or fallback TTF cmap."""
    primary_file = primary_font_filename_for_language(language, bold=bold)
    fallback_file = "NotoSans-Bold.ttf" if bold else "NotoSans-Regular.ttf"
    inter_file = "Inter-Bold.ttf" if bold else "Inter-Regular.ttf"
    primary_cmap = _load_font_cmap(primary_file)
    fallback_cmap = _load_font_cmap(fallback_file)
    inter_cmap = _load_font_cmap(inter_file)

    checked = 0
    missing: list[str] = []
    seen_missing: set[int] = set()
    for ch in str(text or ""):
        cp = ord(ch)
        if cp < 0x20 or ch.isspace():
            continue
        checked += 1
        if cp in primary_cmap or cp in fallback_cmap or cp in inter_cmap:
            continue
        if cp not in seen_missing:
            seen_missing.add(cp)
            missing.append(f"U+{cp:04X} ({ch})")

    return FontCoverageResult(
        language=language,
        primary_font_name=reportlab_font_name(LANGUAGE_FONT_FAMILY.get(language, "NotoSans"), "bold" if bold else "regular"),
        fallback_font_name=reportlab_font_name("NotoSans", "bold" if bold else "regular"),
        checked_codepoints=checked,
        missing_codepoints=missing,
        passed=len(missing) == 0,
    )


def normalize_for_font_coverage(text: str) -> str:
    """Normalize rare math symbols absent from NotoSans into ASCII equivalents so zero .notdef occur."""
    return (
        str(text or "")
        .replace("≥", ">=")
        .replace("≤", "<=")
        .replace("\u200b", "")
    )


def format_reportlab_markup(
    text: str,
    language: UserLanguage = "en",
    *,
    bold: bool = False,
) -> str:
    """Emit escaped ReportLab Paragraph markup with per-run <font> fallback preventing .notdef tofu."""
    cleaned = normalize_for_font_coverage(text)
    primary_file = primary_font_filename_for_language(language, bold=bold)
    primary_rl = primary_reportlab_font_for_language(language, bold=bold)
    fallback_rl = "NotoSans-Bold" if bold else "NotoSans-Regular"
    inter_rl = "Inter-Bold" if bold else "Inter-Regular"

    primary_cmap = _load_font_cmap(primary_file)
    fallback_cmap = _load_font_cmap("NotoSans-Bold.ttf" if bold else "NotoSans-Regular.ttf")
    inter_cmap = _load_font_cmap("Inter-Bold.ttf" if bold else "Inter-Regular.ttf")

    if language == "en":
        return xml_escape(cleaned)

    runs: list[tuple[str, str]] = []
    cur_font: str | None = None
    buf: list[str] = []

    for ch in cleaned:
        cp = ord(ch)
        if cp < 0x20 or ch.isspace() or cp in primary_cmap:
            target = primary_rl
        elif cp in fallback_cmap:
            target = fallback_rl
        elif cp in inter_cmap:
            target = inter_rl
        else:
            target = primary_rl

        if target != cur_font:
            if buf and cur_font is not None:
                runs.append((cur_font, "".join(buf)))
                buf = []
            cur_font = target
        buf.append(ch)
    if buf and cur_font is not None:
        runs.append((cur_font, "".join(buf)))

    parts: list[str] = []
    for fname, chunk in runs:
        esc = xml_escape(chunk)
        if fname == primary_rl:
            parts.append(esc)
        else:
            parts.append(f'<font name="{fname}">{esc}</font>')
    return "".join(parts)


# ---------------------------------------------------------------------------
# Authentic Translations Across All 10 UserLanguage Codes
# ---------------------------------------------------------------------------

_PHRASE_TRANSLATIONS: dict[str, dict[UserLanguage, str]] = {
    "report_title": {
        "en": "Preliminary Planning Report",
        "hi": "प्रारंभिक योजना प्रतिवेदन",
        "te": "ప్రాథమిక ప్రణాళిక నివేదిక",
        "ta": "முதற்கட்ட திட்டமிடல் அறிக்கை",
        "kn": "ಪ್ರಾಥಮಿಕ ಯೋಜನಾ ವರದಿ",
        "ml": "പ്രാഥമിക ആസൂത്രണ റിപ്പോർട്ട്",
        "mr": "प्राथमिक नियोजन अहवाल",
        "gu": "પ્રારંભिक આયોજન અહેવાલ",
        "bn": "প্রাথমিক পরিকল্পনা প্রতিবেদন",
        "pa": "ਮੁਢਲੀ ਯੋਜਨਾ ਰਿਪੋਰਟ",
    },
    "saved_revision_title": {
        "en": "StruvoCivil — Exact Saved Model Revision",
        "hi": "स्ट्रुवोसिविल — सहेजा गया मॉडल संशोधन",
        "te": "స్ట్రువోసివిల్ — సేవ్ చేసిన మోడల్ రివిజన్",
        "ta": "ஸ்ட்ருவோசிவில் — சேமிக்கப்பட்ட மாதிரி திருத்தம்",
        "kn": "ಸ್ಟ್ರುವೋಸಿವಿಲ್ — ಉಳಿಸಿದ ಮಾದರಿ ಪರಿಷ್ಕರಣೆ",
        "ml": "സ്ട്രുവോസിവിൽ — സംരക്ഷിച്ച മോഡൽ പതിപ്പ്",
        "mr": "स्ट्रुव्होसिव्हिल — जतन केलेली मॉडेल आवृत्ती",
        "gu": "સ્ટ્રુવોસિવિલ — સાચવેલ મોડેલ પુનરાવર્તન",
        "bn": "স্ট্রুভোসিভিল — সংরক্ষিত মডেল সংস্করণ",
        "pa": "ਸਟਰੂਵੋਸਿਵਿਲ — ਸੰਭਾਲਿਆ ਮਾਡਲ ਸੰਸਕਰਣ",
    },
    "preliminary_stamp": {
        "en": "PRELIMINARY PLANNING OUTPUT ONLY — NOT FOR CONSTRUCTION",
        "hi": "केवल प्रारंभिक योजना हेतु — निर्माण के लिए नहीं",
        "te": "ప్రాథమిక ప్రణాళిక మాత్రమే — నిర్మాణానికి కాదు",
        "ta": "முதற்கட்ட திட்டமிடல் மட்டுமே — கட்டுமானத்திற்கு அல்ல",
        "kn": "ಪ್ರಾಥಮಿಕ ಯೋಜನೆ ಮಾತ್ರ — ನಿರ್ಮಾಣಕ್ಕಾಗಿ ಅಲ್ಲ",
        "ml": "പ്രാഥമിക ആസൂത്രണം മാത്രം — നിർമ്മാണത്തിനുള്ളതല്ല",
        "mr": "फक्त प्राथमिक नियोजनासाठी — बांधकामासाठी नाही",
        "gu": "ફક્ત પ્રારંભિક આયોજન માટે — બાંધકામ માટે નહીં",
        "bn": "শুধুমাত্র প্রাথমিক পরিকল্পনার জন্য — নির্মাণের জন্য নয়",
        "pa": "ਸਿਰਫ਼ ਮੁਢਲੀ ਯੋਜਨਾ ਲਈ — ਉਸਾਰੀ ਲਈ ਨਹੀਂ",
    },
    "owner_signoff_notice": {
        "en": "Prepared automatically for planning and budgeting. A licensed engineer must verify soil, survey, and utility conditions and sign off before construction.",
        "hi": "योजना और बजट के लिए स्वचालित रूप से तैयार। निर्माण से पहले किसी लाइसेंस प्राप्त अभियंता द्वारा मिट्टी, सर्वेक्षण और उपयोगिताओं की जांच व हस्ताक्षर आवश्यक हैं।",
        "te": "ప్రణాళిక మరియు బడ్జెట్ కోసం స్వయంచాలకంగా సిద్ధం చేయబడింది. నిర్మాణానికి ముందు లైసెన్స్ పొందిన ఇంజనీర్ మట్టి, సర్వే మరియు యుటిలిటీలను ధృవీకరించి సంతకం చేయాలి.",
        "ta": "திட்டமிடல் மற்றும் பட்ஜெட்டிற்காக தானாக தயாரிக்கப்பட்டது. கட்டுமானத்திற்கு முன் உரிமம் பெற்ற பொறியாளர் மண், அளவீடு மற்றும் வசதிகளைச் சரிபார்த்து ஒப்பந்தம் செய்ய வேண்டும்.",
        "kn": "ಯೋಜನೆ ಮತ್ತು ಬಜೆಟ್‌ಗಾಗಿ ಸ್ವಯಂಚಾಲಿತವಾಗಿ ಸಿದ್ಧಪಡಿಸಲಾಗಿದೆ. ನಿರ್ಮಾಣಕ್ಕೂ ಮೊದಲು ಪರವಾನಗಿ ಪಡೆದ ಎಂಜಿನಿಯರ್ ಮಣ್ಣು, ಸರ್ವೆ ಮತ್ತು ಸೌಲಭ್ಯಗಳನ್ನು ಪರಿಶೀಲಿಸಿ ಸಹಿ ಮಾಡಬೇಕು.",
        "ml": "ആസൂത്രണത്തിനും ബജറ്റിംഗിനുമായി സ്വയമേവ തയ്യാറാക്കിയത്. നിർമ്മാണത്തിന് മുമ്പ് ലൈസൻസുള്ള എഞ്ചിനീയർ മണ്ണ്, സർവേ, യൂട്ടിലിറ്റികൾ എന്നിവ പരിശോധിച്ച് ഒപ്പിടണം.",
        "mr": "नियोजन आणि अंदाजपत्रकासाठी स्वयंचलितपणे तयार केले आहे. बांधकामापूर्वी परवानाधारक अभियंत्याने माती, सर्वेक्षण आणि सुविधा तपासणे व स्वाक्षरी करणे आवश्यक आहे.",
        "gu": "આયોજન અને બજેટ માટે આપમેળે તૈયાર કરેલ છે. બાંધકામ પહેલાં લાઇસન્સ ધરાવતા ઇજનેરે માટી, સર્વેક્ષણ અને સુવિधाઓની ચકાસણી કરીને સહી કરવી આવશ્યक છે.",
        "bn": "পরিকল্পনা ও বাজেটের জন্য স্বয়ংক্রিয়ভাবে প্রস্তুত। নির্মাণের আগে একজন লাইসেন্সপ্রাপ্ত প্রকৌশলীকে মাটি, জরিপ ও ইউটিলিটি যাচাই করে স্বাক্ষর করতে হবে।",
        "pa": "ਯੋਜਨਾ ਅਤੇ ਬਜਟ ਲਈ ਆਪਣੇ ਆਪ ਤਿਆਰ ਕੀਤਾ ਗਿਆ। ਉਸਾਰੀ ਤੋਂ ਪਹਿਲਾਂ ਲਾਇਸੈਂਸਸ਼ੁਦਾ ਇੰਜੀਨੀਅਰ ਵੱਲੋਂ ਮਿੱਟੀ, ਸਰਵੇ ਅਤੇ ਸਹੂਲਤਾਂ ਦੀ ਜਾਂਚ ਅਤੇ ਦਸਤਖ਼ਤ ਲਾਜ਼ਮੀ ਹਨ।",
    },
    "owner_no_scenario": {
        "en": "No design scenario generated yet. Open AI Design Studio to create a preliminary concept.",
        "hi": "अभी तक कोई डिज़ाइन परिदृश्य तैयार नहीं हुआ है। प्रारंभिक अवधारणा बनाने के लिए एआई डिज़ाइन स्टूडियो खोलें।",
        "te": "ఇంకా డిజైన్ దృశ్యం రూపొందించబడలేదు. ప్రాథమిక నమూనా కోసం ఏఐ డిజైన్ స్టూడియో తెరవండి.",
        "ta": "இன்னும் வடிவமைப்பு காட்சி உருவாக்கப்படவில்லை. முதற்கட்ட கருத்தை உருவாக்க ஏஐ வடிவமைப்பு ஸ்டுடியோவைத் திறக்கவும்.",
        "kn": "ಇನ್ನೂ ವಿನ್ಯಾಸ ಸನ್ನಿವೇಶವನ್ನು ರಚಿಸಲಾಗಿಲ್ಲ. ಪ್ರಾಥಮಿಕ ಕಲ್ಪನೆಯನ್ನು ರಚಿಸಲು ಎಐ ಡಿಸೈನ್ ಸ್ಟುಡಿಯೋ ತೆರೆಯಿರಿ.",
        "ml": "ഇതുവരെ ഡിസൈൻ സാഹചര്യം സൃഷ്ടിച്ചിട്ടില്ല. പ്രാഥമിക ആശയം തയ്യാറാക്കാൻ എഐ ഡിസൈൻ സ്റ്റുഡിയോ തുറക്കുക.",
        "mr": "अद्याप कोणतीही रचना तयार झालेली नाही. प्राथमिक संकल्पनेसाठी एआय डिझाइन स्टुडिओ उघडा.",
        "gu": "હજુ સુધી કોઈ ડિઝાઇન દૃશ્ય બનાવવામાં આવ્યું નથી. પ્રારંભિક ખ્યાલ માટે એઆઈ ડિઝાઇન સ્ટુડિયો ખોલો.",
        "bn": "এখনও কোনো ডিজাইন তৈরি হয়নি। প্রাথমিক ধারণা তৈরি করতে এআই ডিজাইন স্টুডিও খুলুন।",
        "pa": "ਅਜੇ ਕੋਈ ਡਿਜ਼ਾਈਨ ਤਿਆਰ ਨਹੀਂ ਹੋਇਆ। ਮੁਢਲਾ ਖਾਕਾ ਬਣਾਉਣ ਲਈ ਏਆਈ ਡਿਜ਼ਾਈન ਸਟੂਡੀਓ ਖੋਲ੍ਹੋ।",
    },
    "sec_project_summary": {
        "en": "2. Project Summary",
        "hi": "2. परियोजना सारांश",
        "te": "2. ప్రాజెక్ట్ సారాంశం",
        "ta": "2. திட்ட சுருக்கம்",
        "kn": "2. ಯೋಜನೆಯ ಸಾರಾಂಶ",
        "ml": "2. പദ്ധതി സംഗ്രഹം",
        "mr": "2. प्रकल्प सारांश",
        "gu": "2. પ્રોજેક્ટ સારાંશ",
        "bn": "2. প্রকল্পের সারাংশ",
        "pa": "2. ਪ੍ਰੋਜੈਕਟ ਸਾਰ",
    },
    "sec_location_map": {
        "en": "3. Location Map",
        "hi": "3. स्थान मानचित्र",
        "te": "3. స్థాన పటం",
        "ta": "3. இட வரைபடம்",
        "kn": "3. ಸ್ಥಳದ ನಕ್ಷೆ",
        "ml": "3. സ്ഥാന ഭൂപടം",
        "mr": "3. स्थान नकाशा",
        "gu": "3. સ્થાન નકશો",
        "bn": "3. অবস্থান মানচিত্র",
        "pa": "3. ਟਿਕਾਣਾ ਨਕਸ਼ਾ",
    },
    "sec_3d_model": {
        "en": "4. 3D Model",
        "hi": "4. 3D मॉडल",
        "te": "4. 3D నమూనా",
        "ta": "4. 3D மாதிரி",
        "kn": "4. 3D ಮಾದರಿ",
        "ml": "4. 3D മോഡൽ",
        "mr": "4. 3D मॉडेल",
        "gu": "4. 3D મોડેલ",
        "bn": "4. 3D মডেল",
        "pa": "4. 3D ਮਾਡਲ",
    },
    "sec_site_analysis": {
        "en": "5. Site Analysis & Terrain",
        "hi": "5. स्थल विश्लेषण एवं भू-भाग",
        "te": "5. స్థల విశ్లేషణ & భూభాగం",
        "ta": "5. தள பகுப்பாய்வு & நிலப்பரப்பு",
        "kn": "5. ನಿವೇಶನ ವಿಶ್ಲೇಷಣೆ ಮತ್ತು ಭೂಪ್ರದೇಶ",
        "ml": "5. സൈറ്റ് വിശകലനവും ഭൂപ്രകൃതിയും",
        "mr": "5. स्थळ विश्लेषण व भूरचना",
        "gu": "5. સ્થળ વિશ્લેષણ અને ભૂપ્રદેશ",
        "bn": "5. স্থান বিশ্লেষণ ও ভূপ্রকৃতি",
        "pa": "5. ਸਾਈਟ ਵਿਸ਼ਲੇਸ਼ਣ ਅਤੇ ਭੂਮੀ",
    },
    "sec_survey_validation": {
        "en": "5b. Survey Grade & Validation",
        "hi": "5b. सर्वेक्षण स्तर एवं सत्यापन",
        "te": "5b. సర్వే గ్రేడ్ & ధృవీకరణ",
        "ta": "5b. அளவீட்டு தரம் & சரிபார்ப்பு",
        "kn": "5b. ಸರ್ವೆ ದರ್ಜೆ ಮತ್ತು ದೃಢೀಕರಣ",
        "ml": "5b. സർവേ നിലവാരവും സാധുതയും",
        "mr": "5b. सर्वेक्षण दर्जा व पडताळणी",
        "gu": "5b. સર્વે ગ્રેડ અને ચકાસણી",
        "bn": "5b. জরিপ মান ও যাচাইকরণ",
        "pa": "5b. ਸਰਵੇ ਗ੍ਰੇਡ ਅਤੇ ਪੁਸ਼ਟੀ",
    },
    "sec_design_review": {
        "en": "5c. Design Engineering Review",
        "hi": "5c. डिज़ाइन अभियांत्रिकी समीक्षा",
        "te": "5c. డిజైన్ ఇంజనీరింగ్ సమీక్ష",
        "ta": "5c. வடிவமைப்பு பொறியியல் மதிப்பாய்வு",
        "kn": "5c. ವಿನ್ಯಾಸ ಎಂಜಿನಿಯರಿಂಗ್ ವಿಮರ್ಶೆ",
        "ml": "5c. ഡിസൈൻ എഞ്ചിനീയറിംഗ് അവലോകനം",
        "mr": "5c. डिझाइन अभियांत्रिकी आढावा",
        "gu": "5c. ડિઝાઇન ઇજનેરી સમીક્ષા",
        "bn": "5c. ডিজাইন প্রকৌশল পর্যালোচনা",
        "pa": "5c. ਡਿਜ਼ਾਈਨ ਇੰਜੀਨੀਅਰਿੰਗ ਸਮੀਖਿਆ",
    },
    "sec_assumptions": {
        "en": "6. Input Assumptions",
        "hi": "6. इनपुट अनुमान",
        "te": "6. ఇన్‌పుట్ అంచనాలు",
        "ta": "6. உள்ளீட்டு அனுமானங்கள்",
        "kn": "6. ಒಳಹರಿವು ಊಹೆಗಳು",
        "ml": "6. ഇൻപുട്ട് അനുമാനങ്ങൾ",
        "mr": "6. इनपुट गृहीतके",
        "gu": "6. ઇનપુટ ધારણાઓ",
        "bn": "6. প্রাথমিক অনুমান",
        "pa": "6. ਇਨਪੁੱਟ ਅਨੁਮਾਨ",
    },
    "sec_concept": {
        "en": "7. Proposed Design Concept",
        "hi": "7. प्रस्तावित डिज़ाइन अवधारणा",
        "te": "7. ప్రతిపాదిత డిజైన్ భావన",
        "ta": "7. முன்மொழியப்பட்ட வடிவமைப்பு கருத்து",
        "kn": "7. ಪ್ರಸ್ತಾವಿತ ವಿನ್ಯಾಸ ಪರಿಕಲ್ಪನೆ",
        "ml": "7. നിർദ്ദിഷ്ട ഡിസൈൻ ആശയം",
        "mr": "7. प्रस्तावित डिझाइन संकल्पना",
        "gu": "7. સૂચિત ડિઝાઇન ખ્યાલ",
        "bn": "7. প্রস্তাবিত ডিজাইন ধারণা",
        "pa": "7. ਪ੍ਰਸਤਾਵਿਤ ਡਿਜ਼ਾਈਨ ਸੰਕਲਪ",
    },
    "sec_dimensions": {
        "en": "8. Dimensions",
        "hi": "8. आयाम विवरण",
        "te": "8. కొలతలు",
        "ta": "8. அளவுகள்",
        "kn": "8. ಆಯಾಮಗಳು",
        "ml": "8. അളവുകൾ",
        "mr": "8. मोजमापे",
        "gu": "8. પરિમાણો",
        "bn": "8. মাত্রা",
        "pa": "8. ਮਾਪ",
    },
    "sec_structural_dossier": {
        "en": "8b. Structural Analysis & Code-Compliance Calculation Sheet",
        "hi": "8b. संरचनात्मक विश्लेषण एवं कोड-अनुपालन गणना पत्रक",
        "te": "8b. నిర్మాణ విశ్లేషణ & కోడ్-అనుగుణ్యత గణన పత్రం",
        "ta": "8b. கட்டமைப்பு பகுப்பாய்வு & விதி-இணக்க கணக்கீட்டு தாள்",
        "kn": "8b. ರಚನಾತ್ಮಕ ವಿಶ್ಲೇಷಣೆ ಮತ್ತು ಕೋಡ್-ಅನುಸರಣೆ ಲೆಕ್ಕಪತ್ರ",
        "ml": "8b. ഘടനാപരമായ വിശകലനവും കോഡ്-അനുസരണ കണക്കുകൂട്ടൽ ഷീറ്റും",
        "mr": "8b. संरचनात्मक विश्लेषण व कोड-अनुपालन गणना पत्रक",
        "gu": "8b. માળખાકીય વિશ્લેષણ અને કોડ-પાલન ગણતરી પત્રક",
        "bn": "8b. কাঠামোগত বিশ্লেষণ ও কোড-সম্মতি হিসাবপত্র",
        "pa": "8b. ਢਾਂਚਾਗਤ ਵਿਸ਼ਲੇਸ਼ਣ ਅਤੇ ਕੋਡ-ਪਾਲਣਾ ਗਣਨਾ ਸ਼ੀਟ",
    },
    "sec_schedules_cert": {
        "en": "8c. Fabrication Schedules & 3D Zero-Gap / Clash Certificate",
        "hi": "8c. निर्माण अनुसूची एवं 3D शून्य-अंतराल प्रमाणपत्र",
        "te": "8c. ఫ్యాబ్రికేషన్ షెడ్యూల్స్ & 3D జీరో-గ్యాప్ సర్టిఫికేట్",
        "ta": "8c. தயாரிப்பு அட்டவணை & 3D மோதல்-இல்லா சான்றிதழ்",
        "kn": "8c. ಫ್ಯಾಬ್ರಿಕೇಶನ್ ವೇಳಾಪಟ್ಟಿ ಮತ್ತು 3D ಶೂನ್ಯ-ಅಂತರ ಪ್ರಮಾಣಪತ್ರ",
        "ml": "8c. ഫാബ്രിക്കേഷൻ ഷെഡ്യൂളുകളും 3D സീറോ-ഗ്യാപ് സർട്ടിഫിക്കറ്റും",
        "mr": "8c. फॅब्रिकेशन वेळापत्रक व 3D शून्य-अंतर प्रमाणपत्र",
        "gu": "8c. ફેબ્રિકેશન શેડ્યૂલ અને 3D શૂન્ય-ગેપ પ્રમાણપત્ર",
        "bn": "8c. ফ্যাব্রিকেশন সময়সূচী ও 3D শূন্য-সংঘর্ষ সনদ",
        "pa": "8c. ਫੈਬਰੀਕੇਸ਼ਨ ਅਨੁਸੂਚੀ ਅਤੇ 3D ਜ਼ੀਰੋ-ਗੈਪ ਸਰਟੀਫਿਕੇਟ",
    },
    "sec_boq": {
        "en": "9. Quantity Estimate / BOQ",
        "hi": "9. मात्रा अनुमान / बीओक्यू",
        "te": "9. పరిమాణ అంచనా / BOQ",
        "ta": "9. அளவு மதிப்பீடு / BOQ",
        "kn": "9. ಪ್ರಮಾಣ ಅಂದಾಜು / BOQ",
        "ml": "9. അളവ് എസ്റ്റിമേറ്റ് / BOQ",
        "mr": "9. परिमाण अंदाज / BOQ",
        "gu": "9. જથ્થાનો અંદાજ / BOQ",
        "bn": "9. পরিমাণ প্রাক্কলন / BOQ",
        "pa": "9. ਮਾਤਰਾ ਅਨੁਮਾਨ / BOQ",
    },
    "sec_cost": {
        "en": "10. Cost Estimate",
        "hi": "10. लागत अनुमान",
        "te": "10. వ్యయ అంచనా",
        "ta": "10. செலவு மதிப்பீடு",
        "kn": "10. ವೆಚ್ಚದ ಅಂದಾಜು",
        "ml": "10. ചെലവ് എസ്റ്റിമേറ്റ്",
        "mr": "10. खर्च अंदाज",
        "gu": "10. ખર્ચનો અંદાજ",
        "bn": "10. ব্যয় প্রাক্কলন",
        "pa": "10. ਲਾਗਤ ਅਨੁਮਾਨ",
    },
    "sec_timeline": {
        "en": "11. Construction Sequence & Timeline",
        "hi": "11. निर्माण क्रम एवं समय-सारणी",
        "te": "11. నిర్మాణ క్రమం & కాలపరిమితి",
        "ta": "11. கட்டுமான வரிசை & கால அட்டவணை",
        "kn": "11. ನಿರ್ಮಾಣ ಕ್ರಮ ಮತ್ತು ಕಾಲಾವಧಿ",
        "ml": "11. നിർമ്മാണ ക്രമവും സമയക്രമവും",
        "mr": "11. बांधकाम क्रम व वेळापत्रक",
        "gu": "11. બાંધકામ ક્રમ અને સમયપત્રક",
        "bn": "11. নির্মাণ ক্রম ও সময়সূচী",
        "pa": "11. ਉਸਾਰੀ ਕ੍ਰਮ ਅਤੇ ਸਮਾਂ-ਸਾਰਣੀ",
    },
    "sec_risks": {
        "en": "12. Risk Checklist & Limitations",
        "hi": "12. जोखिम जांच सूची एवं सीमाएं",
        "te": "12. ప్రమాద తనిఖీ జాబితా & పరిమితులు",
        "ta": "12. இடர் சரிபார்ப்பு பட்டியல் & வரம்புகள்",
        "kn": "12. ಅಪಾಯ ಪರಿಶೀಲನಾ ಪಟ್ಟಿ ಮತ್ತು ಮಿತಿಗಳು",
        "ml": "12. അപകടസാധ്യതാ പട്ടികയും പരിമിതികളും",
        "mr": "12. जोखीम तपासणी सूची व मर्यादा",
        "gu": "12. જોખમ ચકાસણી યાદી અને મર્યાદાઓ",
        "bn": "12. ঝুঁকি তালিকা ও সীমাবদ্ধতা",
        "pa": "12. ਜੋਖ਼ਮ ਸੂਚੀ ਅਤੇ ਸੀਮਾਵਾਂ",
    },
    "sec_approvals": {
        "en": "13. Required Surveys and Approvals",
        "hi": "13. आवश्यक सर्वेक्षण एवं स्वीकृतियां",
        "te": "13. అవసరమైన సర్వేలు మరియు ఆమోదాలు",
        "ta": "13. தேவையான அளவீடுகள் மற்றும் அனுமதிகள்",
        "kn": "13. ಅಗತ್ಯವಿರುವ ಸರ್ವೆಗಳು ಮತ್ತು ಅನುಮೋದನೆಗಳು",
        "ml": "13. ആവശ്യമായ സർവേകളും അനുമതികളും",
        "mr": "13. आवश्यक सर्वेक्षण व मंजुरी",
        "gu": "13. જરૂરી સર્વેક્ષણો અને મંજૂરીઓ",
        "bn": "13. প্রয়োজনীয় জরিপ ও অনুমোদন",
        "pa": "13. ਲੋੜੀਂਦੇ ਸਰਵੇ ਅਤੇ ਮਨਜ਼ੂਰੀਆਂ",
    },
    "sec_disclaimer": {
        "en": "14. Engineering Disclaimer",
        "hi": "14. अभियांत्रिकी अस्वीकरण",
        "te": "14. ఇంజనీరింగ్ నిరాకరణ",
        "ta": "14. பொறியியல் பொறுப்புத் துறப்பு",
        "kn": "14. ಎಂಜಿನಿಯರಿಂಗ್ ಹಕ್ಕುತ್ಯಾಗ",
        "ml": "14. എഞ്ചിനീയറിംഗ് നിരാകരണം",
        "mr": "14. अभियांत्रिकी अस्वीकरण",
        "gu": "14. ઇજનેરી અસ્વીકરણ",
        "bn": "14. প্রকৌশলগত দায়বদ্ধতা মুক্তিবাক্য",
        "pa": "14. ਇੰਜੀਨੀਅਰਿੰਗ ਬੇਦਾਅਵਾ",
    },
    "floor_plan": {
        "en": "Floor Plan",
        "hi": "तल योजना",
        "te": "ఫ్లోర్ ప్లాన్",
        "ta": "தள வரைபடம்",
        "kn": "ಮಹಡಿ ನಕ್ಷೆ",
        "ml": "ഫ്ലോർ പ്ലാൻ",
        "mr": "मजला आराखडा",
        "gu": "ફ્લોર પ્લાન",
        "bn": "ফ্লোর প্ল্যান",
        "pa": "ਫਲੋਰ ਪਲਾਨ",
    },
    "section_view": {
        "en": "Section",
        "hi": "काट दृश्य",
        "te": "సెక్షన్",
        "ta": "குறுக்கு வெட்டு",
        "kn": "ಛೇದ ದೃಶ್ಯ",
        "ml": "സെക്ഷൻ",
        "mr": "छेद दृश्य",
        "gu": "સેક્શન",
        "bn": "সেকশন",
        "pa": "ਸੈਕਸ਼ਨ",
    },
    "elevation_view": {
        "en": "Elevation",
        "hi": "उन्नयन दृश्य",
        "te": "ఎలివేషన్",
        "ta": "முகப்பு தோற்றம்",
        "kn": "ಎತ್ತರ ದೃಶ್ಯ",
        "ml": "എലിവേഷൻ",
        "mr": "उन्नती दृश्य",
        "gu": "એલિવેશન",
        "bn": "এলিভেশন",
        "pa": "ਐਲੀਵੇਸ਼ਨ",
    },
    "north": {
        "en": "N",
        "hi": "उ (N)",
        "te": "ఉ (N)",
        "ta": "வ (N)",
        "kn": "ಉ (N)",
        "ml": "വ (N)",
        "mr": "उ (N)",
        "gu": "ઉ (N)",
        "bn": "উ (N)",
        "pa": "ਉ (N)",
    },
    "preliminary_short": {
        "en": "PRELIMINARY",
        "hi": "प्रारंभिक",
        "te": "ప్రాథమిక",
        "ta": "முதற்கட்ட",
        "kn": "ಪ್ರಾಥಮಿಕ",
        "ml": "പ്രാഥമിക",
        "mr": "प्राथमिक",
        "gu": "પ્રારંભિક",
        "bn": "প্রাথমিক",
        "pa": "ਮੁਢਲਾ",
    },
}

_ROOM_TERMS: dict[str, dict[UserLanguage, str]] = {
    "office": {
        "en": "Office",
        "hi": "कार्यालय",
        "te": "కార్యాలయం",
        "ta": "அலுவலகம்",
        "kn": "ಕಛೇರಿ",
        "ml": "ഓഫീസ്",
        "mr": "कार्यालय",
        "gu": "કચેરી",
        "bn": "কার্যালয়",
        "pa": "ਦਫ਼ਤਰ",
    },
    "living": {
        "en": "Living Room",
        "hi": "बैठक कक्ष",
        "te": "లివింగ్ రూమ్",
        "ta": "வரவேற்பறை",
        "kn": "ಲಿವಿಂಗ್ ರೂಮ್",
        "ml": "ലിവിംഗ് റൂം",
        "mr": "दिवाणखाना",
        "gu": "બેઠક ખંડ",
        "bn": "বসার ঘর",
        "pa": "ਲਿਵਿੰਗ ਰੂਮ",
    },
    "bedroom": {
        "en": "Bedroom",
        "hi": "शयनकक्ष",
        "te": "పడకగది",
        "ta": "படுக்கையறை",
        "kn": "ಮಲಗುವ ಕೋಣೆ",
        "ml": "കിടപ്പുമുറി",
        "mr": "शयनकक्ष",
        "gu": "શયનખંડ",
        "bn": "শোয়ার ঘর",
        "pa": "ਬੈੱਡਰੂਮ",
    },
    "kitchen": {
        "en": "Kitchen",
        "hi": "रसोईघर",
        "te": "వంటగది",
        "ta": "சமையலறை",
        "kn": "ಅಡುಗೆಮನೆ",
        "ml": "അടുക്കള",
        "mr": "स्वयंपाकघर",
        "gu": "રસોડું",
        "bn": "রান্নাঘর",
        "pa": "ਰਸੋਈ",
    },
    "corridor": {
        "en": "Corridor",
        "hi": "गलियारा",
        "te": "కారిడార్",
        "ta": "நடைபாதை",
        "kn": "ಕಾರಿಡಾರ್",
        "ml": "കോറിഡോർ",
        "mr": "कॉरिडॉर",
        "gu": "કોરિડોર",
        "bn": "করিডোর",
        "pa": "ਕੋਰੀਡੋਰ",
    },
    "stair": {
        "en": "Staircase",
        "hi": "सीढ़ी",
        "te": "మెట్లు",
        "ta": "படிக்கட்டு",
        "kn": "ಮೆಟ್ಟಿಲು",
        "ml": "ഗോവണി",
        "mr": "जिना",
        "gu": "દાદર",
        "bn": "সিঁড়ি",
        "pa": "ਪੌੜੀਆਂ",
    },
    "elevator": {
        "en": "Elevator",
        "hi": "लिफ़्ट",
        "te": "లిఫ్ట్",
        "ta": "மின்தூக்கி",
        "kn": "ಲಿಫ್ಟ್",
        "ml": "ലിഫ്റ്റ്",
        "mr": "लिफ्ट",
        "gu": "લિફ્ટ",
        "bn": "লিফট",
        "pa": "ਲਿਫ਼ਟ",
    },
    "lobby": {
        "en": "Lobby",
        "hi": "प्रवेश कक्ष",
        "te": "లాబీ",
        "ta": "முகப்பு மண்டபம்",
        "kn": "ಲಾಬಿ",
        "ml": "ലോബി",
        "mr": "प्रवेश कक्ष",
        "gu": "લોબી",
        "bn": "লবি",
        "pa": "ਲਾਬੀ",
    },
    "toilet": {
        "en": "Toilet",
        "hi": "शौचालय",
        "te": "టాయిలెట్",
        "ta": "கழிப்பறை",
        "kn": "ಶೌಚಾಲಯ",
        "ml": "ശൗചാലയം",
        "mr": "स्वच्छतागृह",
        "gu": "શૌચાલય",
        "bn": "শৌচাগার",
        "pa": "ਟਾਇਲਟ",
    },
    "conference": {
        "en": "Conference Room",
        "hi": "सम्मेलन कक्ष",
        "te": "సమావేశ గది",
        "ta": "மாநாட்டு அறை",
        "kn": "ಸಭಾ ಕೊಠಡಿ",
        "ml": "കോൺഫറൻസ് ഹാൾ",
        "mr": "सभागृह",
        "gu": "સભા ખંડ",
        "bn": "সম্মেলন কক্ষ",
        "pa": "ਕਾਨਫ਼ਰੰਸ ਰੂਮ",
    },
    "storage": {
        "en": "Storage",
        "hi": "भंडार कक्ष",
        "te": "నిల్వ గది",
        "ta": "சேமிப்பறை",
        "kn": "ದಾಸ್ತಾನು ಕೊಠಡಿ",
        "ml": "സ്റ്റോറേജ്",
        "mr": "साठवण कक्ष",
        "gu": "સ્ટોરેજ",
        "bn": "ভাণ্ডার ঘর",
        "pa": "ਸਟੋਰੇਜ",
    },
    "warehouse": {
        "en": "Warehouse Bay",
        "hi": "गोदाम खंड",
        "te": "గిడ్డంగి బే",
        "ta": "கிடங்கு பகுதி",
        "kn": "ಗೋದಾಮು",
        "ml": "വെയർഹൗസ്",
        "mr": "गोदाम विभाग",
        "gu": "ગોદામ",
        "bn": "গুদাম",
        "pa": "ਵੇਅਰਹਾਊਸ",
    },
    "reception": {
        "en": "Reception",
        "hi": "स्वागत कक्ष",
        "te": "రిసెప్షన్",
        "ta": "வரவேற்பு",
        "kn": "ಸ್ವಾಗತ",
        "ml": "റിസപ്ഷൻ",
        "mr": "स्वागत कक्ष",
        "gu": "રિસેપ્શન",
        "bn": "অভ্যর্থনা",
        "pa": "ਰਿਸੈਪਸ਼ਨ",
    },
    "room": {
        "en": "Room",
        "hi": "कक्ष",
        "te": "గది",
        "ta": "அறை",
        "kn": "ಕೊಠಡಿ",
        "ml": "മുറി",
        "mr": "खोली",
        "gu": "ખંડ",
        "bn": "কক্ষ",
        "pa": "ਕਮਰਾ",
    },
}

_LOCALIZED_PREFIX_TAG: dict[UserLanguage, str] = {
    "en": "Room",
    "hi": "कक्ष",
    "te": "గది",
    "ta": "அறை",
    "kn": "ಕೊಠಡಿ",
    "ml": "മുറി",
    "mr": "खोली",
    "gu": "ખંડ",
    "bn": "কক্ষ",
    "pa": "ਕਮਰਾ",
}


def has_target_script(text: str, language: UserLanguage) -> bool:
    pat = _SCRIPT_REGEX_BY_LANG.get(language, r"[A-Za-z]")
    return bool(re.search(pat, str(text or "")))


def translate_phrase(key: str, language: UserLanguage = "en") -> str:
    table = _PHRASE_TRANSLATIONS.get(key)
    if not table:
        return key
    return table.get(language) or table["en"]


def format_bilingual_section_header(
    key: str,
    english_header: str,
    language: UserLanguage = "en",
    *,
    bilingual: bool = True,
) -> str:
    """Format section header: Indic + English when bilingual=True and language != 'en'."""
    if language == "en":
        return english_header
    translated = translate_phrase(key, language)
    if translated == english_header:
        return english_header
    if bilingual:
        return f"{translated} / {english_header}"
    return translated


def translate_drawing_label(text: str, language: UserLanguage = "en") -> str:
    """Translate architectural room/title/annotation text into ``language``."""
    raw = str(text or "").strip()
    if not raw or language == "en":
        return raw
    if has_target_script(raw, language):
        return raw

    low = raw.lower()
    if "floor plan" in low:
        return _PHRASE_TRANSLATIONS["floor_plan"][language]
    if "section" in low:
        return _PHRASE_TRANSLATIONS["section_view"][language]
    if "elevation" in low:
        return _PHRASE_TRANSLATIONS["elevation_view"][language]
    if "preliminary" in low:
        return _PHRASE_TRANSLATIONS["preliminary_short"][language]

    suffix_num = ""
    m_num = re.search(r"(\s*[-#]?\s*\d+[A-Za-z]?)$", raw)
    if m_num:
        suffix_num = m_num.group(1).strip()

    for token, mapping in _ROOM_TERMS.items():
        if token in low:
            tr = mapping.get(language) or mapping["en"]
            return f"{tr} {suffix_num}".strip() if suffix_num else tr

    # Generic fallback ensuring target Indic script appears alongside raw identifier
    prefix = _LOCALIZED_PREFIX_TAG.get(language, "Room")
    return f"{prefix}: {raw}"


def format_bilingual_label(
    english_text: str,
    language: UserLanguage = "en",
    *,
    bilingual_drawing_labels: bool = False,
    separator: str = " / ",
) -> str:
    """Return dual-language label when bilingual_drawing_labels=True and language != 'en'."""
    raw = str(english_text or "").strip()
    if not raw or not bilingual_drawing_labels or language == "en":
        return raw
    translated = translate_drawing_label(raw, language)
    if not translated or translated == raw:
        return raw
    if translated in raw:
        return raw
    return f"{raw}{separator}{translated}"


def format_canonical_dimension_once(
    measured_m: float,
    *,
    label_text: str | None = None,
    override_text: str | None = None,
) -> str:
    """Emit exactly one canonical dimension string (never duplicated across languages)."""
    if override_text is not None and str(override_text).strip():
        cand = str(override_text).strip()
    elif label_text is not None and str(label_text).strip():
        cand = str(label_text).strip()
    else:
        cand = f"{float(measured_m):.3f} m"
    # Collapse any accidental "X / X" duplication
    if " / " in cand:
        left, right = [p.strip() for p in cand.split(" / ", 1)]
        if left == right:
            return left
        return left
    return cand


# ---------------------------------------------------------------------------
# Deterministic Bounding-Box Collision Avoidance for 2D Drawing Labels
# ---------------------------------------------------------------------------


def _estimate_text_bbox(
    x: float,
    y: float,
    text: str,
    text_height: float,
    *,
    anchor: Literal["start", "middle", "end"] = "start",
) -> tuple[float, float, float, float]:
    char_w = max(0.05, text_height * 0.62)
    w = max(char_w, len(text) * char_w)
    h = max(0.08, text_height * 1.30)
    if anchor == "middle":
        x0 = x - 0.5 * w
    elif anchor == "end":
        x0 = x - w
    else:
        x0 = x
    y0 = y - 0.2 * h
    return (x0, y0, x0 + w, y0 + h)


def _boxes_overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float], pad: float) -> bool:
    return not (
        (a[2] + pad) <= b[0]
        or (b[2] + pad) <= a[0]
        or (a[3] + pad) <= b[1]
        or (b[3] + pad) <= a[1]
    )


def resolve_bilingual_label_boxes(
    labels: list[dict[str, Any]],
    *,
    language: UserLanguage = "en",
    bilingual_drawing_labels: bool = False,
    padding: float = 0.08,
    max_attempts: int = 32,
) -> BilingualDrawingLabelPlan:
    """Place drawing labels deterministically without overlapping bounding boxes."""
    placed_boxes: list[tuple[float, float, float, float]] = []
    placed_items: list[TextBox2D] = []
    dimension_labels: list[str] = []

    ordered = sorted(
        labels,
        key=lambda item: (
            round(float(item.get("y", 0.0)), 4),
            round(float(item.get("x", 0.0)), 4),
            str(item.get("label_id") or item.get("text") or ""),
        ),
    )

    for idx, item in enumerate(ordered):
        lid = str(item.get("label_id") or f"lbl_{idx}")
        kind = str(item.get("kind") or "annotation")
        raw_text = str(item.get("text") or "").strip()
        x = float(item.get("x", 0.0))
        y = float(item.get("y", 0.0))
        th = max(0.08, float(item.get("height", 0.25)))
        anchor = str(item.get("anchor") or ("middle" if kind == "room" else "start"))
        if anchor not in ("start", "middle", "end"):
            anchor = "start"

        if kind == "dimension":
            combined = format_canonical_dimension_once(
                float(item.get("measured_m", 0.0)),
                label_text=raw_text,
            )
            translated = None
            dimension_labels.append(combined)
        else:
            translated = (
                translate_drawing_label(raw_text, language)
                if (bilingual_drawing_labels and language != "en")
                else None
            )
            combined = format_bilingual_label(
                raw_text,
                language,
                bilingual_drawing_labels=bilingual_drawing_labels,
            )

        bx0, by0, bx1, by1 = _estimate_text_bbox(x, y, combined, th, anchor=anchor)  # type: ignore[arg-type]
        cur_x, cur_y = x, y
        offset_applied = False
        step_y = max(th * 1.45, 0.25)

        for attempt in range(max_attempts):
            cand_box = _estimate_text_bbox(cur_x, cur_y, combined, th, anchor=anchor)  # type: ignore[arg-type]
            if not any(_boxes_overlap(cand_box, prev, padding) for prev in placed_boxes):
                bx0, by0, bx1, by1 = cand_box
                break
            offset_applied = True
            ring = (attempt // 2) + 1
            direction = 1 if attempt % 2 == 0 else -1
            cur_y = y + direction * ring * step_y
            bx0, by0, bx1, by1 = _estimate_text_bbox(cur_x, cur_y, combined, th, anchor=anchor)  # type: ignore[arg-type]

        placed_boxes.append((bx0, by0, bx1, by1))
        placed_items.append(
            TextBox2D(
                label_id=lid,
                primary_text=raw_text,
                translated_text=translated,
                combined_text=combined,
                x=round(cur_x, 4),
                y=round(cur_y, 4),
                width=round(bx1 - bx0, 4),
                height=round(by1 - by0, 4),
                kind=kind if kind in ("room", "title", "annotation", "dimension") else "annotation",  # type: ignore[arg-type]
                offset_applied=offset_applied,
            )
        )

    overlaps = 0
    for i in range(len(placed_boxes)):
        for j in range(i + 1, len(placed_boxes)):
            if _boxes_overlap(placed_boxes[i], placed_boxes[j], 0.0):
                overlaps += 1

    return BilingualDrawingLabelPlan(
        language=language,
        bilingual_drawing_labels=bilingual_drawing_labels,
        items=placed_items,
        overlap_count=overlaps,
        dimension_labels=dimension_labels,
    )


def translate_owner_summary_payload(
    *,
    summary_text: str | None,
    language: UserLanguage = "en",
) -> dict[str, Any]:
    """Build bilingual owner summary & sign-off notice while keeping technical dossier English."""
    eff_summary = (
        str(summary_text).strip()
        if summary_text and str(summary_text).strip()
        else translate_phrase("owner_no_scenario", language)
    )
    return {
        "language": language,
        "report_title": translate_phrase("report_title", language),
        "preliminary_stamp": translate_phrase("preliminary_stamp", language),
        "owner_summary": eff_summary,
        "signoff_notice": translate_phrase("owner_signoff_notice", language),
        "engineering_dossier_language": "en",
    }
