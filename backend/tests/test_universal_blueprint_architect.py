"""Checkpoint A Test Suite — Universal Structure Blueprint, Analytical Benchmarks & Autonomous Auto-Sizing.

Covers:
1. Three independent analytical math benchmarks (< 1% error):
   - Cantilever beam tip deflection PL^3/(3EI) and fixed-end root moment PL
   - Parabolic arch horizontal thrust H = wL^2/(8f)
   - Overturning safety factor FS_ot = M_resisting / M_overturning
2. Test 1 — Cat-Like Biomimetic Cultural Pavilion end-to-end (FEA + Equilibrium + Rebar + GLB + IFC4)
3. Test 2 — Autonomous Self-Repair proof + Zero Soil-Tension Uplift Pile Switch + Cable Tension-Only Check
4. Test 3 — Disconnected / Floating Ear Rejection
5. Test 4 — 5-Typology Creative Stress Suite (Cat Pavilion, Twisted Diagrid Tower, Lotus Temple,
   Cantilevered Cliffside Villa, Asymmetric Parabolic Arch Footbridge)
"""

from __future__ import annotations

import math
import pytest

from app.domain.universal_blueprint import (
    BlueprintMember,
    BlueprintNode,
    BlueprintSubsystems,
    BlueprintSurface,
    PRELIMINARY_ENGINEERING_DISCLAIMER,
    UniversalStructureBlueprint,
)
from app.domain.universal_component import (
    UniversalGeometryMeta,
    compute_structural_section_properties,
)
from app.services.design.engineering_verification_loop import (
    compute_overturning_safety_factor,
    run_blueprint_fea,
    verify_and_optimize_blueprint,
)
from app.services.design.finalization_pipeline import validate_generated_glb
from app.services.design.universal_blueprint_compiler import compile_universal_blueprint
from app.services.exports.gltf_export import generate_glb
from app.services.exports.ifc_export import generate_ifc


# ---------------------------------------------------------------------------
# Reusable Blueprint Builders
# ---------------------------------------------------------------------------

def _build_cat_pavilion_blueprint(*, detach_left_ear: bool = False) -> UniversalStructureBlueprint:
    """Biomimetic Cat-Like Cultural Pavilion built strictly from Universal Library components."""
    nodes = [
        # 4 grounded paw supports (wide stable stance: X in [0, 12], Y in [-4.5, 4.5])
        BlueprintNode(id="paw_rl", xyz_m=(0.0, -4.0, 0.0), restraint="fixed", group="paws"),
        BlueprintNode(id="paw_rr", xyz_m=(0.0, 4.0, 0.0), restraint="fixed", group="paws"),
        BlueprintNode(id="paw_fl", xyz_m=(12.0, -4.0, 0.0), restraint="fixed", group="paws"),
        BlueprintNode(id="paw_fr", xyz_m=(12.0, 4.0, 0.0), restraint="fixed", group="paws"),
        # Rear haunch shoulders & spine
        BlueprintNode(id="haunch_l", xyz_m=(1.5, -3.4, 4.2), group="body"),
        BlueprintNode(id="haunch_r", xyz_m=(1.5, 3.4, 4.2), group="body"),
        BlueprintNode(id="spine_mid", xyz_m=(6.0, 0.0, 6.4), group="body"),
        # Front shoulders & neck ring
        BlueprintNode(id="shoulder_l", xyz_m=(10.5, -3.2, 4.4), group="body"),
        BlueprintNode(id="shoulder_r", xyz_m=(10.5, 3.2, 4.4), group="body"),
        BlueprintNode(id="neck_top", xyz_m=(11.5, 0.0, 5.8), group="head"),
        # Sculpted cat head frame (brow + snout)
        BlueprintNode(id="head_l", xyz_m=(13.6, -2.2, 5.2), group="head"),
        BlueprintNode(id="head_r", xyz_m=(13.6, 2.2, 5.2), group="head"),
        BlueprintNode(id="snout", xyz_m=(15.4, 0.0, 3.8), group="head"),
        # Pointed cat ears (right ear always connected; left ear optionally detached for Test 3)
        BlueprintNode(id="ear_r_apex", xyz_m=(12.6, 1.8, 7.8), group="ears"),
        BlueprintNode(id="ear_l_apex", xyz_m=(12.6, -1.8, 7.8), group="ears"),
        # Sweeping arched tail anchored back to rear haunches
        BlueprintNode(id="tail_mid", xyz_m=(-2.2, 0.0, 5.4), group="tail"),
        BlueprintNode(id="tail_tip", xyz_m=(-3.8, 0.0, 7.0), group="tail"),
    ]
    if detach_left_ear:
        nodes.extend(
            [
                BlueprintNode(id="ear_l_base_a", xyz_m=(11.5, -1.5, 6.2), group="ears"),
                BlueprintNode(id="ear_l_base_b", xyz_m=(13.4, -2.1, 5.6), group="ears"),
            ]
        )

    members = [
        # 4 battered RCC lower pedestal/paw legs -> produces code-profiled rebar cages!
        BlueprintMember(
            id="leg_rl", role="column", node_i="paw_rl", node_j="haunch_l",
            catalog_id="str_rcc_column", variant_id="RCC-COL-450X600", group="paws",
        ),
        BlueprintMember(
            id="leg_rr", role="column", node_i="paw_rr", node_j="haunch_r",
            catalog_id="str_rcc_column", variant_id="RCC-COL-450X600", group="paws",
        ),
        BlueprintMember(
            id="leg_fl", role="column", node_i="paw_fl", node_j="shoulder_l",
            catalog_id="str_rcc_column", variant_id="RCC-COL-450X600", group="paws",
        ),
        BlueprintMember(
            id="leg_fr", role="column", node_i="paw_fr", node_j="shoulder_r",
            catalog_id="str_rcc_column", variant_id="RCC-COL-450X600", group="paws",
        ),
        # Longitudinal side eaves & arched parabolic spine ribs
        BlueprintMember(
            id="eave_l", role="beam", node_i="haunch_l", node_j="shoulder_l",
            catalog_id="str_steel_i_section", variant_id="ISMB-300", group="body",
        ),
        BlueprintMember(
            id="eave_r", role="beam", node_i="haunch_r", node_j="shoulder_r",
            catalog_id="str_steel_i_section", variant_id="ISMB-300", group="body",
        ),
        BlueprintMember(
            id="rear_arch", role="arch_rib", node_i="haunch_l", node_j="haunch_r",
            catalog_id="str_steel_hollow_section", variant_id="RHS-200X100X6",
            curve_type="parabolic_arch", curve_rise_m=1.6, curve_segments=4, group="body",
        ),
        BlueprintMember(
            id="front_arch", role="arch_rib", node_i="shoulder_l", node_j="shoulder_r",
            catalog_id="str_steel_hollow_section", variant_id="RHS-200X100X6",
            curve_type="parabolic_arch", curve_rise_m=1.4, curve_segments=4, group="body",
        ),
        BlueprintMember(
            id="rib_rl_spine", role="arch_rib", node_i="haunch_l", node_j="spine_mid",
            catalog_id="str_steel_hollow_section", variant_id="RHS-200X100X6", group="body",
        ),
        BlueprintMember(
            id="rib_rr_spine", role="arch_rib", node_i="haunch_r", node_j="spine_mid",
            catalog_id="str_steel_hollow_section", variant_id="RHS-200X100X6", group="body",
        ),
        BlueprintMember(
            id="rib_fl_spine", role="arch_rib", node_i="shoulder_l", node_j="spine_mid",
            catalog_id="str_steel_hollow_section", variant_id="RHS-200X100X6", group="body",
        ),
        BlueprintMember(
            id="rib_fr_spine", role="arch_rib", node_i="shoulder_r", node_j="spine_mid",
            catalog_id="str_steel_hollow_section", variant_id="RHS-200X100X6", group="body",
        ),
        BlueprintMember(
            id="spine_to_neck", role="arch_rib", node_i="spine_mid", node_j="neck_top",
            catalog_id="str_steel_i_section", variant_id="ISMB-300", group="body",
        ),
        # Lateral bracing bays for stiffness
        BlueprintMember(
            id="brace_l", role="brace", node_i="paw_rl", node_j="shoulder_l",
            catalog_id="str_steel_hollow_section", variant_id="CHS-168X6",
            end_release_i="pinned", end_release_j="pinned", group="bracing",
        ),
        BlueprintMember(
            id="brace_r", role="brace", node_i="paw_rr", node_j="shoulder_r",
            catalog_id="str_steel_hollow_section", variant_id="CHS-168X6",
            end_release_i="pinned", end_release_j="pinned", group="bracing",
        ),
        # Head diagrid triangulated frame
        BlueprintMember(
            id="neck_l", role="diagrid", node_i="shoulder_l", node_j="neck_top",
            catalog_id="str_steel_hollow_section", variant_id="SHS-150X150X6", group="head",
        ),
        BlueprintMember(
            id="neck_r", role="diagrid", node_i="shoulder_r", node_j="neck_top",
            catalog_id="str_steel_hollow_section", variant_id="SHS-150X150X6", group="head",
        ),
        BlueprintMember(
            id="cheek_l", role="diagrid", node_i="shoulder_l", node_j="head_l",
            catalog_id="str_steel_hollow_section", variant_id="SHS-150X150X6", group="head",
        ),
        BlueprintMember(
            id="cheek_r", role="diagrid", node_i="shoulder_r", node_j="head_r",
            catalog_id="str_steel_hollow_section", variant_id="SHS-150X150X6", group="head",
        ),
        BlueprintMember(
            id="brow_l", role="diagrid", node_i="neck_top", node_j="head_l",
            catalog_id="str_steel_hollow_section", variant_id="SHS-150X150X6", group="head",
        ),
        BlueprintMember(
            id="brow_r", role="diagrid", node_i="neck_top", node_j="head_r",
            catalog_id="str_steel_hollow_section", variant_id="SHS-150X150X6", group="head",
        ),
        BlueprintMember(
            id="jaw_l", role="diagrid", node_i="head_l", node_j="snout",
            catalog_id="str_steel_hollow_section", variant_id="SHS-150X150X6", group="head",
        ),
        BlueprintMember(
            id="jaw_r", role="diagrid", node_i="head_r", node_j="snout",
            catalog_id="str_steel_hollow_section", variant_id="SHS-150X150X6", group="head",
        ),
        BlueprintMember(
            id="nose_bridge", role="diagrid", node_i="neck_top", node_j="snout",
            catalog_id="str_steel_hollow_section", variant_id="SHS-150X150X6", group="head",
        ),
        # Right cat ear tripod
        BlueprintMember(
            id="ear_r_1", role="strut", node_i="neck_top", node_j="ear_r_apex",
            catalog_id="str_steel_hollow_section", variant_id="CHS-168X6", group="ears",
        ),
        BlueprintMember(
            id="ear_r_2", role="strut", node_i="head_r", node_j="ear_r_apex",
            catalog_id="str_steel_hollow_section", variant_id="CHS-168X6", group="ears",
        ),
        BlueprintMember(
            id="ear_r_3", role="strut", node_i="shoulder_r", node_j="ear_r_apex",
            catalog_id="str_steel_hollow_section", variant_id="CHS-168X6", group="ears",
        ),
        # Sweeping tail anchored cleanly to both rear haunches
        BlueprintMember(
            id="tail_root_l", role="cantilever", node_i="haunch_l", node_j="tail_mid",
            catalog_id="str_steel_hollow_section", variant_id="RHS-200X100X6", group="tail",
        ),
        BlueprintMember(
            id="tail_root_r", role="cantilever", node_i="haunch_r", node_j="tail_mid",
            catalog_id="str_steel_hollow_section", variant_id="RHS-200X100X6", group="tail",
        ),
        BlueprintMember(
            id="tail_curl", role="cantilever", node_i="tail_mid", node_j="tail_tip",
            catalog_id="str_steel_hollow_section", variant_id="SHS-150X150X6",
            curve_type="cubic_bezier",
            curve_control_pts_m=[(-3.2, 0.0, 5.8), (-3.9, 0.0, 6.4)],
            curve_segments=4, group="tail",
        ),
    ]

    if detach_left_ear:
        # Floating left ear triangle — intentionally disconnected from head!
        members.extend(
            [
                BlueprintMember(
                    id="ear_l_floating_1", role="strut", node_i="ear_l_base_a", node_j="ear_l_apex",
                    catalog_id="str_steel_hollow_section", variant_id="CHS-168X6", group="ears",
                ),
                BlueprintMember(
                    id="ear_l_floating_2", role="strut", node_i="ear_l_base_b", node_j="ear_l_apex",
                    catalog_id="str_steel_hollow_section", variant_id="CHS-168X6", group="ears",
                ),
                BlueprintMember(
                    id="ear_l_floating_base", role="strut", node_i="ear_l_base_a", node_j="ear_l_base_b",
                    catalog_id="str_steel_hollow_section", variant_id="CHS-168X6", group="ears",
                ),
            ]
        )
    else:
        members.extend(
            [
                BlueprintMember(
                    id="ear_l_1", role="strut", node_i="neck_top", node_j="ear_l_apex",
                    catalog_id="str_steel_hollow_section", variant_id="CHS-168X6", group="ears",
                ),
                BlueprintMember(
                    id="ear_l_2", role="strut", node_i="head_l", node_j="ear_l_apex",
                    catalog_id="str_steel_hollow_section", variant_id="CHS-168X6", group="ears",
                ),
                BlueprintMember(
                    id="ear_l_3", role="strut", node_i="shoulder_l", node_j="ear_l_apex",
                    catalog_id="str_steel_hollow_section", variant_id="CHS-168X6", group="ears",
                ),
            ]
        )

    surfaces = [
        # Arched body shell skin
        BlueprintSurface(
            id="body_shell_l",
            kind="thin_shell",
            catalog_id="str_longspan_dome_shell",
            boundary_node_ids=["haunch_l", "shoulder_l", "neck_top", "spine_mid"],
            thickness_mm=90.0,
            curvature_rise_m=0.6,
            mesh_subdivisions=3,
            dead_load_kn_m2=0.8,
            live_load_kn_m2=0.75,
            wind_pressure_kn_m2=0.6,
            group="body_shell",
        ),
        BlueprintSurface(
            id="body_shell_r",
            kind="thin_shell",
            catalog_id="str_longspan_dome_shell",
            boundary_node_ids=["haunch_r", "shoulder_r", "neck_top", "spine_mid"],
            thickness_mm=90.0,
            curvature_rise_m=0.6,
            mesh_subdivisions=3,
            dead_load_kn_m2=0.8,
            live_load_kn_m2=0.75,
            wind_pressure_kn_m2=0.6,
            group="body_shell",
        ),
        # Triangular glazed cat-eye curtain walls on the head!
        BlueprintSurface(
            id="eye_glazing_l",
            kind="glazing_curtain",
            catalog_id="arch_curtain_wall",
            boundary_node_ids=["neck_top", "head_l", "snout"],
            thickness_mm=45.0,
            mesh_subdivisions=2,
            dead_load_kn_m2=0.45,
            live_load_kn_m2=0.0,
            wind_pressure_kn_m2=0.8,
            group="eyes",
        ),
        BlueprintSurface(
            id="eye_glazing_r",
            kind="glazing_curtain",
            catalog_id="arch_curtain_wall",
            boundary_node_ids=["neck_top", "head_r", "snout"],
            thickness_mm=45.0,
            mesh_subdivisions=2,
            dead_load_kn_m2=0.45,
            live_load_kn_m2=0.0,
            wind_pressure_kn_m2=0.8,
            group="eyes",
        ),
        # Triangular folded-plate right ear clerestory
        BlueprintSurface(
            id="ear_r_panel",
            kind="folded_plate",
            catalog_id="arch_cladding_louvers",
            boundary_node_ids=["neck_top", "head_r", "ear_r_apex"],
            thickness_mm=60.0,
            mesh_subdivisions=2,
            dead_load_kn_m2=0.35,
            live_load_kn_m2=0.0,
            wind_pressure_kn_m2=0.7,
            group="ears",
        ),
    ]
    if not detach_left_ear:
        surfaces.append(
            BlueprintSurface(
                id="ear_l_panel",
                kind="folded_plate",
                catalog_id="arch_cladding_louvers",
                boundary_node_ids=["neck_top", "head_l", "ear_l_apex"],
                thickness_mm=60.0,
                mesh_subdivisions=2,
                dead_load_kn_m2=0.35,
                live_load_kn_m2=0.0,
                wind_pressure_kn_m2=0.7,
                group="ears",
            )
        )

    return UniversalStructureBlueprint(
        title="Biomimetic Cat-Like Cultural Pavilion",
        concept_summary="Sculpted feline cultural pavilion with parabolic ribbed body shell, 4 RCC paw pedestals, diagrid head with triangular ear clerestories and glazed eyes, and cantilevered Bezier tail.",
        structural_system="Hybrid Steel Arch-Rib Diagrid + RCC Pedestals + Thin Shell Envelope",
        design_code="IS 456 / IS 800",
        nodes=nodes,
        members=members,
        surfaces=surfaces,
        subsystems=BlueprintSubsystems(
            auto_foundations=True,
            auto_grade_tie_beams=True,
            auto_connections=True,
            auto_rebar_cages=True,
        ),
    )


