"""Canonical 5-tier physical engineering layer taxonomy and material defaults."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class LayerSpec:
    tier: str
    group: str
    material_family: str  # concrete | steel | rebar | asphalt | glazing | earthwork | envelope
    name: str
    color: str
    alpha: int = 255
    roughness: float = 0.78
    metalness: float = 0.0
    quantity_included: bool = True

    @property
    def rgba(self) -> tuple[int, int, int, int]:
        h = self.color.lstrip("#")
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), self.alpha)

    def material_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "color": self.color,
            "roughness": self.roughness,
            "metalness": self.metalness,
        }


TIER_ORDER: tuple[str, ...] = (
    "subsurface_foundation",
    "primary_structural_core",
    "internal_structural_detail",
    "decks_slabs",
    "outer_envelope_finishes",
)

TIER_LABELS: dict[str, str] = {
    "subsurface_foundation": "Subsurface & Foundation",
    "primary_structural_core": "Primary Structural Core",
    "internal_structural_detail": "Internal Structural Detail",
    "decks_slabs": "Decks & Slabs",
    "outer_envelope_finishes": "Outer Envelope & Civil Finishes",
}


LAYER_SPECS: dict[str, LayerSpec] = {
    # 1. Subsurface & Foundation
    "excavation": LayerSpec("subsurface_foundation", TIER_LABELS["subsurface_foundation"], "earthwork", "Excavation prism", "#C7823D", alpha=110, roughness=1.0, quantity_included=True),
    "grading": LayerSpec("subsurface_foundation", TIER_LABELS["subsurface_foundation"], "earthwork", "Earthworks grading pad", "#A68966", alpha=160, roughness=0.98, quantity_included=True),
    "blinding": LayerSpec("subsurface_foundation", TIER_LABELS["subsurface_foundation"], "concrete", "PCC M10 blinding", "#A3A8AE", roughness=0.92),
    "piles": LayerSpec("subsurface_foundation", TIER_LABELS["subsurface_foundation"], "concrete", "Bored cast-in-situ piles", "#7C8694", roughness=0.86),
    "pile_caps": LayerSpec("subsurface_foundation", TIER_LABELS["subsurface_foundation"], "concrete", "Reinforced pile cap", "#8D96A4", roughness=0.84),
    "footings": LayerSpec("subsurface_foundation", TIER_LABELS["subsurface_foundation"], "concrete", "Stepped spread footing", "#8D96A4", roughness=0.84),
    "raft": LayerSpec("subsurface_foundation", TIER_LABELS["subsurface_foundation"], "concrete", "RCC mat / raft foundation", "#8892A0", roughness=0.84),
    "plinth_beams": LayerSpec("subsurface_foundation", TIER_LABELS["subsurface_foundation"], "concrete", "RCC plinth tie beam", "#98A2B0", roughness=0.8),
    "abutments": LayerSpec("subsurface_foundation", TIER_LABELS["subsurface_foundation"], "concrete", "Bridge abutment wall", "#A5AEB9", roughness=0.82),
    "wingwalls": LayerSpec("subsurface_foundation", TIER_LABELS["subsurface_foundation"], "concrete", "Flared retaining wingwall", "#9FA9B5", roughness=0.82),
    "bedding": LayerSpec("subsurface_foundation", TIER_LABELS["subsurface_foundation"], "earthwork", "Granular sand bedding", "#D2BE8C", roughness=0.96),
    "backfill": LayerSpec("subsurface_foundation", TIER_LABELS["subsurface_foundation"], "earthwork", "Compacted trench backfill", "#968264", alpha=140, roughness=0.98),
    "riprap": LayerSpec("subsurface_foundation", TIER_LABELS["subsurface_foundation"], "earthwork", "Stone rip-rap scour apron", "#7D7871", roughness=0.95),
    "foundation": LayerSpec("subsurface_foundation", TIER_LABELS["subsurface_foundation"], "concrete", "Foundation concrete", "#8D96A4", roughness=0.85),
    "foundations": LayerSpec("subsurface_foundation", TIER_LABELS["subsurface_foundation"], "concrete", "Foundation concrete", "#8D96A4", roughness=0.85),

    # 2. Primary Structural Core
    "piers": LayerSpec("primary_structural_core", TIER_LABELS["primary_structural_core"], "concrete", "Reinforced concrete pier", "#AFC4DD", roughness=0.72),
    "pier_caps": LayerSpec("primary_structural_core", TIER_LABELS["primary_structural_core"], "concrete", "Hammerhead pier cap", "#9CB4CE", roughness=0.72),
    "bearings": LayerSpec("primary_structural_core", TIER_LABELS["primary_structural_core"], "steel", "Elastomeric / pot bearing", "#334155", roughness=0.45, metalness=0.55),
    "columns": LayerSpec("primary_structural_core", TIER_LABELS["primary_structural_core"], "concrete", "Structural column", "#9BB3CC", roughness=0.72),
    "column": LayerSpec("primary_structural_core", TIER_LABELS["primary_structural_core"], "concrete", "Structural column", "#9BB3CC", roughness=0.72),
    "beams": LayerSpec("primary_structural_core", TIER_LABELS["primary_structural_core"], "concrete", "Structural beam", "#8EACC7", roughness=0.74),
    "beam": LayerSpec("primary_structural_core", TIER_LABELS["primary_structural_core"], "concrete", "Structural beam", "#8EACC7", roughness=0.74),
    "shear_core": LayerSpec("primary_structural_core", TIER_LABELS["primary_structural_core"], "concrete", "RCC shear core wall", "#788596", roughness=0.76),
    "core": LayerSpec("primary_structural_core", TIER_LABELS["primary_structural_core"], "concrete", "RCC structural core", "#788596", roughness=0.76),
    "girders": LayerSpec("primary_structural_core", TIER_LABELS["primary_structural_core"], "steel", "Primary structural girder", "#5A738C", roughness=0.38, metalness=0.68),
    "trusses": LayerSpec("primary_structural_core", TIER_LABELS["primary_structural_core"], "steel", "Structural steel truss", "#4B6982", roughness=0.36, metalness=0.72),
    "cables": LayerSpec("primary_structural_core", TIER_LABELS["primary_structural_core"], "steel", "High-tensile stay / hanger cable", "#64748B", roughness=0.3, metalness=0.8),
    "diaphragms": LayerSpec("primary_structural_core", TIER_LABELS["primary_structural_core"], "steel", "Cross diaphragm", "#526B84", roughness=0.4, metalness=0.65),
    "bracing": LayerSpec("primary_structural_core", TIER_LABELS["primary_structural_core"], "steel", "Structural bracing", "#4D6C86", roughness=0.38, metalness=0.7),
    "concrete": LayerSpec("primary_structural_core", TIER_LABELS["primary_structural_core"], "concrete", "Structural concrete member", "#A8B2BE", roughness=0.75),
    "steel": LayerSpec("primary_structural_core", TIER_LABELS["primary_structural_core"], "steel", "Structural steel member", "#4F6980", roughness=0.38, metalness=0.68),

    # 3. Internal Structural Detail (excluded from concrete_m3 to prevent double counting)
    "rebar_cages": LayerSpec("internal_structural_detail", TIER_LABELS["internal_structural_detail"], "rebar", "Fe500 reinforcement cage", "#C2593F", roughness=0.42, metalness=0.65, quantity_included=False),
    "pt_ducts": LayerSpec("internal_structural_detail", TIER_LABELS["internal_structural_detail"], "rebar", "Post-tensioning tendon duct", "#EAB308", roughness=0.35, metalness=0.75, quantity_included=False),
    "gusset_plates": LayerSpec("internal_structural_detail", TIER_LABELS["internal_structural_detail"], "steel", "Steel gusset & bolt plate", "#64748B", roughness=0.32, metalness=0.82),
    "gussets": LayerSpec("internal_structural_detail", TIER_LABELS["internal_structural_detail"], "steel", "Gusset & stiffener plate", "#4B647D", roughness=0.34, metalness=0.84),
    "base_plates": LayerSpec("internal_structural_detail", TIER_LABELS["internal_structural_detail"], "steel", "Anchor bearing & jacking plate", "#475569", roughness=0.3, metalness=0.85, quantity_included=False),
    "anchor_bolts": LayerSpec("internal_structural_detail", TIER_LABELS["internal_structural_detail"], "steel", "Cast-in foundation anchor bolt", "#334155", roughness=0.28, metalness=0.88, quantity_included=False),
    "bolts_fasteners": LayerSpec("internal_structural_detail", TIER_LABELS["internal_structural_detail"], "steel", "HSFG & anchor bolt assembly", "#334155", roughness=0.28, metalness=0.88, quantity_included=False),
    "shear_studs": LayerSpec("internal_structural_detail", TIER_LABELS["internal_structural_detail"], "steel", "Composite headed shear studs", "#94A3B8", roughness=0.30, metalness=0.85, quantity_included=False),
    "grout_pad": LayerSpec("subsurface_foundation", TIER_LABELS["subsurface_foundation"], "concrete", "Non-shrink baseplate grout pad", "#9CA3AF", roughness=0.90, quantity_included=False),

    # 4. Decks & Slabs
    "deck": LayerSpec("decks_slabs", TIER_LABELS["decks_slabs"], "concrete", "Structural deck slab", "#B8C0CC", roughness=0.78),
    "slabs": LayerSpec("decks_slabs", TIER_LABELS["decks_slabs"], "concrete", "Structural floor slab", "#C4CBD6", roughness=0.78),
    "slab": LayerSpec("decks_slabs", TIER_LABELS["decks_slabs"], "concrete", "Structural floor slab", "#C4CBD6", roughness=0.78),
    "cantilevers": LayerSpec("decks_slabs", TIER_LABELS["decks_slabs"], "concrete", "Deck cantilever overhang", "#BCC5D1", roughness=0.78),
    "stairs": LayerSpec("decks_slabs", TIER_LABELS["decks_slabs"], "concrete", "Stair flight & landing", "#ADB7C4", roughness=0.76),
    "ramps": LayerSpec("decks_slabs", TIER_LABELS["decks_slabs"], "concrete", "Access ramp slab", "#B4BDC9", roughness=0.8),
    "floor_finish": LayerSpec("decks_slabs", TIER_LABELS["decks_slabs"], "envelope", "Floor tile & screed finish", "#E2DDD3", roughness=0.45, metalness=0.02, quantity_included=False),
    "ceiling_finish": LayerSpec("decks_slabs", TIER_LABELS["decks_slabs"], "envelope", "Suspended acoustic ceiling grid", "#F1F5F9", roughness=0.65, metalness=0.05, quantity_included=False),
    "expansion_joints": LayerSpec("decks_slabs", TIER_LABELS["decks_slabs"], "steel", "Deck expansion joint", "#334155", roughness=0.4, metalness=0.75, quantity_included=False),

    # 5. Outer Envelope & Civil Finishes
    "asphalt": LayerSpec("outer_envelope_finishes", TIER_LABELS["outer_envelope_finishes"], "asphalt", "Bituminous wearing course", "#28313F", roughness=0.94),
    "road": LayerSpec("outer_envelope_finishes", TIER_LABELS["outer_envelope_finishes"], "asphalt", "Road surfacing", "#28313F", roughness=0.94),
    "barriers": LayerSpec("outer_envelope_finishes", TIER_LABELS["outer_envelope_finishes"], "envelope", "New Jersey crash barrier", "#E2E8F0", roughness=0.72),
    "barrier": LayerSpec("outer_envelope_finishes", TIER_LABELS["outer_envelope_finishes"], "envelope", "New Jersey crash barrier", "#E2E8F0", roughness=0.72),
    "railings": LayerSpec("outer_envelope_finishes", TIER_LABELS["outer_envelope_finishes"], "steel", "Pedestrian & bridge railing", "#64748B", roughness=0.35, metalness=0.72),
    "drainage": LayerSpec("outer_envelope_finishes", TIER_LABELS["outer_envelope_finishes"], "envelope", "Storm drainage & scuppers", "#38BDF8", roughness=0.48, metalness=0.15),
    "cladding": LayerSpec("outer_envelope_finishes", TIER_LABELS["outer_envelope_finishes"], "envelope", "Architectural facade cladding", "#CBD5E1", alpha=255, roughness=0.65, metalness=0.15),
    "glazing": LayerSpec("outer_envelope_finishes", TIER_LABELS["outer_envelope_finishes"], "glazing", "Curtain wall glazing", "#78BDCF", alpha=105, roughness=0.15, metalness=0.2),
    "doors": LayerSpec("outer_envelope_finishes", TIER_LABELS["outer_envelope_finishes"], "timber", "Framed door assembly", "#8C5832", roughness=0.58, metalness=0.08, quantity_included=False),
    "roofing": LayerSpec("outer_envelope_finishes", TIER_LABELS["outer_envelope_finishes"], "envelope", "Metal roof sheeting / parapet", "#94A3B8", roughness=0.5, metalness=0.45),
    "lighting": LayerSpec("outer_envelope_finishes", TIER_LABELS["outer_envelope_finishes"], "steel", "Highway / site lighting mast", "#475569", roughness=0.35, metalness=0.75),
    "street_furniture": LayerSpec("outer_envelope_finishes", TIER_LABELS["outer_envelope_finishes"], "steel", "Site bollards & street furniture", "#94A3B8", roughness=0.28, metalness=0.85, quantity_included=False),
    "markings": LayerSpec("outer_envelope_finishes", TIER_LABELS["outer_envelope_finishes"], "envelope", "Pavement lane markings", "#F8FAFC", roughness=0.85, quantity_included=False),
    "facade": LayerSpec("outer_envelope_finishes", TIER_LABELS["outer_envelope_finishes"], "glazing", "Building envelope glazing", "#78BDCF", alpha=95, roughness=0.2, metalness=0.15),
    "pipe_water": LayerSpec("outer_envelope_finishes", TIER_LABELS["outer_envelope_finishes"], "envelope", "Water supply pipeline", "#286EDC", roughness=0.45, metalness=0.2),
    "pipe_drain": LayerSpec("outer_envelope_finishes", TIER_LABELS["outer_envelope_finishes"], "envelope", "Drainage pipeline", "#E68228", roughness=0.5, metalness=0.1),
    "manhole": LayerSpec("subsurface_foundation", TIER_LABELS["subsurface_foundation"], "concrete", "Inspection manhole chamber", "#5A5A5F", roughness=0.84),
    "shoulder": LayerSpec("outer_envelope_finishes", TIER_LABELS["outer_envelope_finishes"], "earthwork", "Granular road shoulder", "#786E5F", roughness=0.95),
    # Architectural & Structural Material Specializations
    "timber": LayerSpec("primary_structural_core", TIER_LABELS["primary_structural_core"], "timber", "Mass timber / glulam member", "#B9834C", roughness=0.72),
    "masonry_walls": LayerSpec("outer_envelope_finishes", TIER_LABELS["outer_envelope_finishes"], "envelope", "Masonry / terracotta facade wall", "#C77D58", roughness=0.86, quantity_included=False),
    "partitions": LayerSpec("outer_envelope_finishes", TIER_LABELS["outer_envelope_finishes"], "envelope", "Interior acoustic partition wall", "#E5E7EB", alpha=210, roughness=0.85, quantity_included=False),
    "solar_louvers": LayerSpec("outer_envelope_finishes", TIER_LABELS["outer_envelope_finishes"], "envelope", "Brise-soleil shading louvers", "#A85D3B", roughness=0.55, metalness=0.35, quantity_included=False),
    "balconies": LayerSpec("decks_slabs", TIER_LABELS["decks_slabs"], "concrete", "Cantilevered balcony deck", "#B6BFC9", roughness=0.76),
    "solar_panels": LayerSpec("outer_envelope_finishes", TIER_LABELS["outer_envelope_finishes"], "steel", "Rooftop solar PV array", "#1E3A5F", roughness=0.25, metalness=0.65, quantity_included=False),
    "helipad": LayerSpec("outer_envelope_finishes", TIER_LABELS["outer_envelope_finishes"], "steel", "Rooftop helideck pad", "#475569", roughness=0.68, metalness=0.25, quantity_included=False),
    # Coordinated MEPF Subsystems
    "mep_hvac": LayerSpec("outer_envelope_finishes", TIER_LABELS["outer_envelope_finishes"], "steel", "HVAC supply/return ductwork", "#38BDF8", roughness=0.35, metalness=0.65, quantity_included=False),
    "mep_electrical": LayerSpec("outer_envelope_finishes", TIER_LABELS["outer_envelope_finishes"], "steel", "Electrical cable tray & busbar", "#F59E0B", roughness=0.38, metalness=0.7, quantity_included=False),
    "mep_plumbing": LayerSpec("outer_envelope_finishes", TIER_LABELS["outer_envelope_finishes"], "steel", "Domestic water & drainage piping", "#10B981", roughness=0.4, metalness=0.45, quantity_included=False),
    "mep_fire": LayerSpec("outer_envelope_finishes", TIER_LABELS["outer_envelope_finishes"], "steel", "Fire protection sprinkler main", "#EF4444", roughness=0.38, metalness=0.55, quantity_included=False),
    "mep_equipment": LayerSpec("internal_structural_detail", TIER_LABELS["internal_structural_detail"], "steel", "MEPF plant equipment (AHU/MDB/Pumps)", "#6366F1", roughness=0.42, metalness=0.55, quantity_included=False),
}


def classify_layer(layer: str) -> LayerSpec:
    key = (layer or "misc").strip().lower()
    if key in LAYER_SPECS:
        return LAYER_SPECS[key]
    if "rebar" in key or "pt_duct" in key:
        return LAYER_SPECS["rebar_cages"]
    if "anchor" in key:
        return LAYER_SPECS["anchor_bolts"]
    if "stud" in key:
        return LAYER_SPECS["shear_studs"]
    if "bolt" in key or "fastener" in key:
        return LAYER_SPECS["bolts_fasteners"]
    if "gusset" in key or "splice" in key:
        return LAYER_SPECS["gussets"]
    if "grout" in key:
        return LAYER_SPECS["grout_pad"]
    if "blinding" in key:
        return LAYER_SPECS["blinding"]
    if "manhole" in key or "catch_basin" in key:
        return LAYER_SPECS["manhole"]
    if "pile" in key:
        return LAYER_SPECS["piles"]
    if "foot" in key or "raft" in key or "found" in key:
        return LAYER_SPECS["footings"]
    if "excav" in key:
        return LAYER_SPECS["excavation"]
    if "backfill" in key:
        return LAYER_SPECS["backfill"]
    if "stair" in key:
        return LAYER_SPECS["stairs"]
    if "rail" in key:
        return LAYER_SPECS["railings"]
    if "floor_finish" in key or "screed" in key or "tile" in key:
        return LAYER_SPECS["floor_finish"]
    if "ceiling" in key:
        return LAYER_SPECS["ceiling_finish"]
    if "door" in key:
        return LAYER_SPECS["doors"]
    if "bollard" in key or "street_furniture" in key:
        return LAYER_SPECS["street_furniture"]
    if "light" in key or "luminaire" in key:
        return LAYER_SPECS["lighting"]
    if "hvac" in key or "diffuser" in key:
        return LAYER_SPECS["mep_hvac"]
    if "elec" in key or "tray" in key:
        return LAYER_SPECS["mep_electrical"]
    if "plumb" in key or "pipe" in key:
        return LAYER_SPECS["mep_plumbing"]
    if "fire" in key or "sprinkler" in key:
        return LAYER_SPECS["mep_fire"]
    if "louver" in key or "clad" in key:
        return LAYER_SPECS["cladding"]
    if "roof" in key:
        return LAYER_SPECS["roofing"]
    if "truss" in key or "steel" in key or "girder" in key:
        return LAYER_SPECS["girders"]
    if "glaz" in key or "window" in key:
        return LAYER_SPECS["glazing"]
    if "asphalt" in key or "road" in key:
        return LAYER_SPECS["asphalt"]
    return LayerSpec(
        tier="primary_structural_core",
        group=TIER_LABELS["primary_structural_core"],
        material_family="concrete",
        name="Generated structural element",
        color="#94A3B8",
    )
