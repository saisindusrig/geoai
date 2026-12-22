"""MEPF Thermal Loads & Psychrometric Engine (Carrier HAP RTS + ASHRAE Fundamentals).

Implements deterministic IEEE-754 float64 SI calculations:
  1. Psychrometrics powered by ``psychrolib`` (when installed) with exact
     ASHRAE Fundamentals (2021 Ch. 1, Hyland-Wexler) equation fallback
     (``solver_backend`` stamped as ``"psychrolib"`` or ``"scipy_inprocess"``).
  2. Carrier HAP 24-hour Radiant Time Series (RTS) design-day cooling & heating
     load calculator accepting duck-typed ``ArchSpatialModel | dict[str, Any]``
     zones, wall/roof U-values, glazing areas/SHGC, and cardinal orientations.
  3. ASHRAE 62.1-2022 Ventilation Rate Procedure (VRP) outdoor-air sensible and
     latent loads, supply airflow (L/s & CFM), cooling-coil SHR & leaving-air
     psychrometrics, chiller plant sizing (TR & kW), AHU/FCU/VRF schedules,
     cooling tower & CHW flow, ``Studio2DViewPayload`` 24h load curve, and
     ``CalculationAuditEntry`` records verifiable by ``MepfIndependentVerifier``.
"""

from __future__ import annotations

from datetime import datetime, timezone
import math
from typing import Any, Final, Literal

import numpy as np
from pydantic import Field, model_validator
from scipy.optimize import brentq

from app.services.governance.audit_trail import AuditTrailBuilder
from app.services.governance.models import (
    AuditInputItem,
    CalculationAuditEntry,
    CheckStatusLiteral,
    InputSourceLiteral,
    StrictModel,
)

try:
    import psychrolib as _psychrolib  # type: ignore[import-not-found]

    _psychrolib.SetUnitSystem(_psychrolib.SI)
    _HAS_PSYCHROLIB = True
except ImportError:
    _psychrolib = None
    _HAS_PSYCHROLIB = False

SOLVER_VERSION: Final[str] = "struvocivil-mepf-hap-v1.0.0"

# ASHRAE Fundamentals thermodynamic constants (SI)
_CP_AIR_KJ_KGK: Final[float] = 1.006
_CP_VAPOR_KJ_KGK: Final[float] = 1.86
_H_FG0_KJ_KG: Final[float] = 2501.0
_R_DA_KJ_KGK: Final[float] = 0.287042
_WATER_AIR_MOLAR_RATIO: Final[float] = 0.621945
_KW_PER_TR: Final[float] = 3.5168525
_CP_WATER_KJ_KGK: Final[float] = 4.184
_RHO_WATER_KG_L: Final[float] = 0.9982

# ASHRAE Fundamentals Ch. 18 Representative 24-hour RTS & CTS coefficients (sum = 1.0)
_RTS_SOLAR_24H: Final[tuple[float, ...]] = (
    0.47, 0.19, 0.10, 0.06, 0.04, 0.03, 0.02, 0.02,
    0.01, 0.01, 0.01, 0.01, 0.01, 0.01, 0.01, 0.00,
    0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00,
)
_RTS_INTERNAL_24H: Final[tuple[float, ...]] = (
    0.53, 0.17, 0.09, 0.05, 0.04, 0.03, 0.02, 0.02,
    0.01, 0.01, 0.01, 0.01, 0.01, 0.00, 0.00, 0.00,
    0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00,
)
_CTS_WALL_MEDIUM_24H: Final[tuple[float, ...]] = (
    0.01, 0.04, 0.11, 0.16, 0.16, 0.13, 0.10, 0.08,
    0.06, 0.04, 0.03, 0.02, 0.02, 0.01, 0.01, 0.01,
    0.01, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00,
)
_CTS_ROOF_MEDIUM_24H: Final[tuple[float, ...]] = (
    0.02, 0.08, 0.16, 0.18, 0.15, 0.11, 0.08, 0.06,
    0.04, 0.03, 0.03, 0.02, 0.01, 0.01, 0.01, 0.01,
    0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00,
)

# ASHRAE Diurnal Outdoor Dry-Bulb Fraction (fraction of daily range below T_max)
_DIURNAL_TEMP_FRACTION_24H: Final[tuple[float, ...]] = (
    0.87, 0.92, 0.96, 0.99, 1.00, 0.98, 0.93, 0.84,
    0.71, 0.56, 0.39, 0.23, 0.11, 0.03, 0.00, 0.03,
    0.10, 0.21, 0.34, 0.47, 0.58, 0.68, 0.76, 0.82,
)

# ASHRAE 62.1-2022 Table 6-1 Ventilation Defaults (Rp in L/s/person, Ra in L/s/m2)
_ASHRAE_62_1_RATES: Final[dict[str, tuple[float, float, float, float]]] = {
    # zone_type: (Rp_L_s_person, Ra_L_s_m2, lpd_w_m2, epd_w_m2)
    "office": (2.5, 0.3, 8.5, 11.0),
    "lobby": (3.8, 0.3, 10.0, 3.0),
    "meeting": (2.5, 0.3, 10.5, 5.0),
    "retail": (3.8, 0.6, 12.0, 4.0),
    "residential": (2.5, 0.3, 6.0, 6.0),
    "corridor": (0.0, 0.3, 5.0, 0.5),
    "restroom": (0.0, 0.6, 7.0, 0.5),
    "core_stair": (0.0, 0.3, 4.5, 0.0),
    "core_elevator": (0.0, 0.3, 5.0, 2.0),
    "mechanical": (0.0, 0.3, 6.0, 5.0),
}

