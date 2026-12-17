"""Deterministic IS 800:2007 + IS 875-3 + IS 1893 + IS 11384 + CIDECT Steel Member & Load Engine.

All internal calculations run strictly in IEEE-754 float64 in SI [N, mm, MPa, N*mm, rad].
Every engineering check emits validated CalculationAuditEntry records.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any, Final, Literal

from pydantic import Field

from app.services.design.steel_constants import (
    GAMMA_M0,
    GAMMA_M1,
    GAMMA_MFT_TABLE,
    GAMMA_MW_SHOP,
    GAMMA_MW_SITE,
    GAMMA_V_STUD,
    STEEL_E_MPA,
    STEEL_G_MPA,
    STEEL_MU_ELASTIC,
    bolt_clearance_hole_mm,
    get_steel_grade_properties,
)
from app.services.design.steel_sections_catalog import (
    SteelSectionProfile,
    get_section,
    list_sections,
)
from app.services.governance.audit_trail import AuditTrailBuilder
from app.services.governance.models import (
    AuditInputItem,
    CalculationAuditEntry,
    CheckStatusLiteral,
    InputSourceLiteral,
    StrictModel,
)

SOLVER_VERSION: Final[str] = "struvocivil-steel-is800-v2.0.0"
OUTSTAND_MODE_DEFAULT: Final[Literal["IS800_FIG2", "CLEAR_OUTSTAND"]] = "IS800_FIG2"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _require_finite(value: float | int, name: str) -> float:
    fval = float(value)
    if not math.isfinite(fval):
        raise ValueError(f"{name} must be finite (got {value!r}).")
    return fval


def _require_positive(value: float | int, name: str) -> float:
    fval = _require_finite(value, name)
    if fval <= 0.0:
        raise ValueError(f"{name} must be > 0 (got {value!r}).")
    return fval


def _require_non_negative(value: float | int, name: str) -> float:
    fval = _require_finite(value, name)
    if fval < 0.0:
        raise ValueError(f"{name} must be >= 0 (got {value!r}).")
    return fval


def _make_entry(
    *,
    check_id: str,
    discipline: str,
    title: str,
    inputs: list[AuditInputItem],
    formula: str,
    substitution: str,
    code_standard: str,
    code_edition: str,
    code_clause: str,
    demand_value: float,
    capacity_value: float,
    utilization_ratio: float,
    status: CheckStatusLiteral,
    assumptions: list[str] | None = None,
    audit_builder: AuditTrailBuilder | None = None,
) -> CalculationAuditEntry:
    entry = CalculationAuditEntry(
        check_id=check_id,
        discipline=discipline,
        title=title,
        inputs=inputs,
        formula=formula,
        substitution=substitution,
        si_units="[N, mm, MPa, N*mm, rad]",
        code_standard=code_standard,
        code_edition=code_edition,
        code_clause=code_clause,
        demand_value=float(demand_value),
        capacity_value=float(capacity_value),
        utilization_ratio=float(utilization_ratio),
        status=status,
        assumptions=list(assumptions or []),
        coverage="SUPPORTED",
        solver_version=SOLVER_VERSION,
        timestamp_utc=_now_iso(),
    )
    if audit_builder is not None:
        audit_builder.add_entry(entry)
    return entry


# ==============================================================================
# 1. IS 875 (Part 3):2015 Wind Pressure & IS 800 Table 4/6 Combos & Deflections
# ==============================================================================
class WindPressureResult(StrictModel):
    vb_m_s: float
    vz_m_s: float
    pz_kpa: float
    pd_kpa: float
    wnet_kpa: float
    k1: float
    k2: float
    k3: float
    k4: float
    kd: float
    ka: float
    kc: float
    cpe: float
    cpi: float
    audit_entries: list[CalculationAuditEntry] = Field(default_factory=list)


def compute_wind_pressure_is875(
    *,
    vb_m_s: float,
    k1: float = 1.00,
    k2: float = 1.00,
    k3: float = 1.00,
    k4: float = 1.00,
    kd: float = 0.90,
    ka: float = 0.85,
    kc: float = 0.90,
    cpe: float = -0.90,
    cpi: float = 0.20,
    vb_source: InputSourceLiteral = "SITE_DATA",
    audit_builder: AuditTrailBuilder | None = None,
) -> WindPressureResult:
    """Compute design wind speed Vz, pressure pz, pd, and net pressure wnet per IS 875 (Part 3):2015."""
    _require_non_negative(vb_m_s, "vb_m_s")
    _require_positive(k1, "k1")
    _require_positive(k2, "k2")
    _require_positive(k3, "k3")
    _require_positive(k4, "k4")
    _require_positive(kd, "kd")
    _require_positive(ka, "ka")
    _require_positive(kc, "kc")
    _require_finite(cpe, "cpe")
    _require_finite(cpi, "cpi")
    vz = float(vb_m_s) * float(k1) * float(k2) * float(k3) * float(k4)
    pz_pa = 0.6 * (vz**2)
    pz_kpa = pz_pa / 1000.0
    comb_k = max(float(kd) * float(ka) * float(kc), 0.70)
    pd_kpa = pz_kpa * comb_k
    wnet_kpa = (float(cpe) - float(cpi)) * pd_kpa

    entry = _make_entry(
        check_id="wind_is875_part3",
        discipline="WIND",
        title="IS 875 (Part 3):2015 Design Wind Speed & Net Pressure",
        inputs=[
            AuditInputItem(name="Vb", value=float(vb_m_s), unit="m/s", source=vb_source),
            AuditInputItem(name="k1_k2_k3_k4", value=float(k1 * k2 * k3 * k4), unit="-", source="CODE_TABLE"),
            AuditInputItem(name="Kd_Ka_Kc_eff", value=comb_k, unit="-", source="CODE_TABLE"),
            AuditInputItem(name="Cpe_minus_Cpi", value=float(cpe - cpi), unit="-", source="CODE_TABLE"),
        ],
        formula="Vz = Vb*k1*k2*k3*k4; pz = 0.6*Vz^2; pd = pz*max(Kd*Ka*Kc, 0.70); wnet = (Cpe - Cpi)*pd",
        substitution=f"Vz={vz:.4f} m/s, pz={pz_kpa:.4f} kPa, pd={pd_kpa:.4f} kPa, wnet={wnet_kpa:.4f} kPa",
        code_standard="IS 875 (Part 3)",
        code_edition="2015",
        code_clause="Cl. 6.3 & Cl. 7.2",
        demand_value=abs(wnet_kpa),
        capacity_value=max(pd_kpa, 1e-6),
        utilization_ratio=abs(wnet_kpa) / max(pd_kpa, 1e-6),
        status="PASS",
        audit_builder=audit_builder,
    )
    return WindPressureResult(
        vb_m_s=float(vb_m_s),
        vz_m_s=vz,
        pz_kpa=pz_kpa,
        pd_kpa=pd_kpa,
        wnet_kpa=wnet_kpa,
        k1=float(k1),
        k2=float(k2),
        k3=float(k3),
        k4=float(k4),
        kd=float(kd),
        ka=float(ka),
        kc=float(kc),
        cpe=float(cpe),
        cpi=float(cpi),
        audit_entries=[entry],
    )


class LoadCombinationSpec(StrictModel):
    name: str
    limit_state: Literal["ULS", "SLS", "ERECTION", "ACCIDENTAL"]
    dl: float
    ll: float
    cl: float
    wl: float
    eq: float


def generate_is800_load_combinations(
    *,
    has_crane: bool = False,
    include_erection: bool = True,
    include_accidental: bool = False,
    crane_accompanying_factor: float = 1.05,
) -> list[LoadCombinationSpec]:
    """Full IS 800:2007 Table 4 ULS/SLS load combinations (never applying WL and EQ simultaneously)."""
    cl_lead = 1.50 if has_crane else 0.0
    cl_acc = crane_accompanying_factor if has_crane else 0.0
    cl_wl_acc = 0.53 if has_crane else 0.0
    combos: list[LoadCombinationSpec] = [
        LoadCombinationSpec(name="ULS-1: 1.5DL + 1.5LL + 1.05CL", limit_state="ULS", dl=1.5, ll=1.5, cl=cl_acc, wl=0.0, eq=0.0),
        LoadCombinationSpec(name="ULS-2a: 1.2DL + 1.2LL + 1.05CL + 0.6WL", limit_state="ULS", dl=1.2, ll=1.2, cl=cl_acc, wl=0.6, eq=0.0),
        LoadCombinationSpec(name="ULS-2b: 1.2DL + 1.2LL + 1.05CL - 0.6WL", limit_state="ULS", dl=1.2, ll=1.2, cl=cl_acc, wl=-0.6, eq=0.0),
        LoadCombinationSpec(name="ULS-2c: 1.2DL + 1.2LL + 1.05CL + 0.6EQ", limit_state="ULS", dl=1.2, ll=1.2, cl=cl_acc, wl=0.0, eq=0.6),
        LoadCombinationSpec(name="ULS-2d: 1.2DL + 1.2LL + 1.05CL - 0.6EQ", limit_state="ULS", dl=1.2, ll=1.2, cl=cl_acc, wl=0.0, eq=-0.6),
        LoadCombinationSpec(name="ULS-3a: 1.2DL + 1.2LL + 0.53CL + 1.2WL", limit_state="ULS", dl=1.2, ll=1.2 if not has_crane else 0.53, cl=cl_wl_acc, wl=1.2, eq=0.0),
        LoadCombinationSpec(name="ULS-3b: 1.2DL + 1.2LL + 0.53CL - 1.2WL", limit_state="ULS", dl=1.2, ll=1.2 if not has_crane else 0.53, cl=cl_wl_acc, wl=-1.2, eq=0.0),
        LoadCombinationSpec(name="ULS-3c: 1.2DL + 1.2LL + 0.53CL + 1.2EQ", limit_state="ULS", dl=1.2, ll=1.2 if not has_crane else 0.53, cl=cl_wl_acc, wl=0.0, eq=1.2),
        LoadCombinationSpec(name="ULS-4a: 1.5DL + 1.5WL", limit_state="ULS", dl=1.5, ll=0.0, cl=0.0, wl=1.5, eq=0.0),
        LoadCombinationSpec(name="ULS-4b: 0.9DL + 1.5WL (Uplift/Overturning)", limit_state="ULS", dl=0.9, ll=0.0, cl=0.0, wl=1.5, eq=0.0),
        LoadCombinationSpec(name="ULS-4c: 0.9DL - 1.5WL (Uplift/Overturning)", limit_state="ULS", dl=0.9, ll=0.0, cl=0.0, wl=-1.5, eq=0.0),
        LoadCombinationSpec(name="ULS-4d: 0.9DL + 1.5EQ (Uplift/Overturning)", limit_state="ULS", dl=0.9, ll=0.0, cl=0.0, wl=0.0, eq=1.5),
        LoadCombinationSpec(name="SLS-1: 1.0DL + 1.0LL + 1.0CL", limit_state="SLS", dl=1.0, ll=1.0, cl=1.0 if has_crane else 0.0, wl=0.0, eq=0.0),
        LoadCombinationSpec(name="SLS-2: 1.0DL + 0.8LL + 0.8CL + 0.8WL", limit_state="SLS", dl=1.0, ll=0.8, cl=0.8 if has_crane else 0.0, wl=0.8, eq=0.0),
        LoadCombinationSpec(name="SLS-3: 1.0WL (Pure Sway)", limit_state="SLS", dl=0.0, ll=0.0, cl=0.0, wl=1.0, eq=0.0),
        LoadCombinationSpec(name="SLS-4: 1.0EQ (Seismic Drift)", limit_state="SLS", dl=0.0, ll=0.0, cl=0.0, wl=0.0, eq=1.0),
    ]
    if has_crane and cl_lead > 0:
        combos.append(LoadCombinationSpec(name="ULS-1b: 1.5DL + 1.05LL + 1.5CL", limit_state="ULS", dl=1.5, ll=1.05, cl=1.5, wl=0.0, eq=0.0))
    if include_erection:
        combos.extend([
            LoadCombinationSpec(name="EREC-1: 1.2DL + 1.2ER + 1.2WL", limit_state="ERECTION", dl=1.2, ll=1.2, cl=0.0, wl=1.2, eq=0.0),
            LoadCombinationSpec(name="EREC-2: 0.9DL + 1.2ER - 1.2WL", limit_state="ERECTION", dl=0.9, ll=1.2, cl=0.0, wl=-1.2, eq=0.0),
        ])
    if include_accidental:
        combos.append(LoadCombinationSpec(name="ACC-1: 1.0DL + 0.35LL + 0.35CL", limit_state="ACCIDENTAL", dl=1.0, ll=0.35, cl=0.35 if has_crane else 0.0, wl=0.0, eq=0.0))
    return combos


TABLE6_DEFLECTION_DIVISORS: Final[dict[str, float]] = {
    "floor_beam_normal": 300.0,
    "floor_beam_brittle": 360.0,
    "purlin_elastic": 150.0,
    "purlin_brittle": 180.0,
    "cantilever_elastic": 120.0,
    "cantilever_brittle": 240.0,
    "crane_manual": 500.0,
    "crane_electric_le50t": 750.0,
    "crane_electric_gt50t": 1000.0,
    "crane_lateral": 400.0,
    "sway_portal_elastic": 150.0,
    "sway_portal_brittle": 240.0,
    "sway_multistorey": 300.0,
    "sway_crane_column": 400.0,
    "seismic_drift_is1893": 250.0,
}


class ServiceabilityResult(StrictModel):
    category: str
    span_or_height_mm: float
    actual_deflection_mm: float
    allowable_deflection_mm: float
    divisor: float
    utilization_ratio: float
    floor_frequency_hz: float | None = None
    frequency_ok: bool = True
    passed: bool
    audit_entries: list[CalculationAuditEntry] = Field(default_factory=list)


def check_serviceability_limit(
    *,
    category: str,
    span_or_height_mm: float,
    actual_deflection_mm: float,
    floor_frequency_hz: float | None = None,
    min_frequency_hz: float = 4.0,
    audit_builder: AuditTrailBuilder | None = None,
) -> ServiceabilityResult:
    """Check deflection/drift per IS 800:2007 Table 6 and IS 1893 Cl. 7.11.1."""
    if category not in TABLE6_DEFLECTION_DIVISORS:
        raise KeyError(f"Unknown Table 6 serviceability category: {category!r}")
    _require_positive(span_or_height_mm, "span_or_height_mm")
    _require_finite(actual_deflection_mm, "actual_deflection_mm")
    _require_positive(min_frequency_hz, "min_frequency_hz")
    if floor_frequency_hz is not None:
        _require_positive(floor_frequency_hz, "floor_frequency_hz")
    divisor = TABLE6_DEFLECTION_DIVISORS[category]
    allowable = float(span_or_height_mm) / divisor
    ur = abs(float(actual_deflection_mm)) / max(allowable, 1e-9)
    freq_ok = True if floor_frequency_hz is None else (float(floor_frequency_hz) >= float(min_frequency_hz))
    passed = (ur <= 1.0) and freq_ok

    entry = _make_entry(
        check_id=f"sls_{category}",
        discipline="STEEL",
        title=f"Serviceability Deflection/Drift Check ({category})",
        inputs=[
            AuditInputItem(name="L_or_H", value=float(span_or_height_mm), unit="mm", source="USER"),
            AuditInputItem(name="delta_actual", value=abs(float(actual_deflection_mm)), unit="mm", source="USER"),
            AuditInputItem(name="divisor", value=divisor, unit="-", source="CODE_TABLE"),
        ],
        formula="delta_allow = L / divisor",
        substitution=f"delta_allow = {span_or_height_mm:.1f} / {divisor:.1f} = {allowable:.3f} mm vs {abs(actual_deflection_mm):.3f} mm",
        code_standard="IS 800 / IS 1893",
        code_edition="2007 / 2016",
        code_clause="Table 6 / Cl. 7.11.1",
        demand_value=abs(float(actual_deflection_mm)),
        capacity_value=allowable,
        utilization_ratio=ur,
        status="PASS" if passed else "FAIL",
        audit_builder=audit_builder,
    )
    return ServiceabilityResult(
        category=category,
        span_or_height_mm=float(span_or_height_mm),
        actual_deflection_mm=abs(float(actual_deflection_mm)),
        allowable_deflection_mm=allowable,
        divisor=divisor,
        utilization_ratio=ur,
        floor_frequency_hz=floor_frequency_hz,
        frequency_ok=freq_ok,
        passed=passed,
        audit_entries=[entry],
    )


# ==============================================================================
# 2. Section Classification (IS 800 Table 2) & Class 4 Effective Width (Cl. 3.7.2)
# ==============================================================================
class SectionClassificationResult(StrictModel):
    designation: str
    outstand_mode: Literal["IS800_FIG2", "CLEAR_OUTSTAND"]
    fy_mpa: float
    epsilon: float
    flange_slenderness: float
    web_slenderness: float
    flange_class: int
    web_class: int
    section_class: int
    beta_b: float
    clear_outstand_slenderness: float | None = None
    clear_outstand_class: int | None = None


class EffectiveWidthResult(StrictModel):
    b_mm: float
    t_mm: float
    fcr_mpa: float
    lambda_p: float
    rho: float
    b_eff_mm: float


def compute_effective_width_winter(
    b_mm: float,
    t_mm: float,
    fy_mpa: float,
    *,
    stiffened: bool = True,
    e_mpa: float = STEEL_E_MPA,
    mu: float = STEEL_MU_ELASTIC,
) -> EffectiveWidthResult:
    """von Karman-Winter effective width (IS 800 Cl. 3.7.2 / IS 801 / AISI S100)."""
    b = _require_positive(b_mm, "b_mm")
    t = _require_positive(t_mm, "t_mm")
    fy = _require_positive(fy_mpa, "fy_mpa")
    _require_positive(e_mpa, "e_mpa")
    k = 4.0 if stiffened else 0.425
    fcr = (k * (math.pi**2) * e_mpa) / (12.0 * (1.0 - mu**2) * ((b / t) ** 2))
    lam_p = math.sqrt(fy / fcr)
    rho = 1.0 if lam_p <= 0.673 else min(1.0, (1.0 - 0.22 / lam_p) / lam_p)
    return EffectiveWidthResult(
        b_mm=b,
        t_mm=t,
        fcr_mpa=fcr,
        lambda_p=lam_p,
        rho=rho,
        b_eff_mm=rho * b,
    )


def classify_section(
    section: SteelSectionProfile,
    fy_mpa: float,
    *,
    outstand_mode: Literal["IS800_FIG2", "CLEAR_OUTSTAND"] = OUTSTAND_MODE_DEFAULT,
    is_welded: bool = False,
    weld_size_mm: float = 0.0,
    axial_comp: bool = False,
) -> SectionClassificationResult:
    """Classify section per IS 800:2007 Table 2 & Fig. 2."""
    fy = _require_positive(fy_mpa, "fy_mpa")
    _require_non_negative(weld_size_mm, "weld_size_mm")
    eps = math.sqrt(250.0 / fy)
    clear_slend: float | None = None
    clear_cls: int | None = None

    if section.family == "CHS":
        d_t = section.depth_mm / section.tf_mm
        if d_t <= 44.0 * (eps**2):
            cls = 1
        elif d_t <= 62.0 * (eps**2):
            cls = 2
        elif d_t <= 88.0 * (eps**2):
            cls = 3
        else:
            cls = 4
        return SectionClassificationResult(
            designation=section.designation,
            outstand_mode=outstand_mode,
            fy_mpa=fy,
            epsilon=eps,
            flange_slenderness=d_t,
            web_slenderness=d_t,
            flange_class=cls,
            web_class=cls,
            section_class=cls,
            beta_b=1.0 if cls <= 2 else (section.zez_mm3 / section.zpz_mm3),
        )

    if section.family in ("SHS", "RHS"):
        b_int = max(1.0, section.width_mm - 2.0 * section.tf_mm)
        d_int = max(1.0, section.depth_mm - 2.0 * section.tf_mm)
        f_ratio = b_int / section.tf_mm
        w_ratio = d_int / section.tw_mm
        f_cls = 1 if f_ratio <= 29.3 * eps else (2 if f_ratio <= 33.5 * eps else (3 if f_ratio <= 42.0 * eps else 4))
        web_lim = [42.0 * eps, 42.0 * eps, 42.0 * eps] if axial_comp else [84.0 * eps, 105.0 * eps, 126.0 * eps]
        w_cls = 1 if w_ratio <= web_lim[0] else (2 if w_ratio <= web_lim[1] else (3 if w_ratio <= web_lim[2] else 4))
        overall = max(f_cls, w_cls)
        return SectionClassificationResult(
            designation=section.designation,
            outstand_mode=outstand_mode,
            fy_mpa=fy,
            epsilon=eps,
            flange_slenderness=f_ratio,
            web_slenderness=w_ratio,
            flange_class=f_cls,
            web_class=w_cls,
            section_class=overall,
            beta_b=1.0 if overall <= 2 else (section.zez_mm3 / section.zpz_mm3),
        )

    if section.family in ("ISA", "Z_PURLIN", "C_GIRT"):
        b_ratio = (section.width_mm / section.tf_mm) if section.family == "ISA" else (max(1.0, section.width_mm - 2.0 * section.tf_mm) / section.tf_mm)
        w_ratio = (section.depth_mm / section.tw_mm) if section.family == "ISA" else (max(1.0, section.depth_mm - 2.0 * section.tf_mm) / section.tw_mm)
        lim = (9.4 * eps, 10.5 * eps, 15.7 * eps) if section.family == "ISA" else (29.3 * eps, 33.5 * eps, 42.0 * eps)
        f_cls = 1 if b_ratio <= lim[0] else (2 if b_ratio <= lim[1] else (3 if b_ratio <= lim[2] else 4))
        w_cls = 1 if w_ratio <= 42.0 * eps else 4
        overall = max(f_cls, w_cls)
        return SectionClassificationResult(
            designation=section.designation,
            outstand_mode=outstand_mode,
            fy_mpa=fy,
            epsilon=eps,
            flange_slenderness=b_ratio,
            web_slenderness=w_ratio,
            flange_class=f_cls,
            web_class=w_cls,
            section_class=overall,
            beta_b=1.0 if overall <= 2 else (section.zez_mm3 / section.zpz_mm3),
        )

    # I-sections and channels
    welded = is_welded or (section.family == "WELDED_I")
    if welded:
        b_out = 0.5 * (section.width_mm - section.tw_mm) - float(weld_size_mm)
        lim = (8.4 * eps, 9.4 * eps, 13.6 * eps)
        d_clear = section.depth_mm - 2.0 * section.tf_mm
    else:
        b_fig2 = 0.5 * section.width_mm if section.family != "ISMC" else section.width_mm
        b_clear = 0.5 * (section.width_mm - section.tw_mm - 2.0 * section.root_radius_mm)
        b_out = b_fig2 if outstand_mode == "IS800_FIG2" else b_clear
        lim = (9.4 * eps, 10.5 * eps, 15.7 * eps)
        d_clear = section.depth_mm - 2.0 * (section.tf_mm + section.root_radius_mm)
        clear_slend = b_clear / section.tf_mm
        clear_cls = 1 if clear_slend <= lim[0] else (2 if clear_slend <= lim[1] else (3 if clear_slend <= lim[2] else 4))

    f_ratio = b_out / section.tf_mm
    w_ratio = d_clear / section.tw_mm
    f_cls = 1 if f_ratio <= lim[0] else (2 if f_ratio <= lim[1] else (3 if f_ratio <= lim[2] else 4))
    if axial_comp:
        w_cls = 1 if w_ratio <= 42.0 * eps else 4
    else:
        w_cls = 1 if w_ratio <= 84.0 * eps else (2 if w_ratio <= 105.0 * eps else (3 if w_ratio <= 126.0 * eps else 4))
    overall = max(f_cls, w_cls)
    beta_b = 1.0 if overall <= 2 else (section.zez_mm3 / section.zpz_mm3)

    return SectionClassificationResult(
        designation=section.designation,
        outstand_mode=outstand_mode,
        fy_mpa=fy,
        epsilon=eps,
        flange_slenderness=f_ratio,
        web_slenderness=w_ratio,
        flange_class=f_cls,
        web_class=w_cls,
        section_class=overall,
        beta_b=beta_b,
        clear_outstand_slenderness=clear_slend,
        clear_outstand_class=clear_cls,
    )


# ==============================================================================
# 3. Tension Members (IS 800 Section 6, Table 3)
# ==============================================================================
class TensionCheckResult(StrictModel):
    tu_kn: float
    tdg_kn: float
    tdn_kn: float
    tdb1_kn: float
    tdb2_kn: float
    tdb_kn: float
    td_kn: float
    shear_lag_beta: float | None = None
    slenderness_ratio: float | None = None
    slenderness_limit: float
    slenderness_ok: bool
    utilization_ratio: float
    passed: bool
    audit_entries: list[CalculationAuditEntry] = Field(default_factory=list)


def check_tension_member(
    *,
    tu_kn: float,
    ag_mm2: float,
    fy_mpa: float,
    fu_mpa: float,
    an_mm2: float | None = None,
    bolt_dia_mm: float = 20.0,
    n_holes: int = 0,
    thickness_mm: float = 10.0,
    stagger_pitches_mm: list[float] | None = None,
    stagger_gauges_mm: list[float] | None = None,
    # Single-angle shear lag (Cl. 6.3.3)
    is_single_angle: bool = False,
    anc_mm2: float | None = None,
    ago_mm2: float | None = None,
    outstanding_w_mm: float = 0.0,
    bs_mm: float = 0.0,
    lc_mm: float = 0.0,
    # Block shear (Cl. 6.4)
    avg_mm2: float | None = None,
    avn_mm2: float | None = None,
    atg_mm2: float | None = None,
    atn_mm2: float | None = None,
    # Slenderness (Table 3)
    length_mm: float | None = None,
    r_min_mm: float | None = None,
    slenderness_limit: float = 400.0,
    audit_builder: AuditTrailBuilder | None = None,
) -> TensionCheckResult:
    """Design tensile strength Td = min(Tdg, Tdn, Tdb) per IS 800 Section 6."""
    _require_finite(tu_kn, "tu_kn")
    _require_positive(ag_mm2, "ag_mm2")
    _require_positive(fy_mpa, "fy_mpa")
    _require_positive(fu_mpa, "fu_mpa")
    _require_positive(bolt_dia_mm, "bolt_dia_mm")
    _require_positive(thickness_mm, "thickness_mm")
    _require_positive(slenderness_limit, "slenderness_limit")
    if length_mm is not None:
        _require_positive(length_mm, "length_mm")
    if r_min_mm is not None:
        _require_positive(r_min_mm, "r_min_mm")
    tdg_kn = (float(ag_mm2) * float(fy_mpa) / GAMMA_M0) / 1000.0

    # Net area with Cochrane staggered pitch rule ps^2/(4g)
    if an_mm2 is not None:
        eff_an = float(an_mm2)
    else:
        d0 = bolt_clearance_hole_mm(bolt_dia_mm)
        stagger_add = 0.0
        if stagger_pitches_mm and stagger_gauges_mm:
            for p_s, g_i in zip(stagger_pitches_mm, stagger_gauges_mm):
                if g_i > 0:
                    stagger_add += (float(p_s) ** 2) / (4.0 * float(g_i))
        eff_an = max(0.0, float(ag_mm2) - (float(n_holes) * d0 - stagger_add) * float(thickness_mm))

    beta: float | None = None
    if is_single_angle and anc_mm2 is not None and ago_mm2 is not None and lc_mm > 0.0:
        raw_beta = 1.4 - 0.076 * (outstanding_w_mm / max(thickness_mm, 1e-6)) * (fy_mpa / fu_mpa) * (bs_mm / lc_mm)
        beta_max = (fu_mpa * GAMMA_M0) / (fy_mpa * GAMMA_M1)
        beta = max(0.7, min(beta_max, raw_beta))
        tdn_kn = ((0.9 * float(anc_mm2) * float(fu_mpa) / GAMMA_M1) + (beta * float(ago_mm2) * float(fy_mpa) / GAMMA_M0)) / 1000.0
    else:
        tdn_kn = (0.9 * eff_an * float(fu_mpa) / GAMMA_M1) / 1000.0

    if None not in (avg_mm2, avn_mm2, atg_mm2, atn_mm2):
        tdb1_kn = ((float(avg_mm2) * fy_mpa) / (math.sqrt(3.0) * GAMMA_M0) + (0.9 * float(atn_mm2) * fu_mpa) / GAMMA_M1) / 1000.0
        tdb2_kn = ((0.9 * float(avn_mm2) * fu_mpa) / (math.sqrt(3.0) * GAMMA_M1) + (float(atg_mm2) * fy_mpa) / GAMMA_M0) / 1000.0
        tdb_kn = min(tdb1_kn, tdb2_kn)
    else:
        tdb1_kn = tdn_kn
        tdb2_kn = tdn_kn
        tdb_kn = tdn_kn

    td_kn = min(tdg_kn, tdn_kn, tdb_kn)
    slend = (float(length_mm) / float(r_min_mm)) if (length_mm is not None and r_min_mm is not None and r_min_mm > 0.0) else None
    slend_ok = True if slend is None else (slend <= float(slenderness_limit))
    ur = float(tu_kn) / max(td_kn, 1e-9)
    passed = (ur <= 1.0) and slend_ok

    entry = _make_entry(
        check_id="steel_tension_is800",
        discipline="STEEL",
        title="IS 800 Sec. 6 Tension Capacity (Tdg / Tdn / Tdb)",
        inputs=[
            AuditInputItem(name="Tu", value=float(tu_kn), unit="kN", source="USER"),
            AuditInputItem(name="Ag", value=float(ag_mm2), unit="mm^2", source="CODE_TABLE"),
            AuditInputItem(name="fy", value=float(fy_mpa), unit="MPa", source="CODE_TABLE"),
            AuditInputItem(name="fu", value=float(fu_mpa), unit="MPa", source="CODE_TABLE"),
        ],
        formula="Td = min(Ag*fy/gamma_m0, 0.9*An*fu/gamma_m1, Tdb)",
        substitution=f"Tdg={tdg_kn:.2f} kN, Tdn={tdn_kn:.2f} kN, Tdb={tdb_kn:.2f} kN -> Td={td_kn:.2f} kN",
        code_standard="IS 800",
        code_edition="2007",
        code_clause="Cl. 6.2 - 6.4",
        demand_value=float(tu_kn),
        capacity_value=td_kn,
        utilization_ratio=ur,
        status="PASS" if passed else "FAIL",
        audit_builder=audit_builder,
    )
    return TensionCheckResult(
        tu_kn=float(tu_kn),
        tdg_kn=tdg_kn,
        tdn_kn=tdn_kn,
        tdb1_kn=tdb1_kn,
        tdb2_kn=tdb2_kn,
        tdb_kn=tdb_kn,
        td_kn=td_kn,
        shear_lag_beta=beta,
        slenderness_ratio=slend,
        slenderness_limit=float(slenderness_limit),
        slenderness_ok=slend_ok,
        utilization_ratio=ur,
        passed=passed,
        audit_entries=[entry],
    )


# ==============================================================================
# 4. Compression Members (IS 800 Section 7 — Perry-Robertson, Angles & Built-Up)
# ==============================================================================
BUCKLING_ALPHA_MAP: Final[dict[str, float]] = {
    "a": 0.21,
    "b": 0.34,
    "c": 0.49,
    "d": 0.76,
}

# IS 800 Table 12 single-angle strut coefficients (k1, k2, k3)
SINGLE_ANGLE_TABLE12: Final[dict[tuple[int, str], tuple[float, float, float]]] = {
    (1, "fixed"): (0.75, 0.35, 20.0),
    (1, "hinged"): (1.25, 0.50, 60.0),
    (2, "fixed"): (0.20, 0.35, 20.0),
    (2, "hinged"): (0.70, 0.60, 5.0),
}


def get_buckling_class_and_alpha(
    section: SteelSectionProfile,
    axis: Literal["y", "z"],
    *,
    is_welded: bool = False,
) -> tuple[str, float]:
    """Return IS 800:2007 Table 7 & Table 10 buckling class ('a'..'d') and imperfection alpha."""
    if section.family == "CHS" or section.family in ("SHS", "RHS"):
        cls = "a" if section.catalog_edition in ("IS1161_2014", "IS4923_1997") else "b"
        return cls, BUCKLING_ALPHA_MAP[cls]
    if section.family in ("ISMC", "ISA", "Z_PURLIN", "C_GIRT"):
        return "c", BUCKLING_ALPHA_MAP["c"]

    welded = is_welded or section.family == "WELDED_I"
    tf = section.tf_mm
    h_b = section.depth_mm / max(section.width_mm, 1e-6)
    if welded:
        if tf <= 40.0:
            cls = "b" if axis == "z" else "c"
        else:
            cls = "c" if axis == "z" else "d"
    else:
        if h_b > 1.2:
            if tf <= 40.0:
                cls = "a" if axis == "z" else "b"
            elif tf <= 100.0:
                cls = "b" if axis == "z" else "c"
            else:
                cls = "d"
        else:
            if tf <= 100.0:
                cls = "b" if axis == "z" else "c"
            else:
                cls = "d"
    return cls, BUCKLING_ALPHA_MAP[cls]


def perry_robertson_fcd(
    kl_r: float,
    fy_mpa: float,
    alpha: float,
    *,
    gamma_m0: float = GAMMA_M0,
    e_mpa: float = STEEL_E_MPA,
) -> tuple[float, float, float, float, float]:
    """Return (fcc_mpa, lambda, phi, chi, fcd_mpa) via IS 800 Cl. 7.1.2.1."""
    slend = _require_positive(kl_r, "kl_r")
    _require_positive(fy_mpa, "fy_mpa")
    _require_non_negative(alpha, "alpha")
    _require_positive(gamma_m0, "gamma_m0")
    _require_positive(e_mpa, "e_mpa")
    fcc = ((math.pi**2) * float(e_mpa)) / (slend**2)
    lam = math.sqrt(float(fy_mpa) / fcc)
    phi = 0.5 * (1.0 + float(alpha) * (lam - 0.2) + (lam**2))
    radicand = max(0.0, (phi**2) - (lam**2))
    chi = min(1.0, 1.0 / (phi + math.sqrt(radicand)))
    fcd = chi * (float(fy_mpa) / float(gamma_m0))
    return fcc, lam, phi, chi, fcd


class CompressionCheckResult(StrictModel):
    designation: str
    pu_kn: float
    ae_mm2: float
    buckling_class_z: str
    buckling_class_y: str
    kl_r_z: float
    kl_r_y: float
    lambda_z: float
    lambda_y: float
    fcd_z_mpa: float
    fcd_y_mpa: float
    pd_z_kn: float
    pd_y_kn: float
    pd_kn: float
    slenderness_limit: float
    slenderness_ok: bool
    utilization_ratio: float
    passed: bool
    audit_entries: list[CalculationAuditEntry] = Field(default_factory=list)


def check_compression_member(
    *,
    section: SteelSectionProfile,
    pu_kn: float,
    ly_mm: float,
    lz_mm: float,
    ky: float = 1.0,
    kz: float = 1.0,
    grade: str = "E250BR",
    is_welded: bool = False,
    effective_area_mm2: float | None = None,
    slenderness_limit: float = 180.0,
    audit_builder: AuditTrailBuilder | None = None,
) -> CompressionCheckResult:
    """IS 800 Sec. 7 Perry-Robertson compression capacity about major z-z and minor y-y axes."""
    _require_finite(pu_kn, "pu_kn")
    _require_positive(ly_mm, "ly_mm")
    _require_positive(lz_mm, "lz_mm")
    _require_positive(ky, "ky")
    _require_positive(kz, "kz")
    _require_positive(slenderness_limit, "slenderness_limit")
    if effective_area_mm2 is not None:
        _require_positive(effective_area_mm2, "effective_area_mm2")
    mat = get_steel_grade_properties(grade, section.tf_mm)
    fy = mat.fy_mpa
    ae = float(effective_area_mm2) if effective_area_mm2 is not None else section.area_mm2

    cls_z, alpha_z = get_buckling_class_and_alpha(section, "z", is_welded=is_welded)
    cls_y, alpha_y = get_buckling_class_and_alpha(section, "y", is_welded=is_welded)

    kl_r_z = (float(kz) * float(lz_mm)) / section.rzz_mm
    kl_r_y = (float(ky) * float(ly_mm)) / section.ryy_mm

    _, lam_z, _, _, fcd_z = perry_robertson_fcd(kl_r_z, fy, alpha_z, e_mpa=mat.e_mpa)
    _, lam_y, _, _, fcd_y = perry_robertson_fcd(kl_r_y, fy, alpha_y, e_mpa=mat.e_mpa)

    pd_z = ae * fcd_z / 1000.0
    pd_y = ae * fcd_y / 1000.0
    pd = min(pd_z, pd_y)

    max_slend = max(kl_r_z, kl_r_y)
    slend_ok = max_slend <= float(slenderness_limit)
    ur = float(pu_kn) / max(pd, 1e-9)
    passed = (ur <= 1.0) and slend_ok

    entry = _make_entry(
        check_id=f"steel_compression_{section.designation.replace(' ', '_')}",
        discipline="STEEL",
        title=f"IS 800 Sec. 7 Perry-Robertson Compression ({section.designation})",
        inputs=[
            AuditInputItem(name="Pu", value=float(pu_kn), unit="kN", source="USER"),
            AuditInputItem(name="KL_r_y", value=kl_r_y, unit="-", source="USER"),
            AuditInputItem(name="KL_r_z", value=kl_r_z, unit="-", source="USER"),
            AuditInputItem(name="fy", value=fy, unit="MPa", source="CODE_TABLE"),
        ],
        formula="fcc = pi^2*E/(KL/r)^2; lambda = sqrt(fy/fcc); Pd = Ae * chi * fy / gamma_m0",
        substitution=f"Pdy={pd_y:.2f} kN (class {cls_y}), Pdz={pd_z:.2f} kN (class {cls_z}), Pd={pd:.2f} kN",
        code_standard="IS 800",
        code_edition="2007",
        code_clause="Cl. 7.1.2.1 & Table 10",
        demand_value=float(pu_kn),
        capacity_value=pd,
        utilization_ratio=ur,
        status="PASS" if passed else "FAIL",
        audit_builder=audit_builder,
    )
    return CompressionCheckResult(
        designation=section.designation,
        pu_kn=float(pu_kn),
        ae_mm2=ae,
        buckling_class_z=cls_z,
        buckling_class_y=cls_y,
        kl_r_z=kl_r_z,
        kl_r_y=kl_r_y,
        lambda_z=lam_z,
        lambda_y=lam_y,
        fcd_z_mpa=fcd_z,
        fcd_y_mpa=fcd_y,
        pd_z_kn=pd_z,
        pd_y_kn=pd_y,
        pd_kn=pd,
        slenderness_limit=float(slenderness_limit),
        slenderness_ok=slend_ok,
        utilization_ratio=ur,
        passed=passed,
        audit_entries=[entry],
    )


def check_single_angle_strut(
    *,
    section: SteelSectionProfile,
    pu_kn: float,
    length_mm: float,
    bolts_count: int = 2,
    gusset_restraint: Literal["fixed", "hinged"] = "fixed",
    grade: str = "E250BR",
    audit_builder: AuditTrailBuilder | None = None,
) -> CompressionCheckResult:
    """Single-angle compression strut loaded through one leg per IS 800 Cl. 7.5.1.2."""
    _require_finite(pu_kn, "pu_kn")
    _require_positive(length_mm, "length_mm")
    mat = get_steel_grade_properties(grade, section.tf_mm)
    fy = mat.fy_mpa
    eps = mat.epsilon
    rvv = section.rvv_mm if section.rvv_mm > 0 else section.ryy_mm
    b1, b2, t = section.depth_mm, section.width_mm, section.tf_mm
    denom = eps * math.sqrt((math.pi**2) * mat.e_mpa / 250.0)
    lam_vv = (float(length_mm) / rvv) / denom
    lam_phi = ((b1 + b2) / (2.0 * t)) / denom
    key = (1 if bolts_count <= 1 else 2, gusset_restraint)
    k1, k2, k3 = SINGLE_ANGLE_TABLE12[key]
    lam_e = math.sqrt(k1 + k2 * (lam_vv**2) + k3 * (lam_phi**2))
    alpha = 0.49
    phi = 0.5 * (1.0 + alpha * (lam_e - 0.2) + (lam_e**2))
    chi = min(1.0, 1.0 / (phi + math.sqrt(max(0.0, phi**2 - lam_e**2))))
    fcd = chi * fy / GAMMA_M0
    pd = section.area_mm2 * fcd / 1000.0
    slend = float(length_mm) / rvv
    ur = float(pu_kn) / max(pd, 1e-9)
    passed = (ur <= 1.0) and (slend <= 180.0)

    entry = _make_entry(
        check_id=f"steel_single_angle_{section.designation.replace(' ', '_')}",
        discipline="STEEL",
        title=f"IS 800 Cl. 7.5.1.2 Single-Angle Strut ({section.designation})",
        inputs=[
            AuditInputItem(name="Pu", value=float(pu_kn), unit="kN", source="USER"),
            AuditInputItem(name="L", value=float(length_mm), unit="mm", source="USER"),
            AuditInputItem(name="lambda_e", value=lam_e, unit="-", source="CODE_TABLE"),
        ],
        formula="lambda_e = sqrt(k1 + k2*lambda_vv^2 + k3*lambda_phi^2); Pd = A * chi_c * fy / gamma_m0",
        substitution=f"lambda_e={lam_e:.4f}, fcd={fcd:.2f} MPa, Pd={pd:.2f} kN",
        code_standard="IS 800",
        code_edition="2007",
        code_clause="Cl. 7.5.1.2 & Table 12",
        demand_value=float(pu_kn),
        capacity_value=pd,
        utilization_ratio=ur,
        status="PASS" if passed else "FAIL",
        audit_builder=audit_builder,
    )
    return CompressionCheckResult(
        designation=section.designation,
        pu_kn=float(pu_kn),
        ae_mm2=section.area_mm2,
        buckling_class_z="c",
        buckling_class_y="c",
        kl_r_z=slend,
        kl_r_y=slend,
        lambda_z=lam_e,
        lambda_y=lam_e,
        fcd_z_mpa=fcd,
        fcd_y_mpa=fcd,
        pd_z_kn=pd,
        pd_y_kn=pd,
        pd_kn=pd,
        slenderness_limit=180.0,
        slenderness_ok=(slend <= 180.0),
        utilization_ratio=ur,
        passed=passed,
        audit_entries=[entry],
    )


class BuiltUpColumnResult(StrictModel):
    system_type: Literal["laced", "battened"]
    kl_r_0: float
    kl_r_eff: float
    pd_kn: float
    vt_kn: float
    vb_kn: float
    mb_knm: float
    m_chord_knm: float
    c_over_rmin: float
    chord_slenderness_ok: bool
    lacing_angle_ok: bool
    passed: bool
    audit_entries: list[CalculationAuditEntry] = Field(default_factory=list)


def check_built_up_column(
    *,
    system_type: Literal["laced", "battened"],
    pu_kn: float,
    v_ext_kn: float = 0.0,
    kl_r_0: float,
    total_area_mm2: float,
    fy_mpa: float,
    panel_spacing_c_mm: float,
    chord_centroid_spacing_s_mm: float,
    chord_r_min_mm: float,
    n_planes: int = 2,
    lacing_angle_deg: float = 45.0,
    lacing_slenderness: float = 100.0,
    audit_builder: AuditTrailBuilder | None = None,
) -> BuiltUpColumnResult:
    """Laced & Battened built-up column checks per IS 800 Cl. 7.6 & 7.7."""
    _require_finite(pu_kn, "pu_kn")
    _require_finite(v_ext_kn, "v_ext_kn")
    _require_positive(kl_r_0, "kl_r_0")
    _require_positive(total_area_mm2, "total_area_mm2")
    _require_positive(fy_mpa, "fy_mpa")
    _require_positive(panel_spacing_c_mm, "panel_spacing_c_mm")
    _require_positive(chord_centroid_spacing_s_mm, "chord_centroid_spacing_s_mm")
    _require_positive(chord_r_min_mm, "chord_r_min_mm")
    if int(n_planes) < 1:
        raise ValueError("n_planes must be >= 1.")
    factor = 1.05 if system_type == "laced" else 1.10
    kl_r_eff = factor * float(kl_r_0)
    _, _, _, _, fcd = perry_robertson_fcd(kl_r_eff, float(fy_mpa), 0.49)
    pd_kn = float(total_area_mm2) * fcd / 1000.0
    vt_kn = 0.025 * float(pu_kn) + abs(float(v_ext_kn))
    c = float(panel_spacing_c_mm)
    s = max(1.0, float(chord_centroid_spacing_s_mm))
    vb_kn = (vt_kn * c) / (float(n_planes) * s) if system_type == "battened" else (vt_kn / (float(n_planes) * math.sin(math.radians(lacing_angle_deg))))
    mb_knm = (vt_kn * c) / (2.0 * float(n_planes) * 1000.0) if system_type == "battened" else 0.0
    m_chord_knm = (vt_kn * c) / (4.0 * 1000.0)
    c_rmin = c / max(float(chord_r_min_mm), 1e-6)
    chord_ok = (c_rmin <= 50.0) and (c_rmin <= 0.7 * float(kl_r_0))
    lacing_ok = True if system_type == "battened" else (40.0 <= lacing_angle_deg <= 70.0 and lacing_slenderness <= 145.0)
    ur = float(pu_kn) / max(pd_kn, 1e-9)
    passed = (ur <= 1.0) and chord_ok and lacing_ok

    entry = _make_entry(
        check_id=f"steel_builtup_{system_type}",
        discipline="STEEL",
        title=f"IS 800 Cl. {'7.6' if system_type == 'laced' else '7.7'} Built-Up {system_type.title()} Column",
        inputs=[
            AuditInputItem(name="Pu", value=float(pu_kn), unit="kN", source="USER"),
            AuditInputItem(name="KL_r_eff", value=kl_r_eff, unit="-", source="CODE_TABLE"),
            AuditInputItem(name="Vt", value=vt_kn, unit="kN", source="CODE_TABLE"),
        ],
        formula="(KL/r)e = (1.05|1.10)*(KL/r)0; Vt = 0.025*Pu + Vext; Vb = Vt*C/(n*S); Mb = Vt*C/(2*n)",
        substitution=f"Pd={pd_kn:.2f} kN, Vt={vt_kn:.2f} kN, Vb={vb_kn:.2f} kN, Mb={mb_knm:.3f} kNm",
        code_standard="IS 800",
        code_edition="2007",
        code_clause="Cl. 7.6 / 7.7",
        demand_value=float(pu_kn),
        capacity_value=pd_kn,
        utilization_ratio=ur,
        status="PASS" if passed else "FAIL",
        audit_builder=audit_builder,
    )
    return BuiltUpColumnResult(
        system_type=system_type,
        kl_r_0=float(kl_r_0),
        kl_r_eff=kl_r_eff,
        pd_kn=pd_kn,
        vt_kn=vt_kn,
        vb_kn=vb_kn,
        mb_knm=mb_knm,
        m_chord_knm=m_chord_knm,
        c_over_rmin=c_rmin,
        chord_slenderness_ok=chord_ok,
        lacing_angle_ok=lacing_ok,
        passed=passed,
        audit_entries=[entry],
    )


# ==============================================================================
# 5. Flexure, Shear, LTB & Welded Plate Girders (IS 800 Sec. 8 & 17.2)
# ==============================================================================
def compute_c1_moment_gradient(
    psi: float = 1.0,
    load_type: Literal["uniform", "central_point", "end_moments"] = "end_moments",
) -> float:
    """IS 800 Annex E / Eurocode 3 moment-gradient LTB factor C1."""
    if load_type == "uniform":
        return 1.132
    if load_type == "central_point":
        return 1.35
    p = max(-1.0, min(1.0, float(psi)))
    return min(2.30, 1.75 - 1.05 * p + 0.30 * (p**2))


class FlexureCheckResult(StrictModel):
    designation: str
    section_class: int
    beta_b: float
    mu_knm: float
    vu_kn: float
    vd_kn: float
    low_shear: bool
    md_knm: float
    mdv_knm: float
    laterally_supported: bool
    c1: float
    llt_mm: float
    mcr_knm: float
    lambda_lt: float
    phi_lt: float
    chi_lt: float
    fbd_mpa: float
    md_ltb_knm: float
    governing_md_knm: float
    ur_flex: float
    ur_shear: float
    passed: bool
    audit_entries: list[CalculationAuditEntry] = Field(default_factory=list)


def check_beam_flexure_shear(
    *,
    section: SteelSectionProfile,
    mu_knm: float,
    vu_kn: float,
    grade: str = "E250BR",
    laterally_supported: bool = True,
    llt_mm: float = 6000.0,
    c1: float = 1.0,
    is_cantilever: bool = False,
    is_welded: bool = False,
    outstand_mode: Literal["IS800_FIG2", "CLEAR_OUTSTAND"] = OUTSTAND_MODE_DEFAULT,
    axis: Literal["z", "y"] = "z",
    audit_builder: AuditTrailBuilder | None = None,
) -> FlexureCheckResult:
    """Check bending, web shear, high-shear interaction, and LTB per IS 800 Section 8."""
    _require_finite(mu_knm, "mu_knm")
    _require_finite(vu_kn, "vu_kn")
    _require_non_negative(llt_mm, "llt_mm")
    _require_positive(c1, "c1")
    mat = get_steel_grade_properties(grade, section.tf_mm)
    fy = mat.fy_mpa
    cls_res = classify_section(section, fy, outstand_mode=outstand_mode, is_welded=is_welded)

    welded = is_welded or (section.family == "WELDED_I")
    d_web = section.depth_mm - 2.0 * section.tf_mm if welded else section.depth_mm
    av_mm2 = d_web * section.tw_mm
    vd_kn = (av_mm2 * fy) / (math.sqrt(3.0) * GAMMA_M0 * 1000.0)
    low_shear = abs(float(vu_kn)) <= 0.6 * vd_kn

    ze = section.zez_mm3 if axis == "z" else section.zey_mm3
    zp = section.zpz_mm3 if axis == "z" else section.zpy_mm3
    beta_b = 1.0 if cls_res.section_class <= 2 else (ze / zp)

    cap_mult = 1.5 if is_cantilever else 1.2
    md_cap_knm = (cap_mult * ze * fy) / (GAMMA_M0 * 1e6)
    md_knm = min((beta_b * zp * fy) / (GAMMA_M0 * 1e6), md_cap_knm)

    if low_shear or cls_res.section_class >= 3:
        mdv_knm = md_knm
    else:
        beta_v = ((2.0 * abs(float(vu_kn)) / max(vd_kn, 1e-9)) - 1.0) ** 2
        aw_z = 0.25 * section.tw_mm * ((section.depth_mm - 2.0 * section.tf_mm) ** 2)
        mfd_knm = (max(0.0, zp - aw_z) * fy) / (GAMMA_M0 * 1e6)
        mdv_knm = min(md_knm - beta_v * max(0.0, md_knm - mfd_knm), md_cap_knm)

    # Elastic critical LTB moment Mcr
    if laterally_supported or axis == "y" or float(llt_mm) == 0.0:
        mcr_knm = 1e12
        lam_lt = 0.0
        phi_lt = 0.5
        chi_lt = 1.0
        fbd_mpa = fy / GAMMA_M0
        md_ltb_knm = mdv_knm
    else:
        L = max(1.0, float(llt_mm))
        term1 = ((math.pi**2) * mat.e_mpa * section.iyy_mm4) / (L**2)
        term2 = (mat.g_mpa * section.it_mm4) + (((math.pi**2) * mat.e_mpa * section.iw_mm6) / (L**2))
        mcr_nmm = float(c1) * math.sqrt(max(0.0, term1 * term2))
        mcr_knm = mcr_nmm / 1e6
        lam_lt = math.sqrt((beta_b * zp * fy) / max(mcr_nmm, 1e-9))
        if lam_lt <= 0.4:
            phi_lt = 0.5
            chi_lt = 1.0
            fbd_mpa = fy / GAMMA_M0
            md_ltb_knm = mdv_knm
        else:
            alpha_lt = 0.49 if welded else 0.21
            phi_lt = 0.5 * (1.0 + alpha_lt * (lam_lt - 0.2) + (lam_lt**2))
            chi_lt = min(1.0, 1.0 / (phi_lt + math.sqrt(max(0.0, phi_lt**2 - lam_lt**2))))
            fbd_mpa = chi_lt * (fy / GAMMA_M0)
            md_ltb_knm = min((beta_b * zp * fbd_mpa) / 1e6, mdv_knm)

    gov_md = min(mdv_knm, md_ltb_knm)
    ur_flex = abs(float(mu_knm)) / max(gov_md, 1e-9)
    ur_shear = abs(float(vu_kn)) / max(vd_kn, 1e-9)
    passed = (ur_flex <= 1.0) and (ur_shear <= 1.0)

    entries = [
        _make_entry(
            check_id=f"steel_flexure_{section.designation.replace(' ', '_')}",
            discipline="STEEL",
            title=f"IS 800 Sec. 8 Flexure & LTB ({section.designation})",
            inputs=[
                AuditInputItem(name="Mu", value=abs(float(mu_knm)), unit="kNm", source="USER"),
                AuditInputItem(name="Vu", value=abs(float(vu_kn)), unit="kN", source="USER"),
                AuditInputItem(name="LLT", value=float(llt_mm), unit="mm", source="USER"),
                AuditInputItem(name="C1", value=float(c1), unit="-", source="CODE_TABLE"),
            ],
            formula="Md = beta_b*Zp*fy/gamma_m0; Mcr = C1*sqrt((pi^2*E*Iy/LLT^2)*(G*It + pi^2*E*Iw/LLT^2))",
            substitution=f"Vd={vd_kn:.2f} kN, Md={md_knm:.2f} kNm, Mcr={mcr_knm:.2f} kNm, Md_LTB={md_ltb_knm:.2f} kNm",
            code_standard="IS 800",
            code_edition="2007",
            code_clause="Cl. 8.2.1, 8.2.2, 8.4",
            demand_value=abs(float(mu_knm)),
            capacity_value=gov_md,
            utilization_ratio=max(ur_flex, ur_shear),
            status="PASS" if passed else "FAIL",
            audit_builder=audit_builder,
        )
    ]

    return FlexureCheckResult(
        designation=section.designation,
        section_class=cls_res.section_class,
        beta_b=beta_b,
        mu_knm=abs(float(mu_knm)),
        vu_kn=abs(float(vu_kn)),
        vd_kn=vd_kn,
        low_shear=low_shear,
        md_knm=md_knm,
        mdv_knm=mdv_knm,
        laterally_supported=laterally_supported,
        c1=float(c1),
        llt_mm=float(llt_mm),
        mcr_knm=mcr_knm if not laterally_supported else 0.0,
        lambda_lt=lam_lt,
        phi_lt=phi_lt,
        chi_lt=chi_lt,
        fbd_mpa=fbd_mpa,
        md_ltb_knm=md_ltb_knm,
        governing_md_knm=gov_md,
        ur_flex=ur_flex,
        ur_shear=ur_shear,
        passed=passed,
        audit_entries=entries,
    )


class WebLocalCheckResult(StrictModel):
    fwc_kn: float
    fwb_kn: float
    demand_kn: float
    needs_bearing_stiffener: bool
    passed: bool


def check_web_crippling_and_bearing(
    *,
    section: SteelSectionProfile,
    point_load_kn: float,
    stiff_bearing_b1_mm: float,
    fyw_mpa: float,
    is_end_reaction: bool = False,
) -> WebLocalCheckResult:
    """IS 800 Cl. 8.7.3 & 8.7.4 web bearing (crippling) and web buckling checks."""
    _require_finite(point_load_kn, "point_load_kn")
    _require_positive(stiff_bearing_b1_mm, "stiff_bearing_b1_mm")
    _require_positive(fyw_mpa, "fyw_mpa")
    n2 = 2.5 * (section.tf_mm + section.root_radius_mm) * (1.0 if is_end_reaction else 2.0)
    fwc_kn = ((float(stiff_bearing_b1_mm) + n2) * section.tw_mm * float(fyw_mpa)) / (GAMMA_M0 * 1000.0)
    # Web buckling strut check over n1 = h/2 per Cl. 8.7.3
    d_clear = max(10.0, section.depth_mm - 2.0 * (section.tf_mm + section.root_radius_mm))
    n1 = 0.5 * section.depth_mm * (1.0 if is_end_reaction else 2.0)
    b_eff = float(stiff_bearing_b1_mm) + n1
    kl_r = 2.42 * d_clear / max(section.tw_mm, 1e-6)
    _, _, _, _, fcd_w = perry_robertson_fcd(kl_r, float(fyw_mpa), 0.49)
    fwb_kn = (b_eff * section.tw_mm * fcd_w) / 1000.0
    cap = min(fwc_kn, fwb_kn)
    needs_stiff = abs(float(point_load_kn)) > cap
    return WebLocalCheckResult(
        fwc_kn=fwc_kn,
        fwb_kn=fwb_kn,
        demand_kn=abs(float(point_load_kn)),
        needs_bearing_stiffener=needs_stiff,
        passed=not needs_stiff,
    )


class PlateGirderResult(StrictModel):
    d_over_tw: float
    needs_transverse_stiffener: bool
    needs_longitudinal_stiffener: bool
    kv: float
    tau_cr_mpa: float
    lambda_w: float
    v_cr_kn: float
    v_tf_kn: float
    is_min_mm4: float
    qw_n_per_mm: float
    weld_capacity_n_per_mm: float
    weld_ok: bool
    ur_shear: float
    passed: bool
    audit_entries: list[CalculationAuditEntry] = Field(default_factory=list)


def check_plate_girder_web(
    *,
    section: SteelSectionProfile,
    vu_kn: float,
    stiffener_spacing_c_mm: float,
    fyw_mpa: float = 250.0,
    fu_mpa: float = 410.0,
    web_flange_weld_leg_mm: float = 8.0,
    shop_weld: bool = True,
    audit_builder: AuditTrailBuilder | None = None,
) -> PlateGirderResult:
    """Welded plate girder web shear buckling, Basler tension-field Vtf, stiffener Is & weld flow qw (IS 800 Cl. 8.4.2)."""
    _require_finite(vu_kn, "vu_kn")
    _require_positive(stiffener_spacing_c_mm, "stiffener_spacing_c_mm")
    _require_positive(fyw_mpa, "fyw_mpa")
    _require_positive(fu_mpa, "fu_mpa")
    _require_positive(web_flange_weld_leg_mm, "web_flange_weld_leg_mm")
    d = section.depth_mm - 2.0 * section.tf_mm
    tw = section.tw_mm
    c = float(stiffener_spacing_c_mm)
    eps = math.sqrt(250.0 / float(fyw_mpa))
    d_tw = d / tw
    needs_trans = d_tw > 67.0 * eps
    needs_long = d_tw > 200.0 * eps

    c_d = c / max(d, 1e-6)
    kv = (5.35 + 4.0 / (c_d**2)) if c_d >= 1.0 else (4.0 + 5.35 / (c_d**2))
    tau_cr = (kv * (math.pi**2) * STEEL_E_MPA) / (12.0 * (1.0 - STEEL_MU_ELASTIC**2) * (d_tw**2))
    lam_w = math.sqrt(float(fyw_mpa) / (math.sqrt(3.0) * tau_cr))

    if lam_w <= 0.8:
        tau_b = float(fyw_mpa) / math.sqrt(3.0)
    elif lam_w < 1.2:
        tau_b = (1.0 - 0.8 * (lam_w - 0.8)) * (float(fyw_mpa) / math.sqrt(3.0))
    else:
        tau_b = float(fyw_mpa) / (math.sqrt(3.0) * (lam_w**2))

    av = d * tw
    v_cr_kn = (av * tau_b) / (GAMMA_M0 * 1000.0)

    # Basler / IS 800 Cl. 8.4.2.2 tension-field shear capacity Vtf
    theta = math.atan(d / max(c, 1e-6))
    phi_tf = max(0.25, min(theta, 0.5 * theta + 0.25))
    sin_2phi = math.sin(2.0 * phi_tf)
    fv = math.sqrt(max(0.0, (float(fyw_mpa) ** 2) - 3.0 * (tau_b**2) + (0.75 * (tau_b * sin_2phi) ** 2))) - 0.866 * tau_b * sin_2phi
    wtf = max(0.0, d * math.cos(phi_tf) - (c - 0.0) * math.sin(phi_tf))
    v_tf_kn = ((av * tau_b) + 0.9 * wtf * tw * fv * math.sin(phi_tf)) / (GAMMA_M0 * 1000.0)
    v_cap_kn = max(v_cr_kn, v_tf_kn)

    # Transverse stiffener inertia (Cl. 8.7.2.4)
    is_min = (0.75 * d * (tw**3)) if c_d >= math.sqrt(2.0) else ((1.5 * (d**3) * (tw**3)) / (c**2))

    # Longitudinal web-to-flange fillet weld shear flow qw
    af = section.width_mm * section.tf_mm
    yf = 0.5 * (section.depth_mm - section.tf_mm)
    qw = (abs(float(vu_kn)) * 1000.0 * af * yf) / max(section.izz_mm4, 1e-6)
    gamma_mw = GAMMA_MW_SHOP if shop_weld else GAMMA_MW_SITE
    fwd = float(fu_mpa) / (math.sqrt(3.0) * gamma_mw)
    weld_cap = 2.0 * (0.70 * float(web_flange_weld_leg_mm) * fwd)
    weld_ok = qw <= weld_cap

    ur = abs(float(vu_kn)) / max(v_cap_kn, 1e-9)
    passed = (ur <= 1.0) and weld_ok

    entry = _make_entry(
        check_id=f"steel_plate_girder_{section.designation.replace(' ', '_')}",
        discipline="STEEL",
        title=f"IS 800 Cl. 8.4.2 Plate Girder Tension-Field Shear ({section.designation})",
        inputs=[
            AuditInputItem(name="Vu", value=abs(float(vu_kn)), unit="kN", source="USER"),
            AuditInputItem(name="d_over_tw", value=d_tw, unit="-", source="CODE_TABLE"),
            AuditInputItem(name="c", value=c, unit="mm", source="USER"),
        ],
        formula="tau_cr = kv*pi^2*E/(12*(1-mu^2)*(d/tw)^2); Vtf = (Av*tau_b + 0.9*wtf*tw*fv*sin(phi))/gamma_m0",
        substitution=f"tau_cr={tau_cr:.2f} MPa, Vcr={v_cr_kn:.2f} kN, Vtf={v_tf_kn:.2f} kN, qw={qw:.1f}/{weld_cap:.1f} N/mm",
        code_standard="IS 800",
        code_edition="2007",
        code_clause="Cl. 8.4.2.2 & 8.7.2",
        demand_value=abs(float(vu_kn)),
        capacity_value=v_cap_kn,
        utilization_ratio=ur,
        status="PASS" if passed else "FAIL",
        audit_builder=audit_builder,
    )
    return PlateGirderResult(
        d_over_tw=d_tw,
        needs_transverse_stiffener=needs_trans,
        needs_longitudinal_stiffener=needs_long,
        kv=kv,
        tau_cr_mpa=tau_cr,
        lambda_w=lam_w,
        v_cr_kn=v_cr_kn,
        v_tf_kn=v_tf_kn,
        is_min_mm4=is_min,
        qw_n_per_mm=qw,
        weld_capacity_n_per_mm=weld_cap,
        weld_ok=weld_ok,
        ur_shear=ur,
        passed=passed,
        audit_entries=[entry],
    )


# ==============================================================================
# 6. Beam-Columns (IS 800 Section 9 — Cl. 9.3.1 & 9.3.2.2) & Auto-Upgrade
# ==============================================================================
class BeamColumnCheckResult(StrictModel):
    designation: str
    section_class: int
    pdy_kn: float
    pdz_kn: float
    mdy_knm: float
    mdz_knm: float
    cmy: float
    cmz: float
    ky: float
    kz: float
    k_lt: float
    ur_local: float
    ur_eq1: float
    ur_eq2: float
    ur_max: float
    governing_equation: str
    passed: bool
    audit_entries: list[CalculationAuditEntry] = Field(default_factory=list)


def check_beam_column(
    *,
    section: SteelSectionProfile,
    pu_kn: float,
    mz_knm: float,
    my_knm: float = 0.0,
    ly_mm: float,
    lz_mm: float,
    ky_eff: float = 1.0,
    kz_eff: float = 1.0,
    psi_z: float = 1.0,
    psi_y: float = 1.0,
    llt_mm: float | None = None,
    c1_ltb: float | None = None,
    grade: str = "E250BR",
    is_welded: bool = False,
    outstand_mode: Literal["IS800_FIG2", "CLEAR_OUTSTAND"] = OUTSTAND_MODE_DEFAULT,
    audit_builder: AuditTrailBuilder | None = None,
) -> BeamColumnCheckResult:
    """IS 800 Cl. 9.3.1 local strength & Cl. 9.3.2.2 overall biaxial buckling interaction."""
    _require_finite(pu_kn, "pu_kn")
    _require_finite(mz_knm, "mz_knm")
    _require_finite(my_knm, "my_knm")
    _require_positive(ly_mm, "ly_mm")
    _require_positive(lz_mm, "lz_mm")
    _require_positive(ky_eff, "ky_eff")
    _require_positive(kz_eff, "kz_eff")
    if llt_mm is not None:
        _require_non_negative(llt_mm, "llt_mm")
    if c1_ltb is not None:
        _require_positive(c1_ltb, "c1_ltb")
    mat = get_steel_grade_properties(grade, section.tf_mm)
    fy = mat.fy_mpa
    cls_res = classify_section(section, fy, outstand_mode=outstand_mode, is_welded=is_welded)

    comp = check_compression_member(
        section=section,
        pu_kn=pu_kn,
        ly_mm=ly_mm,
        lz_mm=lz_mm,
        ky=ky_eff,
        kz=kz_eff,
        grade=grade,
        is_welded=is_welded,
    )
    eff_llt = float(llt_mm) if llt_mm is not None else float(ky_eff) * float(ly_mm)
    eff_c1 = float(c1_ltb) if c1_ltb is not None else compute_c1_moment_gradient(psi_z, "end_moments")
    flex_z = check_beam_flexure_shear(
        section=section,
        mu_knm=mz_knm,
        vu_kn=0.0,
        grade=grade,
        laterally_supported=False,
        llt_mm=eff_llt,
        c1=eff_c1,
        is_welded=is_welded,
        outstand_mode=outstand_mode,
        axis="z",
    )
    flex_y = check_beam_flexure_shear(
        section=section,
        mu_knm=my_knm,
        vu_kn=0.0,
        grade=grade,
        laterally_supported=True,
        is_welded=is_welded,
        outstand_mode=outstand_mode,
        axis="y",
    )

    pdy = comp.pd_y_kn
    pdz = comp.pd_z_kn
    mdy = flex_y.governing_md_knm
    mdz = flex_z.governing_md_knm

    cmy = max(0.4, min(1.0, 0.6 + 0.4 * float(psi_y)))
    cmz = max(0.4, min(1.0, 0.6 + 0.4 * float(psi_z)))
    ny = abs(float(pu_kn)) / max(pdy, 1e-9)
    nz = abs(float(pu_kn)) / max(pdz, 1e-9)

    if cls_res.section_class <= 2:
        ky_amp = min(1.0 + (comp.lambda_y - 0.2) * ny, 1.0 + 0.8 * ny)
        kz_amp = min(1.0 + (comp.lambda_z - 0.2) * nz, 1.0 + 0.8 * nz)
    else:
        ky_amp = min(1.0 + 0.6 * comp.lambda_y * ny, 1.0 + 0.6 * ny)
        kz_amp = min(1.0 + 0.6 * comp.lambda_z * nz, 1.0 + 0.6 * nz)

    if cls_res.section_class >= 3 or flex_z.lambda_lt <= 0.4:
        k_lt = 1.0
    else:
        cm_lt = cmz
        k_lt = max(
            1.0 - (0.1 * flex_z.lambda_lt * ny) / max(0.15, cm_lt - 0.25),
            1.0 - (0.1 * ny) / max(0.15, cm_lt - 0.25),
        )
        k_lt = max(0.6, min(1.0, k_lt))

    ur_local = (abs(float(pu_kn)) / max(section.area_mm2 * fy / (GAMMA_M0 * 1000.0), 1e-9)) + (abs(float(my_knm)) / max(mdy, 1e-9)) + (abs(float(mz_knm)) / max(mdz, 1e-9))
    ur_eq1 = ny + ky_amp * (cmy * abs(float(my_knm)) / max(mdy, 1e-9)) + k_lt * (abs(float(mz_knm)) / max(mdz, 1e-9))
    ur_eq2 = nz + 0.6 * ky_amp * (cmy * abs(float(my_knm)) / max(mdy, 1e-9)) + kz_amp * (cmz * abs(float(mz_knm)) / max(mdz, 1e-9))

    ur_max = max(ur_eq1, ur_eq2)
    gov = "Cl. 9.3.2.2 Eq.1 (y-y)" if ur_eq1 >= ur_eq2 else "Cl. 9.3.2.2 Eq.2 (z-z)"
    passed = ur_max <= 1.0

    entry = _make_entry(
        check_id=f"steel_beam_column_{section.designation.replace(' ', '_')}",
        discipline="STEEL",
        title=f"IS 800 Cl. 9.3.2.2 Beam-Column Biaxial Interaction ({section.designation})",
        inputs=[
            AuditInputItem(name="Pu", value=float(pu_kn), unit="kN", source="USER"),
            AuditInputItem(name="Mz", value=float(mz_knm), unit="kNm", source="USER"),
            AuditInputItem(name="My", value=float(my_knm), unit="kNm", source="USER"),
            AuditInputItem(name="KL_y", value=ky_eff * ly_mm, unit="mm", source="USER"),
        ],
        formula="(P/Pdy) + Ky*(Cmy*My/Mdy) + KLT*(Mz/Mdz) <= 1.0 AND (P/Pdz) + 0.6*Ky*(Cmy*My/Mdy) + Kz*(Cmz*Mz/Mdz) <= 1.0",
        substitution=f"Pdy={pdy:.1f}, Pdz={pdz:.1f}, Mdy={mdy:.2f}, Mdz={mdz:.2f}, Ky={ky_amp:.3f}, Eq1={ur_eq1:.3f}, Eq2={ur_eq2:.3f}",
        code_standard="IS 800",
        code_edition="2007",
        code_clause="Cl. 9.3.1 & Cl. 9.3.2.2",
        demand_value=ur_max,
        capacity_value=1.0,
        utilization_ratio=ur_max,
        status="PASS" if passed else "FAIL",
        audit_builder=audit_builder,
    )
    return BeamColumnCheckResult(
        designation=section.designation,
        section_class=cls_res.section_class,
        pdy_kn=pdy,
        pdz_kn=pdz,
        mdy_knm=mdy,
        mdz_knm=mdz,
        cmy=cmy,
        cmz=cmz,
        ky=ky_amp,
        kz=kz_amp,
        k_lt=k_lt,
        ur_local=ur_local,
        ur_eq1=ur_eq1,
        ur_eq2=ur_eq2,
        ur_max=ur_max,
        governing_equation=gov,
        passed=passed,
        audit_entries=[entry],
    )


class BeamColumnAutoSizeResult(StrictModel):
    selected_section: str
    selected_result: BeamColumnCheckResult
    trials: list[BeamColumnCheckResult]
    passed: bool


def auto_size_beam_column(
    *,
    initial_designation: str,
    pu_kn: float,
    mz_knm: float,
    my_knm: float = 0.0,
    ly_mm: float,
    lz_mm: float,
    ky_eff: float = 1.0,
    kz_eff: float = 1.0,
    psi_z: float = 1.0,
    psi_y: float = 1.0,
    llt_mm: float | None = None,
    c1_ltb: float | None = None,
    grade: str = "E250BR",
    candidate_designations: list[str] | None = None,
    audit_builder: AuditTrailBuilder | None = None,
) -> BeamColumnAutoSizeResult:
    """Auto-upgrade beam-column section within family until Cl. 9.3.2.2 UR <= 1.00."""
    init_sec = get_section(initial_designation)
    if candidate_designations is None:
        family_secs = [s for s in list_sections(init_sec.family, init_sec.catalog_edition) if s.mass_kg_m >= init_sec.mass_kg_m]
        candidates = [s.designation for s in family_secs]
    else:
        candidates = list(candidate_designations)

    trials: list[BeamColumnCheckResult] = []
    chosen: BeamColumnCheckResult | None = None
    for desig in candidates:
        sec = get_section(desig, init_sec.catalog_edition)
        res = check_beam_column(
            section=sec,
            pu_kn=pu_kn,
            mz_knm=mz_knm,
            my_knm=my_knm,
            ly_mm=ly_mm,
            lz_mm=lz_mm,
            ky_eff=ky_eff,
            kz_eff=kz_eff,
            psi_z=psi_z,
            psi_y=psi_y,
            llt_mm=llt_mm,
            c1_ltb=c1_ltb,
            grade=grade,
            audit_builder=audit_builder,
        )
        trials.append(res)
        if res.passed:
            chosen = res
            break

    if chosen is None:
        chosen = trials[-1]
    return BeamColumnAutoSizeResult(
        selected_section=chosen.designation,
        selected_result=chosen,
        trials=trials,
        passed=chosen.passed,
    )


# ==============================================================================
# 7. Tapered PEB, Seismic SMRF/SCBF, Composite, Tubular K-Joints & Crane Girders
# ==============================================================================
class TaperedPEBResult(StrictModel):
    h_x_mm: float
    ff_kn: float
    v_web_eff_kn: float
    f_kink_kn: float
    stiffener_required: bool
    audit_entries: list[CalculationAuditEntry] = Field(default_factory=list)


def check_tapered_peb_rafter(
    *,
    v_kn: float,
    m_knm: float,
    h_x_mm: float,
    taper_angle_deg: float,
    alpha1_deg: float,
    alpha2_deg: float,
    audit_builder: AuditTrailBuilder | None = None,
) -> TaperedPEBResult:
    """Tapered PEB web shear modification Vweb,eff and kink stiffener force Fkink (Sec. 17.6)."""
    _require_finite(v_kn, "v_kn")
    _require_finite(m_knm, "m_knm")
    _require_positive(h_x_mm, "h_x_mm")
    _require_finite(taper_angle_deg, "taper_angle_deg")
    _require_finite(alpha1_deg, "alpha1_deg")
    _require_finite(alpha2_deg, "alpha2_deg")
    gamma_rad = math.radians(float(taper_angle_deg))
    ff_kn = (float(m_knm) * 1e6) / (max(float(h_x_mm), 1.0) * 1000.0)
    v_web_eff = float(v_kn) - ff_kn * math.tan(gamma_rad)
    f_kink = abs(ff_kn * (math.tan(math.radians(float(alpha1_deg))) - math.tan(math.radians(float(alpha2_deg)))))
    stiff_req = f_kink > 1.0
    entry = _make_entry(
        check_id="steel_peb_taper_kink",
        discipline="STEEL",
        title="PEB Tapered Web Shear & Haunch Kink Stiffener Force",
        inputs=[
            AuditInputItem(name="V", value=float(v_kn), unit="kN", source="USER"),
            AuditInputItem(name="M", value=float(m_knm), unit="kNm", source="USER"),
            AuditInputItem(name="h_x", value=float(h_x_mm), unit="mm", source="USER"),
        ],
        formula="Vweb,eff = V - (M/h)*tan(gamma); Fkink = Ff*(tan(a1) - tan(a2))",
        substitution=f"Vweb,eff={v_web_eff:.2f} kN, Fkink={f_kink:.2f} kN",
        code_standard="IS 800 / MBMA",
        code_edition="2007",
        code_clause="Sec. 17.6",
        demand_value=f_kink,
        capacity_value=max(f_kink, 1.0),
        utilization_ratio=1.0 if stiff_req else 0.0,
        status="PASS",
        audit_builder=audit_builder,
    )
    return TaperedPEBResult(
        h_x_mm=float(h_x_mm),
        ff_kn=ff_kn,
        v_web_eff_kn=v_web_eff,
        f_kink_kn=f_kink,
        stiffener_required=stiff_req,
        audit_entries=[entry],
    )


class SeismicSMRFResult(StrictModel):
    scwb_ratio: float
    scwb_passed: bool
    beam_class: int
    column_class: int
    rbs_a_mm: float
    rbs_b_mm: float
    rbs_c_mm: float
    rbs_radius_mm: float
    z_rbs_mm3: float
    m_pr_knm: float
    m_f_knm: float
    m_pb_col_face_knm: float
    rbs_elastic_at_face: bool
    passed: bool
    audit_entries: list[CalculationAuditEntry] = Field(default_factory=list)


def check_seismic_smrf_joint(
    *,
    beam: SteelSectionProfile,
    column: SteelSectionProfile,
    column_pu_kn: float,
    vh_kn: float,
    grade: str = "E250BR",
    n_beams_at_joint: int = 2,
    n_columns_at_joint: int = 2,
    ry: float = 1.15,
    cpr: float = 1.15,
    a_ratio: float = 0.60,
    b_ratio: float = 0.75,
    c_ratio: float = 0.20,
    audit_builder: AuditTrailBuilder | None = None,
) -> SeismicSMRFResult:
    """IS 800 Sec. 12 / AISC 358 SMRF SCWB check and RBS 'Dogbone' hinge capacity projection."""
    _require_finite(column_pu_kn, "column_pu_kn")
    _require_finite(vh_kn, "vh_kn")
    if int(n_beams_at_joint) < 1 or int(n_columns_at_joint) < 1:
        raise ValueError("n_beams_at_joint and n_columns_at_joint must be >= 1.")
    _require_positive(ry, "ry")
    _require_positive(cpr, "cpr")
    _require_positive(a_ratio, "a_ratio")
    _require_positive(b_ratio, "b_ratio")
    if not (0.0 < float(c_ratio) < 0.5):
        raise ValueError("c_ratio must be in (0, 0.5).")
    fy_b = get_steel_grade_properties(grade, beam.tf_mm).fy_mpa
    fy_c = get_steel_grade_properties(grade, column.tf_mm).fy_mpa
    b_cls = classify_section(beam, fy_b).section_class
    c_cls = classify_section(column, fy_c).section_class

    # Axial reduction of column plastic moment Mpc*
    p_yc = column.area_mm2 * fy_c / 1000.0
    n_ratio = min(0.99, abs(float(column_pu_kn)) / max(p_yc, 1e-9))
    mpc_star = (column.zpz_mm3 * fy_c / 1e6) * max(0.0, 1.0 - n_ratio)
    mpb_star = beam.zpz_mm3 * fy_b / 1e6

    # RBS Dogbone geometry
    rbs_a = float(a_ratio) * beam.width_mm
    rbs_b = float(b_ratio) * beam.depth_mm
    rbs_c = float(c_ratio) * beam.width_mm
    rbs_r = (4.0 * (rbs_c**2) + (rbs_b**2)) / (8.0 * max(rbs_c, 1e-6))
    z_rbs = max(1.0, beam.zpz_mm3 - 2.0 * rbs_c * beam.tf_mm * (beam.depth_mm - beam.tf_mm))
    m_pr = (float(cpr) * float(ry) * fy_b * z_rbs) / 1e6
    sh = rbs_a + 0.5 * rbs_b
    m_f = m_pr + abs(float(vh_kn)) * (sh / 1000.0)
    m_pb_face = float(ry) * fy_b * beam.zpz_mm3 / 1e6
    rbs_ok = m_f <= m_pb_face

    sum_mpc = float(n_columns_at_joint) * mpc_star
    sum_mpb = float(n_beams_at_joint) * m_f
    scwb_ratio = sum_mpc / max(sum_mpb, 1e-9)
    scwb_ok = scwb_ratio >= 1.20
    class_ok = (b_cls == 1) and (c_cls == 1)
    passed = scwb_ok and class_ok and rbs_ok

    entry = _make_entry(
        check_id="steel_seismic_smrf_rbs",
        discipline="SEISMIC",
        title="IS 800 Sec. 12 SMRF SCWB & RBS Dogbone Fuse Check",
        inputs=[
            AuditInputItem(name="sum_Mpc_star", value=sum_mpc, unit="kNm", source="CODE_TABLE"),
            AuditInputItem(name="sum_Mpb_star", value=sum_mpb, unit="kNm", source="CODE_TABLE"),
            AuditInputItem(name="RBS_c", value=rbs_c, unit="mm", source="USER"),
        ],
        formula="sum(Mpc*) >= 1.2 * sum(Mpb*); Mf = Mpr + Vh*(a + b/2) <= Ry*fy*Zp",
        substitution=f"SCWB={scwb_ratio:.3f} (>=1.20), Mf={m_f:.2f} <= Mpb_face={m_pb_face:.2f} kNm",
        code_standard="IS 800",
        code_edition="2007",
        code_clause="Cl. 12.4 - 12.8",
        demand_value=1.20,
        capacity_value=scwb_ratio,
        utilization_ratio=1.20 / max(scwb_ratio, 1e-9),
        status="PASS" if passed else "FAIL",
        audit_builder=audit_builder,
    )
    return SeismicSMRFResult(
        scwb_ratio=scwb_ratio,
        scwb_passed=scwb_ok,
        beam_class=b_cls,
        column_class=c_cls,
        rbs_a_mm=rbs_a,
        rbs_b_mm=rbs_b,
        rbs_c_mm=rbs_c,
        rbs_radius_mm=rbs_r,
        z_rbs_mm3=z_rbs,
        m_pr_knm=m_pr,
        m_f_knm=m_f,
        m_pb_col_face_knm=m_pb_face,
        rbs_elastic_at_face=rbs_ok,
        passed=passed,
        audit_entries=[entry],
    )


class SeismicSCBFResult(StrictModel):
    brace_slenderness: float
    slenderness_limit: float
    slenderness_ok: bool
    t_max_kn: float
    p_cr_kn: float
    delta_v_unbal_kn: float
    elliptical_clearance_2t_mm: float
    elliptical_clearance_8t_mm: float
    passed: bool
    audit_entries: list[CalculationAuditEntry] = Field(default_factory=list)


def check_seismic_scbf_chevron(
    *,
    brace: SteelSectionProfile,
    brace_length_mm: float,
    brace_angle_deg: float,
    gusset_thickness_mm: float,
    grade: str = "E250BR",
    k_eff: float = 1.0,
    audit_builder: AuditTrailBuilder | None = None,
) -> SeismicSCBFResult:
    """IS 800 Cl. 12.7 SCBF brace slenderness, chevron unbalanced force DeltaV_unbal & 2t/8t gusset clearance."""
    _require_positive(brace_length_mm, "brace_length_mm")
    _require_positive(gusset_thickness_mm, "gusset_thickness_mm")
    _require_positive(k_eff, "k_eff")
    if not (0.0 < float(brace_angle_deg) < 90.0):
        raise ValueError("brace_angle_deg must be in (0, 90).")
    mat = get_steel_grade_properties(grade, brace.tf_mm)
    fy = mat.fy_mpa
    r_min = min(brace.ryy_mm, brace.rzz_mm, brace.rvv_mm) if brace.rvv_mm > 0 else min(brace.ryy_mm, brace.rzz_mm)
    slend = (float(k_eff) * float(brace_length_mm)) / r_min
    limit = 120.0 * math.sqrt(250.0 / fy)
    slend_ok = slend <= limit

    _, alpha = get_buckling_class_and_alpha(brace, "y")
    _, _, _, _, fcd = perry_robertson_fcd(slend, fy, alpha, gamma_m0=1.0, e_mpa=mat.e_mpa)
    p_cr = brace.area_mm2 * fcd / 1000.0
    t_max = 1.2 * brace.area_mm2 * fy / 1000.0
    delta_v = max(0.0, (t_max - 0.3 * p_cr) * math.sin(math.radians(float(brace_angle_deg))))
    c_2t = 2.0 * float(gusset_thickness_mm)
    c_8t = 8.0 * float(gusset_thickness_mm)

    entry = _make_entry(
        check_id="steel_seismic_scbf",
        discipline="SEISMIC",
        title="IS 800 Cl. 12.7 SCBF Chevron Unbalanced Load & Slenderness",
        inputs=[
            AuditInputItem(name="KL_r", value=slend, unit="-", source="USER"),
            AuditInputItem(name="limit", value=limit, unit="-", source="CODE_TABLE"),
        ],
        formula="KL/r <= 120*sqrt(250/fy); dV_unbal = (1.2*Ag*fy - 0.3*Pcr)*sin(theta)",
        substitution=f"KL/r={slend:.2f} <= {limit:.2f}; dV_unbal={delta_v:.2f} kN",
        code_standard="IS 800",
        code_edition="2007",
        code_clause="Cl. 12.7.2",
        demand_value=slend,
        capacity_value=limit,
        utilization_ratio=slend / max(limit, 1e-9),
        status="PASS" if slend_ok else "FAIL",
        audit_builder=audit_builder,
    )
    return SeismicSCBFResult(
        brace_slenderness=slend,
        slenderness_limit=limit,
        slenderness_ok=slend_ok,
        t_max_kn=t_max,
        p_cr_kn=p_cr,
        delta_v_unbal_kn=delta_v,
        elliptical_clearance_2t_mm=c_2t,
        elliptical_clearance_8t_mm=c_8t,
        passed=slend_ok,
        audit_entries=[entry],
    )


class CompositeBeamResult(StrictModel):
    b_eff_mm: float
    qd_kn: float
    n_studs_half_span: int
    xu_mm: float
    md_comp_knm: float
    mu_knm: float
    ur_composite: float
    wet_concrete_ur: float
    passed: bool
    audit_entries: list[CalculationAuditEntry] = Field(default_factory=list)


def check_composite_beam_is11384(
    *,
    section: SteelSectionProfile,
    span_mm: float,
    beam_spacing_mm: float,
    slab_thickness_hc_mm: float,
    deck_rib_hp_mm: float,
    deck_rib_b0_mm: float,
    fck_mpa: float,
    mu_knm: float,
    mu_wet_concrete_knm: float,
    stud_dia_mm: float = 19.0,
    stud_height_mm: float = 100.0,
    fu_stud_mpa: float = 450.0,
    n_studs_per_rib: int = 1,
    grade: str = "E250BR",
    audit_builder: AuditTrailBuilder | None = None,
) -> CompositeBeamResult:
    """IS 11384:2022 / EN 1994-1-1 composite floor beam & Ollgaard headed stud check."""
    _require_positive(span_mm, "span_mm")
    _require_positive(beam_spacing_mm, "beam_spacing_mm")
    _require_positive(slab_thickness_hc_mm, "slab_thickness_hc_mm")
    _require_positive(deck_rib_hp_mm, "deck_rib_hp_mm")
    _require_positive(deck_rib_b0_mm, "deck_rib_b0_mm")
    _require_positive(fck_mpa, "fck_mpa")
    _require_finite(mu_knm, "mu_knm")
    _require_finite(mu_wet_concrete_knm, "mu_wet_concrete_knm")
    _require_positive(stud_dia_mm, "stud_dia_mm")
    _require_positive(stud_height_mm, "stud_height_mm")
    _require_positive(fu_stud_mpa, "fu_stud_mpa")
    mat = get_steel_grade_properties(grade, section.tf_mm)
    fy = mat.fy_mpa
    b_eff = min(float(span_mm) / 4.0, float(beam_spacing_mm))
    ecm = 5000.0 * math.sqrt(max(15.0, float(fck_mpa)))  # IS 456 Ecm MPa
    alpha_stud = 1.0 if (stud_height_mm / stud_dia_mm) >= 4.0 else 0.2 * ((stud_height_mm / stud_dia_mm) + 1.0)
    kt = min(1.0, (0.7 / math.sqrt(max(1, n_studs_per_rib))) * (deck_rib_b0_mm / max(deck_rib_hp_mm, 1.0)) * ((stud_height_mm / max(deck_rib_hp_mm, 1.0)) - 1.0))
    kt = max(0.3, kt)
    qd_shank = (0.80 * fu_stud_mpa * math.pi * (stud_dia_mm**2) / 4.0) / GAMMA_V_STUD
    qd_conc = (0.29 * alpha_stud * (stud_dia_mm**2) * math.sqrt(fck_mpa * ecm)) / GAMMA_V_STUD
    qd_kn = kt * min(qd_shank, qd_conc) / 1000.0

    ts_kn = section.area_mm2 * fy / (GAMMA_M0 * 1000.0)
    cc_max_kn = 0.36 * float(fck_mpa) * b_eff * float(slab_thickness_hc_mm) / 1000.0
    vl_kn = min(ts_kn, cc_max_kn)
    n_studs = math.ceil(vl_kn / max(qd_kn, 1e-6))

    xu = min(float(slab_thickness_hc_mm), (ts_kn * 1000.0) / max(0.36 * fck_mpa * b_eff, 1e-6))
    lever_mm = 0.5 * section.depth_mm + float(deck_rib_hp_mm) + float(slab_thickness_hc_mm) - 0.5 * xu
    md_comp = vl_kn * (lever_mm / 1000.0)
    ur_comp = abs(float(mu_knm)) / max(md_comp, 1e-9)

    wet_check = check_beam_flexure_shear(
        section=section,
        mu_knm=mu_wet_concrete_knm,
        vu_kn=0.0,
        grade=grade,
        laterally_supported=False,
        llt_mm=float(span_mm),
        c1=1.132,
    )
    passed = (ur_comp <= 1.0) and (wet_check.ur_flex <= 1.0)

    entry = _make_entry(
        check_id="steel_composite_is11384",
        discipline="STEEL",
        title=f"IS 11384 Composite Floor Beam ({section.designation})",
        inputs=[
            AuditInputItem(name="Mu", value=float(mu_knm), unit="kNm", source="USER"),
            AuditInputItem(name="b_eff", value=b_eff, unit="mm", source="CODE_TABLE"),
            AuditInputItem(name="Qd_stud", value=qd_kn, unit="kN", source="CODE_TABLE"),
        ],
        formula="Qd = kt*min(0.8*fu*A_s/gamma_v, 0.29*alpha*d^2*sqrt(fck*Ecm)/gamma_v); Md,comp = Vl*(D/2 + hp + hc - xu/2)",
        substitution=f"Qd={qd_kn:.2f} kN, Nstuds={n_studs}/half-span, Md,comp={md_comp:.2f} kNm, wet_UR={wet_check.ur_flex:.3f}",
        code_standard="IS 11384",
        code_edition="2022",
        code_clause="Sec. 18.2",
        demand_value=abs(float(mu_knm)),
        capacity_value=md_comp,
        utilization_ratio=max(ur_comp, wet_check.ur_flex),
        status="PASS" if passed else "FAIL",
        audit_builder=audit_builder,
    )
    return CompositeBeamResult(
        b_eff_mm=b_eff,
        qd_kn=qd_kn,
        n_studs_half_span=n_studs,
        xu_mm=xu,
        md_comp_knm=md_comp,
        mu_knm=abs(float(mu_knm)),
        ur_composite=ur_comp,
        wet_concrete_ur=wet_check.ur_flex,
        passed=passed,
        audit_entries=[entry],
    )


class TubularKJointResult(StrictModel):
    theta_ok: bool
    gap_ok: bool
    eccentricity_ok: bool
    beta_ratio: float
    gamma_ratio: float
    n1_rd_kn: float
    ni_rd_kn: float
    governing_rd_kn: float
    ur: float
    passed: bool
    audit_entries: list[CalculationAuditEntry] = Field(default_factory=list)


def check_tubular_k_joint_cidect(
    *,
    d0_mm: float,
    t0_mm: float,
    fy0_mpa: float,
    d1_mm: float,
    t1_mm: float,
    theta1_deg: float,
    n1_kn: float,
    d2_mm: float,
    t2_mm: float,
    theta2_deg: float,
    gap_mm: float,
    eccentricity_mm: float = 0.0,
    chord_axial_stress_ratio_n: float = 0.0,
    audit_builder: AuditTrailBuilder | None = None,
) -> TubularKJointResult:
    """CIDECT / ISO 14346 / EN 1993-1-8 CHS gap K-joint resistance check."""
    _require_positive(d0_mm, "d0_mm")
    _require_positive(t0_mm, "t0_mm")
    _require_positive(fy0_mpa, "fy0_mpa")
    _require_positive(d1_mm, "d1_mm")
    _require_positive(t1_mm, "t1_mm")
    _require_positive(d2_mm, "d2_mm")
    _require_positive(t2_mm, "t2_mm")
    _require_finite(n1_kn, "n1_kn")
    _require_non_negative(gap_mm, "gap_mm")
    _require_finite(eccentricity_mm, "eccentricity_mm")
    _require_finite(chord_axial_stress_ratio_n, "chord_axial_stress_ratio_n")
    if not (0.0 < float(theta1_deg) < 180.0) or not (0.0 < float(theta2_deg) < 180.0):
        raise ValueError("Brace angles theta1_deg and theta2_deg must be in (0, 180) degrees.")
    theta_ok = (float(theta1_deg) >= 30.0) and (float(theta2_deg) >= 30.0)
    gap_ok = float(gap_mm) >= (float(t1_mm) + float(t2_mm))
    ecc_ok = (-0.55 * float(d0_mm)) <= float(eccentricity_mm) <= (0.25 * float(d0_mm))

    beta = (float(d1_mm) + float(d2_mm)) / (2.0 * float(d0_mm))
    gamma = float(d0_mm) / (2.0 * float(t0_mm))
    g_t0 = float(gap_mm) / float(t0_mm)
    kg = (gamma**0.2) * (1.0 + (0.024 * (gamma**1.2)) / (math.exp(0.5 * g_t0 - 1.33) + 1.0))
    n = float(chord_axial_stress_ratio_n)
    kp = max(0.2, 1.0 - 0.3 * abs(n) * (1.0 + abs(n))) if n < 0 else 1.0

    sin1 = math.sin(math.radians(float(theta1_deg)))
    n1_rd = ((kg * kp * float(fy0_mpa) * (float(t0_mm) ** 2) / sin1) * (1.8 + 10.2 * float(d1_mm) / float(d0_mm))) / (GAMMA_M0 * 1000.0)
    if float(d1_mm) <= float(d0_mm) - 2.0 * float(t0_mm):
        ni_rd = (((float(fy0_mpa) / math.sqrt(3.0)) * float(t0_mm) * math.pi * float(d1_mm) * (1.0 + sin1)) / (2.0 * (sin1**2))) / (GAMMA_M0 * 1000.0)
    else:
        ni_rd = n1_rd

    gov = min(n1_rd, ni_rd)
    ur = abs(float(n1_kn)) / max(gov, 1e-9)
    passed = theta_ok and gap_ok and ecc_ok and (ur <= 1.0)

    entry = _make_entry(
        check_id="steel_cidect_k_joint",
        discipline="CONNECTION",
        title="CIDECT / ISO 14346 CHS Gap K-Joint Check",
        inputs=[
            AuditInputItem(name="N1", value=abs(float(n1_kn)), unit="kN", source="USER"),
            AuditInputItem(name="d0_t0", value=gamma * 2.0, unit="-", source="CODE_TABLE"),
            AuditInputItem(name="gap", value=float(gap_mm), unit="mm", source="USER"),
        ],
        formula="N1,Rd = (kg*kp*fy0*t0^2/sin(theta1))*(1.8 + 10.2*d1/d0)/gamma_m0; Ni,Rd = (fy0/sqrt(3))*t0*pi*d1*(1+sin)/(2*sin^2)/gamma_m0",
        substitution=f"N1,Rd={n1_rd:.2f} kN, Ni,Rd={ni_rd:.2f} kN, UR={ur:.3f}",
        code_standard="ISO 14346 / CIDECT",
        code_edition="2013",
        code_clause="Sec. 18.3",
        demand_value=abs(float(n1_kn)),
        capacity_value=gov,
        utilization_ratio=ur,
        status="PASS" if passed else "FAIL",
        audit_builder=audit_builder,
    )
    return TubularKJointResult(
        theta_ok=theta_ok,
        gap_ok=gap_ok,
        eccentricity_ok=ecc_ok,
        beta_ratio=beta,
        gamma_ratio=gamma,
        n1_rd_kn=n1_rd,
        ni_rd_kn=ni_rd,
        governing_rd_kn=gov,
        ur=ur,
        passed=passed,
        audit_entries=[entry],
    )


class CraneGirderResult(StrictModel):
    pw_impact_kn: float
    h_lat_kn: float
    h_long_kn: float
    biaxial_ur: float
    sigma_oz_mpa: float
    web_crushing_ok: bool
    fatigue_ok: bool
    corbel_fe_mpa: float
    corbel_fwd_mpa: float
    corbel_ok: bool
    passed: bool
    audit_entries: list[CalculationAuditEntry] = Field(default_factory=list)


def check_crane_runway_girder(
    *,
    girder: SteelSectionProfile,
    static_wheel_load_kn: float,
    hook_plus_crab_kn: float,
    n_wheels_per_rail: int = 2,
    mz_max_knm: float,
    my_surge_knm: float,
    cap_channel: SteelSectionProfile | None = None,
    rail_height_mm: float = 100.0,
    pad_thickness_mm: float = 10.0,
    grade: str = "E250BR",
    is_electric_eot: bool = True,
    # Fatigue
    stress_cycles: float = 1e6,
    stress_range_mpa: float = 55.0,
    detail_category_ffn_mpa: float = 92.0,
    fatigue_class: str = "fail_safe_normal",
    # Corbel check
    corbel_reaction_ru_kn: float = 200.0,
    corbel_eccentricity_ec_mm: float = 400.0,
    column_depth_dcol_mm: float = 350.0,
    corbel_weld_area_mm2: float = 4500.0,
    corbel_weld_z_mm3: float = 350_000.0,
    audit_builder: AuditTrailBuilder | None = None,
) -> CraneGirderResult:
    """EOT Crane runway girder biaxial bending, web wheel crushing, S-N fatigue, and corbel Von Mises (Sec. 14.2 & 18.4)."""
    _require_non_negative(static_wheel_load_kn, "static_wheel_load_kn")
    _require_non_negative(hook_plus_crab_kn, "hook_plus_crab_kn")
    if int(n_wheels_per_rail) < 1:
        raise ValueError("n_wheels_per_rail must be >= 1.")
    _require_finite(mz_max_knm, "mz_max_knm")
    _require_finite(my_surge_knm, "my_surge_knm")
    _require_non_negative(rail_height_mm, "rail_height_mm")
    _require_non_negative(pad_thickness_mm, "pad_thickness_mm")
    _require_positive(stress_cycles, "stress_cycles")
    _require_non_negative(stress_range_mpa, "stress_range_mpa")
    _require_positive(detail_category_ffn_mpa, "detail_category_ffn_mpa")
    _require_positive(column_depth_dcol_mm, "column_depth_dcol_mm")
    _require_positive(corbel_weld_area_mm2, "corbel_weld_area_mm2")
    _require_positive(corbel_weld_z_mm3, "corbel_weld_z_mm3")
    mat = get_steel_grade_properties(grade, girder.tf_mm)
    fy = mat.fy_mpa
    impact = 1.25 if is_electric_eot else 1.10
    pw_imp = impact * float(static_wheel_load_kn)
    h_lat = 0.10 * float(hook_plus_crab_kn) / max(1, int(n_wheels_per_rail))
    h_long = 0.05 * float(n_wheels_per_rail) * float(static_wheel_load_kn)

    iy_top = (girder.tf_mm * (girder.width_mm**3) / 12.0) + (cap_channel.izz_mm4 if cap_channel is not None else 0.0)
    zey_top = iy_top / (0.5 * (cap_channel.depth_mm if cap_channel is not None else girder.width_mm))
    fbd = fy / GAMMA_M0
    biaxial_stress = (abs(float(mz_max_knm)) * 1e6 / girder.zez_mm3) + (abs(float(my_surge_knm)) * 1e6 / max(zey_top, 1.0))
    biaxial_ur = biaxial_stress / fbd

    l_eff = 50.0 + 2.0 * (float(rail_height_mm) + float(pad_thickness_mm) + girder.tf_mm)
    sigma_oz = (pw_imp * 1000.0) / (l_eff * girder.tw_mm)
    web_ok = sigma_oz <= (fy / GAMMA_M0)

    gamma_mft = GAMMA_MFT_TABLE.get(fatigue_class, 1.25)
    mu_r = (5e6 / max(float(stress_cycles), 1.0)) ** (1.0 / 3.0)
    ff_allow = min(detail_category_ffn_mpa / gamma_mft, detail_category_ffn_mpa * mu_r / gamma_mft)
    fatigue_ok = float(stress_range_mpa) <= ff_allow

    mc_nmm = abs(float(corbel_reaction_ru_kn)) * 1000.0 * max(0.0, float(corbel_eccentricity_ec_mm) - 0.5 * float(column_depth_dcol_mm))
    sigma_b = mc_nmm / max(float(corbel_weld_z_mm3), 1.0)
    tau_v = math.hypot(abs(float(corbel_reaction_ru_kn)) * 1000.0, h_long * 1000.0) / max(float(corbel_weld_area_mm2), 1.0)
    fe = math.sqrt((sigma_b**2) + 3.0 * (tau_v**2))
    fwd = mat.fu_mpa / (math.sqrt(3.0) * GAMMA_MW_SHOP)
    corbel_ok = fe <= fwd

    passed = (biaxial_ur <= 1.0) and web_ok and fatigue_ok and corbel_ok
    entry = _make_entry(
        check_id="steel_eot_crane_girder",
        discipline="STEEL",
        title=f"IS 800 Sec. 13 / IS 807 EOT Crane Girder & Corbel ({girder.designation})",
        inputs=[
            AuditInputItem(name="Pw_impact", value=pw_imp, unit="kN", source="USER"),
            AuditInputItem(name="Mz_max", value=float(mz_max_knm), unit="kNm", source="USER"),
            AuditInputItem(name="My_surge", value=float(my_surge_knm), unit="kNm", source="USER"),
        ],
        formula="(Mz/Zez) + (My/Zey,top) <= fbd; sigma_oz = Pw/(leff*tw); fe = sqrt(sigma_b^2 + 3*tau_v^2) <= fwd",
        substitution=f"biaxial_UR={biaxial_ur:.3f}, sigma_oz={sigma_oz:.2f} MPa, corbel_fe={fe:.2f}/{fwd:.2f} MPa",
        code_standard="IS 800 / IS 807",
        code_edition="2007",
        code_clause="Sec. 13 & Sec. 18.4",
        demand_value=biaxial_stress,
        capacity_value=fbd,
        utilization_ratio=max(biaxial_ur, sigma_oz / (fy / GAMMA_M0), fe / fwd),
        status="PASS" if passed else "FAIL",
        audit_builder=audit_builder,
    )
    return CraneGirderResult(
        pw_impact_kn=pw_imp,
        h_lat_kn=h_lat,
        h_long_kn=h_long,
        biaxial_ur=biaxial_ur,
        sigma_oz_mpa=sigma_oz,
        web_crushing_ok=web_ok,
        fatigue_ok=fatigue_ok,
        corbel_fe_mpa=fe,
        corbel_fwd_mpa=fwd,
        corbel_ok=corbel_ok,
        passed=passed,
        audit_entries=[entry],
    )
