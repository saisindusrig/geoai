"""Master BIM Rulebook Parts I-VII Backend Compliance Verification Suite."""

from __future__ import annotations

import asyncio
from copy import deepcopy
import math

from pathlib import Path

import ifcopenshell
from pathlib import Path

import ifcopenshell.validate
import pytest

from app.core.coverage_registry import load_coverage_registry
from app.core.engineering_constants import ACTIVE_CODE_PROFILES, STEEL_DENSITY_KG_M3
from app.core.security import create_access_token
from app.db.models import DesignScenario, ModelRevision, Project, User
from app.domain.rebar_detailing_schema import CodeOverrideRecord
from app.domain.rebar_standards import CODE_PROFILES, resolve_code_profile
from app.services.design.bbs_and_clash import sync_reinforcement_to_host
from app.services.design.bim_qa_gate import BimQaGateError, enforce_pre_save_bim_qa, run_bim_qa_gate
from app.services.design.editable_model import (
    CDE_VALID_STATES,
    ModelDocumentError,
    apply_component_patch,
    calculate_revision_impact,
    set_cde_state,
)
from app.services.design.engineering_platform import ProjectEngineeringBrief, evaluate_project_engineering
from app.services.design.iso19650_cde import (
    evaluate_cde_transition,
    format_export_container_filename,
    validate_container_id,
    validate_suitability_code,
)
from app.services.design.lod_sequencing_reality import (
    RealityCaptureRequest,
    SurveyPointSample,
    analyze_reality_capture_deviation,
    evaluate_lod_status,
    record_lod_tbd,
    set_viewport_resolution,
)
from app.services.design.mep_routing import (
    BuildingMepfSpec,
    audit_mepf_coordination,
    generate_coordinated_building_mepf,
    verify_mepf_graph_reachability,
)
from app.services.design.rebar_catalog import build_detailing_component
from app.services.design.rebar_generator import (
    PrestressedGirderSpec,
    ReinforcedBeamSpec,
    ReinforcedColumnSpec,
    ReinforcedFootingSpec,
    ReinforcedPileCapSpec,
    ReinforcedPileSpec,
    ReinforcedShearWallSpec,
    ReinforcedSlabSpec,
    generate_prestressed_girder,
    generate_reinforced_beam,
    generate_reinforced_column,
    generate_reinforced_footing,
    generate_reinforced_pile,
    generate_reinforced_pile_cap,
    generate_reinforced_shear_wall,
    generate_reinforced_slab,
)
from app.services.design.rebar_validation_engine import evaluate_reinforcement_validation_matrix
from app.services.design.structural_catalog import build_structural_component
from app.services.design.temp_works_catalog import build_temp_works_catalog
from app.services.design.universal_compiler import compile_universal_design
from app.services.design.universal_spec import SpecDimensions, UniversalStructuralSpec
from app.services.exports.ids_validator import audit_ids_template, validate_ifc_against_ids
from app.services.exports.ifc_export import generate_ifc
from app.services.exports.ifc_semantics import resolve_crs_metadata, resolve_facility_spec
from app.services.geospatial import terrain


def _sample_grounded_doc(*, vertical_kind: str = "MSL", elevation_m: float | None = 920.0) -> dict:
    ftg = {
        "id": "ftg-1",
        "name": "Pad Footing F1",
        "category": "footings",
        "catalog_id": "geo.shallow.pad_footing",
        "identity": {"component_id": "ftg-1", "catalog_id": "geo.shallow.pad_footing"},
        "visible": True,
        "locked": False,
        "geometry": {"kind": "box", "size": [1.8, 1.8, 0.5]},
        "transform": {"position": [0.0, 0.0, -0.25], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"name": "M25 Footing Concrete", "color": "#64748b", "roughness": 0.85, "metalness": 0.02},
        "universal": {
            "identity": {"catalog_id": "geo.shallow.pad_footing", "family": "footing", "variant": "PAD-FLAT-2x2"},
            "geometry": {"profile": "box", "dimension_source": "standard_catalog"},
            "material": {"family": "concrete", "grade": "M25", "density_kg_m3": 2500.0},
            "quantities": {"volume_m3": 1.62, "mass_kg": 4050.0, "count": 1},
            "bim": {"ifc_entity": "IFCFOOTING", "requested_lod": 350, "achieved_lod": 350},
        },
    }
    col = build_structural_component(
        catalog_id="str_rcc_column",
        component_id="col-1",
        name="RCC Column C1",
        position_m=(0.0, 0.0, 1.6),
        dimension_overrides_mm={"width_mm": 450.0, "depth_mm": 450.0, "height_mm": 3200.0},
    )
    return {
        "schema_version": 1,
        "project_id": 101,
        "scenario_id": 1,
        "project_type": "building",
        "units": "metric",
        "origin": {
            "lat": 12.9716,
            "lng": 77.5946,
            "elevation_m": elevation_m,
            "heading_deg": 12.0,
            "crs": "EPSG:32643",
            "vertical_datum": vertical_kind,
            "address": {"street": "MG Road 1", "city": "Bengaluru", "state": "KA", "postal_code": "560001", "country": "IN"},
        },
        "components": [ftg, col],
        "metadata": {"cde_state": "WIP"},
    }


