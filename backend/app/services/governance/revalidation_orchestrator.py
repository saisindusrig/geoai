"""Publish-triggered Cross-Discipline Revalidation Orchestrator & DAG Handlers (M3).

Replaces `handlers=None` stubs with deterministic multi-studio DAG handlers
backed by `run_studio_pipeline`, `run_bim_clash_detection`, and
`BoundedSelfHealingLoop`, with strict supersession, head-revision fencing,
and non-destructive plain-English `PendingAiProposal` synthesis.
"""

from __future__ import annotations

import asyncio
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import logging
import threading
from typing import Any, Callable

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.project_access import ALL_STUDIOS
from app.db.models import (
    BimCoordinationIssue,
    ModelRevision,
    Project,
    ProjectEvent,
    ProjectHead,
    StudioRevalidationRun,
    StudioWorkingModel,
)
from app.domain.studio_collaboration import PendingAiProposal
from app.services.assistant.jargon_linter import lint_plain_english, sanitize_plain_english
from app.services.assistant.studio_intelligence_adapters import (
    build_upstream_context_from_document,
    run_studio_pipeline,
)
from app.services.design.bim_coordination import run_bim_clash_detection
from app.services.governance.dependency_graph import (
    MULTIDISCIPLINE_DEPENDENCY_GRAPH,
    studio_for_node,
)
from app.services.governance.models import ImmutableUserConstraints, StudioLiteral
from app.services.governance.self_healing import BoundedSelfHealingLoop

logger = logging.getLogger(__name__)

_STUDIO_DEFAULT_TRIGGER_NODE: dict[StudioLiteral, str] = {
    "architecture": "arch_spatial_program_and_massing",
    "structural": "frame_topology_and_2nd_order_analysis",
    "mepf": "mepf_hvac_plumbing_fire_networks",
    "civil": "geotech_stratigraphy_and_fem",
}

_STUDIO_DOWNSTREAM_MAP: dict[StudioLiteral, tuple[StudioLiteral, ...]] = {
    "architecture": ("structural", "mepf"),
    "civil": ("structural", "architecture"),
    "structural": ("mepf", "civil"),
    "mepf": ("structural", "architecture"),
}

_STUDIO_DEFAULT_PROMPT: dict[StudioLiteral, str] = {
    "architecture": "3-storey architectural building shell, openings, and envelope program.",
    "structural": "3-storey RCC building frame, beams, columns, and foundations.",
    "mepf": "Office HVAC cooling, duct plenum clearances, electrical, and plumbing.",
    "civil": "600m highway corridor, grading, drainage, and geotechnical strata.",
}

_REDIS_EVENT_CHANNEL_PREFIX = "struvo:project_events:"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _utcnow_iso() -> str:
    return _utcnow().isoformat()


def _to_json_safe(val: Any) -> Any:
    if val is None or isinstance(val, (str, int, float, bool)):
        return val
    if hasattr(val, "model_dump"):
        return _to_json_safe(val.model_dump(mode="json"))
    if isinstance(val, dict):
        return {str(k): _to_json_safe(v) for k, v in val.items()}
    if isinstance(val, (list, tuple, set)):
        return [_to_json_safe(v) for v in val]
    if isinstance(val, datetime):
        return val.isoformat()
    return str(val)


def _derive_cooling_load_kw(studio_meta: dict[str, Any]) -> float | None:
    metrics = studio_meta.get("metrics") if isinstance(studio_meta.get("metrics"), dict) else {}
    for src in (metrics, studio_meta):
        for key in ("cooling_load_kw", "total_cooling_kw", "cooling_kw"):
            val = src.get(key)
            if isinstance(val, (int, float)) and float(val) > 0:
                return round(float(val), 2)
    tr = metrics.get("cooling_capacity_tr") if isinstance(metrics.get("cooling_capacity_tr"), (int, float)) else studio_meta.get("cooling_capacity_tr")
    if isinstance(tr, (int, float)) and float(tr) > 0:
        return round(float(tr) * 3.517, 2)
    kw = metrics.get("total_demand_kw") if isinstance(metrics.get("total_demand_kw"), (int, float)) else studio_meta.get("total_demand_kw")
    if isinstance(kw, (int, float)) and float(kw) > 0:
        return round(float(kw), 2)
    return None


def _project_site_context(project: Project | None) -> dict[str, Any] | None:
    if project is None:
        return None
    return {
        "location_name": getattr(project, "location_name", None),
        "center_lat": getattr(project, "center_lat", None),
        "center_lng": getattr(project, "center_lng", None),
        "boundary_geojson": getattr(project, "boundary_geojson", None),
        "alignment_geojson": getattr(project, "alignment_geojson", None),
    }


def _is_in_memory_sqlite(db: Session) -> bool:
    try:
        bind = db.get_bind()
        url_str = str(getattr(bind, "url", "") or "")
        return url_str.startswith("sqlite") and (":memory:" in url_str or url_str == "sqlite://" or "mode=memory" in url_str)
    except Exception:
        return True


def _plain_english_text(raw: str) -> str:
    text = str(raw or "").strip()
    lint_res = lint_plain_english(text)
    if lint_res.passed:
        return text
    cleaned, _ = sanitize_plain_english(text)
    if not lint_plain_english(cleaned).passed:
        return (
            "Cross-studio design checks found an update that needs your review. "
            "Apply the suggested adjustment to your working draft and re-publish."
        )
    return cleaned