def _build_twisted_diagrid_tower_blueprint() -> UniversalStructureBlueprint:
    """3-tier twisted hexagonal/square steel diagrid tower (15 deg twist per 4.5m tier)."""
    nodes: list[BlueprintNode] = []
    members: list[BlueprintMember] = []
    surfaces: list[BlueprintSurface] = []
    radius = 5.0
    tiers = 3
    tier_h = 4.2
    n_sides = 4

    for t in range(tiers + 1):
        angle_offset = math.radians(15.0 * t)
        z = t * tier_h
        for i in range(n_sides):
            ang = angle_offset + i * (2.0 * math.pi / n_sides)
            nodes.append(
                BlueprintNode(
                    id=f"T{t}_N{i}",
                    xyz_m=(round(radius * math.cos(ang), 4), round(radius * math.sin(ang), 4), z),
                    restraint="fixed" if t == 0 else "none",
                    point_load_kn=(0.0, 0.0, -30.0 if t > 0 else 0.0),
                    live_point_load_kn=(0.0, 0.0, -15.0 if t > 0 else 0.0),
                    group=f"tier_{t}",
                )
            )
        # Central stiffened core column node per tier
        nodes.append(
            BlueprintNode(
                id=f"T{t}_C",
                xyz_m=(0.0, 0.0, z),
                restraint="fixed" if t == 0 else "none",
                point_load_kn=(0.0, 0.0, -40.0 if t > 0 else 0.0),
                group="core",
            )
        )

    for t in range(tiers):
        # Core column
        members.append(
            BlueprintMember(
                id=f"core_{t}", role="column", node_i=f"T{t}_C", node_j=f"T{t+1}_C",
                catalog_id="str_rcc_column", variant_id="RCC-COL-450X600", group="core",
            )
        )
        for i in range(n_sides):
            nxt = (i + 1) % n_sides
            # Diagrid twin diagonals forming triangulated twisted skin
            members.append(
                BlueprintMember(
                    id=f"diag_a_{t}_{i}", role="diagrid", node_i=f"T{t}_N{i}", node_j=f"T{t+1}_N{i}",
                    catalog_id="str_steel_hollow_section", variant_id="RHS-200X100X6", group="diagrid",
                )
            )
            members.append(
                BlueprintMember(
                    id=f"diag_b_{t}_{i}", role="diagrid", node_i=f"T{t}_N{i}", node_j=f"T{t+1}_N{nxt}",
                    catalog_id="str_steel_hollow_section", variant_id="CHS-168X6", group="diagrid",
                )
            )
            # Perimeter ring beam & radial tie to core at upper level
            members.append(
                BlueprintMember(
                    id=f"ring_{t+1}_{i}", role="beam", node_i=f"T{t+1}_N{i}", node_j=f"T{t+1}_N{nxt}",
                    catalog_id="str_steel_i_section", variant_id="ISMB-300", group="floor_ring",
                )
            )
            members.append(
                BlueprintMember(
                    id=f"radial_{t+1}_{i}", role="beam", node_i=f"T{t+1}_C", node_j=f"T{t+1}_N{i}",
                    catalog_id="str_steel_i_section", variant_id="ISMB-300", group="floor_ring",
                )
            )
        surfaces.append(
            BlueprintSurface(
                id=f"floor_slab_{t+1}",
                kind="slab",
                catalog_id="str_rcc_slab",
                boundary_node_ids=[f"T{t+1}_N0", f"T{t+1}_N1", f"T{t+1}_N2", f"T{t+1}_N3"],
                thickness_mm=150.0,
                mesh_subdivisions=2,
                dead_load_kn_m2=1.0,
                live_load_kn_m2=2.0,
                wind_pressure_kn_m2=0.0,
                group="slabs",
            )
        )

    return UniversalStructureBlueprint(
        title="Twisted Steel Diagrid Cultural Tower",
        concept_summary="3-tier twisted diagrid tower rotating 15 deg per tier around a central RCC core with composite floor slabs.",
        structural_system="Twisted Steel Diagrid Exoskeleton + Central RCC Core",
        nodes=nodes,
        members=members,
        surfaces=surfaces,
        subsystems=BlueprintSubsystems(auto_rebar_cages=True),
    )


