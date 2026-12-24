"""Tests for Wave 4 W4-M1: Occurrence Engine, Two-Hall 3-Scope Part Edits, model_zone_blobs & EXT_mesh_gpu_instancing."""

from __future__ import annotations

import json
import math
import struct
import uuid

import numpy as np
import pytest
import sqlalchemy as sa
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.routes import exports, model_revisions, part_edits
from app.core.config import settings
from app.core.security import create_access_token
from app.db.models import (
    AssistantDraftSession,
    Base,
    DesignScenario,
    ModelRevision,
    ModelZoneBlob,
    Project,
    ProjectHead,
    ProjectMember,
    User,
)
from app.db.session import get_db
from app.services.design.editable_model import (
    calculate_revision_impact,
    document_to_geometry_spec,
    expand_occurrence_patterns,
    offload_zone_blobs,
    rehydrate_zone_blobs,
    validate_document,
)
from app.services.exports.dxf_export import generate_dxf
from app.services.exports.gltf_export import generate_glb
from app.services.exports.ifc_export import generate_ifc


@pytest.fixture()
def isolated_client(monkeypatch):
    monkeypatch.setattr(settings, "FIREBASE_AUTH_ENABLED", False)
    monkeypatch.setattr(settings, "AUTH_REQUIRE_JWT", False)
    monkeypatch.setattr(settings, "PRIVATE_GENERATED_FILES_ENABLED", False)
    monkeypatch.setattr(settings, "USAGE_LIMITS_ENABLED", False)

    engine = sa.create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    app = FastAPI()
    app.include_router(part_edits.router)
    app.include_router(model_revisions.router)
    app.include_router(exports.router)

    def _override_db():
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db

    with SessionLocal() as db:
        user = User(
            name="Engineer",
            email=f"eng-{uuid.uuid4().hex[:6]}@example.test",
            role="user",
            plan="pro",
        )
        db.add(user)
        db.flush()
        project = Project(
            user_id=user.id,
            name="Two Hall Industrial Complex",
            project_type="building",
            units="metric",
        )
        db.add(project)
        db.flush()
        db.add(
            ProjectMember(
                project_id=project.id,
                user_id=user.id,
                role="owner",
                allowed_studios_json=["architecture", "structural", "mepf", "civil"],
            )
        )
        scenario = DesignScenario(
            project_id=project.id,
            name="Primary",
            status="completed",
        )
        db.add(scenario)
        db.flush()

        doc = _build_two_halls_doc(project.id, scenario.id)
        rev = ModelRevision(
            project_id=project.id,
            design_scenario_id=scenario.id,
            revision_number=1,
            document_json=doc,
            source="manual_edit",
            user_id=user.id,
        )
        db.add(rev)
        db.flush()
        db.add(
            ProjectHead(
                project_id=project.id,
                canonical_scenario_id=scenario.id,
                head_revision_id=rev.id,
                head_etag='"rev-1"',
                collaborative_mode=True,
                event_sequence=1,
            )
        )
        db.commit()
        user_id, project_id, scenario_id, rev_id = user.id, project.id, scenario.id, rev.id

    headers = {"Authorization": f"Bearer {create_access_token(user_id)}"}
    with TestClient(app) as client:
        yield {
            "client": client,
            "headers": headers,
            "SessionLocal": SessionLocal,
            "user_id": user_id,
            "project_id": project_id,
            "scenario_id": scenario_id,
            "revision_id": rev_id,
        }
    engine.dispose()


