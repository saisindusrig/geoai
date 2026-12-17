"""Acceptance & Regression Tests for Post-FEA UCL LOD 300-400 Detailing Pass (`blueprint_lod_detailer.py`).

Covers SPEC.md §8:
1. Strict Pydantic `BlueprintDetailingSpec` (`extra="forbid"`, `allow_inf_nan=False`, default `LOD350`, backward compatibility).
2. `include_subsystems=False` isolation (0 detailing components, FEA sizing & member weights unchanged).
3. All 21 R3 items instantiated across Tiers 1-5 with registered UCL `catalog_id` + `variant_id` on both
   `_build_full_feline_pavilion_6_assemblies()` and `default_universal_blueprint()` at `LOD350` & `LOD400`;
   `LOD300` omits micro-fasteners/terminals/site accessories.
4. `evaluate_pre_save_bim_qa(..., strict_catalog_identity=True, check_connectivity=True, check_clashes=True, check_rebar=True, check_4d=True)`
   passes with 0 blocking clashes and 0 violations across Feline Pavilion and standard portal frames.
5. `generate_glb(..., strict=True)` and `compiled_blueprint_to_document(...)` forwarding of `structural_tier` and `detailing` metadata.
6. BOQ non-double-counting across `editable_model.py`, `cost.py`, and `layer_taxonomy.py`.
7. `DrawingInterpretationBrief` inference, blueprint application, audit, and `site_tools.py` brief injection.
"""

from __future__ import annotations

import copy
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.db.models import Project, User
from app.domain.universal_blueprint import (
    BlueprintDetailingSpec,
    BlueprintSubsystems,
    ParametricAssemblySpec,
    UniversalStructureBlueprint,
)
from app.services.assistant import site_tools
from app.services.assistant.drawing_brief import (
    DrawingInterpretationBrief,
    DrawingScheduleItem,
    apply_drawing_brief_to_blueprint,
    audit_blueprint_against_drawing_brief,
    infer_detailing_spec_from_brief,
)
from app.services.calculations.cost import (
    compute_components_boq_summary,
    resolve_universal_component_cost,
)
from app.services.design.bim_qa_gate import evaluate_pre_save_bim_qa
from app.services.design.blueprint_lod_detailer import detail_compiled_blueprint
from app.services.design.catalog_identity import is_registered_catalog_id
from app.services.design.editable_model import (
    calculate_revision_impact,
    native_geometry_spec,
)
from app.services.design.engineering_verification_loop import (
    run_blueprint_fea,
    verify_and_optimize_blueprint,
)
from app.services.design.finalization_pipeline import validate_generated_glb
from app.services.design.layer_taxonomy import LAYER_SPECS, TIER_ORDER, classify_layer
from app.services.design.parametric_blueprint_expander import expand_parametric_blueprint
from app.services.design.universal_blueprint_compiler import (
    compile_universal_blueprint,
    compiled_blueprint_to_document,
    default_universal_blueprint,
)
from app.services.exports.gltf_export import generate_glb


def _build_full_feline_pavilion_6_assemblies(
    *,
    detailing: BlueprintDetailingSpec | None = None,
) -> UniversalStructureBlueprint:
    kwargs: dict = {
        "title": "Feline Biomimetic Cultural Pavilion — Full 6-Assembly S-101",
        "concept_summary": (
            "Ovoid parabolic CHS 250x12 ribbed arch shell with standing-seam zinc panels and glazing strips, "
            "front Eye Atrium glazed portal ring, mirrored cat-ear clerestory skylights, cantilevered tail spine "
            "with back-span tie-backs, inclined battered RCC piers on pile caps, and interior mezzanine deck."
        ),
        "structural_system": "Hybrid 3D Space Frame & Shell",
        "design_code": "IS 456 / IS 800",
        "soil_bearing_kpa": 200.0,
        "soil_bearing_source": "ASSUMED_GEOTECH_DEFAULT",
        "wind_speed_m_s": 38.0,
        "seismic_zone_factor": 0.16,
        "subsystems": BlueprintSubsystems(
            auto_foundations=True,
            foundation_system="pile_cap",
            uplift_mitigation="tension_piles",
            auto_grade_tie_beams=True,
            auto_connections=True,
            auto_rebar_cages=True,
        ),
        "parametric_assemblies": [
            ParametricAssemblySpec(
                id="arch_shell",
                kind="ribbed_arch_shell",
                length_m=14.0,
                width_m=10.5,
                height_m=7.8,
                springing_z_m=0.0,
                plan_shape="ovoid",
                arch_profile="parabolic",
                rib_count=5,
                arch_segments=8,
                catalog_id="str_steel_hollow_section",
                variant_id="CHS-250X12",
                include_floor_slab=True,
            ),
            ParametricAssemblySpec(
                id="eye_atrium",
                kind="portal_atrium_ring",
                station_x_m=-8.2,
                width_m=6.4,
                mullion_count=4,
                transom_z_m=2.6,
                catalog_id="str_steel_hollow_section",
                variant_id="CHS-168X6",
            ),
            ParametricAssemblySpec(
                id="battered_piers",
                kind="battered_pier_foundation",
                length_m=14.0,
                width_m=10.5,
                batter_out_m=1.5,
                foundation_kind="pile_cap",
                catalog_id="str_rcc_column",
                variant_id="RCC-COL-400X400",
            ),
            ParametricAssemblySpec(
                id="mezzanine",
                kind="mezzanine_deck",
                elevation_z_m=3.2,
                length_m=6.0,
                width_m=4.6,
                bays_x=2,
                bays_y=2,
            ),
            ParametricAssemblySpec(
                id="ear_skylights",
                kind="space_frame_skylight",
                mirrored_pair=True,
                offset_y_m=1.7,
                base_length_m=2.4,
                base_width_m=1.6,
                base_z_m=6.6,
                apex_z_m=9.5,
                catalog_id="str_steel_hollow_section",
                variant_id="CHS-168X6",
            ),
            ParametricAssemblySpec(
                id="tail_canopy",
                kind="cantilever_tail_spine",
                cantilever_length_m=4.5,
                root_z_m=3.0,
                tip_z_m=3.9,
                root_width_m=2.0,
                tip_width_m=0.55,
                catalog_id="str_steel_hollow_section",
                variant_id="RHS-200X100X6",
            ),
        ],
    }
    if detailing is not None:
        kwargs["detailing"] = detailing
    return UniversalStructureBlueprint(**kwargs)


