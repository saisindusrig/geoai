"""Tests for revision-pinned GLB/IFC/NC1/LandXML export receipts, RBAC, and release completeness."""

from __future__ import annotations

import hashlib

from app.core.security import create_access_token
from app.core.project_access import upsert_project_member
from app.db.models import DesignScenario, GeneratedFile, Project, User
from app.services.pipeline.command_service import ProjectCommandService, canonical_hash


def _auth_header(user: User) -> dict[str, str]:
    tok = create_access_token(user.id)
    return {"Authorization": f"Bearer {tok}"}


def _seed_export_project(db):
    owner = User(name="Owner", email="exp_owner@example.com", role="user", plan="pro")
    viewer = User(name="Viewer", email="exp_viewer@example.com", role="user", plan="pro")
    outsider = User(name="Outsider", email="exp_outsider@example.com", role="user", plan="pro")
    db.add_all([owner, viewer, outsider])
    db.flush()
    proj = Project(
        user_id=owner.id,
        name="Export Receipt Test",
        project_type="building",
        alignment_geojson={"type": "LineString", "coordinates": [[77.59, 12.97], [77.60, 12.97]]},
    )
    db.add(proj)
    db.flush()
    upsert_project_member(db, proj, viewer.id, "viewer", ["architecture", "structural", "mepf", "civil"])
    scen = DesignScenario(project_id=proj.id, name="S1")
    db.add(scen)
    db.commit()
    return owner, viewer, outsider, proj, scen


