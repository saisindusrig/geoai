"""Code Version Registry, Per-Check Coverage Matrix & Compliance Claim Guard."""

from __future__ import annotations

from typing import Sequence

from app.services.governance.models import (
    AuditInputItem,
    CalculationAuditEntry,
    CodeCoverageRecord,
    CoverageStatusLiteral,
)

REGISTERED_CODES: dict[str, CodeCoverageRecord] = {
    "IS_800_2007": CodeCoverageRecord(
        code_id="IS_800_2007",
        jurisdiction="IN",
        standard="IS 800:2007",
        edition="3rd Revision (Reaffirmed)",
        amendments=["Amendment 1"],
        catalog_edition="SP6_1964",
        check_coverage={
            "section_classification": "SUPPORTED",
            "tension_yielding_rupture_block_shear": "SUPPORTED",
            "compression_perry_robertson": "SUPPORTED",
            "flexure_and_shear": "SUPPORTED",
            "lateral_torsional_buckling": "SUPPORTED",
            "biaxial_interaction_9_3_2_2": "SUPPORTED",
            "plate_girder_tension_field": "SUPPORTED",
            "bolted_and_welded_connections": "SUPPORTED",
            "second_order_p_delta": "SUPPORTED",
            "crane_runway_fatigue": "SUPPORTED",
        },
        unsupported_reasons={},
    ),
    "IS_2062_2011": CodeCoverageRecord(
        code_id="IS_2062_2011",
        jurisdiction="IN",
        standard="IS 2062:2011",
        edition="2011",
        amendments=["Thickness-tiered fy/fu", "Through-thickness Z15/Z25/Z35"],
        catalog_edition="IS_2062_2011",
        check_coverage={
            "thickness_tiered_yield": "SUPPORTED",
            "through_thickness_z_grade": "SUPPORTED",
        },
        unsupported_reasons={},
    ),
    "IS_808_1989": CodeCoverageRecord(
        code_id="IS_808_1989",
        jurisdiction="IN",
        standard="IS 808:1989",
        edition="3rd Revision",
        amendments=[],
        catalog_edition="IS808_1989",
        check_coverage={"rolled_steel_sections": "SUPPORTED"},
        unsupported_reasons={},
    ),
    "SP_6_1_1964": CodeCoverageRecord(
        code_id="SP_6_1_1964",
        jurisdiction="IN",
        standard="SP 6(1):1964",
        edition="1964",
        amendments=[],
        catalog_edition="SP6_1964",
        check_coverage={"legacy_rolled_steel_sections": "SUPPORTED"},
        unsupported_reasons={},
    ),
    "IS_1161_2014": CodeCoverageRecord(
        code_id="IS_1161_2014",
        jurisdiction="IN",
        standard="IS 1161:2014",
        edition="2014",
        amendments=[],
        catalog_edition="IS1161_2014",
        check_coverage={"circular_hollow_sections": "SUPPORTED"},
        unsupported_reasons={},
    ),
    "IS_4923_1997": CodeCoverageRecord(
        code_id="IS_4923_1997",
        jurisdiction="IN",
        standard="IS 4923:1997",
        edition="1997",
        amendments=[],
        catalog_edition="IS4923_1997",
        check_coverage={"square_rectangular_hollow_sections": "SUPPORTED"},
        unsupported_reasons={},
    ),
    "IS_801_1975": CodeCoverageRecord(
        code_id="IS_801_1975",
        jurisdiction="IN",
        standard="IS 801:1975",
        edition="1975",
        amendments=[],
        catalog_edition="IS801_COLD",
        check_coverage={"cold_formed_purlins_girts": "SUPPORTED"},
        unsupported_reasons={},
    ),
    "IS_875_PART_1_3_2015": CodeCoverageRecord(
        code_id="IS_875_PART_1_3_2015",
        jurisdiction="IN",
        standard="IS 875 (Part 1-3):2015",
        edition="Part 1 (1987), Part 2 (1987), Part 3 (2015)",
        amendments=[],
        catalog_edition=None,
        check_coverage={
            "dead_imposed_loads": "SUPPORTED",
            "wind_speed_pressure_uplift": "SUPPORTED",
        },
        unsupported_reasons={},
    ),
    "IS_1893_PART_1_2016": CodeCoverageRecord(
        code_id="IS_1893_PART_1_2016",
        jurisdiction="IN",
        standard="IS 1893 (Part 1):2016",
        edition="6th Revision (In force)",
        amendments=[],
        catalog_edition=None,
        check_coverage={
            "seismic_base_shear_drift": "SUPPORTED",
            "smrf_scbf_ductile_checks": "SUPPORTED",
        },
        unsupported_reasons={},
    ),
    "IS_1367_3757_4000": CodeCoverageRecord(
        code_id="IS_1367_3757_4000",
        jurisdiction="IN",
        standard="IS 1367 / IS 3757 / IS 4000",
        edition="Current BIS Fastener Editions",
        amendments=[],
        catalog_edition=None,
        check_coverage={
            "bearing_and_hsfg_bolts": "SUPPORTED",
        },
        unsupported_reasons={},
    ),
    "IS_813_816_9595": CodeCoverageRecord(
        code_id="IS_813_816_9595",
        jurisdiction="IN",
        standard="IS 813 / IS 816 / IS 9595",
        edition="Current BIS Welding Editions",
        amendments=[],
        catalog_edition=None,
        check_coverage={
            "fillet_and_butt_welds": "SUPPORTED",
        },
        unsupported_reasons={},
    ),
    "IS_11384_2022": CodeCoverageRecord(
        code_id="IS_11384_2022",
        jurisdiction="IN",
        standard="IS 11384:2022",
        edition="2022",
        amendments=[],
        catalog_edition=None,
        check_coverage={
            "composite_beam_and_shear_studs": "SUPPORTED",
        },
        unsupported_reasons={},
    ),
    "IS_456_2000": CodeCoverageRecord(
        code_id="IS_456_2000",
        jurisdiction="IN",
        standard="IS 456:2000",
        edition="4th Revision (Reaffirmed 2025)",
        amendments=[],
        catalog_edition=None,
        check_coverage={
            "pedestal_bearing_and_footing_flexure": "SUPPORTED",
            "rebar_mats_and_cover": "SUPPORTED",
        },
        unsupported_reasons={},
    ),
    "EN_1992_4_CIDECT_ISO_14346": CodeCoverageRecord(
        code_id="EN_1992_4_CIDECT_ISO_14346",
        jurisdiction="INTL",
        standard="EN 1992-4 / CIDECT / ISO 14346",
        edition="EN 1992-4:2018 / CIDECT DG-1 & DG-3 / ISO 14346:2013",
        amendments=[],
        catalog_edition=None,
        check_coverage={
            "anchor_concrete_cone_ccd": "SUPPORTED",
            "tubular_k_joint_resistance": "SUPPORTED",
        },
        unsupported_reasons={},
    ),
    # ------------------------------------------------------------------
    # Architecture Studio Standards (IN / US / EU)
    # ------------------------------------------------------------------
    "NBC_INDIA_2016": CodeCoverageRecord(
        code_id="NBC_INDIA_2016",
        jurisdiction="IN",
        standard="NBC India 2016",
        edition="2016 (Part 3, Part 4 & Part 8)",
        amendments=["Amendment 1 (Fire & Life Safety)"],
        catalog_edition=None,
        check_coverage={
            "far_fsi_ground_coverage": "SUPPORTED",
            "egress_travel_distance_exit_width": "SUPPORTED",
            "accessible_ramp_geometry": "SUPPORTED",
            "daylight_and_ventilation_openings": "SUPPORTED",
            "smoke_control_pressurization_cfd": "PARTIAL",
        },
        unsupported_reasons={
            "smoke_control_pressurization_cfd": "Steady-state CFD smoke check only; transient fire-growth simulation requires FDS.",
        },
    ),
    "IBC_2024": CodeCoverageRecord(
        code_id="IBC_2024",
        jurisdiction="US",
        standard="IBC 2024",
        edition="2024",
        amendments=[],
        catalog_edition=None,
        check_coverage={
            "height_area_and_frontage": "SUPPORTED",
            "egress_travel_distance_and_capacity": "SUPPORTED",
            "ada_accessible_routes": "SUPPORTED",
            "atrium_smoke_exhaust_time_history": "UNSUPPORTED",
        },
        unsupported_reasons={
            "atrium_smoke_exhaust_time_history": "Full tenability time-history modeling is outside Phase 1 scope.",
        },
    ),
    "ASHRAE_90_1_2022": CodeCoverageRecord(
        code_id="ASHRAE_90_1_2022",
        jurisdiction="US",
        standard="ASHRAE 90.1-2022",
        edition="2022",
        amendments=[],
        catalog_edition=None,
        check_coverage={
            "envelope_assembly_u_value": "SUPPORTED",
            "wwr_and_shgc_limits": "SUPPORTED",
            "annual_8760_energy_simulation": "PARTIAL",
        },
        unsupported_reasons={
            "annual_8760_energy_simulation": "Peak design-day RTS loads are implemented; full 8760-hour EnergyPlus run is not bundled.",
        },
    ),
    "EN_17037_DAYLIGHT": CodeCoverageRecord(
        code_id="EN_17037_DAYLIGHT",
        jurisdiction="EU",
        standard="EN 17037:2018",
        edition="2018+A1:2021",
        amendments=["A1:2021"],
        catalog_edition=None,
        check_coverage={
            "analytical_daylight_factor": "SUPPORTED",
            "view_out_and_sunlight_exposure": "SUPPORTED",
            "annual_climate_based_glare": "PARTIAL",
        },
        unsupported_reasons={
            "annual_climate_based_glare": "Analytical BRE daylight factor is computed; hourly annual DGP glare is not simulated.",
        },
    ),
    # ------------------------------------------------------------------
    # Structural Studio Multi-Code Standards (IN / US / EU)
    # ------------------------------------------------------------------
    "IS_13920_2016": CodeCoverageRecord(
        code_id="IS_13920_2016",
        jurisdiction="IN",
        standard="IS 13920:2016",
        edition="1st Revision (2016)",
        amendments=[],
        catalog_edition=None,
        check_coverage={
            "ductile_beam_flexure_shear": "SUPPORTED",
            "special_confining_column_detailing": "SUPPORTED",
            "beam_column_joint_shear": "SUPPORTED",
            "shear_wall_boundary_elements": "SUPPORTED",
        },
        unsupported_reasons={},
    ),
    "AISC_360_22": CodeCoverageRecord(
        code_id="AISC_360_22",
        jurisdiction="US",
        standard="ANSI/AISC 360-22",
        edition="2022",
        amendments=[],
        catalog_edition="AISC_V16",
        check_coverage={
            "lrfd_tension_and_compression": "SUPPORTED",
            "lrfd_flexure_and_ltb": "SUPPORTED",
            "lrfd_shear_and_h1_interaction": "SUPPORTED",
            "gusset_splice_knee_connections": "SUPPORTED",
        },
        unsupported_reasons={},
    ),
    "ACI_318_19": CodeCoverageRecord(
        code_id="ACI_318_19",
        jurisdiction="US",
        standard="ACI 318-19",
        edition="2019 (Reapproved 2022)",
        amendments=[],
        catalog_edition=None,
        check_coverage={
            "whitney_flexure_and_shear": "SUPPORTED",
            "biaxial_pmm_column_interaction": "SUPPORTED",
            "two_way_punching_shear": "SUPPORTED",
            "strut_and_tie_deep_beams": "UNSUPPORTED",
        },
        unsupported_reasons={
            "strut_and_tie_deep_beams": "Chapter 23 strut-and-tie topology solver is reserved for Phase 2.",
        },
    ),
    "ASCE_7_22": CodeCoverageRecord(
        code_id="ASCE_7_22",
        jurisdiction="US",
        standard="ASCE/SEI 7-22",
        edition="2022",
        amendments=[],
        catalog_edition=None,
        check_coverage={
            "equivalent_lateral_force_and_modal": "SUPPORTED",
            "response_spectrum_cqc_srss": "SUPPORTED",
            "storey_drift_and_torsional_irregularity": "SUPPORTED",
            "nonlinear_response_history_ch16": "UNSUPPORTED",
        },
        unsupported_reasons={
            "nonlinear_response_history_ch16": "Chapter 16 nonlinear ground-motion suite scaling is outside Phase 1 scope.",
        },
    ),
    "EN_1992_1_1": CodeCoverageRecord(
        code_id="EN_1992_1_1",
        jurisdiction="EU",
        standard="EN 1992-1-1 (Eurocode 2)",
        edition="2004+A1:2014",
        amendments=["A1:2014"],
        catalog_edition=None,
        check_coverage={
            "uls_bending_and_shear": "SUPPORTED",
            "biaxial_column_interaction": "SUPPORTED",
            "slab_punching_shear": "SUPPORTED",
        },
        unsupported_reasons={},
    ),
    "EN_1993_1_1": CodeCoverageRecord(
        code_id="EN_1993_1_1",
        jurisdiction="EU",
        standard="EN 1993-1-1 (Eurocode 3)",
        edition="2005+A1:2014",
        amendments=["A1:2014"],
        catalog_edition="EN_10365",
        check_coverage={
            "cross_section_classification": "SUPPORTED",
            "buckling_curves_a0_to_d": "SUPPORTED",
            "ltb_and_biaxial_6_3_3": "SUPPORTED",
        },
        unsupported_reasons={},
    ),
    "EN_1998_1": CodeCoverageRecord(
        code_id="EN_1998_1",
        jurisdiction="EU",
        standard="EN 1998-1 (Eurocode 8)",
        edition="2004+A1:2013",
        amendments=["A1:2013"],
        catalog_edition=None,
        check_coverage={
            "type1_type2_elastic_spectrum": "SUPPORTED",
            "modal_response_spectrum_cqc": "SUPPORTED",
            "nonlinear_pushover_analysis": "UNSUPPORTED",
        },
        unsupported_reasons={
            "nonlinear_pushover_analysis": "Annex B N2 pushover verification is deferred to Phase 2.",
        },
    ),
    # ------------------------------------------------------------------
    # MEPF Studio Standards (HVAC / Plumbing / Fire / Electrical)
    # ------------------------------------------------------------------
    "ASHRAE_62_1_2022": CodeCoverageRecord(
        code_id="ASHRAE_62_1_2022",
        jurisdiction="US",
        standard="ASHRAE 62.1-2022",
        edition="2022",
        amendments=[],
        catalog_edition=None,
        check_coverage={
            "ventilation_rate_procedure_vrp": "SUPPORTED",
            "indoor_air_quality_procedure_iaqp": "PARTIAL",
        },
        unsupported_reasons={
            "indoor_air_quality_procedure_iaqp": "VRP is fully deterministic; contaminant mass-balance IAQP requires measured source rates.",
        },
    ),
    "ASHRAE_HANDBOOK_FUNDAMENTALS": CodeCoverageRecord(
        code_id="ASHRAE_HANDBOOK_FUNDAMENTALS",
        jurisdiction="INTL",
        standard="ASHRAE Handbook — Fundamentals",
        edition="2021",
        amendments=[],
        catalog_edition=None,
        check_coverage={
            "psychrometric_state_properties": "SUPPORTED",
            "rts_cooling_heating_loads": "SUPPORTED",
            "duct_darcy_weisbach_sizing": "SUPPORTED",
        },
        unsupported_reasons={},
    ),
    "NFPA_13_2022": CodeCoverageRecord(
        code_id="NFPA_13_2022",
        jurisdiction="US",
        standard="NFPA 13:2022",
        edition="2022",
        amendments=[],
        catalog_edition=None,
        check_coverage={
            "remote_area_hydraulic_demand": "SUPPORTED",
            "fire_pump_head_flow_sizing": "SUPPORTED",
            "seismic_sway_brace_detailing": "PARTIAL",
        },
        unsupported_reasons={
            "seismic_sway_brace_detailing": "Hydraulic demand is solved; Ch. 18 sway-brace spacing schedules are advisory.",
        },
    ),
    "NFPA_70_NEC_2023": CodeCoverageRecord(
        code_id="NFPA_70_NEC_2023",
        jurisdiction="US",
        standard="NFPA 70 (NEC 2023)",
        edition="2023",
        amendments=[],
        catalog_edition=None,
        check_coverage={
            "feeder_ampacity_and_voltage_drop": "SUPPORTED",
            "ac_load_flow_and_panel_schedule": "SUPPORTED",
            "selective_coordination_tcc": "PARTIAL",
        },
        unsupported_reasons={
            "selective_coordination_tcc": "Bus fault & load-flow checks are active; breaker TCC curve overlay is partial.",
        },
    ),
    "IEC_60909_2016": CodeCoverageRecord(
        code_id="IEC_60909_2016",
        jurisdiction="INTL",
        standard="IEC 60909-0:2016",
        edition="2.0 (2016)",
        amendments=[],
        catalog_edition=None,
        check_coverage={
            "symmetrical_initial_short_circuit_ik": "SUPPORTED",
            "peak_and_line_to_ground_fault": "SUPPORTED",
        },
        unsupported_reasons={},
    ),
    "IEEE_1584_2018": CodeCoverageRecord(
        code_id="IEEE_1584_2018",
        jurisdiction="INTL",
        standard="IEEE 1584-2018",
        edition="2018",
        amendments=[],
        catalog_edition=None,
        check_coverage={
            "arc_flash_incident_energy": "SUPPORTED",
            "arc_flash_boundary_and_ppe": "SUPPORTED",
        },
        unsupported_reasons={},
    ),
    "IPC_2024": CodeCoverageRecord(
        code_id="IPC_2024",
        jurisdiction="US",
        standard="IPC 2024",
        edition="2024",
        amendments=[],
        catalog_edition=None,
        check_coverage={
            "wsfu_domestic_water_network": "SUPPORTED",
            "dfu_manning_sanitary_drainage": "SUPPORTED",
        },
        unsupported_reasons={},
    ),
    # ------------------------------------------------------------------
    # Civil & Infrastructure Studio Standards (IN / US / EU)
    # ------------------------------------------------------------------
    "IRC_73_2023": CodeCoverageRecord(
        code_id="IRC_73_2023",
        jurisdiction="IN",
        standard="IRC:73-2023",
        edition="2023",
        amendments=[],
        catalog_edition=None,
        check_coverage={
            "clothoid_spiral_transitions": "SUPPORTED",
            "vertical_k_value_and_ssd_psd": "SUPPORTED",
            "superelevation_and_cross_slope": "SUPPORTED",
        },
        unsupported_reasons={},
    ),
    "IRC_6_2017": CodeCoverageRecord(
        code_id="IRC_6_2017",
        jurisdiction="IN",
        standard="IRC:6-2017",
        edition="7th Revision (2017)",
        amendments=[],
        catalog_edition=None,
        check_coverage={
            "class_a_and_70r_moving_loads": "SUPPORTED",
            "girder_moment_shear_envelopes": "SUPPORTED",
        },
        unsupported_reasons={},
    ),
    "IS_6403_1981": CodeCoverageRecord(
        code_id="IS_6403_1981",
        jurisdiction="IN",
        standard="IS 6403:1981",
        edition="1st Revision (Reaffirmed)",
        amendments=[],
        catalog_edition=None,
        check_coverage={
            "shallow_foundation_bearing_capacity": "SUPPORTED",
            "slope_stability_and_seepage": "SUPPORTED",
        },
        unsupported_reasons={},
    ),
    "AASHTO_GREEN_BOOK_2018": CodeCoverageRecord(
        code_id="AASHTO_GREEN_BOOK_2018",
        jurisdiction="US",
        standard="AASHTO Green Book (GDHS-7)",
        edition="7th Edition (2018)",
        amendments=[],
        catalog_edition=None,
        check_coverage={
            "horizontal_clothoid_and_superelevation": "SUPPORTED",
            "vertical_sag_crest_ssd": "SUPPORTED",
            "corridor_earthwork_mass_haul": "SUPPORTED",
        },
        unsupported_reasons={},
    ),
    "AASHTO_LRFD_BRIDGE_9": CodeCoverageRecord(
        code_id="AASHTO_LRFD_BRIDGE_9",
        jurisdiction="US",
        standard="AASHTO LRFD Bridge Design",
        edition="9th Edition (2020)",
        amendments=[],
        catalog_edition=None,
        check_coverage={
            "hl93_moving_load_influence_lines": "SUPPORTED",
            "post_tensioned_girder_losses_uls_sls": "SUPPORTED",
            "curved_box_girder_warping": "PARTIAL",
        },
        unsupported_reasons={
            "curved_box_girder_warping": "Straight/skewed girder envelopes are full-featured; curved torsion-warping is partial.",
        },
    ),
    "AREMA_2023": CodeCoverageRecord(
        code_id="AREMA_2023",
        jurisdiction="US",
        standard="AREMA Manual for Railway Engineering",
        edition="2023",
        amendments=[],
        catalog_edition=None,
        check_coverage={
            "rail_equilibrium_cant_and_spiral": "SUPPORTED",
            "turnout_geometry_and_ballast_stress": "SUPPORTED",
            "dynamic_train_bridge_interaction": "UNSUPPORTED",
        },
        unsupported_reasons={
            "dynamic_train_bridge_interaction": "Time-domain moving sprung-mass vehicle-bridge interaction is not bundled in Phase 1.",
        },
    ),
    "EN_1997_1_EC7": CodeCoverageRecord(
        code_id="EN_1997_1_EC7",
        jurisdiction="EU",
        standard="EN 1997-1 (Eurocode 7)",
        edition="2004+A1:2013",
        amendments=["A1:2013"],
        catalog_edition=None,
        check_coverage={
            "mohr_coulomb_fem_and_settlement": "SUPPORTED",
            "ssr_and_bishop_slope_stability": "SUPPORTED",
            "darcy_seepage_and_liquefaction": "SUPPORTED",
        },
        unsupported_reasons={},
    ),
    "FHWA_NHI_GEOTECH": CodeCoverageRecord(
        code_id="FHWA_NHI_GEOTECH",
        jurisdiction="US",
        standard="FHWA-NHI-10-016 / GEC",
        edition="Current FHWA GEC",
        amendments=[],
        catalog_edition=None,
        check_coverage={
            "braced_excavation_and_retaining_fem": "SUPPORTED",
            "seed_idriss_liquefaction_check": "SUPPORTED",
            "driven_pile_weap_drivability": "UNSUPPORTED",
        },
        unsupported_reasons={
            "driven_pile_weap_drivability": "Wave equation pile drivability (WEAP) is not bundled in Phase 1.",
        },
    ),
}