def _extract_catalog_variant(comp: dict) -> tuple[str, str]:
    univ = comp.get("universal") if isinstance(comp.get("universal"), dict) else {}
    ident = univ.get("identity") if isinstance(univ.get("identity"), dict) else {}
    meta = comp.get("metadata") if isinstance(comp.get("metadata"), dict) else {}
    cat_id = str(comp.get("catalog_id") or ident.get("catalog_id") or "")
    var_id = str(ident.get("variant") or comp.get("variant_id") or meta.get("variant_id") or "")
    return cat_id, var_id


def _detailing_components_only(compiled: dict) -> list[dict]:
    return [c for c in compiled["components"] if ":lod:" in str(c.get("id") or "")]


# ---------------------------------------------------------------------------
# 1. Strict Pydantic BlueprintDetailingSpec & Backward Compatibility
# ---------------------------------------------------------------------------


def test_blueprint_detailing_spec_strict_validation_and_backward_compatibility():
    default_spec = BlueprintDetailingSpec()
    assert default_spec.enabled is True
    assert default_spec.lod_level == "LOD350"
    assert default_spec.subsurface_detail is True
    assert default_spec.connection_detail is True
    assert default_spec.interior_detail is True
    assert default_spec.envelope_detail is True
    assert default_spec.mepf_detail is True
    assert default_spec.include_site_furniture is True
    assert default_spec.max_detailing_components == 240

    # extra="forbid"
    with pytest.raises(ValidationError):
        BlueprintDetailingSpec.model_validate({"unknown_flag": True})

    # allow_inf_nan=False / bounds [20, 600]
    with pytest.raises(ValidationError):
        BlueprintDetailingSpec.model_validate({"max_detailing_components": float("nan")})
    with pytest.raises(ValidationError):
        BlueprintDetailingSpec.model_validate({"max_detailing_components": 10})
    with pytest.raises(ValidationError):
        BlueprintDetailingSpec.model_validate({"max_detailing_components": 650})
    with pytest.raises(ValidationError):
        BlueprintDetailingSpec.model_validate({"lod_level": "LOD500"})

    # Backward compatibility when `detailing` is omitted from serialized payload
    raw_bp = default_universal_blueprint().model_dump(mode="json")
    raw_bp.pop("detailing", None)
    bp = UniversalStructureBlueprint.model_validate(raw_bp)
    assert bp.detailing.lod_level == "LOD350"
    assert "detailing" not in bp.model_fields_set

    # Reject extra keys on UniversalStructureBlueprint as well
    raw_bad = copy.deepcopy(raw_bp)
    raw_bad["detailing"] = {"lod_level": "LOD400", "bogus_field": 1}
    with pytest.raises(ValidationError):
        UniversalStructureBlueprint.model_validate(raw_bad)


# ---------------------------------------------------------------------------
# 2. include_subsystems=False Isolation & FEA Invariance
# ---------------------------------------------------------------------------


def test_include_subsystems_false_skips_detailing_and_preserves_fea_sizing():
    bp_det_on = default_universal_blueprint().model_copy(
        update={"detailing": BlueprintDetailingSpec(enabled=True, lod_level="LOD400")}
    )
    bp_det_off = default_universal_blueprint().model_copy(
        update={"detailing": BlueprintDetailingSpec(enabled=False)}
    )

    comp_no_sub_on = compile_universal_blueprint(bp_det_on, include_subsystems=False)
    comp_no_sub_off = compile_universal_blueprint(bp_det_off, include_subsystems=False)

    assert comp_no_sub_on["detailing"]["enabled"] is False
    assert comp_no_sub_on["detailing"]["added_components"] == 0
    assert _detailing_components_only(comp_no_sub_on) == []
    assert comp_no_sub_on["component_count"] == comp_no_sub_off["component_count"]

    # FEA structural checks and member weights stay bit-for-bit identical
    fea_on = run_blueprint_fea(bp_det_on, comp_no_sub_on)
    fea_off = run_blueprint_fea(bp_det_off, comp_no_sub_off)
    assert fea_on["max_member_dcr"] == fea_off["max_member_dcr"]
    assert fea_on["max_footing_util"] == fea_off["max_footing_util"]
    assert fea_on["member_checks"] == fea_off["member_checks"]
    assert fea_on["member_design_forces"] == fea_off["member_design_forces"]

    ver_on = verify_and_optimize_blueprint(bp_det_on, max_iterations=2, compile_subsystems=True)
    ver_off = verify_and_optimize_blueprint(bp_det_off, max_iterations=2, compile_subsystems=True)
    assert ver_on["equilibrium_proof"] == ver_off["equilibrium_proof"]
    assert ver_on["member_checks"] == ver_off["member_checks"]
    # Converged member sizing (post-FEA) must not be altered by detailing
    opt_on = [(m["id"], m["catalog_id"], m.get("variant_id")) for m in ver_on["optimized_blueprint"]["members"]]
    opt_off = [(m["id"], m["catalog_id"], m.get("variant_id")) for m in ver_off["optimized_blueprint"]["members"]]
    assert opt_on == opt_off
    assert ver_on["compiled"]["detailing"]["enabled"] is True
    assert ver_off["compiled"]["detailing"]["enabled"] is False

    # Also verify Feline Pavilion with include_subsystems=False adds 0 detailing parts
    pav_exp = expand_parametric_blueprint(_build_full_feline_pavilion_6_assemblies())
    pav_no_sub = compile_universal_blueprint(pav_exp, include_subsystems=False)
    assert pav_no_sub["detailing"]["enabled"] is False
    assert pav_no_sub["detailing"]["added_components"] == 0
    assert _detailing_components_only(pav_no_sub) == []


