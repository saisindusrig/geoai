"""Regression & Acceptance Suite for Extreme Multi-Zone Mega-Projects, Clarification Triage & Project 62 Fixes."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.db.models import Project, User
from app.domain.universal_blueprint import (
    BlueprintMember,
    BlueprintNode,
    UniversalStructureBlueprint,
)
from app.services.assistant import site_tools
from app.services.assistant.drawing_brief import (
    DetectedProjectZone,
    DrawingInterpretationBrief,
    classify_drawing_engine_and_complexity,
    format_drawing_brief_for_prompt,
)
from app.services.design.bim_qa_gate import evaluate_pre_save_bim_qa
from app.services.design.engineering_verification_loop import run_blueprint_fea
from app.services.design.mega_project_composer import (
    MegaProjectSpec,
    MegaProjectZoneSpec,
    persist_mega_project,
    preview_mega_project,
)
from app.services.design.structure_assembly_catalog import (
    build_master_structure_catalog,
    generate_master_structure,
)
from app.services.design.universal_blueprint_compiler import compile_universal_blueprint


def test_multimodal_drawing_triage_distinguishes_unscaled_bridge_photo_from_dimensioned_pavilion():
    # 1. Project 62 style aerial bridge photo (unscaled, multi-system harbor crossing)
    bridge_photo_brief = DrawingInterpretationBrief(
        drawing_ref="images.jpg",
        project_title="Twin-Pylon Harbor Cable-Stayed Crossing & Promenade",
        structural_typology="Twin-pylon cable-stayed highway bridge with curved pedestrian boardwalk and approach viaducts",
        structural_system="Composite box girder with A-frame pylons, fan stay cables, and marine pier protection",
        dimension_confidence="CONCEPT_ASSUMPTION",
        detected_zones=[
            DetectedProjectZone(
                zone_id="main_bridge",
                label="Twin-Pylon Cable-Stayed Main Bridge",
                category_hint="bridge",
                recommended_engine="master_structure",
                master_registry_hint="cable-stayed bridge",
                estimated_span_or_size_m=400.0,
            ),
            DetectedProjectZone(
                zone_id="approach_viaduct",
                label="Curved Pedestrian Promenade & Approach Viaduct",
                category_hint="bridge",
                recommended_engine="master_structure",
                master_registry_hint="highway viaduct",
                estimated_span_or_size_m=180.0,
            ),
        ],
    )
    triage_photo = classify_drawing_engine_and_complexity(bridge_photo_brief, parcel_max_span_m=120.0)
    assert triage_photo["source_media_type"] == "photo_or_render"
    assert triage_photo["project_complexity"] == "extreme_mega_project"
    assert triage_photo["recommended_engine"] == "federated_mega_project"
    assert triage_photo["ambiguity_level"] == "high_ambiguity_needs_clarification"
    assert len(triage_photo["ambiguity_reasons"]) >= 2

    prompt_txt = format_drawing_brief_for_prompt(bridge_photo_brief.model_dump(mode="json"))
    assert "federated_mega_project" in prompt_txt
    assert "compose_mega_project" in prompt_txt

    # 2. Single cable-stayed bridge concept routes to Master Catalog (NEVER UniversalStructureBlueprint stick diagram)
    single_bridge = {
        "project_title": "River Crossing Bridge",
        "structural_typology": "Cable-stayed highway bridge",
        "dimension_confidence": "MIXED",
        "dimensions_m": {"length_m": 240.0, "width_m": 16.0},
    }
    triage_single_br = classify_drawing_engine_and_complexity(single_bridge)
    assert triage_single_br["recommended_engine"] == "master_structure"
    assert triage_single_br["master_structure_hint"] == "cable-stayed bridge"

    # 3. Dimensioned Feline Pavilion S-101 CAD sheet stays clear & bespoke_architectural
    pavilion_cad = {
        "drawing_ref": "S-101.png",
        "project_title": "Feline Biomimetic Cultural Pavilion",
        "structural_typology": "Ovoid parabolic steel arch shell with Eye Atrium and Ear Skylights",
        "footprint_shape": "ovoid",
        "dimension_confidence": "DRAWING_ANNOTATED",
        "dimensions_m": {"length_m": 14.0, "width_m": 10.5, "ridge_height_m": 9.5},
        "schedule_items": [{"sku_or_label": "CHS 250x12", "catalog_id": "str_steel_hollow_section", "quantity": 6}],
    }
    triage_pav = classify_drawing_engine_and_complexity(pavilion_cad, parcel_max_span_m=45.0)
    assert triage_pav["source_media_type"] == "dimensioned_drawing"
    assert triage_pav["ambiguity_level"] == "clear"
    assert triage_pav["project_complexity"] == "bespoke_architectural"
    assert triage_pav["recommended_engine"] == "universal_blueprint"


def test_project62_compiler_fixes_no_14m_cables_real_bridge_deck_and_zero_office_parts_on_bridge():
    # Reconstruct Project 62's Transport Catalog cable-stayed bridge blueprint
    bp = UniversalStructureBlueprint(
        title="Twin Pylon Sculptural Cable-Stayed Bridge",
        concept_summary="Cable-stayed bridge with composite box girder deck, A-frame pylons, and HDPE stay cables.",
        structural_system="Cable-Stayed Bridge",
        nodes=[
            BlueprintNode(id="d0", xyz_m=(0.0, 0.0, 12.0), restraint="pinned"),
            BlueprintNode(id="d1", xyz_m=(40.0, 0.0, 12.0), restraint="none"),
            BlueprintNode(id="d2", xyz_m=(80.0, 0.0, 12.0), restraint="pinned"),
            BlueprintNode(id="p_base_l", xyz_m=(40.0, -7.0, 0.0), restraint="fixed"),
            BlueprintNode(id="p_base_r", xyz_m=(40.0, 7.0, 0.0), restraint="fixed"),
            BlueprintNode(id="p_top", xyz_m=(40.0, 0.0, 36.0), restraint="none"),
        ],
        members=[
            BlueprintMember(id="deck_1", node_i="d0", node_j="d1", role="beam", catalog_id="tr.bridge.box_girder", variant_id="BOX-COMP-50M"),
            BlueprintMember(id="deck_2", node_i="d1", node_j="d2", role="beam", catalog_id="tr.bridge.box_girder", variant_id="BOX-COMP-50M"),
            BlueprintMember(id="pylon_l", node_i="p_base_l", node_j="p_top", role="column", catalog_id="tr.bridge.cable_stay_pylon", variant_id="PYLON-AFRAME-45M"),
            BlueprintMember(id="pylon_r", node_i="p_base_r", node_j="p_top", role="column", catalog_id="tr.bridge.cable_stay_pylon", variant_id="PYLON-AFRAME-45M"),
            BlueprintMember(id="pylon_strut_l", node_i="p_base_l", node_j="d1", role="strut", catalog_id="str_rcc_beam", variant_id="RCC-BM-300X600"),
            BlueprintMember(id="pylon_strut_r", node_i="p_base_r", node_j="d1", role="strut", catalog_id="str_rcc_beam", variant_id="RCC-BM-300X600"),
            BlueprintMember(id="stay_1", node_i="d0", node_j="p_top", role="cable", catalog_id="tr.bridge.cable_stay_pylon", variant_id="STAY-61S-HDPE"),
            BlueprintMember(id="stay_2", node_i="d2", node_j="p_top", role="cable", catalog_id="tr.bridge.cable_stay_pylon", variant_id="STAY-61S-HDPE"),
        ],
    )
    compiled = compile_universal_blueprint(bp, include_subsystems=True)
    assert compiled["detailing"]["typology"] == "bridge"

    by_id = {c["id"]: c for c in compiled["components"]}
    stay = next(c for cid, c in by_id.items() if cid.endswith("_m_stay_1"))
    deck = next(c for cid, c in by_id.items() if cid.endswith("_m_deck_1"))

    # 1. Stay cable diameter must be <= 0.30 m (200 mm), NEVER 14.0 m PTFE-CANOPY-14X14!
    stay_size = stay["geometry"]["size"]
    assert max(float(stay_size[0]), float(stay_size[1])) <= 0.30, f"Cable inflated to {stay_size}!"
    assert stay["universal"]["identity"]["variant"] == "STAY-CABLE-36MM"

    # 2. Bridge box girder deck must retain >= 8.0 m width (14 m BOX-COMP-50M), NEVER 0.14 m ISMB-300!
    deck_w = max(float(deck["geometry"]["size"][0]), float((deck["universal"]["geometry"].get("width_mm") or 0) / 1000.0))
    assert deck_w >= 8.0, f"Bridge deck shrank to {deck['geometry']['size']}!"

    # 3. Typology-aware detailer emits ZERO indoor building parts on a bridge
    forbidden_on_bridge = {"doors", "floor_finish", "ceiling_finish", "mep_hvac", "mep_fire", "mep_plumbing", "stairs"}
    lod_cats = {c.get("category") for c in compiled["components"] if ":lod:" in str(c.get("id"))}
    assert lod_cats.isdisjoint(forbidden_on_bridge), f"Bridge received indoor building parts: {lod_cats & forbidden_on_bridge}"


def test_master_catalog_cable_stayed_box_girder_keeps_pylons_and_dense_stay_fans():
    cat = build_master_structure_catalog()
    cs_items = [it for it in cat["items"] if it["category_number"] == 6 and "cable-stayed" in it["label"].lower()]
    assert len(cs_items) >= 1
    gen = generate_master_structure(cs_items[0]["registry_id"], {"length_m": 240.0, "span_length_m": 80.0, "deck_width_m": 16.0})
    comps = gen["components"]
    cables = [c for c in comps if c.get("category") == "cables"]
    pylons = [c for c in comps if "pylon" in str(c.get("id", "")).lower()]
    assert len(pylons) >= 2
    assert len(cables) >= 24, f"Expected dense fan stay cables, got {len(cables)}"


def test_large_360_node_3d_frame_solves_via_sparse_lu_fea():
    # 6 x 6 plan grid x 10 levels = 360 nodes (> old 240 limit, > 720 free DOFs -> triggers sparse LU solver)
    nodes: list[BlueprintNode] = []
    members: list[BlueprintMember] = []
    nx, ny, nz = 6, 6, 10
    for iz in range(nz):
        for iy in range(ny):
            for ix in range(nx):
                nid = f"n_{ix}_{iy}_{iz}"
                nodes.append(
                    BlueprintNode(
                        id=nid,
                        xyz_m=(ix * 6.0, iy * 6.0, iz * 3.5),
                        restraint="fixed" if iz == 0 else "none",
                        point_load_kn=(2.0 if iz == nz - 1 else 0.0, 0.0, -15.0 if iz > 0 else 0.0),
                    )
                )
                if iz > 0:
                    members.append(
                        BlueprintMember(
                            id=f"c_{ix}_{iy}_{iz}",
                            node_i=f"n_{ix}_{iy}_{iz - 1}",
                            node_j=nid,
                            role="column",
                            catalog_id="str_rcc_column",
                            variant_id="RCC-COL-600X600",
                        )
                    )
                if iz > 0 and ix > 0:
                    members.append(
                        BlueprintMember(
                            id=f"bx_{ix}_{iy}_{iz}",
                            node_i=f"n_{ix - 1}_{iy}_{iz}",
                            node_j=nid,
                            role="beam",
                            catalog_id="str_rcc_beam",
                            variant_id="RCC-BM-300X600",
                        )
                    )
                if iz > 0 and iy > 0:
                    members.append(
                        BlueprintMember(
                            id=f"by_{ix}_{iy}_{iz}",
                            node_i=f"n_{ix}_{iy - 1}_{iz}",
                            node_j=nid,
                            role="beam",
                            catalog_id="str_rcc_beam",
                            variant_id="RCC-BM-300X600",
                        )
                    )

    assert len(nodes) == 360
    assert len(members) == 864
    bp = UniversalStructureBlueprint(
        title="10-Storey 360-Node Large Structural Grid",
        concept_summary="High-capacity 360-node 3D moment frame verifying sparse LU FEA scalability.",
        nodes=nodes,
        members=members,
    )
    compiled = compile_universal_blueprint(bp, include_subsystems=False)
    fea = run_blueprint_fea(bp, compiled)
    assert fea["singular"] is False
    assert fea["equilibrium_proof"]["verified"] is True


def test_clarification_plan_catastrophic_fea_block_and_federated_mega_project(db_session):
    # 1. Read-only run_structural_check is no longer trapped in REVIEW_REQUIRED
    assert "run_structural_check" not in site_tools.REVIEW_REQUIRED
    assert "compose_mega_project" in site_tools.REVIEW_REQUIRED

    owner = User(name="Mega Arch", email="mega-arch@struvocivil.test", role="admin", plan="admin")
    db_session.add(owner)
    db_session.flush()
    proj = Project(
        user_id=owner.id,
        name="Harbor Mega Crossing",
        project_type="bridge",
        units="metric",
        center_lat=19.0760,
        center_lng=72.8777,
    )
    db_session.add(proj)
    db_session.commit()
    req = SimpleNamespace(
        page=f"/projects/{proj.id}/workspace",
        project_id=proj.id,
        revision_id=None,
        selected_ids=[],
        dirty=False,
        request_id="req-mega-1",
    )

    # 2. ask_engineering_clarification tool
    clar = site_tools.execute(
        "ask_engineering_clarification",
        {
            "project_id": proj.id,
            "title": "Harbor Cable-Stayed Crossing Scope & Span",
            "context_summary": "Uploaded aerial photo shows a twin-pylon cable-stayed bridge with lower walkway and approach viaducts.",
            "detected_ambiguities": ["Unscaled aerial photograph", "4 distinct civil sub-structures visible"],
            "questions": [
                {
                    "id": "scope",
                    "question": "Which zones should be modeled in 3D?",
                    "options": ["Full Multi-Zone Crossing (Bridge + Viaduct + Control Pavilion)", "Main Cable-Stayed Span Only"],
                    "recommended_index": 0,
                }
            ],
        },
        db_session,
        owner.id,
        req,
    )
    assert clar["kind"] == "engineering_clarification"
    assert len(clar["questions"]) == 1
    assert clar["clarificationId"]

    # 3. Multi-zone propose_engineering_plan generates compose_mega_project approvePrompt
    plan = site_tools.execute(
        "propose_engineering_plan",
        {
            "project_id": proj.id,
            "title": "Federated Harbor Crossing Plan",
            "project_brief": "Coordinated cable-stayed bridge + approach corridor + control building.",
            "complexity_tier": "extreme_mega_project",
            "execution_engine": "federated_mega_project",
            "zones": [
                {"zone_id": "z1", "title": "Main Cable-Stayed Bridge", "engine": "master_structure", "registry_or_assembly_hint": "cable-stayed bridge"},
                {"zone_id": "z2", "title": "Operations Control Building", "engine": "master_structure", "registry_or_assembly_hint": "commercial office"},
            ],
            "morphology_decomposition": ["Zone 1: Main Cable-Stayed Bridge", "Zone 2: Control Building"],
            "structural_system": "Federated Multi-Zone Civil Complex",
            "load_path": ["Deck & Floors", "Pylons & Columns", "Pile Caps & Bored Piles"],
            "universal_components": [{"role": "Stay cables", "catalog_id": "tr.bridge.cable_stay_pylon", "variant_id": "STAY-37S-HDPE"}],
        },
        db_session,
        owner.id,
        req,
    )
    assert plan["executionEngine"] == "federated_mega_project"
    assert "compose_mega_project" in plan["approvePrompt"]

    # 4. Catastrophic FEA overstress (DCR >> 5.0) sets saveBlocked=True on synthesize_universal_structure proposal
    overloaded_bp = UniversalStructureBlueprint(
        title="Catastrophically Under-Sized 80m Span Beam",
        concept_summary="Intentional 80m unbraced toothpick span to verify catastrophic DCR > 5.0 save block.",
        nodes=[
            BlueprintNode(id="n1", xyz_m=(0.0, 0.0, 0.0), restraint="fixed"),
            BlueprintNode(id="n2", xyz_m=(80.0, 0.0, 0.0), restraint="fixed"),
        ],
        members=[
            BlueprintMember(
                id="m1",
                node_i="n1",
                node_j="n2",
                role="beam",
                catalog_id="str_steel_hollow_section",
                variant_id="CHS-114X5",
                load_udl_kn_m=250.0,
            )
        ],
    )
    prop_bad = site_tools.proposal(
        "synthesize_universal_structure",
        {"project_id": proj.id, "blueprint": overloaded_bp.model_dump(mode="json"), "max_auto_size_iterations": 1},
        db_session,
        owner.id,
        req,
    )
    assert prop_bad["saveBlocked"] is True
    assert any("Catastrophic member overstress" in r for r in prop_bad["saveBlockedReasons"])

    # 5. Federated Multi-Zone Mega-Project (Cable-Stayed Bridge + Operations Building) preview & persistence
    cat = build_master_structure_catalog()
    cs_id = next(it["registry_id"] for it in cat["items"] if it["category_number"] == 6 and "cable-stayed" in it["label"].lower())
    off_id = next(it["registry_id"] for it in cat["items"] if it["category_number"] == 2)
    mega_spec = MegaProjectSpec(
        project_title="Harbor Cable-Stayed Crossing & Control Complex",
        project_summary="Federated multi-zone infrastructure project.",
        zones=[
            MegaProjectZoneSpec(
                zone_id="main_bridge",
                title="Cable-Stayed Main Bridge",
                kind="master_structure",
                registry_id=cs_id,
                params={"length_m": 180.0, "span_length_m": 60.0, "deck_width_m": 14.0},
                origin_m=(0.0, 0.0, 0.0),
            ),
            MegaProjectZoneSpec(
                zone_id="control_bldg",
                title="Bridge Operations Control Building",
                kind="master_structure",
                registry_id=off_id,
                params={"floors": 2, "width_m": 16.0, "depth_m": 12.0},
                origin_m=(0.0, 45.0, 0.0),
            ),
        ],
    )
    prev = preview_mega_project(mega_spec)
    assert prev["saveBlocked"] is False
    assert prev["qaGate"]["passed"] is True
    assert prev["zoneCount"] == 2
    assert prev["componentCount"] >= 120

    persisted = persist_mega_project(db_session, proj, owner.id, mega_spec)
    assert persisted["kind"] == "mega_project_composed"
    assert persisted["revisionId"] is not None
    assert persisted["glbUrl"]
    assert persisted["zoneCount"] == 2


def test_mega_project_composer_enforces_capability_admission_on_both_zone_kinds():
    from app.domain.routing_errors import UnsupportedStructureTypeError
    from app.services.design.mega_project_composer import compile_mega_project

    # Promoted verified facilities (STRUC-05-021 Mining headframe + STRUC-13-004 LNG terminal) compose cleanly
    promoted = compile_mega_project(
        MegaProjectSpec(
            project_title="Port & Mining Export Complex",
            zones=[
                MegaProjectZoneSpec(
                    zone_id="z_mining",
                    title="Mining Headframe",
                    kind="master_structure",
                    registry_id="STRUC-05-021",
                    origin_m=(0.0, 0.0, 0.0),
                ),
                MegaProjectZoneSpec(
                    zone_id="z_lng",
                    title="LNG Marine Terminal",
                    kind="master_structure",
                    registry_id="STRUC-13-004",
                    origin_m=(80.0, 0.0, 0.0),
                ),
            ],
        )
    )
    assert promoted["qa_gate"]["passed"] is True
    assert promoted["zone_summaries"][0]["masterRegistryId"] == "STRUC-05-021"
    assert promoted["zone_summaries"][1]["masterRegistryId"] == "STRUC-13-004"
    assert promoted["zone_summaries"][0]["governance"]["compliance_claim_allowed"] is False

    # Composition-only, site-reference-only, unknown IDs, and invalid blueprint topologies fail closed
    for blocked_id in ("COMP-C08-004", "ASSET-lamp_post", "STRUC-99-999"):
        with pytest.raises(UnsupportedStructureTypeError):
            compile_mega_project(
                MegaProjectSpec(
                    project_title=f"Blocked {blocked_id}",
                    zones=[
                        MegaProjectZoneSpec(
                            zone_id="z_blocked",
                            title=f"Blocked {blocked_id}",
                            kind="master_structure",
                            registry_id=blocked_id,
                        )
                    ],
                )
            )

    invalid_bp = UniversalStructureBlueprint.model_construct(
        title="Disconnected Single-Node Blueprint",
        concept_summary="Zero members",
        nodes=[
            BlueprintNode(id="n1", xyz_m=(0.0, 0.0, 0.0), restraint="fixed"),
        ],
        members=[],
        parametric_assemblies=[],
    )
    with pytest.raises(UnsupportedStructureTypeError):
        compile_mega_project(
            MegaProjectSpec.model_construct(
                project_title="Invalid Blueprint Zone",
                project_summary="",
                jurisdiction="IN",
                soil_bearing_kpa=200.0,
                wind_speed_ms=39.0,
                seismic_zone="III",
                auto_separate_overlapping_zones=True,
                zones=[
                    MegaProjectZoneSpec.model_construct(
                        zone_id="z_invalid_bp",
                        title="Invalid Blueprint",
                        kind="universal_blueprint",
                        registry_id=None,
                        brief_text="",
                        params={},
                        blueprint=invalid_bp,
                        origin_m=(0.0, 0.0, 0.0),
                        yaw_deg=0.0,
                        fixed_origin=False,
                        allow_overlap_with_zone_ids=[],
                    )
                ],
            )
        )