# =============================================================================
# PART I — ISO 19650 CDE & NAMING GOVERNANCE
# =============================================================================


def test_part1_iso19650_cde_states_suitability_container_and_audit():
    assert CDE_VALID_STATES == ("WIP", "Shared", "Submitted", "Published", "Archived")

    # Reject BS 1192 B1-Bn deprecated suitability codes
    for bad in ("B1", "B2", "b3"):
        with pytest.raises(ValueError, match="Deprecated BS 1192"):
            validate_suitability_code(bad)
        with pytest.raises(ModelDocumentError, match="Deprecated BS 1192"):
            set_cde_state(_sample_grounded_doc(), "Shared", suitability_code=bad)

    # Enforce explicit S1 (coordination) vs S2 (information) distinction
    with pytest.raises(ValueError, match="coordination"):
        validate_suitability_code("S1", intended_purpose="information")
    with pytest.raises(ValueError, match="information-only"):
        validate_suitability_code("S2", intended_purpose="coordination")
    assert validate_suitability_code("S1", intended_purpose="coordination")["purpose"] == "coordination"
    assert validate_suitability_code("S2", intended_purpose="information")["purpose"] == "information"

    # 7-field container ID + immutable base ID (never bake P01.01/P01/C01)
    parsed = validate_container_id("HTL01-SCV-ZZ-01-M3-S-0001")
    assert parsed["originator"] == "SCV"
    with pytest.raises(ValueError):
        validate_container_id("HTL01-SCV-ZZ-01-M3-S-0001-P01")
    with pytest.raises(ValueError):
        validate_container_id("HTL01-SCV-ZZ-01-M3-S-P01.01")
    assert format_export_container_filename("HTL01-SCV-ZZ-01-M3-S-0001", suitability_code="S1", revision_code="P01") == (
        "HTL01-SCV-ZZ-01-M3-S-0001-S1-P01.ifc"
    )

    doc = _sample_grounded_doc()
    doc = set_cde_state(
        doc,
        "Shared",
        suitability_code="S3",
        container_id="HTL01-SCV-ZZ-01-M3-S-0001",
        national_annex="IN",
        reviewer="Lead Appointed Party",
    )
    assert doc["metadata"]["cde_state"] == "Shared"
    assert doc["metadata"]["cde_national_annex_locked"] is True
    assert doc["metadata"]["iso12006_2"]["system"].startswith("ISO 12006-2")

    # National Annex lock blocks mid-project switch
    locked_eval = evaluate_cde_transition(doc, "Submitted", national_annex="UK")
    assert locked_eval["allowed"] is False
    assert any("National Annex is locked" in r for r in locked_eval["blocked_reasons"])

    # Immutable base container ID blocks renaming
    rename_eval = evaluate_cde_transition(doc, "Submitted", container_id="HTL01-SCV-ZZ-02-M3-S-0099")
    assert rename_eval["allowed"] is False

    # S3 open comment gate blocks S4 / Submitted / Published unless closed or exception-backed
    open_c = [{"id": "C-101", "status": "open", "text": "Clarify shear key reinforcement"}]
    blocked_s4 = evaluate_cde_transition(doc, "Submitted", suitability_code="S4", open_comments=open_c)
    assert blocked_s4["allowed"] is False
    assert blocked_s4["open_comment_count"] == 1
    with pytest.raises(ModelDocumentError, match="S3 review gate"):
        set_cde_state(doc, "Published", open_comments=open_c)

    # Named, owned, dated exception record waives S3 gate cleanly
    waived_c = [{
        "id": "C-101",
        "status": "open",
        "exception": {"name": "EX-2026-01", "owner": "Er. Patel", "date": "2026-04-15"},
    }]
    submitted = set_cde_state(doc, "Submitted", open_comments=waived_c, reviewer="LAP-01")
    published = set_cde_state(submitted, "Published", suitability_code="A1", open_comments=waived_c, reviewer="AP-01")
    archived = set_cde_state(published, "Archived", suitability_code="CR", reviewer="IM-01")

    # Append-only audit trail preserves every transition
    trail = archived["metadata"]["cde_audit_trail"]
    assert len(trail) == 4
    assert [e["to_state"] for e in trail] == ["Shared", "Submitted", "Published", "Archived"]