def _build_lotus_folded_shell_temple_blueprint() -> UniversalStructureBlueprint:
    """Radial 6-petal folded-shell lotus temple with ring beam and converging crown."""
    n_petals = 6
    r_base = 7.0
    r_mid = 8.4
    r_crown = 1.6
    nodes: list[BlueprintNode] = [
        BlueprintNode(id="crown_top", xyz_m=(0.0, 0.0, 8.2), group="crown"),
    ]
    members: list[BlueprintMember] = []
    surfaces: list[BlueprintSurface] = []

    for i in range(n_petals):
        a0 = i * (2.0 * math.pi / n_petals)
        am = (i + 0.5) * (2.0 * math.pi / n_petals)
        nodes.append(
            BlueprintNode(
                id=f"base_{i}", xyz_m=(round(r_base * math.cos(a0), 4), round(r_base * math.sin(a0), 4), 0.0),
                restraint="fixed", group="plinth",
            )
        )
        nodes.append(
            BlueprintNode(
                id=f"petal_tip_{i}", xyz_m=(round(r_mid * math.cos(am), 4), round(r_mid * math.sin(am), 4), 4.8),
                group="petals",
            )
        )
        nodes.append(
            BlueprintNode(
                id=f"ring_{i}", xyz_m=(round(r_crown * math.cos(a0), 4), round(r_crown * math.sin(a0), 4), 6.8),
                group="crown",
            )
        )

    for i in range(n_petals):
        nxt = (i + 1) % n_petals
        # Petal folded ribs from two adjacent bases to petal tip & up to crown ring
        members.extend(
            [
                BlueprintMember(
                    id=f"petal_l_{i}", role="arch_rib", node_i=f"base_{i}", node_j=f"petal_tip_{i}",
                    catalog_id="str_steel_hollow_section", variant_id="RHS-200X100X6", group="petals",
                ),
                BlueprintMember(
                    id=f"petal_r_{i}", role="arch_rib", node_i=f"base_{nxt}", node_j=f"petal_tip_{i}",
                    catalog_id="str_steel_hollow_section", variant_id="RHS-200X100X6", group="petals",
                ),
                BlueprintMember(
                    id=f"spine_{i}", role="arch_rib", node_i=f"base_{i}", node_j=f"ring_{i}",
                    catalog_id="str_steel_i_section", variant_id="ISMB-300",
                    curve_type="parabolic_arch", curve_rise_m=0.8, curve_segments=3, group="petals",
                ),
                BlueprintMember(
                    id=f"petal_tie_l_{i}", role="strut", node_i=f"petal_tip_{i}", node_j=f"ring_{i}",
                    catalog_id="str_steel_hollow_section", variant_id="SHS-150X150X6", group="petals",
                ),
                BlueprintMember(
                    id=f"petal_tie_r_{i}", role="strut", node_i=f"petal_tip_{i}", node_j=f"ring_{nxt}",
                    catalog_id="str_steel_hollow_section", variant_id="SHS-150X150X6", group="petals",
                ),
                BlueprintMember(
                    id=f"crown_ring_{i}", role="beam", node_i=f"ring_{i}", node_j=f"ring_{nxt}",
                    catalog_id="str_steel_hollow_section", variant_id="SHS-150X150X6", group="crown",
                ),
                BlueprintMember(
                    id=f"crown_cap_{i}", role="strut", node_i=f"ring_{i}", node_j="crown_top",
                    catalog_id="str_steel_hollow_section", variant_id="CHS-168X6", group="crown",
                ),
            ]
        )
        surfaces.append(
            BlueprintSurface(
                id=f"petal_shell_{i}",
                kind="folded_plate",
                catalog_id="str_longspan_dome_shell",
                boundary_node_ids=[f"base_{i}", f"petal_tip_{i}", f"ring_{i}"],
                thickness_mm=100.0,
                mesh_subdivisions=2,
                dead_load_kn_m2=0.8,
                live_load_kn_m2=0.75,
                wind_pressure_kn_m2=0.6,
                group="petals",
            )
        )

    return UniversalStructureBlueprint(
        title="Lotus-Petal Folded-Shell Temple",
        concept_summary="6-fold radially symmetric lotus temple composed of folded shell petals, parabolic ribs, and an oculus compression ring.",
        structural_system="Radial Folded-Plate Shell & Compression Ring",
        nodes=nodes,
        members=members,
        surfaces=surfaces,
        subsystems=BlueprintSubsystems(auto_rebar_cages=False),
    )


def _build_cantilevered_cliffside_villa_blueprint() -> UniversalStructureBlueprint:
    """Hybrid RCC + Steel cliffside villa projecting 5.0m beyond front piers with back-span anchors."""
    nodes = [
        # Back anchor supports (anchored into rock/piles)
        BlueprintNode(id="back_l", xyz_m=(0.0, -3.5, 0.0), restraint="fixed", group="anchor"),
        BlueprintNode(id="back_r", xyz_m=(0.0, 3.5, 0.0), restraint="fixed", group="anchor"),
        # Front cliff-edge fulcrum piers
        BlueprintNode(id="pier_l", xyz_m=(7.0, -3.5, 0.0), restraint="fixed", group="fulcrum"),
        BlueprintNode(id="pier_r", xyz_m=(7.0, 3.5, 0.0), restraint="fixed", group="fulcrum"),
        # Deck level (z = 4.0m)
        BlueprintNode(id="deck_bl", xyz_m=(0.0, -3.5, 4.0), group="deck"),
        BlueprintNode(id="deck_br", xyz_m=(0.0, 3.5, 4.0), group="deck"),
        BlueprintNode(id="deck_pl", xyz_m=(7.0, -3.5, 4.0), group="deck"),
        BlueprintNode(id="deck_pr", xyz_m=(7.0, 3.5, 4.0), group="deck"),
        BlueprintNode(
            id="cant_l", xyz_m=(12.0, -3.5, 4.0),
            point_load_kn=(0.0, 0.0, -35.0), live_point_load_kn=(0.0, 0.0, -20.0), group="cantilever",
        ),
        BlueprintNode(
            id="cant_r", xyz_m=(12.0, 3.5, 4.0),
            point_load_kn=(0.0, 0.0, -35.0), live_point_load_kn=(0.0, 0.0, -20.0), group="cantilever",
        ),
        # Roof frame over deck (z = 7.6m)
        BlueprintNode(id="roof_bl", xyz_m=(0.0, -3.5, 7.6), group="roof"),
        BlueprintNode(id="roof_br", xyz_m=(0.0, 3.5, 7.6), group="roof"),
        BlueprintNode(id="roof_pl", xyz_m=(7.0, -3.5, 7.6), group="roof"),
        BlueprintNode(id="roof_pr", xyz_m=(7.0, 3.5, 7.6), group="roof"),
        BlueprintNode(id="roof_cl", xyz_m=(12.0, -3.5, 7.6), group="roof"),
        BlueprintNode(id="roof_cr", xyz_m=(12.0, 3.5, 7.6), group="roof"),
    ]
    members = [
        # RCC columns
        BlueprintMember(id="col_bl", role="column", node_i="back_l", node_j="deck_bl", catalog_id="str_rcc_column", variant_id="RCC-COL-450X600"),
        BlueprintMember(id="col_br", role="column", node_i="back_r", node_j="deck_br", catalog_id="str_rcc_column", variant_id="RCC-COL-450X600"),
        BlueprintMember(id="col_pl", role="column", node_i="pier_l", node_j="deck_pl", catalog_id="str_rcc_column", variant_id="RCC-PED-700X700"),
        BlueprintMember(id="col_pr", role="column", node_i="pier_r", node_j="deck_pr", catalog_id="str_rcc_column", variant_id="RCC-PED-700X700"),
        # Back-span girders + 5m cantilevers (steel W-section / plate girder)
        BlueprintMember(id="gird_back_l", role="beam", node_i="deck_bl", node_j="deck_pl", catalog_id="str_steel_i_section", variant_id="ISMB-400"),
        BlueprintMember(id="gird_back_r", role="beam", node_i="deck_br", node_j="deck_pr", catalog_id="str_steel_i_section", variant_id="ISMB-400"),
        BlueprintMember(id="cant_gird_l", role="cantilever", node_i="deck_pl", node_j="cant_l", catalog_id="str_steel_i_section", variant_id="W18X50"),
        BlueprintMember(id="cant_gird_r", role="cantilever", node_i="deck_pr", node_j="cant_r", catalog_id="str_steel_i_section", variant_id="W18X50"),
        # Transverse floor beams
        BlueprintMember(id="tbeam_b", role="beam", node_i="deck_bl", node_j="deck_br", catalog_id="str_rcc_beam", variant_id="RCC-BM-300X500"),
        BlueprintMember(id="tbeam_p", role="beam", node_i="deck_pl", node_j="deck_pr", catalog_id="str_steel_i_section", variant_id="ISMB-400"),
        BlueprintMember(id="tbeam_c", role="beam", node_i="cant_l", node_j="cant_r", catalog_id="str_steel_i_section", variant_id="ISMB-300"),
        # Upper story truss/Vierendeel posts & diagonal hangers supporting cantilever tip
        BlueprintMember(id="post_bl", role="column", node_i="deck_bl", node_j="roof_bl", catalog_id="str_steel_hollow_section", variant_id="SHS-150X150X6"),
        BlueprintMember(id="post_br", role="column", node_i="deck_br", node_j="roof_br", catalog_id="str_steel_hollow_section", variant_id="SHS-150X150X6"),
        BlueprintMember(id="post_pl", role="column", node_i="deck_pl", node_j="roof_pl", catalog_id="str_steel_hollow_section", variant_id="RHS-200X100X6"),
        BlueprintMember(id="post_pr", role="column", node_i="deck_pr", node_j="roof_pr", catalog_id="str_steel_hollow_section", variant_id="RHS-200X100X6"),
        BlueprintMember(id="post_cl", role="column", node_i="cant_l", node_j="roof_cl", catalog_id="str_steel_hollow_section", variant_id="SHS-150X150X6"),
        BlueprintMember(id="post_cr", role="column", node_i="cant_r", node_j="roof_cr", catalog_id="str_steel_hollow_section", variant_id="SHS-150X150X6"),
        BlueprintMember(id="rbeam_bl", role="beam", node_i="roof_bl", node_j="roof_pl", catalog_id="str_steel_i_section", variant_id="ISMB-300"),
        BlueprintMember(id="rbeam_br", role="beam", node_i="roof_br", node_j="roof_pr", catalog_id="str_steel_i_section", variant_id="ISMB-300"),
        BlueprintMember(id="rbeam_cl", role="beam", node_i="roof_pl", node_j="roof_cl", catalog_id="str_steel_i_section", variant_id="ISMB-300"),
        BlueprintMember(id="rbeam_cr", role="beam", node_i="roof_pr", node_j="roof_cr", catalog_id="str_steel_i_section", variant_id="ISMB-300"),
        BlueprintMember(id="rt_b", role="beam", node_i="roof_bl", node_j="roof_br", catalog_id="str_steel_i_section", variant_id="ISMB-300"),
        BlueprintMember(id="rt_p", role="beam", node_i="roof_pl", node_j="roof_pr", catalog_id="str_steel_i_section", variant_id="ISMB-300"),
        BlueprintMember(id="rt_c", role="beam", node_i="roof_cl", node_j="roof_cr", catalog_id="str_steel_i_section", variant_id="ISMB-300"),
        # Diagonal truss ties from roof fulcrum to cantilever tip & back-span brace
        BlueprintMember(id="truss_tie_l", role="brace", node_i="roof_pl", node_j="cant_l", catalog_id="str_steel_hollow_section", variant_id="RHS-200X100X6"),
        BlueprintMember(id="truss_tie_r", role="brace", node_i="roof_pr", node_j="cant_r", catalog_id="str_steel_hollow_section", variant_id="RHS-200X100X6"),
        BlueprintMember(id="brace_back_l", role="brace", node_i="back_l", node_j="deck_pl", catalog_id="str_steel_hollow_section", variant_id="CHS-168X6", end_release_i="pinned", end_release_j="pinned"),
        BlueprintMember(id="brace_back_r", role="brace", node_i="back_r", node_j="deck_pr", catalog_id="str_steel_hollow_section", variant_id="CHS-168X6", end_release_i="pinned", end_release_j="pinned"),
    ]
    surfaces = [
        BlueprintSurface(
            id="villa_deck_slab", kind="slab", catalog_id="str_rcc_slab",
            boundary_node_ids=["deck_bl", "cant_l", "cant_r", "deck_br"],
            thickness_mm=160.0, mesh_subdivisions=3, dead_load_kn_m2=1.2, live_load_kn_m2=2.5, wind_pressure_kn_m2=0.0,
        ),
        BlueprintSurface(
            id="cliff_glass_wall", kind="glazing_curtain", catalog_id="arch_curtain_wall",
            boundary_node_ids=["cant_l", "cant_r", "roof_cr", "roof_cl"],
            thickness_mm=45.0, mesh_subdivisions=2, dead_load_kn_m2=0.4, live_load_kn_m2=0.0, wind_pressure_kn_m2=0.9,
        ),
    ]
    return UniversalStructureBlueprint(
        title="Cantilevered Cliffside Glass Villa",
        concept_summary="Hybrid RCC fulcrum pier and steel cantilever truss villa projecting 5m over a cliff with panoramic glazing and tension-anchored back-span.",
        structural_system="Hybrid RCC Pier + Steel Cantilever Truss & Glazing",
        nodes=nodes,
        members=members,
        surfaces=surfaces,
        subsystems=BlueprintSubsystems(uplift_mitigation="tension_piles", auto_rebar_cages=True),
    )


