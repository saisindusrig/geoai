"""Checkpoint 1 verification tests for StruvoCivil Assistant architecture,
P0 3D material contract, parametric blueprint expander, drawing brief persistence,
HD image token reservation, rebar compliance, FEA telemetry, and glbUrl persistence.
"""
from __future__ import annotations

import copy
import json
import math
import re
from uuid import uuid4

import pytest
import trimesh
from pydantic import ValidationError

from app.api.routes import site_assistant as route
from app.domain.universal_blueprint import (
    ParametricAssemblySpec,
    UniversalStructureBlueprint,
)
from app.services.assistant import site_provider, site_tools
from app.services.assistant.drawing_brief import (
    DrawingInterpretationBrief,
    audit_blueprint_against_drawing_brief,
    extract_latest_drawing_brief,
    format_drawing_brief_for_prompt,
)
from app.services.design.arch_catalog import ARCH_CATALOG_SEED
from app.services.design.editable_model import document_to_geometry_spec
from app.services.design.engineering_verification_loop import verify_and_optimize_blueprint
from app.services.design.geotech_catalog import get_geotech_catalog_map
from app.services.exports.gltf_export import generate_glb
from app.services.design.parametric_blueprint_expander import expand_parametric_blueprint
from app.services.design.structural_catalog import STRUCTURAL_CATALOG_SEED
from app.services.design.universal_blueprint_compiler import (
    _CATALOG_ALIASES,
    compile_universal_blueprint,
    default_universal_blueprint,
)
from test_site_assistant import assistant, frames, payload
from test_site_workspace import site_db  # noqa: F401 - required by assistant fixture

HEX_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")


def _feline_pavilion_blueprint(*, foundation_system: str = "pile_cap", include_custom_curve: bool = True) -> UniversalStructureBlueprint:
    assemblies = [
        {
            "id": "cat_shell",
            "kind": "ribbed_arch_shell",
            "label": "Arched Cat-Back Roof",
            "length_m": 14.0,
            "width_m": 7.0,
            "height_m": 6.8,
            "rib_count": 7,
            "arch_segments": 6,
            "plan_shape": "ovoid",
            "arch_profile": "parabolic",
            "alternate_glazing_strips": True,
            "include_lower_glazing": True,
            "include_x_bracing": True,
            "include_floor_slab": True,
            "catalog_id": "str_steel_hollow_section",
            "variant_id": "CHS-168X6",
        },
        {
            "id": "battered_piers",
            "kind": "battered_pier_foundation",
            "label": "Inclined RCC Piers on Pile Caps",
            "batter_out_m": 0.9,
            "foundation_kind": foundation_system,
            "catalog_id": "str_rcc_column",
            "variant_id": "RCC-COL-400X400",
        },
        {
            "id": "eye_atrium",
            "kind": "portal_atrium_ring",
            "label": "Front Glazed Eye Atrium",
            "radius_m": 2.9,
            "arch_segments": 8,
            "catalog_id": "str_steel_hollow_section",
            "variant_id": "CHS-168X6",
        },
        {
            "id": "ear_skylights",
            "kind": "space_frame_skylight",
            "label": "Triangulated Ear Clerestory Skylights",
            "mirrored_pair": True,
            "offset_y_m": 1.65,
            "base_z_m": 5.8,
            "apex_z_m": 9.5,
            "base_width_m": 2.0,
            "base_length_m": 2.4,
            "catalog_id": "str_steel_purlin_spaceframe",
            "variant_id": "MERO-BALL-180",
        },
        {
            "id": "tail_canopy",
            "kind": "cantilever_tail_spine",
            "label": "Cantilevered Tail Canopy",
            "cantilever_length_m": 3.8,
            "tip_z_m": 4.4,
            "root_width_m": 2.2,
            "catalog_id": "str_steel_peb_tapered",
            "variant_id": "PEB-RAF-650-350",
        },
        {
            "id": "interior_mezz",
            "kind": "mezzanine_deck",
            "label": "Interior Mezzanine Deck",
            "elevation_z_m": 3.2,
            "length_m": 6.4,
            "width_m": 5.2,
            "catalog_id": "str_steel_i_section",
            "variant_id": "ISMB-300",
        },
    ]
    if include_custom_curve:
        assemblies.append(
            {
                "id": "spine_ridge_accent",
                "kind": "custom_curved_member",
                "label": "Spine Ridge Accent Rib",
                "segments": 4,
                "start_xyz_m": [-5.0, 0.0, 0.0],
                "end_xyz_m": [5.0, 0.0, 0.0],
                "rise_m": 6.8,
                "restraint_start": "fixed",
                "restraint_end": "fixed",
                "catalog_id": "str_steel_hollow_section",
                "variant_id": "CHS-168X6",
            }
        )
    return UniversalStructureBlueprint.model_validate(
        {
            "title": "Feline Biomimetic Cultural Pavilion",
            "concept_summary": "Ovoid arched cat-back pavilion with glazed eye atrium, ear clerestory skylights, tail cantilever, mezzanine, and battered RCC piers.",
            "structural_system": "Hybrid Parabolic Steel CHS Arch Shell & Battered RCC Pier Substructure",
            "design_code": "IS 456 / IS 800",
            "soil_bearing_kpa": 200.0,
            "soil_bearing_source": "ASSUMED_GEOTECH_DEFAULT",
            "wind_speed_m_s": 38.0,
            "seismic_zone_factor": 0.16,
            "parametric_assemblies": assemblies,
            "subsystems": {
                "auto_foundations": True,
                "foundation_system": foundation_system,
                "uplift_mitigation": "tension_piles",
                "auto_grade_tie_beams": True,
                "auto_connections": True,
                "auto_rebar_cages": True,
            },
        }
    )