# ---------------------------------------------------------------------------
# 3. All 21 R3 Items Instantiated Across Tiers 1-5 (LOD350/LOD400 vs LOD300)
# ---------------------------------------------------------------------------

EXPECTED_R3_SPEC_ITEMS: dict[str, tuple[str, set[str], str]] = {
    "blinding": ("geo.earthwork.excavation_fill", {"BLINDING-PCC"}, "subsurface_foundation"),
    "excavation_fill": ("geo.earthwork.excavation_fill", {"EXCAV-PIT-3x3", "BACKFILL-3x3"}, "subsurface_foundation"),
    "grout_pad": ("str_conn_baseplate", {"GROUT-BED-NS40"}, "subsurface_foundation"),
    "catch_basin_manhole": ("arch.site.catch_basin_manhole", {"CATCH-BASIN-900"}, "subsurface_foundation"),
    "anchor_cast_in": ("hw.bolt.anchor_cast_in", {"M20x400-L", "M24x450-J", "M30x600-PLATE"}, "internal_structural_detail"),
    "gusset_splice": ("str_conn_gusset_splice", {"GUSSET-380X320X12"}, "internal_structural_detail"),
    "plate_structural": ("hw.plate.structural", {"300x300x16-2x2"}, "internal_structural_detail"),
    "hsfg_hex": ("hw.bolt.hsfg_hex", {"M20x70-10.9"}, "internal_structural_detail"),
    "shear_nelson": ("hw.stud.shear_nelson", {"19x125"}, "internal_structural_detail"),
    "rcc_core_stair": ("str_rcc_core_stair", {"RCC-STAIR-1200"}, "decks_slabs"),
    "railing_ada_ramp": ("arch_railing_ada_ramp", {"RAIL-GLASS-1100", "RAMP-ADA-1TO12"}, "decks_slabs"),
    "floor_ceiling_finish": ("arch_floor_ceiling_finish", {"FLR-VITRIFIED-600", "CLG-TGRID-ACOUSTIC"}, "decks_slabs"),
    "curtain_wall": ("arch_curtain_wall", {"CW-UNIT-1.5X3.6"}, "outer_envelope_finishes"),
    "door_assembly": ("arch_door_assembly", {"DOOR-RES-1000X2100", "DOOR-FD120-PANIC"}, "outer_envelope_finishes"),
    "roofing_waterproof": ("arch_roofing_waterproof", {"ROOF-SEAM-PPGL"}, "outer_envelope_finishes"),
    "cladding_louvers": ("arch_cladding_louvers", {"LOUVER-BRISE-SOLEIL"}, "outer_envelope_finishes"),
    "plumb_pipe": ("mep_plumb_supply_drain_pipe", {"SAN-UPVC-DN160-1PCT", "CW-PPR-DN100"}, "outer_envelope_finishes"),
    "elec_cable_tray": ("mep_elec_cable_tray", {"TRAY-300X75-PERF"}, "outer_envelope_finishes"),
    "vav_diffuser": ("mep.hvac.vav_diffuser", {"DIFFUSER-VAV-600X600"}, "outer_envelope_finishes"),
    "sprinkler_hydrant": ("mep.fire.sprinkler_hydrant", {"SPRINKLER-PENDANT-K80"}, "outer_envelope_finishes"),
    "street_luminaire": ("arch.site.street_luminaire", {"LUMINAIRE-SOLAR-8M"}, "outer_envelope_finishes"),
    "hydraulic_bollard": ("arch.site.hydraulic_bollard", {"BOLLARD-HYD-K12-275"}, "outer_envelope_finishes"),
}


