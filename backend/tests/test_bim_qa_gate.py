"""Comprehensive Pre-Save BIM QA Gate & Physical Validation tests.

Covers:
1. Strict catalog identity (`identity: null`, `catalog_id: null`, missing `identity`,
   placeholder or unregistered `catalog_id`, mismatched `catalog_id`).
2. Structural load-path connectivity (`FLOATING_DISCONNECTED_MEMBER`).
3. Multi-discipline BIM clashes (`STR x MEP` hard collision blocking save).
4. Rebar detailing validation (cover violation blocking save).
5. HTTP 422 save-hook enforcement on `POST /api/projects/{project_id}/scenarios/{scenario_id}/model-revisions`.
6. Exhaustive zero-violation verification across ALL 456 non-alias Master structures
   across all 17 civil engineering categories, all 15 Compiler archetypes, and Expander `all_7_combined`.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

import pytest

from app.core.security import create_access_token
from app.db.models import DesignScenario, Project, User
from app.domain.universal_blueprint import (
    ParametricAssemblySpec,
    UniversalStructureBlueprint,
)
from app.services.design.bim_qa_gate import (
    BimQaGateError,
    enforce_pre_save_bim_qa,
    evaluate_pre_save_bim_qa,
)
from app.services.design.catalog_identity import ensure_component_identity
from app.services.design.parametric_blueprint_expander import expand_parametric_blueprint
from app.services.design.rebar_member_integration import build_code_profiled_member_cage
from app.services.design.structure_assembly_catalog import (
    build_master_structure_catalog,
    generate_master_structure,
)
from app.services.design.universal_blueprint_compiler import compile_universal_blueprint
from app.services.design.universal_compiler import compile_universal_design
from app.services.design.universal_spec import UniversalStructuralSpec


def _valid_grounded_column(comp_id: str = "col-1") -> dict[str, Any]:
    return {
        "id": comp_id,
        "name": "RCC Column C1",
        "category": "columns",
        "catalog_id": "str_rcc_column",
        "identity": {"component_id": comp_id, "catalog_id": "str_rcc_column"},
        "visible": True,
        "locked": False,
        "geometry": {"kind": "box", "size": [0.45, 0.45, 3.2]},
        "transform": {"position": [0.0, 0.0, 1.6], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"name": "M30 Concrete", "color": "#94a3b8", "roughness": 0.75, "metalness": 0.05},
    }


def _valid_footing(comp_id: str = "ftg-1") -> dict[str, Any]:
    return {
        "id": comp_id,
        "name": "Pad Footing F1",
        "category": "footings",
        "catalog_id": "geo.shallow.pad_footing",
        "identity": {"component_id": comp_id, "catalog_id": "geo.shallow.pad_footing"},
        "visible": True,
        "locked": False,
        "geometry": {"kind": "box", "size": [1.8, 1.8, 0.5]},
        "transform": {"position": [0.0, 0.0, -0.25], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"name": "M25 Footing Concrete", "color": "#64748b", "roughness": 0.85, "metalness": 0.02},
    }


def test_qa_gate_rejects_null_missing_and_unregistered_catalog_identity():
    base_col = _valid_grounded_column()

    # 1. Explicit identity: null
    c_null_id = deepcopy(base_col)
    c_null_id["identity"] = None
    with pytest.raises(BimQaGateError) as exc1:
        enforce_pre_save_bim_qa({"components": [_valid_footing(), c_null_id]}, strict_catalog_identity=True)
    assert any(v["code"] == "IDENTITY_NULL" for v in exc1.value.report["violations"])

    # 2. Explicit catalog_id: null
    c_null_cat = deepcopy(base_col)
    c_null_cat["catalog_id"] = None
    with pytest.raises(BimQaGateError) as exc2:
        enforce_pre_save_bim_qa({"components": [_valid_footing(), c_null_cat]}, strict_catalog_identity=True)
    assert any(v["code"] == "CATALOG_ID_NULL" for v in exc2.value.report["violations"])

    # 3. Missing identity completely
    c_missing_ident = deepcopy(base_col)
    del c_missing_ident["identity"]
    with pytest.raises(BimQaGateError) as exc3:
        enforce_pre_save_bim_qa({"components": [_valid_footing(), c_missing_ident]}, strict_catalog_identity=True)
    assert any(v["code"] == "MISSING_IDENTITY" for v in exc3.value.report["violations"])

    # 4. Placeholder or unregistered catalog_id
    c_placeholder = deepcopy(base_col)
    c_placeholder["catalog_id"] = "placeholder.box_01"
    c_placeholder["identity"]["catalog_id"] = "placeholder.box_01"
    report_placeholder = evaluate_pre_save_bim_qa({"components": [_valid_footing(), c_placeholder]}, strict_catalog_identity=True)
    assert not report_placeholder["passed"]
    assert any(v["code"] == "PLACEHOLDER_CATALOG_ID" for v in report_placeholder["violations"])

    c_unreg = deepcopy(base_col)
    c_unreg["catalog_id"] = "nonexistent.fake.part"
    c_unreg["identity"]["catalog_id"] = "nonexistent.fake.part"
    report_unreg = evaluate_pre_save_bim_qa({"components": [_valid_footing(), c_unreg]}, strict_catalog_identity=True)
    assert not report_unreg["passed"]
    assert any(v["code"] == "UNREGISTERED_CATALOG_ID" for v in report_unreg["violations"])


def test_qa_gate_rejects_floating_disconnected_member():
    footing = _valid_footing()
    col = _valid_grounded_column()
    floating_beam = {
        "id": "beam-float",
        "name": "Disconnected Floating Beam",
        "category": "beams",
        "catalog_id": "str_rcc_beam",
        "identity": {"component_id": "beam-float", "catalog_id": "str_rcc_beam"},
        "visible": True,
        "locked": False,
        "geometry": {"kind": "box", "size": [4.0, 0.3, 0.5]},
        # Placed 8 m away and 6 m up with no supporting column or parent link
        "transform": {"position": [12.0, 12.0, 6.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"name": "M30 Concrete", "color": "#94a3b8", "roughness": 0.75, "metalness": 0.05},
    }
    report = evaluate_pre_save_bim_qa({"components": [footing, col, floating_beam]}, strict_catalog_identity=True)
    assert not report["passed"]
    assert report["counts"]["structural_connectivity"] >= 1
    assert any(v["code"] == "FLOATING_DISCONNECTED_MEMBER" and v["component_id"] == "beam-float" for v in report["violations"])


def test_qa_gate_rejects_hard_str_mep_clash():
    footing = _valid_footing()
    col = _valid_grounded_column()
    clashing_pipe = {
        "id": "mep-pipe-clash",
        "name": "Chilled Water Main Clash",
        "category": "pipes",
        "discipline": "MEP",
        "catalog_id": "mep.hvac.duct_chiller",
        "identity": {"component_id": "mep-pipe-clash", "catalog_id": "mep.hvac.duct_chiller"},
        "visible": True,
        "locked": False,
        "geometry": {"kind": "cylinder", "start": [-2.0, 0.0, 1.6], "end": [2.0, 0.0, 1.6], "radius_m": 0.15},
        "transform": {"position": [0.0, 0.0, 0.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"name": "Steel Pipe", "color": "#0284c7", "roughness": 0.4, "metalness": 0.7},
    }
    report = evaluate_pre_save_bim_qa({"components": [footing, col, clashing_pipe]}, strict_catalog_identity=True)
    assert not report["passed"]
    assert report["counts"]["bim_clashes"] >= 1
    assert any(v["gate"] == "bim_clashes" for v in report["violations"])


def test_qa_gate_rejects_rebar_cover_violation():
    footing = _valid_footing()
    col = _valid_grounded_column()
    cage = build_code_profiled_member_cage(
        "RCC Column C1 Rebar Cage",
        center=(0.0, 0.0, 1.6),
        size=(0.45, 0.45, 3.2),
        parent_id="col-1",
        cover_m=0.015,
        member_type="column",
        jurisdiction="IN",
        design_forces={"N_u_kn": 650.0, "V_u_kn": 85.0, "M_ux_knm": 60.0},
    )
    bad_cover_comp = {
        "id": "col-1-rebar",
        "name": cage["name"],
        "category": cage["layer"],
        "visible": True,
        "locked": False,
        "geometry": {"kind": "box", "size": list(cage["size"])},
        "transform": {"position": list(cage["center"]), "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"name": "Fe500D Steel", "color": "#ea580c", "roughness": 0.4, "metalness": 0.8},
        "metadata": cage["metadata"],
    }
    bad_cover_comp["metadata"]["cover_m"] = 0.012
    bad_cover_comp["metadata"]["reinforcement_model"]["cover_by_face"]["top_mm"] = 12.0
    bad_cover_comp = ensure_component_identity(bad_cover_comp, in_place=True)

    report = evaluate_pre_save_bim_qa({"components": [footing, col, bad_cover_comp]}, strict_catalog_identity=True)
    assert not report["passed"]
    assert report["counts"]["rebar_validation"] >= 1
    assert any(v["gate"] == "rebar_validation" for v in report["violations"])


def test_model_revisions_post_blocks_identity_null_with_http_422(client, db_session):
    user = User(email="qa.gate@struvocivil.test", name="QA Engineer", password_hash="x")
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    project = Project(user_id=user.id, name="QA Gate Save Test", project_type="building")
    db_session.add(project)
    db_session.commit()
    db_session.refresh(project)

    scenario = DesignScenario(project_id=project.id, name="Baseline", input_parameters_json={}, status="completed")
    db_session.add(scenario)
    db_session.commit()
    db_session.refresh(scenario)

    headers = {"Authorization": f"Bearer {create_access_token(user.id)}"}
    bad_doc = {
        "schema_version": 1,
        "project_id": project.id,
        "scenario_id": scenario.id,
        "project_type": "building",
        "units": "metric",
        "components": [
            _valid_footing(),
            {
                "id": "bad-null-ident",
                "name": "Bad Anonymous Box",
                "category": "beams",
                "catalog_id": None,
                "identity": None,
                "visible": True,
                "locked": False,
                "geometry": {"kind": "box", "size": [3.0, 0.3, 0.45]},
                "transform": {"position": [0.0, 0.0, 0.2], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
                "material": {"name": "Concrete", "color": "#94a3b8", "roughness": 0.8, "metalness": 0.0},
            },
        ],
    }

    res = client.post(
        f"/api/projects/{project.id}/scenarios/{scenario.id}/model-revisions",
        headers=headers,
        json={"base_revision_id": None, "document": bad_doc, "source": "ai_generate", "prompt": "qa check"},
    )
    assert res.status_code == 422, res.text
    detail = res.json()["detail"]
    assert "BIM QA" in detail["message"] or "Pre-Save" in detail["message"]
    assert detail["counts"]["identity_and_catalog"] >= 1


def test_all_456_master_structures_pass_bim_qa_gate():
    catalog = build_master_structure_catalog()
    items = [it for it in catalog["items"] if it.get("implementation_status") != "duplicated_alias"]
    assert len(items) == 456

    failures: list[str] = []
    for item in items:
        sid = item["registry_id"]
        res = generate_master_structure(sid)
        qa = evaluate_pre_save_bim_qa(
            {"components": res.get("components", []), "metadata": res.get("metadata", {})},
            strict_catalog_identity=True,
        )
        if not qa["passed"]:
            failures.append(f"{sid}: {qa['summary']}")

    assert not failures, f"{len(failures)} Master structures failed Pre-Save BIM QA Gate:\n" + "\n".join(failures[:15])


def test_all_15_compiler_archetypes_and_expander_pass_bim_qa_gate():
    archetypes = [
        ("bridge_i_girder", "bridge"),
        ("bridge_box_girder", "bridge"),
        ("bridge_truss", "bridge"),
        ("bridge_cable_stayed", "bridge"),
        ("bridge_arch", "bridge"),
        ("flyover_viaduct", "bridge"),
        ("building_rcc_frame", "building"),
        ("building_steel_frame", "building"),
        ("industrial_truss_shed", "industrial"),
        ("box_culvert", "hydraulic"),
        ("retaining_wall", "geotech"),
        ("water_tank", "water"),
        ("road_corridor", "road"),
        ("pipeline_corridor", "pipeline"),
        ("custom_parametric", "building"),
    ]
    for aid, ptype in archetypes:
        spec = UniversalStructuralSpec.model_validate({"archetype": aid, "project_type": ptype, "title": f"QA {aid}"})
        compiled = compile_universal_design(spec)
        qa = evaluate_pre_save_bim_qa(
            {"components": compiled["geometry_spec"]["objects"], "metadata": compiled["geometry_spec"]},
            strict_catalog_identity=True,
        )
        assert qa["passed"], f"Compiler archetype '{aid}' failed BIM QA Gate: {qa['summary']}"

    bp = UniversalStructureBlueprint(
        title="All 7 Parametric Assemblies",
        concept_summary="Integrated biomimetic pavilion with arch shell, battered piers, mezzanine, atrium ring, skylights, and tail.",
        parametric_assemblies=[
            ParametricAssemblySpec(id="shell", kind="ribbed_arch_shell", length_m=14.0, width_m=8.0, height_m=6.8, springing_z_m=0.8),
            ParametricAssemblySpec(id="pier", kind="battered_pier_foundation", length_m=14.0, width_m=8.0, foundation_kind="pile_cap"),
            ParametricAssemblySpec(id="mezz", kind="mezzanine_deck", elevation_z_m=3.2, length_m=6.5, width_m=4.8),
            ParametricAssemblySpec(id="atrium", kind="portal_atrium_ring", station_x_m=-8.2, radius_m=2.8),
            ParametricAssemblySpec(id="ear", kind="space_frame_skylight", mirrored_pair=True, offset_y_m=1.8),
            ParametricAssemblySpec(id="tail", kind="cantilever_tail_spine", root_x_m=6.5, root_z_m=4.5, tip_z_m=3.6),
        ],
    )
    comp = compile_universal_blueprint(expand_parametric_blueprint(bp))
    qa_bp = evaluate_pre_save_bim_qa(comp, strict_catalog_identity=True)
    assert qa_bp["passed"], f"Expander all_7_combined failed BIM QA Gate: {qa_bp['summary']}"


def test_model_revisions_post_allows_supervised_primitive_on_legacy_base_while_blocking_uncataloged_edit(client, db_session):
    from app.api.routes.site_assistant import Context
    from app.db.models import ModelRevision
    from app.services.assistant.workspace_tools import execute

    user = User(email="desktop.primitive@struvocivil.test", name="Desktop User", password_hash="x")
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    project = Project(user_id=user.id, name="Desktop Supervised Primitive", project_type="unclassified")
    db_session.add(project)
    db_session.commit()
    db_session.refresh(project)

    scenario = DesignScenario(project_id=project.id, name="Agent fixture", input_parameters_json={}, status="completed")
    db_session.add(scenario)
    db_session.commit()
    db_session.refresh(scenario)

    legacy_comp = {
        "id": "local-only-component",
        "name": "Local-only column",
        "category": "column",
        "parent_id": None,
        "visible": True,
        "locked": False,
        "geometry": {"kind": "box", "size": [0.4, 0.4, 3]},
        "transform": {"position": [0, 0, 1.5], "rotation_deg": [0, 0, 0], "scale": [1, 1, 1]},
        "material": {"name": "Appearance", "color": "#60A5FA"},
    }
    base_doc = {
        "schema_version": 1,
        "project_id": project.id,
        "scenario_id": scenario.id,
        "project_type": "unclassified",
        "units": "metric",
        "origin": {"lng": 77, "lat": 12, "elevation_m": 0, "heading_deg": 0},
        "generator_parameters": {},
        "metadata": {"frame": "local_enu_meters"},
        "components": [legacy_comp],
    }
    rev1 = ModelRevision(
        project_id=project.id,
        design_scenario_id=scenario.id,
        revision_number=1,
        document_json=base_doc,
        source="manual_edit",
        user_id=user.id,
    )
    db_session.add(rev1)
    db_session.commit()
    db_session.refresh(rev1)

    proposal = execute(
        "prepare_primitive_preview",
        {
            "project_id": project.id,
            "revision_id": rev1.id,
            "primitive": "column",
            "name": "Preview column",
            "units": "m",
            "dimensions": [0.4, 0.5, 3.0],
            "position": [5.0, 0.0, 1.5],
            "position_reference": "local_enu_center",
            "rotation_deg": [0.0, 0.0, 0.0],
            "parent_id": None,
            "provenance": "user_dimensions_conceptual",
        },
        db_session,
        user.id,
        Context(project_id=project.id, revision_id=rev1.id, dirty=False),
        revision=rev1,
    )
    candidate_comp = proposal["candidate"]
    headers = {"Authorization": f"Bearer {create_access_token(user.id)}"}

    # New uncataloged regular component (without supervised conceptual flags) MUST still fail 422 under BOTH manual_edit & ai_edit
    for edit_src in ("manual_edit", "ai_edit"):
        bad_edit_doc = deepcopy(base_doc)
        bad_edit_doc["components"].append(
            {
                "id": f"rogue-uncataloged-box-{edit_src}",
                "name": "Rogue Box",
                "category": "beams",
                "visible": True,
                "locked": False,
                "geometry": {"kind": "box", "size": [2.0, 0.3, 0.4]},
                "transform": {"position": [5.0, 0.0, 1.5], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1, 1, 1]},
                "material": {"name": "Concrete", "color": "#94a3b8"},
            }
        )
        bad_res = client.post(
            f"/api/projects/{project.id}/scenarios/{scenario.id}/model-revisions",
            headers=headers,
            json={"base_revision_id": rev1.id, "document": bad_edit_doc, "source": edit_src},
        )
        assert bad_res.status_code == 422
        assert bad_res.json()["detail"]["counts"]["identity_and_catalog"] >= 1

    # Applying the supervised conceptual column preview on top of legacy base_doc succeeds cleanly under BOTH ai_edit & manual_edit
    save_doc_ai = deepcopy(base_doc)
    save_doc_ai["components"].append(candidate_comp)
    ok_ai = client.post(
        f"/api/projects/{project.id}/scenarios/{scenario.id}/model-revisions",
        headers=headers,
        json={"base_revision_id": rev1.id, "document": save_doc_ai, "source": "ai_edit"},
    )
    assert ok_ai.status_code in (200, 201), ok_ai.text
    rev2_id = ok_ai.json()["id"]
    assert ok_ai.json()["revision_number"] == 2
    assert any(c["name"] == "Preview column" for c in ok_ai.json()["document"]["components"])

    save_doc_man = deepcopy(ok_ai.json()["document"])
    second_col = deepcopy(candidate_comp)
    second_col["id"] = "assistant-column:secondpreview"
    second_col["name"] = "Preview column 2"
    second_col["transform"]["position"] = [9.0, 0.0, 1.5]
    save_doc_man["components"].append(second_col)
    ok_man = client.post(
        f"/api/projects/{project.id}/scenarios/{scenario.id}/model-revisions",
        headers=headers,
        json={"base_revision_id": rev2_id, "document": save_doc_man, "source": "manual_edit"},
    )
    assert ok_man.status_code in (200, 201), ok_man.text
    assert ok_man.json()["revision_number"] == 3
    assert any(c["name"] == "Preview column 2" for c in ok_man.json()["document"]["components"])


def test_enforce_pre_save_bim_qa_forwards_exempt_legacy_component_ids():
    legacy_comp = {
        "id": "legacy-1",
        "name": "Legacy Column",
        "category": "column",
        "parent_id": None,
        "visible": True,
        "locked": False,
        "geometry": {"kind": "box", "size": [0.4, 0.4, 3.0]},
        "transform": {"position": [5.0, 0.0, 1.5], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"name": "Appearance", "color": "#60A5FA"},
    }
    unexempt_comp = {
        "id": "uncataloged-2",
        "name": "New Uncataloged Box",
        "category": "beams",
        "parent_id": None,
        "visible": True,
        "locked": False,
        "geometry": {"kind": "box", "size": [1.5, 0.3, 0.4]},
        "transform": {"position": [9.0, 0.0, 1.5], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"name": "Concrete", "color": "#94a3b8"},
    }

    with pytest.raises(BimQaGateError) as exc_omitted:
        enforce_pre_save_bim_qa(
            {"components": [_valid_footing(), legacy_comp]},
            strict_catalog_identity=True,
            check_connectivity=False,
        )
    assert any(v["code"] == "MISSING_IDENTITY" and v["component_id"] == "legacy-1" for v in exc_omitted.value.report["violations"])

    ok_report = enforce_pre_save_bim_qa(
        {"components": [_valid_footing(), legacy_comp]},
        strict_catalog_identity=True,
        check_connectivity=False,
        exempt_legacy_component_ids={"legacy-1"},
    )
    assert ok_report["passed"] is True

    with pytest.raises(BimQaGateError) as exc_extra:
        enforce_pre_save_bim_qa(
            {"components": [_valid_footing(), legacy_comp, unexempt_comp]},
            strict_catalog_identity=True,
            check_connectivity=False,
            exempt_legacy_component_ids={"legacy-1"},
        )
    assert any(v["code"] == "MISSING_IDENTITY" and v["component_id"] == "uncataloged-2" for v in exc_extra.value.report["violations"])