def _sample_drawing_brief() -> dict:
    return DrawingInterpretationBrief.model_validate(
        {
            "drawing_ref": "S-101",
            "project_title": "Feline Biomimetic Cultural Pavilion",
            "structural_typology": "Biomimetic arched pavilion",
            "footprint_shape": "ovoid",
            "dimensions_m": {
                "length_m": 14.0,
                "width_m": 7.0,
                "ridge_height_m": 9.5,
                "eave_height_m": 3.2,
                "mezzanine_height_m": 3.2,
                "bay_spacing_m": 3.5,
                "cantilever_length_m": 3.8,
            },
            "architectural_features": [
                "Arched cat-back roof with standing seam zinc panels and glazing strips",
                "Circular glazed eye atrium entrance",
                "Paired triangulated space-frame ear clerestory skylights",
                "Cantilevered tail canopy with tie-back anchor",
                "Interior mezzanine deck",
                "Battered RCC piers on stepped pile caps",
            ],
            "structural_system": "Parabolic steel CHS arch ribs with space-frame skylights and battered RCC piers",
            "foundation_system": "pile_cap",
            "design_codes": ["IS 456", "IS 800", "IS 1893"],
            "schedule_items": [
                {"sku_or_label": "Primary Arch Ribs", "catalog_id": "str_steel_hollow_section", "quantity": 7, "material_or_grade": "Fe350"},
                {"sku_or_label": "Inclined Piers", "catalog_id": "str_rcc_column", "quantity": 10, "material_or_grade": "M35/Fe500"},
                {"sku_or_label": "Stepped Pile Caps", "catalog_id": "geo.deep.caisson_cap", "quantity": 10, "material_or_grade": "M35/Fe500"},
            ],
            "dimension_confidence": "DRAWING_ANNOTATED",
            "assumptions": ["SBC 200 kPa ASSUMED_GEOTECH_DEFAULT pending soil test"],
        }
    ).model_dump(mode="json")