def _build_asymmetric_arch_footbridge_blueprint() -> UniversalStructureBlueprint:
    """24m asymmetric parabolic arch pedestrian footbridge with twin deck girders and hangers."""
    nodes = [
        # Abutment supports (X = 0 and X = 24, Y = ±2.0)
        BlueprintNode(id="ab_l0", xyz_m=(0.0, -2.0, 0.0), restraint="fixed", group="abutment"),
        BlueprintNode(id="ab_r0", xyz_m=(0.0, 2.0, 0.0), restraint="fixed", group="abutment"),
        BlueprintNode(id="ab_l1", xyz_m=(24.0, -2.0, 0.0), restraint="fixed", group="abutment"),
        BlueprintNode(id="ab_r1", xyz_m=(24.0, 2.0, 0.0), restraint="fixed", group="abutment"),
        # Deck quarter points (z = 0.6m camber)
        BlueprintNode(id="dk_l1", xyz_m=(6.0, -2.0, 0.4), group="deck"),
        BlueprintNode(id="dk_r1", xyz_m=(6.0, 2.0, 0.4), group="deck"),
        BlueprintNode(id="dk_l2", xyz_m=(12.0, -2.0, 0.6), group="deck"),
        BlueprintNode(id="dk_r2", xyz_m=(12.0, 2.0, 0.6), group="deck"),
        BlueprintNode(id="dk_l3", xyz_m=(18.0, -2.0, 0.4), group="deck"),
        BlueprintNode(id="dk_r3", xyz_m=(18.0, 2.0, 0.4), group="deck"),
        # Asymmetric inclined single-spine parabolic arch crest (tilted toward +Y, peaking at X=9m!)
        BlueprintNode(id="arch_1", xyz_m=(6.0, 0.4, 5.2), group="arch"),
        BlueprintNode(id="arch_2", xyz_m=(12.0, 1.0, 6.2), group="arch"),
        BlueprintNode(id="arch_3", xyz_m=(18.0, 0.4, 4.4), group="arch"),
    ]
    members = [
        # Twin steel longitudinal deck edge girders
        BlueprintMember(id="dg_l1", role="beam", node_i="ab_l0", node_j="dk_l1", catalog_id="str_steel_i_section", variant_id="ISMB-400"),
        BlueprintMember(id="dg_l2", role="beam", node_i="dk_l1", node_j="dk_l2", catalog_id="str_steel_i_section", variant_id="ISMB-400"),
        BlueprintMember(id="dg_l3", role="beam", node_i="dk_l2", node_j="dk_l3", catalog_id="str_steel_i_section", variant_id="ISMB-400"),
        BlueprintMember(id="dg_l4", role="beam", node_i="dk_l3", node_j="ab_l1", catalog_id="str_steel_i_section", variant_id="ISMB-400"),
        BlueprintMember(id="dg_r1", role="beam", node_i="ab_r0", node_j="dk_r1", catalog_id="str_steel_i_section", variant_id="ISMB-400"),
        BlueprintMember(id="dg_r2", role="beam", node_i="dk_r1", node_j="dk_r2", catalog_id="str_steel_i_section", variant_id="ISMB-400"),
        BlueprintMember(id="dg_r3", role="beam", node_i="dk_r2", node_j="dk_r3", catalog_id="str_steel_i_section", variant_id="ISMB-400"),
        BlueprintMember(id="dg_r4", role="beam", node_i="dk_r3", node_j="ab_r1", catalog_id="str_steel_i_section", variant_id="ISMB-400"),
        # Deck cross-beams & plan bracing
        BlueprintMember(id="cb_1", role="beam", node_i="dk_l1", node_j="dk_r1", catalog_id="str_steel_i_section", variant_id="ISMB-300"),
        BlueprintMember(id="cb_2", role="beam", node_i="dk_l2", node_j="dk_r2", catalog_id="str_steel_i_section", variant_id="ISMB-300"),
        BlueprintMember(id="cb_3", role="beam", node_i="dk_l3", node_j="dk_r3", catalog_id="str_steel_i_section", variant_id="ISMB-300"),
        BlueprintMember(id="pbr_1", role="brace", node_i="ab_l0", node_j="dk_r1", catalog_id="str_steel_hollow_section", variant_id="CHS-168X6", end_release_i="pinned", end_release_j="pinned"),
        BlueprintMember(id="pbr_2", role="brace", node_i="dk_r1", node_j="dk_l2", catalog_id="str_steel_hollow_section", variant_id="CHS-168X6", end_release_i="pinned", end_release_j="pinned"),
        BlueprintMember(id="pbr_3", role="brace", node_i="dk_l2", node_j="dk_r3", catalog_id="str_steel_hollow_section", variant_id="CHS-168X6", end_release_i="pinned", end_release_j="pinned"),
        BlueprintMember(id="pbr_4", role="brace", node_i="dk_r3", node_j="ab_l1", catalog_id="str_steel_hollow_section", variant_id="CHS-168X6", end_release_i="pinned", end_release_j="pinned"),
        # Asymmetric inclined arch springing from both abutments (A-frame arch legs + parabolic crown)
        BlueprintMember(id="arch_spring_l0", role="arch_rib", node_i="ab_l0", node_j="arch_1", catalog_id="str_steel_hollow_section", variant_id="RHS-200X100X6"),
        BlueprintMember(id="arch_spring_r0", role="arch_rib", node_i="ab_r0", node_j="arch_1", catalog_id="str_steel_hollow_section", variant_id="RHS-200X100X6"),
        BlueprintMember(id="arch_mid_12", role="arch_rib", node_i="arch_1", node_j="arch_2", catalog_id="str_steel_i_section", variant_id="ISMB-400", curve_type="parabolic_arch", curve_rise_m=0.45, curve_segments=3),
        BlueprintMember(id="arch_mid_23", role="arch_rib", node_i="arch_2", node_j="arch_3", catalog_id="str_steel_i_section", variant_id="ISMB-400", curve_type="parabolic_arch", curve_rise_m=0.45, curve_segments=3),
        BlueprintMember(id="arch_spring_l1", role="arch_rib", node_i="arch_3", node_j="ab_l1", catalog_id="str_steel_hollow_section", variant_id="RHS-200X100X6"),
        BlueprintMember(id="arch_spring_r1", role="arch_rib", node_i="arch_3", node_j="ab_r1", catalog_id="str_steel_hollow_section", variant_id="RHS-200X100X6"),
        # Tension hangers suspending both deck edges from the inclined arch
        BlueprintMember(id="hang_l1", role="strut", node_i="dk_l1", node_j="arch_1", catalog_id="str_steel_hollow_section", variant_id="CHS-168X6", end_release_i="pinned", end_release_j="pinned"),
        BlueprintMember(id="hang_r1", role="strut", node_i="dk_r1", node_j="arch_1", catalog_id="str_steel_hollow_section", variant_id="CHS-168X6", end_release_i="pinned", end_release_j="pinned"),
        BlueprintMember(id="hang_l2", role="strut", node_i="dk_l2", node_j="arch_2", catalog_id="str_steel_hollow_section", variant_id="CHS-168X6", end_release_i="pinned", end_release_j="pinned"),
        BlueprintMember(id="hang_r2", role="strut", node_i="dk_r2", node_j="arch_2", catalog_id="str_steel_hollow_section", variant_id="CHS-168X6", end_release_i="pinned", end_release_j="pinned"),
        BlueprintMember(id="hang_l3", role="strut", node_i="dk_l3", node_j="arch_3", catalog_id="str_steel_hollow_section", variant_id="CHS-168X6", end_release_i="pinned", end_release_j="pinned"),
        BlueprintMember(id="hang_r3", role="strut", node_i="dk_r3", node_j="arch_3", catalog_id="str_steel_hollow_section", variant_id="CHS-168X6", end_release_i="pinned", end_release_j="pinned"),
    ]
    surfaces = [
        BlueprintSurface(
            id="footbridge_deck", kind="clt_deck", catalog_id="str_timber_clt_panel",
            boundary_node_ids=["ab_l0", "ab_l1", "ab_r1", "ab_r0"],
            support_node_ids=["dk_l1", "dk_r1", "dk_l2", "dk_r2", "dk_l3", "dk_r3"],
            thickness_mm=140.0, mesh_subdivisions=4, dead_load_kn_m2=1.0, live_load_kn_m2=4.0, wind_pressure_kn_m2=0.4,
        )
    ]
    return UniversalStructureBlueprint(
        title="Asymmetric Inclined-Arch Pedestrian Footbridge",
        concept_summary="24m clear-span pedestrian footbridge with asymmetric inclined steel parabolic arch, twin edge girders, crossbeams, and timber CLT walking deck.",
        structural_system="Asymmetric Inclined Parabolic Steel Arch + Suspended Deck",
        nodes=nodes,
        members=members,
        surfaces=surfaces,
        subsystems=BlueprintSubsystems(auto_grade_tie_beams=False, auto_rebar_cages=False),
    )


