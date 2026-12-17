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
