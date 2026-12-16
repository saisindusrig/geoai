"""Think-First Preliminary Engineering Design Brief generator."""

from __future__ import annotations

import math
import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.core.disclaimer import DISCLAIMER
from app.services.design.universal_spec import (
    ArchetypeLiteral,
    CustomModuleSpec,
    FoundationLiteral,
    LayerFlags,
    MaterialGradeSpec,
    SiteConstraintSummary,
    SpecDimensions,
    UniversalStructuralSpec,
    default_custom_modules_for_prompt,
    infer_archetype_from_text,
    map_archetype_to_project_type,
)
from app.services.design.semantic_intent import build_semantic_design_spec


class EngineeringDesignBrief(BaseModel):
    model_config = ConfigDict(extra="ignore")

    brief_version: str = "1.0"
    conceptual_only: bool = True
    disclaimer: str = DISCLAIMER
    project_id: int
    project_name: str
    archetype: ArchetypeLiteral
    structural_system_choice: dict[str, Any]
    site_summary: dict[str, Any]
    load_path: list[str]
    foundation_selection: dict[str, Any]
    preliminary_member_sizing: dict[str, str]
    material_system: dict[str, Any]
    layer_plan: list[str]
    assumptions_and_limits: list[str]
    design_spec: UniversalStructuralSpec


def _extract_floors_from_text(text: str) -> int | None:
    match = re.search(r"(\d+)\s*[-\s]?(?:story|storey|stories|storeys|floor|floors)", text.lower())
    if match:
        return max(1, min(60, int(match.group(1))))
    return None


def _choose_foundation(
    *,
    explicit_foundation: str | None,
    archetype: ArchetypeLiteral,
    site_constraints: dict[str, Any],
    floors: int,
    area_sqm: float,
    prompt_notes: str,
) -> tuple[FoundationLiteral, float, str]:
    text = (prompt_notes or "").lower()
    if explicit_foundation in ("pile_group", "stepped_footing", "raft", "abutment_spread", "strip_footing"):
        depth = 10.0 if explicit_foundation == "pile_group" else 3.0 if explicit_foundation == "raft" else 2.2
        return explicit_foundation, depth, f"Explicitly requested {explicit_foundation.replace('_', ' ')} foundation system."
    if "pile" in text:
        return "pile_group", 12.0, "Pile group with reinforced pile caps selected per design brief / channel scour protection."
    if "raft" in text or "mat foundation" in text:
        return "raft", 2.6, "Reinforced mat/raft foundation selected to distribute column and core loads uniformly."
    if site_constraints.get("hasWaterwayCrossing") or float(site_constraints.get("maxFillHeightM") or 0.0) > 2.5:
        return "pile_group", 12.0, "Deep bored pile group with pile caps recommended for waterway scour and elevated approach load transfer."
    if archetype in ("building_rcc_frame", "building_steel_frame") and (floors >= 5 or area_sqm >= 700.0):
        return "raft", 2.6, f"Thickened RCC raft foundation recommended for {floors}-story gravity and lateral core demand."
    if archetype in ("retaining_wall", "box_culvert"):
        return "strip_footing", 2.0, "Continuous strip/base slab footing recommended along longitudinal earth/hydraulic wall."
    if archetype in ("bridge_cable_stayed", "bridge_arch", "bridge_box_girder", "bridge_truss"):
        return "pile_group", 11.0, "Deep pile group under heavy pier/pylon bents recommended for long-span bridge reactions."
    return "stepped_footing", 2.5, "Stepped isolated pad footings on compacted PCC blinding pad recommended for conceptual sizing."