def list_registered_codes() -> list[CodeCoverageRecord]:
    """Return deep copies of all registered code coverage records."""
    return [rec.model_copy(deep=True) for rec in REGISTERED_CODES.values()]


def get_code_record(code_id: str) -> CodeCoverageRecord:
    """Lookup a registered standard by code_id or standard name."""
    if code_id in REGISTERED_CODES:
        return REGISTERED_CODES[code_id].model_copy(deep=True)
    norm = code_id.strip().lower()
    for rec in REGISTERED_CODES.values():
        if rec.standard.lower() == norm or rec.code_id.lower() == norm:
            return rec.model_copy(deep=True)
    raise KeyError(f"Unregistered engineering code '{code_id}'.")


def build_code_coverage_records(
    code_ids: Sequence[str] | None = None,
    *,
    catalog_edition: str | None = None,
) -> list[CodeCoverageRecord]:
    """Return CodeCoverageRecord list for the selected codes (defaults to all registered steel+foundation codes)."""
    if code_ids is None:
        records = list_registered_codes()
    else:
        records = [get_code_record(cid) for cid in code_ids]

    if catalog_edition:
        for rec in records:
            if rec.code_id == "IS_800_2007":
                rec.catalog_edition = catalog_edition
    return records


def evaluate_compliance_claim(
    code_coverage: Sequence[CodeCoverageRecord],
    audit_entries: Sequence[CalculationAuditEntry] | None = None,
    *,
    required_checks: Sequence[str] | None = None,
    governing_inputs: Sequence[AuditInputItem] | None = None,
) -> tuple[bool, list[str]]:
    """Determine whether a code-compliance claim is legally & technically permitted.

    Returns ``(False, blockers)`` whenever:
    - ``code_coverage`` is empty,
    - any check in ``code_coverage`` or ``audit_entries`` is ``PARTIAL`` or ``UNSUPPORTED``,
    - any required check is missing from ``code_coverage`` / ``audit_entries``,
    - any ``CalculationAuditEntry`` has status ``FAIL``, ``BLOCKED``, or ``UNSUPPORTED``, or
    - any governing input has source ``ASSUMED`` or ``IMAGE_ESTIMATED``.
    """
    blockers: list[str] = []

    if not code_coverage:
        blockers.append("No applicable engineering code coverage records were provided.")

    merged_coverage: dict[str, CoverageStatusLiteral] = {}
    for rec in code_coverage:
        for check_name, cov in rec.check_coverage.items():
            merged_coverage[check_name] = cov
            if cov in ("PARTIAL", "UNSUPPORTED"):
                reason = rec.unsupported_reasons.get(check_name) or "Check coverage is incomplete."
                blockers.append(
                    f"Code '{rec.standard}' check '{check_name}' has {cov} coverage: {reason}"
                )

    for entry in audit_entries or []:
        if entry.coverage in ("PARTIAL", "UNSUPPORTED"):
            blockers.append(
                f"Calculation '{entry.check_id}' ({entry.code_standard}) has {entry.coverage} coverage."
            )
        if entry.status in ("FAIL", "BLOCKED", "UNSUPPORTED"):
            blockers.append(
                f"Calculation '{entry.check_id}' is {entry.status} (UR={entry.utilization_ratio:.3f})."
            )
        for inp in entry.inputs:
            if inp.source in ("ASSUMED", "IMAGE_ESTIMATED"):
                blockers.append(
                    f"Governing input '{inp.name}' in '{entry.check_id}' is {inp.source} and unverified."
                )

    for inp in governing_inputs or []:
        if inp.source in ("ASSUMED", "IMAGE_ESTIMATED"):
            blockers.append(
                f"Governing input '{inp.name}' is {inp.source} and requires site/owner confirmation."
            )

    if required_checks:
        entry_ids = {e.check_id for e in (audit_entries or [])}
        for req in required_checks:
            cov = merged_coverage.get(req)
            if cov is None and req not in entry_ids:
                blockers.append(f"Required check '{req}' is missing from code coverage and audit trail.")
            elif cov in ("PARTIAL", "UNSUPPORTED"):
                blockers.append(f"Required check '{req}' has {cov} coverage.")

    # Preserve deterministic order while deduplicating
    deduped = list(dict.fromkeys(blockers))
    return (len(deduped) == 0, deduped)