@pytest.mark.parametrize("lod_level", ["LOD350", "LOD400"])
@pytest.mark.parametrize("blueprint_kind", ["feline_pavilion", "portal_frame"])
def test_all_21_r3_items_instantiated_with_registered_catalog_ids(blueprint_kind: str, lod_level: str):
    spec = BlueprintDetailingSpec(lod_level=lod_level)
    if blueprint_kind == "feline_pavilion":
        bp = expand_parametric_blueprint(_build_full_feline_pavilion_6_assemblies(detailing=spec))
    else:
        bp = default_universal_blueprint().model_copy(update={"detailing": spec})

    compiled = compile_universal_blueprint(bp, include_subsystems=True)
    assert compiled["detailing"]["enabled"] is True
    assert compiled["detailing"]["lod_level"] == lod_level

    added = _detailing_components_only(compiled)
    assert 0 < len(added) <= spec.max_detailing_components
    assert compiled["detailing"]["added_components"] == len(added)

    # Every detailing component must have registered catalog_id & consistent identity
    observed_pairs: set[tuple[str, str, str]] = set()
    for comp in added:
        cat_id, var_id = _extract_catalog_variant(comp)
        assert is_registered_catalog_id(cat_id), f"Unregistered catalog_id on {comp['id']}: {cat_id}"
        assert comp["identity"]["catalog_id"] == cat_id
        tier = comp.get("structural_tier")
        assert tier in TIER_ORDER
        assert comp["universal"]["visualization"]["xray_layer"]["structural_tier"] == tier
        observed_pairs.add((cat_id, var_id, tier))

    for item_key, (exp_cid, exp_vids, exp_tier) in EXPECTED_R3_SPEC_ITEMS.items():
        if item_key == "blinding":
            found = any(
                c.get("category") == "blinding"
                and _extract_catalog_variant(c)[0] == exp_cid
                and _extract_catalog_variant(c)[1] in exp_vids
                and c.get("structural_tier") == exp_tier
                for c in added
            )
        elif item_key == "excavation_fill":
            found = any(
                c.get("category") in ("excavation", "backfill")
                and _extract_catalog_variant(c)[0] == exp_cid
                and _extract_catalog_variant(c)[1] in exp_vids
                and c.get("structural_tier") == exp_tier
                for c in added
            )
        elif item_key == "grout_pad":
            found = any(
                c.get("category") == "grout_pad"
                and _extract_catalog_variant(c)[0] == exp_cid
                and _extract_catalog_variant(c)[1] in exp_vids
                and c.get("structural_tier") == exp_tier
                for c in added
            )
        elif (
            blueprint_kind == "feline_pavilion"
            and item_key in ("curtain_wall", "roofing_waterproof", "cladding_louvers")
        ):
            # Curved shell buildings host mullions, standing-seam ribs, and skylight louvers directly on curved shell_grid panels
            found = any(
                _extract_catalog_variant(c)[0] == exp_cid
                and c.get("structural_tier") == exp_tier
                and isinstance(((c.get("universal") or {}).get("geometry") or {}).get("shell_grid"), list)
                for c in compiled["components"]
            )
            assert not any(_extract_catalog_variant(c)[0] == exp_cid for c in added), (
                f"Curved shell building should not emit floating bbox {exp_cid} in added detailing parts"
            )
        else:
            found = any(
                cid == exp_cid and vid in exp_vids and tier == exp_tier
                for cid, vid, tier in observed_pairs
            )
        assert found, f"Missing R3 item '{item_key}' ({exp_cid} / {exp_vids} in {exp_tier}) for {blueprint_kind}@{lod_level}"


def test_lod300_omits_micro_fasteners_terminals_and_site_accessories():
    bp = expand_parametric_blueprint(
        _build_full_feline_pavilion_6_assemblies(
            detailing=BlueprintDetailingSpec(lod_level="LOD300")
        )
    )
    compiled = compile_universal_blueprint(bp, include_subsystems=True)
    added = _detailing_components_only(compiled)
    assert len(added) > 0

    omitted_catalog_ids = {
        "arch.site.catch_basin_manhole",
        "hw.bolt.anchor_cast_in",
        "hw.plate.structural",
        "hw.bolt.hsfg_hex",
        "hw.stud.shear_nelson",
        "arch_railing_ada_ramp",
        "arch_cladding_louvers",
        "mep.hvac.vav_diffuser",
        "mep.fire.sprinkler_hydrant",
        "arch.site.street_luminaire",
        "arch.site.hydraulic_bollard",
    }
    added_cids = {_extract_catalog_variant(c)[0] for c in added}
    assert added_cids.isdisjoint(omitted_catalog_ids), (
        f"LOD300 unexpectedly emitted micro/site items: {added_cids & omitted_catalog_ids}"
    )

    # Acoustic ceiling & backfill are also omitted at LOD300
    added_vids = {_extract_catalog_variant(c)[1] for c in added}
    assert "CLG-TGRID-ACOUSTIC" not in added_vids
    assert "BACKFILL-3x3" not in added_vids
    # Core LOD300 architectural & primary subsurface items remain present
    assert "BLINDING-PCC" in added_vids
    assert "GUSSET-380X320X12" in added_vids
    assert "RCC-STAIR-1200" in added_vids
    assert "DOOR-RES-1000X2100" in added_vids
    assert "FLR-VITRIFIED-600" in added_vids
    # Curved shell pavilion hosts curtain wall & standing-seam roof on curved shell_grid panels (not duplicate flat bbox parts)
    all_cids = {_extract_catalog_variant(c)[0] for c in compiled["components"]}
    assert "arch_curtain_wall" in all_cids
    assert "arch_roofing_waterproof" in all_cids
    assert "CW-UNIT-1.5X3.6" not in added_vids
    assert "ROOF-SEAM-PPGL" not in added_vids


def test_max_detailing_components_budget_caps_only_added_detailing_parts():
    bp = expand_parametric_blueprint(
        _build_full_feline_pavilion_6_assemblies(
            detailing=BlueprintDetailingSpec(lod_level="LOD400", max_detailing_components=35)
        )
    )
    baseline = compile_universal_blueprint(
        expand_parametric_blueprint(
            _build_full_feline_pavilion_6_assemblies(
                detailing=BlueprintDetailingSpec(enabled=False)
            )
        ),
        include_subsystems=True,
    )
    capped = compile_universal_blueprint(bp, include_subsystems=True)
    added = _detailing_components_only(capped)
    assert baseline["component_count"] > 400
    assert 0 < len(added) <= 35
    assert capped["component_count"] == baseline["component_count"] + len(added)


