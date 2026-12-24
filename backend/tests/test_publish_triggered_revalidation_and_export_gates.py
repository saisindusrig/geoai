"""M3 Tests: Publish-Triggered Auto-Revalidation DAG, AI Proposals, Export Gates & Fast SSE."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import io
import json
from typing import Any
import zipfile

from app.core.project_access import ALL_STUDIOS, upsert_project_member
from app.core.security import create_access_token
from app.db.models import (
    BimCoordinationIssue,
    ModelRevision,
    Project,
    ProjectEvent,
    ProjectHead,
    StudioRevalidationRun,
    StudioWorkingModel,
    User,
)
from app.services.assistant.jargon_linter import lint_plain_english
from app.services.governance.export_readiness_gate import ExportReadinessGate
from app.services.governance.revalidation_orchestrator import RevalidationOrchestrator, notify_sse_wakeup


def _auth(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


_DEFAULT_VARIANT_BY_CATALOG = {
    "arch_masonry_cavity_wall": "EXT-AAC-230-CAVITY",
    "str_rcc_column": "RCC-COL-400X400",
    "str_rcc_beam": "RCC-BM-300X500",
    "mep_hvac_duct_rect": "DUCT-600X300",
    "geo.shallow.pad_footing": "PAD-FLAT-2x2",
}

_DEFAULT_PROFILE_BY_CATALOG = {
    "arch_masonry_cavity_wall": "masonry_wall",
    "str_rcc_column": "rcc_column",
    "str_rcc_beam": "rcc_beam",
    "mep_hvac_duct_rect": "mep_duct_rect",
    "geo.shallow.pad_footing": "sloped_footing",
}


def _with_universal(comp: dict[str, Any], *, family: str, detailing: dict[str, Any] | None = None) -> dict[str, Any]:
    size = (comp.get("geometry") or {}).get("size") or [1.0, 1.0, 1.0]
    w, d, h = float(size[0]), float(size[1]), float(size[2])
    vol = round(w * d * h, 4)
    mat = comp.get("material") or {"family": "concrete", "density_kg_m3": 2400.0}
    dens = float(mat.get("density_kg_m3") or (7850.0 if mat.get("family") == "steel" else 2400.0))
    cat_id = str(comp["catalog_id"])
    variant_id = str(comp.get("variant") or _DEFAULT_VARIANT_BY_CATALOG.get(cat_id) or "STD")
    profile = _DEFAULT_PROFILE_BY_CATALOG.get(cat_id, "box")
    comp["universal"] = {
        "identity": {
            "component_id": comp["id"],
            "catalog_id": cat_id,
            "family": family,
            "variant": variant_id,
        },
        "geometry": {
            "profile": profile,
            "width_mm": w * 1000.0,
            "thickness_mm": d * 1000.0,
            "height_mm": h * 1000.0,
            "length_mm": max(w, d, h) * 1000.0,
        },
        "material": {"family": str(mat.get("family") or "concrete"), "grade": str(mat.get("name") or "STD"), "density_kg_m3": dens},
        "quantities": {"volume_m3": vol, "mass_kg": round(vol * dens, 2), "length_m": max(w, d, h), "area_m2": round(w * d, 3)},
    }
    if detailing:
        comp.setdefault("metadata", {}).update(detailing)
    return comp


def _arch_wall(comp_id: str = "arch-wall-1", *, x: float = 4.0, y: float = 0.0, length: float = 4.0) -> dict[str, Any]:
    return _with_universal({
        "id": comp_id,
        "name": f"Exterior Wall {comp_id}",
        "category": "wall",
        "catalog_id": "arch_masonry_cavity_wall",
        "identity": {"component_id": comp_id, "catalog_id": "arch_masonry_cavity_wall"},
        "visible": True,
        "locked": False,
        "geometry": {"kind": "box", "size": [length, 0.23, 3.0]},
        "transform": {"position": [x, y, 1.5], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"name": "AAC Masonry", "family": "masonry", "color": "#E7DFD1", "roughness": 0.8, "metalness": 0.0},
    }, family="masonry_wall")


def _str_column(comp_id: str = "str-col-1", *, x: float = 0.0, y: float = 0.0, h: float = 3.2) -> dict[str, Any]:
    return _with_universal({
        "id": comp_id,
        "name": f"RCC Column {comp_id}",
        "category": "columns",
        "catalog_id": "str_rcc_column",
        "identity": {"component_id": comp_id, "catalog_id": "str_rcc_column"},
        "visible": True,
        "locked": False,
        "geometry": {"kind": "box", "size": [0.45, 0.45, h]},
        "transform": {"position": [x, y, h / 2.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"name": "M30 Concrete", "family": "concrete", "color": "#94a3b8", "roughness": 0.75, "metalness": 0.05},
    }, family="rcc_column", detailing={"rebar_cage": {"main_bars": "8-T16", "ties": "T8@150"}})


def _str_beam(
    comp_id: str = "str-beam-1",
    *,
    x: float = 2.0,
    y: float = 0.0,
    z: float = 3.0,
    length: float = 4.0,
    depth: float = 0.45,
) -> dict[str, Any]:
    return _with_universal({
        "id": comp_id,
        "name": f"RCC Beam {comp_id}",
        "category": "beams",
        "catalog_id": "str_rcc_beam",
        "identity": {"component_id": comp_id, "catalog_id": "str_rcc_beam"},
        "visible": True,
        "locked": False,
        "geometry": {"kind": "box", "size": [length, 0.35, depth]},
        "transform": {"position": [x, y, z], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"name": "M30 Concrete", "family": "concrete", "color": "#64748b", "roughness": 0.75, "metalness": 0.05},
    }, family="rcc_beam", detailing={"rebar_cage": {"top": "3-T16", "bottom": "4-T16"}})


def _mep_duct(comp_id: str = "mep-duct-1", *, x: float = 2.0, y: float = 0.0, z: float = 3.0) -> dict[str, Any]:
    return _with_universal({
        "id": comp_id,
        "name": f"Supply Duct {comp_id}",
        "category": "mep",
        "catalog_id": "mep_hvac_duct_rect",
        "identity": {"component_id": comp_id, "catalog_id": "mep_hvac_duct_rect"},
        "visible": True,
        "locked": False,
        "geometry": {"kind": "box", "size": [1.5, 0.4, 0.3]},
        "transform": {"position": [x, y, z], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"name": "GI Sheet", "family": "steel", "color": "#38bdf8", "roughness": 0.4, "metalness": 0.7},
    }, family="hvac_duct")


def _civil_footing(comp_id: str = "civ-ftg-1", *, x: float = 0.0, y: float = 0.0) -> dict[str, Any]:
    return _with_universal({
        "id": comp_id,
        "name": f"Pad Footing {comp_id}",
        "category": "footings",
        "catalog_id": "geo.shallow.pad_footing",
        "identity": {"component_id": comp_id, "catalog_id": "geo.shallow.pad_footing"},
        "visible": True,
        "locked": False,
        "geometry": {"kind": "box", "size": [1.8, 1.8, 0.5]},
        "transform": {"position": [x, y, -0.25], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"name": "M25 Concrete", "family": "concrete", "color": "#8C9AAB", "roughness": 0.85, "metalness": 0.0},
    }, family="pad_footing", detailing={"rebar_cage": {"mesh": "T12@150 B/W"}})


def _seed_team(db_session, *, name: str = "M3 Federated Tower"):
    owner = User(id=301, name="Owner", email="m3-owner@studio.test", role="admin", plan="admin")
    arch_ed = User(id=302, name="Arch Editor", email="m3-arch@studio.test", role="user", plan="free")
    str_ed = User(id=303, name="Struct Editor", email="m3-str@studio.test", role="user", plan="free")
    mep_ed = User(id=304, name="MEPF Editor", email="m3-mep@studio.test", role="user", plan="free")
    civ_ed = User(id=305, name="Civil Editor", email="m3-civ@studio.test", role="user", plan="free")
    reviewer = User(id=306, name="PE Reviewer", email="m3-rev@studio.test", role="user", plan="free")
    db_session.add_all([owner, arch_ed, str_ed, mep_ed, civ_ed, reviewer])
    db_session.flush()

    proj = Project(
        user_id=owner.id,
        name=name,
        project_type="building",
        center_lat=12.9716,
        center_lng=77.5946,
    )
    db_session.add(proj)
    db_session.flush()

    upsert_project_member(db_session, proj, arch_ed.id, "editor", ["architecture"])
    upsert_project_member(db_session, proj, str_ed.id, "editor", ["structural"])
    upsert_project_member(db_session, proj, mep_ed.id, "editor", ["mepf"])
    upsert_project_member(db_session, proj, civ_ed.id, "editor", ["civil"])
    upsert_project_member(db_session, proj, reviewer.id, "reviewer", [])
    db_session.commit()
    return {
        "project": proj,
        "owner": owner,
        "arch_ed": arch_ed,
        "str_ed": str_ed,
        "mep_ed": mep_ed,
        "civ_ed": civ_ed,
        "reviewer": reviewer,
    }


def test_arch_publish_triggers_real_structural_and_mepf_revalidation_and_dag_handlers(client, db_session):
    team = _seed_team(db_session, name="M3 Arch Triggered Revalidation")
    proj = team["project"]
    arch_hdr = _auth(team["arch_ed"])
    str_hdr = _auth(team["str_ed"])
    mep_hdr = _auth(team["mep_ed"])
    owner_hdr = _auth(team["owner"])

    # 1. Run Architecture with target="working_model" -> persists to StudioWorkingModel WITHOUT writing ModelRevision
    rev_count_before = db_session.query(ModelRevision).filter_by(project_id=proj.id).count()
    r_run = client.post(
        f"/api/projects/{proj.id}/studios/architecture/run",
        headers=arch_hdr,
        json={
            "prompt": "3-storey 24m x 16m office building",
            "parameters": {"target_wwr": 0.30, "u_value_w_m2k": 1.6, "num_storeys": 3},
            "target": "working_model",
            "persist_revision": True,
        },
    )
    assert r_run.status_code == 200, r_run.text
    assert r_run.json()["etag"]
    assert db_session.query(ModelRevision).filter_by(project_id=proj.id).count() == rev_count_before

    arch_wm = client.get(f"/api/v2/projects/{proj.id}/studios/architecture/working-model", headers=arch_hdr).json()
    assert arch_wm["status"] == "draft"
    assert len(arch_wm["authoritative_doc"]["components"]) >= 1

    # Initialize Structural & MEPF working models so their snapshots get updated cleanly
    client.get(f"/api/v2/projects/{proj.id}/studios/structural/working-model", headers=str_hdr)
    client.get(f"/api/v2/projects/{proj.id}/studios/mepf/working-model", headers=mep_hdr)

    # 2. Save clean Architecture draft with low WWR (0.25) and publish -> triggers real Structural & MEPF revalidation
    d_arch1 = client.put(
        f"/api/v2/projects/{proj.id}/studios/architecture/draft",
        headers={**arch_hdr, "If-Match": arch_wm["working_etag"]},
        json={
            "components": [_arch_wall("w-1", x=4.0, y=0.0)],
            "studio_parameters": {
                "target_wwr": 0.25,
                "u_value_w_m2k": 1.4,
                "num_storeys": 2,
                "floor_to_floor_m": 3.5,
                "footprint_width_m": 20.0,
                "footprint_depth_m": 15.0,
            },
        },
    ).json()
    p_arch1 = client.post(
        f"/api/v2/projects/{proj.id}/studios/architecture/publish",
        headers={**arch_hdr, "If-Match": d_arch1["working_etag"]},
        json={"comment": "Arch v1 low WWR"},
    )
    assert p_arch1.status_code == 200, p_arch1.text

    runs_v1 = (
        db_session.query(StudioRevalidationRun)
        .filter(StudioRevalidationRun.project_id == proj.id)
        .order_by(StudioRevalidationRun.id.asc())
        .all()
    )
    targets_v1 = {r.target_studio for r in runs_v1}
    assert {"structural", "mepf"} <= targets_v1
    assert all(r.status in ("passed", "attention_required") for r in runs_v1)

    mep_wm_row1 = db_session.query(StudioWorkingModel).filter_by(project_id=proj.id, studio_id="mepf").first()
    assert mep_wm_row1 is not None and isinstance(mep_wm_row1.analysis_snapshot_json, dict)
    cooling_v1 = float(mep_wm_row1.analysis_snapshot_json.get("cooling_load_kw") or 0.0)
    assert cooling_v1 > 0.0
    assert "arch_stub" not in json.dumps(mep_wm_row1.analysis_snapshot_json)

    # 3. Publish Architecture v2 with doubled glazing WWR (0.78) & higher U-value (4.5) & 5 storeys -> cooling load increases deterministically!
    d_arch2 = client.put(
        f"/api/v2/projects/{proj.id}/studios/architecture/draft",
        headers={**arch_hdr, "If-Match": p_arch1.json()["working_etag"]},
        json={
            "components": [_arch_wall("w-1", x=4.0, y=0.0)],
            "studio_parameters": {
                "target_wwr": 0.78,
                "u_value_w_m2k": 4.5,
                "num_storeys": 5,
                "floor_to_floor_m": 4.0,
                "footprint_width_m": 28.0,
                "footprint_depth_m": 20.0,
            },
        },
    ).json()
    p_arch2 = client.post(
        f"/api/v2/projects/{proj.id}/studios/architecture/publish",
        headers={**arch_hdr, "If-Match": d_arch2["working_etag"]},
        json={"comment": "Arch v2 high glazing & 5 storeys"},
    )
    assert p_arch2.status_code == 200, p_arch2.text
    db_session.expire_all()
    mep_wm_row2 = db_session.query(StudioWorkingModel).filter_by(project_id=proj.id, studio_id="mepf").first()
    cooling_v2 = float((mep_wm_row2.analysis_snapshot_json or {}).get("cooling_load_kw") or 0.0)
    assert cooling_v2 > cooling_v1, f"Expected higher cooling load on larger/high-WWR building ({cooling_v2} vs {cooling_v1})"

    # 4. POST /studios/propagate with recalculate=True uses real DAG handlers (non-empty recalculated_nodes)
    r_prop = client.post(
        f"/api/projects/{proj.id}/studios/propagate",
        headers=owner_hdr,
        json={
            "trigger_node": "arch_spatial_program_and_massing",
            "state": {"target_wwr": 0.65, "num_storeys": 4},
            "recalculate": True,
        },
    )
    assert r_prop.status_code == 200, r_prop.text
    prop_data = r_prop.json()
    assert len(prop_data["recalculated_nodes"]) >= 1
    assert "frame_topology_and_2nd_order_analysis" in prop_data["recalculated_nodes"]


def test_civil_sbc_publish_triggers_structural_foundation_revalidation(client, db_session):
    team = _seed_team(db_session, name="M3 Civil SBC Foundation Revalidation")
    proj = team["project"]
    str_hdr = _auth(team["str_ed"])
    civ_hdr = _auth(team["civ_ed"])

    # Structural publishes with shallow PAD-FLAT-2x2 pad footing metadata
    str_wm = client.get(f"/api/v2/projects/{proj.id}/studios/structural/working-model", headers=str_hdr).json()
    pad_comp = _str_column("str-col-1", x=0.0, y=0.0)
    pad_comp["variant"] = "PAD-FLAT-2x2"
    str_d = client.put(
        f"/api/v2/projects/{proj.id}/studios/structural/draft",
        headers={**str_hdr, "If-Match": str_wm["working_etag"]},
        json={
            "components": [pad_comp, _str_beam("str-beam-1", x=2.0, y=0.0, z=3.2)],
            "studio_parameters": {"soil_sbc_kpa": 220.0, "num_storeys": 4},
        },
    ).json()
    p_str = client.post(
        f"/api/v2/projects/{proj.id}/studios/structural/publish",
        headers={**str_hdr, "If-Match": str_d["working_etag"]},
        json={"comment": "Structural initial pad footing"},
    )
    assert p_str.status_code == 200, p_str.text
    str_doc_sha_before = p_str.json()["working_doc_sha256"]

    # Civil publishes soft-soil geotech report (soil_sbc_kpa = 65.0 kPa)
    civ_wm = client.get(f"/api/v2/projects/{proj.id}/studios/civil/working-model", headers=civ_hdr).json()
    civ_d = client.put(
        f"/api/v2/projects/{proj.id}/studios/civil/draft",
        headers={**civ_hdr, "If-Match": civ_wm["working_etag"]},
        json={
            "components": [_civil_footing("civ-ftg-1", x=0.0, y=0.0)],
            "studio_parameters": {
                "soil_sbc_kpa": 65.0,
                "water_table_m": 1.2,
                "soil_sbc_provenance": "MEASURED_GEOTECH",
            },
        },
    ).json()
    p_civ = client.post(
        f"/api/v2/projects/{proj.id}/studios/civil/publish",
        headers={**civ_hdr, "If-Match": civ_d["working_etag"]},
        json={"comment": "Soft clay geotechnical SBC 65 kPa"},
    )
    assert p_civ.status_code == 200, p_civ.text

    db_session.expire_all()
    civ_reval = (
        db_session.query(StudioRevalidationRun)
        .filter_by(project_id=proj.id, trigger_studio="civil", target_studio="structural")
        .order_by(StudioRevalidationRun.id.desc())
        .first()
    )
    assert civ_reval is not None
    assert civ_reval.status == "attention_required"

    str_row = db_session.query(StudioWorkingModel).filter_by(project_id=proj.id, studio_id="structural").first()
    assert str_row is not None
    snap = str_row.analysis_snapshot_json or {}
    assert float(snap.get("soil_sbc_kpa") or 0.0) == 65.0
    assert str(snap.get("foundation_recommendation") or "") != "PAD-FLAT-2x2"
    # Non-destructive: Structural authoritative draft document is untouched, proposal synthesized in plain English
    assert str_row.working_doc_sha256 == str_doc_sha_before
    proposals = list(str_row.pending_ai_proposals_json or [])
    assert len(proposals) >= 1
    assert lint_plain_english(proposals[-1]["plain_english_summary"]).passed is True


def test_str_mep_clash_creates_proposal_and_blocks_all_certified_exports_until_resolved(client, db_session):
    team = _seed_team(db_session, name="M3 Clash Proposal & Export Gates")
    proj = team["project"]
    arch_hdr = _auth(team["arch_ed"])
    str_hdr = _auth(team["str_ed"])
    mep_hdr = _auth(team["mep_ed"])
    civ_hdr = _auth(team["civ_ed"])
    rev_hdr = _auth(team["reviewer"])

    # Seed Architecture, Structural (with grounded column+beam), and Civil (with alignment_spec + confirmed geotech)
    arch_wm = client.get(f"/api/v2/projects/{proj.id}/studios/architecture/working-model", headers=arch_hdr).json()
    arch_d = client.put(
        f"/api/v2/projects/{proj.id}/studios/architecture/draft",
        headers={**arch_hdr, "If-Match": arch_wm["working_etag"]},
        json={"components": [_arch_wall("arch-wall-1", x=4.0, y=4.0)]},
    ).json()
    p_arch = client.post(
        f"/api/v2/projects/{proj.id}/studios/architecture/publish",
        headers={**arch_hdr, "If-Match": arch_d["working_etag"]},
        json={"comment": "Arch base"},
    )
    assert p_arch.status_code == 200, p_arch.text

    civ_wm = client.get(f"/api/v2/projects/{proj.id}/studios/civil/working-model", headers=civ_hdr).json()
    civ_align = {
        "alignment_name": "Project Access Road",
        "pis_xy_m": [[0.0, 0.0], [120.0, 0.0], [240.0, 80.0]],
        "design_speed_kmh": 50.0,
    }
    civ_d = client.put(
        f"/api/v2/projects/{proj.id}/studios/civil/draft",
        headers={**civ_hdr, "If-Match": civ_wm["working_etag"]},
        json={
            "components": [_civil_footing("civ-ftg-1", x=0.0, y=0.0)],
            "studio_parameters": {
                "soil_sbc_kpa": 240.0,
                "soil_sbc_provenance": "MEASURED_GEOTECH",
                "alignment_spec": civ_align,
            },
            "analysis_snapshot": {"alignment_spec": civ_align, "soil_sbc_kpa": 240.0},
        },
    ).json()
    # Persist alignment_spec inside authoritative_doc.studio_snapshot so federated merge carries it into metadata.studios.civil
    civ_row = db_session.query(StudioWorkingModel).filter_by(project_id=proj.id, studio_id="civil").first()
    civ_auth = dict(civ_row.authoritative_doc_json)
    civ_auth["studio_snapshot"] = {"alignment_spec": civ_align, "soil_sbc_kpa": 240.0, "soil_sbc_provenance": "MEASURED_GEOTECH"}
    civ_row.authoritative_doc_json = civ_auth
    db_session.commit()
    p_civ = client.post(
        f"/api/v2/projects/{proj.id}/studios/civil/publish",
        headers={**civ_hdr, "If-Match": civ_d["working_etag"]},
        json={"comment": "Civil base + alignment"},
    )
    assert p_civ.status_code == 200, p_civ.text

    str_wm = client.get(f"/api/v2/projects/{proj.id}/studios/structural/working-model", headers=str_hdr).json()
    str_d = client.put(
        f"/api/v2/projects/{proj.id}/studios/structural/draft",
        headers={**str_hdr, "If-Match": str_wm["working_etag"]},
        json={
            "components": [
                _str_column("str-col-1", x=0.0, y=0.0, h=3.2),
                _str_beam("str-beam-1", x=2.0, y=0.0, z=3.0, length=4.0, depth=0.45),
            ]
        },
    ).json()
    p_str = client.post(
        f"/api/v2/projects/{proj.id}/studios/structural/publish",
        headers={**str_hdr, "If-Match": str_d["working_etag"]},
        json={"comment": "Structural frame"},
    )
    assert p_str.status_code == 200, p_str.text

    # MEPF publishes a duct that directly penetrates str-beam-1 (x=2.0, y=0.0, z=3.0)
    mep_wm = client.get(f"/api/v2/projects/{proj.id}/studios/mepf/working-model", headers=mep_hdr).json()
    mep_d = client.put(
        f"/api/v2/projects/{proj.id}/studios/mepf/draft",
        headers={**mep_hdr, "If-Match": mep_wm["working_etag"]},
        json={"components": [_mep_duct("mep-duct-1", x=2.0, y=0.0, z=3.0)]},
    ).json()
    rev_count_pre = db_session.query(ModelRevision).filter_by(project_id=proj.id).count()
    p_mep_clash = client.post(
        f"/api/v2/projects/{proj.id}/studios/mepf/publish",
        headers={**mep_hdr, "If-Match": mep_d["working_etag"]},
        json={"comment": "MEPF duct clashing with beam"},
    )
    assert p_mep_clash.status_code == 200, p_mep_clash.text
    rev_id_clashed = p_mep_clash.json()["federated_head_revision_id"]
    assert db_session.query(ModelRevision).filter_by(project_id=proj.id).count() == rev_count_pre + 1

    # Verify BimCoordinationIssue created & non-destructive PendingAiProposal generated
    db_session.expire_all()
    open_clashes = (
        db_session.query(BimCoordinationIssue)
        .filter_by(project_id=proj.id, status="open")
        .all()
    )
    assert len(open_clashes) >= 1
    str_row = db_session.query(StudioWorkingModel).filter_by(project_id=proj.id, studio_id="structural").first()
    str_proposals = [p for p in (str_row.pending_ai_proposals_json or []) if p.get("status") == "pending"]
    assert len(str_proposals) >= 1
    assert lint_plain_english(str_proposals[0]["plain_english_summary"]).passed is True
    assert db_session.query(ModelRevision).filter_by(project_id=proj.id).count() == rev_count_pre + 1

    # Verify ALL certified endpoints return 409 EXPORT_BLOCKED_BY_QUALITY_GATE
    from app.services.private_publication import document_digest

    clashed_rev = db_session.get(ModelRevision, rev_id_clashed)
    assert clashed_rev is not None
    r_signoff_block = client.post(
        f"/api/projects/{proj.id}/engineering-signoff",
        headers=rev_hdr,
        json={
            "revision_id": rev_id_clashed,
            "document_sha256": document_digest(clashed_rev),
            "reviewer_name": "Er. Kavita Rao",
            "license_id": "PE-IN-90112",
            "design_code": "IS",
            "confirmed_site_geotech": True,
        },
    )
    assert r_signoff_block.status_code == 409, r_signoff_block.text
    assert r_signoff_block.json()["detail"]["code"] == "EXPORT_BLOCKED_BY_QUALITY_GATE"
    assert len(r_signoff_block.json()["detail"]["blockers"]) >= 1

    for url in (
        f"/api/projects/{proj.id}/exports/model.ifc",
        f"/api/projects/{proj.id}/exports/model.step",
        f"/api/projects/{proj.id}/exports/deliverables.zip",
        f"/api/projects/{proj.id}/studios/civil/exports/landxml",
        f"/api/projects/{proj.id}/studios/civil/exports/alignment.ifc",
        f"/api/v2/projects/{proj.id}/studios/structural/cad2d/exports/publish-batch?format=zip&draft_preview=false",
    ):
        r_blk = client.get(url, headers=rev_hdr)
        assert r_blk.status_code == 409, f"Expected 409 on {url}, got {r_blk.status_code}: {r_blk.text}"
        detail = r_blk.json()["detail"]
        assert detail["code"] == "EXPORT_BLOCKED_BY_QUALITY_GATE"
        assert any(b.get("target_stage") == "review" for b in detail["blockers"])

    # Approve blocked -> 409 APPROVAL_BLOCKED
    r_app_blk = client.post(
        f"/api/v2/projects/{proj.id}/studios/structural/approve",
        headers=rev_hdr,
        json={"note": "Try approve during clash"},
    )
    assert r_app_blk.status_code == 409
    assert r_app_blk.json()["detail"]["code"] == "APPROVAL_BLOCKED"

    # Verify ?draft_preview=true works with preliminary_preview headers & notice
    r_prev_ifc = client.get(f"/api/projects/{proj.id}/exports/model.ifc?draft_preview=true", headers=rev_hdr)
    assert r_prev_ifc.status_code == 200, r_prev_ifc.text
    assert r_prev_ifc.headers.get("X-Struvo-Report-Mode") == "preliminary_preview"
    assert "PRELIMINARY" in (r_prev_ifc.headers.get("X-Struvo-Preliminary-Stamp") or "")

    r_prev_zip = client.get(f"/api/projects/{proj.id}/exports/deliverables.zip?draft_preview=true", headers=rev_hdr)
    assert r_prev_zip.status_code == 200, r_prev_zip.text
    assert r_prev_zip.headers.get("X-Struvo-Report-Mode") == "preliminary_preview"
    with zipfile.ZipFile(io.BytesIO(r_prev_zip.content), "r") as zf:
        assert "PRELIMINARY_NOTICE.txt" in zf.namelist()

    r_prev_landxml = client.get(f"/api/projects/{proj.id}/studios/civil/exports/landxml?draft_preview=true", headers=rev_hdr)
    assert r_prev_landxml.status_code == 200, r_prev_landxml.text
    assert r_prev_landxml.headers.get("X-Struvo-Report-Mode") == "preliminary_preview"

    # Now MEPF pulls updates & moves duct below beam soffit (z=2.2) and publishes -> clash resolves!
    mep_pull = client.post(
        f"/api/v2/projects/{proj.id}/studios/mepf/pull",
        headers=mep_hdr,
        json={"preserve_draft": True},
    ).json()
    mep_fix_d = client.put(
        f"/api/v2/projects/{proj.id}/studios/mepf/draft",
        headers={**mep_hdr, "If-Match": mep_pull["working_etag"]},
        json={"components": [_mep_duct("mep-duct-1", x=2.0, y=0.0, z=2.2)]},
    ).json()
    p_mep_clean = client.post(
        f"/api/v2/projects/{proj.id}/studios/mepf/publish",
        headers={**mep_hdr, "If-Match": mep_fix_d["working_etag"]},
        json={"comment": "Lower duct below beam soffit"},
    )
    assert p_mep_clean.status_code == 200, p_mep_clean.text

    # Clash auto-resolved and downstream revalidations passed without circular re-publish deadlocks
    db_session.expire_all()
    assert (
        db_session.query(BimCoordinationIssue)
        .filter_by(project_id=proj.id, status="open")
        .count()
        == 0
    )

    # Now ALL certified exports & engineering signoff SUCCEED (200)!
    r_ifc_ok = client.get(f"/api/projects/{proj.id}/exports/model.ifc", headers=rev_hdr)
    assert r_ifc_ok.status_code == 200, r_ifc_ok.text
    assert r_ifc_ok.headers.get("X-Struvo-Report-Mode") == "verified_release"

    r_landxml_ok = client.get(f"/api/projects/{proj.id}/studios/civil/exports/landxml", headers=rev_hdr)
    assert r_landxml_ok.status_code == 200, r_landxml_ok.text
    r_align_ifc_ok = client.get(f"/api/projects/{proj.id}/studios/civil/exports/alignment.ifc", headers=rev_hdr)
    assert r_align_ifc_ok.status_code == 200, r_align_ifc_ok.text
    r_batch_ok = client.get(
        f"/api/v2/projects/{proj.id}/studios/structural/cad2d/exports/publish-batch?format=zip&draft_preview=false",
        headers=rev_hdr,
    )
    assert r_batch_ok.status_code == 200, r_batch_ok.text

    r_zip_ok = client.get(f"/api/projects/{proj.id}/exports/deliverables.zip", headers=rev_hdr)
    assert r_zip_ok.status_code == 200, r_zip_ok.text
    assert r_zip_ok.headers.get("X-Struvo-Report-Mode") == "verified_release"
    with zipfile.ZipFile(io.BytesIO(r_zip_ok.content), "r") as zf:
        names = set(zf.namelist())
        assert "manifest.json" in names
        assert "PRELIMINARY_NOTICE.txt" not in names
        assert "shared/boq_cost_summary.json" in names
        assert "shared/engineering_dossier.json" in names
        assert "shared/model.ifc" in names
        assert "architecture/deliverables.json" in names
        assert "architecture/iso5457_sheets.dxf" in names
        assert "structural/deliverables.json" in names
        assert "mepf/deliverables.json" in names
        assert "civil/deliverables.json" in names
        assert "civil/alignment.xml" in names
        assert "civil/alignment_ifc4x3.ifc" in names

    from app.services.governance.license_registry import submit_credential, verify_credential
    from app.services.private_publication import document_digest

    clean_rev_id = p_mep_clean.json()["federated_head_revision_id"]
    clean_rev = db_session.get(ModelRevision, clean_rev_id)
    assert clean_rev is not None
    clean_doc = dict(clean_rev.document_json or {})
    for c in clean_doc.get("components") or []:
        if c.get("id") == "str-col-1":
            c.setdefault("metadata", {})["baseplate"] = {"width_mm": 500.0, "thickness_mm": 25.0}
    clean_meta = dict(clean_doc.get("metadata") or {})
    clean_meta["solver_meta"] = {"converged": True, "convergence_code": 0}
    clean_meta["ids_validation"] = {"passed": True, "ruleset": "verified_v2"}
    clean_meta["governance"] = {
        "readiness_state": "COMPUTATIONALLY_VERIFIED",
        "readiness_blockers": [],
        "compliance_claim_allowed": True,
        "compliance_disclaimer": "Pending licensed engineer sign-off.",
        "assumed_inputs": [],
        "code_coverage": [
            {
                "code_id": "IS_456_2000",
                "jurisdiction": "IN",
                "standard": "IS 456",
                "edition": "2000",
                "amendments": [],
                "catalog_edition": None,
                "check_coverage": {"flexure": "SUPPORTED"},
                "unsupported_reasons": {},
            }
        ],
        "audit_entries": [
            {
                "check_id": "federated_structural_check",
                "discipline": "RCC",
                "title": "Federated RCC Check",
                "inputs": [
                    {
                        "name": "moment_knm",
                        "value": 120.0,
                        "unit": "kN*m",
                        "source": "SITE_DATA",
                    }
                ],
                "formula": "Mu <= Mu_lim",
                "substitution": "120.0 <= 166.7 kN*m",
                "si_units": "[kN, m]",
                "code_standard": "IS 456",
                "code_edition": "2000",
                "code_clause": "Cl. 38",
                "demand_value": 120.0,
                "capacity_value": 166.7,
                "utilization_ratio": 0.72,
                "status": "PASS",
                "assumptions": [],
                "coverage": "SUPPORTED",
                "solver_version": "test-1.0",
                "timestamp_utc": "2026-12-23T00:00:00+00:00",
            }
        ],
        "independent_verification": {
            "verifier_id": "FederatedGovernanceTestVerifier",
            "verifier_version": "1.0.0",
            "passed": True,
            "global_equilibrium_residual_kn": 0.0,
            "deltas": [
                {
                    "check_id": "equilibrium_fy",
                    "primary_value": 100.0,
                    "independent_value": 100.0,
                    "rel_diff": 0.0,
                    "tolerance": 0.01,
                    "passed": True,
                }
            ],
            "blockers": [],
        },
        "dependency_trace": [],
        "solver_version": "test-1.0",
    }
    clean_doc["metadata"] = clean_meta
    clean_rev.document_json = clean_doc
    db_session.commit()
    db_session.refresh(clean_rev)
    clean_sha = document_digest(clean_rev)

    cred = submit_credential(
        db_session,
        user_id=team["reviewer"].id,
        license_number="PE-IN-90112",
        licensing_authority="IEI India",
        jurisdiction="IS",
        disciplines=["structural", "architecture", "mepf", "civil"],
        evidence_document_sha256="b" * 64,
        expires_at=datetime.now(timezone.utc) + timedelta(days=365),
    )
    verify_credential(
        db_session,
        credential_id=cred.id,
        admin_user_id=team["owner"].id,
        verification_method="ADMIN_DOCUMENT_ATTESTATION",
    )

    r_signoff_ok = client.post(
        f"/api/projects/{proj.id}/engineering-signoff",
        headers=rev_hdr,
        json={
            "revision_id": clean_rev.id,
            "document_sha256": clean_sha,
            "reviewer_name": "Er. Kavita Rao",
            "license_id": "PE-IN-90112",
            "credential_id": cred.id,
            "design_code": "IS",
            "confirmed_site_geotech": True,
        },
    )
    assert r_signoff_ok.status_code == 200, r_signoff_ok.text
    assert r_signoff_ok.json()["status"] == "PROFESSIONALLY_APPROVED"


def test_revalidation_supersession_head_fencing_and_draft_preservation(client, db_session):
    team = _seed_team(db_session, name="M3 Supersession & Fencing")
    proj = team["project"]
    arch_hdr = _auth(team["arch_ed"])
    str_hdr = _auth(team["str_ed"])
    mep_hdr = _auth(team["mep_ed"])
    rev_hdr = _auth(team["reviewer"])

    # Create rev1 via Arch publish
    arch_wm = client.get(f"/api/v2/projects/{proj.id}/studios/architecture/working-model", headers=arch_hdr).json()
    arch_d = client.put(
        f"/api/v2/projects/{proj.id}/studios/architecture/draft",
        headers={**arch_hdr, "If-Match": arch_wm["working_etag"]},
        json={"components": [_arch_wall("w-1", x=4.0, y=0.0)]},
    ).json()
    p1 = client.post(
        f"/api/v2/projects/{proj.id}/studios/architecture/publish",
        headers={**arch_hdr, "If-Match": arch_d["working_etag"]},
        json={"comment": "Arch v1"},
    ).json()
    rev1_id = p1["federated_head_revision_id"]

    # Put Structural in "draft" and MEPF in "rejected"
    str_wm = client.get(f"/api/v2/projects/{proj.id}/studios/structural/working-model", headers=str_hdr).json()
    client.put(
        f"/api/v2/projects/{proj.id}/studios/structural/draft",
        headers={**str_hdr, "If-Match": str_wm["working_etag"]},
        json={"components": [_str_column("str-col-1", x=0.0, y=0.0)]},
    )
    client.post(
        f"/api/v2/projects/{proj.id}/studios/mepf/reject",
        headers=rev_hdr,
        json={"reason": "Duct sizing requires adjustment"},
    )

    # Queue run1 bound to rev1_id (without inline execution)
    runs_1 = RevalidationOrchestrator.schedule_after_publish(
        db_session,
        proj.id,
        None,
        "architecture",
        rev1_id,
        run_inline=False,
    )
    db_session.commit()
    old_str_run = next(r for r in runs_1 if r.target_studio == "structural")

    # Arch publishes v2 -> rev2_id (advances ProjectHead.head_revision_id)
    arch_d2 = client.put(
        f"/api/v2/projects/{proj.id}/studios/architecture/draft",
        headers={**arch_hdr, "If-Match": p1["working_etag"]},
        json={"components": [_arch_wall("w-1", x=5.0, y=0.0)]},
    ).json()
    p2 = client.post(
        f"/api/v2/projects/{proj.id}/studios/architecture/publish",
        headers={**arch_hdr, "If-Match": arch_d2["working_etag"]},
        json={"comment": "Arch v2"},
    ).json()
    rev2_id = p2["federated_head_revision_id"]
    assert rev2_id > rev1_id

    db_session.expire_all()
    # Uncommitted draft & rejected statuses MUST be preserved!
    str_row = db_session.query(StudioWorkingModel).filter_by(project_id=proj.id, studio_id="structural").first()
    mep_row = db_session.query(StudioWorkingModel).filter_by(project_id=proj.id, studio_id="mepf").first()
    assert str_row.status == "draft"
    assert mep_row.status == "rejected"

    # Older queued run must be superseded; re-executing it must abort via head fencing without overwriting snapshot
    old_run_refreshed = db_session.get(StudioRevalidationRun, old_str_run.id)
    assert old_run_refreshed.status == "superseded"
    snap_before = dict(str_row.analysis_snapshot_json or {})
    old_run_refreshed.status = "queued"  # simulate delayed worker picking up stale job
    db_session.commit()
    res_fenced = RevalidationOrchestrator.execute_revalidation_run(db_session, old_run_refreshed.id)
    db_session.commit()
    assert res_fenced is not None and res_fenced.status == "superseded"
    db_session.refresh(str_row)
    assert dict(str_row.analysis_snapshot_json or {}) == snap_before


def test_sse_events_and_redis_fallback(client, db_session, monkeypatch):
    from app.core.config import settings

    team = _seed_team(db_session, name="M3 Fast SSE")
    proj = team["project"]
    arch_hdr = _auth(team["arch_ed"])
    owner_hdr = _auth(team["owner"])

    # Even if REDIS_URL points to an unavailable endpoint, notify_sse_wakeup & SSE route degrade gracefully
    monkeypatch.setattr(settings, "REDIS_URL", "redis://127.0.0.1:63999/0")
    notify_sse_wakeup(proj.id, "studio.draft_saved", sequence=1)

    arch_wm = client.get(f"/api/v2/projects/{proj.id}/studios/architecture/working-model", headers=arch_hdr).json()
    arch_d = client.put(
        f"/api/v2/projects/{proj.id}/studios/architecture/draft",
        headers={**arch_hdr, "If-Match": arch_wm["working_etag"]},
        json={"components": [_arch_wall("w-1", x=4.0, y=0.0)]},
    ).json()
    client.post(
        f"/api/v2/projects/{proj.id}/studios/architecture/publish",
        headers={**arch_hdr, "If-Match": arch_d["working_etag"]},
        json={"comment": "Publish for SSE check"},
    )

    r_sse = client.get(f"/api/v2/projects/{proj.id}/events?once=true&after_seq=0", headers=owner_hdr)
    assert r_sse.status_code == 200, r_sse.text
    body = r_sse.text
    assert "event: studio.draft_saved" in body
    assert "event: studio.published" in body
    assert "event: clash.updated" in body
    assert "event: revalidation.started" in body
    assert ("event: revalidation.completed" in body) or ("event: revalidation.attention_required" in body)