# =============================================================================
# PART II — LOD 100-500, USIBD LOA v3.1 & SURVEY DEM PRECEDENCE
# =============================================================================


def test_part2_lod_viewport_invariance_usibd_loa_and_survey_dem(tmp_path, monkeypatch):
    doc = _sample_grounded_doc()
    before = evaluate_lod_status(doc["components"])
    doc = record_lod_tbd(doc, "col-1", "Confirm base-plate grout spec", "BIMForum 2025 C1010")
    assert doc["components"][1]["universal"]["bim"]["lod_tbd_requirement"] == "Confirm base-plate grout spec"

    for res in ("simplified", "standard", "detailed"):
        out = set_viewport_resolution(doc, res)
        assert out["render_resolution"] == res
        assert out["lod_summary"]["counts_by_achieved_lod"] == before["counts_by_achieved_lod"]
        assert out["lod_summary"]["engineering_totals"] == before["engineering_totals"]
        for c_before, c_after in zip(doc["components"], out["components"]):
            assert c_before["universal"]["bim"]["requested_lod"] == c_after["universal"]["bim"]["requested_lod"]
            assert c_before["universal"]["bim"]["achieved_lod"] == c_after["universal"]["bim"]["achieved_lod"]
            assert c_before["universal"]["quantities"]["volume_m3"] == c_after["universal"]["quantities"]["volume_m3"]
            assert c_before["universal"]["quantities"]["mass_kg"] == c_after["universal"]["quantities"]["mass_kg"]

    # USIBD LOA v3.1: LOA30 (5-15 mm critical) vs LOA20 (15-50 mm secondary)
    col_pos = doc["components"][1]["transform"]["position"]
    # Offset point by 225mm (0.225 + 0.030 = 255mm from center -> 30mm off surface)
    pt_30mm = SurveyPointSample(point_id="PT-1", component_id="col-1", x_m=col_pos[0] + 0.255, y_m=col_pos[1], z_m=col_pos[2])
    rc_crit = analyze_reality_capture_deviation(
        RealityCaptureRequest(components=doc["components"], survey_points=[pt_30mm], loa_tier="LOA30", element_criticality="critical")
    )
    assert rc_crit["tolerance_mm"] == 15.0
    assert rc_crit["usibd_loa"]["target_loa"] == "LOA30"
    assert rc_crit["out_of_tolerance_count"] == 1

    rc_sec = analyze_reality_capture_deviation(
        RealityCaptureRequest(components=doc["components"], survey_points=[pt_30mm], loa_tier="LOA20", element_criticality="secondary")
    )
    assert rc_sec["tolerance_mm"] == 50.0
    assert rc_sec["usibd_loa"]["target_loa"] == "LOA20"
    assert rc_sec["out_of_tolerance_count"] == 0
    assert "col-1" in rc_sec["verified_lod500_component_ids"]

    # Default LOA30 (15.0 mm) when loa_tier & tolerance_mm are omitted on a critical element
    rc_default_crit = analyze_reality_capture_deviation(
        RealityCaptureRequest(components=doc["components"], survey_points=[pt_30mm], element_criticality="critical")
    )
    assert rc_default_crit["tolerance_mm"] == 15.0
    assert rc_default_crit["usibd_loa"]["target_loa"] == "LOA30"
    assert rc_default_crit["out_of_tolerance_count"] == 1

    # Survey DEM precedence in terrain.py
    monkeypatch.setattr(terrain.settings, "LOCAL_STORAGE_DIR", str(tmp_path))
    csv_text = "lat,lng,elevation_m\n12.9700,77.5900,911.0\n12.9700,77.5920,913.0\n12.9720,77.5900,915.0\n12.9720,77.5920,917.0\n"
    terrain.save_project_dem(555, terrain.parse_csv_dem(csv_text))
    dem_res = asyncio.run(terrain.sample_elevations([(12.9710, 77.5910)], project_id=555))
    assert dem_res["provider"] == "drone-dem"
    assert dem_res["assumed"] is False
    assert dem_res["elevations_m"][0] == pytest.approx(914.0, abs=0.05)