# ---------------------------------------------------------------------------
# 3 Independent Analytical Math Benchmarks (< 1% error required)
# ---------------------------------------------------------------------------

def test_benchmark_cantilever_deflection_and_root_moment() -> None:
    """Analytical Benchmark 1: Cantilever beam tip deflection PL^3/(3EI) and root moment PL (< 1% error)."""
    L = 4.0
    P_kn = 20.0
    bp = UniversalStructureBlueprint(
        title="Analytical Benchmark — Cantilever Beam",
        concept_summary="Fixed-free ISMB-300 cantilever beam under tip point load.",
        nodes=[
            BlueprintNode(id="root", xyz_m=(0.0, 0.0, 0.0), restraint="fixed"),
            BlueprintNode(id="tip", xyz_m=(L, 0.0, 0.0), point_load_kn=(0.0, 0.0, -P_kn)),
        ],
        members=[
            BlueprintMember(
                id="cant", role="cantilever", node_i="root", node_j="tip",
                catalog_id="str_steel_i_section", variant_id="ISMB-300",
            )
        ],
        subsystems=BlueprintSubsystems(
            auto_foundations=False, auto_grade_tie_beams=False, auto_connections=False, auto_rebar_cages=False
        ),
    )
    compiled = compile_universal_blueprint(bp, include_subsystems=False)
    fea = run_blueprint_fea(
        bp, compiled, include_member_self_weight=False, include_environmental_loads=False
    )

    # Extract exact section E and Iy used by compiler/solver
    comp0 = compiled["frame_components"][0]
    ug = UniversalGeometryMeta.model_validate(comp0["universal"]["geometry"])
    props = compute_structural_section_properties(ug)
    E_kpa = 200_000_000.0  # Structural steel Es = 200 GPa
    Iy_m4 = props["Iy_m4"]

    # Analytical Euler-Bernoulli exact formulas
    expected_defl_mm = (P_kn * (L**3) / (3.0 * E_kpa * Iy_m4)) * 1000.0
    expected_moment_knm = P_kn * L  # 80.0 kNm

    sls1 = fea["combo_results"]["SLS-1"]
    tip_nid = compiled["node_id_to_int"]["tip"]
    root_nid = compiled["node_id_to_int"]["root"]

    solved_defl_mm = abs(float(sls1["displacements"][tip_nid]["uz_mm"]))
    solved_moment_knm = abs(float(sls1["memberForces"][comp0["id"]]["M_y_knm"]))
    solved_root_rz = float(sls1["reactions"][root_nid]["Fz_kn"])

    defl_err_pct = abs(solved_defl_mm - expected_defl_mm) / expected_defl_mm * 100.0
    moment_err_pct = abs(solved_moment_knm - expected_moment_knm) / expected_moment_knm * 100.0

    assert fea["equilibrium_proof"]["verified"] is True
    assert fea["equilibrium_proof"]["max_force_residual_kn"] < 1e-4
    assert fea["equilibrium_proof"]["max_moment_residual_knm"] < 1e-3
    assert abs(solved_root_rz - P_kn) < 1e-3
    assert defl_err_pct < 1.0, f"Cantilever deflection error {defl_err_pct:.4f}% >= 1% (solved={solved_defl_mm:.4f} vs exact={expected_defl_mm:.4f} mm)"
    assert moment_err_pct < 1.0, f"Cantilever root moment error {moment_err_pct:.4f}% >= 1% (solved={solved_moment_knm:.4f} vs exact={expected_moment_knm:.4f} kNm)"


def test_benchmark_parabolic_arch_horizontal_thrust() -> None:
    """Analytical Benchmark 2: Three-hinged parabolic arch horizontal thrust H = w*L^2/(8*f) (< 1% error)."""
    L = 16.0
    f = 4.0
    w_kn_m = 10.0  # Uniformly distributed vertical load per horizontal meter per arch
    n_seg_half = 8  # 16 segments total across L=16m (dx = 1.0m)
    dx = L / (2 * n_seg_half)

    # Twin laterally tied 3-hinged parabolic arches at y = -2.0 and y = +2.0 so 3D out-of-plane sway is restrained
    # without altering in-plane thrust (by symmetry transverse ties carry zero axial load under vertical loading).
    nodes: list[BlueprintNode] = []
    members: list[BlueprintMember] = []
    for side, y_val in (("L", -2.0), ("R", 2.0)):
        for k in range(2 * n_seg_half + 1):
            x = k * dx
            z = 4.0 * f * x * (L - x) / (L * L)
            restraint = "pinned" if k in (0, 2 * n_seg_half) else "none"
            trib_dx = 0.5 * dx if k in (0, 2 * n_seg_half) else dx
            pz = -w_kn_m * trib_dx
            nodes.append(
                BlueprintNode(
                    id=f"{side}{k}",
                    xyz_m=(x, y_val, z),
                    restraint=restraint,
                    point_load_kn=(0.0, 0.0, pz),
                )
            )
        for k in range(2 * n_seg_half):
            # Single-side moment release at the crown creates a true internal hinge without a free-spinning nodal DOF
            rel_j = "pinned" if (k + 1 == n_seg_half) else "fixed"
            members.append(
                BlueprintMember(
                    id=f"seg_{side}_{k}",
                    role="arch_rib",
                    node_i=f"{side}{k}",
                    node_j=f"{side}{k+1}",
                    catalog_id="str_steel_i_section",
                    variant_id="ISMB-400",
                    end_release_i="fixed",
                    end_release_j=rel_j,
                )
            )
    # Transverse purlins + out-of-plane X-braces at springing bays lock 3D lateral sway (zero force under symmetric gravity)
    for k in range(1, 2 * n_seg_half):
        members.append(
            BlueprintMember(
                id=f"tie_{k}",
                role="brace",
                node_i=f"L{k}",
                node_j=f"R{k}",
                catalog_id="str_steel_hollow_section",
                variant_id="CHS-168X6",
                end_release_i="pinned",
                end_release_j="pinned",
            )
        )
    for idx_b, (ni, nj) in enumerate(
        [("L0", "R1"), ("R0", "L1"), (f"L{2*n_seg_half}", f"R{2*n_seg_half-1}"), (f"R{2*n_seg_half}", f"L{2*n_seg_half-1}")],
        start=1,
    ):
        members.append(
            BlueprintMember(
                id=f"lat_x_{idx_b}",
                role="brace",
                node_i=ni,
                node_j=nj,
                catalog_id="str_steel_hollow_section",
                variant_id="CHS-168X6",
                end_release_i="pinned",
                end_release_j="pinned",
            )
        )

    bp = UniversalStructureBlueprint(
        title="Analytical Benchmark — Parabolic Arch Thrust",
        concept_summary="Twin laterally tied three-hinged 16m parabolic arches under uniform horizontal load w=10 kN/m each.",
        nodes=nodes,
        members=members,
        subsystems=BlueprintSubsystems(
            auto_foundations=False, auto_grade_tie_beams=False, auto_connections=False, auto_rebar_cages=False
        ),
    )
    compiled = compile_universal_blueprint(bp, include_subsystems=False)
    fea = run_blueprint_fea(
        bp, compiled, include_member_self_weight=False, include_environmental_loads=False
    )

    expected_H_kn = w_kn_m * (L**2) / (8.0 * f)  # 10 * 256 / 32 = 80.0 kN per arch
    expected_V_kn = w_kn_m * L / 2.0  # 80.0 kN per arch

    sls1 = fea["combo_results"]["SLS-1"]
    left_nid = compiled["node_id_to_int"]["L0"]
    right_nid = compiled["node_id_to_int"][f"L{2 * n_seg_half}"]

    rx_left = float(sls1["reactions"][left_nid]["Fx_kn"])
    rx_right = float(sls1["reactions"][right_nid]["Fx_kn"])
    rz_left = float(sls1["reactions"][left_nid]["Fz_kn"])
    rz_right = float(sls1["reactions"][right_nid]["Fz_kn"])

    h_err_pct = abs(abs(rx_left) - expected_H_kn) / expected_H_kn * 100.0
    v_err_pct = abs(rz_left - expected_V_kn) / expected_V_kn * 100.0

    assert fea["equilibrium_proof"]["verified"] is True
    assert abs(rx_left + rx_right) < 1e-3
    assert rx_left > 0.0 and rx_right < 0.0
    assert h_err_pct < 1.0, f"Arch thrust error {h_err_pct:.4f}% >= 1% (solved={rx_left:.4f} vs exact={expected_H_kn:.4f} kN)"
    assert v_err_pct < 1.0, f"Arch vertical reaction error {v_err_pct:.4f}% >= 1% (solved={rz_left:.4f} vs exact={expected_V_kn:.4f} kN)"
    assert abs(rz_right - expected_V_kn) / expected_V_kn * 100.0 < 1.0


