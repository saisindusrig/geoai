"""Strict user preferences and billing profile contracts (canonical SI internal storage)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

UnitSystem = Literal["metric", "imperial"]
CurrencyCode = Literal["INR", "USD", "EUR", "GBP"]
CodeStandard = Literal["IS_456", "ACI_318", "EUROCODE"]
ContingencyPct = Literal[5, 10, 15]
ConcreteGrade = Literal["M20", "M25", "M30", "M35"]
SteelGrade = Literal["Fe415", "Fe500", "Fe550"]
GraphicsQuality = Literal["auto", "high", "balanced", "performance"]
AssistantDetail = Literal["concise", "detailed"]
UserLanguage = Literal["en", "hi", "te", "ta", "kn", "ml", "mr", "gu", "bn", "pa"]

CODE_TO_JURISDICTION: dict[str, str] = {
    "IS_456": "IN",
    "ACI_318": "US",
    "EUROCODE": "EU",
}

CONCRETE_F_CK_MPA: dict[str, float] = {
    "M20": 20.0,
    "M25": 25.0,
    "M30": 30.0,
    "M35": 35.0,
}

STEEL_FY_MPA: dict[str, float] = {
    "Fe415": 415.0,
    "Fe500": 500.0,
    "Fe550": 550.0,
}


class UserPreferences(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    units: UnitSystem = "metric"
    currency: CurrencyCode = "INR"
    codeStandard: CodeStandard = "IS_456"
    contingencyPct: ContingencyPct = 10
    concreteGrade: ConcreteGrade = "M25"
    steelGrade: SteelGrade = "Fe500"
    graphicsQuality: GraphicsQuality = "auto"
    showMapLabels: bool = True
    autoSnapTerrain: bool = True
    showGridHelper: bool = True
    enableLocalWorkers: bool = True
    enableLocalAssetCache: bool = True
    assistantDetail: AssistantDetail = "concise"
    language: UserLanguage = "en"
    showDualUnits: bool = True
    bilingualDrawingLabels: bool = False


class UserPreferencesPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    units: UnitSystem | None = None
    currency: CurrencyCode | None = None
    codeStandard: CodeStandard | None = None
    contingencyPct: ContingencyPct | None = None
    concreteGrade: ConcreteGrade | None = None
    steelGrade: SteelGrade | None = None
    graphicsQuality: GraphicsQuality | None = None
    showMapLabels: bool | None = None
    autoSnapTerrain: bool | None = None
    showGridHelper: bool | None = None
    enableLocalWorkers: bool | None = None
    enableLocalAssetCache: bool | None = None
    assistantDetail: AssistantDetail | None = None
    language: UserLanguage | None = None
    showDualUnits: bool | None = None
    bilingualDrawingLabels: bool | None = None


class UserBillingProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    displayName: str = Field(default="", max_length=160)
    companyName: str = Field(default="", max_length=120)
    taxId: str = Field(default="", max_length=32)


class UserBillingProfilePatch(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    displayName: str | None = Field(default=None, max_length=160)
    companyName: str | None = Field(default=None, max_length=120)
    taxId: str | None = Field(default=None, max_length=32)


class UserPreferencesUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    preferences: UserPreferencesPatch | None = None
    billing_profile: UserBillingProfilePatch | None = None


class UserPreferencesResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    preferences: UserPreferences
    billing_profile: UserBillingProfile
    source: Literal["server", "default"] = "default"


def resolve_user_preferences(raw: object) -> UserPreferences:
    """Safely validate stored JSON preferences, falling back to canonical defaults per field."""
    defaults = UserPreferences().model_dump()
    if not isinstance(raw, dict):
        return UserPreferences()
    merged = {k: raw[k] for k in defaults if k in raw}
    # Normalize legacy graphics quality value.
    if merged.get("graphicsQuality") == "low":
        merged["graphicsQuality"] = "performance"
    try:
        return UserPreferences.model_validate({**defaults, **merged})
    except Exception:
        cleaned = dict(defaults)
        for key, value in merged.items():
            try:
                UserPreferences.model_validate({**cleaned, key: value})
                cleaned[key] = value
            except Exception:
                pass
        return UserPreferences.model_validate(cleaned)


def resolve_billing_profile(raw: object, *, fallback_name: str = "") -> UserBillingProfile:
    if not isinstance(raw, dict):
        return UserBillingProfile(displayName=fallback_name)
    try:
        profile = UserBillingProfile.model_validate(
            {
                "displayName": raw.get("displayName", fallback_name) or fallback_name,
                "companyName": str(raw.get("companyName", "") or "")[:120],
                "taxId": str(raw.get("taxId", "") or "").upper()[:32],
            }
        )
        return profile
    except Exception:
        return UserBillingProfile(displayName=fallback_name)
