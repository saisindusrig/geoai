"""Unified 4-Studio Workspace API Routes (M6).

Mounted under ``/api/projects/{project_id}/studios``.
Enforces ``get_current_user`` and ``get_owned_project`` on every endpoint.
"""

from __future__ import annotations

import copy
import math
from typing import Any, Literal

from fastapi import APIRouter, Body, Depends, File, Form, Header, HTTPException, Query, Request, Response, UploadFile
from pydantic import Field, ValidationError, field_validator
from sqlalchemy.orm import Session

from app.core.project_access import require_project_access
from app.core.security import get_current_user
from app.db.models import (
    AuditLog,
    DesignScenario,
    ModelPlacement,
    ModelRevision,
    Project,
    QuantityEstimate,
    User,
)
from app.db.session import get_db
from app.services.assistant.jargon_linter import lint_plain_english
from app.services.assistant.studio_intelligence_adapters import (
    _extract_pis_from_inputs,
    build_upstream_context_from_document,
    run_studio_pipeline,
)
from app.services.design.civil_alignment_clothoid import (
    CivilAlignmentRequest,
    ClothoidAlignment,
    export_ifc4x3_alignment,
    export_landxml_12,
)
from app.services.ingestion.store import (
    AttachmentAccessError,
    AttachmentNotFoundError,
    get_attachments_for_user,
)
from app.services.governance import (
    MULTIDISCIPLINE_DAG_EDGES,
    MULTIDISCIPLINE_DEPENDENCY_GRAPH,
    attach_governance_metadata,
    get_studio_code_matrix,
    propagate_studio_mutation,
    studio_for_node,
)
from app.services.governance.models import (
    CodeCoverageRecord,
    DependencyImpactRecord,
    DesignReadinessLiteral,
    GovernanceReport,
    IndependentVerificationResult,
    StrictModel,
    StudioLiteral,
)

router = APIRouter(prefix="/api/projects/{project_id}/studios", tags=["studios"])

Studio2DViewKind = Literal[
    "plan",
    "section",
    "elevation",
    "bmd_sfd",
    "shell_contour",
    "sld",
    "riser",
    "thermal_profile",
    "alignment_profile",
    "cross_section",
    "mass_haul",
    "geotech_mesh",
    "dag_graph",
]

_VIEW_KIND_MAP: dict[str, Studio2DViewKind] = {
    "plan": "plan",
    "floor_plan": "plan",
    "section": "section",
    "connection_detail": "section",
    "elevation": "elevation",
    "bmd_sfd": "bmd_sfd",
    "modal_profile": "bmd_sfd",
    "moving_load_envelope": "bmd_sfd",
    "thermal_profile": "thermal_profile",
    "load_curve": "thermal_profile",
    "sld": "sld",
    "riser": "riser",
    "hgl_egl": "riser",
    "alignment_profile": "alignment_profile",
    "cross_section": "cross_section",
    "mass_haul": "mass_haul",
    "geotech_mesh": "geotech_mesh",
    "shell_contour": "shell_contour",
    "thermal_slice": "plan",
    "cfd_contour": "plan",
    "slope_stability": "geotech_mesh",
    "seepage": "geotech_mesh",
    "dag_graph": "dag_graph",
}


def _reject_non_finite_nested(value: Any, path: str = "value") -> Any:
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"{path} contains non-finite float ({value!r}); NaN and Inf are forbidden.")
        return value
    if isinstance(value, dict):
        return {k: _reject_non_finite_nested(v, f"{path}.{k}") for k, v in value.items()}
    if isinstance(value, list):
        return [_reject_non_finite_nested(v, f"{path}[{i}]") for i, v in enumerate(value)]
    if isinstance(value, tuple):
        return tuple(_reject_non_finite_nested(v, f"{path}[{i}]") for i, v in enumerate(value))
    return value


# ==============================================================================
# Strict Request / Response Schemas (SPEC.md §3.3 & §3.4)
# ==============================================================================
class Studio2DViewPayload(StrictModel):
    view_id: str
    studio_id: StudioLiteral
    kind: Studio2DViewKind
    title: str
    units: str = "m"
    coord_system: Literal["y_up", "y_down"] = "y_down"
    bounds: tuple[float, float, float, float] = (0.0, 0.0, 100.0, 100.0)
    svg: str | None = None
    layers: list[dict[str, Any]] | None = None
    graph: dict[str, Any] | None = None
    series: list[dict[str, Any]] | None = None
    scalar_grid: dict[str, Any] | None = None


class StudioScheduleColumn(StrictModel):
    key: str
    label: str
    unit: str | None = None
    numeric: bool | None = None


class StudioSchedulePayload(StrictModel):
    schedule_id: str
    studio_id: StudioLiteral
    title: str
    columns: list[StudioScheduleColumn]
    rows: list[dict[str, Any]]


class StudioManifestItem(StrictModel):
    studio_id: StudioLiteral
    label: str
    description: str
    default_viewport_engine: Literal["cad3d", "cesium"]
    supported_2d_views: list[Studio2DViewKind]
    available_jurisdictions: list[str]
    code_coverage: list[CodeCoverageRecord]


class StudioManifestResponse(StrictModel):
    project_id: int
    default_studio: StudioLiteral
    studios: list[StudioManifestItem]
    dag_nodes: list[dict[str, Any]]
    dag_edges: list[tuple[str, str]]
    dirty_dag_nodes: list[str]
    latest_revision_id: int | None


class StudioRunRequest(StrictModel):
    jurisdiction: Literal["IN", "US", "EU", "UK"] = "IN"
    prompt: str = Field(default="", max_length=2000)
    parameters: dict[str, Any] = Field(default_factory=dict)
    persist_revision: bool = True
    scenario_id: int | None = Field(default=None, gt=0)
    confirmed_inputs: list[str] = Field(default_factory=list)
    attachment_ids: list[str] = Field(default_factory=list)
    target: Literal["working_model", "federated"] = "federated"
    merge_mode: Literal["replace_all", "federate_part"] | None = None
    zone_id: str | None = None
    part_id: str | None = None

    @field_validator("parameters", mode="after")
    @classmethod
    def _validate_parameters_finite(cls, v: dict[str, Any]) -> dict[str, Any]:
        return _reject_non_finite_nested(v, "parameters")


class StudioRunPayload(StrictModel):
    studio_id: StudioLiteral
    project_id: int
    scenario_id: int | None = None
    revision_id: int | None
    revision_number: int | None = None
    etag: str | None = None
    jurisdiction: str
    solver_backend: str
    geometry_backend: str | None = None
    readiness_state: DesignReadinessLiteral
    readiness_blockers: list[str]
    compliance_claim_allowed: bool
    independent_verification: IndependentVerificationResult
    bim_qa: dict[str, Any]
    governance: GovernanceReport
    owner_summary: dict[str, Any]
    engineer_deliverables: dict[str, Any]
    metrics: dict[str, Any]
    overlays: dict[str, Any]
    views_2d: list[Studio2DViewPayload]
    schedules: list[StudioSchedulePayload]
    dirty_dag_nodes: list[str]
    document: dict[str, Any] | None = None