def notify_sse_wakeup(project_id: int, event_type: str, *, sequence: int | None = None) -> None:
    """Best-effort Redis Pub/Sub wakeup for fast SSE delivery; no-op when REDIS_URL unset."""
    redis_url = (getattr(settings, "REDIS_URL", "") or "").strip()
    if not redis_url:
        return
    try:
        import redis  # type: ignore[import-untyped]
    except Exception:
        return
    try:
        client = redis.Redis.from_url(redis_url, decode_responses=True, socket_connect_timeout=0.4, socket_timeout=0.4)
        payload = json.dumps(
            {
                "project_id": int(project_id),
                "event_type": str(event_type),
                "sequence": sequence,
            },
            separators=(",", ":"),
        )
        client.publish(f"{_REDIS_EVENT_CHANNEL_PREFIX}{project_id}", payload)
        try:
            client.close()
        except Exception:
            pass
    except Exception as exc:
        logger.debug("Redis SSE wakeup skipped for project %s: %s", project_id, exc)


def _emit_revalidation_event(
    db: Session,
    *,
    project_id: int,
    event_type: str,
    actor_id: int | None,
    studio_id: StudioLiteral,
    revision_id: int | None,
    payload: dict[str, Any],
) -> ProjectEvent:
    from app.services.studios.federated_bim_service import _emit_project_event

    ev = _emit_project_event(
        db,
        project_id=project_id,
        event_type=event_type,
        actor_id=actor_id,
        studio_id=studio_id,
        revision_id=revision_id,
        payload=payload,
    )
    notify_sse_wakeup(project_id, event_type, sequence=int(ev.sequence))
    return ev


def _extract_ur_max(result: dict[str, Any], wm_components: list[dict[str, Any]] | None = None) -> float:
    studio_meta = result.get("studio_metadata") if isinstance(result.get("studio_metadata"), dict) else {}
    pkg_gate = getattr(result.get("package"), "gate_report", None) or {}
    key_metrics = pkg_gate.get("key_metrics") if isinstance(pkg_gate.get("key_metrics"), dict) else {}
    metrics = studio_meta.get("metrics") if isinstance(studio_meta.get("metrics"), dict) else {}
    for src in (studio_meta, metrics, key_metrics):
        for k in ("ur_max", "UR_max", "max_utilization", "governing_ur"):
            val = src.get(k)
            if isinstance(val, (int, float)):
                return float(val)
    comp_urs: list[float] = []
    for c in wm_components or []:
        if isinstance(c, dict):
            meta = c.get("metadata") if isinstance(c.get("metadata"), dict) else {}
            u = meta.get("UR_max") if meta.get("UR_max") is not None else meta.get("ur_max")
            if isinstance(u, (int, float)):
                comp_urs.append(float(u))
    if comp_urs:
        return max(comp_urs)
    gov = result.get("governance")
    audit_entries = getattr(gov, "audit_entries", None) or []
    vals: list[float] = []
    for entry in audit_entries:
        if str(getattr(entry, "status", "")).upper() == "BLOCKED":
            u = getattr(entry, "utilization_ratio", None)
            if isinstance(u, (int, float)):
                vals.append(float(u))
    return max(vals) if vals else 0.0


def _extract_verifier_passed(result: dict[str, Any]) -> bool:
    gov = result.get("governance")
    if gov is None:
        return True
    iv = getattr(gov, "independent_verification", None)
    if iv is not None and getattr(iv, "passed", True) is False:
        return False
    for entry in getattr(gov, "audit_entries", None) or []:
        if str(getattr(entry, "status", "")).upper() == "BLOCKED":
            return False
    return True


def _build_enriched_upstream_context(
    db: Session,
    project_id: int,
    fed_doc: dict[str, Any] | None,
    *,
    trigger_studio: StudioLiteral | None = None,
) -> dict[str, Any]:
    ctx = build_upstream_context_from_document(fed_doc)
    meta = fed_doc.get("metadata") if isinstance(fed_doc, dict) and isinstance(fed_doc.get("metadata"), dict) else {}
    studios_meta = meta.get("studios") if isinstance(meta.get("studios"), dict) else {}

    # Also merge published working models' authoritative parameters/snapshots cleanly
    wms = (
        db.query(StudioWorkingModel)
        .filter(StudioWorkingModel.project_id == project_id)
        .all()
    )
    wm_by_studio = {wm.studio_id: wm for wm in wms}

    for sid in ALL_STUDIOS:
        snap = studios_meta.get(sid) if isinstance(studios_meta.get(sid), dict) else {}
        metrics = snap.get("metrics") if isinstance(snap.get("metrics"), dict) else {}
        wm = wm_by_studio.get(sid)
        auth_doc = wm.authoritative_doc_json if (wm is not None and isinstance(wm.authoritative_doc_json, dict)) else {}
        wm_params = auth_doc.get("studio_parameters") if isinstance(auth_doc.get("studio_parameters"), dict) else {}
        wm_snap = wm.analysis_snapshot_json if (wm is not None and isinstance(wm.analysis_snapshot_json, dict)) else {}

        if sid == "civil":
            civ = dict(ctx.get("civil") or {})
            for key in ("soil_sbc_kpa", "water_table_m", "strata_profile", "foundation_recommendation"):
                val = snap.get(key)
                if val is None:
                    val = metrics.get(key)
                if val is None and (wm is not None and (wm.published_federated_revision_id is not None or trigger_studio == "civil")):
                    val = wm_params.get(key) if wm_params.get(key) is not None else wm_snap.get(key)
                if val is not None:
                    civ[key] = val
            if civ:
                ctx["civil"] = civ
        elif sid == "architecture":
            arch = dict(ctx.get("architecture") or {})
            for key in ("footprint_width_m", "footprint_depth_m", "num_storeys", "floor_to_floor_m", "target_wwr", "u_value_w_m2k", "ceiling_clear_height_m"):
                val = snap.get(key)
                if val is None:
                    val = metrics.get(key)
                if val is None and (wm is not None and (wm.published_federated_revision_id is not None or trigger_studio == "architecture")):
                    val = wm_params.get(key) if wm_params.get(key) is not None else wm_snap.get(key)
                if val is not None:
                    arch[key] = val
            if arch:
                ctx["architecture"] = arch
        elif sid == "structural":
            st = dict(ctx.get("structural") or {})
            for key in ("beam_soffit_z", "storey_height_m", "footprint_width_m", "footprint_depth_m", "num_storeys", "foundation_recommendation"):
                val = snap.get(key)
                if val is None:
                    val = metrics.get(key)
                if val is None and (wm is not None and (wm.published_federated_revision_id is not None or trigger_studio == "structural")):
                    val = wm_params.get(key) if wm_params.get(key) is not None else wm_snap.get(key)
                if val is not None:
                    st[key] = val
            if st:
                ctx["structural"] = st
        elif sid == "mepf":
            mep = dict(ctx.get("mepf") or {})
            for key in ("cooling_load_kw", "equipment_load_kn", "duct_clearance_z_m", "plenum_height_m"):
                val = snap.get(key)
                if val is None:
                    val = metrics.get(key)
                if val is None and (wm is not None and (wm.published_federated_revision_id is not None or trigger_studio == "mepf")):
                    val = wm_params.get(key) if wm_params.get(key) is not None else wm_snap.get(key)
                if val is not None:
                    mep[key] = val
            if mep:
                ctx["mepf"] = mep

    return ctx