def test_benchmark_overturning_safety_factor() -> None:
    """Analytical Benchmark 3: Overturning safety factor FS_ot = M_resisting / M_overturning (< 1% error)."""
    # Gravity load W = 100 kN centered at x = 3.0m over footprint x in [0, 6], lateral force Fx = 25 kN at z = 6.0m
    # With gravity_factor = 0.9: M_res = 0.9 * 100 * (6 - 3) = 270.0 kNm; M_ot = 25 * 6 = 150.0 kNm; FS_ot = 1.80
    # Sliding: mu = 0.45 -> FS_sl = 0.45 * 0.9 * 100 / 25 = 1.62
    stab = compute_overturning_safety_factor(
        gravity_points=[(3.0, 0.0, 4.0, 100.0)],
        lateral_points=[(0.0, 0.0, 6.0, 25.0, 0.0, 0.0)],
        support_xy_z=[(0.0, -2.0, 0.0), (6.0, -2.0, 0.0), (0.0, 2.0, 0.0), (6.0, 2.0, 0.0)],
        gravity_factor=0.9,
    )
    expected_m_res = 270.0
    expected_m_ot = 150.0
    expected_fs_ot = 1.80
    expected_fs_sl = 1.62

    fs_ot_err_pct = abs(stab["overturning_fs"] - expected_fs_ot) / expected_fs_ot * 100.0
    fs_sl_err_pct = abs(stab["sliding_fs"] - expected_fs_sl) / expected_fs_sl * 100.0

    assert stab["passed"] is True
    assert stab["governing_edge"] == "+X_leeward"
    assert abs(stab["resisting_moment_knm"] - expected_m_res) < 1e-3
    assert abs(stab["overturning_moment_knm"] - expected_m_ot) < 1e-3
    assert fs_ot_err_pct < 1.0
    assert fs_sl_err_pct < 1.0


# ---------------------------------------------------------------------------
# Test 1 — Cat-Like Biomimetic Pavilion End-to-End
# ---------------------------------------------------------------------------

def test_cat_like_biomimetic_pavilion_end_to_end() -> None:
    """End-to-end Cat-Like Pavilion: Topology -> FEA -> Rebar Cages -> Strict GLB -> IFC4."""
    bp = _build_cat_pavilion_blueprint(detach_left_ear=False)
    result = verify_and_optimize_blueprint(bp, max_iterations=4)

    assert result["topology_audit"]["passed"] is True
    assert result["topology_audit"]["floating_node_ids"] == []
    assert result["passed"] is True, f"Cat pavilion failed: {result['issues']}"
    assert result["status"] == "PASSED"
    assert result["equilibrium_proof"]["verified"] is True
    assert result["equilibrium_proof"]["max_force_residual_kn"] < 1e-4
    assert result["equilibrium_proof"]["max_moment_residual_knm"] < 1e-3
    assert result["summary"]["max_member_dcr"] <= 1.0
    assert result["summary"]["max_footing_util"] <= 1.0
    assert result["soil_bearing_source"] == "ASSUMED_GEOTECH_DEFAULT"
    assert result["disclaimer"] == PRELIMINARY_ENGINEERING_DISCLAIMER

    # Verify force-driven RCC rebar cages are present and strictly non-double-counted
    rebar_summary = result["rebar_summary"]
    assert rebar_summary is not None
    assert rebar_summary["cage_count"] >= 4
    assert rebar_summary["total_weight_kg"] > 0.0
    assert rebar_summary["quantity_included_all_false"] is True

    doc = result["document"]
    rebar_comps = [c for c in doc["components"] if c.get("category") == "rebar_cages"]
    assert len(rebar_comps) >= 4
    assert all(c.get("quantity_included") is False for c in rebar_comps)
    assert all(c.get("layer_group") == "rebar_cages" for c in rebar_comps)
    # Confirm solved FEA design forces were passed into the rebar cages
    assert any(
        isinstance(((c.get("metadata") or {}).get("detailing_spec") or {}).get("design_forces"), dict)
        and (
            c["metadata"]["detailing_spec"]["design_forces"].get("N_u_kn", 0.0) > 0.0
            or c["metadata"]["detailing_spec"]["design_forces"].get("M_ux_knm", 0.0) > 0.0
        )
        for c in rebar_comps
    )

    # Confirm strict GLB export + validation succeeds on thickened shell grids + arches + Bezier tail
    geom_spec = doc["geometry_spec"]
    glb_bytes = generate_glb(geom_spec, strict=True)
    assert len(glb_bytes) > 10_000
    validate_generated_glb(glb_bytes)

    # Confirm IFC4 export contains Universal Component property sets
    ifc_bytes = generate_ifc(doc)
    ifc_text = ifc_bytes.decode("utf-8", errors="ignore")
    assert "Pset_StruvoCivil_UniversalComponent" in ifc_text


# ---------------------------------------------------------------------------
# Test 2 — Autonomous Self-Repair + Zero Soil-Tension Uplift Switch + Cable Check
# ---------------------------------------------------------------------------

def test_autonomous_self_repair_and_uplift_tension_piles() -> None:
    """Prove 4-iteration auto-sizer repairs overstressed beam, soft-soil pad, AND switches uplift support to tension piles."""
    bp = UniversalStructureBlueprint(
        title="Self-Repair Cantilever Canopy",
        concept_summary="Asymmetric 4.5m cantilevered steel canopy with back-span uplift anchor and soft soil.",
        soil_bearing_kpa=100.0,  # Soft soil
        soil_bearing_source="USER_GEOTECH_REPORT",
        wind_speed_m_s=44.0,
        nodes=[
            # Back-span anchor supports (x=0) -> see net uplift tension under cantilever load + wind uplift!
            BlueprintNode(id="back_l", xyz_m=(0.0, -2.5, 0.0), restraint="fixed"),
            BlueprintNode(id="back_r", xyz_m=(0.0, 2.5, 0.0), restraint="fixed"),
            # Front fulcrum supports (x=4.0) -> see heavy compression
            BlueprintNode(id="front_l", xyz_m=(4.0, -2.5, 0.0), restraint="fixed"),
            BlueprintNode(id="front_r", xyz_m=(4.0, 2.5, 0.0), restraint="fixed"),
            # Elevated roof beam nodes (z=4.0m) with heavy cantilever tip load at x=8.5m
            BlueprintNode(id="top_bl", xyz_m=(0.0, -2.5, 4.0)),
            BlueprintNode(id="top_br", xyz_m=(0.0, 2.5, 4.0)),
            BlueprintNode(id="top_fl", xyz_m=(4.0, -2.5, 4.0)),
            BlueprintNode(id="top_fr", xyz_m=(4.0, 2.5, 4.0)),
            BlueprintNode(
                id="tip_l", xyz_m=(7.8, -2.5, 4.0),
                point_load_kn=(0.0, 0.0, -55.0),
                live_point_load_kn=(0.0, 0.0, -20.0),
                wind_point_load_kn=(6.0, 0.0, 12.0),
            ),
            BlueprintNode(
                id="tip_r", xyz_m=(7.8, 2.5, 4.0),
                point_load_kn=(0.0, 0.0, -55.0),
                live_point_load_kn=(0.0, 0.0, -20.0),
                wind_point_load_kn=(6.0, 0.0, 12.0),
            ),
        ],
        members=[
            BlueprintMember(id="col_bl", role="column", node_i="back_l", node_j="top_bl", catalog_id="str_steel_hollow_section", variant_id="RHS-200X100X6"),
            BlueprintMember(id="col_br", role="column", node_i="back_r", node_j="top_br", catalog_id="str_steel_hollow_section", variant_id="RHS-200X100X6"),
            BlueprintMember(id="col_fl", role="column", node_i="front_l", node_j="top_fl", catalog_id="str_steel_i_section", variant_id="ISMB-300"),
            BlueprintMember(id="col_fr", role="column", node_i="front_r", node_j="top_fr", catalog_id="str_steel_i_section", variant_id="ISMB-300"),
            # Deliberately undersized back-span & cantilever beams (CHS-168X6 -> guaranteed DCR > 1.0 on iter 1!)
            BlueprintMember(id="bm_back_l", role="beam", node_i="top_bl", node_j="top_fl", catalog_id="str_steel_hollow_section", variant_id="CHS-168X6"),
            BlueprintMember(id="bm_back_r", role="beam", node_i="top_br", node_j="top_fr", catalog_id="str_steel_hollow_section", variant_id="CHS-168X6"),
            BlueprintMember(id="cant_l", role="cantilever", node_i="top_fl", node_j="tip_l", catalog_id="str_steel_hollow_section", variant_id="CHS-168X6"),
            BlueprintMember(id="cant_r", role="cantilever", node_i="top_fr", node_j="tip_r", catalog_id="str_steel_hollow_section", variant_id="CHS-168X6"),
            # Transverse ties + lateral bracing
            BlueprintMember(id="tie_b", role="beam", node_i="top_bl", node_j="top_br", catalog_id="str_steel_hollow_section", variant_id="SHS-150X150X6"),
            BlueprintMember(id="tie_f", role="beam", node_i="top_fl", node_j="top_fr", catalog_id="str_steel_hollow_section", variant_id="SHS-150X150X6"),
            BlueprintMember(id="tie_tip", role="beam", node_i="tip_l", node_j="tip_r", catalog_id="str_steel_hollow_section", variant_id="SHS-150X150X6"),
            BlueprintMember(id="br_l", role="brace", node_i="back_l", node_j="top_fl", catalog_id="str_steel_hollow_section", variant_id="CHS-168X6", end_release_i="pinned", end_release_j="pinned"),
            BlueprintMember(id="br_r", role="brace", node_i="back_r", node_j="top_fr", catalog_id="str_steel_hollow_section", variant_id="CHS-168X6", end_release_i="pinned", end_release_j="pinned"),
        ],
        subsystems=BlueprintSubsystems(
            auto_foundations=True,
            uplift_mitigation="tension_piles",
            auto_grade_tie_beams=True,
            auto_connections=True,
            auto_rebar_cages=False,
        ),
    )

    # Start with deliberately small 1.2m shallow pads on all supports
    init_pads = {
        nid: {"kind": "pad", "width_m": 1.2, "length_m": 1.2, "depth_m": 0.4}
        for nid in ("back_l", "back_r", "front_l", "front_r")
    }
    res = verify_and_optimize_blueprint(bp, max_iterations=4, initial_foundation_specs=init_pads)

    # Iteration 1 MUST fail and trigger transparent auto-sizing repairs
    assert len(res["iterations"]) >= 2
    assert res["iterations"][0]["passed"] is False
    assert res["iterations"][0]["max_member_dcr"] > 1.0
    assert len(res["iterations"][0]["changes"]) >= 3

    # Must converge to PASSED within <= 4 iterations!
    assert res["passed"] is True, f"Self-repair did not converge: {res['issues']}"
    assert len(res["iterations"]) <= 4
    assert res["summary"]["max_member_dcr"] <= 1.0
    assert res["summary"]["max_footing_util"] <= 1.0

    # Zero Soil-Tension Safeguard: back supports MUST switch to tension_piles (geo.deep.caisson_cap + geo.deep.pile)
    f_by_node = {fc["node_id"]: fc for fc in res["foundation_checks"]}
    assert f_by_node["back_l"]["foundation_kind"] == "tension_piles"
    assert f_by_node["back_r"]["foundation_kind"] == "tension_piles"
    assert f_by_node["back_l"]["net_uplift_kn"] > 10.0
    assert f_by_node["front_l"]["foundation_kind"] == "pad"
    assert f_by_node["front_l"]["width_m"] > 1.2  # Compression pad enlarged for soft soil

    # Verify compiled components actually contain pile caps + piles from geotech catalog!
    cat_ids = {
        (c.get("universal") or {}).get("identity", {}).get("catalog_id")
        for c in res["document"]["components"]
    }
    assert "geo.deep.caisson_cap" in cat_ids
    assert "geo.deep.pile" in cat_ids
    assert "geo.shallow.pad_footing" in cat_ids

    # Verify cantilever beams were upsized off CHS-168X6
    opt_members = {m["id"]: m for m in res["optimized_blueprint"]["members"]}
    assert opt_members["cant_l"]["variant_id"] != "CHS-168X6"


