"""Wave 5 Tests: Preliminary Review Branching, Studio-Scoped vs Whole-Facility Authority, Clear-Height Pause & Mounted Routes."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi.testclient import TestClient
import pytest

from app.core.config import settings
from app.core.project_access import ALL_STUDIOS, upsert_project_member
from app.core.security import create_access_token
from app.db.models import (
    AssistantDraftSession,
    DesignScenario,
    ModelRevision,
    Project,
    ProjectEvent,
    ProjectHead,
    StudioRevalidationRun,
    StudioWorkingModel,
    User,
)
from app.domain.site_workspace import MemoryInput, ProjectRequirement, RequirementConstraint
from app.main import app
from app.services.assistant.draft_service import AssistantDraftService
from app.services.assistant.memory import MemoryService
from app.services.cad_kernel.models import CadDocumentV1, CadSheetSpec, Opening2D, Wall2D
from app.services.cad_kernel.service import _commit_cad_delta, _load_current_cad_state
from app.services.governance.export_readiness_gate import ExportReadinessGate
from app.services.governance.license_registry import submit_credential, verify_credential
from app.services.governance.revalidation_orchestrator import RevalidationOrchestrator
from app.services.private_publication import document_digest


def _auth(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


@pytest.fixture(autouse=True)
def _disable_firebase_auth_in_tests(monkeypatch):
    monkeypatch.setattr(settings, "FIREBASE_AUTH_ENABLED", False)


def _arch_wall(comp_id: str = "arch-wall-1", *, x: float = 4.0, y: float = 0.0) -> dict[str, Any]:
    return {
        "id": comp_id,
        "name": f"Exterior Wall {comp_id}",
        "category": "wall",
        "catalog_id": "arch_masonry_cavity_wall",
        "identity": {"component_id": comp_id, "catalog_id": "arch_masonry_cavity_wall"},
        "visible": True,
        "locked": False,
        "geometry": {"kind": "box", "size": [4.0, 0.23, 3.0]},
        "transform": {"position": [x, y, 1.5], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"name": "AAC Masonry", "family": "masonry", "color": "#E7DFD1", "roughness": 0.8, "metalness": 0.0},
        "universal": {
            "identity": {"component_id": comp_id, "catalog_id": "arch_masonry_cavity_wall", "family": "masonry_wall", "variant": "EXT-AAC-230-CAVITY"},
            "geometry": {"profile": "masonry_wall", "width_mm": 4000.0, "thickness_mm": 230.0, "height_mm": 3000.0, "length_mm": 4000.0},
            "material": {"family": "masonry", "grade": "AAC", "density_kg_m3": 650.0},
            "quantities": {"volume_m3": 2.76, "mass_kg": 1794.0, "length_m": 4.0, "area_m2": 0.92},
        },
    }


def _str_col(comp_id: str = "str-col-1", *, h: float = 3.6) -> dict[str, Any]:
    return {
        "id": comp_id,
        "name": f"RCC Column {comp_id}",
        "category": "columns",
        "catalog_id": "str_rcc_column",
        "identity": {"component_id": comp_id, "catalog_id": "str_rcc_column"},
        "visible": True,
        "locked": False,
        "geometry": {"kind": "box", "size": [0.45, 0.45, h]},
        "transform": {"position": [0.0, 0.0, h / 2.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"name": "M30 Concrete", "family": "concrete", "color": "#94a3b8", "roughness": 0.75, "metalness": 0.05},
        "metadata": {"rebar_cage": {"main_bars": "8-T16", "ties": "T8@150"}, "baseplate": {"width_mm": 500.0, "thickness_mm": 25.0}},
        "universal": {
            "identity": {"component_id": comp_id, "catalog_id": "str_rcc_column", "family": "rcc_column", "variant": "RCC-COL-400X400"},
            "geometry": {"profile": "rcc_column", "width_mm": 450.0, "thickness_mm": 450.0, "height_mm": h * 1000.0, "length_mm": h * 1000.0},
            "material": {"family": "concrete", "grade": "M30", "density_kg_m3": 2400.0},
            "quantities": {"volume_m3": round(0.45 * 0.45 * h, 4), "mass_kg": round(0.45 * 0.45 * h * 2400.0, 2), "length_m": h, "area_m2": 0.2025},
        },
    }


def _str_beam(comp_id: str = "str-beam-1", *, z: float = 3.2, depth: float = 0.45) -> dict[str, Any]:
    return {
        "id": comp_id,
        "name": f"RCC Beam {comp_id}",
        "category": "beams",
        "catalog_id": "str_rcc_beam",
        "identity": {"component_id": comp_id, "catalog_id": "str_rcc_beam"},
        "visible": True,
        "locked": False,
        "geometry": {"kind": "box", "size": [4.0, 0.35, depth]},
        "transform": {"position": [2.0, 0.0, z], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"name": "M30 Concrete", "family": "concrete", "color": "#64748b", "roughness": 0.75, "metalness": 0.05},
        "metadata": {"rebar_cage": {"top": "3-T16", "bottom": "4-T16"}, "beam_depth_m": depth},
        "universal": {
            "identity": {"component_id": comp_id, "catalog_id": "str_rcc_beam", "family": "rcc_beam", "variant": "RCC-BM-300X500"},
            "geometry": {"profile": "rcc_beam", "width_mm": 350.0, "thickness_mm": 350.0, "height_mm": depth * 1000.0, "length_mm": 4000.0},
            "material": {"family": "concrete", "grade": "M30", "density_kg_m3": 2400.0},
            "quantities": {"volume_m3": round(4.0 * 0.35 * depth, 4), "mass_kg": round(4.0 * 0.35 * depth * 2400.0, 2), "length_m": 4.0, "area_m2": 1.4},
        },
    }


def _mep_duct(comp_id: str = "mep-duct-1", *, z: float = 2.0) -> dict[str, Any]:
    return {
        "id": comp_id,
        "name": f"Supply Duct {comp_id}",
        "category": "mep",
        "catalog_id": "mep_hvac_duct_rect",
        "identity": {"component_id": comp_id, "catalog_id": "mep_hvac_duct_rect"},
        "visible": True,
        "locked": False,
        "geometry": {"kind": "box", "size": [1.5, 0.4, 0.3]},
        "transform": {"position": [2.0, 0.0, z], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"name": "GI Sheet", "family": "steel", "color": "#38bdf8", "roughness": 0.4, "metalness": 0.7},
        "universal": {
            "identity": {"component_id": comp_id, "catalog_id": "mep_hvac_duct_rect", "family": "hvac_duct", "variant": "DUCT-600X300"},
            "geometry": {"profile": "mep_duct_rect", "width_mm": 1500.0, "thickness_mm": 400.0, "height_mm": 300.0, "length_mm": 1500.0},
            "material": {"family": "steel", "grade": "GI", "density_kg_m3": 7850.0},
            "quantities": {"volume_m3": 0.18, "mass_kg": 141.3, "length_m": 1.5, "area_m2": 0.6},
        },
    }


def _civ_footing(comp_id: str = "civ-ftg-1") -> dict[str, Any]:
    return {
        "id": comp_id,
        "name": f"Pad Footing {comp_id}",
        "category": "footings",
        "catalog_id": "geo.shallow.pad_footing",
        "identity": {"component_id": comp_id, "catalog_id": "geo.shallow.pad_footing"},
        "visible": True,
        "locked": False,
        "geometry": {"kind": "box", "size": [1.8, 1.8, 0.5]},
        "transform": {"position": [0.0, 0.0, -0.25], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"name": "M25 Concrete", "family": "concrete", "color": "#8C9AAB", "roughness": 0.85, "metalness": 0.0},
        "metadata": {"rebar_cage": {"mesh": "T12@150 B/W"}},
        "universal": {
            "identity": {"component_id": comp_id, "catalog_id": "geo.shallow.pad_footing", "family": "pad_footing", "variant": "PAD-FLAT-2x2"},
            "geometry": {"profile": "sloped_footing", "width_mm": 1800.0, "thickness_mm": 1800.0, "height_mm": 500.0, "length_mm": 1800.0},
            "material": {"family": "concrete", "grade": "M25", "density_kg_m3": 2400.0},
            "quantities": {"volume_m3": 1.62, "mass_kg": 3888.0, "length_m": 1.8, "area_m2": 3.24},
        },
    }


def _verified_doc(project_id: int, scenario_id: int, components: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "project_id": project_id,
        "scenario_id": scenario_id,
        "project_type": "building",
        "units": "metric",
        "origin": {"lng": 77.5946, "lat": 12.9716, "elevation_m": 0.0, "heading_deg": 0.0},
        "components": components,
        "metadata": {
            "source": "wave5_test",
            "frame": "local_enu_meters",
            "solver_meta": {"converged": True, "convergence_code": 0},
            "ids_validation": {"passed": True, "ruleset": "verified_v2"},
            "governance": {
                "readiness_state": "COMPUTATIONALLY_VERIFIED",
                "readiness_blockers": [],
                "compliance_claim_allowed": True,
                "compliance_disclaimer": "Pending PE signoff",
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
                        "check_id": "chk_flexure",
                        "discipline": "RCC",
                        "title": "RCC Flexure Check",
                        "inputs": [{"name": "mu_knm", "value": 100.0, "unit": "kN*m", "source": "SITE_DATA"}],
                        "formula": "Mu <= Mu_lim",
                        "substitution": "100 <= 160",
                        "si_units": "[kN, m]",
                        "code_standard": "IS 456",
                        "code_edition": "2000",
                        "code_clause": "Cl. 38",
                        "demand_value": 100.0,
                        "capacity_value": 160.0,
                        "utilization_ratio": 0.625,
                        "status": "PASS",
                        "assumptions": [],
                        "coverage": "SUPPORTED",
                        "solver_version": "test-1.0",
                        "timestamp_utc": "2026-12-24T00:00:00+00:00",
                    }
                ],
                "independent_verification": {
                    "verifier_id": "Wave5TestVerifier",
                    "verifier_version": "1.0.0",
                    "passed": True,
                    "global_equilibrium_residual_kn": 0.0,
                    "deltas": [{"check_id": "eq", "primary_value": 100.0, "independent_value": 100.0, "rel_diff": 0.0, "tolerance": 0.01, "passed": True}],
                    "blockers": [],
                },
                "dependency_trace": [],
                "solver_version": "test-1.0",
            },
        },
    }


def _seed_multistudio_project(db_session, *, name: str = "Wave5 Branching Project"):
    owner = User(id=401, name="Owner", email="w5-owner@studio.test", role="admin", plan="admin")
    arch_ed = User(id=402, name="Arch Ed", email="w5-arch@studio.test", role="user", plan="free")
    str_ed = User(id=403, name="Struct Ed", email="w5-str@studio.test", role="user", plan="free")
    mep_ed = User(id=404, name="MEPF Ed", email="w5-mep@studio.test", role="user", plan="free")
    civ_ed = User(id=405, name="Civil Ed", email="w5-civ@studio.test", role="user", plan="free")
    reviewer = User(id=406, name="PE Reviewer", email="w5-rev@studio.test", role="user", plan="free")
    viewer = User(id=407, name="Viewer", email="w5-view@studio.test", role="user", plan="free")
    db_session.add_all([owner, arch_ed, str_ed, mep_ed, civ_ed, reviewer, viewer])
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
    upsert_project_member(db_session, proj, viewer.id, "viewer", [])

    scen = DesignScenario(project_id=proj.id, name="Base", status="completed")
    db_session.add(scen)
    db_session.flush()

    comps = [_arch_wall("arch-wall-1", x=5.0, y=5.0), _str_col("str-col-1"), _str_beam("str-beam-1", z=3.2, depth=0.45), _mep_duct("mep-duct-1", z=2.0), _civ_footing("civ-ftg-1")]
    rev1 = ModelRevision(
        project_id=proj.id,
        design_scenario_id=scen.id,
        revision_number=1,
        document_json=_verified_doc(proj.id, scen.id, comps),
    )
    db_session.add(rev1)
    db_session.flush()

    head = ProjectHead(
        project_id=proj.id,
        canonical_scenario_id=scen.id,
        head_revision_id=rev1.id,
        head_etag='"rev-1-w5"',
        collaborative_mode=True,
        event_sequence=1,
    )
    db_session.add(head)
    db_session.commit()
    return {
        "project": proj,
        "scenario": scen,
        "rev1": rev1,
        "owner": owner,
        "arch_ed": arch_ed,
        "str_ed": str_ed,
        "mep_ed": mep_ed,
        "civ_ed": civ_ed,
        "reviewer": reviewer,
        "viewer": viewer,
    }


def _accept_clear_height_memory(db_session, project_id: int, actor_id: int, min_height_m: float = 2.80):
    svc = MemoryService()
    created = svc.create(
        db_session,
        project_id,
        actor_id,
        MemoryInput(
            client_request_id=f"mem-clr-{project_id}-{min_height_m}",
            content=ProjectRequirement(
                kind="REQUIREMENT",
                key="ceiling_clear_height_m",
                constraint=RequirementConstraint(operator="MIN", value=min_height_m, unit="m"),
                hardness="HARD",
                source="USER_CONFIRMED",
            ),
        ),
    )
    return svc.transition(db_session, project_id, actor_id, created["id"], created["version"], "accept", "PROPOSED")


def test_branch_pinning_and_working_branch_isolation(db_session, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "LOCAL_STORAGE_DIR", str(tmp_path / "storage"))
    monkeypatch.setattr(settings, "ASSISTANT_DRAFT_GATEWAY_ENABLED", True)

    env = _seed_multistudio_project(db_session)
    proj, rev1, owner, str_ed = env["project"], env["rev1"], env["owner"], env["str_ed"]

    svc = AssistantDraftService()
    staged = svc.stage_tool_draft(
        db_session,
        user_id=str_ed.id,
        project_id=proj.id,
        tool_name="edit_3d_model",
        arguments={"target": "working_branch"},
        target_scope="working_branch",
        studio_id="structural",
        owner_summary="Stage structural beam branch",
        changed_3d_count=1,
        staged_payload_extra={
            "candidate_doc": {"components": [_str_col("str-col-1"), _str_beam("str-beam-1", z=3.2, depth=0.45)]},
            "studio_parameters": {"storey_height_m": 3.8, "beam_depth_m": 0.45},
        },
    )

    snap = staged["draft"]["sourceSnapshot"]
    assert snap["reviewBranchParentRevisionId"] == rev1.id
    assert snap["inputFingerprint"]

    draft_row = db_session.get(AssistantDraftSession, staged["draftId"])
    assert draft_row is not None
    assert draft_row.source_snapshot_json["review_branch_parent_revision_id"] == rev1.id
    assert draft_row.source_snapshot_json["input_fingerprint"] == snap["inputFingerprint"]

    rev_count_before = db_session.query(ModelRevision).filter_by(project_id=proj.id).count()
    receipt = svc.accept_draft(
        db_session,
        str_ed.id,
        staged["draftId"],
        client_request_id="accept-wb-isolated-1",
        target="working_branch",
        expected_package_hash=staged["packageHash"],
    )
    assert receipt["acceptedTarget"] == "working_branch"
    # ProjectHead and ModelRevisions are strictly untouched by working_branch accept
    assert db_session.query(ModelRevision).filter_by(project_id=proj.id).count() == rev_count_before
    assert db_session.get(ProjectHead, proj.id).head_revision_id == rev1.id

    str_wm = db_session.query(StudioWorkingModel).filter_by(project_id=proj.id, studio_id="structural").one()
    assert str_wm.status == "draft"
    assert str_wm.analysis_snapshot_json["review_branch_parent_revision_id"] == rev1.id
    assert str_wm.analysis_snapshot_json["input_fingerprint"] == snap["inputFingerprint"]


def test_beam_deepening_updating_status_and_clear_headroom_clarification_pause(client, db_session, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "LOCAL_STORAGE_DIR", str(tmp_path / "storage"))
    monkeypatch.setattr(settings, "ASSISTANT_DRAFT_GATEWAY_ENABLED", True)

    env = _seed_multistudio_project(db_session, name="Wave5 Headroom Pause")
    proj, rev1, owner, str_ed, mep_ed = env["project"], env["rev1"], env["owner"], env["str_ed"], env["mep_ed"]
    _accept_clear_height_memory(db_session, proj.id, owner.id, min_height_m=2.80)

    # 1. Stage a working_branch draft where deepened beam violates confirmed 2.80m clear height:
    # clear_headroom_m = 3.50 - 0.80 - 0.45 = 2.25 m < 2.80 m
    svc = AssistantDraftService()
    staged_bad = svc.stage_tool_draft(
        db_session,
        user_id=str_ed.id,
        project_id=proj.id,
        tool_name="edit_3d_model",
        arguments={"target": "working_branch"},
        target_scope="working_branch",
        studio_id="structural",
        owner_summary="Deepen main girder to 800mm",
        staged_payload_extra={
            "candidate_doc": {"components": [_str_col("str-col-1", h=3.5), _str_beam("str-beam-1", z=3.1, depth=0.80)]},
            "studio_parameters": {"storey_height_m": 3.50, "beam_depth_m": 0.80, "plenum_m": 0.45},
        },
    )
    clar_id = staged_bad.get("pendingClarificationId")
    assert clar_id is not None
    assert staged_bad["reviewPackage"]["pendingClarificationId"] == clar_id
    assert staged_bad["engineeringClarification"]["clear_headroom_m"] == pytest.approx(2.25, abs=1e-4)

    # Accept fails with 409 CLARIFICATION_REQUIRED until answered
    r_clar_block = client.post(
        f"/api/assistant/drafts/{staged_bad['draftId']}/accept",
        headers=_auth(str_ed),
        json={"clientRequestId": "clar-block-1", "target": "working_branch", "expectedPackageHash": staged_bad["packageHash"]},
    )
    assert r_clar_block.status_code == 409
    assert r_clar_block.json()["detail"]["code"] == "CLARIFICATION_REQUIRED"

    # Answering clarification clears the block WITHOUT mutating confirmed MemoryService requirement
    svc.answer_clarification(
        db_session,
        str_ed.id,
        staged_bad["draftId"],
        clarification_id=clar_id,
        answers={"headroom_resolution": "increase_storey_height"},
    )
    accepted_mem = MemoryService().list(db_session, proj.id, status="ACCEPTED")
    assert len(accepted_mem) == 1
    assert accepted_mem[0]["content"]["constraint"]["value"] == 2.80

    r_accept_after = client.post(
        f"/api/assistant/drafts/{staged_bad['draftId']}/accept",
        headers=_auth(str_ed),
        json={"clientRequestId": "clar-ok-1", "target": "working_branch", "expectedPackageHash": staged_bad["packageHash"]},
    )
    assert r_accept_after.status_code == 200, r_accept_after.text

    # 2. Structural publish triggers RevalidationOrchestrator with updatingByStudio & engineering_clarification SSE pause
    str_hdr = _auth(str_ed)
    mep_hdr = _auth(mep_ed)
    client.get(f"/api/v2/projects/{proj.id}/studios/mepf/working-model", headers=mep_hdr)
    str_wm = client.get(f"/api/v2/projects/{proj.id}/studios/structural/working-model", headers=str_hdr).json()
    str_d = client.put(
        f"/api/v2/projects/{proj.id}/studios/structural/draft",
        headers={**str_hdr, "If-Match": str_wm["working_etag"]},
        json={
            "components": [_str_col("str-col-1", h=3.5), _str_beam("str-beam-1", z=3.1, depth=0.80)],
            "studio_parameters": {"storey_height_m": 3.50, "beam_depth_m": 0.80, "plenum_m": 0.45},
        },
    ).json()
    pub_str = client.post(
        f"/api/v2/projects/{proj.id}/studios/structural/publish",
        headers={**str_hdr, "If-Match": str_d["working_etag"]},
        json={"comment": "Publish deepened beam"},
    )
    assert pub_str.status_code == 200, pub_str.text

    db_session.expire_all()
    started_evs = (
        db_session.query(ProjectEvent)
        .filter_by(project_id=proj.id, event_type="revalidation.started", studio_id="mepf")
        .all()
    )
    assert started_evs and started_evs[-1].payload_json["updatingByStudio"]["mepf"] is True

    done_evs = (
        db_session.query(ProjectEvent)
        .filter_by(project_id=proj.id, event_type="revalidation.attention_required", studio_id="mepf")
        .all()
    )
    assert done_evs and done_evs[-1].payload_json["updatingByStudio"]["mepf"] is False
    assert done_evs[-1].payload_json["pending_clarification_id"]

    clar_evs = (
        db_session.query(ProjectEvent)
        .filter_by(project_id=proj.id, event_type="engineering_clarification")
        .all()
    )
    assert clar_evs
    assert clar_evs[-1].payload_json["paused"] is True
    assert clar_evs[-1].payload_json["clear_headroom_m"] < 2.80

    # Confirmed requirement still untouched
    accepted_mem_after = MemoryService().list(db_session, proj.id, status="ACCEPTED")
    assert accepted_mem_after[0]["content"]["constraint"]["value"] == 2.80


def test_per_studio_approve_vs_whole_facility_partial_review_gate(client, db_session, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "LOCAL_STORAGE_DIR", str(tmp_path / "storage"))
    monkeypatch.setattr(settings, "ASSISTANT_DRAFT_GATEWAY_ENABLED", True)

    env = _seed_multistudio_project(db_session, name="Wave5 Authority Gate")
    proj, owner, arch_ed, str_ed, mep_ed, civ_ed, reviewer = (
        env["project"],
        env["owner"],
        env["arch_ed"],
        env["str_ed"],
        env["mep_ed"],
        env["civ_ed"],
        env["reviewer"],
    )
    rev_hdr = _auth(reviewer)

    # Publish all 4 studios cleanly on head revision
    for ed, sid, comp in (
        (arch_ed, "architecture", _arch_wall("arch-wall-1", x=5.0, y=5.0)),
        (civ_ed, "civil", _civ_footing("civ-ftg-1")),
        (str_ed, "structural", _str_col("str-col-1")),
        (mep_ed, "mepf", _mep_duct("mep-duct-1", z=2.0)),
    ):
        hdr = _auth(ed)
        wm = client.get(f"/api/v2/projects/{proj.id}/studios/{sid}/working-model", headers=hdr).json()
        d = client.put(
            f"/api/v2/projects/{proj.id}/studios/{sid}/draft",
            headers={**hdr, "If-Match": wm["working_etag"]},
            json={"components": [comp]},
        ).json()
        p = client.post(
            f"/api/v2/projects/{proj.id}/studios/{sid}/publish",
            headers={**hdr, "If-Match": d["working_etag"]},
            json={"comment": f"Publish {sid}"},
        )
        assert p.status_code == 200, p.text

    # Re-stamp head revision with full verified governance metadata so readiness == COMPUTATIONALLY_VERIFIED
    head = db_session.get(ProjectHead, proj.id)
    head_rev = db_session.get(ModelRevision, head.head_revision_id)
    head_rev.document_json = _verified_doc(
        proj.id,
        head_rev.design_scenario_id,
        list(head_rev.document_json["components"]),
    )
    db_session.commit()
    db_session.refresh(head_rev)

    # Stage an unmerged preliminary branch in MEPF only
    mep_branch = AssistantDraftService().stage_tool_draft(
        db_session,
        user_id=mep_ed.id,
        project_id=proj.id,
        tool_name="edit_3d_model",
        arguments={"target": "working_branch"},
        target_scope="working_branch",
        studio_id="mepf",
        owner_summary="Preliminary MEPF branch",
        staged_payload_extra={"candidate_doc": {"components": [_mep_duct("mep-duct-1", z=1.9)]}},
    )
    assert mep_branch["targetScope"] == "working_branch"

    # Per-studio approve_studio on MEPF is BLOCKED (409 APPROVAL_BLOCKED) because MEPF has an unmerged branch
    r_app_mep_blk = client.post(
        f"/api/v2/projects/{proj.id}/studios/mepf/approve",
        headers=rev_hdr,
        json={"note": "Cannot approve MEPF while preliminary branch open"},
    )
    assert r_app_mep_blk.status_code == 409
    assert r_app_mep_blk.json()["detail"]["code"] == "APPROVAL_BLOCKED"

    # Per-studio approve_studio on Structural STILL SUCCEEDS (200) — scoped strictly to Structural!
    r_app_str_ok = client.post(
        f"/api/v2/projects/{proj.id}/studios/structural/approve",
        headers=rev_hdr,
        json={"note": "Structural slice approved"},
    )
    assert r_app_str_ok.status_code == 200, r_app_str_ok.text
    assert r_app_str_ok.json()["status"] == "approved"

    # Register verified reviewer credential for /engineering-signoff check
    cred = submit_credential(
        db_session,
        user_id=reviewer.id,
        license_number="PE-W5-1001",
        licensing_authority="IEI India",
        jurisdiction="IS",
        disciplines=["structural", "architecture", "mepf", "civil"],
        evidence_document_sha256="c" * 64,
        expires_at=datetime.now(timezone.utc) + timedelta(days=365),
    )
    verify_credential(
        db_session,
        credential_id=cred.id,
        admin_user_id=owner.id,
        verification_method="ADMIN_DOCUMENT_ATTESTATION",
    )

    # Whole-facility signoff MUST fail closed with 409 PARTIAL_REVIEW_CANNOT_APPROVE_FACILITY
    r_signoff_partial = client.post(
        f"/api/projects/{proj.id}/engineering-signoff",
        headers=rev_hdr,
        json={
            "revision_id": head_rev.id,
            "document_sha256": document_digest(head_rev),
            "reviewer_name": "Er. Kavita Rao",
            "license_id": "PE-W5-1001",
            "credential_id": cred.id,
            "design_code": "IS",
            "confirmed_site_geotech": True,
        },
    )
    assert r_signoff_partial.status_code == 409, r_signoff_partial.text
    assert r_signoff_partial.json()["detail"]["code"] == "PARTIAL_REVIEW_CANNOT_APPROVE_FACILITY"

    # Whole-facility construction_release gate MUST also fail with 409 PARTIAL_REVIEW_CANNOT_APPROVE_FACILITY
    with pytest.raises(Exception) as gate_exc:
        ExportReadinessGate.enforce_export_gate(
            db_session,
            proj.id,
            target_studio=None,
            revision_id=head_rev.id,
            export_tier="construction_release",
            confirmed_site_geotech=True,
        )
    assert getattr(gate_exc.value, "status_code", None) == 409
    assert gate_exc.value.detail["code"] == "PARTIAL_REVIEW_CANNOT_APPROVE_FACILITY"

    # Dismiss MEPF branch & approve remaining studios -> whole-facility signoff & construction_release SUCCEED (200)
    AssistantDraftService().dismiss_draft(db_session, mep_ed.id, mep_branch["draftId"])
    for sid in ("architecture", "civil", "mepf"):
        # Ensure base_federated_revision_id / published status is on latest head
        wm_row = db_session.query(StudioWorkingModel).filter_by(project_id=proj.id, studio_id=sid).one()
        wm_row.published_federated_revision_id = head_rev.id
        wm_row.status = "published"
    db_session.commit()
    for sid in ("architecture", "civil", "mepf"):
        r_ap = client.post(
            f"/api/v2/projects/{proj.id}/studios/{sid}/approve",
            headers=rev_hdr,
            json={"note": f"{sid} approved"},
        )
        assert r_ap.status_code == 200, r_ap.text

    r_signoff_ok = client.post(
        f"/api/projects/{proj.id}/engineering-signoff",
        headers=rev_hdr,
        json={
            "revision_id": head_rev.id,
            "document_sha256": document_digest(head_rev),
            "reviewer_name": "Er. Kavita Rao",
            "license_id": "PE-W5-1001",
            "credential_id": cred.id,
            "design_code": "IS",
            "confirmed_site_geotech": True,
        },
    )
    assert r_signoff_ok.status_code == 200, r_signoff_ok.text
    assert r_signoff_ok.json()["status"] == "PROFESSIONALLY_APPROVED"


def test_cad2d_background_check_dismiss_and_standards_routes_mounted(client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "ASSISTANT_PROACTIVE_CAD2D_CHECKS_ENABLED", True)
    monkeypatch.setattr(settings, "STANDARDS_OFFLINE_ONLY", True)

    env = _seed_multistudio_project(db_session, name="Wave5 Routes Integration")
    proj, owner, arch_ed, viewer = env["project"], env["owner"], env["arch_ed"], env["viewer"]
    upsert_project_member(db_session, proj, viewer.id, "viewer", ["architecture"])
    db_session.commit()

    # Seed 5mm wall gap in architecture CAD2D document
    state = _load_current_cad_state(db_session, proj.id, studio_id="architecture")
    gap_doc = CadDocumentV1(
        studio_id="architecture",
        sheets=[CadSheetSpec(sheet_id="sheet-plan-0", title="Plan")],
        active_sheet_id="sheet-plan-0",
        walls=[
            Wall2D(entity_id="w1", start=(0.0, 0.0), end=(5.0, 0.0), thickness_m=0.2),
            Wall2D(entity_id="w2", start=(5.0, 0.0), end=(5.0, 4.0), thickness_m=0.2),
            Wall2D(entity_id="w3", start=(5.0, 4.0), end=(0.0, 4.0), thickness_m=0.2),
            Wall2D(entity_id="w4", start=(0.0, 4.0), end=(0.0, 0.005), thickness_m=0.2),
        ],
        openings=[Opening2D(entity_id="op1", host_wall_id="w1", opening_kind="door", offset_m=2.0, width_m=1.0)],
    )
    _commit_cad_delta(
        db_session,
        project=proj,
        actor_id=arch_ed.id,
        command_id="seed-gap-w5",
        base_doc=state["document"],
        base_sha=state["blob_sha256"],
        next_doc=gap_doc,
        cur_seq=state["journal_seq"],
        ops_payload={"action": "seed_gap"},
        inverse_payload={"action": "undo_seed"},
        event_summary={"action": "seed_gap"},
        studio_id="architecture",
        commit=True,
        emit_event=False,
    )

    # Both legacy_router and studio_router /background-check work
    r_leg = client.post(
        f"/api/v2/projects/{proj.id}/cad2d/background-check",
        headers=_auth(viewer),
        json={"enabled": True},
    )
    assert r_leg.status_code == 200, r_leg.text
    r_st = client.post(
        f"/api/v2/projects/{proj.id}/studios/architecture/cad2d/background-check",
        headers=_auth(arch_ed),
        json={"enabled": True},
    )
    assert r_st.status_code == 200, r_st.text
    findings = r_st.json()["findings"]
    gap_f = next(f for f in findings if f["code"] == "WALL_GAP_ROOM_CLOSURE")
    assert gap_f["repairable"] is True

    # Viewer cannot dismiss (403); editor can dismiss without mutating wall/opening geometry
    r_view_dis = client.post(
        f"/api/v2/projects/{proj.id}/studios/architecture/cad2d/ambient-repairs/dismiss",
        headers=_auth(viewer),
        json={"finding_id": gap_f["finding_id"], "code": gap_f["code"], "affected_entity_ids": gap_f["affected_entity_ids"]},
    )
    assert r_view_dis.status_code == 403

    r_dis = client.post(
        f"/api/v2/projects/{proj.id}/studios/architecture/cad2d/ambient-repairs/dismiss",
        headers=_auth(arch_ed),
        json={"finding_id": gap_f["finding_id"], "code": gap_f["code"], "affected_entity_ids": gap_f["affected_entity_ids"]},
    )
    assert r_dis.status_code == 200, r_dis.text
    assert r_dis.json()["dismissed"] is True

    # Subsequent background-check remembers dismissal and intentional wall/opening remain untouched
    r_after = client.get(
        f"/api/v2/projects/{proj.id}/cad2d/background-check?enabled=true",
        headers=_auth(arch_ed),
    )
    assert r_after.status_code == 200
    gap_after = next(f for f in r_after.json()["findings"] if f["finding_id"] == gap_f["finding_id"])
    assert gap_after["dismissed"] is True

    doc_after = client.get(f"/api/v2/projects/{proj.id}/cad2d/document", headers=_auth(arch_ed)).json()["document"]
    assert len(doc_after["openings"]) == 1
    assert doc_after["walls"][3]["end"] == [0.0, 0.005]

    # Verify standards.router is mounted in main.py
    r_std = client.get(f"/api/projects/{proj.id}/standards/status", headers=_auth(owner))
    assert r_std.status_code == 200, r_std.text
    assert "signoffWarning" in r_std.json()