_STUDIO_CODE_MATRIX: dict[str, dict[str, tuple[str, ...]]] = {
    "architecture": {
        "IN": ("NBC_INDIA_2016",),
        "US": ("IBC_2024", "ASHRAE_90_1_2022"),
        "EU": ("EN_17037_DAYLIGHT",),
        "UK": ("EN_17037_DAYLIGHT",),
        "INTL": ("NBC_INDIA_2016", "IBC_2024", "ASHRAE_90_1_2022", "EN_17037_DAYLIGHT"),
    },
    "structural": {
        "IN": (
            "IS_800_2007",
            "IS_2062_2011",
            "IS_808_1989",
            "IS_875_PART_1_3_2015",
            "IS_1893_PART_1_2016",
            "IS_456_2000",
            "IS_13920_2016",
            "EN_1992_4_CIDECT_ISO_14346",
        ),
        "US": ("AISC_360_22", "ACI_318_19", "ASCE_7_22", "EN_1992_4_CIDECT_ISO_14346"),
        "EU": ("EN_1992_1_1", "EN_1993_1_1", "EN_1998_1", "EN_1992_4_CIDECT_ISO_14346"),
        "UK": ("EN_1992_1_1", "EN_1993_1_1", "EN_1998_1", "EN_1992_4_CIDECT_ISO_14346"),
        "INTL": (
            "IS_800_2007",
            "IS_13920_2016",
            "AISC_360_22",
            "ACI_318_19",
            "ASCE_7_22",
            "EN_1992_1_1",
            "EN_1993_1_1",
            "EN_1998_1",
            "EN_1992_4_CIDECT_ISO_14346",
        ),
    },
    "mepf": {
        "IN": ("NBC_INDIA_2016", "ASHRAE_HANDBOOK_FUNDAMENTALS", "IEC_60909_2016", "IEEE_1584_2018"),
        "US": (
            "ASHRAE_62_1_2022",
            "ASHRAE_HANDBOOK_FUNDAMENTALS",
            "NFPA_13_2022",
            "NFPA_70_NEC_2023",
            "IPC_2024",
            "IEEE_1584_2018",
        ),
        "EU": ("ASHRAE_HANDBOOK_FUNDAMENTALS", "IEC_60909_2016", "IEEE_1584_2018"),
        "UK": ("ASHRAE_HANDBOOK_FUNDAMENTALS", "IEC_60909_2016", "IEEE_1584_2018"),
        "INTL": (
            "ASHRAE_62_1_2022",
            "ASHRAE_HANDBOOK_FUNDAMENTALS",
            "NFPA_13_2022",
            "NFPA_70_NEC_2023",
            "IEC_60909_2016",
            "IEEE_1584_2018",
            "IPC_2024",
        ),
    },
    "civil": {
        "IN": ("IRC_73_2023", "IRC_6_2017", "IS_6403_1981"),
        "US": ("AASHTO_GREEN_BOOK_2018", "AASHTO_LRFD_BRIDGE_9", "AREMA_2023", "FHWA_NHI_GEOTECH"),
        "EU": ("EN_1997_1_EC7", "EN_1992_1_1", "EN_1998_1"),
        "UK": ("EN_1997_1_EC7", "EN_1992_1_1", "EN_1998_1"),
        "INTL": (
            "IRC_73_2023",
            "IRC_6_2017",
            "IS_6403_1981",
            "AASHTO_GREEN_BOOK_2018",
            "AASHTO_LRFD_BRIDGE_9",
            "AREMA_2023",
            "EN_1997_1_EC7",
            "FHWA_NHI_GEOTECH",
        ),
    },
}


def get_studio_code_matrix(studio: str, jurisdiction: str = "IN") -> list[CodeCoverageRecord]:
    """Return CodeCoverageRecord entries applicable to ``studio`` and ``jurisdiction``."""
    studio_key = studio.strip().lower()
    if studio_key not in _STUDIO_CODE_MATRIX:
        raise ValueError(
            f"Unknown studio '{studio}'. Expected one of: {sorted(_STUDIO_CODE_MATRIX.keys())}."
        )
    jur_key = jurisdiction.strip().upper()
    jur_aliases = {"INDIA": "IN", "USA": "US", "EUROCODE": "EU", "GB": "UK", "ALL": "INTL"}
    jur_key = jur_aliases.get(jur_key, jur_key)
    by_jur = _STUDIO_CODE_MATRIX[studio_key]
    if jur_key not in by_jur:
        raise ValueError(
            f"Unsupported jurisdiction '{jurisdiction}' for studio '{studio_key}'. Expected one of: {sorted(by_jur.keys())}."
        )
    return [REGISTERED_CODES[cid].model_copy(deep=True) for cid in by_jur[jur_key]]