def _build_target_components_for_clash(
    fed_doc: dict[str, Any] | None,
    target_wm: StudioWorkingModel | None,
    target_studio: StudioLiteral,
) -> list[dict[str, Any]]:
    from app.services.studios.federated_bim_service import classify_component_owner

    fed_comps = [c for c in ((fed_doc or {}).get("components") or []) if isinstance(c, dict)]
    other_comps = [c for c in fed_comps if classify_component_owner(c) != target_studio]

    wm_comps: list[dict[str, Any]] = []
    if target_wm is not None and isinstance(target_wm.authoritative_doc_json, dict):
        wm_comps = [c for c in (target_wm.authoritative_doc_json.get("components") or []) if isinstance(c, dict)]
    if wm_comps:
        return other_comps + wm_comps
    return fed_comps


def _synthesize_proposals(
    *,
    trigger_studio: StudioLiteral,
    target_studio: StudioLiteral,
    ur_max: float,
    verifier_passed: bool,
    qa_passed: bool,
    relevant_clashes: list[dict[str, Any]],
    fed_doc: dict[str, Any] | None,
    target_wm: StudioWorkingModel | None,
    upstream_context: dict[str, Any],
) -> list[PendingAiProposal]:
    from app.services.studios.federated_bim_service import get_element_uid

    proposals: list[PendingAiProposal] = []
    now_iso = _utcnow_iso()
    loop = BoundedSelfHealingLoop(max_iterations=3)

    wm_doc = target_wm.authoritative_doc_json if (target_wm is not None and isinstance(target_wm.authoritative_doc_json, dict)) else {}
    target_comps = list(wm_doc.get("components") or [])
    if not target_comps and isinstance(fed_doc, dict):
        from app.services.studios.federated_bim_service import classify_component_owner

        target_comps = [
            c for c in (fed_doc.get("components") or [])
            if isinstance(c, dict) and classify_component_owner(c) == target_studio
        ]
    target_by_uid = {get_element_uid(c): c for c in target_comps if isinstance(c, dict) and get_element_uid(c)}
    all_fed_comps = [c for c in ((fed_doc or {}).get("components") or []) if isinstance(c, dict)]
    all_by_uid = {get_element_uid(c): c for c in all_fed_comps if get_element_uid(c)}

    # 1. Clash-driven non-destructive fix proposals (e.g. STR x MEP penetration)
    for clash in relevant_clashes[:3]:
        uid_a = str(clash.get("component_a_id") or "")
        uid_b = str(clash.get("component_b_id") or "")
        penetration_mm = float(clash.get("penetration_mm") or 100.0)
        delta_z = round(max(0.15, (penetration_mm / 1000.0) + 0.12), 3)

        target_uid = uid_b if uid_b in target_by_uid else (uid_a if uid_a in target_by_uid else (uid_b or uid_a))
        target_comp = target_by_uid.get(target_uid) or all_by_uid.get(target_uid)

        # Run BoundedSelfHealingLoop in dry-run mode to find clearance-safe offset
        initial_z = 2.7
        if isinstance(target_comp, dict):
            pos = ((target_comp.get("transform") or {}).get("position") or [0.0, 0.0, 2.7])
            if isinstance(pos, list) and len(pos) >= 3:
                initial_z = float(pos[2])
        beam_soffit = (upstream_context.get("structural") or {}).get("beam_soffit_z")

        def _eval_clash(st: dict[str, Any]) -> list[dict[str, Any]]:
            if float(st.get("clearance_margin_m", -1.0)) >= 0.05:
                return []
            return [{"code": "SPATIAL_CLASH", "check": "3d_clearance", "severity": "critical"}]

        def _repair_clash(st: dict[str, Any], _fails: Any, step: int) -> dict[str, Any]:
            nxt = dict(st)
            shift = delta_z * float(step)
            nxt["z_m"] = round(float(initial_z) - shift, 3)
            nxt["clearance_margin_m"] = round(float(st.get("clearance_margin_m", -delta_z)) + delta_z, 3)
            return nxt

        heal_res = loop.run(
            {"z_m": initial_z, "clearance_margin_m": -max(0.05, penetration_mm / 1000.0)},
            _eval_clash,
            _repair_clash,
            constraints=ImmutableUserConstraints(),
        )
        new_z = float(heal_res.final_state.get("z_m", round(initial_z - delta_z, 3)))

        comp_patches: list[dict[str, Any]] = []
        param_patches: dict[str, Any] = {}
        if isinstance(target_comp, dict) and target_uid:
            pos = list(((target_comp.get("transform") or {}).get("position") or [0.0, 0.0, initial_z]))
            if len(pos) >= 3:
                pos[2] = new_z
            comp_patches.append(
                {
                    "element_uid": target_uid,
                    "transform": {"position": pos},
                }
            )
        if target_studio == "mepf":
            param_patches["duct_clearance_z_m"] = new_z
        elif target_studio == "structural" and beam_soffit is not None:
            param_patches["clearance_adjusted"] = True

        title = _plain_english_text(
            f"Resolve clash for {target_comp.get('name') if isinstance(target_comp, dict) else target_uid or target_studio}"
        )
        summary = _plain_english_text(
            f"Updating {trigger_studio} placed elements across {target_studio} paths with about {int(round(penetration_mm))} mm overlap. "
            f"Applying this draft suggestion adjusts elevation by {abs(round(initial_z - new_z, 2))} m to restore clean clearance."
        )
        prop_digest = hashlib.sha256(f"{trigger_studio}:{target_studio}:{clash.get('clash_key')}:{new_z}".encode()).hexdigest()[:12]
        proposals.append(
            PendingAiProposal(
                proposal_id=f"prop-{target_studio}-{prop_digest}",
                source_studio=trigger_studio,
                target_studio=target_studio,
                title=title[:140],
                plain_english_summary=summary,
                severity="critical" if str(clash.get("severity")) == "critical" else "major",
                proposed_component_patches=comp_patches,
                proposed_parameter_patches=param_patches,
                affected_element_uids=[u for u in (uid_a, uid_b) if u],
                status="pending",
                created_at=now_iso,
            )
        )

    # 2. Over-stress / verifier / QA failure proposal (e.g. low soil SBC or UR > 1.0)
    if (ur_max > 1.0 or not verifier_passed or not qa_passed) and not proposals:
        civ_ctx = upstream_context.get("civil") or {}
        sbc = civ_ctx.get("soil_sbc_kpa")

        def _eval_safety(st: dict[str, Any]) -> list[dict[str, Any]]:
            if float(st.get("ur_max", 1.2)) <= 0.95 and bool(st.get("qa_passed", True)):
                return []
            return [{"code": "SAFETY_OR_UTILIZATION_EXCEEDED", "severity": "critical"}]

        def _repair_safety(st: dict[str, Any], _fails: Any, step: int) -> dict[str, Any]:
            nxt = dict(st)
            nxt["ur_max"] = round(max(0.75, float(st.get("ur_max", 1.15)) - 0.15 * step), 3)
            nxt["qa_passed"] = True
            if target_studio == "structural" and sbc is not None and float(sbc) < 120.0:
                nxt["foundation_mode"] = "raft_or_pile"
            elif target_studio == "structural":
                nxt["section_upsize_step"] = step
            return nxt

        heal_res = loop.run(
            {"ur_max": max(ur_max, 1.05 if not verifier_passed else ur_max), "qa_passed": qa_passed},
            _eval_safety,
            _repair_safety,
            constraints=ImmutableUserConstraints(),
        )
        param_patch: dict[str, Any] = {}
        if "foundation_mode" in heal_res.final_state:
            param_patch["foundation_mode"] = heal_res.final_state["foundation_mode"]
        if "section_upsize_step" in heal_res.final_state:
            param_patch["section_upsize_step"] = heal_res.final_state["section_upsize_step"]
        if not param_patch:
            param_patch["revalidation_adjustment"] = True

        reason_msg = (
            f"Site soil strength ({sbc} kPa) requires a larger footing or deep foundation layout."
            if (target_studio == "structural" and sbc is not None and float(sbc) < 120.0)
            else f"Updated {trigger_studio} design increased demand in {target_studio} above safe capacity (ratio {round(ur_max, 2)})."
        )
        summary = _plain_english_text(
            f"{reason_msg} Apply this draft update to resize affected supports while keeping your building dimensions unchanged."
        )
        prop_digest = hashlib.sha256(f"{trigger_studio}:{target_studio}:{ur_max}:{sbc}".encode()).hexdigest()[:12]
        proposals.append(
            PendingAiProposal(
                proposal_id=f"prop-{target_studio}-{prop_digest}",
                source_studio=trigger_studio,
                target_studio=target_studio,
                title=_plain_english_text(f"Adjust {target_studio} sizing after {trigger_studio} update"),
                plain_english_summary=summary,
                severity="critical",
                proposed_component_patches=[],
                proposed_parameter_patches=param_patch,
                affected_element_uids=list(target_by_uid.keys())[:5],
                status="pending",
                created_at=now_iso,
            )
        )

    return proposals