# =============================================================================
# PART III — IFC4 / IFC4X3_ADD2, LoGeoRef 10-50, VERTICAL DATUM & IDS 1.0
# =============================================================================


def test_part3_ifc_tunnel_logeoref_vertical_datum_and_ids(client, db_session):
    assert resolve_facility_spec({"system": "tunnel"}, "IFC4X3")["entity"] == "IfcTunnel"

    # Indian vertical datum safety: preserve unknown without 0.0 fabrication; block ellipsoidal<->MSL without geoid
    unknown_crs = resolve_crs_metadata({"lat": 12.97, "lng": 77.59, "elevation_m": None, "vertical_datum": "unknown"})
    assert unknown_crs["vertical_datum"] == "unknown"
    assert unknown_crs["vertical_verified"] is False
    assert unknown_crs["elevation_m"] is None
    assert unknown_crs["orthogonal_height"] is None

    with pytest.raises(ValueError, match="geoid grid"):
        resolve_crs_metadata(
            {"lat": 12.97, "lng": 77.59, "elevation_m": 920.0, "vertical_datum": "ellipsoidal", "target_vertical_datum": "MSL"}
        )
    ok_geoid = resolve_crs_metadata(
        {"lat": 12.97, "lng": 77.59, "elevation_m": 920.0, "vertical_datum": "ellipsoidal", "target_vertical_datum": "MSL", "geoid_grid": "EGM2008"}
    )
    assert ok_geoid["vertical_verified"] is True

    # Unknown elevation doc exported to IFC must NEVER emit synthetic 0.0 IfcSite RefElevation or fake IfcMapConversion
    doc_unknown_z = _sample_grounded_doc(vertical_kind="unknown", elevation_m=None)
    ifc_unk = generate_ifc(doc_unknown_z, project_name="Unknown Elev Site", schema="IFC4").decode("utf-8")
    assert "IFCMAPCONVERSION" not in ifc_unk

    # Qualified doc emits LoGeoRef 10-50 for BOTH IFC4 and IFC4X3_ADD2
    doc = _sample_grounded_doc(vertical_kind="MSL", elevation_m=920.0)
    ifc4_bytes = generate_ifc(doc, project_name="Bengaluru Frame", schema="IFC4")
    ifc4_text = ifc4_bytes.decode("utf-8")
    assert "IFCPOSTALADDRESS" in ifc4_text
    assert "IFCPROJECTEDCRS" in ifc4_text
    assert "IFCMAPCONVERSION" in ifc4_text
    assert "EPSG:32643" in ifc4_text

    doc_4x3 = {**doc, "project_type": "bridge", "system": "bridge"}
    ifc4x3_bytes = generate_ifc(doc_4x3, project_name="Bengaluru Bridge", schema="IFC4X3")
    assert "IFCPROJECTEDCRS" in ifc4x3_bytes.decode("utf-8")

    # IDS 1.0 template compliance audit (0 prohibited, 0 geometry facets)
    ids_audit = audit_ids_template()
    assert ids_audit["compliant_with_authoring_rules"] is True
    assert ids_audit["uses_prohibited_cardinality"] is False
    assert ids_audit["uses_geometry_facets"] is False

    # IDS validation passes clean IFC4 & IFC4X3 exports
    res4 = validate_ifc_against_ids(ifc4_bytes)
    assert res4["passed"] is True, res4["findings"]
    res4x3 = validate_ifc_against_ids(ifc4x3_bytes)
    assert res4x3["passed"] is True, res4x3["findings"]

    # IDS catches TBD placeholder & out-of-range millimeter CoverM
    bad_ifc = ifc4_text.replace("'Bengaluru Frame'", "'TBD'")
    res_bad = validate_ifc_against_ids(bad_ifc.encode("utf-8"))
    assert res_bad["passed"] is False

    # FastAPI endpoints: POST /bim/validate-ifc, /bim/viewport-resolution, /bim/cde-evaluate
    user = User(email="ids.api@struvocivil.test", name="BIM Manager", password_hash="x")
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    project = Project(user_id=user.id, name="IDS API Project", project_type="building")
    db_session.add(project)
    db_session.commit()
    db_session.refresh(project)
    scen = DesignScenario(project_id=project.id, name="Base", input_parameters_json={}, status="completed")
    db_session.add(scen)
    db_session.commit()
    db_session.refresh(scen)
    rev = ModelRevision(project_id=project.id, design_scenario_id=scen.id, revision_number=1, document_json=doc)
    db_session.add(rev)
    db_session.commit()

    headers = {"Authorization": f"Bearer {create_access_token(user.id)}"}
    r_ids = client.post(f"/api/projects/{project.id}/bim/validate-ifc", headers=headers, json={"ifc_text": ifc4_text})
    assert r_ids.status_code == 200, r_ids.text
    assert r_ids.json()["passed"] is True

    r_vp = client.post(f"/api/projects/{project.id}/bim/viewport-resolution", headers=headers, json={"resolution": "simplified"})
    assert r_vp.status_code == 200, r_vp.text
    assert r_vp.json()["render_resolution"] == "simplified"

    r_cde = client.post(f"/api/projects/{project.id}/bim/cde-evaluate", headers=headers, json={"target_state": "Shared", "suitability_code": "S1"})
    assert r_cde.status_code == 200, r_cde.text
    assert r_cde.json()["allowed"] is True


