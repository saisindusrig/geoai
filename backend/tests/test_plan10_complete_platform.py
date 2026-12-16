"""Tests for Plan 10 — Complete 476-Structure Catalog, Assistant Orchestrator, Engineering Review & Deliverables."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.coverage_registry import load_coverage_registry
from app.main import app
from app.services.design.assistant_design_orchestrator import (
    AssistantDesignRequest,
    orchestrate_structure_from_brief,
    revise_orchestrated_project,
)
from app.services.design.structure_assembly_catalog import (
    build_master_structure_catalog,
    generate_master_structure,
    list_master_structures,
)


def test_complete_coverage_zero_missing_components_across_all_775_entries():
    reg = load_coverage_registry()
    entries = reg["entries"]
    assert len(entries) == 775
    missing = [e["registry_id"] for e in entries if e.get("implementation_status") == "missing_component"]
    assert missing == [], f"Zero missing_component gaps expected, found: {missing[:10]}"

    # Every one of the 87 component groups across 12 collections has an active implementation
    comp_entries = [e for e in entries if e.get("source_document") == "component_list"]
    assert len(comp_entries) == 87
    assert all(e["implementation_status"] == "implemented_generator" for e in comp_entries)


def test_every_one_of_17_categories_generates_characteristic_3d_structure():
    mcat = build_master_structure_catalog()
    assert mcat["total_entries"] == 476
    assert len(mcat["categories"]) == 17

    seen_cats: set[int] = set()
    for cat_meta in mcat["categories"]:
        cnum = cat_meta["category_number"]
        sample = next(
            it for it in mcat["items"]
            if it["category_number"] == cnum and it["implementation_status"] != "duplicated_alias"
        )
        doc = generate_master_structure(sample["registry_id"])
        assert len(doc.get("components") or []) >= 2
        assert doc["category_number"] == cnum
        seen_cats.add(cnum)
    assert seen_cats == set(range(1, 18))


def test_assistant_orchestrator_missing_input_gating_and_revisions():
    # 1. Incomplete brief -> explicitly reveals missing inputs & blocks formal signoff
    prelim = orchestrate_structure_from_brief(
        AssistantDesignRequest(
            brief_text="40m span indoor sports arena dome with bowl seating",
            jurisdiction="IN",
            signoff_requested=True,
            engineer_name="Er. A. Kumar",
        )
    )
    assert prelim["interpretation"]["category_number"] == 4
    assert len(prelim["engineering_review"]["missing_inputs"]) == 3
    assert prelim["engineering_review"]["signoff_status"] == "PRELIMINARY_MISSING_INPUTS"

    # 2. Supply complete site inputs & engineer license via revision -> signed off cleanly!
    signed = revise_orchestrated_project(
        AssistantDesignRequest(
            brief_text="40m span indoor sports arena dome with bowl seating",
            jurisdiction="US",
            soil_bearing_kpa=240.0,
            wind_speed_ms=42.0,
            seismic_zone="SDC C",
            engineer_name="P.E. J. Carter",
            engineer_license="PE-90412",
            signoff_requested=True,
        ),
        {"span_m": 46.0},
    )
    assert signed["engineering_review"]["missing_inputs"] == []
    assert signed["engineering_review"]["signoff_status"] == "SIGNED_OFF"
    assert signed["boq_and_cost"]["currency"] == "USD"
    assert signed["revision_digest"] != prelim["revision_digest"]


def test_pilot_project_synchronized_deliverables_and_plan10_api_routes():
    pilot = orchestrate_structure_from_brief(
        AssistantDesignRequest(
            brief_text="5-story commercial office building with curtain wall and elevator",
            jurisdiction="IN",
            soil_bearing_kpa=220.0,
            wind_speed_ms=44.0,
            seismic_zone="Zone III",
            engineer_name="Er. R. Verma",
            engineer_license="CE-11204",
            signoff_requested=True,
            include_binary_exports=True,
        )
    )
    # Check synchronized deliverable outputs from the common revision
    assert pilot["revision_digest"] == pilot["engineering_review"]["revision_digest"]
    assert pilot["exports_summary"]["ifc4_valid"] is True
    assert pilot["exports_summary"]["glb_valid"] is True
    assert pilot["exports_summary"]["dxf_ga_valid"] is True
    assert pilot["boq_and_cost"]["currency"] == "INR"
    assert pilot["boq_and_cost"]["estimated_cost_local"] > 0.0
    assert pilot["architectural_schedule"] is not None
    assert pilot["construction_sequence"]["total_duration_days"] > 0

    client = TestClient(app)
    r_list = client.get("/api/catalog/master-structures", params={"q": "cable-stayed"})
    assert r_list.status_code == 200
    assert r_list.json()["total_matched"] >= 1

    r_gen = client.post("/api/catalog/master-structures/generate", json={"registry_id": "STRUC-06-001"})
    assert r_gen.status_code == 200
    doc = r_gen.json()

    r_pkg = client.post(
        "/api/catalog/engineering/deliverables-package",
        json={"document": doc, "brief": {"project_name": "Pilot Bridge", "jurisdiction": "EU"}},
    )
    assert r_pkg.status_code == 200
    pkg = r_pkg.json()
    assert pkg["boq_and_cost"]["currency"] == "EUR"
    assert pkg["exports_summary"]["ifc4_valid"] is True


def test_site_assistant_build_master_structure_0_to_100_persists_layers_and_revision():
    from types import SimpleNamespace
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.db.models import Base, User, Project, ModelRevision, QuantityEstimate
    from app.services.assistant import site_tools
    from app.services.design.editable_model import validate_document

    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine)
    with SessionLocal() as db:
        u = User(name="Engineer", email="eng@struvocivil.local", password_hash="x", role="engineer")
        db.add(u)
        db.flush()
        p = Project(user_id=u.id, name="Cable-Stayed Crossing", project_type="unclassified", units="metric")
        db.add(p)
        db.commit()
        db.refresh(p)

        req_ctx = SimpleNamespace(
            project_id=p.id,
            dirty=False,
            revision_id=None,
            selected_ids=[],
            page=f"/projects/{p.id}/workspace",
        )
        res = site_tools.execute(
            "build_master_structure",
            {
                "project_id": p.id,
                "brief_text": "Build a 120m span cable-stayed bridge across the river",
                "jurisdiction": "IN",
                "span_m": 120.0,
            },
            db,
            u.id,
            req_ctx,
        )
        assert res["kind"] == "master_build_0_to_100"
        assert res["progressiveReveal"] is True
        assert [s["progress_pct"] for s in res["buildStages"]] == [0, 22, 48, 68, 86, 100]
        assert res["componentCount"] >= 4
        assert "LOD 100" in res["buildStages"][0]["lod_range"]
        assert "LOD 350" in res["buildStages"][3]["lod_range"]

        rev = db.get(ModelRevision, res["revisionId"])
        assert rev is not None
        doc = rev.document_json
        assert validate_document(doc, project_id=p.id, scenario_id=res["scenarioId"], project_type=p.project_type) == []
        tiers = {c["structural_tier"] for c in doc["components"]}
        assert {"subsurface_foundation", "primary_structural_core", "internal_structural_detail"}.issubset(tiers)

        est = db.query(QuantityEstimate).filter_by(model_revision_id=rev.id).first()
        assert est is not None
        assert est.total_cost_estimate >= 0.0