def _build_two_halls_doc(project_id: int, scenario_id: int) -> dict:
    return {
        "schema_version": 1,
        "project_id": project_id,
        "scenario_id": scenario_id,
        "project_type": "building",
        "units": "metric",
        "origin": {"lng": 77.59, "lat": 12.97, "elevation_m": 0.0, "heading_deg": 0.0},
        "generator_parameters": {},
        "components": [
            {
                "id": "hall_a:plate_1",
                "name": "Hall A End Plate",
                "category": "gusset_plates",
                "structural_tier": "secondary_connections",
                "material_family": "steel",
                "visible": True,
                "locked": False,
                "geometry": {"kind": "box", "size": [0.3, 0.5, 0.022]},
                "transform": {"position": [0.0, 0.0, 6.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
                "material": {"name": "steel", "family": "steel", "color": "#d97706"},
                "metadata": {"hole_dia_mm": 22.0, "zone_id": "hall_a"},
            },
            {
                "id": "hall_b:plate_1",
                "name": "Hall B Rotated End Plate",
                "category": "gusset_plates",
                "structural_tier": "secondary_connections",
                "material_family": "steel",
                "visible": True,
                "locked": False,
                "geometry": {"kind": "box", "size": [0.3, 0.5, 0.022]},
                "transform": {"position": [40.0, 10.0, 6.0], "rotation_deg": [0.0, 0.0, 35.0], "scale": [1.0, 1.0, 1.0]},
                "material": {"name": "steel", "family": "steel", "color": "#d97706"},
                "metadata": {"hole_dia_mm": 22.0, "zone_id": "hall_b"},
            },
        ],
        "type_definitions": {
            "hw.bolt.hsfg_hex:M20x80-10.9": {
                "type_id": "hw.bolt.hsfg_hex:M20x80-10.9",
                "catalog_id": "hw.bolt.hsfg_hex",
                "variant_id": "M20x80-10.9",
                "name": "HSFG Bolt M20x80",
                "category": "bolts_fasteners",
                "profile": "hex_bolt",
                "geometry": {"kind": "box", "size": [0.03, 0.03, 0.08]},
                "material": {"name": "steel", "family": "steel", "grade": "Class 10.9", "color": "#475569"},
                "unit_quantities": {"length_m": 0.08, "volume_m3": 2.5e-5, "mass_kg": 0.2},
                "universal": {
                    "identity": {
                        "component_id": "hw.bolt.hsfg_hex:M20x80-10.9",
                        "catalog_id": "hw.bolt.hsfg_hex",
                        "family": "bolts_studs",
                        "variant": "M20x80-10.9",
                    },
                    "geometry": {
                        "profile": "hex_bolt",
                        "diameter_mm": 20.0,
                        "length_mm": 80.0,
                        "head_width_mm": 30.0,
                        "head_height_mm": 12.5,
                    },
                    "material": {
                        "material_id": "steel-carbon-10.9",
                        "family": "steel",
                        "grade": "Class 10.9",
                        "density_kg_m3": 7850.0,
                    },
                    "quantities": {
                        "count": 1,
                        "length_m": 0.08,
                        "volume_m3": 2.5e-5,
                        "mass_kg": 0.2,
                        "unit": "nos",
                        "included": True,
                    },
                },
            },
            "mep.valve.gate:DN100": {
                "type_id": "mep.valve.gate:DN100",
                "catalog_id": "mep.valve.gate",
                "variant_id": "DN100",
                "name": "Gate Valve DN100",
                "category": "valves",
                "profile": "valve",
                "geometry": {"kind": "box", "size": [0.25, 0.25, 0.3]},
                "material": {"name": "steel", "family": "steel", "color": "#0284c7"},
                "unit_quantities": {"length_m": 0.25, "volume_m3": 0.01, "mass_kg": 18.0},
                "universal": {
                    "identity": {
                        "component_id": "mep.valve.gate:DN100",
                        "catalog_id": "mep.valve.gate",
                        "family": "mep_valves",
                        "variant": "DN100",
                    },
                    "geometry": {
                        "profile": "mep_equipment",
                        "width_mm": 250.0,
                        "height_mm": 300.0,
                        "length_mm": 250.0,
                    },
                    "material": {
                        "material_id": "steel-cast",
                        "family": "steel",
                        "grade": "CF8M",
                        "density_kg_m3": 7850.0,
                    },
                    "quantities": {
                        "count": 1,
                        "length_m": 0.25,
                        "volume_m3": 0.01,
                        "mass_kg": 18.0,
                        "unit": "nos",
                        "included": True,
                    },
                },
            },
            "arch.window.glazing:1500x1200": {
                "type_id": "arch.window.glazing:1500x1200",
                "catalog_id": "arch.window.glazing",
                "variant_id": "1500x1200",
                "name": "Clerestory Window",
                "category": "window",
                "profile": "window",
                "geometry": {"kind": "box", "size": [1.5, 0.12, 1.2]},
                "material": {"name": "glass", "family": "glazing", "color": "#78bdcf"},
                "unit_quantities": {"length_m": 1.5, "area_m2": 1.8, "volume_m3": 0.216, "mass_kg": 45.0},
                "universal": {
                    "identity": {
                        "component_id": "arch.window.glazing:1500x1200",
                        "catalog_id": "arch.window.glazing",
                        "family": "openings",
                        "variant": "1500x1200",
                    },
                    "geometry": {
                        "profile": "window_assembly",
                        "width_mm": 1500.0,
                        "height_mm": 1200.0,
                        "thickness_mm": 120.0,
                    },
                    "material": {
                        "material_id": "glazing-dgu",
                        "family": "glazing",
                        "grade": "DGU-24mm",
                        "density_kg_m3": 2500.0,
                    },
                    "quantities": {
                        "count": 1,
                        "length_m": 1.5,
                        "area_m2": 1.8,
                        "volume_m3": 0.216,
                        "mass_kg": 45.0,
                        "unit": "sqm",
                        "included": True,
                    },
                },
            },
            "det.rebar.tie:T12": {
                "type_id": "det.rebar.tie:T12",
                "catalog_id": "det.rebar.tie",
                "variant_id": "T12",
                "name": "Stirrup T12",
                "category": "rebar_cages",
                "profile": "rebar",
                "geometry": {"kind": "box", "size": [0.012, 0.012, 0.6]},
                "material": {"name": "rebar", "family": "rebar", "color": "#dc2626"},
                "unit_quantities": {"length_m": 0.6, "volume_m3": 6.8e-5, "mass_kg": 0.53},
                "universal": {
                    "identity": {
                        "component_id": "det.rebar.tie:T12",
                        "catalog_id": "det.rebar.tie",
                        "family": "rebar",
                        "variant": "T12",
                    },
                    "geometry": {
                        "profile": "rebar_bar",
                        "diameter_mm": 12.0,
                        "length_mm": 600.0,
                    },
                    "material": {
                        "material_id": "rebar-fe500d",
                        "family": "rebar",
                        "grade": "Fe500D",
                        "density_kg_m3": 7850.0,
                    },
                    "quantities": {
                        "count": 1,
                        "length_m": 0.6,
                        "volume_m3": 6.8e-5,
                        "mass_kg": 0.53,
                        "unit": "kg",
                        "included": True,
                    },
                },
            },
        },
        "occurrence_patterns": [
            {
                "pattern_id": "pat-hall_a-bolts",
                "zone_id": "hall_a",
                "assembly_id": "hall_a:ep_1",
                "host_component_id": "hall_a:plate_1",
                "type_id": "hw.bolt.hsfg_hex:M20x80-10.9",
                "kind": "grid",
                "base_transform": {"position": [0.0, 0.0, 6.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
                "grid": {"rows": 2, "cols": 2, "pitch_x_m": 0.12, "pitch_y_m": 0.09},
                "count": 4,
            },
            {
                "pattern_id": "pat-hall_b-bolts",
                "zone_id": "hall_b",
                "assembly_id": "hall_b:ep_1",
                "host_component_id": "hall_b:plate_1",
                "type_id": "hw.bolt.hsfg_hex:M20x80-10.9",
                "kind": "grid",
                "base_transform": {"position": [40.0, 10.0, 6.0], "rotation_deg": [0.0, 0.0, 35.0], "scale": [1.0, 1.0, 1.0]},
                "grid": {"rows": 2, "cols": 2, "pitch_x_m": 0.12, "pitch_y_m": 0.09},
                "count": 4,
            },
            {
                "pattern_id": "pat-hall_a-valves",
                "zone_id": "hall_a",
                "assembly_id": "hall_a:mep_header",
                "type_id": "mep.valve.gate:DN100",
                "kind": "linear",
                "base_transform": {"position": [2.0, 1.0, 3.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
                "grid": {"pitch_x_m": 3.0, "pitch_y_m": 0.0, "pitch_z_m": 0.0},
                "count": 2,
            },
            {
                "pattern_id": "pat-hall_b-windows",
                "zone_id": "hall_b",
                "assembly_id": "hall_b:facade_e",
                "type_id": "arch.window.glazing:1500x1200",
                "kind": "linear",
                "base_transform": {"position": [40.0, 12.0, 4.5], "rotation_deg": [0.0, 0.0, 35.0], "scale": [1.0, 1.0, 1.0]},
                "grid": {"pitch_x_m": 3.0, "pitch_y_m": 0.0, "pitch_z_m": 0.0},
                "count": 3,
            },
            {
                "pattern_id": "pat-hall_b-rebar",
                "zone_id": "hall_b",
                "assembly_id": "hall_b:col_1",
                "type_id": "det.rebar.tie:T12",
                "kind": "linear",
                "base_transform": {"position": [40.0, 10.0, 0.5], "rotation_deg": [0.0, 0.0, 35.0], "scale": [1.0, 1.0, 1.0]},
                "grid": {"pitch_x_m": 0.0, "pitch_y_m": 0.0, "pitch_z_m": 0.2},
                "count": 4,
            },
        ],
        "overrides": {},
        "metadata": {"source": "two_halls_fixture", "frame": "local_enu_meters"},
    }


def test_two_halls_validation_expansion_and_exports():
    doc = _build_two_halls_doc(1, 1)
    assert validate_document(doc, project_id=1, scenario_id=1, project_type="building") == []

    expanded = expand_occurrence_patterns(doc)
    # 2 plates + 4 bolts(A) + 4 bolts(B) + 2 valves + 3 windows + 4 rebar = 19 total
    assert len(expanded) == 19
    ids = [c["id"] for c in expanded]
    assert len(set(ids)) == 19

    # Verify Hall B rotated bolt world coordinate (row=0, col=1 -> local (0.12, 0, 0) rotated 35 deg around Z)
    bolt_b1 = next(c for c in expanded if c["id"] == "occ::pat-hall_b-bolts::1")
    expected_x = 40.0 + 0.12 * math.cos(math.radians(35.0))
    expected_y = 10.0 + 0.12 * math.sin(math.radians(35.0))
    assert bolt_b1["transform"]["position"][0] == pytest.approx(expected_x, abs=1e-6)
    assert bolt_b1["transform"]["position"][1] == pytest.approx(expected_y, abs=1e-6)
    assert bolt_b1["transform"]["rotation_deg"] == [0.0, 0.0, 35.0]

    # Verify quantities & downstream exports consume all 19 items (0 omitted, 0 duplicated)
    impact = calculate_revision_impact(doc)
    assert impact["hardware_summary"]["total_count"] == 14  # 8 bolts + 2 valves + 4 rebar
    assert impact["layer_quantities"]["glazing_sqm"] == pytest.approx(3 * 1.8, abs=1e-3)

    spec = document_to_geometry_spec(doc)
    assert len(spec["objects"]) == 19

    ifc_bytes = generate_ifc(doc, project_name="TwoHalls", revision_id=1)
    ifc_text = ifc_bytes.decode("utf-8", errors="ignore")
    import ifcopenshell

    ifc_model = ifcopenshell.file.from_string(ifc_text)
    ifc_tags = [str(getattr(el, "Tag", "") or "") for el in ifc_model.by_type("IfcElement")]
    assert sum(1 for t in ifc_tags if t.startswith("occ::pat-hall_a-bolts::")) == 4
    assert sum(1 for t in ifc_tags if t.startswith("occ::pat-hall_b-bolts::")) == 4
    assert sum(1 for t in ifc_tags if t.startswith("occ::pat-hall_a-valves::")) == 2
    assert sum(1 for t in ifc_tags if t.startswith("occ::pat-hall_b-windows::")) == 3
    assert sum(1 for t in ifc_tags if t.startswith("occ::pat-hall_b-rebar::")) == 4

    dxf_bytes = generate_dxf(spec, project_name="TwoHalls")
    assert len(dxf_bytes) > 500
    assert b"BOLTS_FASTENERS" in dxf_bytes


def test_two_halls_three_scopes_lock_undo_and_draft_isolation(isolated_client):
    client = isolated_client["client"]
    headers = isolated_client["headers"]
    pid = isolated_client["project_id"]
    rev_id = isolated_client["revision_id"]
    SessionLocal = isolated_client["SessionLocal"]

    # 1. Single occurrence preview & stage
    r_prev1 = client.post(
        f"/api/projects/{pid}/part-edits/preview-scope",
        headers=headers,
        json={
            "edit_scope": "single_occurrence",
            "target_ids": ["occ::pat-hall_a-bolts::0"],
            "locked_exception_ids": [],
        },
    )
    assert r_prev1.status_code == 200
    p1 = r_prev1.json()
    assert p1["affected_occurrence_ids"] == ["occ::pat-hall_a-bolts::0"]
    assert p1["locked_occurrence_ids"] == []

    # 2. Whole assembly preview (Hall A bolts: 4 total, 1 locked exception -> 3 affected)
    r_prev2 = client.post(
        f"/api/projects/{pid}/part-edits/preview-scope",
        headers=headers,
        json={
            "edit_scope": "whole_assembly",
            "target_ids": ["occ::pat-hall_a-bolts::0"],
            "locked_exception_ids": ["occ::pat-hall_a-bolts::3"],
        },
    )
    assert r_prev2.status_code == 200
    p2 = r_prev2.json()
    assert set(p2["affected_occurrence_ids"]) == {
        "occ::pat-hall_a-bolts::0",
        "occ::pat-hall_a-bolts::1",
        "occ::pat-hall_a-bolts::2",
    }
    assert p2["locked_occurrence_ids"] == ["occ::pat-hall_a-bolts::3"]

    # 3. Matching copies across Hall A & Hall B + persisted override-lock on Hall B bolt #2
    r_lock = client.patch(
        f"/api/projects/{pid}/occurrences/occ::pat-hall_b-bolts::2/override-lock",
        headers=headers,
        json={"locked": True},
    )
    assert r_lock.status_code == 200
    lock_body = r_lock.json()
    draft_id = lock_body["draftId"]
    assert lock_body["locked"] is True

    r_prev3 = client.post(
        f"/api/projects/{pid}/part-edits/preview-scope",
        headers=headers,
        json={
            "edit_scope": "matching_copies",
            "target_ids": ["occ::pat-hall_a-bolts::0"],
            "locked_exception_ids": ["occ::pat-hall_a-bolts::3"],
            "draft_id": draft_id,
        },
    )
    assert r_prev3.status_code == 200
    p3 = r_prev3.json()
    assert len(p3["affected_occurrence_ids"]) == 6  # 8 total bolts - 2 locked
    assert set(p3["locked_occurrence_ids"]) == {
        "occ::pat-hall_a-bolts::3",
        "occ::pat-hall_b-bolts::2",
    }

    # Stage matching_copies edit (M20 -> M24 triggers plate hole check warning/fail on 22mm plate holes!)
    r_stage = client.post(
        f"/api/projects/{pid}/part-edits/stage",
        headers=headers,
        json={
            "edit_scope": "matching_copies",
            "target_ids": ["occ::pat-hall_a-bolts::0"],
            "locked_exception_ids": ["occ::pat-hall_a-bolts::3"],
            "draft_id": draft_id,
            "patch": {"variant_id": "M24x90-10.9", "material": {"color": "#0f766e"}},
        },
    )
    assert r_stage.status_code == 200
    staged = r_stage.json()
    assert len(staged["affected_occurrence_ids"]) == 6
    assert len(staged["patch_inverse"]) == 6
    assert any(c["status"] == "FAILED" and "IS 800" in c["code_clause"] for c in staged["checks"])

    # Draft isolation: ModelRevision MUST remain untouched!
    with SessionLocal() as db:
        rev_row = db.get(ModelRevision, rev_id)
        assert rev_row is not None
        assert rev_row.document_json["overrides"] == {}
        draft_row = db.get(AssistantDraftSession, draft_id)
        assert draft_row is not None and draft_row.status == "ACTIVE"

    # Undo staged edit via inverse JSON patch
    r_undo = client.post(
        f"/api/projects/{pid}/part-edits/undo",
        headers=headers,
        json={"draft_id": draft_id},
    )
    assert r_undo.status_code == 200
    undone = r_undo.json()
    assert len(undone["undone_occurrence_ids"]) == 6
    assert undone["remaining_undo_steps"] == 0

    # Multi-domain scope checks: valves, windows, rebar
    for scope, tid, expected_n in (
        ("whole_assembly", "occ::pat-hall_a-valves::0", 2),
        ("matching_copies", "occ::pat-hall_b-windows::0", 3),
        ("whole_assembly", "occ::pat-hall_b-rebar::1", 4),
    ):
        r_m = client.post(
            f"/api/projects/{pid}/part-edits/preview-scope",
            headers=headers,
            json={"edit_scope": scope, "target_ids": [tid]},
        )
        assert r_m.status_code == 200
        assert len(r_m.json()["affected_occurrence_ids"]) == expected_n


def test_concurrent_plate_hole_edit_returns_409_draft_conflict(isolated_client):
    client = isolated_client["client"]
    headers = isolated_client["headers"]
    pid = isolated_client["project_id"]
    scen_id = isolated_client["scenario_id"]
    SessionLocal = isolated_client["SessionLocal"]

    r_prev = client.post(
        f"/api/projects/{pid}/part-edits/preview-scope",
        headers=headers,
        json={"edit_scope": "whole_assembly", "target_ids": ["occ::pat-hall_a-bolts::0"]},
    )
    assert r_prev.status_code == 200
    prev = r_prev.json()

    # External edit concurrently updates hall_a:plate_1 hole_dia_mm to 26.0 in revision 2
    with SessionLocal() as db:
        head = db.get(ProjectHead, pid)
        rev1 = db.get(ModelRevision, head.head_revision_id)
        doc2 = json.loads(json.dumps(rev1.document_json))
        doc2["components"][0]["metadata"]["hole_dia_mm"] = 26.0
        rev2 = ModelRevision(
            project_id=pid,
            design_scenario_id=scen_id,
            revision_number=2,
            document_json=doc2,
            source="manual_edit",
            user_id=isolated_client["user_id"],
        )
        db.add(rev2)
        db.flush()
        head.head_revision_id = rev2.id
        head.head_etag = '"rev-2"'
        db.commit()

    r_stage = client.post(
        f"/api/projects/{pid}/part-edits/stage",
        headers=headers,
        json={
            "edit_scope": "whole_assembly",
            "target_ids": ["occ::pat-hall_a-bolts::0"],
            "base_revision_id": prev["base_revision_id"],
            "expected_host_snapshot_hash": prev["host_snapshot_hash"],
            "patch": {"variant_id": "M24x90-10.9"},
        },
    )
    assert r_stage.status_code == 409
    detail = r_stage.json()["detail"]
    assert detail["code"] == "DRAFT_CONFLICT"


def test_model_zone_blobs_offload_rehydrate_and_sha256_tamper_rejection(isolated_client):
    SessionLocal = isolated_client["SessionLocal"]
    pid = isolated_client["project_id"]
    rev_id = isolated_client["revision_id"]

    doc = _build_two_halls_doc(pid, isolated_client["scenario_id"])
    # Make hall_a exceed 256 inline occurrences
    doc["occurrence_patterns"][0]["count"] = 300
    doc["occurrence_patterns"][0]["grid"] = {"rows": 15, "cols": 20, "pitch_x_m": 0.12, "pitch_y_m": 0.09}
    doc["overrides"]["occ::pat-hall_a-bolts::42"] = {"custom_note": "torque-checked"}

    with SessionLocal() as db:
        offloaded = offload_zone_blobs(db, pid, rev_id, doc, commit=True)
        assert offloaded["zone_blobs"]["hall_a"]["offloaded"] is True
        assert offloaded["zone_blobs"]["hall_a"]["occurrence_count"] >= 300
        # hall_a patterns should be offloaded while hall_b (< 256) remains inline
        remaining_pids = {p["pattern_id"] for p in offloaded["occurrence_patterns"]}
        assert "pat-hall_a-bolts" not in remaining_pids
        assert "pat-hall_b-bolts" in remaining_pids
        assert "occ::pat-hall_a-bolts::42" not in offloaded["overrides"]

        # Rehydrate and verify exact restoration
        rehydrated = rehydrate_zone_blobs(db, pid, rev_id, offloaded, zone_ids=["hall_a"])
        assert len(expand_occurrence_patterns(rehydrated)) == 315
        assert rehydrated["overrides"]["occ::pat-hall_a-bolts::42"]["custom_note"] == "torque-checked"

        # Tamper ModelZoneBlob bytes and verify fail-closed SHA-256 rejection
        blob_row = (
            db.query(ModelZoneBlob)
            .filter_by(project_id=pid, model_revision_id=rev_id, zone_id="hall_a")
            .one()
        )
        blob_row.blob_sha256 = "0" * 64
        db.commit()

        with pytest.raises(ValueError, match="ZONE_BLOB_INTEGRITY_MISMATCH"):
            rehydrate_zone_blobs(db, pid, rev_id, offloaded, zone_ids=["hall_a"])


def test_50k_bolts_ext_mesh_gpu_instancing_under_2mb_and_sub_millimeter_accuracy():
    doc = _build_two_halls_doc(1, 1)
    # 25,000 bolts in Hall A (0 deg) + 25,000 bolts in Hall B (35 deg rotated) = 50,000 bolts
    doc["occurrence_patterns"] = [
        {
            "pattern_id": "pat-hall_a-50k",
            "zone_id": "hall_a",
            "assembly_id": "hall_a:ep_1",
            "type_id": "hw.bolt.hsfg_hex:M20x80-10.9",
            "kind": "grid",
            "base_transform": {"position": [0.0, 0.0, 6.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
            "grid": {"rows": 100, "cols": 250, "pitch_x_m": 0.15, "pitch_y_m": 0.15},
            "count": 25000,
        },
        {
            "pattern_id": "pat-hall_b-50k",
            "zone_id": "hall_b",
            "assembly_id": "hall_b:ep_1",
            "type_id": "hw.bolt.hsfg_hex:M20x80-10.9",
            "kind": "grid",
            "base_transform": {"position": [100.0, 20.0, 6.0], "rotation_deg": [0.0, 0.0, 35.0], "scale": [1.0, 1.0, 1.0]},
            "grid": {"rows": 100, "cols": 250, "pitch_x_m": 0.15, "pitch_y_m": 0.15},
            "count": 25000,
        },
    ]

    spec = document_to_geometry_spec(doc)
    glb_bytes = generate_glb(spec, quality="final")
    assert len(glb_bytes) < 2_000_000, f"50k bolts GLB exceeded 2 MB SLA: {len(glb_bytes)} bytes"

    # Unpack GLB JSON & BIN chunks and verify EXT_mesh_gpu_instancing + accuracy
    magic, version, _ = struct.unpack_from("<III", glb_bytes, 0)
    assert magic == 0x46546C67 and version == 2
    json_len, json_type = struct.unpack_from("<II", glb_bytes, 12)
    assert json_type == 0x4E4F534A
    gltf = json.loads(glb_bytes[20 : 20 + json_len].decode("utf-8"))
    bin_off = 20 + json_len
    bin_len, bin_type = struct.unpack_from("<II", glb_bytes, bin_off)
    assert bin_type == 0x004E4942
    bin_data = glb_bytes[bin_off + 8 : bin_off + 8 + bin_len]

    assert "EXT_mesh_gpu_instancing" in (gltf.get("extensionsUsed") or [])
    inst_nodes = [
        n for n in (gltf.get("nodes") or [])
        if isinstance(n.get("extensions"), dict) and "EXT_mesh_gpu_instancing" in n["extensions"]
    ]
    assert inst_nodes

    total_instances = 0
    all_translations = []
    all_rotations = []
    for node in inst_nodes:
        attrs = node["extensions"]["EXT_mesh_gpu_instancing"]["attributes"]
        t_acc = gltf["accessors"][attrs["TRANSLATION"]]
        r_acc = gltf["accessors"][attrs["ROTATION"]]
        assert t_acc["count"] == r_acc["count"]
        total_instances += t_acc["count"]

        t_bv = gltf["bufferViews"][t_acc["bufferView"]]
        r_bv = gltf["bufferViews"][r_acc["bufferView"]]
        t_arr = np.frombuffer(bin_data, dtype="<f4", count=t_acc["count"] * 3, offset=t_bv["byteOffset"]).reshape((-1, 3))
        r_arr = np.frombuffer(bin_data, dtype="<f4", count=r_acc["count"] * 4, offset=r_bv["byteOffset"]).reshape((-1, 4))
        all_translations.append(t_arr)
        all_rotations.append(r_arr)

    assert total_instances == 50000
    translations = np.vstack(all_translations)
    rotations = np.vstack(all_rotations)

    # Verify Hall B instance idx=251 (row=1, col=1 -> local (0.15, 0.15, 0) rotated 35 deg around Z)
    # Z-up (x, y, z) maps to Y-up (x, z, -y) under _Z_UP_TO_Y_UP (Rx(-90 deg))
    hb_idx = 25000 + 251
    lx, ly = 0.15, 0.15
    rad = math.radians(35.0)
    wx = 100.0 + lx * math.cos(rad) - ly * math.sin(rad)
    wy = 20.0 + lx * math.sin(rad) + ly * math.cos(rad)
    wz = 6.0
    expected_yup = np.array([wx, wz, -wy], dtype=np.float64)
    actual_yup = translations[hb_idx].astype(np.float64)
    pos_err_m = float(np.linalg.norm(actual_yup - expected_yup))
    assert pos_err_m <= 0.001, f"Position error {pos_err_m * 1000:.3f} mm exceeds 1.0 mm SLA"

    # Rotation check: yaw +35 deg around world Z corresponds to +35 deg around Y-up Y axis -> qy = sin(17.5 deg), qw = cos(17.5 deg)
    qx, qy, qz, qw = [float(v) for v in rotations[hb_idx]]
    dot = abs(qy * math.sin(rad / 2.0) + qw * math.cos(rad / 2.0))
    ang_err_deg = math.degrees(2.0 * math.acos(min(1.0, dot)))
    assert ang_err_deg <= 0.05, f"Rotation error {ang_err_deg:.4f} deg exceeds 0.05 deg SLA"


def test_validate_document_allows_offloaded_zone_blobs_and_rejects_invalid_stubs():
    offloaded_doc = {
        "schema_version": 1,
        "project_id": 1,
        "scenario_id": 1,
        "project_type": "building",
        "units": "metric",
        "components": [],
        "occurrence_patterns": [],
        "zone_blobs": {
            "hall_a": {
                "zone_id": "hall_a",
                "blob_sha256": "a" * 64,
                "occurrence_count": 300,
                "byte_length": 1024,
                "offloaded": True,
            }
        },
    }
    assert validate_document(offloaded_doc, project_id=1, scenario_id=1, project_type="building") == []

    bad_doc = json.loads(json.dumps(offloaded_doc))
    bad_doc["zone_blobs"]["hall_a"]["blob_sha256"] = "bad-sha"
    errs = validate_document(bad_doc, project_id=1, scenario_id=1, project_type="building")
    assert any("blob_sha256" in e for e in errs)


def test_end_to_end_zone_blobs_save_preview_accept_and_exports(isolated_client, tmp_path, monkeypatch):
    import ifcopenshell
    from fastapi import HTTPException
    from app.services.assistant.draft_service import AssistantDraftService
    from app.services.pipeline.command_service import ProjectCommandService

    monkeypatch.setattr(settings, "LOCAL_STORAGE_DIR", str(tmp_path / "storage"))

    client = isolated_client["client"]
    headers = isolated_client["headers"]
    pid = isolated_client["project_id"]
    scen_id = isolated_client["scenario_id"]
    uid = isolated_client["user_id"]
    SessionLocal = isolated_client["SessionLocal"]

    heavy_doc = _build_two_halls_doc(pid, scen_id)
    # Use a single structural footing/column baseplate setup that passes catalog identity + connectivity
    heavy_doc["components"] = [
        {
            "id": "hall_a:col_1",
            "name": "Hall A Column C1",
            "category": "columns",
            "catalog_id": "str_steel_i_section",
            "identity": {
                "component_id": "hall_a:col_1",
                "catalog_id": "str_steel_i_section",
                "family": "steel_structural",
                "variant": "ISMB-300",
            },
            "structural_tier": "primary_structural_core",
            "material_family": "steel",
            "visible": True,
            "locked": False,
            "geometry": {"kind": "box", "size": [0.3, 0.3, 4.0]},
            "transform": {"position": [0.0, 0.0, 2.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
            "material": {"name": "steel", "family": "steel", "color": "#25589e"},
            "metadata": {"zone_id": "hall_a", "piece_mark": "C-1", "steel_profile": "I_SECTION", "hole_dia_mm": 22.0, "hole_rows": 2, "hole_cols": 2},
        },
        {
            "id": "hall_a:plate_1",
            "name": "Hall A Base Plate",
            "category": "base_plates",
            "catalog_id": "str_conn_baseplate",
            "identity": {
                "component_id": "hall_a:plate_1",
                "catalog_id": "str_conn_baseplate",
                "family": "steel_connections",
                "variant": "BP-400X400X24",
            },
            "structural_tier": "secondary_connections",
            "material_family": "steel",
            "visible": True,
            "locked": False,
            "geometry": {"kind": "box", "size": [0.4, 0.4, 0.024]},
            "transform": {"position": [0.0, 0.0, -0.012], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
            "material": {"name": "steel", "family": "steel", "color": "#d97706"},
            "metadata": {"zone_id": "hall_a", "host_component_id": "hall_a:col_1", "hole_dia_mm": 22.0},
        },
    ]
    heavy_doc["occurrence_patterns"] = [
        {
            "pattern_id": "pat-heavy-300",
            "zone_id": "hall_a",
            "assembly_id": "hall_a:bp_1",
            "host_component_id": "hall_a:plate_1",
            "type_id": "hw.bolt.hsfg_hex:M20x80-10.9",
            "kind": "grid",
            "base_transform": {"position": [0.0, 0.0, 0.02], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
            "grid": {"rows": 15, "cols": 20, "pitch_x_m": 0.12, "pitch_y_m": 0.09},
            "count": 300,
        }
    ]

    # 1. commit_external_revision offloads heavy zone into ModelZoneBlob
    with SessionLocal() as db:
        res = ProjectCommandService(qa_evaluator=lambda d, **kw: {"passed": True}).commit_external_revision(
            db,
            project_id=pid,
            scenario_id=scen_id,
            actor_id=uid,
            document=heavy_doc,
            source="manual_edit",
            action="heavy_zone_commit",
            allow_in_collaborative_mode=True,
            bim_qa_mode="enforce",
        )
        rev2_id = res.revision.id
        assert res.revision.document_json["zone_blobs"]["hall_a"]["offloaded"] is True
        assert res.revision.document_json["occurrence_patterns"] == []
        assert db.query(ModelZoneBlob).filter_by(project_id=pid, model_revision_id=rev2_id, zone_id="hall_a").count() == 1

    # 2. model_revisions GET /latest and POST /ai-edit rehydrate zone_blobs transparently
    r_latest = client.get(f"/api/projects/{pid}/scenarios/{scen_id}/model-revisions/latest", headers=headers)
    assert r_latest.status_code == 200
    latest_doc = r_latest.json()["document"]
    assert len(latest_doc["occurrence_patterns"]) == 1
    assert latest_doc["occurrence_patterns"][0]["count"] == 300

    r_ai = client.post(
        f"/api/projects/{pid}/scenarios/{scen_id}/model-revisions/{rev2_id}/ai-edit",
        headers=headers,
        json={"prompt": "raise Hall A Column C1 by 0.5"},
    )
    assert r_ai.status_code == 200
    assert len(r_ai.json()["candidate_document"]["occurrence_patterns"]) == 1

    # 3. Exports (glb, ifc, dxf, deliverables.zip) rehydrate zone_blobs -> all 300 bolts present
    r_glb = client.get(f"/api/projects/{pid}/exports/model.glb?revision_id={rev2_id}&draft_preview=true", headers=headers)
    assert r_glb.status_code == 200
    assert b"EXT_mesh_gpu_instancing" in r_glb.content

    r_ifc = client.get(f"/api/projects/{pid}/exports/model.ifc?revision_id={rev2_id}&draft_preview=true", headers=headers)
    assert r_ifc.status_code == 200
    ifc_model = ifcopenshell.file.from_string(r_ifc.content.decode("utf-8", errors="ignore"))
    bolt_tags = [str(getattr(el, "Tag", "") or "") for el in ifc_model.by_type("IfcElement")]
    assert sum(1 for t in bolt_tags if t.startswith("occ::pat-heavy-300::")) == 300

    r_dxf = client.get(f"/api/projects/{pid}/exports/model.dxf?revision_id={rev2_id}&draft_preview=true", headers=headers)
    assert r_dxf.status_code == 200
    assert len(r_dxf.content) > 500

    r_zip = client.get(f"/api/projects/{pid}/exports/deliverables.zip?revision_id={rev2_id}&draft_preview=true", headers=headers)
    assert r_zip.status_code == 200
    assert len(r_zip.content) > 500

    # 4. accept_draft offloads heavy zone into ModelZoneBlob for the accepted revision
    with SessionLocal() as db:
        svc = AssistantDraftService()
        staged = svc.stage_tool_draft(
            db,
            user_id=uid,
            project_id=pid,
            tool_name="part_edit_stage",
            arguments={"edit_scope": "single_occurrence"},
            target_scope="project_head",
            studio_id="structural",
            owner_summary="Heavy zone draft",
            staged_payload_extra={"candidate_doc": heavy_doc, "bim_qa_mode": "warn"},
        )
        receipt = svc.accept_draft(
            db,
            uid,
            staged["draftId"],
            client_request_id=f"acc-heavy-{uuid.uuid4().hex[:8]}",
        )
        rev3_id = receipt["modelRevisionId"]
        rev3 = db.get(ModelRevision, rev3_id)
        assert rev3 is not None
        assert rev3.document_json["zone_blobs"]["hall_a"]["offloaded"] is True
        assert db.query(ModelZoneBlob).filter_by(project_id=pid, model_revision_id=rev3_id, zone_id="hall_a").count() == 1


def test_staged_part_edit_enforce_bim_qa_blocks_floating_or_clashing_accept(isolated_client):
    from fastapi import HTTPException
    from app.services.assistant.draft_service import AssistantDraftService

    client = isolated_client["client"]
    headers = isolated_client["headers"]
    pid = isolated_client["project_id"]
    SessionLocal = isolated_client["SessionLocal"]

    # Stage a part edit moving hall_a:plate_1 far away (floating / unregistered catalog_id in fixture)
    r_stage = client.post(
        f"/api/projects/{pid}/part-edits/stage",
        headers=headers,
        json={
            "edit_scope": "single_occurrence",
            "target_ids": ["hall_a:plate_1"],
            "patch": {"transform_delta": {"position": [0.0, 0.0, 50.0]}},
        },
    )
    assert r_stage.status_code == 200
    draft_id = r_stage.json()["draftId"]

    with SessionLocal() as db:
        svc = AssistantDraftService()
        _, _, payload = svc._latest_version_and_pkg(db, draft_id)
        assert payload["bim_qa_mode"] == "enforce"
        with pytest.raises(HTTPException) as exc_info:
            svc.accept_draft(
                db,
                isolated_client["user_id"],
                draft_id,
                client_request_id=f"acc-fail-{uuid.uuid4().hex[:8]}",
            )
        assert exc_info.value.status_code == 422
        assert exc_info.value.detail["code"] == "BIM_QA_FAILED"
