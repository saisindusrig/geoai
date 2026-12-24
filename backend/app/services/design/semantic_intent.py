"""Orthogonal semantic design-intent extraction and requirement consistency auditor.

Decomposes natural-language architectural, structural, geotechnical, and MEPF briefs
plus explicit parameter overrides into a validated `SemanticDesignProfile`, canonical
archetype/registry candidates, explicit requirement provenance, and honest conflict /
unsupported-scope disclosures.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any

from app.services.assistant.unit_parser import (
    normalize_numeric_text,
    parse_dimension_pairs,
    parse_floor_count,
    parse_named_dimensions,
)
from app.services.design.universal_spec import SemanticDesignProfile

# ---------------------------------------------------------------------------
# Orthogonal Declarative Ontologies
# ---------------------------------------------------------------------------

_PROGRAM_RULES: tuple[tuple[str, tuple[str, ...], str, dict[str, Any]], ...] = (
    # Verified 23 Specialist Facilities (explicit precedence & disambiguation)
    ("underground_research_lab", ("underground research lab", "particle accelerator tunnel", "collider tunnel"), "road_corridor", {"category": 9, "registry_id": "STRUC-09-023", "project_type": "tunnel", "specialist": True}),
    ("particle_accelerator_synchrotron", ("particle accelerator", "synchrotron facility", "synchrotron"), "custom_parametric", {"category": 17, "registry_id": "STRUC-17-015", "project_type": "building", "specialist": True}),
    ("deep_geological_repository", ("deep geological waste repository", "geological waste repository", "nuclear waste repository"), "road_corridor", {"category": 9, "registry_id": "STRUC-09-022", "project_type": "tunnel", "specialist": True}),
    ("underground_missile_silo", ("underground missile silo", "missile silo"), "custom_parametric", {"category": 17, "registry_id": "STRUC-17-003", "project_type": "building", "specialist": True}),
    ("nuclear_power_plant", ("nuclear power plant", "nuclear reactor", "reactor containment"), "custom_parametric", {"category": 14, "registry_id": "STRUC-14-004", "project_type": "substation", "specialist": True}),
    ("thermal_power_plant", ("thermal power plant", "coal power plant", "combined cycle power plant"), "custom_parametric", {"category": 14, "registry_id": "STRUC-14-003", "project_type": "substation", "specialist": True}),
    ("offshore_oil_gas_platform", ("offshore oil and gas platform", "offshore oil & gas platform", "offshore jacket platform", "offshore platform"), "retaining_wall", {"category": 13, "registry_id": "STRUC-13-032", "project_type": "retaining_wall", "specialist": True}),
    ("oil_lng_marine_terminal", ("lng marine terminal", "oil & lng marine terminal", "oil and lng marine terminal", "lng terminal"), "retaining_wall", {"category": 13, "registry_id": "STRUC-13-004", "project_type": "retaining_wall", "specialist": True}),
    ("waste_to_energy_plant", ("waste-to-energy", "waste to energy plant", "wte plant", "incinerator"), "water_tank", {"category": 12, "registry_id": "STRUC-12-044", "project_type": "wastewater", "specialist": True}),
    ("spaceport", ("spaceport",), "industrial_truss_shed", {"category": 10, "registry_id": "STRUC-10-016", "project_type": "building", "specialist": True}),
    ("rocket_launch_pad", ("rocket launch pad", "flame trench"), "industrial_truss_shed", {"category": 10, "registry_id": "STRUC-10-017", "project_type": "building", "specialist": True}),
    ("rocket_vehicle_assembly", ("rocket vehicle assembly", "vehicle assembly building"), "industrial_truss_shed", {"category": 10, "registry_id": "STRUC-10-018", "project_type": "building", "specialist": True}),
    ("rocket_engine_test_stand", ("rocket engine test stand", "static rocket engine test stand"), "industrial_truss_shed", {"category": 10, "registry_id": "STRUC-10-019", "project_type": "building", "specialist": True}),
    ("cement_plant", ("cement plant", "clinker plant"), "industrial_truss_shed", {"category": 5, "registry_id": "STRUC-05-012", "project_type": "building", "specialist": True}),
    ("chemical_petrochemical_plant", ("chemical & petrochemical", "chemical plant", "petrochemical plant"), "industrial_truss_shed", {"category": 5, "registry_id": "STRUC-05-013", "project_type": "building", "specialist": True}),
    ("oil_refinery", ("oil refinery", "petroleum refinery"), "industrial_truss_shed", {"category": 5, "registry_id": "STRUC-05-014", "project_type": "building", "specialist": True}),
    ("paper_pulp_mill", ("paper and pulp mill", "paper mill", "pulp mill"), "industrial_truss_shed", {"category": 5, "registry_id": "STRUC-05-015", "project_type": "building", "specialist": True}),
    ("textile_mill", ("textile mill", "spinning mill", "weaving mill"), "industrial_truss_shed", {"category": 5, "registry_id": "STRUC-05-016", "project_type": "building", "specialist": True}),
    ("food_beverage_plant", ("food & beverage", "food and beverage plant", "food processing plant", "beverage plant"), "industrial_truss_shed", {"category": 5, "registry_id": "STRUC-05-017", "project_type": "building", "specialist": True}),
    ("brewery_distillery", ("brewery", "distillery"), "industrial_truss_shed", {"category": 5, "registry_id": "STRUC-05-018", "project_type": "building", "specialist": True}),
    ("pharmaceutical_plant", ("pharmaceutical plant", "pharma plant"), "industrial_truss_shed", {"category": 5, "registry_id": "STRUC-05-019", "project_type": "building", "specialist": True}),
    ("mining_headframe", ("mining headframe", "shaft tower", "mine shaft tower"), "industrial_truss_shed", {"category": 5, "registry_id": "STRUC-05-021", "project_type": "building", "specialist": True}),
    ("ore_processing_plant", ("ore processing", "ore crushing plant"), "industrial_truss_shed", {"category": 5, "registry_id": "STRUC-05-022", "project_type": "building", "specialist": True}),
    # Transport & Heavy Civil first so "bridge approach road" or "cable-stayed bridge" never degrades to house
    ("cable_stayed_bridge", ("cable-stayed", "cable stayed", "stay cable", "pylon bridge", "harped stays"), "bridge_cable_stayed", {"category": 6, "registry_id": "STRUC-06-008", "project_type": "bridge"}),
    ("arch_bridge", ("arch bridge", "tied arch", "spandrel arch", "masonry arch bridge", "steel arch bridge"), "bridge_arch", {"category": 6, "registry_id": "STRUC-06-004", "project_type": "bridge"}),
    ("truss_bridge", ("truss bridge", "warren truss", "pratt truss bridge", "railway truss bridge", "bailey bridge"), "bridge_truss", {"category": 6, "registry_id": "STRUC-06-005", "project_type": "bridge"}),
    ("box_girder_bridge", ("box girder", "segmental bridge", "curved box girder", "balanced cantilever bridge"), "bridge_box_girder", {"category": 6, "registry_id": "STRUC-06-003", "project_type": "bridge"}),
    ("flyover_viaduct", ("flyover", "viaduct", "elevated corridor", "elevated metro viaduct", "cloverleaf", "interchange"), "flyover_viaduct", {"category": 6, "registry_id": "STRUC-06-011", "project_type": "flyover"}),
    ("pedestrian_bridge", ("footbridge", "pedestrian bridge", "pedestrian overpass", "skywalk"), "custom_parametric", {"category": 6, "registry_id": "STRUC-06-014", "project_type": "bridge"}),
    ("i_girder_bridge", ("i-girder", "i girder", "psc girder", "plate girder bridge", "river bridge", "highway bridge", "overpass bridge"), "bridge_i_girder", {"category": 6, "registry_id": "STRUC-06-002", "project_type": "bridge"}),
    ("tunnel", ("bored tunnel", "tbm tunnel", "cut-and-cover", "cut and cover", "metro tunnel", "twin-tube tunnel", "highway tunnel", "underpass tunnel"), "road_corridor", {"category": 9, "registry_id": "STRUC-09-001", "project_type": "tunnel"}),
    ("railway", ("railway station", "metro station", "bullet train", "high speed rail", "rail track", "slab track", "railway viaduct", "monorail", "tramway", "rail depot"), "road_corridor", {"category": 8, "registry_id": "STRUC-08-001", "project_type": "railway"}),
    ("aviation", ("airport terminal", "aircraft hangar", "runway", "taxiway", "apron", "helipad complex", "air traffic control tower"), "industrial_truss_shed", {"category": 10, "registry_id": "STRUC-10-006", "project_type": "building"}),
    ("dam_hydraulic", ("gravity dam", "arch dam", "buttress dam", "ogee spillway", "barrage", "diversion weir", "stilling basin", "hydroelectric dam", "embankment dam"), "custom_parametric", {"category": 11, "registry_id": "STRUC-11-001", "project_type": "dam"}),
    ("hybrid_custom", ("hybrid bridge", "retaining wall approaches", "custom parametric"), "custom_parametric", {"category": 6, "registry_id": "STRUC-06-002", "project_type": "bridge"}),
    ("water_treatment", ("water treatment", "sewage treatment", "stp", "wtp", "clarifier", "aeration basin", "effluent", "pumping station", "wastewater"), "water_tank", {"category": 12, "registry_id": "STRUC-12-001", "project_type": "wastewater"}),
    ("water_tank", ("overhead tank", "intze tank", "water tower", "elevated tank", "storage reservoir", "water tank"), "water_tank", {"category": 12, "registry_id": "STRUC-12-007", "project_type": "water_tank"}),
    ("marine", ("jetty", "wharf", "quay wall", "breakwater", "seawall", "offshore platform", "marine pier", "harbor", "port berth"), "retaining_wall", {"category": 13, "registry_id": "STRUC-13-001", "project_type": "retaining_wall"}),
    ("wind_turbine", ("wind turbine", "wind tower", "wind mill", "wind power"), "custom_parametric", {"category": 14, "registry_id": "STRUC-14-008", "project_type": "solar_farm"}),
    ("solar_farm", ("solar farm", "solar array", "photovoltaic", "pv array", "bess", "battery storage", "solar park"), "industrial_truss_shed", {"category": 14, "registry_id": "STRUC-14-005", "project_type": "solar_farm"}),
    ("substation", ("substation", "switchyard", "transformer bay", "electrical grid station"), "building_steel_frame", {"category": 14, "registry_id": "STRUC-14-013", "project_type": "substation"}),
    ("transmission_tower", ("transmission tower", "lattice tower", "telecom tower", "pylon tower"), "custom_parametric", {"category": 14, "registry_id": "STRUC-14-014", "project_type": "substation"}),
    ("retaining_wall", ("retaining wall", "sheet pile", "gabion wall", "secant pile wall", "counterfort wall", "diaphragm wall"), "retaining_wall", {"category": 15, "registry_id": "STRUC-15-018", "project_type": "retaining_wall"}),
    ("box_culvert", ("box culvert", "culvert crossing", "stormwater culvert", "underpass culvert"), "box_culvert", {"category": 7, "registry_id": "STRUC-06-010", "project_type": "culvert"}),
    ("road", ("highway", "expressway", "arterial road", "road corridor", "roundabout", "pavement corridor"), "road_corridor", {"category": 7, "registry_id": "STRUC-07-001", "project_type": "road"}),
    ("pipeline", ("pipeline", "trunk main", "water main", "sewer main", "penstock", "utility trench"), "pipeline_corridor", {"category": 12, "registry_id": "STRUC-12-014", "project_type": "pipeline"}),
    # Buildings & Specialized Architectural Facilities
    ("parking", ("parking garage", "multi-level parking", "mlcp", "car park", "parking structure", "parking ramp"), "custom_parametric", {"category": 2, "registry_id": "STRUC-02-023", "project_type": "building", "default_floors": 4, "default_w": 36.0, "default_d": 28.0, "roof_style": "flat", "facade_style": "open_colonnade"}),
    ("hospital", ("hospital", "medical center", "clinic", "healthcare", "infirmary", "emergency ward", "surgical", "diagnostic center"), "building_rcc_frame", {"category": 3, "registry_id": "STRUC-03-014", "project_type": "building", "default_floors": 4, "default_w": 34.0, "default_d": 24.0, "floor_h": 4.0, "facade_style": "louvered_brise_soleil"}),
    ("sports_arena", ("stadium", "sports arena", "indoor arena", "gymnasium", "velodrome", "aquatic center", "sports hall", "grandstand"), "custom_parametric", {"category": 4, "registry_id": "STRUC-04-003", "project_type": "building", "default_floors": 2, "default_w": 44.0, "default_d": 34.0, "floor_h": 6.5, "roof_style": "dome"}),
    ("warehouse", ("warehouse", "industrial shed", "factory", "manufacturing plant", "logistics hub", "cold storage", "distribution center", "peb shed", "workshop", "hangar"), "industrial_truss_shed", {"category": 5, "registry_id": "STRUC-05-003", "project_type": "building", "default_floors": 1, "default_w": 38.0, "default_d": 24.0, "floor_h": 8.5, "roof_style": "gable", "structural_system": "peb_truss", "facade_style": "composite_cladding"}),
    ("museum", ("museum", "cultural center", "gallery", "exhibition hall", "auditorium", "convention center", "pavilion hall"), "building_steel_frame", {"category": 3, "registry_id": "STRUC-03-006", "project_type": "building", "default_floors": 2, "default_w": 32.0, "default_d": 24.0, "floor_h": 4.8, "roof_style": "cantilever_canopy"}),
    ("school", ("school", "university", "college", "campus", "academy", "classroom block", "library", "laboratory", "research lab"), "building_rcc_frame", {"category": 3, "registry_id": "STRUC-03-001", "project_type": "building", "default_floors": 3, "default_w": 32.0, "default_d": 22.0, "floor_h": 3.8, "massing_style": "courtyard"}),
    ("hotel", ("hotel", "resort", "hospitality", "serviced apartment"), "building_rcc_frame", {"category": 2, "registry_id": "STRUC-02-012", "project_type": "building", "default_floors": 6, "default_w": 30.0, "default_d": 20.0, "floor_h": 3.4, "balconies": True}),
    ("retail", ("shopping mall", "retail", "commercial plaza", "showroom", "market hall", "mixed-use", "mixed use"), "building_rcc_frame", {"category": 2, "registry_id": "STRUC-02-005", "project_type": "building", "default_floors": 4, "default_w": 34.0, "default_d": 26.0, "floor_h": 4.2, "massing_style": "podium_tower"}),
    ("office", ("office", "corporate", "headquarters", "it park", "business tower", "commercial building", "tech hub", "co-working"), "building_rcc_frame", {"category": 2, "registry_id": "STRUC-02-001", "project_type": "building", "default_floors": 5, "default_w": 28.0, "default_d": 20.0, "floor_h": 3.8, "facade_style": "curtain_wall"}),
    ("residential", ("house", "villa", "residence", "residential", "apartment", "housing", "condo", "bungalow", "duplex", "townhouse", "hostel", "dormitory", "stilt house"), "building_rcc_frame", {"category": 1, "registry_id": "STRUC-01-013", "project_type": "building", "default_floors": 3, "default_w": 18.0, "default_d": 14.0, "floor_h": 3.2, "facade_style": "punched_masonry", "balconies": True}),
)

_MASSING_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("courtyard", ("courtyard", "central court", "atrium court", "cloister", "quadrangle", "u-shape", "u shaped", "perimeter block", "o-shape")),
    ("l_shape", ("l-shape", "l shape", "l-shaped", "l shaped", "l-wing", "two-wing corner")),
    ("podium_tower", ("podium", "setback tower", "podium-tower", "tower over podium", "stepped tower")),
    ("stepped_terrace", ("stepped terrace", "terraced", "cascading terrace", "ziggurat", "stepped massing", "stepped roof garden")),
    ("atrium_twin", ("twin tower", "twin block", "dual wing", "skybridge twin", "skybridge", "two towers")),
    ("cantilever_overhang", ("cantilevered upper", "cantilever wing", "floating wing", "overhanging upper floor", "cantilever deck")),
    ("pavilion", ("pavilion", "open-air pavilion", "veranda", "colonnaded pavilion", "kiosk")),
)

_ROOF_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("gable", ("gable", "pitched roof", "sloped roof", "sloping roof", "dual-pitch", "steep pitch", "ridge roof")),
    ("hip", ("hipped roof", "hip roof", "four-slope roof", "pyramidal roof")),
    ("barrel_vault", ("barrel vault", "vaulted roof", "curved roof", "arched roof", "cylindrical roof", "concourse vault")),
    ("sawtooth", ("sawtooth", "northlight", "saw-tooth", "clerestory sawtooth")),
    ("dome", ("dome", "geodesic dome", "hemispherical roof", "cupola", "domed")),
    ("cantilever_canopy", ("cantilever canopy", "wing roof", "parasol roof", "wide overhanging canopy", "skylight canopy")),
    ("flat", ("flat roof", "roof terrace", "flat rcc roof", "parapet roof", "green roof deck")),
)

_FACADE_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("curtain_wall", ("curtain wall", "all-glass", "all glass", "glazed facade", "glass facade", "glass curtain", "glazed atrium")),
    ("louvered_brise_soleil", ("louver", "louvers", "louvre", "brise-soleil", "brise soleil", "sunshade fins", "shading fins", "terracotta screen", "solar screen")),
    ("punched_masonry", ("brick", "masonry", "punched window", "terracotta brick", "stone facade", "limestone", "exposed brick", "plastered masonry")),
    ("precast_ribbed", ("precast", "brutalist", "ribbed concrete", "concrete fins", "exposed concrete")),
    ("composite_cladding", ("metal cladding", "insulated panel", "acp", "corrugated", "zinc cladding", "standing seam wall", "composite panel")),
    ("open_colonnade", ("open colonnade", "open perimeter", "open-sided", "arcade", "stilted ground", "open ground floor")),
)

_STRUCTURAL_SYSTEM_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("diagrid_braced", ("diagrid", "exoskeleton", "perimeter diagonal bracing", "cross-braced frame", "steel braced")),
    ("timber_glulam", ("mass timber", "glulam", "cross-laminated timber", "clt", "timber frame", "wood structure", "wooden")),
    ("composite_steel_rcc", ("composite steel", "steel-concrete composite", "composite deck", "composite frame")),
    ("steel_moment_frame", ("steel frame", "structural steel", "steel moment", "bolted steel", "welded steel", "wide flange", "h-beam")),
    ("peb_truss", ("peb", "pre-engineered", "portal frame", "pratt truss", "warren truss", "long-span truss", "truss shed", "space truss")),
    ("masonry_bearing", ("load-bearing masonry", "confined masonry", "unreinforced brick")),
    ("rcc_moment_frame", ("reinforced concrete", "rcc", "concrete frame", "moment frame", "shear wall", "flat slab", "post-tensioned")),
)

_FOUNDATION_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("pile_group", ("bored pile", "driven pile", "pile cap", "pile foundation", "deep pile", "deep foundation", "micro pile", "micropile", "caisson", "piles")),
    ("raft", ("raft", "mat foundation", "mat slab", "buoyant raft")),
    ("stepped_footing", ("isolated footing", "pad footing", "stepped footing", "spread footing", "column footing")),
    ("strip_footing", ("strip footing", "continuous footing", "wall footing", "trench footing")),
    ("abutment_spread", ("abutment spread", "bridge abutment")),
)

_UNSUPPORTED_CONCEPTS: tuple[tuple[str, tuple[str, ...], str, str], ...] = (
    (
        "Nuclear reactor / radiological containment core internals",
        ("nuclear reactor", "uranium", "fission core", "radiation shielding core"),
        "StruvoCivil generates civil/structural shells only; nuclear physics, fuel channels, and ASME Class-1 pressure containment engineering are out of scope.",
        "Only surrounding civil building envelope / concrete containment shell concept if applicable",
    ),
    (
        "Magnetic levitation (Maglev) / active propulsion electronics",
        ("maglev propulsion", "linear induction coil", "superconducting magnet"),
        "Active electrodynamic propulsion hardware and guideway energization systems are out of engineering calculation scope.",
        "Elevated civil guideway piers, box deck, and trackway corridor geometry",
    ),
    (
        "Dynamic rotating machinery / CFD turbine internals",
        ("turbine runner blades", "compressor thermodynamic cycle", "hvac chiller internals", "elevator traction motor circuit"),
        "Internal rotating mechanical/electromechanical internals and live CFD/thermodynamic cycles are represented as spatial service envelopes and pads rather than machine-level CAD.",
        "Equipment plinths, structural openings, and coordinated MEPF duct/pipe routing clearance zones",
    ),
    (
        "Medical diagnostic radiation / imaging equipment (MRI/CT calibration)",
        ("mri machine", "ct scanner", "linear accelerator"),
        "Specialized medical vendor equipment is represented by structural floor slab zones and shielding slab thicknesses only.",
        "Coordinated hospital floorplate, structural core, and service risers",
    ),
    (
        "Active Tunnel Boring Machine (TBM) cutterhead mechanics",
        ("tbm cutterhead", "shield hydraulics", "muck conveyor drive"),
        "Temporary construction tunneling plant mechanics are outside permanent structural BIM generation scope.",
        "Precast segmental tunnel lining rings, invert slab, and portal headwalls",
    ),
)

_REBAR_ALL = ("fe415", "fe500", "fe550", "fe600", "b500b", "grade 60")


@dataclass
class SemanticExtractionResult:
    semantic_profile: SemanticDesignProfile
    archetype: str
    master_registry_id: str | None
    capability_id: str | None
    structure_type: str
    foundation_type: str
    dimensions: dict[str, Any]
    materials: dict[str, str]
    jurisdiction: str | None
    explicit_overrides: list[str]
    unsupported_requirements: list[dict[str, Any]]
    conflicting_requirements: list[dict[str, Any]]
    requirements_report: dict[str, Any]
    candidate_matches: list[dict[str, Any]] = field(default_factory=list)


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").replace("—", " ").replace("–", " ")).strip().lower()


def _phrase_present(text_norm: str, phrase: str) -> bool:
    p = phrase.lower().strip()
    if not p:
        return False
    # Multi-word or hyphenated phrases match cleanly with word/separator boundaries
    escaped = re.escape(p).replace(r"\ ", r"[\s-]+")
    return re.search(rf"(?<![a-z0-9]){escaped}(?![a-z0-9])", text_norm) is not None


def _score_rules(text_norm: str, rules: tuple[tuple[str, tuple[str, ...]], ...]) -> list[tuple[str, int, list[str]]]:
    scored: list[tuple[str, int, list[str]]] = []
    for key, phrases in rules:
        hits = [ph for ph in phrases if _phrase_present(text_norm, ph)]
        if hits:
            weight = sum(2 if " " in h or "-" in h else 1 for h in hits)
            scored.append((key, weight, hits))
    scored.sort(key=lambda item: (-item[1], item[0]))
    return scored


def extract_numeric_parameters(text: str) -> dict[str, Any]:
    """Parse explicit engineering numbers, grades, and dimensions without guessing."""
    raw = text or ""
    low = _norm(normalize_numeric_text(raw))
    found: dict[str, Any] = {}

    # B+G+N or G+N shorthand / multilingual floors
    m_bg = re.search(r"\b(?:(\d+)\s*)?b\s*\+\s*g\s*\+\s*(\d+)\b", low)
    if m_bg:
        found["include_basement"] = True
        found["basement_floors"] = int(m_bg.group(1) or 1)
        found["floors"] = int(m_bg.group(2)) + 1
    else:
        parsed_floors = parse_floor_count(raw)
        if parsed_floors is not None:
            found["floors"] = parsed_floors
        elif _phrase_present(low, "single-story") or _phrase_present(low, "single story") or _phrase_present(low, "one story"):
            found["floors"] = 1
        elif _phrase_present(low, "two-story") or _phrase_present(low, "two story") or _phrase_present(low, "double story"):
            found["floors"] = 2

    # Underground basement levels
    m_bas = re.search(r"\b(\d+)\s*[-\s]*(?:level|levels|floor|tier|story)?\s*basement", low)
    if m_bas:
        found["include_basement"] = True
        found["basement_floors"] = max(1, min(5, int(m_bas.group(1))))
    elif any(_phrase_present(low, ph) for ph in ("basement", "underground parking", "sub-basement")):
        found["include_basement"] = True
        found.setdefault("basement_floors", 1)

    # Footprint / W x D x H expressions (multilingual + unit-aware via unit_parser)
    for pair in parse_dimension_pairs(raw):
        if pair.width_m >= 3.0 and pair.depth_m >= 3.0:
            found["width_m"] = pair.width_m
            found["depth_m"] = pair.depth_m
            found["length_m"] = max(pair.width_m, pair.depth_m)
            if pair.height_m is not None and 2.0 <= pair.height_m <= 200.0:
                found["height_m"] = pair.height_m
            break

    # Explicit named dimensions (multilingual + unit-aware)
    named_dims = parse_named_dimensions(raw)
    for key in (
        "width_m",
        "depth_m",
        "length_m",
        "span_length_m",
        "floor_height_m",
        "clearance_m",
        "height_m",
        "bay_spacing_m",
        "foundation_depth_m",
        "overhang_m",
    ):
        if key not in found and key in named_dims:
            found[key] = named_dims[key].value_m

    for key, pattern in (
        ("span_count", r"\b(\d+)\s*[-\s]*spans?\b"),
        ("girder_count", r"\b(\d+)\s*[-\s]*girders?\b"),
    ):
        if key not in found:
            m = re.search(pattern, low)
            if m:
                found[key] = int(float(m.group(1)))

    # Material grades
    m_conc = re.search(r"\bm\s*(20|25|30|35|40|45|50|55|60|70|80)\b", low)
    if m_conc:
        found["concrete_grade"] = f"M{m_conc.group(1)}"
    elif re.search(r"\b(?:c25/30|c30/37|c35/45|c40/50)\b", low):
        found["concrete_grade"] = re.search(r"\b(c\d+/\d+)\b", low).group(1).upper()

    for rg in _REBAR_ALL:
        if _phrase_present(low, rg):
            found["rebar_grade"] = rg.upper().replace("GRADE 60", "Grade 60")
            break

    m_steel = re.search(r"\b(e250|e350|e410|e450|s275|s355|s460|a992|a572)\b", low)
    if m_steel:
        found["structural_steel_grade"] = m_steel.group(1).upper()

    # Jurisdiction signals
    if any(_phrase_present(low, k) for k in ("is 456", "is 1893", "is 800", "is 875", "irc ", "nbc ", "indian code", "bengaluru", "mumbai", "delhi")):
        found["jurisdiction"] = "IN"
    elif any(_phrase_present(low, k) for k in ("aci 318", "asce 7", "aisc", "ibc ", "aashto", "us code")):
        found["jurisdiction"] = "US"
    elif any(_phrase_present(low, k) for k in ("eurocode", "en 1992", "en 1993", "en 1998", "eu code")):
        found["jurisdiction"] = "EU"
    elif any(_phrase_present(low, k) for k in ("bs 8110", "bs 5950", "british standard", "uk code")):
        found["jurisdiction"] = "UK"

    return found


def audit_requirement_consistency(
    profile: SemanticDesignProfile,
    dims: dict[str, Any],
    site_constraints: dict[str, Any] | None,
    *,
    massing_scores: list[tuple[str, int, list[str]]] | None = None,
    roof_scores: list[tuple[str, int, list[str]]] | None = None,
    foundation_scores: list[tuple[str, int, list[str]]] | None = None,
    material_scores: list[tuple[str, int, list[str]]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Identify physical/structural contradictions and unsupported engineering claims."""
    conflicts: list[dict[str, Any]] = []
    unsupported: list[dict[str, Any]] = list(profile.unsupported_requirements)

    floors = int(dims.get("floors") or 1)
    width_m = float(dims.get("width_m") or 20.0)
    depth_m = float(dims.get("depth_m") or 16.0)
    bay_x = float(dims.get("bay_spacing_x_m") or dims.get("bay_spacing_m") or 6.0)

    # 1. Conflicting massing / floors
    if profile.massing_style == "podium_tower" and floors <= 1:
        conflicts.append({
            "code": "PODIUM_TOWER_SINGLE_FLOOR",
            "severity": "HIGH",
            "message": "Requested podium + setback tower massing with only 1 floor; stepped tower volumes require >= 2 stories.",
            "resolution": "Preserved 1 floor as explicit height while flagging massing incompatibility for review.",
        })

    # 2. Floating or stilt house with underground basement
    if profile.include_basement and (profile.include_stilts or "floating" in profile.requested_spaces):
        conflicts.append({
            "code": "BASEMENT_ON_STILT_OR_FLOATING",
            "severity": "HIGH",
            "message": "Requested subterranean basement conflicts with elevated stilt / floating substructure request.",
            "resolution": "Preserved flagged conflict; requires geotechnical & flood-level resolution before excavation.",
        })

    # 3. Courtyard on an undersized footprint
    if profile.massing_style in ("courtyard", "atrium_twin") and min(width_m, depth_m) < 12.0:
        conflicts.append({
            "code": "COURTYARD_UNDERSIZED_FOOTPRINT",
            "severity": "MEDIUM",
            "message": f"Courtyard opening requested inside a narrow {width_m:.1f}m x {depth_m:.1f}m plan leaving <3m perimeter wing width.",
            "resolution": "Clamped central void clearance to maintain structurally viable perimeter bay widths.",
        })

    # 4. Requested footprint exceeds verified parcel buildable envelope (preserve dimensions & warn!)
    sc = site_constraints or {}
    inscr_w = sc.get("inscribedMaxWidthM")
    inscr_d = sc.get("inscribedMaxDepthM")
    if (
        isinstance(inscr_w, (int, float))
        and isinstance(inscr_d, (int, float))
        and inscr_w > 0
        and inscr_d > 0
        and (width_m > float(inscr_w) * 1.05 or depth_m > float(inscr_d) * 1.05)
    ):
        conflicts.append({
            "code": "FOOTPRINT_EXCEEDS_SITE_ENVELOPE",
            "severity": "HIGH",
            "message": (
                f"Requested footprint {width_m:.1f}m x {depth_m:.1f}m exceeds parcel setback-eroded envelope "
                f"({float(inscr_w):.1f}m x {float(inscr_d):.1f}m)."
            ),
            "resolution": "Preserved user dimensions without silent clamping; boundary variance or floor-count increase required.",
        })

    # 5. Material vs height feasibility check
    if profile.structural_system == "masonry_bearing" and floors > 5:
        conflicts.append({
            "code": "MASONRY_HEIGHT_LIMIT",
            "severity": "HIGH",
            "message": f"Unconfined / bearing masonry structural system requested for {floors} stories exceeds seismic height limits.",
            "resolution": "Flagged masonry height warning; recommend RCC moment-resisting frame + shear wall core.",
        })
    if profile.structural_system == "timber_glulam" and floors > 18:
        conflicts.append({
            "code": "TIMBER_HEIGHT_HIGH_RISE",
            "severity": "MEDIUM",
            "message": f"Mass timber system requested for {floors} stories requires hybrid concrete/steel core verification.",
            "resolution": "Preserved timber framing request and flagged high-rise hybrid core requirement.",
        })

    # 6. Contradictory multiple choices in the same prompt
    if massing_scores and len(massing_scores) > 1 and massing_scores[0][1] == massing_scores[1][1]:
        conflicts.append({
            "code": "AMBIGUOUS_MASSING_COMBINATION",
            "severity": "LOW",
            "message": f"Prompt mentions competing massing forms ({massing_scores[0][0]} vs {massing_scores[1][0]}).",
            "resolution": f"Selected {profile.massing_style} and documented competing signal.",
        })
    if roof_scores and len(roof_scores) > 1:
        conflicts.append({
            "code": "MULTIPLE_ROOF_FORMS_REQUESTED",
            "severity": "LOW",
            "message": f"Multiple distinct roof geometries mentioned ({', '.join(r[0] for r in roof_scores)}).",
            "resolution": f"Applied primary roof geometry '{profile.roof_style}'.",
        })
    if foundation_scores and len(foundation_scores) > 1:
        conflicts.append({
            "code": "MULTIPLE_FOUNDATION_SYSTEMS_REQUESTED",
            "severity": "MEDIUM",
            "message": f"Conflicting foundation systems mentioned ({', '.join(f[0] for f in foundation_scores)}).",
            "resolution": f"Applied highest-weighted foundation '{profile.foundation_preference or foundation_scores[0][0]}'.",
        })
    if bay_x > max(width_m, depth_m):
        conflicts.append({
            "code": "BAY_EXCEEDS_FOOTPRINT",
            "severity": "MEDIUM",
            "message": f"Requested bay spacing ({bay_x:.1f}m) exceeds plan footprint ({width_m:.1f}m x {depth_m:.1f}m).",
            "resolution": "Used single clear-span portal/beam bay across the requested footprint.",
        })

    return conflicts, unsupported