class PropagateMutationRequest(StrictModel):
    trigger_node: str = Field(min_length=1, max_length=120)
    state: dict[str, Any] = Field(default_factory=dict)
    recalculate: bool = True

    @field_validator("state", mode="after")
    @classmethod
    def _validate_state_finite(cls, v: dict[str, Any]) -> dict[str, Any]:
        return _reject_non_finite_nested(v, "state")


class PropagateMutationResponse(StrictModel):
    trigger_node: str
    trigger_studio: StudioLiteral
    dirty_nodes: list[str]
    affected_studios: list[StudioLiteral]
    recalculated_nodes: list[str]
    records: list[DependencyImpactRecord]


# ==============================================================================
# Normalization & Persistence Helpers
# ==============================================================================
def normalize_2d_view(raw: dict[str, Any], studio_id: StudioLiteral, index: int = 0) -> Studio2DViewPayload:
    raw_kind = str(raw.get("kind") or "plan").strip().lower()
    kind: Studio2DViewKind = _VIEW_KIND_MAP.get(raw_kind, "plan")
    raw_bounds = raw.get("bounds")
    if isinstance(raw_bounds, (list, tuple)) and len(raw_bounds) == 4:
        bounds = (float(raw_bounds[0]), float(raw_bounds[1]), float(raw_bounds[2]), float(raw_bounds[3]))
    else:
        bounds = (0.0, 0.0, 100.0, 100.0)
    raw_coord_system = str(raw.get("coord_system") or "y_down").strip().lower()
    coord_system: Literal["y_up", "y_down"] = "y_up" if raw_coord_system == "y_up" else "y_down"
    return Studio2DViewPayload(
        view_id=str(raw.get("view_id") or f"{studio_id}-view-{index + 1}"),
        studio_id=studio_id,
        kind=kind,
        title=str(raw.get("title") or f"{studio_id.title()} 2D Sheet {index + 1}"),
        units=str(raw.get("units") or "m"),
        coord_system=coord_system,
        bounds=bounds,
        svg=raw.get("svg"),
        layers=list(raw["layers"]) if isinstance(raw.get("layers"), list) else None,
        graph=dict(raw["graph"]) if isinstance(raw.get("graph"), dict) else None,
        series=list(raw["series"]) if isinstance(raw.get("series"), list) else None,
        scalar_grid=dict(raw["scalar_grid"]) if isinstance(raw.get("scalar_grid"), dict) else None,
    )


def normalize_schedule(raw: dict[str, Any], studio_id: StudioLiteral, index: int = 0) -> StudioSchedulePayload:
    cols = [
        StudioScheduleColumn(
            key=str(c.get("key") or f"col_{idx}"),
            label=str(c.get("label") or c.get("key") or f"Col {idx}"),
            unit=str(c["unit"]) if c.get("unit") is not None else None,
            numeric=bool(c["numeric"]) if c.get("numeric") is not None else None,
        )
        for idx, c in enumerate(raw.get("columns") or [])
        if isinstance(c, dict)
    ]
    rows: list[dict[str, Any]] = []
    for r in raw.get("rows") or []:
        if isinstance(r, dict):
            clean_row: dict[str, Any] = {}
            for k, v in r.items():
                if isinstance(v, (str, int, float, bool)) or v is None:
                    clean_row[str(k)] = v
                else:
                    clean_row[str(k)] = str(v)
            rows.append(clean_row)
    return StudioSchedulePayload(
        schedule_id=str(raw.get("schedule_id") or f"{studio_id}_schedule_{index + 1}"),
        studio_id=studio_id,
        title=str(raw.get("title") or f"{studio_id.title()} Schedule {index + 1}"),
        columns=cols,
        rows=rows,
    )


def _project_site_context(project: Project) -> dict[str, Any]:
    return {
        "location_name": getattr(project, "location_name", None),
        "center_lat": getattr(project, "center_lat", None),
        "center_lng": getattr(project, "center_lng", None),
        "boundary_geojson": getattr(project, "boundary_geojson", None),
        "alignment_geojson": getattr(project, "alignment_geojson", None),
    }


def _latest_revision(db: Session, project_id: int) -> ModelRevision | None:
    return (
        db.query(ModelRevision)
        .filter_by(project_id=project_id)
        .order_by(ModelRevision.id.desc())
        .first()
    )


def _compute_quantity_totals(document: dict[str, Any]) -> dict[str, float]:
    conc_m3 = 0.0
    steel_kg = 0.0
    pipe_len_m = 0.0
    asphalt_m3 = 0.0
    for comp in document.get("components") or []:
        u = comp.get("universal") or {}
        qty = u.get("quantities") or {}
        mat_fam = str((u.get("material") or {}).get("family") or comp.get("material_family") or "").lower()
        cat = str(comp.get("category") or "").lower()
        vol = float(qty.get("volume_m3") or 0.0)
        mass = float(qty.get("mass_kg") or 0.0)
        ln = float(qty.get("length_m") or 0.0)
        if "concrete" in mat_fam:
            conc_m3 += vol
        elif "steel" in mat_fam:
            steel_kg += mass
        elif "asphalt" in mat_fam:
            asphalt_m3 += vol
        if "pipe" in cat or "piping" in cat or "fire" in cat:
            pipe_len_m += ln
    return {
        "concrete_m3": round(conc_m3, 3),
        "steel_kg": round(steel_kg, 2),
        "pipe_length_m": round(pipe_len_m, 2),
        "asphalt_m3": round(asphalt_m3, 3),
    }


_STUDIO_TRIGGER_NODES: dict[StudioLiteral, str] = {
    "architecture": "arch_spatial_program_and_massing",
    "structural": "frame_topology_and_2nd_order_analysis",
    "mepf": "mepf_thermal_loads_hap",
    "civil": "civil_alignment_and_corridor",
}