def test_catalog_aliases_and_parametric_outputs_use_only_registered_ids():
    variants_by_cid: dict[str, set[str]] = {}
    for entry in list(STRUCTURAL_CATALOG_SEED) + list(ARCH_CATALOG_SEED):
        cid = entry["catalog_id"]
        vids = {
            str(v.get("variant_id") or v.get("id") or "")
            for v in (entry.get("variants") or [])
            if isinstance(v, dict)
        }
        variants_by_cid[cid] = vids
    registered_ids = set(variants_by_cid.keys()) | set(get_geotech_catalog_map().keys())

    for alias, (target_cid, target_vid) in _CATALOG_ALIASES.items():
        assert target_cid in registered_ids, f"Alias {alias!r} maps to unregistered catalog_id {target_cid!r}"
        if target_cid in variants_by_cid and variants_by_cid[target_cid]:
            assert target_vid in variants_by_cid[target_cid], (
                f"Alias {alias!r} maps to unregistered variant_id {target_vid!r} for {target_cid!r}"
            )

    expanded = expand_parametric_blueprint(_feline_pavilion_blueprint())
    emitted_ids = {m.catalog_id for m in expanded.members} | {s.catalog_id for s in expanded.surfaces if s.catalog_id}
    assert emitted_ids, "Parametric expander must emit catalog IDs"
    missing = emitted_ids - registered_ids
    assert not missing, f"Parametric expander emitted unregistered catalog IDs: {missing}"


def test_100_percent_material_hex_coverage_and_glazing_opacity():
    for bp in (default_universal_blueprint(), _feline_pavilion_blueprint()):
        compiled = compile_universal_blueprint(bp)
        comps = compiled["components"]
        assert len(comps) > 0
        bad = []
        glazing_count = 0
        for comp in comps:
            mat = comp.get("material")
            if not isinstance(mat, dict) or not HEX_RE.match(str(mat.get("color") or "")):
                bad.append((comp.get("id"), comp.get("category"), mat))
            if comp.get("category") in ("glazing", "glazing_curtain"):
                glazing_count += 1
                assert float(mat.get("opacity", 1.0)) < 1.0, f"Glazing {comp.get('id')} must be translucent"
        assert not bad, f"Components missing valid hex material.color: {bad[:5]}"
        if bp.title == "Feline Biomimetic Cultural Pavilion":
            assert glazing_count > 0


@pytest.mark.parametrize("foundation_system", ["pile_cap", "pad"])
def test_feline_pavilion_full_fea_rebar_glb_and_bearing_telemetry(foundation_system):
    bp = _feline_pavilion_blueprint(foundation_system=foundation_system)
    verification = verify_and_optimize_blueprint(bp, max_iterations=4)
    assert verification["passed"] is True, f"Verification failed: {verification.get('issues')}"
    assert verification["equilibrium_proof"]["verified"] is True

    rebar = verification["rebar_summary"]
    assert rebar["release_status"] == "READY_FOR_ISSUE"
    val_sum = rebar["validation_summary"]
    assert val_sum["fail"] == 0
    assert val_sum["blocker_or_critical_failures"] == 0
    assert val_sum["passed"] > 0

    report = site_tools._build_blueprint_verification_report(
        verification,
        project_id=51,
        include_optimized_blueprint=True,
        drawing_brief=_sample_drawing_brief(),
    )
    assert report["summary"]["max_bearing_kpa"] > 0.0
    assert report["drawingFidelityAudit"]["checked"] is True
    assert report["drawingFidelityAudit"]["warnings"] == []
    assert len(report["drawingFidelityAudit"]["matched_features"]) == 5

    # Verify GLB export produces valid glTF v2 binary with finite trimesh geometries
    geometry_spec = document_to_geometry_spec({"components": verification["compiled"]["components"]})
    glb_bytes = generate_glb(geometry_spec, quality="final", strict=True)
    assert glb_bytes[:4] == b"glTF"
    assert len(glb_bytes) > 50_000
    scene = trimesh.load(trimesh.util.wrap_as_stream(glb_bytes), file_type="glb")
    assert len(scene.geometry) >= 100
    assert all(
        math.isfinite(float(v))
        for b in scene.bounds
        for v in b
    )