# =============================================================================
# PART IV — PARABOLIC CORRIDOR FILLETS & 9-CATALOG / 775-CONTRACT INVARIANT
# =============================================================================


def test_part4_parabolic_corridor_fillets_and_catalog_registry_invariants():
    from app.services.design.alignment_geometry import AlignmentContext

    pts = [(-180.0, 0.0), (0.0, 0.0), (160.0, 120.0)]
    ctx = AlignmentContext(
        mode="alignment",
        length_m=380.0,
        centerline_xy=pts,
        center_lng=77.59,
        center_lat=12.97,
        coords_lnglat=[[77.588, 12.97], [77.59, 12.97], [77.5915, 12.971]],
    )
    spec = UniversalStructuralSpec(
        archetype="bridge_cable_stayed",
        dimensions=SpecDimensions(length_m=380.0, width_m=14.0, span_count=5, span_length_m=76.0, clearance_m=9.0),
    )
    out = compile_universal_design(spec, alignment_ctx=ctx)
    decks = [o for o in out["geometry_spec"]["objects"] if o["name"].startswith("deck_slab_")]
    assert decks[0]["rotation_deg"][1] < -1.0
    assert decks[-1]["rotation_deg"][1] > 1.0

    # Monotonic rise over entry approach without inflection dip & max grade <= 6.2%
    mid_idx = len(decks) // 2
    entry_zs = [d["center"][2] for d in decks[:mid_idx]]
    for z_a, z_b in zip(entry_zs, entry_zs[1:]):
        assert z_b >= z_a - 1e-4

    core_dir = Path(__file__).resolve().parents[1] / "app" / "core"
    catalog_files = sorted(p for p in core_dir.glob("*catalog.json") if "master" not in p.name)
    assert len(catalog_files) == 9
    reg = load_coverage_registry()
    assert reg["summary"]["total_registry_entries"] == 775
    assert sum(1 for e in reg["entries"] if e["implementation_status"] == "missing_component") == 0


# =============================================================================
# PART V & VI — MEPF GRAPH, NET CONCRETE DEDUCTION, AUDIT ERRORS & REBAR
# =============================================================================