@pytest.mark.parametrize("lod_level", ["LOD350", "LOD400"])
@pytest.mark.parametrize("blueprint_kind", ["feline_pavilion", "portal_frame"])
def test_detail_compiled_blueprint_is_strictly_idempotent(blueprint_kind: str, lod_level: str):
    spec = BlueprintDetailingSpec(lod_level=lod_level)
    if blueprint_kind == "feline_pavilion":
        bp = expand_parametric_blueprint(_build_full_feline_pavilion_6_assemblies(detailing=spec))
    else:
        bp = default_universal_blueprint().model_copy(update={"detailing": spec})

    compiled = compile_universal_blueprint(bp, include_subsystems=True)
    assert len(_detailing_components_only(compiled)) > 0

    det2 = detail_compiled_blueprint(bp, copy.deepcopy(compiled["components"]))
    assert det2["components"] == []
    assert det2["counts"]["total"] == 0


# ---------------------------------------------------------------------------
# 4. Pre-Save BIM QA Gate (0 Clashes, Strict Identity, Connectivity, Rebar, 4D)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("lod_level", ["LOD300", "LOD350", "LOD400"])
def test_bim_qa_gate_passes_with_zero_clashes_on_feline_pavilion(lod_level: str):
    bp = expand_parametric_blueprint(
        _build_full_feline_pavilion_6_assemblies(
            detailing=BlueprintDetailingSpec(lod_level=lod_level)
        )
    )
    compiled = compile_universal_blueprint(bp, include_subsystems=True)
    doc = compiled_blueprint_to_document(bp, compiled)
    qa = evaluate_pre_save_bim_qa(
        doc,
        strict_catalog_identity=True,
        check_connectivity=True,
        check_clashes=True,
        check_rebar=True,
        check_4d=True,
    )
    assert qa["passed"] is True, qa["summary"]
    assert qa["counts"]["identity_and_catalog"] == 0, qa["violations"]
    assert qa["counts"]["structural_connectivity"] == 0, qa["violations"]
    assert qa["counts"]["bim_clashes"] == 0, qa["violations"]
    assert qa["counts"]["rebar_validation"] == 0, qa["violations"]
    assert qa["counts"]["4d_sequencing"] == 0, qa["violations"]


@pytest.mark.parametrize("lod_level", ["LOD350", "LOD400"])
def test_bim_qa_gate_passes_with_zero_clashes_on_portal_frame(lod_level: str):
    bp = default_universal_blueprint().model_copy(
        update={"detailing": BlueprintDetailingSpec(lod_level=lod_level)}
    )
    compiled = compile_universal_blueprint(bp, include_subsystems=True)
    doc = compiled_blueprint_to_document(bp, compiled)
    qa = evaluate_pre_save_bim_qa(
        doc,
        strict_catalog_identity=True,
        check_connectivity=True,
        check_clashes=True,
        check_rebar=True,
        check_4d=True,
    )
    assert qa["passed"] is True, qa["summary"]
    assert qa["counts"]["bim_clashes"] == 0, qa["violations"]
    assert qa["counts"]["identity_and_catalog"] == 0, qa["violations"]
    assert qa["counts"]["structural_connectivity"] == 0, qa["violations"]
    assert qa["counts"]["rebar_validation"] == 0, qa["violations"]
    assert qa["counts"]["4d_sequencing"] == 0, qa["violations"]


# ---------------------------------------------------------------------------
# 5. GLB Export Strict Mode & compiled_blueprint_to_document Metadata Forwarding
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("blueprint_kind", ["feline_pavilion", "portal_frame"])
def test_generate_glb_strict_and_document_metadata_forwarding(blueprint_kind: str):
    spec = BlueprintDetailingSpec(lod_level="LOD400")
    if blueprint_kind == "feline_pavilion":
        bp = expand_parametric_blueprint(_build_full_feline_pavilion_6_assemblies(detailing=spec))
    else:
        bp = default_universal_blueprint().model_copy(update={"detailing": spec})

    compiled = compile_universal_blueprint(bp, include_subsystems=True)
    assert isinstance(compiled.get("detailing"), dict)
    assert compiled["detailing"]["enabled"] is True

    doc = compiled_blueprint_to_document(bp, compiled)
    assert doc["metadata"]["detailing"] == compiled["detailing"]

    # Every geometry_spec object must carry forwarded structural_tier & layer_group
    obj_by_id = {o["id"]: o for o in doc["geometry_spec"]["objects"]}
    for comp in _detailing_components_only(compiled):
        obj = obj_by_id[comp["id"]]
        assert obj["structural_tier"] == comp["structural_tier"]
        assert obj["layer_group"] == comp["layer_group"]
        assert obj["material_family"] == comp["material_family"]

    geom_spec = native_geometry_spec(doc)
    glb_bytes = generate_glb(geom_spec, strict=True)
    assert isinstance(glb_bytes, (bytes, bytearray))
    assert len(glb_bytes) > 1000
    validate_generated_glb(glb_bytes)


# ---------------------------------------------------------------------------
# 6. BOQ Non-Double-Counting Across editable_model.py, cost.py & layer_taxonomy.py
# ---------------------------------------------------------------------------