def test_auto_sizing_diff_normalization_populates_before_after_and_change():
    # Deliberately undersized beam under heavy load forces auto-sizing upgrade
    bp = UniversalStructureBlueprint.model_validate(
        {
            "title": "Undersized Auto-Size Test Frame",
            "concept_summary": "Undersized steel portal frame to exercise deterministic auto-sizing diff normalization.",
            "structural_system": "Steel Portal Frame",
            "design_code": "IS 456 / IS 800",
            "nodes": [
                {"id": "n0", "xyz_m": [0.0, 0.0, 0.0], "restraint": "fixed"},
                {"id": "n1", "xyz_m": [10.0, 0.0, 0.0], "restraint": "fixed"},
                {"id": "n2", "xyz_m": [0.0, 0.0, 4.0], "restraint": "none"},
                {"id": "n3", "xyz_m": [10.0, 0.0, 4.0], "restraint": "none"},
            ],
            "members": [
                {"id": "c1", "node_i": "n0", "node_j": "n2", "role": "column", "catalog_id": "str_steel_hollow_section", "variant_id": "SHS-150X150X6"},
                {"id": "c2", "node_i": "n1", "node_j": "n3", "role": "column", "catalog_id": "str_steel_hollow_section", "variant_id": "SHS-150X150X6"},
                {"id": "b1", "node_i": "n2", "node_j": "n3", "role": "beam", "catalog_id": "str_steel_hollow_section", "variant_id": "SHS-150X150X6", "load_udl_kn_m": 45.0, "live_udl_kn_m": 25.0},
            ],
        }
    )
    verification = verify_and_optimize_blueprint(bp, max_iterations=4)
    report = site_tools._build_blueprint_verification_report(verification, project_id=1)
    assert len(report["autoSizingDiff"]) >= 1
    for entry in report["autoSizingDiff"]:
        assert entry.get("before"), f"Missing before in autoSizingDiff entry: {entry}"
        assert entry.get("after"), f"Missing after in autoSizingDiff entry: {entry}"
        assert "->" in str(entry.get("change") or ""), f"Missing formatted change in entry: {entry}"


def test_drawing_fidelity_audit_flags_crude_box_missing_drawing_features():
    brief = _sample_drawing_brief()
    crude_box = default_universal_blueprint()
    compiled = compile_universal_blueprint(crude_box)
    audit = audit_blueprint_against_drawing_brief(crude_box.model_dump(mode="json"), compiled, brief)
    assert audit["checked"] is True
    assert len(audit["warnings"]) >= 4


def test_hd_image_quota_reservation_uses_vision_token_allowance():
    fake_hd_image = "data:image/jpeg;base64," + ("A" * 1_250_000)
    messages = [
        {"role": "system", "content": "You are StruvoCivil Assistant."},
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "Generate 3D from this architectural sheet."},
                {"type": "image_url", "image_url": {"url": fake_hd_image}},
            ],
        },
    ]
    body, encoded = site_provider.request_body(messages, "gemini-2.5-pro", [])
    assert len(encoded) > 1_250_000
    quote = site_provider.reservation(messages, "gemini-2.5-pro", [])
    assert quote["input_bytes"] == len(encoded)
    # Realistic vision token allowance (~3200 tokens + tiny text overhead), NOT ~1.25M tokens!
    assert 3_200 <= quote["input_token_bound"] < 15_000
    assert quote["reserved_usd"] < 0.30


def test_synthesize_universal_structure_returns_non_null_glb_url(assistant, monkeypatch):
    c, db, m, app = assistant
    from app.services.design import unified_router as ur

    def fake_dispatch(self, db_sess, project, owner_id, intent, scenario_name="Scenario"):
        return {
            "scenario_id": 10,
            "model_revision_id": 62,
            "generation_request_hash": "abc123",
            "final_glb_url": "/uploads/models/proj_1/rev_62/model.glb",
            "engineering_evaluation": {
                "overall_status": "PASSED",
                "universal_blueprint_verification": {
                    "passed": True,
                    "status": "PASSED",
                    "summary": {"max_member_dcr": 0.45},
                },
            },
        }

    monkeypatch.setattr(ur.UnifiedStructureRouter, "dispatch", fake_dispatch)
    req = route.Turn(**payload(message="Synthesize structure"))
    res = site_tools.execute(
        "synthesize_universal_structure",
        {
            "project_id": 1,
            "scenario_name": "Feline Pavilion",
            "blueprint": default_universal_blueprint().model_dump(mode="json"),
        },
        db,
        1,
        req,
    )
    assert res["kind"] == "universal_structure_synthesized"
    assert res["glbUrl"] == "/uploads/models/proj_1/rev_62/model.glb"