def _superstructure_meta(archetype: ArchetypeLiteral, explicit_super: str | None, prompt_notes: str) -> tuple[str, str, str]:
    text = (prompt_notes or "").lower()
    mapping: dict[ArchetypeLiteral, tuple[str, str, str]] = {
        "bridge_box_girder": (
            "prestressed_rcc_box_girder",
            "rcc_deck_asphalt",
            "Single/twin-cell post-tensioned box girder provides high torsional stiffness and clean spans over crossings.",
        ),
        "bridge_i_girder": (
            "composite_steel_i_girder",
            "rcc_deck_asphalt",
            "Multi-girder composite deck maximizes prefabrication speed across straight or gently curved alignments.",
        ),
        "bridge_truss": (
            "warren_steel_truss",
            "rcc_deck_asphalt",
            "Open steel Warren truss carries heavy mid-span bending efficiently while keeping structural self-weight low.",
        ),
        "bridge_cable_stayed": (
            "cable_stayed_pylon_deck",
            "rcc_deck_asphalt",
            "A-frame / H-frame towers with harp/fan stay cables enable long obstacle-free clear spans.",
        ),
        "bridge_arch": (
            "tied_steel_arch_deck",
            "rcc_deck_asphalt",
            "Twin parabolic arch ribs with vertical hangers carry main crossing loads in compression.",
        ),
        "flyover_viaduct": (
            "multi_span_viaduct_girder",
            "rcc_deck_asphalt",
            "Elevated viaduct bents with continuous approach ramps maintain urban grade separation.",
        ),
        "building_rcc_frame": (
            "rcc_moment_frame_shear_core",
            "rcc_flat_roof",
            "Reinforced concrete beam-column moment frame coupled with central lift/stair shear core resists gravity and lateral loads.",
        ),
        "building_steel_frame": (
            "steel_moment_braced_frame",
            "composite_metal_deck_roof",
            "Structural steel H-column and I-beam frame with concentric bracing reduces dead load and speeds erection.",
        ),
        "industrial_truss_shed": (
            "portal_steel_pratt_truss",
            "standing_seam_truss_roof",
            "Wide-bay steel portal columns supporting pitched Pratt roof trusses and purlins keep the floor bay column-free.",
        ),
        "box_culvert": (
            "reinforced_multi_cell_culvert",
            "earth_cushion_road_deck",
            "Closed reinforced concrete box cells transfer overburden and live traffic loads evenly to base slab.",
        ),
        "retaining_wall": (
            "cantilever_rcc_retaining_wall",
            "coping_barrier_crest",
            "Cantilever RCC stem with heel/toe base slab and counterfort ribs retains differential earth levels.",
        ),
        "water_tank": (
            "elevated_intze_or_cylindrical_tank",
            "domed_rcc_roof",
            "Cylindrical containment wall on braced staging columns/raft distributes hydrostatic hoop tension evenly.",
        ),
        "road_corridor": (
            "flexible_bituminous_corridor",
            "wmm_asphalt_shoulders",
            "Layered subgrade, granular base (WMM), bituminous wearing course, kerbs, and drainage channels.",
        ),
        "pipeline_corridor": (
            "trench_bedded_conduit",
            "backfilled_service_corridor",
            "Granular pipe bedding, thrust collars, inspection manholes, and compacted trench backfill.",
        ),
        "custom_parametric": (
            "hybrid_multi_module_assembly",
            "custom_canopy_or_deck" if "canopy" in text else "hybrid_multi_module_deck",
            "Composable multi-module parametric structural assembly tailored to the requested hybrid geometry.",
        ),
    }
    system, deck_type, rationale = mapping[archetype]
    if explicit_super:
        system = explicit_super
    return system, deck_type, rationale