def test_cable_tension_only_compression_flag() -> None:
    """Safeguard: role='cable' placed in axial compression MUST be flagged as CABLE_COMPRESSION_SLACK."""
    bp = UniversalStructureBlueprint(
        title="Cable Compression Safeguard Test",
        concept_summary="Portal with vertical cable strut forced into compression under gravity load.",
        nodes=[
            BlueprintNode(id="b1", xyz_m=(0.0, 0.0, 0.0), restraint="fixed"),
            BlueprintNode(id="b2", xyz_m=(4.0, 0.0, 0.0), restraint="fixed"),
            BlueprintNode(id="t1", xyz_m=(0.0, 0.0, 3.0), point_load_kn=(0.0, 0.0, -50.0)),
            BlueprintNode(id="t2", xyz_m=(4.0, 0.0, 3.0), point_load_kn=(0.0, 0.0, -50.0)),
        ],
        members=[
            BlueprintMember(id="col1", role="column", node_i="b1", node_j="t1", catalog_id="str_steel_hollow_section", variant_id="RHS-200X100X6"),
            # Deliberately define a vertical load-bearing member as role="cable" -> forced into compression!
            BlueprintMember(id="slack_cable", role="cable", node_i="b2", node_j="t2", catalog_id="str_steel_hollow_section", variant_id="CHS-168X6"),
            BlueprintMember(id="beam", role="beam", node_i="t1", node_j="t2", catalog_id="str_steel_i_section", variant_id="ISMB-300"),
        ],
        subsystems=BlueprintSubsystems(auto_foundations=False, auto_grade_tie_beams=False, auto_connections=False, auto_rebar_cages=False),
    )
    res = verify_and_optimize_blueprint(bp, max_iterations=2, include_environmental_loads=False)
    assert res["passed"] is False
    assert len(res["cable_checks"]) == 1
    assert res["cable_checks"][0]["cable_slack"] is True
    assert res["cable_checks"][0]["governing_mode"] == "CABLE_COMPRESSION_SLACK"
    assert res["cable_checks"][0]["min_axial_kn"] < -0.5


# ---------------------------------------------------------------------------
# Test 3 — Disconnected / Floating Ear Rejection
# ---------------------------------------------------------------------------

def test_disconnected_floating_ear_rejected() -> None:
    """Floating left ear on Cat Pavilion MUST be rejected by topological audit with exact IDs."""
    bp = _build_cat_pavilion_blueprint(detach_left_ear=True)
    res = verify_and_optimize_blueprint(bp, max_iterations=2)

    assert res["passed"] is False
    assert res["status"] == "TOPOLOGY_FAILED"
    topo = res["topology_audit"]
    assert topo["passed"] is False
    assert set(topo["floating_node_ids"]) == {"ear_l_apex", "ear_l_base_a", "ear_l_base_b"}
    assert set(topo["floating_member_ids"]) == {"ear_l_floating_1", "ear_l_floating_2", "ear_l_floating_base"}


# ---------------------------------------------------------------------------
# Test 4 — 5-Typology Creative Stress Suite
# ---------------------------------------------------------------------------

def test_five_typology_creative_stress_suite() -> None:
    """5 radically distinct bespoke structures all pass closed-loop FEA, auto-sizing, and strict GLB export."""
    builders = [
        ("cat_pavilion", _build_cat_pavilion_blueprint),
        ("twisted_diagrid_tower", _build_twisted_diagrid_tower_blueprint),
        ("lotus_folded_shell_temple", _build_lotus_folded_shell_temple_blueprint),
        ("cantilevered_cliffside_villa", _build_cantilevered_cliffside_villa_blueprint),
        ("asymmetric_arch_footbridge", _build_asymmetric_arch_footbridge_blueprint),
    ]

    fingerprints: set[tuple[float, float, float, int]] = set()
    for name, fn in builders:
        bp = fn()
        res = verify_and_optimize_blueprint(bp, max_iterations=4)
        assert res["passed"] is True, f"{name} failed verification: {res['issues']}"
        assert res["equilibrium_proof"]["verified"] is True, f"{name} failed equilibrium"
        assert res["summary"]["max_member_dcr"] <= 1.0, f"{name} DCR > 1.0"
        assert res["summary"]["max_footing_util"] <= 1.0, f"{name} footing util > 1.0"

        doc = res["document"]
        geom_spec = doc["geometry_spec"]
        glb = generate_glb(geom_spec, strict=True)
        validate_generated_glb(glb)

        # Distinct bounding-box + component-count fingerprint proving non-identical geometries
        bm = geom_spec["bounds_m"]
        fp = (
            round(float(bm["span_x_m"]), 1),
            round(float(bm["span_y_m"]), 1),
            round(float(bm["height_z_m"]), 1),
            len(doc["components"]),
        )
        fingerprints.add(fp)

    assert len(fingerprints) == 5, f"Expected 5 distinct structural geometries, got {fingerprints}"


# ---------------------------------------------------------------------------
# Test 5 — Assistant End-to-End Tool Flow & Approval Boundary (Checkpoint B)
# ---------------------------------------------------------------------------