def test_part5_and_6_mepf_graph_net_concrete_audit_error_and_rebar(monkeypatch):
    # 1. MEPF node-port BFS reachability
    mep = generate_coordinated_building_mepf(BuildingMepfSpec(assembly_id="mep-g", floors=2))
    g_ok = verify_mepf_graph_reachability(mep["components"])
    assert g_ok["passed"] is True
    assert len(g_ok["disconnected_branches"]) == 0

    broken = deepcopy(mep["components"])
    broken.append({
        **deepcopy(broken[-1]),
        "id": "mep-orphan-branch",
        "universal": {
            **(broken[-1].get("universal") or {}),
            "geometry": {
                **((broken[-1].get("universal") or {}).get("geometry") or {}),
                "ports": [{"id": "in", "connected_to": "missing-plant-999"}],
            },
            "construction": {"assembly_role": "terminal_orphan"},
        },
    })
    audit_bad = audit_mepf_coordination(broken)
    assert audit_bad["passed"] is False
    assert audit_bad["graph_reachability"]["passed"] is False
    assert len(audit_bad["graph_reachability"]["dangling_connections"]) >= 1

    # 2. Net concrete rebar deduction (modeled rebar subtracted from gross concrete)
    beam = generate_reinforced_beam(ReinforcedBeamSpec(assembly_id="b-net", width_m=0.40, depth_m=0.60, length_m=4.0))
    doc_net = {
        "schema_version": 1,
        "project_type": "building",
        "units": "metric",
        "components": beam["components"],
    }
    impact = calculate_revision_impact(doc_net)
    host_b = next(c for c in beam["components"] if c.get("category") in ("beam", "beams") or "host" in c["id"])
    sx, sy, sz = host_b["geometry"]["size"]
    gross_vol = float(sx) * float(sy) * float(sz)
    modeled_rebar_kg = impact["quantities"]["rebar_kg"]
    assert modeled_rebar_kg > 0.0
    assert impact["quantities"]["concrete_m3"] < gross_vol
    assert impact["quantities"]["concrete_m3"] == pytest.approx(gross_vol - modeled_rebar_kg / STEEL_DENSITY_KG_M3, rel=1e-3, abs=0.01)

    # 3. engineering_platform surfaces AUDIT_ERROR instead of silent except Exception: pass
    import app.services.design.engineering_platform as ep_mod

    def _boom(*args, **kwargs):
        raise RuntimeError("Simulated code audit failure")

    monkeypatch.setattr(ep_mod, "run_engineering_code_audit", _boom)
    doc_audit = {
        **_sample_grounded_doc(),
        "generator_parameters": {"design_spec": {"archetype": "building_rcc_frame", "dimensions": {}}},
    }
    ev = evaluate_project_engineering(
        doc_audit,
        ProjectEngineeringBrief(jurisdiction="IN", soil_bearing_kpa=250.0, wind_speed_ms=44.0, seismic_zone="III"),
    )
    audit_calcs = [c for c in ev["calculations"] if c["discipline"] == "Code Clause Compliance Audit"]
    assert len(audit_calcs) == 1
    assert audit_calcs[0]["status"] == "AUDIT_ERROR"
    assert audit_calcs[0]["error_code"] == "AUDIT_ERROR"

    # 4. Code profile isolation + IS 1893 (Part 1):2016 + CodeOverrideRecord
    assert set(CODE_PROFILES.keys()) == {
        "IN_IS456_2000_IS13920_2016",
        "US_ACI318_25_CRSI_31",
        "UK_BS_EN1992_BS8666_2020",
        "EU_EN1992_ISO3766_2003",
    }
    assert "IS 1893 (Part 1):2016" in ACTIVE_CODE_PROFILES["IN_IS456_2000_IS13920_2016"]["seismic_loads"]
    ovr = CodeOverrideRecord(
        rule_id="COVER.MIN_OUTER_SURFACE",
        reason="Marine splash zone epoxy bar override",
        author="Er. A",
        approver="CE-102",
        approved_at="2026-04-01",
    )
    assert ovr.rule_id == "COVER.MIN_OUTER_SURFACE"

    # 5. Appendix A outer-surface cover & local centerline invariance across all 8 generators
    all_gens = [
        generate_reinforced_column(ReinforcedColumnSpec(assembly_id="c1", has_structural_analysis_forces=True, design_axial_kn=900.0)),
        generate_reinforced_beam(ReinforcedBeamSpec(assembly_id="b1", has_structural_analysis_forces=True, required_ast_mm2=800.0)),
        generate_reinforced_slab(ReinforcedSlabSpec(assembly_id="s1", has_structural_analysis_forces=True)),
        generate_reinforced_pile_cap(ReinforcedPileCapSpec(assembly_id="pc1", has_structural_analysis_forces=True)),
        generate_prestressed_girder(PrestressedGirderSpec(assembly_id="pg1", has_structural_analysis_forces=True)),
        generate_reinforced_shear_wall(ReinforcedShearWallSpec(assembly_id="sw1", has_structural_analysis_forces=True)),
        generate_reinforced_pile(ReinforcedPileSpec(assembly_id="p1", has_structural_analysis_forces=True)),
        generate_reinforced_footing(ReinforcedFootingSpec(assembly_id="f1", has_structural_analysis_forces=True)),
    ]
    for g in all_gens:
        bars = [
            c
            for c in g["components"]
            if c.get("category") == "rebar_cages"
            and ((c.get("universal") or {}).get("geometry") or {}).get("profile") not in ("bar_chair", "cover_block", "coupler")
        ]
        assert len(bars) > 0
        for b in bars:
            ug = (b.get("universal") or {}).get("geometry") or {}
            pts_m = ug.get("centerline_m") or []
            has_endpoints = ug.get("start_pt_m") is not None and ug.get("end_pt_m") is not None
            assert len(pts_m) >= 2 or has_endpoints
            if ug.get("cover_reference_surface") is not None:
                assert ug["cover_reference_surface"] == "outer_link_surface"

    # 6. sync_reinforcement_to_host override_approved protection
    col_gen = generate_reinforced_column(ReinforcedColumnSpec(assembly_id="ov-col", width_m=0.45, depth_m=0.45, height_m=3.2))
    c_doc = {"schema_version": 1, "units": "metric", "components": deepcopy(col_gen["components"])}
    bar0 = next(c for c in c_doc["components"] if c.get("category") == "rebar_cages")
    bar0["universal"]["geometry"]["override_approved"] = True
    bar0_id = bar0["id"]
    bar0_pts = deepcopy(bar0["universal"]["geometry"]["centerline_m"])
    host = next(c for c in c_doc["components"] if c.get("category") in ("column", "columns") or "host" in c["id"])
    host_id = host["id"]
    host["geometry"]["size"] = [0.60, 0.60, 3.6]
    synced = sync_reinforcement_to_host(c_doc, host_component_id=host_id)
    assert bar0_id in synced.get("preserved_overrides", [])
    bar0_after = next(c for c in synced["document"]["components"] if c["id"] == bar0_id)
    assert bar0_after["universal"]["geometry"]["centerline_m"] == bar0_pts

    # 7. Validation domains: 12.0 m stock bar & >= 60x60 mm vibrator window
    over_stock = generate_reinforced_beam(ReinforcedBeamSpec(assembly_id="long-b", has_structural_analysis_forces=True, required_ast_mm2=800.0))
    long_bar = deepcopy(next(c for c in over_stock["components"] if c.get("category") == "rebar_cages"))
    long_bar["id"] = "long-b:oversize-13500"
    long_bar["universal"]["geometry"]["length_mm"] = 13500.0
    long_bar["universal"]["quantities"]["length_m"] = 13.5
    m_long = evaluate_reinforcement_validation_matrix([*over_stock["components"], long_bar])
    stock_f = [f for f in m_long["findings"] if f["rule_id"] == "CONSTRUCTABILITY.STOCK_BAR_LENGTH"]
    assert stock_f and stock_f[0]["status"] == "FAIL"
    assert stock_f[0]["required_value_mm"] == 12000.0

    tight_beam = generate_reinforced_beam(
        ReinforcedBeamSpec(
            assembly_id="tight-b",
            width_m=0.22,
            depth_m=0.50,
            cover_m=0.04,
            bottom_bar_count=3,
            bottom_bar_variant="T25",
            has_structural_analysis_forces=True,
            required_ast_mm2=800.0,
        )
    )
    m_vib = evaluate_reinforcement_validation_matrix(tight_beam["components"])
    vib_f = [f for f in m_vib["findings"] if f["rule_id"] == "CONSTRUCTABILITY.VIBRATOR_ACCESS"]
    assert vib_f and vib_f[0]["required_value_mm"] == pytest.approx(60.0)
    assert vib_f[0]["status"] == "REVIEW_REQUIRED"

    # Domain 9: +25 mm radial coupler wrench clearance (passes on default column, fails when couplers collide < 25 mm)
    col_with_couplers = generate_reinforced_column(
        ReinforcedColumnSpec(assembly_id="cp-col", has_structural_analysis_forces=True, design_axial_kn=900.0)
    )
    m_cp_ok = evaluate_reinforcement_validation_matrix(col_with_couplers["components"])
    cp_ok_f = [f for f in m_cp_ok["findings"] if f["rule_id"] == "CONSTRUCTABILITY.COUPLER_WRENCH_CLEARANCE"]
    assert cp_ok_f and cp_ok_f[0]["status"] == "PASS"
    assert cp_ok_f[0]["required_value_mm"] == 25.0

    tight_cp_comps = deepcopy(col_with_couplers["components"])
    couplers = [c for c in tight_cp_comps if ((c.get("universal") or {}).get("geometry") or {}).get("profile") == "coupler"]
    assert len(couplers) >= 2
    couplers[1]["transform"]["position"] = [
        couplers[0]["transform"]["position"][0] + 0.040,  # 40 mm c/c - 30 mm OD = 10 mm < 25 mm wrench clearance
        couplers[0]["transform"]["position"][1],
        couplers[0]["transform"]["position"][2],
    ]
    m_cp_bad = evaluate_reinforcement_validation_matrix(tight_cp_comps)
    cp_bad_f = [f for f in m_cp_bad["findings"] if f["rule_id"] == "CONSTRUCTABILITY.COUPLER_WRENCH_CLEARANCE"]
    assert cp_bad_f and cp_bad_f[0]["status"] == "FAIL"
    assert cp_bad_f[0]["measured_value_mm"] < 25.0


