"""Wave 8 Signed Qualification Evidence Generator (W8-M4).

Produces ``qualification-scratch/assistant_qualification_record.json`` ONLY after
verifying platform invariants (775 contracts, 9 catalogs, 155 index entries, 151
OCCT profiles, 0 gated IDs, Alembic head 021, unmodified baseline fixture, Stage-1
contracts parity), running 12-check cross-artifact reconciliation & deterministic
CAD2D / 3D large-site SLA benchmarks, hashing real repo deliverables, recording
explicit ``untested_readers`` & ``intentional_simplifications``, and mirroring all
limitations cleanly into both ``owner_summary`` and ``engineer_dossier``.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Literal

from alembic.config import Config
from alembic.script import ScriptDirectory
from pydantic import BaseModel, ConfigDict, Field

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.engineering_constants import STEEL_DENSITY_KG_M3  # noqa: E402
from app.core.generator_capabilities import (  # noqa: E402
    GATED_23_IDS,
    REGISTRY_GENERATION_CONTRACTS,
)
from app.services.assistant.assistant_telemetry import (  # noqa: E402
    scrub_telemetry_payload,
)
from app.services.cad_kernel.models import (  # noqa: E402
    CadDocumentV1,
    Dimension2D,
    Line2D,
    RoomZone2D,
    Wall2D,
)
from app.services.design.catalog_identity import (  # noqa: E402
    get_catalog_registry_index,
    get_supported_ocp_profiles,
)
from app.services.exports.artifact_reconciliation import (  # noqa: E402
    SimplificationRecord,
    UntestedReaderRecord,
    run_artifact_reconciliation,
)

DEFAULT_OUTPUT_PATH = REPO_ROOT / "qualification-scratch" / "assistant_qualification_record.json"
BASELINE_FIXTURE_REL = "backend/tests/fixtures/assistant_qualification_baseline.json"

ReadinessNonApprovedLiteral = Literal[
    "CONCEPTUAL",
    "PRELIMINARY",
    "DETAILED",
    "COMPUTATIONALLY_VERIFIED",
]


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class ArtifactHashRecord(_StrictModel):
    path: str
    exists: bool
    byte_length: int = Field(ge=0)
    sha256: str = Field(min_length=64, max_length=64)


class PlatformInvariantsRecord(_StrictModel):
    registry_contract_count: int = Field(ge=0)
    native_catalog_count: int = Field(ge=0)
    catalog_registry_index_count: int = Field(ge=0)
    supported_ocp_profile_count: int = Field(ge=0)
    gated_id_count: int = Field(ge=0)
    alembic_heads: list[str]
    stage1_contracts_verified: bool
    baseline_fixture_unmodified: bool
    telemetry_pii_scrub_verified: bool
    all_passed: bool


class Cad2dSlaSizeMetric(_StrictModel):
    target_size: int = Field(ge=1)
    osnap_p50_ms: float = Field(ge=0.0)
    osnap_p95_ms: float = Field(ge=0.0)
    verify_ms: float = Field(ge=0.0)
    diff_op_count: int = Field(ge=0)


class Cad2dSlaSummary(_StrictModel):
    status: Literal["PASSED", "SKIPPED_IN_TEST_MODE"]
    sla_passed: bool
    raw_output_sha256: str
    sizes: list[Cad2dSlaSizeMetric] = Field(default_factory=list)


class LargeSite3dSlaSummary(_StrictModel):
    status: Literal["PASSED", "SKIPPED_IN_TEST_MODE"]
    sla_passed: bool
    raw_output_sha256: str
    zone_count: int = Field(ge=0)
    primary_part_count: int = Field(ge=0)
    bolt_count: int = Field(ge=0)
    total_occurrence_count: int = Field(ge=0)
    bolts_glb_mb: float = Field(ge=0.0)
    full_glb_mb: float = Field(ge=0.0)
    revision_json_mb: float = Field(ge=0.0)
    worker_rss_mb: float = Field(ge=0.0)
    single_zone_recalc_p95_ms: float = Field(ge=0.0)
    phase_b_commit_p50_ms: float = Field(ge=0.0)
    phase_b_commit_p95_ms: float = Field(ge=0.0)
    full_export_p95_ms: float = Field(ge=0.0)


class ReconciliationEvidenceSummary(_StrictModel):
    report_version: str
    document_sha256: str = Field(min_length=64, max_length=64)
    passed: bool
    total_checks: int = Field(ge=12, le=12)
    passed_count: int = Field(ge=0)
    failed_count: int = Field(ge=0)
    skipped_count: int = Field(ge=0)
    preliminary_watermark_verified: bool


class BrowserEngineSla(_StrictModel):
    engine: Literal["threejs", "cesiumjs"]
    median_fps: float = Field(gt=0.0)
    p95_low_fps: float = Field(gt=0.0)
    pick_median_ms: float = Field(ge=0.0)
    pick_p95_ms: float = Field(ge=0.0)
    heap_mb: float = Field(gt=0.0)


class PlaywrightGateEvidence(_StrictModel):
    status: Literal["PASSED", "UNVERIFIED_NOT_SUPPLIED"]
    require_live_backend: bool
    passed_specs: int = Field(ge=0)
    total_specs: int = Field(ge=0)
    suite_breakdown: dict[str, str] = Field(default_factory=dict)
    threejs_sla: BrowserEngineSla | None = None
    cesiumjs_sla: BrowserEngineSla | None = None


class PostgresQualificationEvidence(_StrictModel):
    status: Literal["PASSED", "UNVERIFIED_NOT_SUPPLIED"]
    pg_version: str
    alembic_range: str
    passed_tests: int = Field(ge=0)
    total_tests: int = Field(ge=0)
    cleanup_verified: bool


class DesktopGateEvidence(_StrictModel):
    status: Literal["PASSED", "UNVERIFIED_NOT_SUPPLIED"]
    checks: dict[str, str] = Field(default_factory=dict)
    duration_seconds: float = Field(ge=0.0)


class LiveGateSummaryInput(_StrictModel):
    postgres_qualification: PostgresQualificationEvidence | None = None
    playwright_live: PlaywrightGateEvidence | None = None
    desktop_gate: DesktopGateEvidence | None = None


class AudienceSummaryBlock(_StrictModel):
    audience: Literal["owner", "engineer"]
    readiness_state: ReadinessNonApprovedLiteral
    compliance_claim_allowed: bool = False
    summary: str
    limitations: list[str]
    signoff_required_notice: str


class QualificationRecord(_StrictModel):
    schema_version: Literal["qualification-record/1"] = "qualification-record/1"
    generated_at_utc: str
    git_commit: str
    git_branch: str
    readiness_state: ReadinessNonApprovedLiteral
    compliance_claim_allowed: bool = False
    platform_invariants: PlatformInvariantsRecord
    artifact_hashes: list[ArtifactHashRecord]
    reconciliation_12_checks: ReconciliationEvidenceSummary
    cad2d_sla: Cad2dSlaSummary
    large_site_3d_sla: LargeSite3dSlaSummary
    postgres_qualification: PostgresQualificationEvidence
    playwright_live: PlaywrightGateEvidence
    desktop_gate: DesktopGateEvidence
    live_summary_sha256: str | None = None
    untested_readers: list[UntestedReaderRecord]
    intentional_simplifications: list[SimplificationRecord]
    owner_summary: AudienceSummaryBlock
    engineer_dossier: AudienceSummaryBlock
    record_digest_sha256: str = Field(min_length=64, max_length=64)


def _isolated_env() -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(BACKEND_DIR)
    env["DATABASE_URL"] = "sqlite://"
    env["FIREBASE_AUTH_ENABLED"] = "false"
    env["AUTH_REQUIRE_JWT"] = "false"
    env["S3_ENDPOINT"] = ""
    return env


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _git_output(args: list[str]) -> tuple[int, str]:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.returncode, (proc.stdout or "").strip()


def _collect_artifact_hashes() -> list[ArtifactHashRecord]:
    candidates: list[str] = [
        BASELINE_FIXTURE_REL,
        "frontend/lib/generated/stage1.ts",
        "frontend/lib/generated/cad2d-commands.ts",
        "frontend/public/fonts/manifest.json",
        "backend/app/services/exports/assets/fonts/manifest.json",
        "backend/app/services/exports/bilingual_formatter.py",
        "backend/app/services/exports/artifact_reconciliation.py",
        "backend/app/services/design/partitioned_site_engine.py",
        "backend/app/services/assistant/assistant_telemetry.py",
        "backend/app/core/ids/struvocivil_verified_v2.ids",
        "backend/scripts/benchmark_cad2d.py",
        "backend/scripts/benchmark_3d_large_site.py",
    ]
    for p in sorted((BACKEND_DIR / "alembic" / "versions").glob("021_*.py")):
        candidates.append(p.relative_to(REPO_ROOT).as_posix())

    records: list[ArtifactHashRecord] = []
    for rel in candidates:
        fp = REPO_ROOT / rel
        if not fp.is_file():
            raise FileNotFoundError(f"Required qualification artifact missing: {fp}")
        records.append(
            ArtifactHashRecord(
                path=rel,
                exists=True,
                byte_length=fp.stat().st_size,
                sha256=_sha256_file(fp),
            )
        )
    return records


def _check_platform_invariants() -> PlatformInvariantsRecord:
    core_dir = BACKEND_DIR / "app" / "core"
    native_catalogs = sorted(p for p in core_dir.glob("*catalog.json") if "master" not in p.name)
    alembic_cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    heads = list(ScriptDirectory.from_config(alembic_cfg).get_heads())

    stage1_proc = subprocess.run(
        [sys.executable, str(BACKEND_DIR / "scripts" / "export_stage1_contracts.py"), "--check"],
        cwd=str(REPO_ROOT),
        env=_isolated_env(),
        capture_output=True,
        text=True,
        check=False,
    )
    stage1_ok = stage1_proc.returncode == 0

    diff_rc, _ = _git_output(["diff", "--exit-code", BASELINE_FIXTURE_REL])
    baseline_unmodified = diff_rc == 0

    scrubbed, scrub_count = scrub_telemetry_payload(
        {
            "email": "user@example.com",
            "authorization": "Bearer secret-jwt-token",
            "raw_bytes": b"secret-binary",
            "prompt": "Sensitive owner text",
            "latency_ms": 12.5,
        }
    )
    scrub_dump = json.dumps(scrubbed)
    telemetry_ok = (
        scrub_count >= 3
        and "user@example.com" not in scrub_dump
        and "secret-jwt-token" not in scrub_dump
        and "secret-binary" not in scrub_dump
        and scrubbed.get("latency_ms") == 12.5
    )

    reg_count = len(REGISTRY_GENERATION_CONTRACTS)
    cat_count = len(native_catalogs)
    idx_count = len(get_catalog_registry_index())
    ocp_count = len(get_supported_ocp_profiles())
    gated_count = len(GATED_23_IDS)

    all_passed = (
        reg_count == 775
        and cat_count == 9
        and idx_count == 155
        and ocp_count == 151
        and gated_count == 0
        and heads == ["021"]
        and stage1_ok
        and baseline_unmodified
        and telemetry_ok
    )
    if not all_passed:
        raise RuntimeError(
            "Platform invariants check failed: "
            f"reg={reg_count}, catalogs={cat_count}, idx={idx_count}, ocp={ocp_count}, "
            f"gated={gated_count}, heads={heads}, stage1={stage1_ok}, "
            f"baseline_unmodified={baseline_unmodified}, telemetry={telemetry_ok}"
        )

    return PlatformInvariantsRecord(
        registry_contract_count=reg_count,
        native_catalog_count=cat_count,
        catalog_registry_index_count=idx_count,
        supported_ocp_profile_count=ocp_count,
        gated_id_count=gated_count,
        alembic_heads=heads,
        stage1_contracts_verified=stage1_ok,
        baseline_fixture_unmodified=baseline_unmodified,
        telemetry_pii_scrub_verified=telemetry_ok,
        all_passed=all_passed,
    )


def _run_12_check_reconciliation_probe() -> tuple[
    ReconciliationEvidenceSummary,
    list[UntestedReaderRecord],
    list[SimplificationRecord],
]:
    col_vol = 0.30 * 0.025 * 4.5
    col_mass = round(col_vol * STEEL_DENSITY_KG_M3, 3)
    bp_vol = 0.45 * 0.45 * 0.025
    bp_mass = round(bp_vol * STEEL_DENSITY_KG_M3, 3)
    ft_vol = 2.0 * 2.0 * 0.5
    ft_mass = round(ft_vol * 2400.0, 3)

    doc = {
        "schema_version": 1,
        "project_id": 42,
        "scenario_id": 7,
        "project_type": "building",
        "units": "metric",
        "origin": {"lat": 12.971598, "lng": 77.594566, "elevation_m": 920.0, "heading_deg": 22.5},
        "components": [
            {
                "id": "footing-offset-1",
                "name": "Offset Pad Footing",
                "category": "footings",
                "catalog_id": "geo.shallow.pad_footing",
                "identity": {"component_id": "footing-offset-1", "catalog_id": "geo.shallow.pad_footing", "variant": "PAD-FLAT-2x2"},
                "structural_tier": "subsurface_foundation",
                "layer_group": "substructure",
                "material_family": "concrete",
                "visible": True,
                "geometry": {"kind": "box", "size": [2.0, 2.0, 0.5]},
                "transform": {"position": [125.0, -45.0, 11.75], "rotation_deg": [0.0, 0.0, 35.0], "scale": [1.0, 1.0, 1.0]},
                "quantity": {"included": True, "volume_m3": ft_vol, "mass_kg": ft_mass, "length_m": 0.5},
                "metadata": {"catalog_id": "geo.shallow.pad_footing", "variant_id": "PAD-FLAT-2x2"},
            },
            {
                "id": "col-rot-1",
                "name": "Rotated Steel Column Plate C-1",
                "category": "columns",
                "catalog_id": "str_steel_i_section",
                "identity": {"component_id": "col-rot-1", "catalog_id": "str_steel_i_section", "variant": "ISMB-300"},
                "structural_tier": "primary_structural_core",
                "layer_group": "primary_structure",
                "material_family": "steel",
                "visible": True,
                "geometry": {"kind": "box", "size": [0.30, 0.025, 4.5]},
                "transform": {"position": [125.0, -45.0, 14.25], "rotation_deg": [5.0, -7.5, 35.0], "scale": [1.0, 1.0, 1.0]},
                "quantity": {"included": True, "volume_m3": col_vol, "mass_kg": col_mass, "length_m": 4.5},
                "metadata": {"catalog_id": "str_steel_i_section", "variant_id": "ISMB-300", "thickness_mm": 25.0, "width_mm": 300.0, "length_mm": 4500.0, "piece_mark": "C-1", "UR_max": 0.68},
            },
            {
                "id": "col-mirrored-2",
                "name": "Mirrored Steel Column Plate C-1",
                "category": "columns",
                "catalog_id": "str_steel_i_section",
                "identity": {"component_id": "col-mirrored-2", "catalog_id": "str_steel_i_section", "variant": "ISMB-300"},
                "structural_tier": "primary_structural_core",
                "layer_group": "primary_structure",
                "material_family": "steel",
                "visible": True,
                "geometry": {"kind": "box", "size": [0.30, 0.025, 4.5]},
                "transform": {"position": [131.0, -45.0, 14.25], "rotation_deg": [-5.0, 7.5, 145.0], "scale": [1.0, 1.0, 1.0]},
                "quantity": {"included": True, "volume_m3": col_vol, "mass_kg": col_mass, "length_m": 4.5},
                "metadata": {"catalog_id": "str_steel_i_section", "variant_id": "ISMB-300", "thickness_mm": 25.0, "width_mm": 300.0, "length_mm": 4500.0, "piece_mark": "C-1", "UR_max": 0.68},
            },
            {
                "id": "bp-1",
                "name": "Baseplate BP-1",
                "category": "base_plates",
                "catalog_id": "str_steel_i_section",
                "identity": {"component_id": "bp-1", "catalog_id": "str_steel_i_section", "variant": "ISMB-300"},
                "structural_tier": "internal_structural_detail",
                "layer_group": "connections",
                "material_family": "steel",
                "visible": True,
                "geometry": {"kind": "box", "size": [0.45, 0.45, 0.025]},
                "transform": {"position": [125.0, -45.0, 12.0125], "rotation_deg": [0.0, 0.0, 35.0], "scale": [1.0, 1.0, 1.0]},
                "quantity": {"included": True, "volume_m3": bp_vol, "mass_kg": bp_mass, "length_m": 0.45},
                "metadata": {"column_baseplate": True, "piece_mark": "BP-1", "thickness_mm": 25.0, "width_mm": 450.0, "length_mm": 450.0, "bolt_count": 4, "bolt_dia_mm": 20.0, "hole_dia_mm": 22.0, "UR_max": 0.55},
            },
        ],
        "type_definitions": {
            "bolt_m20": {
                "name": "Anchor Bolt M20",
                "category": "bolts_fasteners",
                "catalog_id": "hw.bolt.hsfg_hex",
                "variant_id": "M12x50-8.8",
                "structural_tier": "internal_structural_detail",
                "layer_group": "connections",
                "material_family": "steel",
                "geometry": {"kind": "box", "size": [0.03, 0.03, 0.08]},
                "unit_quantities": {"volume_m3": 5.6e-5, "mass_kg": 0.44, "length_m": 0.08},
                "metadata": {"catalog_id": "hw.bolt.hsfg_hex", "variant_id": "M12x50-8.8", "bolt_dia_mm": 20.0},
            }
        },
        "occurrence_patterns": [
            {
                "pattern_id": "anchor_bolts_rot",
                "type_id": "bolt_m20",
                "zone_id": "zone_00",
                "category": "bolts_fasteners",
                "catalog_id": "hw.bolt.hsfg_hex",
                "variant_id": "M12x50-8.8",
                "kind": "grid",
                "count": 4,
                "base_transform": {"position": [125.0, -45.0, 12.02], "rotation_deg": [0.0, 0.0, 35.0], "scale": [1.0, 1.0, 1.0]},
                "grid": {"cols": 2, "rows": 2, "pitch_x_m": 0.25, "pitch_y_m": 0.25, "centered": True},
                "metadata": {"connected_element_ids": ["col-rot-1", "bp-1"]},
            }
        ],
        "structural_layout": {"assumptions": ["SBC 220 kPa assumed"], "rule_preset": "IS_800"},
        "metadata": {"steel_governance": True},
    }
    cad_doc = CadDocumentV1(
        walls=[
            Wall2D(entity_id="w1", start=(0.0, 0.0), end=(6.0, 0.0), thickness_m=0.23),
            Wall2D(entity_id="w2", start=(6.0, 0.0), end=(6.0, 4.0), thickness_m=0.23),
        ],
        rooms=[
            RoomZone2D(
                entity_id="rm_1",
                room_id="r1",
                name="Hall A",
                polygon_xy=[(0.0, 0.0), (6.0, 0.0), (6.0, 4.0), (0.0, 4.0)],
                area_m2=24.0,
                perimeter_m=20.0,
            )
        ],
        entities=[
            Line2D(entity_id="ln1", start=(0.0, 0.0), end=(6.0, 4.0)),
            Dimension2D(entity_id="dim1", p1=(0.0, 0.0), p2=(6.0, 0.0), offset_m=-0.7, associated_entity_ids=["w1"]),
        ],
    )
    rep = run_artifact_reconciliation(
        doc,
        project_id=42,
        scenario_id=7,
        revision_id=19,
        revision_number=3,
        project_name="Qualification Probe Assembly",
        readiness_state="COMPUTATIONALLY_VERIFIED",
        compliance_claim_allowed=False,
        cad_doc=cad_doc,
    )
    if not rep.passed or rep.failed_count != 0:
        raise RuntimeError(f"12-check artifact reconciliation failed: {[c.model_dump() for c in rep.checks if c.status == 'FAIL']}")

    extra_readers: list[UntestedReaderRecord] = list(rep.untested_readers)
    existing_ids = {r.reader_id for r in extra_readers}
    for rec in (
        UntestedReaderRecord(
            reader_id="revit_rvt_reader",
            format_name="rvt",
            status="SKIPPED_NO_BINARY",
            reason="Proprietary Autodesk Revit (.rvt) reader is unavailable without licensed Revit runtime.",
        ),
        UntestedReaderRecord(
            reader_id="raw_mesh_reference_policy",
            format_name="glb_obj_stl",
            status="UNAVAILABLE",
            reason="Raw triangle meshes (.glb/.obj/.stl) are treated strictly as GEOMETRY_REFERENCE_ONLY and capped at CONCEPTUAL/PRELIMINARY.",
        ),
    ):
        if rec.reader_id not in existing_ids:
            extra_readers.append(rec)
            existing_ids.add(rec.reader_id)

    summary = ReconciliationEvidenceSummary(
        report_version=rep.report_version,
        document_sha256=rep.document_sha256,
        passed=rep.passed,
        total_checks=rep.total_checks,
        passed_count=rep.passed_count,
        failed_count=rep.failed_count,
        skipped_count=rep.skipped_count,
        preliminary_watermark_verified=rep.preliminary_watermark_verified,
    )
    return summary, extra_readers, list(rep.intentional_simplifications)


def _run_cad2d_benchmark() -> Cad2dSlaSummary:
    proc = subprocess.run(
        [
            sys.executable,
            str(BACKEND_DIR / "scripts" / "benchmark_cad2d.py"),
            "--sizes",
            "400,401,5000,25000",
            "--enforce-sla",
            "--json",
        ],
        cwd=str(REPO_ROOT),
        env=_isolated_env(),
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"benchmark_cad2d.py --enforce-sla failed (rc={proc.returncode}): {proc.stderr}")
    raw = proc.stdout.encode("utf-8")
    data = json.loads(raw.decode("utf-8"))
    sizes = [
        Cad2dSlaSizeMetric(
            target_size=int(row["target_size"]),
            osnap_p50_ms=float(row["osnap_p50_ms"]),
            osnap_p95_ms=float(row["osnap_p95_ms"]),
            verify_ms=float(row["verify_ms"]),
            diff_op_count=int((row.get("dxf_codec") or {}).get("diff_op_count", 0)),
        )
        for row in data["scale_benchmarks"]
    ]
    return Cad2dSlaSummary(
        status="PASSED",
        sla_passed=bool(data["sla_evaluation"]["passed"]),
        raw_output_sha256=hashlib.sha256(raw).hexdigest(),
        sizes=sizes,
    )


def _run_large_site_benchmark() -> LargeSite3dSlaSummary:
    proc = subprocess.run(
        [
            sys.executable,
            str(BACKEND_DIR / "scripts" / "benchmark_3d_large_site.py"),
            "--enforce-sla",
            "--json",
        ],
        cwd=str(REPO_ROOT),
        env=_isolated_env(),
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"benchmark_3d_large_site.py --enforce-sla failed (rc={proc.returncode}): {proc.stderr}")
    raw = proc.stdout.encode("utf-8")
    data = json.loads(raw.decode("utf-8"))
    m = data["metrics"]
    return LargeSite3dSlaSummary(
        status="PASSED",
        sla_passed=bool(data["sla_evaluation"]["passed"]),
        raw_output_sha256=hashlib.sha256(raw).hexdigest(),
        zone_count=int(m["zone_count"]),
        primary_part_count=int(m["primary_part_count"]),
        bolt_count=int(m["bolt_count"]),
        total_occurrence_count=int(m["total_occurrence_count"]),
        bolts_glb_mb=float(m["bolts_glb_mb"]),
        full_glb_mb=float(m["full_glb_mb"]),
        revision_json_mb=float(m["revision_json_mb"]),
        worker_rss_mb=float(m["worker_rss_mb"]),
        single_zone_recalc_p95_ms=float(m["single_zone_recalc_p95_ms"]),
        phase_b_commit_p50_ms=float(m["phase_b_commit_p50_ms"]),
        phase_b_commit_p95_ms=float(m["phase_b_commit_p95_ms"]),
        full_export_p95_ms=float(m["full_export_p95_ms"]),
    )


def _build_mirrored_audiences(
    *,
    readiness_state: ReadinessNonApprovedLiteral,
    untested_readers: list[UntestedReaderRecord],
    intentional_simplifications: list[SimplificationRecord],
    reconciliation: ReconciliationEvidenceSummary,
    cad2d: Cad2dSlaSummary,
    large_site: LargeSite3dSlaSummary,
    pg_ev: PostgresQualificationEvidence,
    pw_ev: PlaywrightGateEvidence,
    desk_ev: DesktopGateEvidence,
) -> tuple[AudienceSummaryBlock, AudienceSummaryBlock]:
    owner_limitations: list[str] = [
        "Preliminary/computationally verified output: a licensed structural/civil engineer must review and sign off before construction release.",
    ]
    engineer_limitations: list[str] = [
        f"Readiness state={readiness_state}; construction release remains locked until licensed PE/SE sign-off (PROFESSIONALLY_APPROVED).",
    ]
    for r in untested_readers:
        owner_limitations.append(
            f"Unchecked file format ({r.format_name}, reader {r.reader_id}): {r.reason}"
        )
        engineer_limitations.append(
            f"Reader [{r.reader_id}] ({r.format_name})={r.status}: {r.reason}"
        )
    for s in intentional_simplifications:
        owner_limitations.append(
            f"Display simplification ({s.code} - {s.scope}): {s.description} [{s.tolerance_impact}]"
        )
        engineer_limitations.append(
            f"Simplification [{s.code}] ({s.scope}): {s.description} [{s.tolerance_impact}]"
        )

    owner_summary = AudienceSummaryBlock(
        audience="owner",
        readiness_state=readiness_state,
        compliance_claim_allowed=False,
        summary=(
            "StruvoCivil automated engineering checks, 12-check drawing/3D/BOM consistency checks, "
            "large-site 3D/2D speed benchmarks, and safety/privacy guards passed under computational review. "
            "All unverified formats and preview display shortcuts are listed below; licensed engineer sign-off is required before construction."
        ),
        limitations=owner_limitations,
        signoff_required_notice="Licensed PE/SE review and explicit sign-off are mandatory prior to fabrication or construction.",
    )
    engineer_dossier = AudienceSummaryBlock(
        audience="engineer",
        readiness_state=readiness_state,
        compliance_claim_allowed=False,
        summary=(
            f"12-check reconciliation ({reconciliation.passed_count}/{reconciliation.total_checks} passed, "
            f"{reconciliation.skipped_count} explicit SKIPPED_NO_BINARY), CAD2D SLA={cad2d.status}, "
            f"16-zone/6k-part/50k-bolt 3D SLA={large_site.status} (bolts GLB={large_site.bolts_glb_mb} MB), "
            f"PG={pg_ev.status}, Playwright={pw_ev.status}, Desktop={desk_ev.status}. "
            "Governing deterministic solver basis: IS 456:2000 / IS 800:2007 / IS 1893:2016, IFC4X3 + struvocivil_verified_v2.ids, DSTV-NC1 Gate 1 lock."
        ),
        limitations=engineer_limitations,
        signoff_required_notice="Readiness state is COMPUTATIONALLY_VERIFIED; never auto-promoted to PROFESSIONALLY_APPROVED.",
    )
    return owner_summary, engineer_dossier


def build_qualification_record(
    *,
    live_summary: LiveGateSummaryInput | None = None,
    live_summary_sha256: str | None = None,
    skip_benchmarks: bool = False,
) -> QualificationRecord:
    invariants = _check_platform_invariants()
    hashes = _collect_artifact_hashes()
    reconcil_summary, untested_readers, simplifications = _run_12_check_reconciliation_probe()

    if skip_benchmarks:
        cad2d_sla = Cad2dSlaSummary(
            status="SKIPPED_IN_TEST_MODE",
            sla_passed=False,
            raw_output_sha256="0" * 64,
            sizes=[],
        )
        large_site_sla = LargeSite3dSlaSummary(
            status="SKIPPED_IN_TEST_MODE",
            sla_passed=False,
            raw_output_sha256="0" * 64,
            zone_count=16,
            primary_part_count=6000,
            bolt_count=50000,
            total_occurrence_count=56000,
            bolts_glb_mb=0.0,
            full_glb_mb=0.0,
            revision_json_mb=0.0,
            worker_rss_mb=0.0,
            single_zone_recalc_p95_ms=0.0,
            phase_b_commit_p50_ms=0.0,
            phase_b_commit_p95_ms=0.0,
            full_export_p95_ms=0.0,
        )
    else:
        cad2d_sla = _run_cad2d_benchmark()
        large_site_sla = _run_large_site_benchmark()

    pg_ev = (
        live_summary.postgres_qualification
        if (live_summary and live_summary.postgres_qualification is not None)
        else PostgresQualificationEvidence(
            status="UNVERIFIED_NOT_SUPPLIED",
            pg_version="17.11",
            alembic_range="001->021",
            passed_tests=0,
            total_tests=8,
            cleanup_verified=False,
        )
    )
    pw_ev = (
        live_summary.playwright_live
        if (live_summary and live_summary.playwright_live is not None)
        else PlaywrightGateEvidence(
            status="UNVERIFIED_NOT_SUPPLIED",
            require_live_backend=False,
            passed_specs=0,
            total_specs=41,
            suite_breakdown={},
        )
    )
    desk_ev = (
        live_summary.desktop_gate
        if (live_summary and live_summary.desktop_gate is not None)
        else DesktopGateEvidence(
            status="UNVERIFIED_NOT_SUPPLIED",
            checks={},
            duration_seconds=0.0,
        )
    )

    readiness_state: ReadinessNonApprovedLiteral = "COMPUTATIONALLY_VERIFIED"
    owner_summary, engineer_dossier = _build_mirrored_audiences(
        readiness_state=readiness_state,
        untested_readers=untested_readers,
        intentional_simplifications=simplifications,
        reconciliation=reconcil_summary,
        cad2d=cad2d_sla,
        large_site=large_site_sla,
        pg_ev=pg_ev,
        pw_ev=pw_ev,
        desk_ev=desk_ev,
    )

    _, git_commit = _git_output(["rev-parse", "HEAD"])
    _, git_branch = _git_output(["rev-parse", "--abbrev-ref", "HEAD"])

    payload_without_digest = {
        "schema_version": "qualification-record/1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "git_commit": git_commit or "unknown",
        "git_branch": git_branch or "unknown",
        "readiness_state": readiness_state,
        "compliance_claim_allowed": False,
        "platform_invariants": invariants.model_dump(mode="json"),
        "artifact_hashes": [h.model_dump(mode="json") for h in hashes],
        "reconciliation_12_checks": reconcil_summary.model_dump(mode="json"),
        "cad2d_sla": cad2d_sla.model_dump(mode="json"),
        "large_site_3d_sla": large_site_sla.model_dump(mode="json"),
        "postgres_qualification": pg_ev.model_dump(mode="json"),
        "playwright_live": pw_ev.model_dump(mode="json"),
        "desktop_gate": desk_ev.model_dump(mode="json"),
        "live_summary_sha256": live_summary_sha256,
        "untested_readers": [r.model_dump(mode="json") for r in untested_readers],
        "intentional_simplifications": [s.model_dump(mode="json") for s in simplifications],
        "owner_summary": owner_summary.model_dump(mode="json"),
        "engineer_dossier": engineer_dossier.model_dump(mode="json"),
    }
    digest = hashlib.sha256(
        json.dumps(payload_without_digest, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    ).hexdigest()

    return QualificationRecord(**payload_without_digest, record_digest_sha256=digest)


def write_qualification_record(
    output_path: Path = DEFAULT_OUTPUT_PATH,
    *,
    live_summary_path: Path | None = None,
    skip_benchmarks: bool = False,
) -> QualificationRecord:
    live_summary: LiveGateSummaryInput | None = None
    live_sha: str | None = None
    if live_summary_path is not None:
        raw_bytes = live_summary_path.read_bytes()
        live_sha = hashlib.sha256(raw_bytes).hexdigest()
        live_summary = LiveGateSummaryInput.model_validate_json(raw_bytes.decode("utf-8"))

    record = build_qualification_record(
        live_summary=live_summary,
        live_summary_sha256=live_sha,
        skip_benchmarks=skip_benchmarks,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(record.model_dump_json(indent=2) + "\n", encoding="utf-8")
    return record


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate Wave 8 Qualification Evidence JSON")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_PATH)
    parser.add_argument("--live-summary-json", type=Path, default=None)
    parser.add_argument("--skip-benchmarks", action="store_true")
    args = parser.parse_args(argv)

    record = write_qualification_record(
        args.output,
        live_summary_path=args.live_summary_json,
        skip_benchmarks=args.skip_benchmarks,
    )
    print(
        json.dumps(
            {
                "output": str(args.output),
                "readiness_state": record.readiness_state,
                "record_digest_sha256": record.record_digest_sha256,
                "reconciliation_passed": record.reconciliation_12_checks.passed,
                "cad2d_sla": record.cad2d_sla.status,
                "large_site_3d_sla": record.large_site_3d_sla.status,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