def test_boq_non_double_counting_across_editable_model_and_cost():
    base_bp = expand_parametric_blueprint(
        _build_full_feline_pavilion_6_assemblies(
            detailing=BlueprintDetailingSpec(enabled=False)
        )
    )
    det_bp = expand_parametric_blueprint(
        _build_full_feline_pavilion_6_assemblies(
            detailing=BlueprintDetailingSpec(enabled=True, lod_level="LOD400")
        )
    )

    base_compiled = compile_universal_blueprint(base_bp, include_subsystems=True)
    det_compiled = compile_universal_blueprint(det_bp, include_subsystems=True)

    base_doc = compiled_blueprint_to_document(base_bp, base_compiled)
    det_doc = compiled_blueprint_to_document(det_bp, det_compiled)

    base_impact = calculate_revision_impact(base_doc)
    det_impact = calculate_revision_impact(det_doc)

    # Exact modeled stair concrete volume (if stair was placed)
    stair_comps = [
        c
        for c in _detailing_components_only(det_compiled)
        if _extract_catalog_variant(c)[0] == "str_rcc_core_stair"
        and c.get("quantity_included", True)
    ]
    assert len(stair_comps) >= 1
    stair_vol = sum(
        float((c.get("universal") or {}).get("quantities", {}).get("volume_m3") or 0.0)
        for c in stair_comps
    )
    assert stair_vol > 0.0

    # Unrounded concrete sum check via resolve_universal_component_cost & calculate_revision_impact
    # calculate_revision_impact rounds concrete_m3 to 3 decimal places
    assert abs(
        det_impact["quantities"]["concrete_m3"]
        - round(base_impact["quantities"]["concrete_m3"] + stair_vol, 3)
    ) <= 1e-3

    # Blinding goes into blinding_m3, never concrete_m3
    assert base_impact["layer_quantities"]["blinding_m3"] == 0.0
    assert det_impact["layer_quantities"]["blinding_m3"] > 0.0

    # Unmodeled/excluded items must yield 0.0 volume, mass & cost in cost.py even if volume_m3 > 0
    excluded_det = [
        c
        for c in det_compiled["components"]
        if c.get("category") in ("grout_pad", "anchor_bolts", "bolts", "shear_studs", "manhole", "rebar_cages")
    ]
    assert len(excluded_det) > 0
    for c in excluded_det:
        tampered = copy.deepcopy(c)
        tampered.setdefault("universal", {}).setdefault("quantities", {})["volume_m3"] = 2.5
        tampered["universal"]["quantities"]["mass_kg"] = 5000.0
        cost_res = resolve_universal_component_cost(tampered)
        assert cost_res["count"] == 0
        assert cost_res["volume_m3"] == 0.0
        assert cost_res["mass_kg"] == 0.0
        assert cost_res["cost_usd"] == 0.0
        assert cost_res["cost_local"] == 0.0

    # Check exact concrete_m3 tolerance 1e-4 on BOQ summary
    def _conc_vol(comps: list[dict]) -> float:
        total = 0.0
        for c in comps:
            rc = resolve_universal_component_cost(c)
            if rc["material_family"] == "concrete" and str(rc["category"]).lower() != "blinding":
                total += rc["volume_m3"]
        return total

    base_conc_exact = _conc_vol(base_compiled["components"])
    det_conc_exact = _conc_vol(det_compiled["components"])
    assert abs(det_conc_exact - (base_conc_exact + stair_vol)) <= 1e-4
    boq = compute_components_boq_summary(det_compiled["components"])
    assert boq["estimated_cost_usd"] > 0.0


def test_layer_taxonomy_classifies_all_detailing_and_mepf_layers_into_5_tiers():
    expected_tiers = {
        "blinding": "subsurface_foundation",
        "excavation": "subsurface_foundation",
        "backfill": "subsurface_foundation",
        "grout_pad": "subsurface_foundation",
        "manhole": "subsurface_foundation",
        "catch_basin": "subsurface_foundation",
        "anchor_bolts": "internal_structural_detail",
        "gussets": "internal_structural_detail",
        "gusset_plates": "internal_structural_detail",
        "bolts_fasteners": "internal_structural_detail",
        "shear_studs": "internal_structural_detail",
        "stairs": "decks_slabs",
        "railings": "outer_envelope_finishes",
        "floor_finish": "decks_slabs",
        "ceiling_finish": "decks_slabs",
        "glazing": "outer_envelope_finishes",
        "doors": "outer_envelope_finishes",
        "roofing": "outer_envelope_finishes",
        "cladding": "outer_envelope_finishes",
        "mep_plumbing": "outer_envelope_finishes",
        "mep_electrical": "outer_envelope_finishes",
        "mep_hvac": "outer_envelope_finishes",
        "mep_fire": "outer_envelope_finishes",
        "lighting": "outer_envelope_finishes",
        "street_furniture": "outer_envelope_finishes",
    }
    for layer_name, expected_tier in expected_tiers.items():
        spec = classify_layer(layer_name)
        assert spec.tier == expected_tier, f"layer={layer_name} mapped to {spec.tier}, expected {expected_tier}"
        assert spec.tier in TIER_ORDER
    for key in (
        "anchor_bolts",
        "gussets",
        "floor_finish",
        "ceiling_finish",
        "doors",
        "street_furniture",
        "mep_hvac",
        "mep_electrical",
        "mep_plumbing",
        "mep_fire",
    ):
        assert key in LAYER_SPECS


# ---------------------------------------------------------------------------
# 7. DrawingInterpretationBrief & site_tools.py Brief Injection
# ---------------------------------------------------------------------------