class RevalidationOrchestrator:
    """Deterministic DAG handler factory and publish-triggered revalidation runner."""

    @staticmethod
    def downstream_studios_for_publish(
        trigger_studio: StudioLiteral,
        trigger_node: str | None = None,
    ) -> list[StudioLiteral]:
        out: list[StudioLiteral] = []
        node = trigger_node or _STUDIO_DEFAULT_TRIGGER_NODE[trigger_studio]
        try:
            for d_node in MULTIDISCIPLINE_DEPENDENCY_GRAPH.downstream_nodes(node):
                st = studio_for_node(d_node)
                if st in ALL_STUDIOS and st != trigger_studio and st not in out:
                    out.append(st)  # type: ignore[arg-type]
        except Exception:
            pass
        for st in _STUDIO_DOWNSTREAM_MAP.get(trigger_studio, ()):
            if st != trigger_studio and st not in out:
                out.append(st)
        return out

    @staticmethod
    def affected_nodes_for_pair(
        trigger_studio: StudioLiteral,
        target_studio: StudioLiteral,
        trigger_node: str | None = None,
    ) -> list[str]:
        node = trigger_node or _STUDIO_DEFAULT_TRIGGER_NODE[trigger_studio]
        nodes: list[str] = []
        try:
            for d_node in MULTIDISCIPLINE_DEPENDENCY_GRAPH.downstream_nodes(node):
                if studio_for_node(d_node) == target_studio and d_node not in nodes:
                    nodes.append(d_node)
        except Exception:
            pass
        if not nodes:
            nodes.append(_STUDIO_DEFAULT_TRIGGER_NODE[target_studio])
        return nodes

    @classmethod
    def build_dag_handlers(
        cls,
        db: Session,
        project_id: int,
        *,
        actor_id: int | None = None,
    ) -> dict[str, Callable[[dict[str, Any]], dict[str, Any]]]:
        """Build real deterministic solver handlers keyed by DAG node ID."""
        _ = actor_id
        project = db.get(Project, project_id)
        head = db.get(ProjectHead, project_id)
        head_rev = db.get(ModelRevision, head.head_revision_id) if (head and head.head_revision_id) else None
        fed_doc = (
            head_rev.document_json
            if (head_rev is not None and isinstance(head_rev.document_json, dict))
            else None
        )
        site_context = _project_site_context(project)
        jurisdiction = str((site_context or {}).get("jurisdiction") or "IN")
        upstream_base = _build_enriched_upstream_context(db, project_id, fed_doc)

        # Cache per target studio within a single propagate_studio_mutation call
        studio_cache: dict[StudioLiteral, dict[str, Any]] = {}

        def _make_handler(node_id: str) -> Callable[[dict[str, Any]], dict[str, Any]]:
            target_st = studio_for_node(node_id)
            target_studio: StudioLiteral = target_st if target_st in ALL_STUDIOS else "structural"  # type: ignore[assignment]

            def _handler(state: dict[str, Any]) -> dict[str, Any]:
                if target_studio not in studio_cache:
                    merged_upstream = deepcopy(upstream_base)
                    for st_key in ALL_STUDIOS:
                        if isinstance(state.get(st_key), dict):
                            merged_upstream[st_key] = {**(merged_upstream.get(st_key) or {}), **state[st_key]}
                    for civ_key in ("soil_sbc_kpa", "water_table_m", "strata_profile", "foundation_recommendation"):
                        if state.get(civ_key) is not None:
                            merged_upstream.setdefault("civil", {})[civ_key] = state[civ_key]
                    for arch_key in ("target_wwr", "u_value_w_m2k", "num_storeys", "floor_to_floor_m", "footprint_width_m", "footprint_depth_m"):
                        if state.get(arch_key) is not None:
                            merged_upstream.setdefault("architecture", {})[arch_key] = state[arch_key]
                    if state.get("beam_soffit_z") is not None:
                        merged_upstream.setdefault("structural", {})["beam_soffit_z"] = state["beam_soffit_z"]

                    wm = (
                        db.query(StudioWorkingModel)
                        .filter(StudioWorkingModel.project_id == project_id, StudioWorkingModel.studio_id == target_studio)
                        .first()
                    )
                    wm_doc = wm.authoritative_doc_json if (wm is not None and isinstance(wm.authoritative_doc_json, dict)) else {}
                    params = dict(wm_doc.get("studio_parameters") or {})
                    if target_studio == "structural" and (merged_upstream.get("civil") or {}).get("soil_sbc_kpa") is not None:
                        params.pop("soil_sbc_kpa", None)
                        params.pop("soil_bearing_kpa", None)
                    for k, v in (state or {}).items():
                        if isinstance(v, (str, int, float, bool)) and not k.endswith("_summary"):
                            params[k] = v

                    res = run_studio_pipeline(
                        studio_id=target_studio,
                        prompt=_STUDIO_DEFAULT_PROMPT[target_studio],
                        jurisdiction=jurisdiction,
                        site_context=site_context,
                        parameters=params,
                        upstream_context=merged_upstream,
                        project_id=project_id,
                        revision_id=head_rev.id if head_rev is not None else None,
                    )
                    studio_meta = dict(res.get("studio_metadata") or {})
                    pkg_gate = getattr(res.get("package"), "gate_report", None) or {}
                    key_metrics = dict(pkg_gate.get("key_metrics") or {})
                    merged_metrics = _to_json_safe({**key_metrics, **(studio_meta.get("metrics") or {})})
                    meta_with_metrics = {**studio_meta, "metrics": merged_metrics}
                    qa_gate = dict(res.get("qa_gate") or {})
                    ur_max = _extract_ur_max(res)
                    studio_cache[target_studio] = _to_json_safe({
                        "studio": target_studio,
                        "qa_passed": bool(qa_gate.get("passed", True)),
                        "ur_max": ur_max,
                        "metrics": merged_metrics,
                        "foundation_recommendation": (
                    studio_meta.get("foundation_recommendation")
                    or studio_meta.get("foundation_variant_id")
                    or studio_meta.get("foundation_system")
                ),
                        "beam_soffit_z": studio_meta.get("beam_soffit_z"),
                        "soil_sbc_kpa": studio_meta.get("soil_sbc_kpa"),
                        "cooling_load_kw": _derive_cooling_load_kw(meta_with_metrics),
                        "owner_summary": res.get("owner_summary"),
                    })
                cached = studio_cache[target_studio]
                next_state = dict(state)
                next_state[f"{target_studio}_revalidation"] = cached
                next_state[node_id] = cached
                return next_state

            return _handler

        handlers: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {}
        for node_id in MULTIDISCIPLINE_DEPENDENCY_GRAPH.nodes:
            handlers[node_id] = _make_handler(node_id)
        return handlers

    @classmethod
    def schedule_after_publish(
        cls,
        db: Session,
        project_id: int,
        publish_history_id: int | None,
        trigger_studio: StudioLiteral,
        federated_revision_id: int | None,
        *,
        actor_id: int | None = None,
        trigger_node: str | None = None,
        run_inline: bool = False,
        dispatch_async: bool = False,
    ) -> list[StudioRevalidationRun]:
        """Queue downstream studio revalidations, superseding stale queued/running runs."""
        downstream = cls.downstream_studios_for_publish(trigger_studio, trigger_node=trigger_node)
        now = _utcnow()
        created_runs: list[StudioRevalidationRun] = []

        for target_studio in downstream:
            # Supersede older queued or running revalidation runs for (project_id, target_studio)
            older_runs = (
                db.query(StudioRevalidationRun)
                .filter(
                    StudioRevalidationRun.project_id == project_id,
                    StudioRevalidationRun.target_studio == target_studio,
                    StudioRevalidationRun.status.in_(("queued", "running")),
                )
                .all()
            )
            for old in older_runs:
                old.status = "superseded"
                old.completed_at = now
                summary = dict(old.summary_json or {})
                summary["superseded_by_revision_id"] = federated_revision_id
                summary["superseded_at"] = now.isoformat()
                old.summary_json = summary

            # Preserve uncommitted draft/rejected status; mark approved -> stale
            target_wm = (
                db.query(StudioWorkingModel)
                .filter(
                    StudioWorkingModel.project_id == project_id,
                    StudioWorkingModel.studio_id == target_studio,
                )
                .first()
            )
            if target_wm is not None and target_wm.status == "approved":
                target_wm.status = "stale"
                target_wm.updated_at = now

            affected_nodes = cls.affected_nodes_for_pair(trigger_studio, target_studio, trigger_node=trigger_node)
            run = StudioRevalidationRun(
                project_id=project_id,
                trigger_publish_id=publish_history_id,
                trigger_studio=trigger_studio,
                target_studio=target_studio,
                source_federated_revision_id=federated_revision_id,
                affected_dag_nodes_json=affected_nodes,
                status="queued",
                summary_json={},
            )
            db.add(run)
            created_runs.append(run)

        db.flush()

        if run_inline:
            for run in created_runs:
                cls.execute_revalidation_run(db, run.id, actor_id=actor_id)
        elif dispatch_async and created_runs:
            run_ids = [r.id for r in created_runs]
            cls._dispatch_background_runs(run_ids, actor_id=actor_id)

        return created_runs

    @classmethod
    def _dispatch_background_runs(cls, run_ids: list[int], *, actor_id: int | None = None) -> None:
        if getattr(settings, "USE_ARQ_WORKER", False):
            try:
                from arq import create_pool  # type: ignore[import-untyped]
                from arq.connections import RedisSettings  # type: ignore[import-untyped]

                async def _enqueue() -> None:
                    pool = await create_pool(RedisSettings.from_dsn(settings.REDIS_URL))
                    try:
                        for rid in run_ids:
                            await pool.enqueue_job("run_studio_revalidation_task", rid, actor_id)
                    finally:
                        await pool.close()

                try:
                    loop = asyncio.get_running_loop()
                    loop.create_task(_enqueue())
                    return
                except RuntimeError:
                    pass
            except Exception as exc:
                logger.warning("Arq dispatch failed, falling back to local background runner: %s", exc)

        def _worker() -> None:
            from app.db.session import SessionLocal

            session = SessionLocal()
            try:
                for rid in run_ids:
                    try:
                        cls.execute_revalidation_run(session, rid, actor_id=actor_id)
                        session.commit()
                    except Exception as exc:
                        session.rollback()
                        logger.exception("Background revalidation run %s failed: %s", rid, exc)
            finally:
                session.close()

        try:
            loop = asyncio.get_running_loop()
            loop.create_task(asyncio.to_thread(_worker))
        except RuntimeError:
            t = threading.Thread(target=_worker, daemon=True, name="revalidation-runner")
            t.start()

    @classmethod
    def execute_revalidation_run(
        cls,
        db: Session,
        run_id: int,
        *,
        actor_id: int | None = None,
    ) -> StudioRevalidationRun | None:
        run = db.get(StudioRevalidationRun, run_id)
        if run is None or run.status == "superseded":
            return run

        project_id = int(run.project_id)
        target_studio: StudioLiteral = run.target_studio  # type: ignore[assignment]
        trigger_studio: StudioLiteral = run.trigger_studio  # type: ignore[assignment]

        # Fence #1: Check if head revision or a newer non-superseded run already superseded this run
        if cls._is_fenced(db, run):
            cls._mark_superseded(db, run, reason="fenced_before_start")
            return run

        now = _utcnow()
        run.status = "running"
        run.started_at = now
        _emit_revalidation_event(
            db,
            project_id=project_id,
            event_type="revalidation.started",
            actor_id=actor_id,
            studio_id=target_studio,
            revision_id=run.source_federated_revision_id,
            payload={
                "run_id": run.id,
                "trigger_studio": trigger_studio,
                "target_studio": target_studio,
                "source_federated_revision_id": run.source_federated_revision_id,
            },
        )
        db.flush()

        try:
            fed_rev = (
                db.get(ModelRevision, run.source_federated_revision_id)
                if run.source_federated_revision_id is not None
                else (
                    db.query(ModelRevision)
                    .filter(ModelRevision.project_id == project_id)
                    .order_by(ModelRevision.revision_number.desc(), ModelRevision.id.desc())
                    .first()
                )
            )
            fed_doc = (
                deepcopy(fed_rev.document_json)
                if (fed_rev is not None and isinstance(fed_rev.document_json, dict))
                else {"schema_version": 1, "project_id": project_id, "units": "metric", "components": [], "metadata": {}}
            )
            project = db.get(Project, project_id)
            site_context = _project_site_context(project)
            jurisdiction = str((site_context or {}).get("jurisdiction") or "IN")

            target_wm = (
                db.query(StudioWorkingModel)
                .filter(StudioWorkingModel.project_id == project_id, StudioWorkingModel.studio_id == target_studio)
                .first()
            )
            upstream_context = _build_enriched_upstream_context(
                db,
                project_id,
                fed_doc,
                trigger_studio=trigger_studio,
            )

            wm_doc = (
                deepcopy(target_wm.authoritative_doc_json)
                if (target_wm is not None and isinstance(target_wm.authoritative_doc_json, dict))
                else {}
            )
            params = dict(wm_doc.get("studio_parameters") or {})
            studios_meta = (fed_doc.get("metadata") or {}).get("studios") if isinstance(fed_doc.get("metadata"), dict) else {}
            target_snap_meta = studios_meta.get(target_studio) if isinstance(studios_meta, dict) and isinstance(studios_meta.get(target_studio), dict) else {}
            for k in ("soil_sbc_kpa", "water_table_m", "target_wwr", "u_value_w_m2k", "num_storeys", "floor_to_floor_m", "footprint_width_m", "footprint_depth_m"):
                if target_snap_meta.get(k) is not None and k not in params:
                    params[k] = target_snap_meta[k]

            # Ensure fresh upstream overrides stale cached values for upstream-owned parameters
            if target_studio == "structural" and (upstream_context.get("civil") or {}).get("soil_sbc_kpa") is not None:
                params.pop("soil_sbc_kpa", None)
                params.pop("soil_bearing_kpa", None)
            if trigger_studio == "architecture":
                for k in ("target_wwr", "wwr", "u_value_w_m2k", "num_storeys", "floor_to_floor_m", "footprint_width_m", "footprint_depth_m"):
                    if (upstream_context.get("architecture") or {}).get(k) is not None:
                        params.pop(k, None)
            if trigger_studio == "structural":
                if (upstream_context.get("structural") or {}).get("beam_soffit_z") is not None:
                    params.pop("beam_soffit_z", None)

            result = run_studio_pipeline(
                studio_id=target_studio,
                prompt=_STUDIO_DEFAULT_PROMPT[target_studio],
                jurisdiction=jurisdiction,
                site_context=site_context,
                parameters=params,
                upstream_context=upstream_context,
                project_id=project_id,
                revision_id=fed_rev.id if fed_rev is not None else None,
            )

            # 3D BIM clash detection: sync DB BimCoordinationIssue strictly from federated revision
            fed_comps = [c for c in (fed_doc.get("components") or []) if isinstance(c, dict)]
            merged_comps = _build_target_components_for_clash(fed_doc, target_wm, target_studio)

            from app.services.studios.federated_bim_service import _issue_touches_studio, _sync_bim_clashes, get_element_uid

            if fed_rev is not None and fed_comps:
                _sync_bim_clashes(
                    db,
                    project_id=project_id,
                    revision_id=fed_rev.id,
                    revision_number=int(fed_rev.revision_number),
                    components=fed_comps,
                )
            elif fed_rev is not None and merged_comps:
                _sync_bim_clashes(
                    db,
                    project_id=project_id,
                    revision_id=fed_rev.id,
                    revision_number=int(fed_rev.revision_number),
                    components=merged_comps,
                )

            open_issues = (
                db.query(BimCoordinationIssue)
                .filter(
                    BimCoordinationIssue.project_id == project_id,
                    BimCoordinationIssue.status.in_(("open", "in_review")),
                    BimCoordinationIssue.severity.in_(("critical", "major")),
                )
                .all()
            )
            studio_uids = {
                get_element_uid(c)
                for c in (wm_doc.get("components") or (fed_doc.get("components") or []))
                if isinstance(c, dict) and get_element_uid(c)
            }
            relevant_issue_rows = [iss for iss in open_issues if _issue_touches_studio(iss, target_studio, studio_uids)]
            relevant_clashes = [
                {
                    "clash_key": iss.clash_key,
                    "title": iss.title,
                    "description": iss.description,
                    "severity": iss.severity,
                    "component_a_id": iss.component_a_id,
                    "component_b_id": iss.component_b_id,
                    "penetration_mm": float(iss.penetration_mm or 0.0),
                }
                for iss in relevant_issue_rows
            ]

            # Fence #2: Re-check head revision & newer runs before committing analysis snapshot / proposals
            if cls._is_fenced(db, run):
                cls._mark_superseded(db, run, reason="fenced_before_write")
                return run

            studio_meta = dict(result.get("studio_metadata") or {})
            pkg_gate = getattr(result.get("package"), "gate_report", None) or {}
            key_metrics = dict(pkg_gate.get("key_metrics") or {})
            merged_metrics = _to_json_safe({**key_metrics, **(studio_meta.get("metrics") or {})})
            meta_with_metrics = {**studio_meta, "metrics": merged_metrics}
            qa_gate = dict(result.get("qa_gate") or {})
            qa_passed = bool(qa_gate.get("passed", True))
            ur_max = _extract_ur_max(result, wm_components=list(wm_doc.get("components") or []))
            verifier_passed = _extract_verifier_passed(result)

            # Check Civil soft-soil / foundation mismatch against existing pad footings in structural model
            foundation_mismatch = False
            civ_sbc = (upstream_context.get("civil") or {}).get("soil_sbc_kpa")
            if target_studio == "structural" and civ_sbc is not None and float(civ_sbc) < 100.0:
                if any(
                    "PAD-FLAT-2x2" in str(c.get("variant") or (c.get("universal") or {}).get("identity", {}).get("variant", ""))
                    for c in (wm_doc.get("components") or [])
                ):
                    foundation_mismatch = True

            needs_attention = bool(
                ur_max > 1.0
                or not verifier_passed
                or not qa_passed
                or len(relevant_clashes) > 0
                or foundation_mismatch
            )

            metrics_dict = merged_metrics
            cooling_load_kw = _derive_cooling_load_kw(meta_with_metrics)
            snapshot = _to_json_safe({
                "studio_id": target_studio,
                "trigger_studio": trigger_studio,
                "source_federated_revision_id": run.source_federated_revision_id,
                "revalidated_at": _utcnow_iso(),
                "ur_max": ur_max,
                "verifier_passed": verifier_passed,
                "qa_passed": qa_passed,
                "blocking_clash_count": len(relevant_clashes),
                "upstream_context_used": upstream_context,
                "metrics": metrics_dict,
                "foundation_recommendation": (
                    studio_meta.get("foundation_recommendation")
                    or studio_meta.get("foundation_variant_id")
                    or studio_meta.get("foundation_system")
                ),
                "beam_soffit_z": studio_meta.get("beam_soffit_z"),
                "soil_sbc_kpa": studio_meta.get("soil_sbc_kpa") or civ_sbc,
                "cooling_load_kw": cooling_load_kw,
                "cooling_capacity_tr": metrics_dict.get("cooling_capacity_tr"),
                "owner_summary": result.get("owner_summary"),
                "schedules": list(result.get("schedules") or []),
            })

            if target_wm is not None:
                target_wm.analysis_snapshot_json = snapshot
                if not needs_attention and target_wm.status == "needs_pull":
                    target_wm.status = "published"
                    if run.source_federated_revision_id is not None:
                        target_wm.published_federated_revision_id = run.source_federated_revision_id
                target_wm.updated_at = _utcnow()

            proposals: list[PendingAiProposal] = []
            if needs_attention:
                proposals = _synthesize_proposals(
                    trigger_studio=trigger_studio,
                    target_studio=target_studio,
                    ur_max=max(ur_max, 1.05 if foundation_mismatch else ur_max),
                    verifier_passed=verifier_passed and not foundation_mismatch,
                    qa_passed=qa_passed,
                    relevant_clashes=relevant_clashes,
                    fed_doc=fed_doc,
                    target_wm=target_wm,
                    upstream_context=upstream_context,
                )
                if target_wm is not None and proposals:
                    existing_props = list(target_wm.pending_ai_proposals_json or [])
                    existing_ids = {
                        str(p.get("proposal_id"))
                        for p in existing_props
                        if isinstance(p, dict) and p.get("status") == "pending"
                    }
                    new_props_dicts = [
                        _to_json_safe(p.model_dump(mode="json"))
                        for p in proposals
                        if p.proposal_id not in existing_ids
                    ]
                    if new_props_dicts:
                        target_wm.pending_ai_proposals_json = existing_props + new_props_dicts

            run.status = "attention_required" if needs_attention else "passed"
            run.completed_at = _utcnow()
            run.summary_json = _to_json_safe({
                "ur_max": ur_max,
                "verifier_passed": verifier_passed,
                "qa_passed": qa_passed,
                "blocking_clash_count": len(relevant_clashes),
                "foundation_recommendation": snapshot.get("foundation_recommendation"),
                "cooling_load_kw": snapshot.get("cooling_load_kw"),
                "soil_sbc_kpa": snapshot.get("soil_sbc_kpa"),
                "proposal_count": len(proposals),
            })
            if proposals:
                run.ai_proposal_json = _to_json_safe({"proposals": [p.model_dump(mode="json") for p in proposals]})

            event_type = "revalidation.attention_required" if needs_attention else "revalidation.completed"
            _emit_revalidation_event(
                db,
                project_id=project_id,
                event_type=event_type,
                actor_id=actor_id,
                studio_id=target_studio,
                revision_id=run.source_federated_revision_id,
                payload={
                    "run_id": run.id,
                    "trigger_studio": trigger_studio,
                    "target_studio": target_studio,
                    "status": run.status,
                    "blocking_clash_count": len(relevant_clashes),
                    "ur_max": ur_max,
                },
            )
            if proposals:
                _emit_revalidation_event(
                    db,
                    project_id=project_id,
                    event_type="proposal.created",
                    actor_id=actor_id,
                    studio_id=target_studio,
                    revision_id=run.source_federated_revision_id,
                    payload={
                        "run_id": run.id,
                        "studio_id": target_studio,
                        "proposal_ids": [p.proposal_id for p in proposals],
                        "count": len(proposals),
                    },
                )
            db.flush()
            return run
        except Exception as exc:
            logger.exception("Revalidation run %s failed: %s", run.id, exc)
            run.status = "failed"
            run.completed_at = _utcnow()
            run.summary_json = {"error": str(exc)[:500]}
            _emit_revalidation_event(
                db,
                project_id=project_id,
                event_type="revalidation.attention_required",
                actor_id=actor_id,
                studio_id=target_studio,
                revision_id=run.source_federated_revision_id,
                payload={"run_id": run.id, "target_studio": target_studio, "status": "failed", "error": str(exc)[:200]},
            )
            db.flush()
            return run

    @staticmethod
    def _is_fenced(db: Session, run: StudioRevalidationRun) -> bool:
        head = db.get(ProjectHead, run.project_id)
        if (
            head is not None
            and head.head_revision_id is not None
            and run.source_federated_revision_id is not None
            and int(head.head_revision_id) != int(run.source_federated_revision_id)
        ):
            return True
        newer = (
            db.query(StudioRevalidationRun.id)
            .filter(
                StudioRevalidationRun.project_id == run.project_id,
                StudioRevalidationRun.target_studio == run.target_studio,
                StudioRevalidationRun.id > run.id,
                StudioRevalidationRun.status != "superseded",
            )
            .first()
        )
        return newer is not None

    @staticmethod
    def _mark_superseded(db: Session, run: StudioRevalidationRun, *, reason: str) -> None:
        head = db.get(ProjectHead, run.project_id)
        run.status = "superseded"
        run.completed_at = _utcnow()
        summary = dict(run.summary_json or {})
        summary["superseded_reason"] = reason
        if head is not None and head.head_revision_id is not None:
            summary["head_revision_id"] = head.head_revision_id
        run.summary_json = summary
        db.flush()