def test_drawing_brief_multi_turn_persistence_and_round_note_separation(assistant):
    c, db, m, app = assistant
    tid = "thread-drawing-brief-01"
    brief_data = _sample_drawing_brief()

    async def turn1_record(messages, model, tools):
        if tools:
            yield {
                "type": "completion",
                "message": {
                    "role": "assistant",
                    "content": "Inspecting sheet S-101 and persisting drawing brief...",
                    "tool_calls": [
                        {
                            "id": "call-brief-1",
                            "type": "function",
                            "function": {
                                "name": "record_drawing_brief",
                                "arguments": json.dumps({"project_id": 1, "brief": brief_data}),
                            },
                        }
                    ],
                },
                "usage": {"prompt_tokens": 50, "completion_tokens": 25},
            }
        else:
            yield {"type": "delta", "text": "Drawing brief recorded for Feline Biomimetic Cultural Pavilion."}
            yield {
                "type": "completion",
                "message": {
                    "role": "assistant",
                    "content": "Drawing brief recorded for Feline Biomimetic Cultural Pavilion.",
                },
                "usage": {"prompt_tokens": 60, "completion_tokens": 12},
            }

    m.setattr(site_provider, "stream", turn1_record)
    hd_img = "data:image/jpeg;base64," + ("B" * 900_000)
    ev1 = frames(
        c.post(
            "/api/assistant/turn",
            json=payload(
                thread_id=tid,
                message="Analyze this drawing sheet S-101",
                attached_image=hd_img,
                attached_image_name="s101.jpg",
            ),
        )
    )
    task1 = ev1[-1]["task"]
    assert task1["status"] == "SUCCEEDED"
    # Intermediate narration isolated into round_note, NOT duplicated into task['reply']!
    assert any(e.get("type") == "round_note" and "Inspecting sheet S-101" in e.get("text", "") for e in task1["events"])
    assert "Inspecting sheet S-101" not in task1["reply"]
    assert task1["reply"] == "Drawing brief recorded for Feline Biomimetic Cultural Pavilion."
    assert any(e.get("type") == "drawing_brief" for e in task1["events"])
    # Raw >60KB image stripped from durable storage, while brief survives!
    assert task1["request"]["attached_image"] is None
    assert extract_latest_drawing_brief([task1])["project_title"] == "Feline Biomimetic Cultural Pavilion"
    assert "ACTIVE DRAWING BRIEF (S-101" in format_drawing_brief_for_prompt(brief_data)

    # Turn 2 without re-uploading image: persisted DrawingInterpretationBrief is auto-injected into prompt
    captured_turn2 = []

    async def turn2_followup(messages, model, tools):
        captured_turn2.append(copy.deepcopy(messages))
        yield {"type": "delta", "text": "Synthesizing from persisted brief."}
        yield {
            "type": "completion",
            "message": {"role": "assistant", "content": "Synthesizing from persisted brief."},
            "usage": {"prompt_tokens": 45, "completion_tokens": 8},
        }

    m.setattr(site_provider, "stream", turn2_followup)
    ev2 = frames(
        c.post(
            "/api/assistant/turn",
            json=payload(thread_id=tid, message="generate 3d"),
        )
    )
    assert ev2[-1]["task"]["status"] == "SUCCEEDED"
    turn2_blob = json.dumps(captured_turn2[0])
    assert "activeDrawingBrief" in turn2_blob
    assert "Feline Biomimetic Cultural Pavilion" in turn2_blob
    assert "ear clerestory skylights" in turn2_blob.lower()