def test_drawing_brief_detailing_inference_application_and_audit():
    # Strict Pydantic check on DrawingInterpretationBrief
    with pytest.raises(ValidationError):
        DrawingInterpretationBrief.model_validate(
            {
                "project_title": "Test",
                "structural_typology": "portal",
                "extra_forbidden": 1,
            }
        )

    assert infer_detailing_spec_from_brief(None).lod_level == "LOD350"

    brief_lod400 = DrawingInterpretationBrief(
        project_title="Fabrication Hall",
        structural_typology="LOD400 steel fabrication workshop",
        architectural_features=["curtain wall", "entrance doors", "shading louvers", "VAV diffusers"],
        schedule_items=[
            DrawingScheduleItem(sku_or_label="Fire sprinkler K80", catalog_id="mep.fire.sprinkler_hydrant", quantity=4)
        ],
    )
    inferred_400 = infer_detailing_spec_from_brief(brief_lod400)
    assert inferred_400.lod_level == "LOD400"
    assert inferred_400.mepf_detail is True
    assert inferred_400.include_site_furniture is True

    brief_struct_only = DrawingInterpretationBrief(
        project_title="Concept Frame",
        structural_typology="Concept only structure only frame",
        architectural_features=["no mep", "no sitework"],
    )
    inferred_300 = infer_detailing_spec_from_brief(brief_struct_only)
    assert inferred_300.lod_level == "LOD300"
    assert inferred_300.mepf_detail is False
    assert inferred_300.include_site_furniture is False

    # apply_drawing_brief_to_blueprint sets detailing only when not explicitly provided
    raw_bp = default_universal_blueprint().model_dump(mode="json")
    raw_bp.pop("detailing", None)
    bp_implicit = UniversalStructureBlueprint.model_validate(raw_bp)
    bp_applied = apply_drawing_brief_to_blueprint(bp_implicit, brief_lod400)
    assert bp_applied.detailing.lod_level == "LOD400"

    bp_explicit = default_universal_blueprint().model_copy(
        update={"detailing": BlueprintDetailingSpec(lod_level="LOD300")}
    )
    bp_explicit = UniversalStructureBlueprint.model_validate(bp_explicit.model_dump(mode="json"))
    bp_kept = apply_drawing_brief_to_blueprint(bp_explicit, brief_lod400)
    assert bp_kept.detailing.lod_level == "LOD300"

    # audit_blueprint_against_drawing_brief checks detailing features when compiled has components
    compiled_400 = compile_universal_blueprint(bp_applied, include_subsystems=True)
    audit_ok = audit_blueprint_against_drawing_brief(
        bp_applied.model_dump(mode="json"),
        compiled_400,
        brief_lod400,
    )
    assert audit_ok["checked"] is True
    assert audit_ok["component_count"] == compiled_400["component_count"]
    assert any("Curtain wall" in m for m in audit_ok["matched_features"])
    assert any("Door" in m for m in audit_ok["matched_features"])
    assert any("louvers" in m.lower() for m in audit_ok["matched_features"])
    assert any("diffusers" in m.lower() for m in audit_ok["matched_features"])
    assert any("sprinklers" in m.lower() for m in audit_ok["matched_features"])

    # Minimal mock without compiled components must remain non-failing
    audit_min = audit_blueprint_against_drawing_brief(
        bp_applied.model_dump(mode="json"),
        {"component_count": 0},
        brief_lod400,
    )
    assert audit_min["checked"] is True
    assert "warnings" in audit_min and "matched_features" in audit_min


def test_site_tools_injects_active_drawing_brief_into_detailing(db_session, monkeypatch):
    from app.services.design import unified_router as ur

    owner = User(name="Tester", email="tester@example.test", role="admin", plan="admin")
    db_session.add(owner)
    db_session.flush()
    proj = Project(
        name="Brief Detailing Project",
        user_id=owner.id,
        project_type="building",
        center_lng=77.59,
        center_lat=12.97,
    )
    db_session.add(proj)
    db_session.flush()

    brief_payload = {
        "project_title": "Fabrication Portal",
        "structural_typology": "LOD400 steel fabrication portal",
        "architectural_features": ["curtain wall", "entrance doors"],
        "structural_system": "braced_frame",
        "foundation_system": "auto",
        "design_codes": ["IS 800"],
        "schedule_items": [],
        "dimension_confidence": "MIXED",
        "assumptions": [],
    }
    req = SimpleNamespace(
        page=f"/projects/{proj.id}/workspace",
        project_id=proj.id,
        revision_id=None,
        selected_ids=[],
        dirty=False,
        _active_drawing_brief=brief_payload,
    )

    raw_bp = default_universal_blueprint().model_dump(mode="json")
    raw_bp.pop("detailing", None)

    captured_sim_bp: list[UniversalStructureBlueprint] = []
    real_verify = verify_and_optimize_blueprint

    def spy_verify(bp, **kwargs):
        captured_sim_bp.append(bp)
        return real_verify(bp, **kwargs)

    monkeypatch.setattr(
        "app.services.design.engineering_verification_loop.verify_and_optimize_blueprint",
        spy_verify,
    )

    sim_res = site_tools.execute(
        "simulate_universal_blueprint",
        {
            "project_id": proj.id,
            "blueprint": raw_bp,
            "max_auto_size_iterations": 1,
        },
        db_session,
        owner.id,
        req,
    )
    assert sim_res["kind"] == "universal_blueprint_simulation"
    assert len(captured_sim_bp) == 1
    assert captured_sim_bp[0].detailing.lod_level == "LOD400"

    captured_synth_spec: list[dict] = []

    def fake_dispatch(self, db_sess, project, owner_id, intent, scenario_name="Scenario"):
        captured_synth_spec.append(intent.design_spec)
        return {
            "scenario_id": 1,
            "model_revision_id": 1,
            "generation_request_hash": "hash123",
            "final_glb_url": "/uploads/models/proj_1/rev_1/model.glb",
            "engineering_evaluation": {
                "overall_status": "PASSED",
                "universal_blueprint_verification": {"passed": True, "status": "PASSED"},
            },
        }

    monkeypatch.setattr(ur.UnifiedStructureRouter, "dispatch", fake_dispatch)
    synth_res = site_tools.execute(
        "synthesize_universal_structure",
        {
            "project_id": proj.id,
            "scenario_name": "LOD400 Portal",
            "blueprint": raw_bp,
        },
        db_session,
        owner.id,
        req,
    )
    assert synth_res["kind"] == "universal_structure_synthesized"
    assert len(captured_synth_spec) == 1
    assert captured_synth_spec[0]["blueprint"]["detailing"]["lod_level"] == "LOD400"