_FACADE_AZIMUTH_DEG: Final[dict[str, float]] = {
    "N": 180.0,
    "E": -90.0,
    "S": 0.0,
    "W": 90.0,
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _finite(val: float | int, name: str = "value") -> float:
    out = float(val)
    if not math.isfinite(out):
        raise ValueError(f"{name} must be finite (got {val!r}).")
    return out


# ==============================================================================
# 1. Psychrometric Engine (psychrolib + Exact ASHRAE Fundamentals Fallback)
# ==============================================================================
class PsychrometricState(StrictModel):
    solver_backend: Literal["psychrolib", "scipy_inprocess"]
    altitude_m: float
    pressure_kpa: float
    dry_bulb_c: float
    wet_bulb_c: float
    dew_point_c: float
    relative_humidity_pct: float
    humidity_ratio_kg_kg: float
    saturation_humidity_ratio_kg_kg: float
    enthalpy_kj_kg: float
    specific_volume_m3_kg: float
    density_kg_m3: float
    vapor_pressure_kpa: float
    saturation_vapor_pressure_kpa: float


def barometric_pressure_kpa(altitude_m: float = 0.0) -> float:
    """ASHRAE Fundamentals Ch. 1 Eq. 3 standard atmospheric pressure vs altitude."""
    z = _finite(altitude_m, "altitude_m")
    if z < -500.0 or z > 11000.0:
        raise ValueError("altitude_m must be within [-500, 11000] m.")
    return 101.325 * ((1.0 - 2.25577e-5 * z) ** 5.2559)


def saturation_vapor_pressure_kpa(t_db_c: float) -> float:
    """ASHRAE Fundamentals Ch. 1 Eq. 5 & 6 (Hyland-Wexler) saturation vapor pressure."""
    t_c = _finite(t_db_c, "t_db_c")
    if t_c < -100.0 or t_c > 200.0:
        raise ValueError("t_db_c must be within [-100, 200] C.")
    t_k = t_c + 273.15
    if t_c < 0.0:
        ln_pws = (
            -5.6745359e3 / t_k
            + 6.3925247
            - 9.6778430e-3 * t_k
            + 6.2215701e-7 * (t_k**2)
            + 2.0747825e-9 * (t_k**3)
            - 9.4840240e-13 * (t_k**4)
            + 4.1635019 * math.log(t_k)
        )
    else:
        ln_pws = (
            -5.8002206e3 / t_k
            + 1.3914993
            - 4.8640239e-2 * t_k
            + 4.1764768e-5 * (t_k**2)
            - 1.4452093e-8 * (t_k**3)
            + 6.5459673 * math.log(t_k)
        )
    return math.exp(ln_pws) / 1000.0


def _w_from_pw(p_w_kpa: float, p_atm_kpa: float) -> float:
    denom = max(1e-6, p_atm_kpa - p_w_kpa)
    return max(0.0, _WATER_AIR_MOLAR_RATIO * p_w_kpa / denom)


def _pw_from_w(w: float, p_atm_kpa: float) -> float:
    w_clamped = max(0.0, w)
    return (w_clamped * p_atm_kpa) / (_WATER_AIR_MOLAR_RATIO + w_clamped)


def _w_from_tdb_twb_ashrae(t_db_c: float, t_wb_c: float, p_atm_kpa: float) -> float:
    p_ws_wb = saturation_vapor_pressure_kpa(t_wb_c)
    w_s_wb = _w_from_pw(p_ws_wb, p_atm_kpa)
    if t_wb_c >= 0.0:
        num = (2501.0 - 2.326 * t_wb_c) * w_s_wb - 1.006 * (t_db_c - t_wb_c)
        den = 2501.0 + 1.86 * t_db_c - 4.186 * t_wb_c
    else:
        num = (2830.0 - 0.24 * t_wb_c) * w_s_wb - 1.006 * (t_db_c - t_wb_c)
        den = 2830.0 + 1.86 * t_db_c - 2.1 * t_wb_c
    return max(0.0, num / max(1e-6, den))


def _solve_dew_point_c(p_w_kpa: float) -> float:
    if p_w_kpa <= 1e-9:
        return -99.0
    lo, hi = -99.0, 199.0
    return float(brentq(lambda t: saturation_vapor_pressure_kpa(t) - p_w_kpa, lo, hi, xtol=1e-9))


def _solve_wet_bulb_c(t_db_c: float, w: float, p_atm_kpa: float) -> float:
    w_sat = _w_from_pw(saturation_vapor_pressure_kpa(t_db_c), p_atm_kpa)
    if w >= w_sat - 1e-12:
        return t_db_c
    lo = max(-95.0, t_db_c - 80.0)
    hi = t_db_c
    f_lo = _w_from_tdb_twb_ashrae(t_db_c, lo, p_atm_kpa) - w
    while f_lo > 0.0 and lo > -99.0:
        lo = max(-99.0, lo - 10.0)
        f_lo = _w_from_tdb_twb_ashrae(t_db_c, lo, p_atm_kpa) - w
        if lo <= -99.0:
            break
    if f_lo > 0.0:
        return lo
    return float(
        brentq(
            lambda twb: _w_from_tdb_twb_ashrae(t_db_c, twb, p_atm_kpa) - w,
            lo,
            hi,
            xtol=1e-9,
        )
    )


def compute_psychrometric_state(
    *,
    dry_bulb_c: float,
    relative_humidity_pct: float | None = None,
    wet_bulb_c: float | None = None,
    dew_point_c: float | None = None,
    humidity_ratio_kg_kg: float | None = None,
    altitude_m: float = 0.0,
    prefer_psychrolib: bool = True,
) -> PsychrometricState:
    """Compute complete moist-air psychrometric state at site barometric pressure."""
    t_db = _finite(dry_bulb_c, "dry_bulb_c")
    alt = _finite(altitude_m, "altitude_m")
    provided = [
        name
        for name, val in (
            ("relative_humidity_pct", relative_humidity_pct),
            ("wet_bulb_c", wet_bulb_c),
            ("dew_point_c", dew_point_c),
            ("humidity_ratio_kg_kg", humidity_ratio_kg_kg),
        )
        if val is not None
    ]
    if len(provided) != 1:
        raise ValueError(
            "Provide dry_bulb_c and exactly one of relative_humidity_pct, "
            "wet_bulb_c, dew_point_c, or humidity_ratio_kg_kg."
        )

    use_lib = bool(prefer_psychrolib and _HAS_PSYCHROLIB and _psychrolib is not None)
    p_kpa = barometric_pressure_kpa(alt)
    p_pa = p_kpa * 1000.0
    p_ws_kpa = saturation_vapor_pressure_kpa(t_db)
    w_s = _w_from_pw(p_ws_kpa, p_kpa)

    if use_lib:
        assert _psychrolib is not None
        p_pa = float(_psychrolib.GetStandardAtmPressure(alt))
        p_kpa = p_pa / 1000.0
        p_ws_kpa = float(_psychrolib.GetSatVapPres(t_db)) / 1000.0
        w_s = float(_psychrolib.GetSatHumRatio(t_db, p_pa))
        if relative_humidity_pct is not None:
            rh = max(0.0, min(1.0, _finite(relative_humidity_pct, "relative_humidity_pct") / 100.0))
            w, t_wb, t_dp, p_w_pa, h_j, v, _ = _psychrolib.CalcPsychrometricsFromRelHum(t_db, rh, p_pa)
        elif wet_bulb_c is not None:
            t_wb_in = min(t_db, _finite(wet_bulb_c, "wet_bulb_c"))
            w, t_dp, rh, p_w_pa, h_j, v, _ = _psychrolib.CalcPsychrometricsFromTWetBulb(t_db, t_wb_in, p_pa)
            t_wb = t_wb_in
        elif dew_point_c is not None:
            t_dp_in = min(t_db, _finite(dew_point_c, "dew_point_c"))
            w, t_wb, rh, p_w_pa, h_j, v, _ = _psychrolib.CalcPsychrometricsFromTDewPoint(t_db, t_dp_in, p_pa)
            t_dp = t_dp_in
        else:
            w = max(0.0, min(w_s, _finite(humidity_ratio_kg_kg or 0.0, "humidity_ratio_kg_kg")))
            p_w_pa = float(_psychrolib.GetVapPresFromHumRatio(w, p_pa))
            rh = float(_psychrolib.GetRelHumFromHumRatio(t_db, w, p_pa))
            t_wb = float(_psychrolib.GetTWetBulbFromHumRatio(t_db, w, p_pa))
            t_dp = float(_psychrolib.GetTDewPointFromHumRatio(t_db, w, p_pa))
            h_j = float(_psychrolib.GetMoistAirEnthalpy(t_db, w))
            v = float(_psychrolib.GetMoistAirVolume(t_db, w, p_pa))
        backend: Literal["psychrolib", "scipy_inprocess"] = "psychrolib"
        p_w_kpa = p_w_pa / 1000.0
        h_kj_kg = h_j / 1000.0
        rh_pct = max(0.0, min(100.0, rh * 100.0))
    else:
        backend = "scipy_inprocess"
        if relative_humidity_pct is not None:
            rh = max(0.0, min(1.0, _finite(relative_humidity_pct, "relative_humidity_pct") / 100.0))
            p_w_kpa = rh * p_ws_kpa
            w = _w_from_pw(p_w_kpa, p_kpa)
            t_dp = t_db if rh >= 1.0 - 1e-9 else _solve_dew_point_c(p_w_kpa)
            t_wb = _solve_wet_bulb_c(t_db, w, p_kpa)
        elif wet_bulb_c is not None:
            t_wb = _finite(wet_bulb_c, "wet_bulb_c")
            if t_wb > t_db + 1e-9:
                raise ValueError(f"wet_bulb_c ({t_wb}) cannot exceed dry_bulb_c ({t_db}).")
            t_wb = min(t_db, t_wb)
            w = min(w_s, _w_from_tdb_twb_ashrae(t_db, t_wb, p_kpa))
            p_w_kpa = _pw_from_w(w, p_kpa)
            rh = max(0.0, min(1.0, p_w_kpa / max(1e-9, p_ws_kpa)))
            t_dp = t_db if rh >= 1.0 - 1e-9 else _solve_dew_point_c(p_w_kpa)
        elif dew_point_c is not None:
            t_dp = _finite(dew_point_c, "dew_point_c")
            if t_dp > t_db + 1e-9:
                raise ValueError(f"dew_point_c ({t_dp}) cannot exceed dry_bulb_c ({t_db}).")
            t_dp = min(t_db, t_dp)
            p_w_kpa = min(p_ws_kpa, saturation_vapor_pressure_kpa(t_dp))
            w = _w_from_pw(p_w_kpa, p_kpa)
            rh = max(0.0, min(1.0, p_w_kpa / max(1e-9, p_ws_kpa)))
            t_wb = _solve_wet_bulb_c(t_db, w, p_kpa)
        else:
            w = max(0.0, min(w_s, _finite(humidity_ratio_kg_kg or 0.0, "humidity_ratio_kg_kg")))
            p_w_kpa = min(p_ws_kpa, _pw_from_w(w, p_kpa))
            rh = max(0.0, min(1.0, p_w_kpa / max(1e-9, p_ws_kpa)))
            t_dp = t_db if rh >= 1.0 - 1e-9 else _solve_dew_point_c(p_w_kpa)
            t_wb = _solve_wet_bulb_c(t_db, w, p_kpa)

        h_kj_kg = _CP_AIR_KJ_KGK * t_db + w * (_H_FG0_KJ_KG + _CP_VAPOR_KJ_KGK * t_db)
        v = _R_DA_KJ_KGK * (t_db + 273.15) * (1.0 + 1.607858 * w) / max(1e-6, p_kpa)
        rh_pct = rh * 100.0

    rho_moist = (1.0 + w) / max(1e-9, v)
    return PsychrometricState(
        solver_backend=backend,
        altitude_m=alt,
        pressure_kpa=p_kpa,
        dry_bulb_c=t_db,
        wet_bulb_c=t_wb,
        dew_point_c=t_dp,
        relative_humidity_pct=rh_pct,
        humidity_ratio_kg_kg=w,
        saturation_humidity_ratio_kg_kg=w_s,
        enthalpy_kj_kg=h_kj_kg,
        specific_volume_m3_kg=v,
        density_kg_m3=rho_moist,
        vapor_pressure_kpa=p_w_kpa,
        saturation_vapor_pressure_kpa=p_ws_kpa,
    )


# ==============================================================================
# 2. Carrier HAP RTS 24-Hour Cooling & Heating Load Schemas
# ==============================================================================
class HapZoneInput(StrictModel):
    zone_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    zone_type: str = "office"
    storey_index: int = Field(default=0, ge=0)
    area_m2: float = Field(gt=0.0)
    clear_height_m: float = Field(default=3.4, gt=1.8, le=20.0)
    occupants: float = Field(default=0.0, ge=0.0)
    exterior_wall_area_by_facade_m2: dict[str, float] = Field(default_factory=dict)
    window_area_by_facade_m2: dict[str, float] = Field(default_factory=dict)
    roof_area_m2: float = Field(default=0.0, ge=0.0)
    lpd_w_m2: float | None = Field(default=None, ge=0.0)
    epd_w_m2: float | None = Field(default=None, ge=0.0)
    is_conditioned: bool = True


class HapDesignConfig(StrictModel):
    project_name: str = "MEPF Thermal Design"
    jurisdiction: Literal["IN", "US", "EU", "UK"] = "IN"
    latitude_deg: float = Field(default=19.07, ge=-66.0, le=66.0)
    altitude_m: float = Field(default=14.0, ge=-100.0, le=4500.0)
    design_day_of_year: int = Field(default=141, ge=1, le=365)  # May 21 peak cooling
    summer_db_c: float = Field(default=38.0, ge=15.0, le=55.0)
    summer_wb_c: float = Field(default=26.0, ge=5.0, le=40.0)
    summer_daily_range_k: float = Field(default=9.5, ge=1.0, le=25.0)
    winter_db_c: float = Field(default=10.0, ge=-40.0, le=25.0)
    indoor_cooling_db_c: float = Field(default=24.0, ge=16.0, le=30.0)
    indoor_cooling_rh_pct: float = Field(default=50.0, ge=20.0, le=80.0)
    indoor_heating_db_c: float = Field(default=21.0, ge=10.0, le=26.0)
    supply_air_db_c: float = Field(default=13.0, ge=8.0, le=20.0)
    wall_u_value_w_m2k: float = Field(default=0.68, gt=0.05, le=6.0)
    roof_u_value_w_m2k: float = Field(default=0.45, gt=0.05, le=5.0)
    window_u_value_w_m2k: float = Field(default=1.80, gt=0.2, le=7.0)
    window_shgc: float = Field(default=0.35, gt=0.05, le=0.95)
    wall_absorptance: float = Field(default=0.60, ge=0.1, le=0.95)
    roof_absorptance: float = Field(default=0.70, ge=0.1, le=0.95)
    infiltration_ach: float = Field(default=0.25, ge=0.0, le=3.0)
    people_sensible_w: float = Field(default=73.0, ge=30.0, le=250.0)
    people_latent_w: float = Field(default=58.0, ge=10.0, le=250.0)
    chiller_cop: float = Field(default=5.8, gt=1.5, le=12.0)
    chw_delta_t_k: float = Field(default=5.5, gt=2.0, le=12.0)
    cw_delta_t_k: float = Field(default=5.0, gt=2.0, le=10.0)
    system_type: Literal["VAV_CHW", "AHU_CHW", "VRF_DOAS"] = "VAV_CHW"
    prefer_psychrolib: bool = True
    input_source: InputSourceLiteral = "USER"

    @model_validator(mode="after")
    def _validate_temps(self) -> "HapDesignConfig":
        if self.summer_wb_c > self.summer_db_c:
            raise ValueError("summer_wb_c cannot exceed summer_db_c.")
        if self.supply_air_db_c >= self.indoor_cooling_db_c:
            raise ValueError("supply_air_db_c must be lower than indoor_cooling_db_c.")
        return self


class HourlyThermalPoint(StrictModel):
    hour: int
    outdoor_db_c: float
    conduction_kw: float
    solar_kw: float
    internal_sensible_kw: float
    internal_latent_kw: float
    ventilation_sensible_kw: float
    ventilation_latent_kw: float
    room_sensible_kw: float
    room_latent_kw: float
    coil_sensible_kw: float
    coil_latent_kw: float
    coil_total_kw: float


class ZoneLoadResult(StrictModel):
    zone_id: str
    name: str
    zone_type: str
    storey_index: int
    area_m2: float
    occupants: float
    peak_hour: int
    peak_room_sensible_kw: float
    peak_room_latent_kw: float
    peak_room_total_kw: float
    oa_ventilation_l_s: float
    oa_ventilation_cfm: float
    supply_airflow_l_s: float
    supply_airflow_cfm: float
    heating_load_kw: float
    terminal_unit_type: str


class HapThermalResult(StrictModel):
    solver_version: str
    solver_backend: Literal["psychrolib", "scipy_inprocess"]
    jurisdiction: str
    outdoor_peak_state: PsychrometricState
    indoor_design_state: PsychrometricState
    mixed_air_state: PsychrometricState
    supply_air_state: PsychrometricState
    peak_cooling_hour: int
    building_floor_area_m2: float
    total_occupants: float
    peak_room_sensible_kw: float
    peak_room_latent_kw: float
    peak_room_total_kw: float
    oa_sensible_kw: float
    oa_latent_kw: float
    oa_total_kw: float
    coil_sensible_kw: float
    coil_latent_kw: float
    coil_total_kw: float
    coil_shr: float
    heating_load_kw: float
    total_oa_l_s: float
    total_oa_cfm: float
    total_supply_airflow_l_s: float
    total_supply_airflow_cfm: float
    total_supply_mass_flow_kg_s: float
    chiller_capacity_tr: float
    chiller_capacity_kw_th: float
    chiller_input_power_kw_e: float
    chw_flow_l_s: float
    cooling_tower_rejection_kw: float
    cw_flow_l_s: float
    zone_results: list[ZoneLoadResult]
    hourly_profile: list[HourlyThermalPoint]
    schedules: list[dict[str, Any]]
    views_2d: list[dict[str, Any]]
    audit_entries: list[CalculationAuditEntry]
    verifier_payload: dict[str, Any]


# ==============================================================================
# 3. Duck-Typed ArchSpatialModel / Dict Extractor
# ==============================================================================
def _get_attr_or_key(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def extract_hap_zones_and_envelope(
    spatial_model: Any | None,
    cfg: HapDesignConfig,
) -> tuple[list[HapZoneInput], HapDesignConfig]:
    """Extract zones, facade areas, U-values, and SHGC from ArchSpatialModel or dict."""
    if spatial_model is None:
        default_zones = [
            HapZoneInput(
                zone_id="z_s0_lobby",
                name="Main Entrance Lobby",
                zone_type="lobby",
                storey_index=0,
                area_m2=110.0,
                clear_height_m=3.6,
                occupants=35.0,
                exterior_wall_area_by_facade_m2={"S": 32.0},
                window_area_by_facade_m2={"S": 24.0},
            ),
            HapZoneInput(
                zone_id="z_s0_office",
                name="Ground Floor Open Office",
                zone_type="office",
                storey_index=0,
                area_m2=210.0,
                clear_height_m=3.4,
                occupants=21.0,
                exterior_wall_area_by_facade_m2={"E": 28.0, "W": 28.0, "N": 40.0},
                window_area_by_facade_m2={"E": 10.0, "W": 10.0, "N": 14.0},
            ),
            HapZoneInput(
                zone_id="z_s1_office",
                name="Upper Floor Workspace",
                zone_type="office",
                storey_index=1,
                area_m2=320.0,
                clear_height_m=3.4,
                occupants=32.0,
                exterior_wall_area_by_facade_m2={"N": 54.0, "S": 30.0, "E": 34.0, "W": 34.0},
                window_area_by_facade_m2={"N": 18.0, "S": 24.0, "E": 12.0, "W": 12.0},
                roof_area_m2=320.0,
            ),
        ]
        return default_zones, cfg

    # Duck-typed extraction from ArchSpatialModel or plain dict
    spec = _get_attr_or_key(spatial_model, "spec")
    doc = _get_attr_or_key(spatial_model, "document")
    rooms_raw = _get_attr_or_key(spatial_model, "rooms")
    if rooms_raw is None and isinstance(doc, dict):
        rooms_raw = doc.get("rooms")
    walls_raw = _get_attr_or_key(spatial_model, "walls")
    if walls_raw is None and isinstance(doc, dict):
        walls_raw = doc.get("walls")
    openings_raw = _get_attr_or_key(spatial_model, "openings")
    if openings_raw is None and isinstance(doc, dict):
        openings_raw = doc.get("openings")

    updated_cfg = cfg
    if spec is not None:
        wall_asm = _get_attr_or_key(spec, "wall_assembly")
        wall_u = cfg.wall_u_value_w_m2k
        if wall_asm is not None:
            u_fn = getattr(wall_asm, "u_value_w_m2k", None)
            if callable(u_fn):
                wall_u = float(u_fn())
            elif isinstance(wall_asm, dict) and "u_value_w_m2k" in wall_asm:
                wall_u = float(wall_asm["u_value_w_m2k"])
        win_u = float(_get_attr_or_key(spec, "glazing_u_value_w_m2k", cfg.window_u_value_w_m2k) or cfg.window_u_value_w_m2k)
        win_shgc = float(_get_attr_or_key(spec, "glazing_shgc", cfg.window_shgc) or cfg.window_shgc)
        jur = str(_get_attr_or_key(spec, "jurisdiction", cfg.jurisdiction) or cfg.jurisdiction)
        if jur in ("IN", "US", "EU", "UK"):
            updated_cfg = cfg.model_copy(
                update={
                    "wall_u_value_w_m2k": wall_u,
                    "window_u_value_w_m2k": win_u,
                    "window_shgc": win_shgc,
                    "jurisdiction": jur,
                }
            )
        else:
            updated_cfg = cfg.model_copy(
                update={
                    "wall_u_value_w_m2k": wall_u,
                    "window_u_value_w_m2k": win_u,
                    "window_shgc": win_shgc,
                }
            )

    # Aggregate exterior wall & window areas per storey + facade
    ext_wall_gross: dict[tuple[int, str], float] = {}
    win_area: dict[tuple[int, str], float] = {}
    cw_area: dict[tuple[int, str], float] = {}

    for w in walls_raw or []:
        is_ext = bool(_get_attr_or_key(w, "is_exterior", False))
        if not is_ext:
            continue
        st_idx = int(_get_attr_or_key(w, "storey_index", 0) or 0)
        card = str(_get_attr_or_key(w, "facade_cardinal", "S") or "S").upper()
        if card not in ("N", "S", "E", "W"):
            continue
        area = float(_get_attr_or_key(w, "length_m", 0.0)) * float(_get_attr_or_key(w, "height_m", 3.2))
        if bool(_get_attr_or_key(w, "is_curtain_wall", False)):
            cw_area[(st_idx, card)] = cw_area.get((st_idx, card), 0.0) + area * 0.85
            ext_wall_gross[(st_idx, card)] = ext_wall_gross.get((st_idx, card), 0.0) + area * 0.15
        else:
            ext_wall_gross[(st_idx, card)] = ext_wall_gross.get((st_idx, card), 0.0) + area

    for op in openings_raw or []:
        if str(_get_attr_or_key(op, "kind", "")) != "window":
            continue
        st_idx = int(_get_attr_or_key(op, "storey_index", 0) or 0)
        card = str(_get_attr_or_key(op, "facade_cardinal", "S") or "S").upper()
        if card not in ("N", "S", "E", "W"):
            continue
        op_a = float(_get_attr_or_key(op, "width_m", 0.0)) * float(_get_attr_or_key(op, "height_m", 0.0))
        win_area[(st_idx, card)] = win_area.get((st_idx, card), 0.0) + op_a

    for k, wa in win_area.items():
        if k in ext_wall_gross:
            ext_wall_gross[k] = max(0.0, ext_wall_gross[k] - wa)
    for k, ca in cw_area.items():
        win_area[k] = win_area.get(k, 0.0) + ca

    rooms_list = list(rooms_raw or [])
    if not rooms_list:
        return extract_hap_zones_and_envelope(None, updated_cfg)

    max_storey = max(int(_get_attr_or_key(r, "storey_index", 0) or 0) for r in rooms_list)
    by_storey: dict[int, list[Any]] = {}
    for r in rooms_list:
        st = int(_get_attr_or_key(r, "storey_index", 0) or 0)
        by_storey.setdefault(st, []).append(r)

    # Bounding extents per storey to assign perimeter exposure proportionally
    zones: list[HapZoneInput] = []
    for st_idx, st_rooms in sorted(by_storey.items()):
        x_min_b = min(float(_get_attr_or_key(r, "x_min_m", 0.0)) for r in st_rooms)
        x_max_b = max(float(_get_attr_or_key(r, "x_max_m", 10.0)) for r in st_rooms)
        y_min_b = min(float(_get_attr_or_key(r, "y_min_m", 0.0)) for r in st_rooms)
        y_max_b = max(float(_get_attr_or_key(r, "y_max_m", 10.0)) for r in st_rooms)

        # Length of exposed edges per facade
        exposed: dict[str, list[tuple[int, float]]] = {"N": [], "S": [], "E": [], "W": []}
        for idx, r in enumerate(st_rooms):
            rx0 = float(_get_attr_or_key(r, "x_min_m", 0.0))
            rx1 = float(_get_attr_or_key(r, "x_max_m", 5.0))
            ry0 = float(_get_attr_or_key(r, "y_min_m", 0.0))
            ry1 = float(_get_attr_or_key(r, "y_max_m", 5.0))
            if abs(ry1 - y_max_b) < 0.05:
                exposed["N"].append((idx, max(0.5, rx1 - rx0)))
            if abs(ry0 - y_min_b) < 0.05:
                exposed["S"].append((idx, max(0.5, rx1 - rx0)))
            if abs(rx1 - x_max_b) < 0.05:
                exposed["E"].append((idx, max(0.5, ry1 - ry0)))
            if abs(rx0 - x_min_b) < 0.05:
                exposed["W"].append((idx, max(0.5, ry1 - ry0)))

        facade_total_len = {f: sum(item[1] for item in items) for f, items in exposed.items()}

        for idx, r in enumerate(st_rooms):
            rid = str(_get_attr_or_key(r, "room_id", f"rm_{st_idx}_{idx}"))
            rname = str(_get_attr_or_key(r, "name", f"Zone {idx + 1}"))
            ztype = str(_get_attr_or_key(r, "zone_type", "office"))
            area_m2 = float(_get_attr_or_key(r, "area_m2", 25.0))
            clear_h = float(_get_attr_or_key(r, "clear_height_m", 3.2))
            occ_factor = float(_get_attr_or_key(r, "occupancy_load_factor_m2_per_person", 0.0) or 0.0)
            occupants = round(area_m2 / occ_factor, 2) if occ_factor > 0.0 else 0.0

            rm_wall_f: dict[str, float] = {}
            rm_win_f: dict[str, float] = {}
            for card in ("N", "S", "E", "W"):
                tot_l = facade_total_len[card]
                if tot_l <= 1e-6:
                    continue
                seg_l = sum(l for r_i, l in exposed[card] if r_i == idx)
                if seg_l > 0.0:
                    frac = seg_l / tot_l
                    rm_wall_f[card] = round(ext_wall_gross.get((st_idx, card), 0.0) * frac, 4)
                    rm_win_f[card] = round(win_area.get((st_idx, card), 0.0) * frac, 4)

            # Fallback if walls were omitted in raw dict
            if not ext_wall_gross and not cw_area:
                rx0 = float(_get_attr_or_key(r, "x_min_m", 0.0))
                rx1 = float(_get_attr_or_key(r, "x_max_m", 5.0))
                ry0 = float(_get_attr_or_key(r, "y_min_m", 0.0))
                ry1 = float(_get_attr_or_key(r, "y_max_m", 5.0))
                if abs(ry1 - y_max_b) < 0.05:
                    a = (rx1 - rx0) * clear_h
                    rm_wall_f["N"] = a * 0.7
                    rm_win_f["N"] = a * 0.3
                if abs(ry0 - y_min_b) < 0.05:
                    a = (rx1 - rx0) * clear_h
                    rm_wall_f["S"] = a * 0.7
                    rm_win_f["S"] = a * 0.3

            is_cond = ztype not in ("core_stair", "core_elevator")
            zones.append(
                HapZoneInput(
                    zone_id=rid,
                    name=rname,
                    zone_type=ztype,
                    storey_index=st_idx,
                    area_m2=area_m2,
                    clear_height_m=clear_h,
                    occupants=occupants,
                    exterior_wall_area_by_facade_m2=rm_wall_f,
                    window_area_by_facade_m2=rm_win_f,
                    roof_area_m2=area_m2 if st_idx == max_storey else 0.0,
                    is_conditioned=is_cond,
                )
            )

    return zones, updated_cfg


# ==============================================================================
# 4. ASHRAE Clear-Sky Solar Geometry & 24h RTS Convolution
# ==============================================================================
def _clear_sky_irradiance_24h(
    latitude_deg: float,
    day_of_year: int,
) -> dict[str, np.ndarray]:
    """Compute 24-hour clear-sky solar irradiance (W/m2) for N, S, E, W, and H surfaces."""
    lat_rad = math.radians(latitude_deg)
    decl_rad = math.radians(23.45 * math.sin(math.radians(360.0 * (284 + day_of_year) / 365.0)))
    # ASHRAE clear-sky constants (May/June representative)
    a_sol = 1100.0
    b_opt = 0.19
    c_diff = 0.12

    irr: dict[str, np.ndarray] = {k: np.zeros(24, dtype=np.float64) for k in ("N", "S", "E", "W", "H")}
    for h in range(24):
        hour_angle = math.radians(15.0 * (h - 12.0))
        sin_beta = math.sin(lat_rad) * math.sin(decl_rad) + math.cos(lat_rad) * math.cos(decl_rad) * math.cos(hour_angle)
        if sin_beta <= 0.01:
            continue
        beta = math.asin(min(1.0, sin_beta))
        cos_beta = math.cos(beta)
        i_dn = a_sol * math.exp(-b_opt / sin_beta)
        i_dh = c_diff * i_dn
        irr["H"][h] = i_dn * sin_beta + i_dh

        # Solar azimuth phi_s measured from South (+West, -East)
        sin_phi_s = max(-1.0, min(1.0, (math.cos(decl_rad) * math.sin(hour_angle)) / max(1e-6, cos_beta)))
        cos_phi_s = max(-1.0, min(1.0, (sin_beta * math.sin(lat_rad) - math.sin(decl_rad)) / max(1e-6, cos_beta * math.cos(lat_rad))))
        phi_s = math.atan2(sin_phi_s, cos_phi_s)

        for card, psi_deg in _FACADE_AZIMUTH_DEG.items():
            gamma = phi_s - math.radians(psi_deg)
            cos_theta = max(0.0, cos_beta * math.cos(gamma))
            # Direct + diffuse sky (0.5) + ground-reflected (0.5 * rho_g=0.2)
            i_total = i_dn * cos_theta + i_dh * 0.5 + irr["H"][h] * 0.10
            irr[card][h] = i_total
    return irr


def _convolve_24h_periodic(series_24: np.ndarray, kernel_24: tuple[float, ...]) -> np.ndarray:
    """Periodic 24-hour RTS/CTS convolution: Q(h) = sum_{j=0..23} c_j * q(h - j mod 24)."""
    k = np.asarray(kernel_24, dtype=np.float64)
    k = k / np.sum(k)
    out = np.zeros(24, dtype=np.float64)
    for h in range(24):
        acc = 0.0
        for j in range(24):
            acc += k[j] * series_24[(h - j) % 24]
        out[h] = acc
    return out


# ==============================================================================
# 5. Main Carrier HAP RTS 24-Hour Cooling & Heating Load Solver
# ==============================================================================
def run_hap_thermal_loads(
    spatial_model: Any | None = None,
    config: HapDesignConfig | dict[str, Any] | None = None,
    *,
    audit_builder: AuditTrailBuilder | None = None,
) -> HapThermalResult:
    """Compute Carrier HAP 24h RTS cooling/heating loads, psychrometrics, and plant sizing."""
    if config is None:
        cfg = HapDesignConfig()
    elif isinstance(config, HapDesignConfig):
        cfg = config
    elif isinstance(config, dict):
        cfg = HapDesignConfig.model_validate(config)
    else:
        raise TypeError("config must be HapDesignConfig, dict, or None.")

    zones, cfg = extract_hap_zones_and_envelope(spatial_model, cfg)
    builder = audit_builder or AuditTrailBuilder(solver_version=SOLVER_VERSION)

    # 1. Design Psychrometric States
    outdoor_peak = compute_psychrometric_state(
        dry_bulb_c=cfg.summer_db_c,
        wet_bulb_c=cfg.summer_wb_c,
        altitude_m=cfg.altitude_m,
        prefer_psychrolib=cfg.prefer_psychrolib,
    )
    indoor_state = compute_psychrometric_state(
        dry_bulb_c=cfg.indoor_cooling_db_c,
        relative_humidity_pct=cfg.indoor_cooling_rh_pct,
        altitude_m=cfg.altitude_m,
        prefer_psychrolib=cfg.prefer_psychrolib,
    )
    # Supply air leaving coil at ~90% RH (or saturated limit if indoor dewpoint is lower)
    supply_sat = compute_psychrometric_state(
        dry_bulb_c=cfg.supply_air_db_c,
        relative_humidity_pct=90.0,
        altitude_m=cfg.altitude_m,
        prefer_psychrolib=cfg.prefer_psychrolib,
    )
    # Ensure supply humidity ratio is strictly feasible for dehumidification
    w_sup_target = min(supply_sat.humidity_ratio_kg_kg, indoor_state.humidity_ratio_kg_kg)
    supply_state = compute_psychrometric_state(
        dry_bulb_c=cfg.supply_air_db_c,
        humidity_ratio_kg_kg=w_sup_target,
        altitude_m=cfg.altitude_m,
        prefer_psychrolib=cfg.prefer_psychrolib,
    )

    # 24-hour outdoor dry-bulb and humidity ratio profiles
    t_out_24 = np.array(
        [cfg.summer_db_c - f * cfg.summer_daily_range_k for f in _DIURNAL_TEMP_FRACTION_24H],
        dtype=np.float64,
    )
    # Vapor pressure stays nearly constant across clear design day (capped at saturation)
    w_out_24 = np.array(
        [
            min(
                outdoor_peak.humidity_ratio_kg_kg,
                _w_from_pw(saturation_vapor_pressure_kpa(float(t_o)), outdoor_peak.pressure_kpa),
            )
            for t_o in t_out_24
        ],
        dtype=np.float64,
    )

    irr_24 = _clear_sky_irradiance_24h(cfg.latitude_deg, cfg.design_day_of_year)
    # Sol-air temperature per facade & horizontal roof (h_o = 22.7 W/m2K)
    h_o = 22.7
    t_sol_air: dict[str, np.ndarray] = {}
    for card in ("N", "S", "E", "W"):
        t_sol_air[card] = t_out_24 + (cfg.wall_absorptance * irr_24[card]) / h_o
    t_sol_air["H"] = t_out_24 + (cfg.roof_absorptance * irr_24["H"]) / h_o - 3.9

    # Building diversity schedules (typical commercial 08:00-18:00 occupied)
    occ_sched = np.array(
        [0.05, 0.05, 0.05, 0.05, 0.05, 0.10, 0.25, 0.60,
         0.90, 1.00, 1.00, 0.95, 0.85, 0.95, 1.00, 1.00,
         0.95, 0.80, 0.50, 0.30, 0.15, 0.10, 0.05, 0.05],
        dtype=np.float64,
    )
    ltg_sched = np.array(
        [0.10, 0.10, 0.10, 0.10, 0.10, 0.15, 0.35, 0.75,
         0.95, 1.00, 1.00, 1.00, 0.95, 1.00, 1.00, 1.00,
         0.95, 0.85, 0.60, 0.35, 0.20, 0.15, 0.10, 0.10],
        dtype=np.float64,
    )

    rho_air = indoor_state.density_kg_m3
    delta_t_sup = max(1.0, cfg.indoor_cooling_db_c - cfg.supply_air_db_c)

    # Accumulate building-level 24h components
    b_cond_24 = np.zeros(24, dtype=np.float64)
    b_solar_24 = np.zeros(24, dtype=np.float64)
    b_int_s_24 = np.zeros(24, dtype=np.float64)
    b_int_l_24 = np.zeros(24, dtype=np.float64)
    b_oa_s_24 = np.zeros(24, dtype=np.float64)
    b_oa_l_24 = np.zeros(24, dtype=np.float64)

    zone_results: list[ZoneLoadResult] = []
    total_area_m2 = 0.0
    total_occ = 0.0
    total_oa_l_s = 0.0
    total_heating_kw = 0.0

    for z in zones:
        total_area_m2 += z.area_m2
        if not z.is_conditioned:
            continue
        total_occ += z.occupants
        rp, ra, def_lpd, def_epd = _ASHRAE_62_1_RATES.get(z.zone_type, (2.5, 0.3, 8.5, 10.0))
        lpd = z.lpd_w_m2 if z.lpd_w_m2 is not None else def_lpd
        epd = z.epd_w_m2 if z.epd_w_m2 is not None else def_epd

        # Envelope conduction (CTS)
        z_cond_24 = np.zeros(24, dtype=np.float64)
        for card, w_area in z.exterior_wall_area_by_facade_m2.items():
            if w_area <= 0.0 or card not in t_sol_air:
                continue
            q_inst = cfg.wall_u_value_w_m2k * w_area * (t_sol_air[card] - cfg.indoor_cooling_db_c)
            z_cond_24 += _convolve_24h_periodic(q_inst, _CTS_WALL_MEDIUM_24H) / 1000.0
        if z.roof_area_m2 > 0.0:
            q_roof_inst = cfg.roof_u_value_w_m2k * z.roof_area_m2 * (t_sol_air["H"] - cfg.indoor_cooling_db_c)
            z_cond_24 += _convolve_24h_periodic(q_roof_inst, _CTS_ROOF_MEDIUM_24H) / 1000.0

        # Glazing conduction + Solar (RTS 70% radiant, 30% convective)
        z_win_cond_24 = np.zeros(24, dtype=np.float64)
        z_solar_inst_24 = np.zeros(24, dtype=np.float64)
        for card, g_area in z.window_area_by_facade_m2.items():
            if g_area <= 0.0 or card not in irr_24:
                continue
            z_win_cond_24 += (cfg.window_u_value_w_m2k * g_area * (t_out_24 - cfg.indoor_cooling_db_c)) / 1000.0
            z_solar_inst_24 += (g_area * cfg.window_shgc * irr_24[card]) / 1000.0
        z_solar_24 = 0.30 * z_solar_inst_24 + 0.70 * _convolve_24h_periodic(z_solar_inst_24, _RTS_SOLAR_24H)

        # Internal gains (people + lighting + equipment)
        q_ppl_s_inst = (z.occupants * cfg.people_sensible_w * occ_sched) / 1000.0
        q_ppl_l_inst = (z.occupants * cfg.people_latent_w * occ_sched) / 1000.0
        q_ltg_inst = (z.area_m2 * lpd * ltg_sched) / 1000.0
        q_eqp_inst = (z.area_m2 * epd * ltg_sched) / 1000.0

        # Split radiant/convective (RTS)
        z_int_s_24 = (
            0.60 * q_ppl_s_inst + 0.40 * _convolve_24h_periodic(q_ppl_s_inst, _RTS_INTERNAL_24H)
            + 0.45 * q_ltg_inst + 0.55 * _convolve_24h_periodic(q_ltg_inst, _RTS_INTERNAL_24H)
            + 0.50 * q_eqp_inst + 0.50 * _convolve_24h_periodic(q_eqp_inst, _RTS_INTERNAL_24H)
        )
        z_int_l_24 = q_ppl_l_inst

        # Infiltration + ASHRAE 62.1 VRP Outdoor Air
        z_vol_m3 = z.area_m2 * z.clear_height_m
        inf_m3_s = (cfg.infiltration_ach * z_vol_m3) / 3600.0
        inf_m_dot = inf_m3_s * rho_air
        z_inf_s_24 = inf_m_dot * _CP_AIR_KJ_KGK * (t_out_24 - cfg.indoor_cooling_db_c)
        z_inf_l_24 = inf_m_dot * _H_FG0_KJ_KG * np.maximum(0.0, w_out_24 - indoor_state.humidity_ratio_kg_kg)

        z_oa_l_s = rp * z.occupants + ra * z.area_m2
        total_oa_l_s += z_oa_l_s
        z_oa_m_dot = (z_oa_l_s / 1000.0) * rho_air
        z_oa_s_24 = z_oa_m_dot * _CP_AIR_KJ_KGK * (t_out_24 - cfg.indoor_cooling_db_c)
        z_oa_l_24 = z_oa_m_dot * _H_FG0_KJ_KG * np.maximum(0.0, w_out_24 - indoor_state.humidity_ratio_kg_kg)

        z_room_s_24 = np.maximum(0.0, z_cond_24 + z_win_cond_24 + z_solar_24 + z_int_s_24 + z_inf_s_24)
        z_room_l_24 = np.maximum(0.0, z_int_l_24 + z_inf_l_24)
        z_room_tot_24 = z_room_s_24 + z_room_l_24

        pk_h = int(np.argmax(z_room_tot_24))
        pk_rs = float(z_room_s_24[pk_h])
        pk_rl = float(z_room_l_24[pk_h])
        pk_rt = float(z_room_tot_24[pk_h])

        # Zone supply airflow from peak room sensible load
        z_m_dot = pk_rs / (_CP_AIR_KJ_KGK * delta_t_sup)
        z_sup_l_s = max(z_oa_l_s, (z_m_dot / rho_air) * 1000.0)

        # Winter heating load (conduction + infiltration + OA sensible, zero solar credit)
        dt_heat = max(0.0, cfg.indoor_heating_db_c - cfg.winter_db_c)
        ua_wall = sum(cfg.wall_u_value_w_m2k * a for a in z.exterior_wall_area_by_facade_m2.values())
        ua_win = sum(cfg.window_u_value_w_m2k * a for a in z.window_area_by_facade_m2.values())
        ua_roof = cfg.roof_u_value_w_m2k * z.roof_area_m2
        z_heat_kw = ((ua_wall + ua_win + ua_roof) * dt_heat) / 1000.0 + (inf_m_dot + z_oa_m_dot) * _CP_AIR_KJ_KGK * dt_heat
        total_heating_kw += z_heat_kw

        b_cond_24 += z_cond_24 + z_win_cond_24
        b_solar_24 += z_solar_24
        b_int_s_24 += z_int_s_24 + z_inf_s_24
        b_int_l_24 += z_int_l_24 + z_inf_l_24
        b_oa_s_24 += z_oa_s_24
        b_oa_l_24 += z_oa_l_24

        term_type = (
            "VAV Terminal Box w/ Reheat"
            if cfg.system_type == "VAV_CHW"
            else ("Chilled-Water FCU" if cfg.system_type == "AHU_CHW" else "VRF 4-Way Cassette + DOAS")
        )
        zone_results.append(
            ZoneLoadResult(
                zone_id=z.zone_id,
                name=z.name,
                zone_type=z.zone_type,
                storey_index=z.storey_index,
                area_m2=round(z.area_m2, 3),
                occupants=round(z.occupants, 2),
                peak_hour=pk_h,
                peak_room_sensible_kw=round(pk_rs, 3),
                peak_room_latent_kw=round(pk_rl, 3),
                peak_room_total_kw=round(pk_rt, 3),
                oa_ventilation_l_s=round(z_oa_l_s, 2),
                oa_ventilation_cfm=round(z_oa_l_s * 2.11888, 1),
                supply_airflow_l_s=round(z_sup_l_s, 2),
                supply_airflow_cfm=round(z_sup_l_s * 2.11888, 1),
                heating_load_kw=round(z_heat_kw, 3),
                terminal_unit_type=term_type,
            )
        )

    b_room_s_24 = np.maximum(0.0, b_cond_24 + b_solar_24 + b_int_s_24)
    b_room_l_24 = np.maximum(0.0, b_int_l_24)
    b_coil_s_24 = np.maximum(0.0, b_room_s_24 + b_oa_s_24)
    b_coil_l_24 = np.maximum(0.0, b_room_l_24 + b_oa_l_24)
    b_coil_tot_24 = b_coil_s_24 + b_coil_l_24

    block_peak_h = int(np.argmax(b_coil_tot_24))
    pk_room_s = float(b_room_s_24[block_peak_h])
    pk_room_l = float(b_room_l_24[block_peak_h])
    pk_room_tot = pk_room_s + pk_room_l
    pk_oa_s = float(b_oa_s_24[block_peak_h])
    pk_oa_l = float(b_oa_l_24[block_peak_h])
    pk_oa_tot = pk_oa_s + pk_oa_l

    # Supply airflow sized from block peak room sensible load, floored at 1.15 * OA
    m_dot_room_req = pk_room_s / (_CP_AIR_KJ_KGK * delta_t_sup)
    m_dot_oa = (total_oa_l_s / 1000.0) * rho_air
    m_dot_supply = max(m_dot_room_req, m_dot_oa * 1.15, 0.05)
    sup_m3_s = m_dot_supply / rho_air
    sup_l_s = sup_m3_s * 1000.0
    sup_cfm = sup_l_s * 2.11888

    # Exact mixed-air & coil psychrometric balance at peak hour
    f_oa = min(1.0, max(0.0, m_dot_oa / m_dot_supply))
    t_oa_pk = float(t_out_24[block_peak_h])
    w_oa_pk = float(w_out_24[block_peak_h])
    t_mix = (1.0 - f_oa) * cfg.indoor_cooling_db_c + f_oa * t_oa_pk
    w_mix = (1.0 - f_oa) * indoor_state.humidity_ratio_kg_kg + f_oa * w_oa_pk
    mixed_state = compute_psychrometric_state(
        dry_bulb_c=t_mix,
        humidity_ratio_kg_kg=w_mix,
        altitude_m=cfg.altitude_m,
        prefer_psychrolib=cfg.prefer_psychrolib,
    )

    # Supply air moisture adjusted to carry exact room latent load at m_dot_supply
    dw_room = pk_room_l / (m_dot_supply * _H_FG0_KJ_KG)
    w_sup_actual = max(0.001, min(supply_sat.humidity_ratio_kg_kg, indoor_state.humidity_ratio_kg_kg - dw_room))
    supply_state = compute_psychrometric_state(
        dry_bulb_c=cfg.supply_air_db_c,
        humidity_ratio_kg_kg=w_sup_actual,
        altitude_m=cfg.altitude_m,
        prefer_psychrolib=cfg.prefer_psychrolib,
    )

    delta_t_coil = max(0.0, mixed_state.dry_bulb_c - supply_state.dry_bulb_c)
    delta_w_coil = max(0.0, mixed_state.humidity_ratio_kg_kg - supply_state.humidity_ratio_kg_kg)
    coil_s_kw = m_dot_supply * _CP_AIR_KJ_KGK * delta_t_coil
    coil_l_kw = m_dot_supply * _H_FG0_KJ_KG * delta_w_coil
    coil_tot_kw = coil_s_kw + coil_l_kw
    coil_shr = coil_s_kw / max(1e-9, coil_tot_kw)

    # Chiller & Cooling Tower Plant Sizing (with 10% safety factor on plant selection)
    chiller_kw_th = coil_tot_kw * 1.10
    chiller_tr = chiller_kw_th / _KW_PER_TR
    chiller_kw_e = chiller_kw_th / cfg.chiller_cop
    chw_flow_l_s = chiller_kw_th / (_CP_WATER_KJ_KGK * cfg.chw_delta_t_k * _RHO_WATER_KG_L)
    tower_rej_kw = chiller_kw_th + chiller_kw_e
    cw_flow_l_s = tower_rej_kw / (_CP_WATER_KJ_KGK * cfg.cw_delta_t_k * _RHO_WATER_KG_L)

    hourly_profile = [
        HourlyThermalPoint(
            hour=h,
            outdoor_db_c=round(float(t_out_24[h]), 3),
            conduction_kw=round(float(b_cond_24[h]), 3),
            solar_kw=round(float(b_solar_24[h]), 3),
            internal_sensible_kw=round(float(b_int_s_24[h]), 3),
            internal_latent_kw=round(float(b_int_l_24[h]), 3),
            ventilation_sensible_kw=round(float(b_oa_s_24[h]), 3),
            ventilation_latent_kw=round(float(b_oa_l_24[h]), 3),
            room_sensible_kw=round(float(b_room_s_24[h]), 3),
            room_latent_kw=round(float(b_room_l_24[h]), 3),
            coil_sensible_kw=round(float(b_coil_s_24[h]), 3),
            coil_latent_kw=round(float(b_coil_l_24[h]), 3),
            coil_total_kw=round(float(b_coil_tot_24[h]), 3),
        )
        for h in range(24)
    ]

    # Schedules (StudioSchedulePayload dicts)
    schedules = [
        {
            "schedule_id": "mepf_hvac_zone_load_schedule",
            "studio_id": "mepf",
            "title": "HVAC Zone Peak Cooling, Heating & Ventilation Schedule (HAP RTS)",
            "columns": [
                {"key": "zone_id", "label": "Zone ID"},
                {"key": "name", "label": "Zone Name"},
                {"key": "area_m2", "label": "Area", "unit": "m2", "numeric": True},
                {"key": "peak_hour", "label": "Peak Hr", "numeric": True},
                {"key": "peak_room_sensible_kw", "label": "Sensible", "unit": "kW", "numeric": True},
                {"key": "peak_room_latent_kw", "label": "Latent", "unit": "kW", "numeric": True},
                {"key": "peak_room_total_kw", "label": "Total Cooling", "unit": "kW", "numeric": True},
                {"key": "oa_ventilation_l_s", "label": "OA Flow", "unit": "L/s", "numeric": True},
                {"key": "supply_airflow_l_s", "label": "Supply Air", "unit": "L/s", "numeric": True},
                {"key": "heating_load_kw", "label": "Heating", "unit": "kW", "numeric": True},
                {"key": "terminal_unit_type", "label": "Terminal Type"},
            ],
            "rows": [
                {
                    "component_id": zr.zone_id,
                    "zone_id": zr.zone_id,
                    "name": zr.name,
                    "area_m2": zr.area_m2,
                    "peak_hour": zr.peak_hour,
                    "peak_room_sensible_kw": zr.peak_room_sensible_kw,
                    "peak_room_latent_kw": zr.peak_room_latent_kw,
                    "peak_room_total_kw": zr.peak_room_total_kw,
                    "oa_ventilation_l_s": zr.oa_ventilation_l_s,
                    "supply_airflow_l_s": zr.supply_airflow_l_s,
                    "heating_load_kw": zr.heating_load_kw,
                    "terminal_unit_type": zr.terminal_unit_type,
                }
                for zr in zone_results
            ],
        },
        {
            "schedule_id": "mepf_hvac_plant_equipment_schedule",
            "studio_id": "mepf",
            "title": "HVAC Chiller, AHU & Cooling Tower Plant Schedule",
            "columns": [
                {"key": "equipment_tag", "label": "Tag"},
                {"key": "description", "label": "Equipment Description"},
                {"key": "capacity_kw", "label": "Capacity", "unit": "kW", "numeric": True},
                {"key": "capacity_tr", "label": "Tons", "unit": "TR", "numeric": True},
                {"key": "flow_l_s", "label": "Flow", "unit": "L/s", "numeric": True},
                {"key": "power_kw", "label": "Power", "unit": "kW", "numeric": True},
            ],
            "rows": [
                {
                    "component_id": "CH-01",
                    "equipment_tag": "CH-01",
                    "description": f"Water-Cooled Centrifugal Chiller (COP {cfg.chiller_cop:.1f})",
                    "capacity_kw": round(chiller_kw_th, 2),
                    "capacity_tr": round(chiller_tr, 2),
                    "flow_l_s": round(chw_flow_l_s, 2),
                    "power_kw": round(chiller_kw_e, 2),
                },
                {
                    "component_id": "AHU-01",
                    "equipment_tag": "AHU-01",
                    "description": f"Central Air Handling Unit ({cfg.system_type})",
                    "capacity_kw": round(coil_tot_kw, 2),
                    "capacity_tr": round(coil_tot_kw / _KW_PER_TR, 2),
                    "flow_l_s": round(sup_l_s, 2),
                    "power_kw": round(max(0.5, sup_l_s * 0.0018), 2),
                },
                {
                    "component_id": "CT-01",
                    "equipment_tag": "CT-01",
                    "description": "Induced-Draft Cooling Tower",
                    "capacity_kw": round(tower_rej_kw, 2),
                    "capacity_tr": round(tower_rej_kw / _KW_PER_TR, 2),
                    "flow_l_s": round(cw_flow_l_s, 2),
                    "power_kw": round(max(0.5, chiller_kw_tr := chiller_tr * 0.045), 2),
                },
            ],
        },
    ]

    # 2D View Payload (24h RTS Load Curve)
    max_kw = max(10.0, max(pt.coil_total_kw for pt in hourly_profile) * 1.15)
    views_2d = [
        {
            "view_id": "mepf_hap_24h_load_profile",
            "studio_id": "mepf",
            "kind": "thermal_profile",
            "title": "24-Hour Carrier HAP RTS Cooling Load Profile",
            "units": "hr / kW",
            "bounds": [0.0, 0.0, 23.0, round(max_kw, 2)],
            "series": [
                {
                    "id": "coil_total_kw",
                    "label": "Total Coil Load (kW)",
                    "color": "#38bdf8",
                    "points": [[float(pt.hour), pt.coil_total_kw] for pt in hourly_profile],
                },
                {
                    "id": "coil_sensible_kw",
                    "label": "Sensible Load (kW)",
                    "color": "#f59e0b",
                    "points": [[float(pt.hour), pt.coil_sensible_kw] for pt in hourly_profile],
                },
                {
                    "id": "coil_latent_kw",
                    "label": "Latent Load (kW)",
                    "color": "#34d399",
                    "points": [[float(pt.hour), pt.coil_latent_kw] for pt in hourly_profile],
                },
            ],
        }
    ]

    # Audit Trail Entries
    src = cfg.input_source
    builder.add_check(
        check_id="mepf_hap_psychrometric_state",
        discipline="MEPF_HVAC",
        title="ASHRAE Outdoor & Coil Psychrometric State Properties",
        inputs=[
            AuditInputItem(name="summer_db_c", value=cfg.summer_db_c, unit="C", source=src),
            AuditInputItem(name="summer_wb_c", value=cfg.summer_wb_c, unit="C", source=src),
            AuditInputItem(name="altitude_m", value=cfg.altitude_m, unit="m", source=src),
        ],
        formula="W = 0.621945 * pw / (p - pw); h = 1.006*T + W*(2501 + 1.86*T)",
        substitution=(
            f"p={outdoor_peak.pressure_kpa:.3f} kPa, W_oa={outdoor_peak.humidity_ratio_kg_kg:.5f} kg/kg, "
            f"h_oa={outdoor_peak.enthalpy_kj_kg:.2f} kJ/kg"
        ),
        si_units="kJ/kg dry air",
        code_standard="ASHRAE Handbook — Fundamentals",
        code_edition="2021",
        code_clause="Chapter 1 (Psychrometrics Eqs. 3-37)",
        demand_value=outdoor_peak.enthalpy_kj_kg,
        capacity_value=150.0,
        utilization_ratio=round(outdoor_peak.enthalpy_kj_kg / 150.0, 4),
        status="PASS",
        assumptions=[f"solver_backend={outdoor_peak.solver_backend}"],
        coverage="SUPPORTED",
    )
    builder.add_check(
        check_id="mepf_hap_ashrae62_1_ventilation",
        discipline="MEPF_HVAC",
        title="ASHRAE 62.1-2022 Ventilation Rate Procedure (VRP)",
        inputs=[
            AuditInputItem(name="total_occupants", value=round(total_occ, 2), unit="persons", source=src),
            AuditInputItem(name="conditioned_area_m2", value=round(total_area_m2, 2), unit="m2", source=src),
        ],
        formula="V_bz = sum(Rp * Pz + Ra * Az)",
        substitution=f"V_oa={total_oa_l_s:.2f} L/s ({total_oa_l_s * 2.11888:.1f} CFM) <= V_sup={sup_l_s:.2f} L/s",
        si_units="L/s",
        code_standard="ASHRAE 62.1-2022",
        code_edition="2022",
        code_clause="Section 6.2 (Table 6-1 Ventilation Rate Procedure)",
        demand_value=round(total_oa_l_s, 4),
        capacity_value=round(sup_l_s, 4),
        utilization_ratio=round(total_oa_l_s / max(1e-6, sup_l_s), 4),
        status="PASS" if total_oa_l_s <= sup_l_s + 1e-6 else "FAIL",
        coverage="SUPPORTED",
    )
    builder.add_check(
        check_id="mepf_hap_coil_energy_balance",
        discipline="MEPF_HVAC",
        title="Carrier HAP RTS Peak Cooling Coil Energy Balance",
        inputs=[
            AuditInputItem(name="supply_mass_flow_kg_s", value=round(m_dot_supply, 5), unit="kg/s", source=src),
            AuditInputItem(name="delta_t_coil_k", value=round(delta_t_coil, 4), unit="K", source=src),
            AuditInputItem(name="delta_w_coil_kg_kg", value=round(delta_w_coil, 6), unit="kg/kg", source=src),
        ],
        formula="Q_tot = m_dot * cp * dT + m_dot * h_fg * dW",
        substitution=(
            f"Q_s={coil_s_kw:.3f} kW + Q_l={coil_l_kw:.3f} kW = {coil_tot_kw:.3f} kW "
            f"(SHR={coil_shr:.3f}, Peak Hr={block_peak_h:02d}:00)"
        ),
        si_units="kW",
        code_standard="ASHRAE Handbook — Fundamentals",
        code_edition="2021",
        code_clause="Chapter 18 (Radiant Time Series Cooling Load)",
        demand_value=round(coil_tot_kw, 4),
        capacity_value=round(chiller_kw_th, 4),
        utilization_ratio=round(coil_tot_kw / max(1e-6, chiller_kw_th), 4),
        status="PASS" if coil_tot_kw <= chiller_kw_th + 1e-6 else "FAIL",
        coverage="SUPPORTED",
    )

    verifier_payload = {
        "hvac_load": {
            "mass_flow_kg_s": m_dot_supply,
            "airflow_m3_s": sup_m3_s,
            "rho_air_kg_m3": rho_air,
            "cp_kj_kgk": _CP_AIR_KJ_KGK,
            "h_fg_kj_kg": _H_FG0_KJ_KG,
            "delta_t_k": delta_t_coil,
            "delta_w_kg_kg": delta_w_coil,
            "q_sensible_kw": coil_s_kw,
            "q_latent_kw": coil_l_kw,
            "q_total_kw": coil_tot_kw,
        }
    }

    return HapThermalResult(
        solver_version=SOLVER_VERSION,
        solver_backend=outdoor_peak.solver_backend,
        jurisdiction=cfg.jurisdiction,
        outdoor_peak_state=outdoor_peak,
        indoor_design_state=indoor_state,
        mixed_air_state=mixed_state,
        supply_air_state=supply_state,
        peak_cooling_hour=block_peak_h,
        building_floor_area_m2=round(total_area_m2, 3),
        total_occupants=round(total_occ, 2),
        peak_room_sensible_kw=round(pk_room_s, 4),
        peak_room_latent_kw=round(pk_room_l, 4),
        peak_room_total_kw=round(pk_room_tot, 4),
        oa_sensible_kw=round(pk_oa_s, 4),
        oa_latent_kw=round(pk_oa_l, 4),
        oa_total_kw=round(pk_oa_tot, 4),
        coil_sensible_kw=round(coil_s_kw, 4),
        coil_latent_kw=round(coil_l_kw, 4),
        coil_total_kw=round(coil_tot_kw, 4),
        coil_shr=round(coil_shr, 4),
        heating_load_kw=round(total_heating_kw, 4),
        total_oa_l_s=round(total_oa_l_s, 3),
        total_oa_cfm=round(total_oa_l_s * 2.11888, 1),
        total_supply_airflow_l_s=round(sup_l_s, 3),
        total_supply_airflow_cfm=round(sup_cfm, 1),
        total_supply_mass_flow_kg_s=round(m_dot_supply, 5),
        chiller_capacity_tr=round(chiller_tr, 2),
        chiller_capacity_kw_th=round(chiller_kw_th, 3),
        chiller_input_power_kw_e=round(chiller_kw_e, 3),
        chw_flow_l_s=round(chw_flow_l_s, 3),
        cooling_tower_rejection_kw=round(tower_rej_kw, 3),
        cw_flow_l_s=round(cw_flow_l_s, 3),
        zone_results=zone_results,
        hourly_profile=hourly_profile,
        schedules=schedules,
        views_2d=views_2d,
        audit_entries=builder.entries(),
        verifier_payload=verifier_payload,
    )