def execute_studio_run_and_persist(
    *,
    db: Session,
    project: Project,
    user_id: int,
    studio_id: StudioLiteral,
    jurisdiction: Literal["IN", "US", "EU", "UK"] = "IN",
    prompt: str = "",
    parameters: dict[str, Any] | None = None,
    persist_revision: bool = True,
    scenario_id: int | None = None,
    confirmed_inputs: list[str] | None = None,
    attachment_ids: list[str] | None = None,
    ingested_artifacts: list[dict[str, Any]] | None = None,
    target: Literal["working_model", "federated"] = "federated",
    if_match: str | None = None,
    commit: bool = True,
    emit_event: bool = True,
) -> StudioRunPayload:
    """Shared deterministic execution & optional revision persistence for studios API & tools."""
    params = dict(parameters or {})
    for key in confirmed_inputs or []:
        params[key] = True
        if "soil" in key.lower():
            params["soil_confirmed"] = True
        if "setback" in key.lower():
            params["setbacks_confirmed"] = True
        if "utility" in key.lower():
            params["utility_confirmed"] = True
        if "geotech" in key.lower():
            params["geotech_confirmed"] = True

    resolved_artifacts: list[dict[str, Any]] = []
    seen_art_keys: set[str] = set()
    if attachment_ids:
        try:
            summaries = get_attachments_for_user(
                list(attachment_ids),
                user_id=user_id,
                project_id=project.id,
            )
        except AttachmentNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except AttachmentAccessError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        for s in summaries:
            dump = s.model_dump(mode="json")
            key = str(dump.get("attachment_id") or dump.get("sha256") or "")
            if key:
                seen_art_keys.add(key)
            resolved_artifacts.append(dump)
    for art in ingested_artifacts or []:
        if not isinstance(art, dict):
            continue
        key = str(art.get("attachment_id") or art.get("sha256") or "")
        if key and key in seen_art_keys:
            continue
        if key:
            seen_art_keys.add(key)
        resolved_artifacts.append(art)

    prev_rev = _latest_revision(db, project.id)
    upstream_context = build_upstream_context_from_document(
        prev_rev.document_json if (prev_rev and isinstance(prev_rev.document_json, dict)) else None
    )

    try:
        res = run_studio_pipeline(
            studio_id=studio_id,
            prompt=prompt or f"Design {studio_id} model for {project.name}",
            jurisdiction=jurisdiction,
            site_context=_project_site_context(project),
            parameters=params,
            ingested_artifacts=resolved_artifacts or None,
            upstream_context=upstream_context or None,
            project_id=project.id,
        )
    except (ValidationError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    gov: GovernanceReport = res["governance"]
    qa_gate: dict[str, Any] = res["qa_gate"]
    owner_dict = res["owner_summary"].model_dump(mode="json")
    eng_dict = res["engineer_deliverables"].model_dump(mode="json")

    # Enforce zero-jargon invariant explicitly at API boundary
    lint_res = lint_plain_english(
        " ".join(
            str(owner_dict.get(k) or "")
            for k in ("title", "plain_english_overview", "dimensions_summary", "safety_status_plain", "signoff_notice")
        )
    )
    if not lint_res.passed:
        raise ValueError(f"OwnerSummary failed plain-English jargon lint: {lint_res.violations}")

    views_2d = [normalize_2d_view(v, studio_id, idx) for idx, v in enumerate(res["views_2d"])]
    schedules = [normalize_schedule(s, studio_id, idx) for idx, s in enumerate(res["schedules"])]

    # Add MEPF SLD / CFD overlays or structural/arch metrics cleanly
    studio_meta = dict(res.get("studio_metadata") or {})
    overlays: dict[str, Any] = {}
    if studio_meta.get("sld_graph"):
        overlays["sld_graph"] = studio_meta["sld_graph"]
    if studio_meta.get("cfd_overlays"):
        overlays["cfd_overlays"] = studio_meta["cfd_overlays"]

    prev_meta = dict((prev_rev.document_json or {}).get("metadata") or {}) if (prev_rev and isinstance(prev_rev.document_json, dict)) else {}
    prev_studios = copy.deepcopy(prev_meta.get("studios") or {})
    prev_dirty = [n for n in (prev_meta.get("dirty_dag_nodes") or []) if studio_for_node(n) != studio_id]
    trigger_node = _STUDIO_TRIGGER_NODES[studio_id]
    downstream_other = [
        n
        for n in MULTIDISCIPLINE_DEPENDENCY_GRAPH.downstream_nodes(trigger_node, include_trigger=False)
        if studio_for_node(n) != studio_id and studio_for_node(n) in prev_studios
    ]
    dirty_nodes = list(dict.fromkeys([*prev_dirty, *downstream_other]))

    doc = copy.deepcopy(res["document"])
    for comp in doc.get("components") or []:
        if isinstance(comp, dict) and "visible" not in comp:
            comp["visible"] = True
    doc = attach_governance_metadata(doc, gov)
    doc_meta = doc.setdefault("metadata", {})
    doc_meta["bim_qa"] = qa_gate
    doc_meta["cde_state"] = "WIP"
    doc_meta["cde_suitability"] = "S0"
    doc_meta["dirty_dag_nodes"] = dirty_nodes

    studio_snapshot: dict[str, Any] = {
        "studio_id": studio_id,
        "jurisdiction": res["jurisdiction"],
        "readiness_state": gov.readiness_state,
        "readiness_blockers": list(gov.readiness_blockers),
        "compliance_claim_allowed": gov.compliance_claim_allowed,
        "metrics": dict(eng_dict.get("key_metrics") or {}),
        "owner_summary": owner_dict,
        "engineer_deliverables": eng_dict,
        "views_2d": [v.model_dump(mode="json") for v in views_2d],
        "schedules": [s.model_dump(mode="json") for s in schedules],
        "dirty_dag_nodes": dirty_nodes,
    }
    for snap_key in (
        "footprint_width_m",
        "footprint_depth_m",
        "num_storeys",
        "floor_to_floor_m",
        "target_wwr",
        "u_value_w_m2k",
        "rooms",
        "beam_soffit_z",
        "storey_height_m",
        "soil_sbc_kpa",
        "water_table_m",
        "strata_profile",
        "foundation_recommendation",
        "foundation_system",
        "foundation_variant_id",
        "source_sha256s",
        "ingested_attachment_ids",
    ):
        if snap_key in studio_meta:
            studio_snapshot[snap_key] = studio_meta[snap_key]
    if studio_id == "civil" and studio_meta.get("alignment_spec"):
        studio_snapshot["alignment_spec"] = studio_meta["alignment_spec"]

    studios_map = {k: v for k, v in prev_studios.items() if k != studio_id}
    studios_map[studio_id] = studio_snapshot
    doc_meta["studios"] = studios_map

    saved_rev_id: int | None = prev_rev.id if prev_rev else None
    saved_scenario_id: int | None = prev_rev.design_scenario_id if prev_rev else None
    saved_rev_number: int | None = prev_rev.revision_number if prev_rev else None
    saved_etag: str | None = None
    effective_persist = bool(persist_revision and target == "federated")
    if effective_persist:
        target_scenario: DesignScenario | None = None
        if scenario_id is not None:
            cand_scen = db.get(DesignScenario, scenario_id)
            if cand_scen is not None and cand_scen.project_id == project.id:
                target_scenario = cand_scen
                target_scenario.design_output_json = {
                    **(target_scenario.design_output_json or {}),
                    "metrics": studio_snapshot["metrics"],
                    "readiness_state": gov.readiness_state,
                    "active_studio": studio_id,
                }
                target_scenario.assumptions_json = list(gov.assumed_inputs)
                target_scenario.status = "ready"

        if target_scenario is None:
            target_scenario = DesignScenario(
                project_id=project.id,
                name=f"{studio_id.title()} Studio Run ({jurisdiction})",
                input_parameters_json={"studio_id": studio_id, "jurisdiction": jurisdiction, "prompt": prompt, "parameters": params},
                design_output_json={"metrics": studio_snapshot["metrics"], "readiness_state": gov.readiness_state, "active_studio": studio_id},
                assumptions_json=list(gov.assumed_inputs),
                status="ready",
            )
            db.add(target_scenario)
            db.flush()

        from app.services.pipeline.command_service import ProjectCommandService

        doc["schema_version"] = 1
        doc["project_id"] = project.id
        doc["scenario_id"] = target_scenario.id
        doc["project_type"] = project.project_type
        doc.setdefault("units", getattr(project, "units", None) or "metric")
        doc.setdefault(
            "origin",
            {
                "lng": float(getattr(project, "origin_lng", None) if getattr(project, "origin_lng", None) is not None else (getattr(project, "center_lng", None) or 0.0)),
                "lat": float(getattr(project, "origin_lat", None) if getattr(project, "origin_lat", None) is not None else (getattr(project, "center_lat", None) or 0.0)),
                "elevation_m": float(getattr(project, "offset_h_m", None) or 0.0),
                "heading_deg": 0.0,
            },
        )

        def _after_studio_flush(rev: ModelRevision, flushed_doc: dict[str, Any]) -> None:
            placement = ModelPlacement(
                project_id=project.id,
                model_revision_id=rev.id,
                placement_mode="GROUND_RELATIVE",
                height_reference="TERRAIN",
                placement_state="UNPLACED",
                anchor_longitude=float(getattr(project, "center_lng", None) or 0.0),
                anchor_latitude=float(getattr(project, "center_lat", None) or 0.0),
                local_transform_json={},
            )
            db.add(placement)

            qtots = _compute_quantity_totals(flushed_doc)
            q_row = QuantityEstimate(
                design_scenario_id=target_scenario.id,
                model_revision_id=rev.id,
                concrete_m3=qtots["concrete_m3"],
                steel_kg=qtots["steel_kg"],
                pipe_length_m=qtots["pipe_length_m"],
                asphalt_m3=qtots["asphalt_m3"],
                line_items_json=[r.model_dump(mode="json") for r in (res["engineer_deliverables"].piece_mark_bom or [])],
            )
            db.add(q_row)

            audit = AuditLog(
                user_id=user_id,
                project_id=project.id,
                action=f"studio.{studio_id}.run",
                entity_type="model_revision",
                entity_id=str(rev.id),
                metadata_json={
                    "studio_id": studio_id,
                    "jurisdiction": jurisdiction,
                    "readiness_state": gov.readiness_state,
                    "qa_passed": bool(qa_gate.get("passed")),
                    "cde_state": "WIP",
                    "cde_suitability": "S0",
                },
            )
            db.add(audit)

        commit_res = ProjectCommandService().commit_external_revision(
            db,
            project_id=project.id,
            scenario_id=target_scenario.id,
            actor_id=user_id,
            document=doc,
            source="studio_pipeline",
            action=f"studio_{studio_id}_run",
            event_type="studio.run_completed",
            prompt=prompt or None,
            studio_id=studio_id,
            min_role="editor",
            allow_in_collaborative_mode=False,
            validate_doc=False,
            bim_qa_mode="warn",
            after_flush_hook=_after_studio_flush,
            commit=commit,
            emit_event=emit_event,
        )
        rev = commit_res.revision
        db.refresh(rev)
        saved_rev_id = rev.id
        saved_scenario_id = target_scenario.id
        saved_rev_number = rev.revision_number
        saved_etag = commit_res.etag
    elif persist_revision and target == "working_model":
        from datetime import datetime, timezone
        from app.services.assistant.storage import lock_project
        from app.services.studios.federated_bim_service import (
            FederatedBimService,
            _canonical_sha256,
            _emit_project_event,
            _require_if_match,
            _stamp_component_ownership,
            classify_component_owner,
            make_working_etag,
        )

        lock_project(db, project.id)
        fed_svc = FederatedBimService()
        wm = fed_svc.get_or_init_working_model(db, project.id, studio_id, user_id=user_id)
        if if_match is not None:
            _require_if_match(if_match, wm.working_etag, changed_scope=f"studio:{studio_id}:working_model")
        all_generated_comps = list(doc.get("components") or [])
        studio_comps = [
            _stamp_component_ownership(c, studio_id, idx)
            for idx, c in enumerate(all_generated_comps)
            if isinstance(c, dict) and classify_component_owner(c) == studio_id
        ]
        if not studio_comps and all_generated_comps:
            studio_comps = [
                _stamp_component_ownership(c, studio_id, idx)
                for idx, c in enumerate(all_generated_comps)
                if isinstance(c, dict)
            ]
        prev_auth = wm.authoritative_doc_json if isinstance(wm.authoritative_doc_json, dict) else {}
        auth_doc = {
            "components": studio_comps,
            "studio_parameters": {**(prev_auth.get("studio_parameters") or {}), **dict(params or {})},
            "studio_snapshot": studio_snapshot,
            "metadata": {"studio_id": studio_id},
        }
        new_rev_num = int(wm.working_revision_number or 1) + 1
        new_sha = _canonical_sha256(auth_doc)
        new_etag = make_working_etag(studio_id, new_rev_num, new_sha)
        wm.authoritative_doc_json = auth_doc
        wm.analysis_snapshot_json = {
            "studio_id": studio_id,
            "metrics": dict(studio_snapshot.get("metrics") or {}),
            "readiness_state": gov.readiness_state,
            "qa_passed": bool(qa_gate.get("passed")),
            "schedules": [s.model_dump(mode="json") if hasattr(s, "model_dump") else s for s in (res.get("schedules") or [])],
            "owner_summary": owner_dict,
            "engineer_deliverables": eng_dict,
            "alignment_spec": studio_meta.get("alignment_spec"),
            "studio_metadata": studio_meta,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        wm.working_revision_number = new_rev_num
        wm.working_doc_sha256 = new_sha
        wm.working_etag = new_etag
        wm.status = "draft"
        wm.updated_by = user_id
        wm.updated_at = datetime.now(timezone.utc)
        if emit_event:
            _emit_project_event(
                db,
                project_id=project.id,
                event_type="studio.draft_saved",
                actor_id=user_id,
                studio_id=studio_id,
                etag=new_etag,
                payload={
                    "studio_id": studio_id,
                    "working_revision_number": new_rev_num,
                    "component_count": len(studio_comps),
                    "source": "studio_run_working_model",
                },
                default_collaborative_mode=False,
            )
        if commit:
            db.commit()
            db.refresh(wm)
        else:
            db.flush()
        saved_etag = wm.working_etag

    ver_res = gov.independent_verification or IndependentVerificationResult(
        verifier_id=f"{studio_id}-verifier",
        verifier_version="1.0.0",
        passed=False,
        global_equilibrium_residual_kn=0.0,
        deltas=[],
        blockers=["Verification unavailable"],
    )

    return StudioRunPayload(
        studio_id=studio_id,
        project_id=project.id,
        scenario_id=saved_scenario_id,
        revision_id=saved_rev_id,
        revision_number=saved_rev_number,
        etag=saved_etag,
        jurisdiction=res["jurisdiction"],
        solver_backend=f"struvocivil-{studio_id}-deterministic",
        geometry_backend="cad3d",
        readiness_state=gov.readiness_state,
        readiness_blockers=list(gov.readiness_blockers),
        compliance_claim_allowed=gov.compliance_claim_allowed,
        independent_verification=ver_res,
        bim_qa=qa_gate,
        governance=gov,
        owner_summary=owner_dict,
        engineer_deliverables=eng_dict,
        metrics=dict(eng_dict.get("key_metrics") or {}),
        overlays=overlays,
        views_2d=views_2d,
        schedules=schedules,
        dirty_dag_nodes=dirty_nodes,
        document={
            "schema_version": doc.get("schema_version", "1.0"),
            "units": doc.get("units", "m"),
            "component_count": len(doc.get("components") or []),
            "studio_id": studio_id,
            "cde_state": "WIP",
            "cde_suitability": "S0",
        },
    )


# ==============================================================================
# API Endpoints (order ensures static paths precede /{studio_id}/...)
# ==============================================================================
@router.get("/manifest", response_model=StudioManifestResponse)
def get_studio_manifest(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> StudioManifestResponse:
    project, _, _ = require_project_access(db, project_id, current_user.id, min_role="viewer")
    ptype = str(getattr(project, "project_type", "") or "").strip().lower()
    if ptype in (
        "road", "highway", "railway", "rail", "bridge", "flyover",
        "interchange", "tunnel", "dam", "culvert", "retaining_wall",
        "solar_farm", "civil", "corridor", "drainage", "geotech",
    ):
        default_studio: StudioLiteral = "civil"
    elif ptype in ("substation", "pipeline", "wastewater", "mepf", "mep", "hvac", "electrical", "plumbing"):
        default_studio = "mepf"
    elif ptype in ("steel", "steel_shed", "warehouse", "industrial", "truss", "structural", "tower_frame"):
        default_studio = "structural"
    else:
        default_studio = "architecture"
    from app.db.models import ProjectEvent
    rev = _latest_revision(db, project.id)
    rev_meta = dict((rev.document_json or {}).get("metadata") or {}) if (rev and isinstance(rev.document_json, dict)) else {}
    dirty_nodes = list(rev_meta.get("dirty_dag_nodes") or [])
    latest_dag_ev = (
        db.query(ProjectEvent)
        .filter(ProjectEvent.project_id == project.id, ProjectEvent.event_type == "dag.propagated")
        .order_by(ProjectEvent.sequence.desc())
        .first()
    )
    if latest_dag_ev is not None and isinstance(latest_dag_ev.payload_json, dict):
        if rev is None or latest_dag_ev.revision_id == rev.id or latest_dag_ev.revision_id is None:
            dirty_nodes = list(latest_dag_ev.payload_json.get("dirty_nodes") or [])

    studio_defs: list[tuple[StudioLiteral, str, str, Literal["cad3d", "cesium"], list[Studio2DViewKind]]] = [
        (
            "architecture",
            "Architecture Studio",
            "Parametric rooms, walls/openings, daylight, egress, thermal envelope & 2D architectural sheets.",
            "cad3d",
            ["plan", "section", "elevation", "dag_graph"],
        ),
        (
            "structural",
            "Structural Studio",
            "RCC/Steel 3D frames, Mindlin-Reissner plate/mat FEA, modal response spectrum & foundation design.",
            "cad3d",
            ["bmd_sfd", "shell_contour", "plan", "section", "dag_graph"],
        ),
        (
            "mepf",
            "MEPF Studio",
            "Carrier HAP thermal loads, ductwork, hydronic/fire hydraulics, ETAP SLD & indoor CFD comfort.",
            "cad3d",
            ["sld", "riser", "thermal_profile", "plan", "dag_graph"],
        ),
        (
            "civil",
            "Civil & Geotech Infra Studio",
            "Clothoid alignments, prismoidal earthworks, stormwater HGL/EGL, bridges, rail & Plaxis-grade geotech.",
            "cesium",
            ["alignment_profile", "cross_section", "mass_haul", "geotech_mesh", "riser", "plan", "dag_graph"],
        ),
    ]

    studios = [
        StudioManifestItem(
            studio_id=sid,
            label=label,
            description=desc,
            default_viewport_engine=v_eng,
            supported_2d_views=views,
            available_jurisdictions=["IN", "US", "EU", "UK"],
            code_coverage=get_studio_code_matrix(sid, "IN"),
        )
        for sid, label, desc, v_eng, views in studio_defs
    ]

    dag_nodes = [
        {
            "node_id": nid,
            "studio": studio_for_node(nid),
            "parents": MULTIDISCIPLINE_DEPENDENCY_GRAPH.parents(nid),
            "children": MULTIDISCIPLINE_DEPENDENCY_GRAPH.children(nid),
        }
        for nid in MULTIDISCIPLINE_DEPENDENCY_GRAPH.nodes
    ]

    return StudioManifestResponse(
        project_id=project.id,
        default_studio=default_studio,
        studios=studios,
        dag_nodes=dag_nodes,
        dag_edges=list(MULTIDISCIPLINE_DAG_EDGES),
        dirty_dag_nodes=dirty_nodes,
        latest_revision_id=rev.id if rev else None,
    )


@router.post("/propagate", response_model=PropagateMutationResponse)
def propagate_mutation(
    project_id: int,
    payload: PropagateMutationRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> PropagateMutationResponse:
    project, _, _ = require_project_access(db, project_id, current_user.id, min_role="editor")
    from app.db.models import ProjectHead, StudioWorkingModel
    from app.services.governance.revalidation_orchestrator import RevalidationOrchestrator
    from app.services.pipeline.command_service import ProjectCommandService

    try:
        state = dict(payload.state or {})
        has_wm = (
            db.query(StudioWorkingModel.id)
            .filter(StudioWorkingModel.project_id == project.id)
            .first()
            is not None
        )
        head_row = db.get(ProjectHead, project.id)
        collab_mode = bool(head_row is not None and head_row.collaborative_mode)
        handlers = (
            RevalidationOrchestrator.build_dag_handlers(db, project.id, actor_id=current_user.id)
            if (payload.recalculate and (has_wm or collab_mode or bool(state)))
            else None
        )
        res = propagate_studio_mutation(payload.trigger_node, state, handlers=handlers)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    ProjectCommandService().record_dag_propagation(
        db,
        project_id=project.id,
        actor_id=current_user.id,
        trigger_node=res["trigger_node"],
        trigger_studio=res["trigger_studio"],
        dirty_nodes=list(res["dirty_nodes"]),
        affected_studios=list(res["affected_studios"]),
        recalculated_nodes=list(res["recalculated_nodes"]),
        commit=True,
    )

    return PropagateMutationResponse(
        trigger_node=res["trigger_node"],
        trigger_studio=res["trigger_studio"],
        dirty_nodes=list(res["dirty_nodes"]),
        affected_studios=list(res["affected_studios"]),
        recalculated_nodes=list(res["recalculated_nodes"]),
        records=list(res["records"]),
    )


@router.get("/civil/exports/landxml")
def export_civil_landxml(
    project_id: int,
    revision_id: int | None = None,
    draft_preview: bool = Query(default=False),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    project, _, _ = require_project_access(db, project_id, current_user.id, min_role="viewer")
    if revision_id is not None:
        rev = (
            db.query(ModelRevision)
            .filter(ModelRevision.project_id == project.id, ModelRevision.id == revision_id)
            .first()
        )
        if rev is None:
            raise HTTPException(
                status_code=404,
                detail=f"Model revision {revision_id} was not found for this project.",
            )
    else:
        rev = _latest_revision(db, project.id)
    alignment_spec: dict[str, Any] | None = None
    if rev and isinstance(rev.document_json, dict):
        meta = rev.document_json.get("metadata") or {}
        civ_snap = (meta.get("studios") or {}).get("civil") or {}
        alignment_spec = civ_snap.get("alignment_spec") or meta.get("alignment_spec")

    if isinstance(alignment_spec, dict) and alignment_spec.get("pis_xy_m"):
        align_req = CivilAlignmentRequest.model_validate(alignment_spec)
    elif revision_id is not None:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "NO_REVISION_ALIGNMENT",
                "message": f"Model revision {revision_id} does not contain a saved civil alignment_spec.",
            },
        )
    elif getattr(project, "alignment_geojson", None):
        pis = _extract_pis_from_inputs({}, {"alignment_geojson": project.alignment_geojson})
        align_req = CivilAlignmentRequest(
            alignment_name=f"{project.name[:40]}-CL",
            pis_xy_m=pis,
        )
    else:
        raise HTTPException(
            status_code=404,
            detail="No civil alignment has been generated or saved for this project yet.",
        )

    import hashlib
    from app.services.governance.export_readiness_gate import ExportReadinessGate
    from app.services.private_publication import document_digest, generated_enabled, generated_export, record_local_export_receipt

    _, gate_mode = ExportReadinessGate.enforce_export_gate(
        db,
        project.id,
        revision_id=rev.id if rev is not None else None,
        draft_preview=draft_preview,
        preview_allowed=True,
    )

    xml_str = export_landxml_12(ClothoidAlignment(align_req))
    xml_bytes = xml_str.encode("utf-8") if isinstance(xml_str, str) else bytes(xml_str)
    headers: dict[str, str] = {
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
        "Content-Disposition": "attachment; filename=alignment-landxml.xml",
        "X-Struvo-Project-Id": str(project.id),
        "X-Struvo-Report-Mode": gate_mode,
    }
    if gate_mode == "preliminary_preview":
        headers["X-Struvo-Preliminary-Stamp"] = "PRELIMINARY - NOT FOR CONSTRUCTION"
    if rev is not None:
        digest = document_digest(rev)
        receipt = None
        if generated_enabled():
            from app.api.routes.files import private_store
            receipt, xml_bytes = generated_export(
                db, current_user.id, project.id, rev.design_scenario_id, rev.id, "landxml", digest,
                lambda: xml_bytes, private_store(), filename_override="alignment_landxml.xml", media_type="application/xml",
            )
        else:
            receipt = record_local_export_receipt(
                db,
                project_id=project.id,
                scenario_id=rev.design_scenario_id,
                revision_id=rev.id,
                revision_number=int(rev.revision_number),
                kind="landxml",
                digest=digest,
                data=xml_bytes,
                media_type="application/xml",
                filename="alignment_landxml.xml",
            )
        headers["X-Struvo-Document-SHA256"] = digest
        headers["X-Struvo-Revision-Id"] = str(rev.id)
        headers["X-Struvo-Scenario-Id"] = str(rev.design_scenario_id)
        if receipt is not None:
            headers["X-Struvo-File-Id"] = str(receipt.id)
            headers["Content-Location"] = receipt.file_url
    headers["X-Struvo-File-SHA256"] = hashlib.sha256(xml_bytes).hexdigest()
    return Response(
        content=xml_bytes,
        media_type="application/xml",
        headers=headers,
    )


@router.get("/civil/exports/alignment.ifc")
def export_civil_alignment_ifc(
    project_id: int,
    revision_id: int | None = None,
    draft_preview: bool = Query(default=False),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    project, _, _ = require_project_access(db, project_id, current_user.id, min_role="viewer")
    if revision_id is not None:
        rev = (
            db.query(ModelRevision)
            .filter(ModelRevision.project_id == project.id, ModelRevision.id == revision_id)
            .first()
        )
        if rev is None:
            raise HTTPException(
                status_code=404,
                detail=f"Model revision {revision_id} was not found for this project.",
            )
    else:
        rev = _latest_revision(db, project.id)
    alignment_spec: dict[str, Any] | None = None
    if rev and isinstance(rev.document_json, dict):
        meta = rev.document_json.get("metadata") or {}
        civ_snap = (meta.get("studios") or {}).get("civil") or {}
        alignment_spec = civ_snap.get("alignment_spec") or meta.get("alignment_spec")

    if isinstance(alignment_spec, dict) and alignment_spec.get("pis_xy_m"):
        align_req = CivilAlignmentRequest.model_validate(alignment_spec)
    elif revision_id is not None:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "NO_REVISION_ALIGNMENT",
                "message": f"Model revision {revision_id} does not contain a saved civil alignment_spec.",
            },
        )
    elif getattr(project, "alignment_geojson", None):
        pis = _extract_pis_from_inputs({}, {"alignment_geojson": project.alignment_geojson})
        align_req = CivilAlignmentRequest(
            alignment_name=f"{project.name[:40]}-CL",
            pis_xy_m=pis,
        )
    else:
        raise HTTPException(
            status_code=404,
            detail="No civil alignment has been generated or saved for this project yet.",
        )

    import hashlib
    from app.services.governance.export_readiness_gate import ExportReadinessGate
    from app.services.private_publication import document_digest, generated_enabled, generated_export, record_local_export_receipt

    _, gate_mode = ExportReadinessGate.enforce_export_gate(
        db,
        project.id,
        revision_id=rev.id if rev is not None else None,
        draft_preview=draft_preview,
        preview_allowed=True,
    )

    ifc_str = export_ifc4x3_alignment(ClothoidAlignment(align_req))
    ifc_bytes = ifc_str.encode("utf-8") if isinstance(ifc_str, str) else bytes(ifc_str)
    headers: dict[str, str] = {
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
        "Content-Disposition": "attachment; filename=alignment-ifc4x3.ifc",
        "X-Struvo-Project-Id": str(project.id),
        "X-Struvo-Report-Mode": gate_mode,
    }
    if gate_mode == "preliminary_preview":
        headers["X-Struvo-Preliminary-Stamp"] = "PRELIMINARY - NOT FOR CONSTRUCTION"
    if rev is not None:
        digest = document_digest(rev)
        receipt = None
        if generated_enabled():
            from app.api.routes.files import private_store
            receipt, ifc_bytes = generated_export(
                db, current_user.id, project.id, rev.design_scenario_id, rev.id, "ifc", digest,
                lambda: ifc_bytes, private_store(), filename_override="alignment_ifc4x3.ifc", media_type="application/x-step",
            )
        else:
            receipt = record_local_export_receipt(
                db,
                project_id=project.id,
                scenario_id=rev.design_scenario_id,
                revision_id=rev.id,
                revision_number=int(rev.revision_number),
                kind="ifc",
                digest=digest,
                data=ifc_bytes,
                media_type="application/x-step",
                filename="alignment_ifc4x3.ifc",
            )
        headers["X-Struvo-Document-SHA256"] = digest
        headers["X-Struvo-Revision-Id"] = str(rev.id)
        headers["X-Struvo-Scenario-Id"] = str(rev.design_scenario_id)
        if receipt is not None:
            headers["X-Struvo-File-Id"] = str(receipt.id)
            headers["Content-Location"] = receipt.file_url
    headers["X-Struvo-File-SHA256"] = hashlib.sha256(ifc_bytes).hexdigest()
    return Response(
        content=ifc_bytes,
        media_type="application/x-step",
        headers=headers,
    )


# ==============================================================================
# Thin Architecture 2D CAD Aliases (/api/projects/{id}/studios/architecture/cad2d/*)
# ==============================================================================
from app.api.routes import cad2d as _cad2d_routes


@router.get("/architecture/cad2d/document")
def alias_arch_cad2d_document(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return _cad2d_routes.get_cad2d_document(project_id=project_id, db=db, current_user=current_user)


@router.post("/architecture/cad2d/commands")
def alias_arch_cad2d_commands(
    project_id: int,
    req: _cad2d_routes.CadCommandsRequest,
    if_match: str | None = Header(default=None),
    idempotency_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return _cad2d_routes.post_cad2d_commands(
        project_id=project_id,
        req=req,
        if_match=if_match,
        idempotency_key=idempotency_key,
        db=db,
        current_user=current_user,
    )


@router.post("/architecture/cad2d/checkpoint")
def alias_arch_cad2d_checkpoint(
    project_id: int,
    req: _cad2d_routes.CadCheckpointRequest | None = Body(default=None),
    if_match: str | None = Header(default=None),
    idempotency_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return _cad2d_routes.post_cad2d_checkpoint(
        project_id=project_id,
        req=req,
        if_match=if_match,
        idempotency_key=idempotency_key,
        db=db,
        current_user=current_user,
    )


@router.post("/architecture/cad2d/undo")
def alias_arch_cad2d_undo(
    project_id: int,
    req: _cad2d_routes.CadHistoryActionRequest | None = Body(default=None),
    if_match: str | None = Header(default=None),
    idempotency_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return _cad2d_routes.post_cad2d_undo(
        project_id=project_id,
        req=req,
        if_match=if_match,
        idempotency_key=idempotency_key,
        db=db,
        current_user=current_user,
    )


@router.post("/architecture/cad2d/redo")
def alias_arch_cad2d_redo(
    project_id: int,
    req: _cad2d_routes.CadHistoryActionRequest | None = Body(default=None),
    if_match: str | None = Header(default=None),
    idempotency_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return _cad2d_routes.post_cad2d_redo(
        project_id=project_id,
        req=req,
        if_match=if_match,
        idempotency_key=idempotency_key,
        db=db,
        current_user=current_user,
    )


@router.post("/architecture/cad2d/reconcile-head")
def alias_arch_cad2d_reconcile_head(
    project_id: int,
    req: _cad2d_routes.CadReconcileHeadRequest,
    if_match: str | None = Header(default=None),
    idempotency_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return _cad2d_routes.post_cad2d_reconcile_head(
        project_id=project_id,
        req=req,
        if_match=if_match,
        idempotency_key=idempotency_key,
        db=db,
        current_user=current_user,
    )


@router.post("/architecture/cad2d/locks/acquire")
def alias_arch_cad2d_lock_acquire(
    project_id: int,
    req: _cad2d_routes.CadLockAcquireRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return _cad2d_routes.post_cad2d_lock_acquire(
        project_id=project_id, req=req, db=db, current_user=current_user
    )


@router.post("/architecture/cad2d/locks/release")
def alias_arch_cad2d_lock_release(
    project_id: int,
    req: _cad2d_routes.CadLockReleaseRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return _cad2d_routes.post_cad2d_lock_release(
        project_id=project_id, req=req, db=db, current_user=current_user
    )


@router.post("/architecture/cad2d/sheets/{sheet_id}")
def alias_arch_cad2d_sheet_upsert(
    project_id: int,
    sheet_id: str,
    req: _cad2d_routes.CadSheetUpsertRequest,
    if_match: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return _cad2d_routes.post_cad2d_sheet(
        project_id=project_id,
        sheet_id=sheet_id,
        req=req,
        if_match=if_match,
        db=db,
        current_user=current_user,
    )


@router.delete("/architecture/cad2d/sheets/{sheet_id}")
def alias_arch_cad2d_sheet_delete(
    project_id: int,
    sheet_id: str,
    if_match: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return _cad2d_routes.delete_cad2d_sheet(
        project_id=project_id,
        sheet_id=sheet_id,
        if_match=if_match,
        db=db,
        current_user=current_user,
    )


@router.post("/architecture/cad2d/xrefs/attach")
def alias_arch_cad2d_xref_attach(
    project_id: int,
    req: _cad2d_routes.CadXrefAttachRequest,
    if_match: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return _cad2d_routes.post_cad2d_xref_attach(
        project_id=project_id,
        req=req,
        if_match=if_match,
        db=db,
        current_user=current_user,
    )


@router.post("/architecture/cad2d/xrefs/{xref_id}/bind")
def alias_arch_cad2d_xref_bind(
    project_id: int,
    xref_id: str,
    if_match: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return _cad2d_routes.post_cad2d_xref_bind(
        project_id=project_id,
        xref_id=xref_id,
        if_match=if_match,
        db=db,
        current_user=current_user,
    )


@router.post("/architecture/cad2d/underlays/calibrate")
def alias_arch_cad2d_underlay_calibrate(
    project_id: int,
    req: _cad2d_routes.CadUnderlayCalibrateRequest,
    if_match: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return _cad2d_routes.post_cad2d_calibrate_underlay(
        project_id=project_id,
        req=req,
        if_match=if_match,
        db=db,
        current_user=current_user,
    )


@router.post("/architecture/cad2d/wasm-bridge/diff")
def alias_arch_cad2d_wasm_diff(
    project_id: int,
    req: _cad2d_routes.CadWasmBridgeDiffRequest,
    if_match: str | None = Header(default=None),
    idempotency_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return _cad2d_routes.post_cad2d_wasm_bridge_diff(
        project_id=project_id,
        req=req,
        if_match=if_match,
        idempotency_key=idempotency_key,
        db=db,
        current_user=current_user,
    )


@router.post("/architecture/cad2d/bim-sync/preview")
def alias_arch_cad2d_bim_preview(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return _cad2d_routes.post_cad2d_bim_sync_preview(
        project_id=project_id, db=db, current_user=current_user
    )


@router.post("/architecture/cad2d/bim-sync/commit")
def alias_arch_cad2d_bim_commit(
    project_id: int,
    req: _cad2d_routes.CadBimSyncCommitRequest | None = Body(default=None),
    if_match: str | None = Header(default=None),
    idempotency_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return _cad2d_routes.post_cad2d_bim_sync_commit(
        project_id=project_id,
        req=req,
        if_match=if_match,
        idempotency_key=idempotency_key,
        db=db,
        current_user=current_user,
    )


@router.get("/architecture/cad2d/engines")
def alias_arch_cad2d_engines(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return _cad2d_routes.get_cad2d_engines(project_id=project_id, db=db, current_user=current_user)


@router.get("/architecture/cad2d/exports/sheet.{ext}")
def alias_arch_cad2d_export(
    project_id: int,
    ext: str,
    sheet_id: str | None = Query(default=None),
    ctb: str | None = Query(default=None),
    publish: bool = Query(default=False),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return _cad2d_routes.get_cad2d_sheet_export(
        project_id=project_id,
        ext=ext,
        sheet_id=sheet_id,
        ctb=ctb,
        publish=publish,
        db=db,
        current_user=current_user,
    )


@router.post("/architecture/cad2d/import")
async def alias_arch_cad2d_import(
    project_id: int,
    file: UploadFile = File(...),
    mode: str = Form(default="merge"),
    trace_pdf_vectors: bool = Form(default=True),
    if_match: str | None = Header(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await _cad2d_routes.post_cad2d_import(
        project_id=project_id,
        file=file,
        mode=mode,
        trace_pdf_vectors=trace_pdf_vectors,
        if_match=if_match,
        db=db,
        current_user=current_user,
    )


@router.post("/{studio_id}/run", response_model=StudioRunPayload)
def run_studio(
    project_id: int,
    studio_id: StudioLiteral,
    payload: StudioRunRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Any:
    from app.db.models import ProjectHead
    from app.domain.project_pipeline import PartExecuteRequest
    from app.services.pipeline.command_service import ProjectCommandService, _check_preconditions, _load_head_and_state
    import uuid

    head = db.get(ProjectHead, project_id)
    if payload.target == "working_model" and payload.merge_mode != "federate_part":
        project, _, _ = require_project_access(
            db, project_id, current_user.id, min_role="editor", studio_id=studio_id
        )
    elif (head is not None and head.collaborative_mode) or payload.merge_mode == "federate_part":
        project, _, _ = require_project_access(
            db, project_id, current_user.id, min_role="editor", studio_id=studio_id
        )
        _, _, _, p_state = _load_head_and_state(db, project.id)
        if p_state is not None and p_state.concept.status != "approved":
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "CONCEPT_APPROVAL_REQUIRED",
                    "message": "Approve the Stage 0 Concept before running studios on a collaborative project.",
                },
            )
        if head is not None and head.collaborative_mode and payload.merge_mode != "federate_part":
            raise HTTPException(
                status_code=403,
                detail={
                    "code": "COLLABORATIVE_REPLACE_DISABLED",
                    "message": "Whole-scene replacement is disabled while collaborative pipeline mode is enabled. Use /api/v2/projects/{id}/pipeline/parts/execute or merge_mode='federate_part'.",
                },
            )
        if_match = request.headers.get("if-match")
        if if_match and head is not None:
            _check_preconditions(head, if_match=if_match)

        # In collaborative mode (or explicit federate_part), never fall through to whole-scene replacement!
        if payload.merge_mode == "federate_part" and payload.persist_revision:
            if not payload.zone_id or not payload.part_id:
                raise HTTPException(
                    status_code=422,
                    detail={
                        "code": "ZONE_AND_PART_REQUIRED",
                        "message": "merge_mode='federate_part' requires explicit zone_id and part_id.",
                    },
                )
            cmd_id = request.headers.get("idempotency-key") or f"studio-{studio_id}-{uuid.uuid4().hex[:10]}"
            exec_res, new_etag = ProjectCommandService().execute_part(
                db,
                project.id,
                current_user.id,
                PartExecuteRequest(
                    command_id=cmd_id,
                    zone_id=payload.zone_id,
                    part_id=payload.part_id,
                    parameters=dict(payload.parameters or {}),
                ),
                if_match=if_match,
            )
            studio_payload = execute_studio_run_and_persist(
                db=db,
                project=project,
                user_id=current_user.id,
                studio_id=studio_id,
                jurisdiction=payload.jurisdiction,
                prompt=payload.prompt,
                parameters=payload.parameters,
                persist_revision=False,
                scenario_id=payload.scenario_id,
                confirmed_inputs=payload.confirmed_inputs,
                attachment_ids=payload.attachment_ids,
                target=payload.target,
            )
            committed_rev = db.get(ModelRevision, exec_res.get("revision_id"), populate_existing=True)
            committed_doc = copy.deepcopy(committed_rev.document_json) if committed_rev and isinstance(committed_rev.document_json, dict) else studio_payload.document
            gov_snap = ((committed_doc or {}).get("metadata") or {}).get("governance_readiness") if isinstance(committed_doc, dict) else None
            updates: dict[str, Any] = {
                "revision_id": exec_res.get("revision_id"),
                "revision_number": exec_res.get("revision_number"),
                "etag": new_etag,
                "scenario_id": committed_rev.design_scenario_id if committed_rev else (head.canonical_scenario_id if head else studio_payload.scenario_id),
                "document": committed_doc,
                "metrics": {**dict(studio_payload.metrics or {}), **dict((exec_res.get("part") or {}).get("metrics") or {})},
            }
            if isinstance(gov_snap, dict) and gov_snap.get("readiness_state"):
                updates["readiness_state"] = gov_snap["readiness_state"]
                updates["readiness_blockers"] = list(gov_snap.get("readiness_blockers") or [])
            validated = studio_payload.model_copy(update=updates)
            if new_etag:
                from fastapi.responses import JSONResponse

                return JSONResponse(content=validated.model_dump(mode="json"), headers={"ETag": new_etag})
            return validated
    else:
        project, _, _ = require_project_access(
            db, project_id, current_user.id, min_role="editor", studio_id=studio_id
        )

    return execute_studio_run_and_persist(
        db=db,
        project=project,
        user_id=current_user.id,
        studio_id=studio_id,
        jurisdiction=payload.jurisdiction,
        prompt=payload.prompt,
        parameters=payload.parameters,
        persist_revision=payload.persist_revision,
        scenario_id=payload.scenario_id,
        confirmed_inputs=payload.confirmed_inputs,
        attachment_ids=payload.attachment_ids,
        target=payload.target,
        if_match=request.headers.get("if-match"),
    )


@router.get("/{studio_id}/schedules")
def get_studio_schedules(
    project_id: int,
    studio_id: StudioLiteral,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    project, _, _ = require_project_access(db, project_id, current_user.id, min_role="viewer")
    rev = _latest_revision(db, project.id)
    if rev and isinstance(rev.document_json, dict):
        studios_meta = (rev.document_json.get("metadata") or {}).get("studios") or {}
        snap = studios_meta.get(studio_id) or {}
        schedules = snap.get("schedules") or []
        return {"studio_id": studio_id, "schedules": list(schedules)}
    return {"studio_id": studio_id, "schedules": []}


@router.get("/{studio_id}/2d-views")
def get_studio_2d_views(
    project_id: int,
    studio_id: StudioLiteral,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    project, _, _ = require_project_access(db, project_id, current_user.id, min_role="viewer")
    rev = _latest_revision(db, project.id)
    if rev and isinstance(rev.document_json, dict):
        studios_meta = (rev.document_json.get("metadata") or {}).get("studios") or {}
        snap = studios_meta.get(studio_id) or {}
        views = snap.get("views_2d") or []
        return {"studio_id": studio_id, "views": list(views)}
    return {"studio_id": studio_id, "views": []}