def build_semantic_design_spec(
    *,
    prompt_notes: str = "",
    overrides: dict[str, Any] | None = None,
    site_constraints: dict[str, Any] | None = None,
    structure_type: str | None = None,
    project_type: str | None = None,
    archetype: str | None = None,
    master_registry_id: str | None = None,
    capability_id: str | None = None,
    has_alignment: bool = False,
) -> SemanticExtractionResult:
    """Decompose brief + explicit parameters into orthogonal semantic specs."""
    ovr = dict(overrides or {})
    norm_text = _norm(prompt_notes)
    numeric = extract_numeric_parameters(prompt_notes)

    # 1. Domain & program classification
    program_matches: list[tuple[str, int, str, dict[str, Any]]] = []
    for prog_name, phrases, prog_arch, prog_meta in _PROGRAM_RULES:
        hits = [ph for ph in phrases if _phrase_present(norm_text, ph)]
        if hits:
            score = sum(max(1, len(h.split())) + (1 if "-" in h else 0) for h in hits)
            if prog_meta.get("specialist"):
                score += 4
            # Disambiguate bridge/civil structures from generic "building" mentions
            if prog_meta["category"] >= 6:
                score += 2
            program_matches.append((prog_name, score, prog_arch, {**prog_meta, "hits": hits}))
    program_matches.sort(key=lambda item: (-item[1], item[0]))

    prog_name = "general"
    prog_meta: dict[str, Any] = {}
    inferred_arch = archetype
    inferred_registry = master_registry_id

    if program_matches:
        prog_name, _, prog_arch, prog_meta = program_matches[0]
        if not archetype:
            inferred_arch = prog_arch
        if not inferred_registry and prog_meta.get("registry_id"):
            inferred_registry = prog_meta["registry_id"]

    resolved_project_type = (
        str(prog_meta.get("project_type") or "")
        or (structure_type if structure_type not in (None, "", "unclassified") else "")
        or (project_type if project_type not in (None, "", "unclassified") else "")
        or ("bridge" if has_alignment else "building")
    )
    if not inferred_arch:
        if resolved_project_type in ("flyover", "interchange"):
            inferred_arch = "flyover_viaduct"
        elif resolved_project_type in ("road", "railway", "tunnel"):
            inferred_arch = "road_corridor"
        elif resolved_project_type == "pipeline":
            inferred_arch = "pipeline_corridor"
        elif resolved_project_type == "retaining_wall":
            inferred_arch = "retaining_wall"
        elif resolved_project_type in ("water_tank", "wastewater"):
            inferred_arch = "water_tank"
        elif resolved_project_type == "culvert":
            inferred_arch = "box_culvert"
        elif resolved_project_type == "dam":
            inferred_arch = "custom_parametric"
        elif resolved_project_type == "substation":
            inferred_arch = "building_steel_frame"
        elif resolved_project_type == "solar_farm":
            inferred_arch = "industrial_truss_shed"
        elif resolved_project_type == "building":
            inferred_arch = "building_rcc_frame"
        else:
            inferred_arch = "bridge_i_girder" if has_alignment else "building_rcc_frame"

    # 2. Orthogonal facets for buildings & facilities
    massing_scores = _score_rules(norm_text, _MASSING_KEYWORDS)
    roof_scores = _score_rules(norm_text, _ROOF_KEYWORDS)
    facade_scores = _score_rules(norm_text, _FACADE_KEYWORDS)
    struct_scores = _score_rules(norm_text, _STRUCTURAL_SYSTEM_KEYWORDS)
    found_scores = _score_rules(norm_text, _FOUNDATION_KEYWORDS)

    # Structural system
    structural_system = str(
        ovr.get("structural_system")
        or (struct_scores[0][0] if struct_scores else "")
        or prog_meta.get("structural_system")
        or (
            "bridge_deck"
            if "bridge" in inferred_arch or inferred_arch == "flyover_viaduct"
            else "civil_corridor"
            if inferred_arch in ("road_corridor", "pipeline_corridor", "box_culvert", "retaining_wall", "water_tank")
            else "peb_truss"
            if inferred_arch == "industrial_truss_shed"
            else "steel_moment_frame"
            if inferred_arch == "building_steel_frame"
            else "rcc_moment_frame"
        )
    )

    # Allow structural system cues to upgrade building_rcc_frame -> building_steel_frame / industrial_truss_shed!
    if not archetype and inferred_arch in ("building_rcc_frame", "building_steel_frame", "industrial_truss_shed"):
        if structural_system in ("steel_moment_frame", "composite_steel_rcc", "diagrid_braced"):
            inferred_arch = "building_steel_frame"
        elif structural_system == "peb_truss":
            inferred_arch = "industrial_truss_shed"

    # Massing style: explicit override > semantic keyword > program default > site suggestion > rectangular
    massing_style = str(
        ovr.get("massing_style")
        or (massing_scores[0][0] if massing_scores else "")
        or prog_meta.get("massing_style")
        or "rectangular"
    )
    roof_style = str(
        ovr.get("roof_style")
        or (roof_scores[0][0] if roof_scores else "")
        or prog_meta.get("roof_style")
        or ("gable" if inferred_arch == "industrial_truss_shed" else "flat")
    )
    facade_style = str(
        ovr.get("facade_style")
        or (facade_scores[0][0] if facade_scores else "")
        or prog_meta.get("facade_style")
        or ("mixed" if inferred_arch == "building_rcc_frame" else "curtain_wall" if inferred_arch == "building_steel_frame" else "composite_cladding")
    )

    # Explicit overrides & dimensions provenance
    dims: dict[str, Any] = {}
    provenance: dict[str, dict[str, Any]] = {}
    explicit_overrides: list[str] = []

    def _apply_dim(key: str, val: Any, source: str) -> None:
        if val is None:
            return
        dims[key] = val
        provenance[key] = {"value": val, "source": source}
        if source in ("explicit_param", "user_prompt") and key not in explicit_overrides:
            explicit_overrides.append(key)

    # Explicit parameters override everything
    for k in (
        "floors", "width_m", "depth_m", "length_m", "height_m", "floor_height_m",
        "span_length_m", "clearance_m", "bay_spacing_m", "bay_spacing_x_m", "bay_spacing_y_m",
        "foundation_depth_m", "span_count", "girder_count", "site_bearing_deg",
        "massing_style", "roof_style", "facade_style", "structural_system",
        "piles_per_cap", "pile_diameter_m", "overhang_m",
    ):
        if ovr.get(k) is not None:
            _apply_dim(k, ovr[k], "explicit_param")

    # Numeric params extracted from prompt override site defaults!
    for k, val in numeric.items():
        if k in ("concrete_grade", "rebar_grade", "structural_steel_grade", "jurisdiction"):
            continue
        if k not in dims:
            _apply_dim(k, val, "user_prompt")
            if k == "bay_spacing_m":
                _apply_dim("bay_spacing_x_m", val, "user_prompt")
                _apply_dim("bay_spacing_y_m", val, "user_prompt")

    # Apply semantic non-numeric flags with provenance
    for k, val in (
        ("massing_style", massing_scores[0][0] if massing_scores else ovr.get("massing_style")),
        ("roof_style", roof_scores[0][0] if roof_scores else ovr.get("roof_style")),
        ("facade_style", facade_scores[0][0] if facade_scores else ovr.get("facade_style")),
        ("structural_system", struct_scores[0][0] if struct_scores else ovr.get("structural_system")),
    ):
        if val is not None and k not in provenance:
            src = "explicit_param" if ovr.get(k) is not None else "user_prompt"
            provenance[k] = {"value": val, "source": src}
            if k not in explicit_overrides:
                explicit_overrides.append(k)

    # Foundation preference: explicit override > prompt keyword > None (brief chooses based on load/floors)
    foundation_pref = (
        ovr.get("foundation_type")
        or (found_scores[0][0] if found_scores else None)
    )
    if foundation_pref:
        src = "explicit_param" if ovr.get("foundation_type") else "user_prompt"
        provenance["foundation_type"] = {"value": foundation_pref, "source": src}
        explicit_overrides.append("foundation_type")

    # Program defaults for dimensions ONLY where user didn't specify
    for dk, pk in (("floors", "default_floors"), ("width_m", "default_w"), ("depth_m", "default_d"), ("floor_height_m", "floor_h")):
        if dk not in dims and prog_meta.get(pk) is not None:
            _apply_dim(dk, prog_meta[pk], "program_default")

    # Feature flags from prompt + overrides
    include_balconies = bool(
        ovr.get("include_balconies")
        if ovr.get("include_balconies") is not None
        else any(_phrase_present(norm_text, k) for k in ("balcony", "balconies", "veranda", "terrace deck", "loggia"))
        or prog_meta.get("balconies", False)
    )
    include_helipad = bool(
        ovr.get("include_helipad")
        if ovr.get("include_helipad") is not None
        else any(_phrase_present(norm_text, k) for k in ("helipad", "helicopter pad", "roof helideck"))
    )
    include_crane_runway = bool(
        ovr.get("include_crane_runway")
        if ovr.get("include_crane_runway") is not None
        else any(_phrase_present(norm_text, k) for k in ("eot crane", "overhead crane", "gantry crane", "crane beam", "crane runway"))
    )
    include_pt = bool(
        ovr.get("include_post_tensioned_slabs")
        if ovr.get("include_post_tensioned_slabs") is not None
        else any(_phrase_present(norm_text, k) for k in ("post-tensioned", "post tensioned", "pt slab", "tendon", "prestressed"))
    )
    include_solar = bool(
        ovr.get("include_solar_canopy")
        if ovr.get("include_solar_canopy") is not None
        else any(_phrase_present(norm_text, k) for k in ("solar roof", "rooftop solar", "photovoltaic", "pv array", "bess"))
    )
    include_stilts = bool(
        ovr.get("include_stilts")
        if ovr.get("include_stilts") is not None
        else any(_phrase_present(norm_text, k) for k in ("stilt", "stilts", "elevated on stilts", "pilotis"))
    )
    include_basement = bool(
        ovr.get("include_basement")
        if ovr.get("include_basement") is not None
        else numeric.get("include_basement", False)
    )
    basement_floors = int(ovr.get("basement_floors") or numeric.get("basement_floors") or (1 if include_basement else 0))

    # MEPF subsystem selection
    mepf_subsystems: list[str] = []
    for sub, kws in (
        ("hvac", ("hvac", "ahu", "chilled water", "ductwork", "mechanical", "air conditioning", "mepf", "mep")),
        ("electrical", ("electrical", "switchgear", "cable tray", "transformer", "mdb", "busbar", "mepf", "mep")),
        ("plumbing", ("plumbing", "water supply", "sanitary", "drainage riser", "pump", "mepf", "mep")),
        ("fire", ("fire", "sprinkler", "hydrant", "riser", "life safety", "mepf", "mep")),
        ("solar_bess", ("solar", "bess", "pv", "microgrid")),
        ("shm", ("shm", "structural health", "sensor", "accelerometer", "smart building", "bms")),
    ):
        if any(_phrase_present(norm_text, kw) for kw in kws):
            mepf_subsystems.append(sub)
    no_mepf = any(_phrase_present(norm_text, k) for k in ("no mep", "without mepf", "structure only", "bare frame", "shell and core only"))
    is_building_like = inferred_arch in ("building_rcc_frame", "building_steel_frame", "industrial_truss_shed") or prog_name in (
        "hospital", "office", "residential", "hotel", "retail", "school", "museum", "sports_arena", "parking", "warehouse"
    )
    if ovr.get("include_mepf") is not None:
        include_mepf = bool(ovr["include_mepf"])
    elif no_mepf:
        include_mepf = False
    elif mepf_subsystems or (is_building_like and prog_name != "warehouse"):
        include_mepf = True
        if not mepf_subsystems:
            mepf_subsystems = ["hvac", "electrical", "plumbing", "fire"]
    else:
        include_mepf = False

    # Spaces & room keywords mentioned
    requested_spaces: list[str] = []
    for space_tag in (
        "lobby", "atrium", "ward", "operating theatre", "emergency", "corridor", "classroom",
        "auditorium", "office floor", "conference", "retail podium", "apartments", "penthouse",
        "rooftop garden", "terrace", "parking deck", "loading bay", "floating", "courtyard",
    ):
        if _phrase_present(norm_text, space_tag):
            requested_spaces.append(space_tag)

    # Unsupported requirement scanning
    unsupported_claims: list[dict[str, Any]] = []
    for title, phrases, reason, modeled in _UNSUPPORTED_CONCEPTS:
        hits = [p for p in phrases if _phrase_present(norm_text, p)]
        if hits:
            unsupported_claims.append({
                "requirement": title,
                "matched_phrases": hits,
                "status": "UNSUPPORTED",
                "reason": reason,
                "what_was_modeled": modeled,
            })

    overhang_m = float(dims.get("overhang_m") or (2.2 if massing_style in ("pavilion", "cantilever_overhang") or roof_style in ("gable", "hip", "cantilever_canopy") else 1.0))
    podium_floors = ovr.get("podium_floors")
    if podium_floors is None and massing_style == "podium_tower":
        fl_eff = int(dims.get("floors") or 4)
        podium_floors = max(1, min(fl_eff - 1, 2)) if fl_eff >= 2 else 1

    profile = SemanticDesignProfile(
        program_type=prog_name,
        massing_style=massing_style,
        roof_style=roof_style,
        facade_style=facade_style,
        structural_system=structural_system,
        foundation_preference=str(foundation_pref) if foundation_pref else None,
        courtyard_ratio=float(ovr.get("courtyard_ratio") or 0.42),
        podium_floors=podium_floors,
        tower_setback_ratio=float(ovr.get("tower_setback_ratio") or 0.65),
        overhang_m=min(12.0, max(0.0, overhang_m)),
        include_mepf=include_mepf,
        mepf_subsystems=mepf_subsystems,
        include_balconies=include_balconies,
        include_interior_partitions=bool(ovr.get("include_interior_partitions", is_building_like)),
        include_basement=include_basement,
        basement_floors=basement_floors,
        include_helipad=include_helipad,
        include_crane_runway=include_crane_runway,
        include_post_tensioned_slabs=include_pt,
        include_solar_canopy=include_solar,
        include_stilts=include_stilts,
        requested_spaces=requested_spaces,
        explicit_overrides=explicit_overrides,
        requirement_provenance=provenance,
        unsupported_requirements=unsupported_claims,
        conflicting_requirements=[],
    )

    conflicts, unsupported = audit_requirement_consistency(
        profile,
        dims,
        site_constraints,
        massing_scores=massing_scores,
        roof_scores=roof_scores,
        foundation_scores=found_scores,
        material_scores=struct_scores,
    )
    profile.conflicting_requirements = conflicts
    profile.unsupported_requirements = unsupported

    materials = {
        k: v
        for k, v in {
            "concrete_grade": ovr.get("concrete_grade") or numeric.get("concrete_grade"),
            "rebar_grade": ovr.get("rebar_grade") or numeric.get("rebar_grade"),
            "structural_steel_grade": ovr.get("structural_steel_grade") or numeric.get("structural_steel_grade"),
        }.items()
        if v
    }
    jurisdiction = ovr.get("jurisdiction") or numeric.get("jurisdiction")

    # Choose concrete default foundation if user didn't specify
    default_fnd = str(
        foundation_pref
        or ("pile_group" if ("bridge" in inferred_arch or inferred_arch == "flyover_viaduct" or int(dims.get("floors") or 1) >= 6 or include_basement) else "stepped_footing")
    )

    report = {
        "program_type": profile.program_type,
        "massing_style": profile.massing_style,
        "roof_style": profile.roof_style,
        "facade_style": profile.facade_style,
        "structural_system": profile.structural_system,
        "foundation_type": default_fnd,
        "include_mepf": profile.include_mepf,
        "mepf_subsystems": list(profile.mepf_subsystems),
        "explicit_overrides": list(explicit_overrides),
        "requirement_provenance": provenance,
        "conflicting_requirements": conflicts,
        "unsupported_requirements": unsupported,
    }
    candidates = [
        {"program": m[0], "score": m[1], "archetype": m[2], "registry_id": m[3].get("registry_id")}
        for m in program_matches[:4]
    ]

    return SemanticExtractionResult(
        semantic_profile=profile,
        archetype=inferred_arch,
        master_registry_id=inferred_registry,
        capability_id=capability_id,
        structure_type=resolved_project_type,
        foundation_type=default_fnd,
        dimensions=dims,
        materials=materials,
        jurisdiction=jurisdiction,
        explicit_overrides=explicit_overrides,
        unsupported_requirements=unsupported,
        conflicting_requirements=conflicts,
        requirements_report=report,
        candidate_matches=candidates,
    )