def _doc_with_box(proj_id: int, scen_id: int, *, alignment: bool = False, size_x: float = 2.0) -> dict:
    meta = {"source": "test", "frame": "local_enu_meters"}
    if alignment:
        meta["alignment_spec"] = {
            "alignment_name": "TEST-CL",
            "design_speed_kmh": 60.0,
            "pis_xy_m": [[0.0, 0.0], [100.0, 0.0], [200.0, 50.0]],
        }
    return {
        "schema_version": 1,
        "project_id": proj_id,
        "scenario_id": scen_id,
        "project_type": "building",
        "units": "metric",
        "origin": {"lng": 77.59, "lat": 12.97, "elevation_m": 0.0, "heading_deg": 0.0},
        "generator_parameters": {},
        "components": [{
            "id": "ftg-1",
            "name": "Footing 1",
            "category": "foundation",
            "geometry": {"kind": "box", "size": [size_x, 2.0, 0.5]},
            "transform": {"position": [0.0, 0.0, 0.25], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
            "material": {"name": "concrete", "color": "#9ca3af"},
            "visible": True,
            "metadata": {},
        }],
        "metadata": meta,
    }


def test_landxml_pinned_revision_never_falls_back_to_project_alignment(client, db_session):
    owner, _, _, proj, scen = _seed_export_project(db_session)
    svc = ProjectCommandService(qa_evaluator=lambda d, **kw: {"passed": True})
    r_no_align = svc.commit_external_revision(
        db_session,
        project_id=proj.id,
        scenario_id=scen.id,
        actor_id=owner.id,
        document=_doc_with_box(proj.id, scen.id, alignment=False),
        source="manual_edit",
        action="save",
    ).revision

    # Even though project.alignment_geojson is set, pinning revision_id without alignment_spec -> 404
    resp = client.get(
        f"/api/projects/{proj.id}/studios/civil/exports/landxml?revision_id={r_no_align.id}",
        headers=_auth_header(owner),
    )
    assert resp.status_code == 404
    assert resp.json()["detail"]["code"] == "NO_REVISION_ALIGNMENT"


def test_glb_ifc_landxml_receipts_and_old_revision_pinning_and_rbac(client, db_session):
    owner, viewer, outsider, proj, scen = _seed_export_project(db_session)
    svc = ProjectCommandService(qa_evaluator=lambda d, **kw: {"passed": True})
    r1 = svc.commit_external_revision(
        db_session,
        project_id=proj.id,
        scenario_id=scen.id,
        actor_id=owner.id,
        document=_doc_with_box(proj.id, scen.id, alignment=True, size_x=2.0),
        source="manual_edit",
        action="save_r1",
    ).revision
    r2 = svc.commit_external_revision(
        db_session,
        project_id=proj.id,
        scenario_id=scen.id,
        actor_id=owner.id,
        document=_doc_with_box(proj.id, scen.id, alignment=True, size_x=5.0),
        source="manual_edit",
        action="save_r2",
    ).revision

    # Without ?draft_preview=true, unverified draft GLB/IFC exports are blocked (409)
    for blocked_url in (
        f"/api/projects/{proj.id}/exports/model.glb?revision_id={r1.id}",
        f"/api/projects/{proj.id}/exports/model.ifc?revision_id={r1.id}",
    ):
        blk = client.get(blocked_url, headers=_auth_header(viewer))
        assert blk.status_code == 409, f"Expected 409 on unverified {blocked_url}, got {blk.status_code}"
        assert blk.json()["detail"]["code"] == "EXPORT_BLOCKED_BY_QUALITY_GATE"

    # Export GLB, IFC, LandXML pinned to R1 by invited viewer with ?draft_preview=true -> 200 + valid headers + PUBLISHED receipt
    for url, kind, magic in [
        (f"/api/projects/{proj.id}/exports/model.glb?revision_id={r1.id}&draft_preview=true", "glb", b"glTF"),
        (f"/api/projects/{proj.id}/exports/model.ifc?revision_id={r1.id}&draft_preview=true", "ifc", b"ISO-10303-21;"),
        (f"/api/projects/{proj.id}/studios/civil/exports/landxml?revision_id={r1.id}&draft_preview=true", "landxml", b"LandXML"),
    ]:
        # Outsider gets 404
        out_resp = client.get(url, headers=_auth_header(outsider))
        assert out_resp.status_code == 404, f"Expected 404 for outsider on {url}, got {out_resp.status_code}"

        # Viewer gets 200
        resp = client.get(url, headers=_auth_header(viewer))
        assert resp.status_code == 200, f"{url} failed: {resp.status_code} {resp.text[:200]}"
        assert magic in resp.content[:256]
        assert resp.headers.get("X-Struvo-Revision-Id") == str(r1.id)
        assert resp.headers.get("X-Struvo-Document-SHA256")
        assert resp.headers.get("X-Struvo-File-SHA256") == hashlib.sha256(resp.content).hexdigest()
        assert "no-store" in (resp.headers.get("Cache-Control") or "")
        assert resp.headers.get("X-Content-Type-Options") == "nosniff"
        if kind in ("glb", "ifc"):
            assert resp.headers.get("X-Struvo-Report-Mode") == "preliminary_preview"
            assert "PRELIMINARY" in (resp.headers.get("X-Struvo-Preliminary-Stamp") or "")

        row = db_session.query(GeneratedFile).filter_by(
            project_id=proj.id, model_revision_id=r1.id, file_type=kind
        ).first()
        assert row is not None
        assert row.metadata_json.get("publication_state") == "PUBLISHED"
        assert row.metadata_json.get("sha256") == resp.headers.get("X-Struvo-File-SHA256")

    # R1 digest differs from R2 export digest
    r1_glb = client.get(f"/api/projects/{proj.id}/exports/model.glb?revision_id={r1.id}&draft_preview=true", headers=_auth_header(owner))
    r2_glb = client.get(f"/api/projects/{proj.id}/exports/model.glb?revision_id={r2.id}&draft_preview=true", headers=_auth_header(owner))
    assert r1_glb.status_code == 200 and r2_glb.status_code == 200
    assert r1_glb.headers["X-Struvo-Document-SHA256"] != r2_glb.headers["X-Struvo-Document-SHA256"]
    assert r1_glb.headers["X-Struvo-Revision-Id"] == str(r1.id)
    assert r2_glb.headers["X-Struvo-Revision-Id"] == str(r2.id)


def test_nc1_gate1_locked_returns_422_and_writes_no_receipt(client, db_session):
    owner, viewer, _, proj, scen = _seed_export_project(db_session)
    svc = ProjectCommandService(qa_evaluator=lambda d, **kw: {"passed": True})
    doc = {
        "schema_version": 1,
        "project_id": proj.id,
        "scenario_id": scen.id,
        "project_type": "building",
        "units": "metric",
        "origin": {"lng": 77.59, "lat": 12.97, "elevation_m": 0.0, "heading_deg": 0.0},
        "generator_parameters": {},
        "components": [{
            "id": "col-overstressed",
            "name": "Steel Column C1",
            "category": "columns",
            "catalog_id": "str_steel_i_section",
            "identity": {
                "component_id": "col-overstressed",
                "catalog_id": "str_steel_i_section",
                "family": "steel_structural",
                "variant": "ISMB-300",
                "domain": "structural",
            },
            "geometry": {"kind": "box", "size": [0.3, 0.3, 4.0]},
            "transform": {"position": [0.0, 0.0, 2.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
            "material": {"name": "steel", "family": "steel", "color": "#64748b"},
            "visible": True,
            "metadata": {
                "catalog_id": "str_steel_i_section",
                "steel_profile": "I_SECTION",
                "section_name": "ISMB 300",
                "piece_mark": "C1",
            },
            "universal": {
                "identity": {
                    "component_id": "col-overstressed",
                    "catalog_id": "str_steel_i_section",
                    "family": "steel_structural",
                    "variant": "ISMB-300",
                },
                "geometry": {
                    "profile": "i_section",
                    "height_mm": 300.0,
                    "flange_width_mm": 140.0,
                    "web_thickness_mm": 7.5,
                    "flange_thickness_mm": 12.4,
                    "length_mm": 4000.0,
                },
                "bim": {"properties": {"CodeUtilizationRatio": 1.35}},
            },
        }],
        "metadata": {"source": "test", "frame": "local_enu_meters"},
    }
    rev = svc.commit_external_revision(
        db_session,
        project_id=proj.id,
        scenario_id=scen.id,
        actor_id=owner.id,
        document=doc,
        source="manual_edit",
        action="save_overstressed_steel",
    ).revision

    resp = client.get(
        f"/api/projects/{proj.id}/exports/model.nc1?revision_id={rev.id}",
        headers=_auth_header(viewer),
    )
    assert resp.status_code == 422, f"Expected 422 Gate-1 lock, got {resp.status_code}: {resp.text}"
    assert "Gate 1" in resp.text or "1.350" in resp.text

    receipt = db_session.query(GeneratedFile).filter_by(
        project_id=proj.id, model_revision_id=rev.id, file_type="nc1"
    ).first()
    assert receipt is None, "Blocked Gate-1 NC1 export must not create a GeneratedFile receipt"