def build_engineering_brief(
    project: Any,
    *,
    site_constraints: dict[str, Any] | None = None,
    prompt_notes: str = "",
    structure_type: str | None = None,
    archetype: ArchetypeLiteral | None = None,
    foundation_type: FoundationLiteral | None = None,
    superstructure_system: str | None = None,
    roof_or_deck_type: str | None = None,
    overrides: dict[str, Any] | None = None,
    custom_modules: list[dict[str, Any]] | None = None,
) -> EngineeringDesignBrief:
    """Think through site geometry, crossings, load path, foundations, and sizing before 3D compilation."""
    overrides = overrides or {}
    site = site_constraints or {}
    has_alignment = bool(getattr(project, "alignment_geojson", None)) or float(site.get("alignmentLengthM") or 0) > 0
    resolved_archetype: ArchetypeLiteral = archetype or infer_archetype_from_text(
        prompt_notes,
        structure_type=structure_type or getattr(project, "project_type", None),
        has_alignment=has_alignment,
    )
    resolved_project_type = map_archetype_to_project_type(
        resolved_archetype,
        structure_type or getattr(project, "project_type", None),
        has_alignment=has_alignment,
    )

    length_m = float(overrides.get("length_m") or site.get("alignmentLengthM") or (150.0 if has_alignment else 28.0))
    area_sqm = float(site.get("boundaryAreaSqm") or (length_m * 14.0 if has_alignment else 900.0))
    floors = int(overrides.get("floors") or _extract_floors_from_text(prompt_notes) or (6 if "building" in resolved_archetype else 1))
    floor_h = float(overrides.get("floor_height_m") or (3.6 if resolved_archetype == "building_steel_frame" else 3.4))
    width_m = float(
        overrides.get("deck_width_m")
        or overrides.get("width_m")
        or (24.0 if resolved_archetype in ("building_rcc_frame", "building_steel_frame", "industrial_truss_shed") else 12.5)
    )
    depth_m = float(overrides.get("depth_m") or (max(16.0, round(area_sqm / max(width_m, 12.0), 1)) if "building" in resolved_archetype or resolved_archetype == "industrial_truss_shed" else width_m))
    if "building" in resolved_archetype and not overrides.get("width_m") and not overrides.get("deck_width_m"):
        arch_env = ((site.get("architecturalAnalysis") or {}).get("coreElements") or {}).get("buildableEnvelope") or {}
        if arch_env.get("inscribedMaxWidthM") and arch_env.get("inscribedMaxDepthM"):
            width_m = round(max(8.0, min(80.0, float(arch_env["inscribedMaxWidthM"]) * 0.94)), 1)
            depth_m = round(max(8.0, min(80.0, float(arch_env["inscribedMaxDepthM"]) * 0.92)), 1)
        else:
            from app.services.assistant.site_intelligence import parcel_metrics_from_geojson
            parcel = parcel_metrics_from_geojson(getattr(project, "boundary_geojson", None))
            if parcel:
                width_m = round(max(12.0, min(80.0, parcel["widthM"] * 0.78)), 1)
                depth_m = round(max(12.0, min(80.0, parcel["depthM"] * 0.78)), 1)
            else:
                side = round(max(16.0, min(60.0, math.sqrt(max(area_sqm * 0.65, 400.0)))), 1)
                width_m = side
                depth_m = side

    clearance_m = float(
        overrides.get("clearance_m")
        or max(
            float(site.get("recommendedMinClearanceM") or 0.0),
            6.5 if "bridge" in resolved_archetype or resolved_archetype == "flyover_viaduct" else 0.0,
        )
    )
    span_length_m = float(
        overrides.get("pier_spacing_m")
        or overrides.get("span_length_m")
        or (42.0 if resolved_archetype == "bridge_box_girder" else 65.0 if resolved_archetype in ("bridge_cable_stayed", "bridge_arch") else 32.0)
    )
    span_count = int(overrides.get("span_count") or max(2, min(40, round(length_m / max(span_length_m, 12.0)))))
    span_length_m = round(length_m / max(1, span_count), 2)
    girder_count = int(overrides.get("girder_count") or (2 if resolved_archetype == "bridge_box_girder" else (4 if width_m >= 10.0 else 3)))

    selected_foundation, foundation_depth_m, foundation_rationale = _choose_foundation(
        explicit_foundation=foundation_type,
        archetype=resolved_archetype,
        site_constraints=site,
        floors=floors,
        area_sqm=width_m * depth_m,
        prompt_notes=prompt_notes,
    )
    system, default_deck_type, system_rationale = _superstructure_meta(resolved_archetype, superstructure_system, prompt_notes)
    resolved_deck_type = roof_or_deck_type or default_deck_type

    is_building = resolved_archetype in ("building_rcc_frame", "building_steel_frame", "industrial_truss_shed")
    if is_building and not overrides.get("length_m"):
        length_m = round(max(width_m, depth_m), 2)
    height_m = round(floors * floor_h, 2) if is_building else round(clearance_m + 2.2, 2)
    concrete_grade = (
        "M45"
        if resolved_archetype == "bridge_cable_stayed"
        else "M40"
        if resolved_archetype in ("bridge_box_girder", "bridge_arch") or (is_building and floors >= 10)
        else "M35"
        if "bridge" in resolved_archetype or resolved_archetype == "flyover_viaduct" or (is_building and floors >= 5)
        else "M30"
    )
    rebar_ratio = (
        180.0
        if resolved_archetype == "bridge_cable_stayed"
        else 165.0
        if "bridge" in resolved_archetype
        else 140.0
        if resolved_archetype == "building_rcc_frame" and floors >= 6
        else 130.0
        if resolved_archetype == "building_rcc_frame"
        else 85.0
    )
    pile_diameter_m = (
        1.5
        if resolved_archetype == "bridge_cable_stayed" or span_length_m >= 65.0
        else 1.2
        if "bridge" in resolved_archetype or resolved_archetype == "flyover_viaduct"
        else 0.85
        if is_building and floors >= 8
        else 0.75
    )
    piles_per_cap = (
        8
        if resolved_archetype == "bridge_cable_stayed" or (span_length_m >= 60.0 and width_m >= 16.0)
        else 6
        if ("bridge" in resolved_archetype or resolved_archetype == "flyover_viaduct") and (span_length_m >= 38.0 or width_m >= 14.0)
        else 4
    )

    resolved_modules: list[CustomModuleSpec] = []
    if custom_modules:
        for idx, raw_mod in enumerate(custom_modules):
            mod_payload = dict(raw_mod)
            mod_payload.setdefault("module_id", f"custom-module-{idx + 1}")
            mod_payload.setdefault("name", f"Custom module {idx + 1}")
            resolved_modules.append(CustomModuleSpec.model_validate(mod_payload))
    elif resolved_archetype == "custom_parametric":
        resolved_modules = default_custom_modules_for_prompt(prompt_notes, length_m, width_m)

    include_rebar = bool(overrides.get("include_rebar_detail", True))
    include_lighting = bool(overrides.get("include_lighting", True))
    include_shear_core = "shear core" in prompt_notes.lower() or (is_building and floors >= 3)

    parcel_bearing = 0.0
    if site.get("optimalSolarBearingDeg") is not None and "building" in resolved_archetype:
        parcel_bearing = float(site["optimalSolarBearingDeg"])
    elif getattr(project, "boundary_geojson", None) and "building" in resolved_archetype:
        from app.services.assistant.site_intelligence import parcel_metrics_from_geojson
        parcel_bearing = float((parcel_metrics_from_geojson(project.boundary_geojson) or {}).get("parcelBearingDeg") or 0.0)
    site_bearing_deg = float(overrides.get("site_bearing_deg") if overrides.get("site_bearing_deg") is not None else parcel_bearing)
    overrides = dict(overrides or {})
    notes_lc = (prompt_notes or "").lower()
    _sem = build_semantic_design_spec(
        prompt_notes=prompt_notes,
        overrides=overrides,
        site_constraints=site,
        structure_type=structure_type,
        project_type=resolved_project_type,
        archetype=archetype,
        has_alignment=has_alignment,
    )
    if not archetype and _sem.archetype and resolved_archetype in ("building_rcc_frame", "road_corridor") and _sem.archetype != resolved_archetype:
        if _sem.archetype in ("building_steel_frame", "industrial_truss_shed", "custom_parametric") or _sem.master_registry_id:
            resolved_archetype = _sem.archetype
            is_building = resolved_archetype in ("building_rcc_frame", "building_steel_frame", "industrial_truss_shed")
            resolved_project_type = _sem.structure_type or resolved_project_type
            system, resolved_deck_type, system_rationale = _superstructure_meta(
                resolved_archetype, overrides.get("superstructure_system"), roof_or_deck_type, prompt_notes
            )

    # Explicit prompt & parameter overrides are ALWAYS authoritative over site-derived envelope defaults
    _exp = set(_sem.explicit_overrides)
    if "floors" in _exp and "floors" in _sem.dimensions:
        floors = max(1, int(_sem.dimensions["floors"]))
    if "floor_height_m" in _exp and "floor_height_m" in _sem.dimensions:
        floor_h = float(_sem.dimensions["floor_height_m"])
    if "width_m" in _exp and "width_m" in _sem.dimensions:
        width_m = float(_sem.dimensions["width_m"])
    if "depth_m" in _exp and "depth_m" in _sem.dimensions:
        depth_m = float(_sem.dimensions["depth_m"])
    if "length_m" in _exp and "length_m" in _sem.dimensions:
        length_m = float(_sem.dimensions["length_m"])
    elif is_building and ("width_m" in _exp or "depth_m" in _exp or overrides.get("width_m") is not None):
        length_m = round(max(width_m, depth_m), 2)
    if "span_length_m" in _exp and "span_length_m" in _sem.dimensions:
        span_length_m = float(_sem.dimensions["span_length_m"])
        if not is_building and "length_m" not in _exp:
            length_m = round(span_length_m * span_count, 2)
    if "clearance_m" in _exp and "clearance_m" in _sem.dimensions:
        clearance_m = float(_sem.dimensions["clearance_m"])
    if "foundation_depth_m" in _exp and "foundation_depth_m" in _sem.dimensions:
        foundation_depth_m = float(_sem.dimensions["foundation_depth_m"])
    if "span_count" in _exp and "span_count" in _sem.dimensions:
        span_count = max(1, int(_sem.dimensions["span_count"]))
    if "girder_count" in _exp and "girder_count" in _sem.dimensions:
        girder_count = max(1, int(_sem.dimensions["girder_count"]))
    if "height_m" in _exp and "height_m" in _sem.dimensions:
        height_m = float(_sem.dimensions["height_m"])
    elif is_building:
        height_m = round(floors * floor_h, 2)
    if "foundation_type" in _exp and _sem.foundation_type in ("pile_group", "stepped_footing", "raft", "abutment_spread", "strip_footing"):
        selected_foundation = _sem.foundation_type

    concrete_grade = str(_sem.materials.get("concrete_grade") or concrete_grade)
    rebar_grade = str(_sem.materials.get("rebar_grade") or "Fe500")
    steel_grade = str(_sem.materials.get("structural_steel_grade") or "E350")
    massing_style = str(overrides.get("massing_style") or _sem.semantic_profile.massing_style or "rectangular")

    bay_x_m = float(overrides.get("bay_spacing_x_m") or overrides.get("bay_spacing_m") or _sem.dimensions.get("bay_spacing_x_m") or (12.0 if resolved_archetype == "industrial_truss_shed" else 6.0))
    bay_y_m = float(overrides.get("bay_spacing_y_m") or overrides.get("bay_spacing_m") or _sem.dimensions.get("bay_spacing_y_m") or (8.0 if resolved_archetype == "industrial_truss_shed" else 6.0))
    include_shear_core = "shear core" in notes_lc or (is_building and floors >= 3 and _sem.semantic_profile.structural_system != "peb_truss")

    spec = UniversalStructuralSpec(
        archetype=resolved_archetype,
        project_type=resolved_project_type,
        title=f"{getattr(project, 'name', 'Project')} — {resolved_archetype.replace('_', ' ').title()}",
        design_intent=prompt_notes or f"Site-aware {resolved_archetype.replace('_', ' ')} conceptual design",
        semantic_profile=_sem.semantic_profile,
        foundation_type=selected_foundation,
        superstructure_system=system,
        roof_or_deck_type=resolved_deck_type,
        dimensions=SpecDimensions(
            length_m=round(length_m, 2),
            width_m=round(width_m, 2),
            depth_m=round(depth_m, 2),
            height_m=height_m,
            clearance_m=round(clearance_m, 2),
            span_count=span_count,
            span_length_m=span_length_m,
            girder_count=girder_count,
            floors=floors,
            floor_height_m=floor_h,
            bay_spacing_x_m=bay_x_m,
            bay_spacing_y_m=bay_y_m,
            foundation_depth_m=foundation_depth_m,
            pile_diameter_m=pile_diameter_m,
            piles_per_cap=piles_per_cap,
            site_bearing_deg=site_bearing_deg,
            massing_style=massing_style,
        ),
        materials=MaterialGradeSpec(
            concrete_grade=concrete_grade,
            rebar_grade=rebar_grade,
            structural_steel_grade=steel_grade,
            rebar_ratio_kg_per_m3=rebar_ratio,
        ),
        layers=LayerFlags(
            include_rebar_detail=include_rebar,
            include_lighting=include_lighting,
            include_shear_core=include_shear_core,
            include_glazing=is_building,
            include_stairs=is_building and floors >= 2,
        ),
        site_constraints=SiteConstraintSummary(
            has_waterway_crossing=bool(site.get("hasWaterwayCrossing")),
            has_road_crossing=bool(site.get("hasRoadCrossing")),
            has_railway_crossing=bool(site.get("hasRailwayCrossing")),
            has_building_conflict=bool(site.get("hasBuildingConflict")),
            recommended_min_clearance_m=float(site.get("recommendedMinClearanceM") or clearance_m),
            relief_m=float(site.get("reliefM") or 0.0),
            slope_pct=site.get("slopePct"),
            grade_class=str(site.get("gradeClass") or "flat"),
            avoid_stations=list(site.get("avoidStations") or []),
            net_buildable_area_sqm=site.get("netBuildableAreaSqm"),
            optimal_solar_bearing_deg=site.get("optimalSolarBearingDeg"),
            slope_aspect_deg=site.get("slopeAspectDeg"),
            primary_frontage_side=site.get("primaryFrontageSide"),
            service_core_side=site.get("serviceCoreSide"),
            solar_shading_sides=list(site.get("solarShadingSides") or []),
            plinth_strategy=str(site.get("plinthStrategy") or "flat_pad"),
            mistakes_avoided=list(site.get("mistakesAvoided") or []),
        ),
        custom_modules=resolved_modules,
    )

    if is_building:
        load_path = [
            f"Roof & {floors} Floor Slabs (dead + live load) -> RCC/Steel Grid Beams",
            "Grid Beams & Transfer Girders -> Interior/Perimeter Columns + Central Shear Core" if include_shear_core else "Grid Beams -> Interior/Perimeter Columns",
            f"Columns & Shear Core -> Plinth Tie Beams -> {selected_foundation.replace('_', ' ').title()} (-{foundation_depth_m:.1f} m)",
            "Foundation & PCC M10 Blinding -> Bearing Stratum",
        ]
        sizing = {
            "footprint_m": f"{width_m:.1f} m x {depth_m:.1f} m ({floors} stories, total height {height_m:.1f} m)",
            "bay_grid": f"{spec.dimensions.bay_spacing_x_m:.1f} m x {spec.dimensions.bay_spacing_y_m:.1f} m conceptual column grid",
            "slab_thickness": "150–180 mm conceptual RCC floor slab (verify punching & deflection)",
            "beam_depth": f"Approx. {round(spec.dimensions.bay_spacing_x_m * 1000 / 12)} mm deep primary beams (~L/12)",
            "column_section": f"{'500x500 mm' if floors >= 5 else '400x400 mm'} conceptual columns" + (" + 300 mm shear core wall" if include_shear_core else ""),
            "foundation": f"{selected_foundation.replace('_', ' ')} at -{foundation_depth_m:.1f} m over 100 mm PCC blinding",
        }
    elif "bridge" in resolved_archetype or resolved_archetype == "flyover_viaduct":
        girder_depth = max(1.1, round(span_length_m / 20.0, 2))
        load_path = [
            "Traffic Live Load & Wearing Course -> Deck Slab with Cantilever Wings",
            f"Deck Slab -> {system.replace('_', ' ').title()} + Cross-Diaphragms -> Elastomeric/Pot Bearings",
            f"Bearings -> Hammerhead Pier Caps -> Tapered Piers & End Abutments",
            f"Piers & Abutments -> {selected_foundation.replace('_', ' ').title()} (-{foundation_depth_m:.1f} m) -> Bearing Stratum",
        ]
        sizing = {
            "alignment_spans": f"{span_count} spans @ ~{span_length_m:.1f} m avg (total {length_m:.1f} m, deck width {width_m:.1f} m)",
            "vertical_clearance": f"{clearance_m:.1f} m soffit clearance above datum/crossing",
            "superstructure_depth": f"Approx. {girder_depth:.2f} m girder depth (~L/20 conceptual ratio) + 250–450 mm deck slab",
            "piers_and_abutments": f"{max(0, span_count - 1)} intermediate pier bents + 2 end abutments with wingwalls",
            "foundation": f"{selected_foundation.replace('_', ' ')} (-{foundation_depth_m:.1f} m) with PCC blinding pad",
        }
    else:
        load_path = [
            "Service / Environmental Loads -> Primary Structural Shell & Framing",
            "Primary Framing -> Transfer Connections / Wall Stems",
            f"Substructure -> {selected_foundation.replace('_', ' ').title()} (-{foundation_depth_m:.1f} m) -> Bearing Stratum",
        ]
        sizing = {
            "overall_envelope": f"{length_m:.1f} m x {width_m:.1f} m x {height_m:.1f} m",
            "foundation": f"{selected_foundation.replace('_', ' ')} at -{foundation_depth_m:.1f} m",
        }

    layer_plan = [
        "1. Subsurface & Foundation (excavation, PCC blinding, piles/pile caps/footings/raft, plinth/abutments/wingwalls)",
        "2. Primary Structural Core (piers/columns, pier caps, bearings, shear core, girders/trusses/beams, diaphragms)",
        "3. Internal Structural Detail (conceptual rebar cages / PT ducts / gussets & base plates)" if include_rebar else "3. Internal Structural Detail (omitted by parameter)",
        "4. Decks & Slabs (deck/floor slabs, cantilevers, stairs/ramps, expansion joints)",
        "5. Outer Envelope & Civil Finishes (barriers, railings, wearing course, drainage, cladding/glazing/lighting)",
    ]

    assumptions = [
        "All dimensions, member depths, reinforcement ratios, and foundation depths are preliminary conceptual estimates.",
        "Geotechnical borehole capacity, seismic zone spectra, wind tunnel effects, and hydraulic scour require formal engineering investigation.",
        DISCLAIMER,
    ]
    if site.get("degraded"):
        assumptions.insert(0, f"Site context used fallback geometry synthesis ({site.get('fallbackReason', 'external GIS timed out')}); verify crossings and ground levels manually.")
    for conflict in _sem.conflicting_requirements:
        assumptions.append(f"[CONFLICT:{conflict['code']}] {conflict['message']} ({conflict['resolution']})")
    for unsup in _sem.unsupported_requirements:
        assumptions.append(f"[UNSUPPORTED] {unsup['requirement']}: {unsup['reason']}")

    return EngineeringDesignBrief(
        conceptual_only=True,
        disclaimer=DISCLAIMER,
        project_id=int(getattr(project, "id", 0) or 0),
        project_name=str(getattr(project, "name", "Project")),
        archetype=resolved_archetype,
        structural_system_choice={
            "archetype": resolved_archetype,
            "project_type": resolved_project_type,
            "superstructure_system": system,
            "roof_or_deck_type": resolved_deck_type,
            "massing_style": _sem.semantic_profile.massing_style,
            "roof_style": _sem.semantic_profile.roof_style,
            "facade_style": _sem.semantic_profile.facade_style,
            "structural_system": _sem.semantic_profile.structural_system,
            "include_mepf": _sem.semantic_profile.include_mepf,
            "requirements_report": _sem.requirements_report,
            "rationale": system_rationale,
        },
        site_summary={
            "has_alignment": has_alignment,
            "alignment_length_m": site.get("alignmentLengthM"),
            "boundary_area_sqm": site.get("boundaryAreaSqm"),
            "net_buildable_area_sqm": site.get("netBuildableAreaSqm"),
            "optimal_solar_bearing_deg": site.get("optimalSolarBearingDeg"),
            "primary_frontage_side": site.get("primaryFrontageSide"),
            "service_core_side": site.get("serviceCoreSide"),
            "plinth_strategy": site.get("plinthStrategy", "flat_pad"),
            "grade_class": site.get("gradeClass", "flat"),
            "relief_m": site.get("reliefM", 0.0),
            "slope_pct": site.get("slopePct"),
            "crossings": site.get("crossings", {}),
            "avoid_stations": site.get("avoidStations", []),
            "earthwork_strategy": site.get("earthworkStrategy", "Standard localized foundation pad grading."),
            "mistakes_avoided": site.get("mistakesAvoided", []),
            "degraded_fallback": bool(site.get("degraded", False)),
        },
        load_path=load_path,
        foundation_selection={
            "foundation_type": selected_foundation,
            "foundation_depth_m": foundation_depth_m,
            "rationale": foundation_rationale,
        },
        preliminary_member_sizing=sizing,
        material_system={
            "concrete_grade": concrete_grade,
            "rebar_grade": "Fe500",
            "structural_steel_grade": "E350",
            "conceptual_rebar_ratio_kg_m3": rebar_ratio,
        },
        layer_plan=layer_plan,
        assumptions_and_limits=assumptions,
        design_spec=spec,
    )