def test_strict_contracts_preserved_for_all_checkpoint1_schemas():
    with pytest.raises(ValidationError):
        ParametricAssemblySpec.model_validate({"id": "a1", "kind": "ribbed_arch_shell", "extra_field": 1})
    with pytest.raises(ValidationError):
        ParametricAssemblySpec.model_validate({"id": "a1", "kind": "ribbed_arch_shell", "length_m": math.nan})
    with pytest.raises(ValidationError):
        DrawingInterpretationBrief.model_validate(
            {"project_title": "Test", "structural_typology": "Arch", "unexpected": True}
        )
    with pytest.raises(ValidationError):
        site_tools.RecordDrawingBrief.model_validate({"brief": _sample_drawing_brief(), "unexpected": 1})
    with pytest.raises(ValidationError):
        site_tools.SimulateUniversalBlueprint.model_validate({"blueprint": {}, "unexpected": 1})
    with pytest.raises(ValidationError):
        site_tools.SynthesizeUniversalStructure.model_validate({"blueprint": {}, "unexpected": 1})
    with pytest.raises(ValidationError):
        UniversalStructureBlueprint.model_validate({"title": "X", "extra_forbidden": True})


def test_simulate_universal_blueprint_stays_compact_and_untruncated_under_bounded_limit():
    from app.api.routes.site_assistant import bounded

    bp = _feline_pavilion_blueprint(foundation_system="pile_cap")
    verification = verify_and_optimize_blueprint(bp, max_iterations=4)
    report = site_tools._build_blueprint_verification_report(
        verification,
        project_id=58,
        include_optimized_blueprint=False,
        drawing_brief=_sample_drawing_brief(),
    )
    serialized = json.dumps(report, separators=(",", ":"), default=str)
    assert len(serialized) < 120_000, f"Verification report too large ({len(serialized)} bytes)"
    assert len(report["memberChecks"]) <= 60
    assert len(report["foundationChecks"]) <= 40
    bounded_res = bounded(report, 120000)
    assert isinstance(bounded_res, dict)
    assert not bounded_res.get("truncated")
    assert bounded_res.get("kind") == "universal_blueprint_simulation"


def test_record_drawing_brief_and_parametric_assembly_accept_long_descriptive_inputs():
    brief = _sample_drawing_brief()
    brief["structural_typology"] = (
        "Ovoid biomimetic parabolic steel hollow-section arch pavilion with cantilevered tail canopy, "
        "twin space-frame clerestory ears, eye atrium glazed facade, and battered RC piers on pile caps"
    )
    assert len(brief["structural_typology"]) > 120
    validated_brief = site_tools.RecordDrawingBrief.model_validate({"brief": brief})
    assert "Ovoid biomimetic" in validated_brief.brief["structural_typology"]

    pa = ParametricAssemblySpec.model_validate(
        {
            "id": "shell_wide",
            "kind": "ribbed_arch_shell",
            "rib_count": 16,
            "arch_segments": 16,
            "crown_profile_taper": 0.70,
            "ovoid_end_taper": 0.80,
            "mullion_count": 12,
            "base_z_m": -1.5,
            "segments": 20,
        }
    )
    assert pa.arch_segments == 16
    assert pa.crown_profile_taper == pytest.approx(0.70)
    assert pa.base_z_m == pytest.approx(-1.5)


def test_space_frame_skylight_passes_pre_save_bim_qa_with_zero_clashes_and_zero_disconnects():
    from app.services.design.bim_qa_gate import enforce_pre_save_bim_qa

    bp = _feline_pavilion_blueprint(include_custom_curve=False)
    verification = verify_and_optimize_blueprint(bp, max_iterations=2)
    doc = verification.get("document") or compile_universal_blueprint(verification.get("optimized_blueprint") or bp)
    qa = enforce_pre_save_bim_qa(doc)
    assert qa["passed"] is True
    assert qa["counts"]["bim_clashes"] == 0
    assert qa["counts"]["structural_connectivity"] == 0