# ---------------------------------------------------------------------------
# 8. Hybrid Plan B Curved Shell Fidelity, Grout/Anchor Physics & Tier Parity
# ---------------------------------------------------------------------------


def test_feline_pavilion_no_floating_bbox_envelope_and_footprint_snapped_door_and_site():
    import math
    from pathlib import Path
    import re

    bp = expand_parametric_blueprint(_build_full_feline_pavilion_6_assemblies())
    ver = verify_and_optimize_blueprint(bp, max_iterations=2, compile_subsystems=True)
    compiled = ver["compiled"]
    added = _detailing_components_only(compiled)
    base = [c for c in compiled["components"] if c not in added]

    # Max base crown elevation
    max_base_z = max(
        float(((c.get("transform") or {}).get("position") or [0, 0, 0])[2])
        + 0.5 * float(((c.get("geometry") or {}).get("size") or [0, 0, 0])[2])
        for c in base
    )

    # 1. No added Tier 5 envelope part may float above crown + 0.20 m, and 0 flat bbox curtain_wall/roofing/louver boxes added
    for c in added:
        cat = c.get("category")
        pos = ((c.get("transform") or {}).get("position") or [0.0, 0.0, 0.0])
        assert cat not in ("glazing", "roofing", "cladding"), f"Unexpected flat bbox envelope part on curved shell: {c['id']}"
        if c.get("structural_tier") == "outer_envelope_finishes":
            assert float(pos[2]) <= max_base_z + 0.20, f"Floating part {c['id']} at z={pos[2]} > crown {max_base_z}"

    # 2. Door sits near Eye Atrium front boundary (-X face around x ~ -8.2, y ~ 0), and ramp/bollards/luminaires stay within 8.5 m of door
    doors = [c for c in added if c.get("category") == "doors"]
    assert len(doors) == 1
    dx, dy, _ = ((doors[0].get("transform") or {}).get("position") or [0.0, 0.0, 0.0])[:3]
    assert -9.0 <= dx <= -7.5 and abs(dy) <= 1.5, f"Door not snapped to Eye Atrium front hull: ({dx}, {dy})"

    for c in added:
        if c.get("category") in ("street_furniture", "lighting") or "ada_ramp" in str(c.get("id")):
            px, py, _ = ((c.get("transform") or {}).get("position") or [0.0, 0.0, 0.0])[:3]
            dist = math.hypot(px - dx, py - dy)
            assert dist <= 8.5, f"Site/approach part {c['id']} placed too far from entrance door ({dist:.2f} m)"

    # 3. Grout pad uses GROUT-BED-NS40 with concrete material & IFCDISCRETEACCESSORY/SHIM
    grouts = [c for c in added if c.get("category") == "grout_pad"]
    assert len(grouts) > 0
    for g in grouts:
        assert _extract_catalog_variant(g) == ("str_conn_baseplate", "GROUT-BED-NS40")
        assert g["material"]["family"] == "concrete"
        assert g["universal"]["ifc"]["entity"] == "IFCDISCRETEACCESSORY"
        assert g["universal"]["ifc"]["predefined_type"] == "SHIM"

    # 4. Anchor bolts carry IS 800 Cl. 10.3 FEA design_check telemetry
    bolts = [c for c in added if c.get("category") == "anchor_bolts"]
    assert len(bolts) > 0
    assert all("design_check" in (b.get("metadata") or {}) for b in bolts)
    assert any((b["metadata"]["design_check"].get("source") == "FEA_REACTIONS") for b in bolts)

    # 5. Curved shell_grid CAD mesh enrichment (mullions, standing-seam ribs, louver blades > bare shell vertices)
    from app.services.design.cad_geometry_engine import build_cad_universal_mesh
    from app.services.design.native_catalog import grid_solid
    import numpy as np

    glaz_shell = next(c for c in base if _extract_catalog_variant(c)[0] == "arch_curtain_wall" and c["universal"]["geometry"].get("shell_grid"))
    roof_shell = next(c for c in base if _extract_catalog_variant(c)[0] == "arch_roofing_waterproof" and c["universal"]["geometry"].get("shell_grid"))
    louv_shell = next(c for c in base if _extract_catalog_variant(c)[0] == "arch_cladding_louvers" and c["universal"]["geometry"].get("shell_grid"))
    for sh_comp in (glaz_shell, roof_shell, louv_shell):
        mesh = build_cad_universal_mesh(sh_comp, sections=12, detailed=True, strict=True)
        assert mesh is not None and len(mesh.vertices) > 40 and len(mesh.faces) > 60

    # 6. Backend LAYER_SPECS <-> Frontend TIER_BY_LAYER parity
    fe_ts = (Path(__file__).resolve().parents[2] / "frontend" / "lib" / "component-presentation.ts").read_text(encoding="utf-8")
    block_m = re.search(r"const TIER_BY_LAYER:\s*Record<string,\s*EngineeringTier>\s*=\s*\{([^}]+)\}", fe_ts)
    assert block_m is not None
    fe_map = dict(re.findall(r"([a-zA-Z0-9_]+)\s*:\s*\"([a-z_]+)\"", block_m.group(1)))
    assert len(fe_map) >= 35
    for k, fe_tier in fe_map.items():
        if k in LAYER_SPECS:
            assert LAYER_SPECS[k].tier == fe_tier, f"Tier mismatch on '{k}': backend={LAYER_SPECS[k].tier} vs frontend={fe_tier}"