def test_assistant_end_to_end_plan_simulate_synthesize_and_approval_boundary(
    tmp_path, monkeypatch
) -> None:
    """Verify 12-round status, Engineering Plan -> Simulate -> REVIEW_REQUIRED Synthesize -> Approve persistence & replay lock."""
    import json
    from uuid import uuid4
    import httpx
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app.api.routes import site_assistant as route
    from app.core.config import settings
    from app.core.security import get_current_user_id
    from app.db.models import Base, ModelPlacement, ModelRevision, Project, QuantityEstimate, User
    from app.db.session import get_db
    from app.services.assistant import site_provider, site_store, site_tools

    # Build isolated in-memory SQLite DB with an owned project having a valid site boundary
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    try:
        user = User(id=1, name="Lead SE", email="architect@struvocivil.test", password_hash="x")
        project = Project(
            id=1,
            user_id=1,
            name="Cat Pavilion Site",
            project_type="building",
            units="metric",
            center_lat=12.9716,
            center_lng=77.5946,
            boundary_geojson={
                "type": "Polygon",
                "coordinates": [[
                    [77.5944, 12.9714],
                    [77.5948, 12.9714],
                    [77.5948, 12.9718],
                    [77.5944, 12.9718],
                    [77.5944, 12.9714],
                ]],
            },
        )
        db.add_all([user, project])
        db.commit()

        monkeypatch.setattr(settings, "ASSISTANT_HISTORY_DB", str(tmp_path / "assistant_history.db"))
        monkeypatch.setattr(settings, "ASSISTANT_INFERENCE_APPROVED", True)
        monkeypatch.setattr(settings, "ASSISTANT_BUDGET_USD", 2.0)
        monkeypatch.setattr(settings, "ASSISTANT_DAILY_TOKENS", 2_000_000)
        monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-only-no-network")
        monkeypatch.setattr(settings, "GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta")
        monkeypatch.setattr(settings, "S3_BUCKET", "")
        monkeypatch.setattr(settings, "LOCAL_STORAGE_DIR", str(tmp_path / "local_files"))
        from app.services import storage as storage_svc
        storage_svc.reset_storage_cache()

        app = FastAPI()
        app.include_router(route.router)
        app.dependency_overrides[get_db] = lambda: db
        app.dependency_overrides[get_current_user_id] = lambda: 1

        async def fake_catalogue():
            return list(site_provider.MODELS)

        monkeypatch.setattr(route.gemini, "available_assistant_models", fake_catalogue)
        monkeypatch.setattr(httpx, "AsyncClient", lambda *a, **k: (_ for _ in ()).throw(AssertionError("No network")))

        def parse_sse(resp):
            return [json.loads(line[6:]) for line in resp.text.split("\n\n") if line.startswith("data: ")]

        bp_dict = _build_cat_pavilion_blueprint().model_dump(mode="json")

        with TestClient(app) as client:
            # 1. Verify 12-round runtime metadata
            assert site_store.MAX_ROUNDS == 12
            st = client.get("/api/assistant/status").json()
            assert st["maxToolCalls"] == 12
            assert st["maxProviderRequests"] == 12

            # 2. Turn 1 — Engineering Plan Gate (zero DB writes, emits step_plan & engineering_plan SSE)
            plan_round = {"n": 0}

            async def stream_plan_turn(messages, model, tools):
                plan_round["n"] += 1
                if plan_round["n"] == 1:
                    tc = {
                        "id": "call_plan_1",
                        "type": "function",
                        "function": {
                            "name": "propose_engineering_plan",
                            "arguments": json.dumps({
                                "project_id": 1,
                                "title": "Sculptural Cat-Shaped Steel & Glass Pavilion",
                                "project_brief": "10m x 7m open-span cat-inspired pavilion with twin triangular ears and glass curtain facade.",
                                "morphology_decomposition": [
                                    "Primary Steel Portal Arch Spine (SHS-150x150x6)",
                                    "Twin Triangulated Steel Ear Trusses",
                                    "Thickened Glass Facade Shell & Reinforced Pad Footings",
                                ],
                                "structural_system": "Triangulated 3D Steel Space-Frame & Twin Ear Trusses",
                                "load_path": [
                                    "Roof/Facade Shells",
                                    "Ear Trusses & Portal Ribs",
                                    "Base Plates & Anchor Bolts",
                                    "RCC Pad Footings",
                                    "Soil Subgrade (200 kPa default)",
                                ],
                                "universal_components": [
                                    {"role": "Primary arch ribs", "catalog_id": "str_steel_hollow_section", "variant_id": "SHS-150X150X6", "rationale": "High biaxial buckling resistance"},
                                    {"role": "Foundations", "catalog_id": "geo.foundation.pad_footing", "variant_id": None, "rationale": "Spread footing transfer to subgrade"},
                                ],
                                "design_code": "IS 456 / IS 800",
                                "load_cases": ["ULS-1 (1.5 DL + 1.5 LL)", "ULS-2 (1.2 DL + 1.2 LL + 1.2 WL)", "SLS-1 (1.0 DL + 1.0 LL)"],
                                "assumptions_and_unknowns": ["Soil SBC 200 kPa is ASSUMED_GEOTECH_DEFAULT until geotech report is supplied."],
                                "verification_criteria": ["Global equilibrium residual <= 0.1%", "Max member DCR <= 1.0", "No floating nodes"],
                            }),
                        },
                    }
                    yield {"type": "completion", "message": {"role": "assistant", "content": "", "tool_calls": [tc]}, "usage": {"prompt_tokens": 120, "completion_tokens": 90}}
                else:
                    yield {"type": "delta", "text": "Engineering Plan ready for your approval."}
                    yield {"type": "completion", "message": {"role": "assistant", "content": "Engineering Plan ready for your approval."}, "usage": {"prompt_tokens": 160, "completion_tokens": 20}}

            monkeypatch.setattr(site_provider, "stream", stream_plan_turn)
            r1 = client.post("/api/assistant/turn", json={
                "request_id": str(uuid4()),
                "message": "Design a sculptural cat-shaped steel & glass pavilion on this site",
                "page": "/projects/1/workspace",
                "project_id": 1,
                "revision_id": None,
                "selected_ids": [],
                "dirty": False,
            })
            assert r1.status_code == 200
            ev1 = parse_sse(r1)
            assert any(e.get("type") == "step_plan" for e in ev1)
            assert any(e.get("type") == "engineering_plan" for e in ev1)
            plan_tr = next(e for e in ev1 if e.get("type") == "tool_result" and e.get("name") == "propose_engineering_plan")
            assert plan_tr["ok"] is True
            assert plan_tr["result"]["kind"] == "engineering_plan"
            assert plan_tr["result"]["saved"] is False
            assert db.query(ModelRevision).count() == 0

            # 3. Turn 2 — Simulate (zero DB writes + compact LLM payload) -> Synthesize (REVIEW_REQUIRED, zero DB writes)
            sim_round = {"n": 0}
            captured_compact_sizes: list[int] = []

            async def stream_build_turn(messages, model, tools):
                sim_round["n"] += 1
                if sim_round["n"] == 1:
                    tc = {
                        "id": "call_sim_1",
                        "type": "function",
                        "function": {
                            "name": "simulate_universal_blueprint",
                            "arguments": json.dumps({"project_id": 1, "blueprint": bp_dict, "max_auto_size_iterations": 4}),
                        },
                    }
                    yield {"type": "completion", "message": {"role": "assistant", "content": "", "tool_calls": [tc]}, "usage": {"prompt_tokens": 150, "completion_tokens": 120}}
                elif sim_round["n"] == 2:
                    # Verify compact tool output sent back to LLM stripped heavy mesh arrays
                    tool_msg = next(m for m in reversed(messages) if m.get("role") == "tool")
                    captured_compact_sizes.append(len(tool_msg["content"].encode("utf-8")))
                    parsed_tool = json.loads(tool_msg["content"])
                    compact_res = parsed_tool["result"]
                    assert "optimizedBlueprint" not in compact_res
                    assert "vertices" not in compact_res
                    assert "compiled" not in compact_res
                    tc = {
                        "id": "call_synth_1",
                        "type": "function",
                        "function": {
                            "name": "synthesize_universal_structure",
                            "arguments": json.dumps({
                                "project_id": 1,
                                "blueprint": bp_dict,
                                "verification_digest": compact_res["verificationDigest"],
                                "scenario_name": "Cat Pavilion Verified 3D",
                            }),
                        },
                    }
                    yield {"type": "completion", "message": {"role": "assistant", "content": "", "tool_calls": [tc]}, "usage": {"prompt_tokens": 220, "completion_tokens": 110}}
                else:
                    yield {"type": "delta", "text": "Simulation passed and verified synthesis proposal is ready for your approval."}
                    yield {"type": "completion", "message": {"role": "assistant", "content": "Simulation passed and verified synthesis proposal is ready for your approval."}, "usage": {"prompt_tokens": 240, "completion_tokens": 25}}

            monkeypatch.setattr(site_provider, "stream", stream_build_turn)
            build_req_id = str(uuid4())
            r2 = client.post("/api/assistant/turn", json={
                "request_id": build_req_id,
                "message": "Approve engineering plan and simulate + synthesize the 3D cat pavilion",
                "page": "/projects/1/workspace",
                "project_id": 1,
                "revision_id": None,
                "selected_ids": [],
                "dirty": False,
            })
            assert r2.status_code == 200
            ev2 = parse_sse(r2)
            assert any(e.get("type") == "verification_report" for e in ev2)
            assert captured_compact_sizes and captured_compact_sizes[0] < 12_000, f"Compact LLM payload too large: {captured_compact_sizes}"

            sim_tr = next(e for e in ev2 if e.get("type") == "tool_result" and e.get("name") == "simulate_universal_blueprint")
            assert sim_tr["ok"] is True
            assert sim_tr["result"]["passed"] is True
            assert sim_tr["result"]["saved"] is False
            assert sim_tr["result"]["equilibriumProof"]["verified"] is True

            synth_tr = next(e for e in ev2 if e.get("type") == "tool_result" and e.get("name") == "synthesize_universal_structure")
            assert synth_tr["ok"] is True
            proposal_res = synth_tr["result"]
            assert proposal_res["kind"] == "review_proposal"
            assert proposal_res["requiresApproval"] is True
            assert proposal_res["saved"] is False
            assert proposal_res["verificationDigest"]
            assert proposal_res["verificationReport"]["passed"] is True
            # Zero DB writes prior to explicit user approval!
            assert db.query(ModelRevision).count() == 0

            # 4. Explicit User Approval via /api/assistant/approve-proposal -> persists revision, placement, quantities & FEA DCR telemetry
            approve_body = {
                "task_id": build_req_id,
                "proposal_id": proposal_res["proposalId"],
                "project_id": 1,
                "revision_id": None,
                "selected_ids": [],
                "dirty": False,
                "approve": True,
            }
            r_app = client.post("/api/assistant/approve-proposal", json=approve_body)
            assert r_app.status_code == 200, r_app.text
            accepted = r_app.json()
            assert accepted.get("kind") == "universal_structure_synthesized", f"Unexpected accepted payload: {accepted}"
            assert accepted["capabilityId"] == "compiler.universal_blueprint"
            assert accepted["modelRevisionId"] is not None

            revs = db.query(ModelRevision).filter_by(project_id=1).all()
            assert len(revs) == 1
            assert db.query(ModelPlacement).filter_by(project_id=1).count() == 1
            assert db.query(QuantityEstimate).count() >= 1
            # Verify FEA DCR telemetry stamped onto persisted structural components for the display-only 3D heatmap
            dcr_components = [
                c for c in (revs[0].document_json.get("components") or [])
                if isinstance((c.get("metadata") or {}).get("dcr"), (int, float))
            ]
            assert len(dcr_components) >= 6

            # 5. Replay protection: re-approving the same proposal MUST fail closed with 409
            r_replay = client.post("/api/assistant/approve-proposal", json=approve_body)
            assert r_replay.status_code == 409
    finally:
        db.close()
        engine.dispose()