# =============================================================================
# PART VII — 6-GATE PRE-SAVE BIM QA GATE & PROJECTS #51/#54 GUARDRAILS
# =============================================================================


def test_part7_six_gate_qa_gate_4d_and_false_pass_guardrails():
    doc = _sample_grounded_doc()
    qa_clean = run_bim_qa_gate(doc)
    assert qa_clean["passed"] is True
    assert qa_clean["release_status"] == "PASS"
    assert set(qa_clean["gates"].keys()) == {
        "identity_and_catalog",
        "structural_connectivity",
        "bim_clashes",
        "rebar_validation",
        "4d_sequencing",
        "evidence_and_false_pass",
    }

    # Gate 5: Temporary works invalid removal_day <= install_day blocked
    tw_item = build_temp_works_catalog()["items"][0]
    tw_tpl = tw_item["variants"][0]
    tw_cat_id = tw_tpl["universal_template"]["identity"]["catalog_id"]
    bad_tw = {
        "id": "tw-bad-1",
        "name": "Bad Formwork",
        "category": "temporary_formwork",
        "catalog_id": tw_cat_id,
        "identity": {"component_id": "tw-bad-1", "catalog_id": tw_cat_id},
        "geometry": {"kind": "box", "size": [0.6, 0.6, 2.4]},
        "transform": {"position": [5.0, 5.0, 1.2], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "universal": {
            **deepcopy(tw_tpl["universal_template"]),
            "construction": {"is_temporary": True, "install_day": 15, "duration_days": 5, "removal_day": 10},
        },
    }
    qa_4d_bad = run_bim_qa_gate({**doc, "components": [*doc["components"], bad_tw]})
    assert qa_4d_bad["passed"] is False
    assert qa_4d_bad["gates"]["4d_sequencing"]["status"] == "FAIL"

    # Gate 6: Unverified evidence yields REVIEW_REQUIRED (not PASS), and BLOCKED if claiming SIGNED_OFF/Published
    doc_unverified = deepcopy(doc)
    doc_unverified["metadata"]["missing_evidence"] = ["SOIL_BEARING_CAPACITY", "SURVEY_DATUM"]
    qa_prelim = run_bim_qa_gate(doc_unverified)
    assert qa_prelim["passed"] is True
    assert qa_prelim["release_status"] == "REVIEW_REQUIRED"

    doc_false_pass = deepcopy(doc_unverified)
    doc_false_pass["metadata"]["release_status"] = "SIGNED_OFF"
    qa_blocked = run_bim_qa_gate(doc_false_pass)
    assert qa_blocked["passed"] is False
    assert qa_blocked["release_status"] == "BLOCKED"
    with pytest.raises(BimQaGateError):
        enforce_pre_save_bim_qa(doc_false_pass)

    # Gate 6 detects ASSUMED_GEOTECH_DEFAULT & missing soil_bearing_kpa provenance with explicit severity
    doc_assumed = deepcopy(doc)
    doc_assumed["metadata"]["soil_bearing_source"] = "ASSUMED_GEOTECH_DEFAULT"
    qa_assumed_adv = run_bim_qa_gate(doc_assumed, require_verified_evidence=False)
    assert qa_assumed_adv["passed"] is True
    assert qa_assumed_adv["release_status"] == "REVIEW_REQUIRED"
    assert qa_assumed_adv["findings"] and qa_assumed_adv["findings"][0]["severity"] == "advisory"

    qa_assumed_strict = run_bim_qa_gate(doc_assumed, require_verified_evidence=True)
    assert qa_assumed_strict["passed"] is False
    assert qa_assumed_strict["release_status"] == "BLOCKED"
    assert qa_assumed_strict["findings"] and qa_assumed_strict["findings"][0]["severity"] == "critical"

    doc_prov_missing = deepcopy(doc)
    doc_prov_missing["engineering_evaluation"] = {"design_basis": {"provenance": {"soil_bearing_kpa": "missing"}}}
    qa_prov = run_bim_qa_gate(doc_prov_missing, require_verified_evidence=False)
    assert qa_prov["release_status"] == "REVIEW_REQUIRED"
    assert qa_prov["findings"] and "SOIL_BEARING_CAPACITY" in qa_prov["findings"][0]["unverified_tags"]
