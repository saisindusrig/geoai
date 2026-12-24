"""First-Principles Positive-Admitted Bespoke Spatial & Structural Planner (Wave 7).

Decomposes bespoke architectural/structural briefs (curved/helical/freeform shells,
asymmetrical multi-storey grids, non-orthogonal ramps/cantilevers, diagrid and
cable-stayed canopies) into coordinated structural/spatial/MEPF zones, load paths,
support kinematics, `UniversalStructureBlueprint` + `FreeformRecipeSpec` recipes,
and zero-jargon plain-English clarification questions.

Enforces strict positive admission: fails closed (`AmbiguousStructureIntentError` or
`UnsupportedStructureTypeError`) on empty, vague, ungrounded, floating, or
regulated/unsupported briefs.
"""

from __future__ import annotations

from hashlib import sha256
import math
import re
from typing import Any, Literal
import unicodedata

from app.domain.routing_errors import (
    AmbiguousStructureIntentError,
    UnsupportedStructureTypeError,
)
from app.domain.universal_blueprint import (
    BespokeAssemblyPlan,
    BespokeSpecialistBadge,
    BespokeZoneDecomposition,
    BlueprintMember,
    BlueprintNode,
    BlueprintSurface,
    UniversalStructureBlueprint,
)
from app.domain.universal_component import FreeformBooleanShapeSpec, FreeformRecipeSpec

# ---------------------------------------------------------------------------
# Allowlisted Bespoke Functional / Occupancy Domains & Morphologies
# ---------------------------------------------------------------------------

_BESPOKE_OCCUPANCY_DOMAINS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("cultural_pavilion", ("pavilion", "expo pavilion", "visitor pavilion", "park pavilion", "bandstand")),
    ("glazed_atrium", ("atrium", "wintergarden", "winter garden", "conservatory", "skylight court")),
    ("longspan_canopy", ("canopy", "portico", "porte cochere", "shade canopy", "plaza roof")),
    ("diagrid_tower", ("diagrid", "twisted tower", "observation tower", "feature tower")),
    ("pedestrian_bridge", ("footbridge", "pedestrian bridge", "skybridge", "curved walkway")),
    ("amphitheater", ("amphitheater", "amphitheatre", "bandshell", "acoustic shell", "outdoor stage")),
    ("cultural_hall", ("museum", "gallery", "exhibition hall", "cultural center", "cultural centre")),
    ("asymmetrical_hall", ("asymmetrical", "asymmetric", "multi-storey hall", "multi-story hall", "cantilevered wing", "freeform hall")),
    ("helical_ramp_structure", ("helical ramp", "spiral ramp", "observation ramp", "sculptural ramp")),
    ("transit_concourse", ("concourse", "transit canopy", "ferry terminal", "station canopy")),
)

_MORPHOLOGY_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("curved_shell", ("curved", "shell", "vault", "dome", "parabolic", "catenary", "hypar", "double-curved", "freeform", "biomimetic", "ovoid")),
    ("helical_ramp", ("helical", "spiral", "helix", "ramp")),
    ("twisted_diagrid", ("twisted", "twist", "diagrid")),
    ("cable_stayed_canopy", ("cable-stayed", "cable stayed", "stay cable", "tensile", "stayed canopy")),
    ("cantilever_canopy", ("cantilever", "cantilevered", "overhang")),
    ("asymmetrical_grid", ("asymmetrical", "asymmetric", "non-orthogonal", "multi-storey", "multi-story", "offset grid")),
    ("freeform_boolean", ("boolean", "voided", "sculpted", "carved", "oculus")),
)

# Regulated / unsupported / nonsense tokens that MUST fail closed
_DISALLOWED_UNGROUNDED_TOKENS: tuple[str, ...] = (
    "quantum",
    "plutonium",
    "uranium",
    "enrichment",
    "nuclear",
    "reactor",
    "fusion",
    "weapon",
    "missile",
    "warhead",
    "blargle",
    "floozy",
    "starship",
    "spaceship",
    "teleport",
    "wormhole",
    "manifold",
    "xyz",
)

_VAGUE_ONLY_TERMS: frozenset[str] = frozenset({
    "structure",
    "building",
    "thing",
    "something",
    "anything",
    "custom",
    "bespoke",
    "project",
    "design",
    "make",
    "build",
    "create",
    "generate",
    "cool",
    "nice",
    "big",
    "weird",
    "strange",
    "mystery",
})

_DIMENSION_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(?:m\b|meter|meters|metre|metres|ft\b|feet|storey|storeys|story|stories|floor|floors|level|levels|kpa|kn/m2|m/s)\b",
    re.IGNORECASE,
)
_SPAN_PAIR_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(?:m|meter|meters|metre|metres)?\s*[x×by]+\s*(\d+(?:\.\d+)?)\s*(?:m|meter|meters|metre|metres)?(?:\s*[x×by]+\s*(\d+(?:\.\d+)?)\s*(?:m|meter|meters|metre|metres)?)?",
    re.IGNORECASE,
)
_STOREY_RE = re.compile(r"(\d+)\s*[-\s]?(?:storey|storeys|story|stories|floor|floors|level|levels)\b", re.IGNORECASE)
_CANTILEVER_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:m|meter|meters|metre|metres)?\s*(?:cantilever|overhang)", re.IGNORECASE)
_HEIGHT_RE = re.compile(r"(?:height|tall|high|clear\s*height|eave|ridge)\s*(?:of|:|=)?\s*(\d+(?:\.\d+)?)\s*(?:m|meter|meters|metre|metres)?", re.IGNORECASE)
_HEIGHT_TRAIL_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:m|meter|meters|metre|metres)\s*(?:tall|high|clear|height)", re.IGNORECASE)


def _norm(text: str) -> str:
    cleaned = unicodedata.normalize("NFKC", text or "").casefold()
    return re.sub(r"\s+", " ", cleaned).strip()


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", _norm(text))


def _contains_token_phrase(norm_text: str, phrase: str) -> bool:
    pat = r"(?<!\w)" + re.sub(r"[\s_-]+", r"[\\s_-]+", re.escape(phrase.casefold())) + r"(?!\w)"
    return bool(re.search(pat, norm_text))


def detect_bespoke_occupancy_domain(brief: str) -> str | None:
    """Resolve brief positively to an allowlisted bespoke functional/occupancy domain."""
    nt = _norm(brief)
    if not nt:
        return None
    for domain_id, keywords in _BESPOKE_OCCUPANCY_DOMAINS:
        for kw in keywords:
            if _contains_token_phrase(nt, kw):
                return domain_id
    return None


def detect_bespoke_morphologies(brief: str) -> list[str]:
    """Identify distinct structural/spatial morphologies requested in the brief."""
    nt = _norm(brief)
    found: list[str] = []
    for morph, keywords in _MORPHOLOGY_KEYWORDS:
        if any(_contains_token_phrase(nt, kw) for kw in keywords):
            found.append(morph)
    return found


def has_disallowed_or_ungrounded_tokens(brief: str) -> str | None:
    """Return offending token if brief contains regulated/nuclear/nonsense terms."""
    nt = _norm(brief)
    for tok in _DISALLOWED_UNGROUNDED_TOKENS:
        if _contains_token_phrase(nt, tok):
            return tok
    return None


def extract_bespoke_physical_params(
    brief: str,
    *,
    overrides: dict[str, Any] | None = None,
    site_context: dict[str, Any] | None = None,
    ingested_artifacts: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], bool, list[str]]:
    """Extract deterministic SI envelope parameters and verify physical grounding.

    Returns ``(params_dict, has_physical_grounding, assumed_inputs)``.
    """
    ov = dict(overrides or {})
    sc = dict(site_context or {})
    arts = [a for a in (ingested_artifacts or []) if isinstance(a, dict)]
    assumed: list[str] = []

    has_explicit_dim_in_text = bool(_DIMENSION_RE.search(brief or "") or _SPAN_PAIR_RE.search(brief or ""))
    has_override_dims = any(
        isinstance(ov.get(k), (int, float)) and float(ov[k]) > 0.0
        for k in ("span_m", "width_m", "length_m", "depth_m", "height_m", "floors", "cantilever_m")
    )
    has_artifact_dims = any(
        a.get("kind") in ("dxf", "ifc", "step", "stp", "cad", "dwg")
        or a.get("format") in ("dxf", "ifc", "step", "stp")
        or bool(a.get("bounds_m") or a.get("dimensions_m"))
        for a in arts
    )

    has_grounding = bool(has_explicit_dim_in_text or has_override_dims or has_artifact_dims)

    span_m = float(ov.get("span_m") or ov.get("length_m") or 0.0)
    width_m = float(ov.get("width_m") or ov.get("depth_m") or 0.0)
    height_m = float(ov.get("height_m") or ov.get("clear_height_m") or 0.0)
    floors = int(ov.get("floors") or 0)
    cantilever_m = float(ov.get("cantilever_m") or 0.0)

    m_pair = _SPAN_PAIR_RE.search(brief or "")
    if m_pair:
        if span_m <= 0.0:
            span_m = float(m_pair.group(1))
        if width_m <= 0.0:
            width_m = float(m_pair.group(2))
        if height_m <= 0.0 and m_pair.group(3):
            height_m = float(m_pair.group(3))

    if floors <= 0:
        m_st = _STOREY_RE.search(brief or "")
        if m_st:
            floors = max(1, min(12, int(m_st.group(1))))

    if cantilever_m <= 0.0:
        m_cant = _CANTILEVER_RE.search(brief or "")
        if m_cant:
            cantilever_m = float(m_cant.group(1))

    if height_m <= 0.0:
        m_h = _HEIGHT_RE.search(brief or "") or _HEIGHT_TRAIL_RE.search(brief or "")
        if m_h:
            height_m = float(m_h.group(1))

    if span_m <= 0.0:
        # Pick largest meter mention if no WxD pair matched
        nums = [
            float(m.group(1))
            for m in _DIMENSION_RE.finditer(brief or "")
            if "storey" not in m.group(0).lower()
            and "story" not in m.group(0).lower()
            and "floor" not in m.group(0).lower()
            and "kpa" not in m.group(0).lower()
        ]
        if nums:
            span_m = max(8.0, min(80.0, max(nums)))

    # Clamp / fill sane architectural defaults for unstated secondary values while logging ASSUMED
    if span_m <= 0.0:
        span_m = 16.0
        assumed.append("primary_span_m=16.0 (ASSUMED)")
    else:
        span_m = max(6.0, min(60.0, span_m))

    if width_m <= 0.0:
        width_m = round(max(6.0, min(40.0, span_m * 0.75)), 2)
        assumed.append(f"secondary_width_m={width_m} (ASSUMED)")
    else:
        width_m = max(5.0, min(50.0, width_m))

    if floors <= 0:
        floors = 2 if any(k in _norm(brief) for k in ("multi-storey", "multi-story", "tower", "diagrid", "mezzanine")) else 1
    if height_m <= 0.0:
        height_m = round(max(4.5, floors * 4.0), 2)
        assumed.append(f"clear_height_m={height_m} (ASSUMED)")
    else:
        height_m = max(3.2, min(48.0, height_m))

    if cantilever_m <= 0.0:
        cantilever_m = round(max(4.0, min(7.0, span_m * 0.25)), 2)
    else:
        cantilever_m = max(2.5, min(18.0, cantilever_m))

    soil_kpa = float(ov.get("soil_bearing_kpa") or sc.get("soil_bearing_kpa") or 0.0)
    if soil_kpa <= 0.0:
        soil_kpa = 220.0
        assumed.append("soil_bearing_kpa=220.0 (ASSUMED)")
    wind_ms = float(ov.get("wind_speed_m_s") or ov.get("wind_speed_ms") or sc.get("wind_speed_m_s") or 0.0)
    if wind_ms <= 0.0:
        wind_ms = 39.0
        assumed.append("wind_speed_m_s=39.0 (ASSUMED)")
    seismic_z = float(ov.get("seismic_zone_factor") or sc.get("seismic_zone_factor") or 0.0)
    if seismic_z <= 0.0:
        seismic_z = 0.16
        assumed.append("seismic_zone_factor=0.16 (ASSUMED)")

    params = {
        "span_m": round(span_m, 2),
        "width_m": round(width_m, 2),
        "height_m": round(height_m, 2),
        "floors": floors,
        "cantilever_m": round(cantilever_m, 2),
        "soil_bearing_kpa": round(soil_kpa, 1),
        "wind_speed_m_s": round(wind_ms, 1),
        "seismic_zone_factor": round(seismic_z, 3),
        "soil_bearing_source": "USER_GEOTECH_REPORT" if (ov.get("soil_bearing_kpa") or sc.get("soil_bearing_kpa")) else "ASSUMED_GEOTECH_DEFAULT",
    }
    return params, has_grounding, assumed


def _plain_english_clarifications(
    *,
    occupancy_domain: str | None,
    morphologies: list[str],
    assumed_inputs: list[str],
) -> list[str]:
    """Generate concise zero-jargon questions for building owners / non-engineers."""
    questions: list[str] = []
    if not occupancy_domain:
        questions.append(
            "What will people mainly use this structure for (public exhibition pavilion, covered plaza canopy, pedestrian bridge, or multi-level hall)?"
        )
    if any("primary_span_m" in a or "clear_height_m" in a for a in assumed_inputs):
        questions.append(
            "Roughly how wide, long, and tall should the covered space be (for example: 16m x 12m with 5m clear ceiling height)?"
        )
    if any("soil_bearing_kpa" in a for a in assumed_inputs):
        questions.append(
            "Do you have a soil test report for this plot, or should we keep foundation sizes preliminary until site testing?"
        )
    if "helical_ramp" in morphologies:
        questions.append(
            "Should the spiral walkway be wheelchair-accessible (gentle 1:12 slope) with solid weather protection overhead?"
        )
    if "cable_stayed_canopy" in morphologies:
        questions.append(
            "Is this canopy fully open around the sides, or should side glass screens protect visitors from wind and rain?"
        )
    return questions[:4]


def _build_dome_shell_grid(
    cx: float,
    cy: float,
    span_x: float,
    span_y: float,
    base_z: float,
    rise_z: float,
    nx: int = 4,
    ny: int = 4,
) -> list[list[tuple[float, float, float]]]:
    hx, hy = 0.5 * span_x, 0.5 * span_y
    grid: list[list[tuple[float, float, float]]] = []
    for r in range(ny + 1):
        v = -1.0 + 2.0 * (r / ny)
        row: list[tuple[float, float, float]] = []
        for c in range(nx + 1):
            u = -1.0 + 2.0 * (c / nx)
            # Smooth double-curved parabolic dome meeting perimeter eaves at corners
            dome_z = base_z + rise_z * max(0.0, 1.0 - 0.50 * (u * u + v * v))
            row.append((round(cx + u * hx, 4), round(cy + v * hy, 4), round(dome_z, 4)))
        grid.append(row)
    return grid


def _append_curved_shell_zone(
    *,
    zone_id: str,
    title: str,
    occupancy_domain: str,
    origin_x: float,
    span_x: float,
    span_y: float,
    eave_h: float,
    nodes: list[BlueprintNode],
    members: list[BlueprintMember],
    surfaces: list[BlueprintSurface],
) -> tuple[BespokeZoneDecomposition, FreeformRecipeSpec]:
    hx = min(8.0, max(3.5, 0.5 * span_x))
    hy = min(7.0, max(3.0, 0.5 * span_y))
    rise_z = round(max(1.2, min(3.2, 0.16 * (2.0 * hx))), 3)

    b1, b2, b3, b4 = f"{zone_id}_b1", f"{zone_id}_b2", f"{zone_id}_b3", f"{zone_id}_b4"
    t1, t2, t3, t4 = f"{zone_id}_t1", f"{zone_id}_t2", f"{zone_id}_t3", f"{zone_id}_t4"

    nodes.extend([
        BlueprintNode(id=b1, xyz_m=(origin_x - hx, -hy, 0.0), restraint="fixed", group=zone_id),
        BlueprintNode(id=b2, xyz_m=(origin_x + hx, -hy, 0.0), restraint="fixed", group=zone_id),
        BlueprintNode(id=b3, xyz_m=(origin_x + hx, hy, 0.0), restraint="fixed", group=zone_id),
        BlueprintNode(id=b4, xyz_m=(origin_x - hx, hy, 0.0), restraint="fixed", group=zone_id),
        BlueprintNode(id=t1, xyz_m=(origin_x - hx, -hy, eave_h), restraint="none", group=zone_id),
        BlueprintNode(id=t2, xyz_m=(origin_x + hx, -hy, eave_h), restraint="none", group=zone_id),
        BlueprintNode(id=t3, xyz_m=(origin_x + hx, hy, eave_h), restraint="none", group=zone_id),
        BlueprintNode(id=t4, xyz_m=(origin_x - hx, hy, eave_h), restraint="none", group=zone_id),
    ])

    for idx, (bi, ti) in enumerate(((b1, t1), (b2, t2), (b3, t3), (b4, t4)), start=1):
        members.append(
            BlueprintMember(
                id=f"{zone_id}_col_{idx}",
                name=f"Pavilion Perimeter Column {idx}",
                role="column",
                node_i=bi,
                node_j=ti,
                catalog_id="str_steel_i_section",
                variant_id="ISHB-350",
                group=zone_id,
            )
        )

    for idx, (ni, nj) in enumerate(((t1, t2), (t2, t3), (t3, t4), (t4, t1)), start=1):
        members.append(
            BlueprintMember(
                id=f"{zone_id}_arch_{idx}",
                name=f"Curved Edge Arch Rib {idx}",
                role="arch_rib",
                node_i=ni,
                node_j=nj,
                catalog_id="str_steel_hollow_section",
                variant_id="CHS-250X12",
                curve_type="parabolic_arch",
                curve_rise_m=round(rise_z * 0.55, 3),
                curve_segments=6,
                group=zone_id,
            )
        )

    # Diagonal lateral braces on all four perimeter bays plus roof diaphragm tie for 3D stability
    members.extend([
        BlueprintMember(
            id=f"{zone_id}_br_1",
            name="Lateral CHS Brace 1",
            role="brace",
            node_i=b1,
            node_j=t2,
            catalog_id="str_steel_hollow_section",
            variant_id="CHS-250X12",
            end_release_i="pinned",
            end_release_j="pinned",
            group=zone_id,
        ),
        BlueprintMember(
            id=f"{zone_id}_br_2",
            name="Lateral CHS Brace 2",
            role="brace",
            node_i=b4,
            node_j=t3,
            catalog_id="str_steel_hollow_section",
            variant_id="CHS-250X12",
            end_release_i="pinned",
            end_release_j="pinned",
            group=zone_id,
        ),
        BlueprintMember(
            id=f"{zone_id}_br_3",
            name="Lateral CHS Brace 3",
            role="brace",
            node_i=b1,
            node_j=t4,
            catalog_id="str_steel_hollow_section",
            variant_id="CHS-250X12",
            end_release_i="pinned",
            end_release_j="pinned",
            group=zone_id,
        ),
        BlueprintMember(
            id=f"{zone_id}_br_4",
            name="Lateral CHS Brace 4",
            role="brace",
            node_i=b3,
            node_j=t2,
            catalog_id="str_steel_hollow_section",
            variant_id="CHS-250X12",
            end_release_i="pinned",
            end_release_j="pinned",
            group=zone_id,
        ),
        BlueprintMember(
            id=f"{zone_id}_roof_diag",
            name="Roof Diaphragm Diagonal Tie",
            role="brace",
            node_i=t1,
            node_j=t3,
            catalog_id="str_steel_hollow_section",
            variant_id="CHS-168X6",
            end_release_i="pinned",
            end_release_j="pinned",
            group=zone_id,
        ),
    ])

    world_grid = _build_dome_shell_grid(origin_x, 0.0, 2.0 * hx, 2.0 * hy, eave_h, rise_z, nx=4, ny=4)
    local_grid = _build_dome_shell_grid(0.0, 0.0, 2.0 * hx, 2.0 * hy, -0.5 * rise_z, rise_z, nx=4, ny=4)

    surfaces.append(
        BlueprintSurface(
            id=f"{zone_id}_shell",
            name=f"{title} Double-Curved Shell",
            kind="thin_shell",
            catalog_id="str_longspan_dome_shell",
            variant_id="FREEFORM-SHELL-16X16",
            grid_xyz_m=world_grid,
            support_node_ids=[t1, t2, t3, t4],
            thickness_mm=120.0,
            curvature_rise_m=rise_z,
            dead_load_kn_m2=1.0,
            live_load_kn_m2=1.5,
            wind_pressure_kn_m2=0.85,
            group=zone_id,
        )
    )

    recipe = FreeformRecipeSpec(
        operation="freeform_shell",
        shell_grid_m=local_grid,
        shell_thickness_mm=120.0,
    )
    zone = BespokeZoneDecomposition(
        zone_id=zone_id,
        title=title,
        occupancy_domain=occupancy_domain,
        structural_system="Curved Steel Edge Arches + Double-Curved Thin Shell",
        morphology="curved_shell",
        catalog_id="str_longspan_dome_shell",
        variant_id="FREEFORM-SHELL-16X16",
        profile="freeform_shell",
        origin_m=(round(origin_x, 3), 0.0, 0.0),
        yaw_deg=0.0,
        load_path_summary=(
            "Double-curved shell roof transfers gravity & wind uplift to parabolic perimeter arch ribs, "
            "down steel H-columns and diagonal CHS braces into fixed foundation pads."
        ),
    )
    return zone, recipe


def _append_helical_ramp_zone(
    *,
    zone_id: str,
    title: str,
    occupancy_domain: str,
    origin_x: float,
    radius_m: float,
    top_h: float,
    nodes: list[BlueprintNode],
    members: list[BlueprintMember],
) -> tuple[BespokeZoneDecomposition, FreeformRecipeSpec]:
    r_core = max(2.2, min(4.0, radius_m * 0.45))
    r_outer = max(4.8, min(7.5, radius_m))
    # 4 grounded core columns in square >= 3.2m spacing so footings never touch
    core_b = []
    core_t = []
    offsets = [(-r_core, -r_core), (r_core, -r_core), (r_core, r_core), (-r_core, r_core)]
    for i, (dx, dy) in enumerate(offsets, start=1):
        nb = f"{zone_id}_cb{i}"
        nt = f"{zone_id}_ct{i}"
        core_b.append(nb)
        core_t.append(nt)
        nodes.append(BlueprintNode(id=nb, xyz_m=(origin_x + dx, dy, 0.0), restraint="fixed", group=zone_id))
        nodes.append(BlueprintNode(id=nt, xyz_m=(origin_x + dx, dy, top_h), restraint="none", group=zone_id))
        members.append(
            BlueprintMember(
                id=f"{zone_id}_corecol_{i}",
                name=f"Helical Core Support Column {i}",
                role="column",
                node_i=nb,
                node_j=nt,
                catalog_id="str_steel_i_section",
                variant_id="ISHB-350",
                group=zone_id,
            )
        )

    for i in range(4):
        ni = core_t[i]
        nj = core_t[(i + 1) % 4]
        members.append(
            BlueprintMember(
                id=f"{zone_id}_ring_{i+1}",
                name=f"Core Ring Tie {i+1}",
                role="beam",
                node_i=ni,
                node_j=nj,
                catalog_id="str_steel_i_section",
                variant_id="ISMB-300",
                group=zone_id,
            )
        )
    for b_idx in range(4):
        members.append(
            BlueprintMember(
                id=f"{zone_id}_core_brace_{b_idx+1}",
                name=f"Core Lateral Brace {b_idx+1}",
                role="brace",
                node_i=core_b[b_idx],
                node_j=core_t[(b_idx + 1) % 4],
                catalog_id="str_steel_hollow_section",
                variant_id="CHS-250X12",
                end_release_i="pinned",
                end_release_j="pinned",
                group=zone_id,
            )
        )

    # Helical ramp outer spine nodes ascending around the core, tied radially back to core columns
    n_ramp = 5
    ramp_nodes: list[str] = []
    spine_local: list[tuple[float, float, float]] = []
    r_outer = max(r_core + 4.2, r_outer)
    for k in range(n_ramp):
        frac = k / (n_ramp - 1)
        ang = frac * math.pi * 1.5
        lx = r_outer * math.cos(ang)
        ly = r_outer * math.sin(ang)
        lz = round(1.2 + frac * (top_h - 1.2), 3)
        nid = f"{zone_id}_rn{k+1}"
        ramp_nodes.append(nid)
        spine_local.append((round(lx, 3), round(ly, 3), lz))
        nodes.append(
            BlueprintNode(
                id=nid,
                xyz_m=(round(origin_x + lx, 3), round(ly, 3), lz),
                restraint="none",
                group=zone_id,
            )
        )
        if k == 0:
            rn1_base = f"{zone_id}_rn1_base"
            nodes.append(
                BlueprintNode(
                    id=rn1_base,
                    xyz_m=(round(origin_x + lx, 3), round(ly, 3), 0.0),
                    restraint="fixed",
                    group=zone_id,
                )
            )
            members.append(
                BlueprintMember(
                    id=f"{zone_id}_rn1_pedestal",
                    name="Ramp Entry Support Column",
                    role="column",
                    node_i=rn1_base,
                    node_j=nid,
                    catalog_id="str_steel_i_section",
                    variant_id="ISHB-350",
                    group=zone_id,
                )
            )
        else:
            # Map each ramp station 1..4 to its quadrant-matched distinct core column (ct3, ct4, ct1, ct2)
            # so radial cantilever arms never share a core node at acute angles with the spine.
            core_idx = (k + 1) % 4
            members.append(
                BlueprintMember(
                    id=f"{zone_id}_arm_{k+1}",
                    name=f"Radial Ramp Arm {k+1}",
                    role="cantilever",
                    node_i=core_t[core_idx],
                    node_j=nid,
                    catalog_id="str_steel_i_section",
                    variant_id="ISMB-300",
                    group=zone_id,
                )
            )
            members.append(
                BlueprintMember(
                    id=f"{zone_id}_rampseg_{k}",
                    name=f"Helical Ramp Spine {k}",
                    role="beam",
                    node_i=ramp_nodes[k - 1],
                    node_j=nid,
                    catalog_id="str_steel_hollow_section",
                    variant_id="RHS-200X100X6",
                    load_udl_kn_m=1.5,
                    live_udl_kn_m=4.0,
                    group=zone_id,
                )
            )

    recipe = FreeformRecipeSpec(
        operation="freeform_sweep",
        section_xy_m=[[-0.75, -0.18], [0.75, -0.18], [0.75, 0.18], [-0.75, 0.18]],
        spine_points_m=spine_local,
        twist_deg=0.0,
    )
    zone = BespokeZoneDecomposition(
        zone_id=zone_id,
        title=title,
        occupancy_domain=occupancy_domain,
        structural_system="Braced Core Frame + Cantilevered Helical Spine",
        morphology="helical_ramp",
        catalog_id="str_timber_glulam",
        variant_id="GL32H-FREEFORM-SWEEP",
        profile="freeform_sweep",
        origin_m=(round(origin_x, 3), 0.0, 0.0),
        yaw_deg=0.0,
        load_path_summary=(
            "Curved ramp deck carries pedestrian live load along swept box spine into radial steel "
            "cantilever arms and central braced core columns to fixed footings."
        ),
    )
    return zone, recipe


def _append_cable_stayed_canopy_zone(
    *,
    zone_id: str,
    title: str,
    occupancy_domain: str,
    origin_x: float,
    cantilever_m: float,
    canopy_h: float,
    nodes: list[BlueprintNode],
    members: list[BlueprintMember],
) -> tuple[BespokeZoneDecomposition, FreeformRecipeSpec]:
    mast_h = round(canopy_h + max(4.5, cantilever_m * 0.75), 3)
    half_y = 2.6
    back_x = round(origin_x - max(4.2, cantilever_m * 0.65), 3)
    tip_x = round(origin_x + cantilever_m, 3)

    mb_l, mb_r = f"{zone_id}_mbl", f"{zone_id}_mbr"
    mt = f"{zone_id}_mtop"
    ab_l, ab_r = f"{zone_id}_abl", f"{zone_id}_abr"
    root_l, root_r = f"{zone_id}_crl", f"{zone_id}_crr"
    tip_l, tip_r = f"{zone_id}_ctl", f"{zone_id}_ctr"
    tip_mid = f"{zone_id}_ctm"

    nodes.extend([
        BlueprintNode(id=mb_l, xyz_m=(origin_x, -half_y, 0.0), restraint="fixed", group=zone_id),
        BlueprintNode(id=mb_r, xyz_m=(origin_x, half_y, 0.0), restraint="fixed", group=zone_id),
        BlueprintNode(id=ab_l, xyz_m=(back_x, -half_y, 0.0), restraint="fixed", group=zone_id),
        BlueprintNode(id=ab_r, xyz_m=(back_x, half_y, 0.0), restraint="fixed", group=zone_id),
        BlueprintNode(id=mt, xyz_m=(origin_x, 0.0, mast_h), restraint="none", group=zone_id),
        BlueprintNode(id=root_l, xyz_m=(origin_x, -half_y, canopy_h), restraint="none", group=zone_id),
        BlueprintNode(id=root_r, xyz_m=(origin_x, half_y, canopy_h), restraint="none", group=zone_id),
        BlueprintNode(id=tip_l, xyz_m=(tip_x, -half_y, canopy_h + 0.4), restraint="none", point_load_kn=(0.0, 0.0, -14.0), group=zone_id),
        BlueprintNode(id=tip_mid, xyz_m=(tip_x, 0.0, canopy_h + 0.4), restraint="none", group=zone_id),
        BlueprintNode(id=tip_r, xyz_m=(tip_x, half_y, canopy_h + 0.4), restraint="none", point_load_kn=(0.0, 0.0, -14.0), group=zone_id),
    ])

    members.extend([
        BlueprintMember(id=f"{zone_id}_mast_l1", role="column", node_i=mb_l, node_j=root_l, catalog_id="str_steel_i_section", variant_id="W18X50", group=zone_id),
        BlueprintMember(id=f"{zone_id}_mast_r1", role="column", node_i=mb_r, node_j=root_r, catalog_id="str_steel_i_section", variant_id="W18X50", group=zone_id),
        BlueprintMember(id=f"{zone_id}_mast_l2", role="column", node_i=root_l, node_j=mt, catalog_id="str_steel_hollow_section", variant_id="CHS-168X6", group=zone_id),
        BlueprintMember(id=f"{zone_id}_mast_r2", role="column", node_i=root_r, node_j=mt, catalog_id="str_steel_hollow_section", variant_id="CHS-168X6", group=zone_id),
        BlueprintMember(id=f"{zone_id}_cross_root", role="beam", node_i=root_l, node_j=root_r, catalog_id="str_steel_i_section", variant_id="ISMB-300", group=zone_id),
        BlueprintMember(
            id=f"{zone_id}_cant_l",
            role="cantilever",
            node_i=root_l,
            node_j=tip_l,
            catalog_id="str_steel_peb_tapered" if cantilever_m > 6.5 else "str_steel_i_section",
            variant_id="PLATE-GIRDER-900" if cantilever_m > 6.5 else "ISMB-400",
            load_udl_kn_m=3.5,
            group=zone_id,
        ),
        BlueprintMember(
            id=f"{zone_id}_cant_r",
            role="cantilever",
            node_i=root_r,
            node_j=tip_r,
            catalog_id="str_steel_peb_tapered" if cantilever_m > 6.5 else "str_steel_i_section",
            variant_id="PLATE-GIRDER-900" if cantilever_m > 6.5 else "ISMB-400",
            load_udl_kn_m=3.5,
            group=zone_id,
        ),
        BlueprintMember(id=f"{zone_id}_tip_tie_l", role="beam", node_i=tip_l, node_j=tip_mid, catalog_id="str_steel_i_section", variant_id="ISMB-300", group=zone_id),
        BlueprintMember(id=f"{zone_id}_tip_tie_r", role="beam", node_i=tip_mid, node_j=tip_r, catalog_id="str_steel_i_section", variant_id="ISMB-300", group=zone_id),
        BlueprintMember(id=f"{zone_id}_backstay_l", role="cable", node_i=ab_l, node_j=mt, catalog_id="str_longspan_tensile_roof", variant_id="STAY-CABLE-36MM", group=zone_id),
        BlueprintMember(id=f"{zone_id}_backstay_r", role="cable", node_i=ab_r, node_j=mt, catalog_id="str_longspan_tensile_roof", variant_id="STAY-CABLE-36MM", group=zone_id),
        BlueprintMember(id=f"{zone_id}_forestay_l", role="cable", node_i=mt, node_j=tip_l, catalog_id="str_longspan_tensile_roof", variant_id="STAY-CABLE-36MM", group=zone_id),
        BlueprintMember(id=f"{zone_id}_forestay_r", role="cable", node_i=mt, node_j=tip_r, catalog_id="str_longspan_tensile_roof", variant_id="STAY-CABLE-36MM", group=zone_id),
        BlueprintMember(id=f"{zone_id}_base_brace", role="brace", node_i=mb_l, node_j=root_r, catalog_id="str_steel_hollow_section", variant_id="CHS-168X6", end_release_i="pinned", end_release_j="pinned", group=zone_id),
        BlueprintMember(id=f"{zone_id}_back_strut_l", role="brace", node_i=ab_l, node_j=root_l, catalog_id="str_steel_hollow_section", variant_id="CHS-168X6", end_release_i="pinned", end_release_j="pinned", group=zone_id),
        BlueprintMember(id=f"{zone_id}_back_strut_r", role="brace", node_i=ab_r, node_j=root_r, catalog_id="str_steel_hollow_section", variant_id="CHS-168X6", end_release_i="pinned", end_release_j="pinned", group=zone_id),
        BlueprintMember(id=f"{zone_id}_canopy_v_l", role="brace", node_i=root_l, node_j=tip_mid, catalog_id="str_steel_hollow_section", variant_id="CHS-168X6", end_release_i="pinned", end_release_j="pinned", group=zone_id),
        BlueprintMember(id=f"{zone_id}_canopy_v_r", role="brace", node_i=root_r, node_j=tip_mid, catalog_id="str_steel_hollow_section", variant_id="CHS-168X6", end_release_i="pinned", end_release_j="pinned", group=zone_id),
    ])

    recipe = FreeformRecipeSpec(
        operation="freeform_revolve",
        profile_rz_m=[
            [5.8, 0.0],
            [6.0, 0.0],
            [5.2, 2.4],
            [3.5, 4.4],
            [1.2, 5.4],
            [1.0, 5.4],
            [3.3, 4.25],
            [5.0, 2.3],
        ],
        angle_deg=180.0,
        axis="z",
        segments=24,
    )
    zone = BespokeZoneDecomposition(
        zone_id=zone_id,
        title=title,
        occupancy_domain=occupancy_domain,
        structural_system="A-Frame Mast + Tension-Only Stay Cables + Cantilever Canopy",
        morphology="cable_stayed_canopy",
        catalog_id="str_longspan_dome_shell",
        variant_id="FREEFORM-REVOLVE-VAULT",
        profile="freeform_revolve",
        origin_m=(round(origin_x, 3), 0.0, 0.0),
        yaw_deg=0.0,
        load_path_summary=(
            "Canopy cantilever beams transfer uplift & gravity through tension-only forestays to mast head, "
            "balanced by anchored backstays and compression mast legs into tension piles."
        ),
    )
    return zone, recipe


def _append_diagrid_zone(
    *,
    zone_id: str,
    title: str,
    occupancy_domain: str,
    origin_x: float,
    width_x: float,
    width_y: float,
    floors: int,
    storey_h: float,
    nodes: list[BlueprintNode],
    members: list[BlueprintMember],
) -> tuple[BespokeZoneDecomposition, FreeformRecipeSpec]:
    hx = max(3.5, min(7.0, 0.5 * width_x))
    hy = max(3.5, min(7.0, 0.5 * width_y))
    n_floors = max(2, min(5, floors))

    level_nodes: list[list[str]] = []
    profiles: list[list[list[float]]] = []
    heights: list[float] = []

    for lvl in range(n_floors + 1):
        z = round(lvl * storey_h, 3)
        twist_rad = math.radians(lvl * 12.0)
        taper = max(0.72, 1.0 - 0.06 * lvl)
        ct, st = math.cos(twist_rad), math.sin(twist_rad)
        corners = [(-hx * taper, -hy * taper), (hx * taper, -hy * taper), (hx * taper, hy * taper), (-hx * taper, hy * taper)]
        lvl_ids: list[str] = []
        prof_pts: list[list[float]] = []
        for c_i, (lx, ly) in enumerate(corners, start=1):
            rx = lx * ct - ly * st
            ry = lx * st + ly * ct
            nid = f"{zone_id}_l{lvl}_c{c_i}"
            lvl_ids.append(nid)
            prof_pts.append([round(rx, 3), round(ry, 3)])
            nodes.append(
                BlueprintNode(
                    id=nid,
                    xyz_m=(round(origin_x + rx, 3), round(ry, 3), z),
                    restraint="fixed" if lvl == 0 else "none",
                    point_load_kn=(0.0, 0.0, -18.0) if lvl > 0 else (0.0, 0.0, 0.0),
                    group=zone_id,
                )
            )
        level_nodes.append(lvl_ids)
        profiles.append(prof_pts)
        heights.append(z)

    for lvl in range(n_floors):
        bot = level_nodes[lvl]
        top = level_nodes[lvl + 1]
        for i in range(4):
            # Twisted corner column
            members.append(
                BlueprintMember(
                    id=f"{zone_id}_dcol_{lvl}_{i+1}",
                    role="column",
                    node_i=bot[i],
                    node_j=top[i],
                    catalog_id="str_steel_i_section",
                    variant_id="ISHB-350",
                    group=zone_id,
                )
            )
            # Floor ring beam
            members.append(
                BlueprintMember(
                    id=f"{zone_id}_dbm_{lvl+1}_{i+1}",
                    role="beam",
                    node_i=top[i],
                    node_j=top[(i + 1) % 4],
                    catalog_id="str_steel_i_section",
                    variant_id="ISMB-300",
                    load_udl_kn_m=5.0,
                    group=zone_id,
                )
            )
            # Diagrid brace
            members.append(
                BlueprintMember(
                    id=f"{zone_id}_diag_{lvl}_{i+1}",
                    role="diagrid",
                    node_i=bot[i],
                    node_j=top[(i + 1) % 4],
                    catalog_id="str_steel_hollow_section",
                    variant_id="CHS-168X6",
                    end_release_i="pinned",
                    end_release_j="pinned",
                    group=zone_id,
                )
            )

    recipe = FreeformRecipeSpec(
        operation="freeform_loft",
        profiles_xy_or_xyz_m=profiles,
        heights_m=heights,
        ruled=True,
        closed=True,
    )
    zone = BespokeZoneDecomposition(
        zone_id=zone_id,
        title=title,
        occupancy_domain=occupancy_domain,
        structural_system="Asymmetrical Twisted Perimeter Diagrid + Moment Floor Rings",
        morphology="twisted_diagrid",
        catalog_id="str_longspan_dome_shell",
        variant_id="FREEFORM-LOFT-ATRIUM",
        profile="freeform_loft",
        origin_m=(round(origin_x, 3), 0.0, 0.0),
        yaw_deg=0.0,
        load_path_summary=(
            "Asymmetrical twisted floor plates transfer gravity & lateral shear into perimeter steel "
            "diagrid chords and inclined corner columns down to fixed footings."
        ),
    )
    return zone, recipe


def plan_bespoke_project(
    brief: str,
    *,
    site_context: dict[str, Any] | None = None,
    ingested_artifacts: list[dict[str, Any]] | None = None,
    overrides: dict[str, Any] | None = None,
    jurisdiction: Literal["IN", "US", "EU", "UK"] = "IN",
    allow_assumed_envelope: bool = False,
) -> BespokeAssemblyPlan:
    """Decompose a bespoke spatial/structural brief into a grounded BespokeAssemblyPlan.

    Raises `UnsupportedStructureTypeError` or `AmbiguousStructureIntentError` (fail-closed)
    when the brief is empty, vague, regulated/unsupported, or lacks physical grounding.
    """
    raw = (brief or "").strip()
    if not raw or len(_words(raw)) < 2:
        raise AmbiguousStructureIntentError(
            "Describe the bespoke building or structure (purpose, shape, and approximate dimensions) before planning.",
            details={"candidates": [], "context": "bespoke_project_planner"},
            suggested_actions=["Provide occupancy, structural form, and approximate span/height in metres."],
        )

    bad_tok = has_disallowed_or_ungrounded_tokens(raw)
    if bad_tok is not None:
        raise UnsupportedStructureTypeError(
            f"Unsupported or ungrounded concept '{bad_tok}' cannot be admitted into bespoke structural planning.",
            details={"rejected_token": bad_tok, "context": "bespoke_project_planner"},
        )

    # Check if every non-numeric word is generic/vague
    alpha_words = [w for w in _words(raw) if not w.isdigit()]
    if alpha_words and all(w in _VAGUE_ONLY_TERMS for w in alpha_words):
        raise AmbiguousStructureIntentError(
            "Brief is too vague to plan a bespoke structure safely.",
            details={
                "candidates": [],
                "context": "bespoke_project_planner",
                "clarification_questions": _plain_english_clarifications(
                    occupancy_domain=None,
                    morphologies=[],
                    assumed_inputs=["primary_span_m=16.0 (ASSUMED)"],
                ),
            },
        )

    occupancy = detect_bespoke_occupancy_domain(raw)
    morphologies = detect_bespoke_morphologies(raw)

    if occupancy is None and not morphologies:
        raise AmbiguousStructureIntentError(
            "Could not resolve a valid architectural/structural occupancy or bespoke form from the brief.",
            details={"candidates": [], "context": "bespoke_project_planner"},
        )

    params, has_grounding, assumed_inputs = extract_bespoke_physical_params(
        raw,
        overrides=overrides,
        site_context=site_context,
        ingested_artifacts=ingested_artifacts,
    )

    if not has_grounding and not allow_assumed_envelope:
        questions = _plain_english_clarifications(
            occupancy_domain=occupancy,
            morphologies=morphologies,
            assumed_inputs=assumed_inputs,
        )
        raise AmbiguousStructureIntentError(
            "Bespoke structure needs physical dimensions, envelope parameters, loads, or a CAD/IFC/STEP reference before compilation.",
            details={
                "candidates": [],
                "context": "bespoke_project_planner",
                "occupancy_domain": occupancy,
                "morphologies": morphologies,
                "clarification_questions": questions,
            },
            suggested_actions=questions,
        )

    eff_occupancy = occupancy or "cultural_pavilion"
    if not morphologies:
        morphologies = ["curved_shell"]

    design_code_map: dict[str, Literal["IS 456 / IS 800", "ACI 318 / AISC 360", "Eurocode 2 / Eurocode 3", "Eurocode 5"]] = {
        "IN": "IS 456 / IS 800",
        "US": "ACI 318 / AISC 360",
        "EU": "Eurocode 2 / Eurocode 3",
        "UK": "Eurocode 2 / Eurocode 3",
    }
    design_code = design_code_map.get(jurisdiction, "IS 456 / IS 800")

    nodes: list[BlueprintNode] = []
    members: list[BlueprintMember] = []
    surfaces: list[BlueprintSurface] = []
    zones: list[BespokeZoneDecomposition] = []
    freeform_recipes: dict[str, FreeformRecipeSpec] = {}
    badges: list[BespokeSpecialistBadge] = []

    cursor_x = 0.0
    zone_idx = 0

    for morph in morphologies:
        zone_idx += 1
        zid = f"bz_{zone_idx}_{morph[:10]}"
        if morph == "curved_shell":
            z, rec = _append_curved_shell_zone(
                zone_id=zid,
                title="Curved Freeform Shell Pavilion",
                occupancy_domain=eff_occupancy,
                origin_x=cursor_x,
                span_x=params["span_m"],
                span_y=params["width_m"],
                eave_h=min(9.0, params["height_m"]),
                nodes=nodes,
                members=members,
                surfaces=surfaces,
            )
            zones.append(z)
            freeform_recipes[zid] = rec
            cursor_x += max(22.0, min(20.0, params["span_m"]) + 8.0)
            badges.append(
                BespokeSpecialistBadge(
                    code="BESPOKE_SHELL_BUCKLING",
                    label="Needs Specialist Review",
                    discipline="STRUCTURAL",
                    reason="Double-curved thin shell requires nonlinear imperfection buckling (GMNIA) & wind-tunnel check by a specialist.",
                    check_ids=["freeform_shell_nonlinear_buckling", "custom_aeroelastic_wind_tunnel"],
                )
            )
        elif morph == "helical_ramp":
            z, rec = _append_helical_ramp_zone(
                zone_id=zid,
                title="Helical Observation Ramp Spine",
                occupancy_domain=eff_occupancy,
                origin_x=cursor_x,
                radius_m=min(7.5, max(4.8, params["width_m"] * 0.45)),
                top_h=min(10.0, max(4.5, params["height_m"])),
                nodes=nodes,
                members=members,
            )
            zones.append(z)
            freeform_recipes[zid] = rec
            cursor_x += 24.0
        elif morph in ("cable_stayed_canopy", "cantilever_canopy"):
            z, rec = _append_cable_stayed_canopy_zone(
                zone_id=zid,
                title="Cable-Stayed Cantilever Canopy",
                occupancy_domain=eff_occupancy,
                origin_x=cursor_x,
                cantilever_m=params["cantilever_m"],
                canopy_h=min(8.0, max(4.0, params["height_m"])),
                nodes=nodes,
                members=members,
            )
            zones.append(z)
            freeform_recipes[zid] = rec
            cursor_x += max(26.0, params["cantilever_m"] * 2.2 + 8.0)
            badges.append(
                BespokeSpecialistBadge(
                    code="BESPOKE_NONLINEAR_CABLE",
                    label="Needs Specialist Review",
                    discipline="STRUCTURAL",
                    reason="Cable-stayed canopy requires nonlinear prestress form-finding & aeroelastic wind check by a specialist.",
                    check_ids=["nonlinear_cable_form_finding", "custom_aeroelastic_wind_tunnel"],
                )
            )
        elif morph in ("twisted_diagrid", "asymmetrical_grid"):
            z, rec = _append_diagrid_zone(
                zone_id=zid,
                title="Asymmetrical Twisted Diagrid Wing",
                occupancy_domain=eff_occupancy,
                origin_x=cursor_x,
                width_x=min(14.0, params["span_m"]),
                width_y=min(14.0, params["width_m"]),
                floors=max(2, params["floors"]),
                storey_h=min(4.5, max(3.4, params["height_m"] / max(2, params["floors"]))),
                nodes=nodes,
                members=members,
            )
            zones.append(z)
            freeform_recipes[zid] = rec
            cursor_x += 24.0
            badges.append(
                BespokeSpecialistBadge(
                    code="BESPOKE_AEROELASTIC_WIND",
                    label="Needs Specialist Review",
                    discipline="WIND_DYNAMICS",
                    reason="Twisted asymmetrical diagrid form requires specialist boundary-layer wind tunnel / aeroelastic verification.",
                    check_ids=["custom_aeroelastic_wind_tunnel"],
                )
            )
        elif morph == "freeform_boolean":
            # Grounded sculpted transfer plaza frame + voided boolean recipe
            z, rec = _append_curved_shell_zone(
                zone_id=zid,
                title="Sculpted Voided Transfer Pavilion",
                occupancy_domain=eff_occupancy,
                origin_x=cursor_x,
                span_x=min(14.0, params["span_m"]),
                span_y=min(12.0, params["width_m"]),
                eave_h=min(6.0, params["height_m"]),
                nodes=nodes,
                members=members,
                surfaces=surfaces,
            )
            bool_rec = FreeformRecipeSpec(
                operation="freeform_boolean",
                boolean_op="difference",
                shape_a=FreeformBooleanShapeSpec(kind="box", center_m=(0.0, 0.0, 0.0), size_m=(8.0, 8.0, 0.6)),
                shape_b=FreeformBooleanShapeSpec(kind="cylinder", center_m=(0.0, 0.0, 0.0), radius_m=1.6, height_m=1.0),
            )
            z_bool = z.model_copy(
                update={
                    "morphology": "freeform_boolean",
                    "catalog_id": "str_rcc_slab",
                    "variant_id": "RCC-FREEFORM-BOOLEAN",
                    "profile": "freeform_boolean",
                }
            )
            zones.append(z_bool)
            freeform_recipes[zid] = bool_rec
            cursor_x += 24.0

    # Deduplicate specialist badges by code
    dedup_badges: dict[str, BespokeSpecialistBadge] = {b.code: b for b in badges}
    if not dedup_badges:
        dedup_badges["BESPOKE_AEROELASTIC_WIND"] = BespokeSpecialistBadge(
            code="BESPOKE_AEROELASTIC_WIND",
            label="Needs Specialist Review",
            discipline="STRUCTURAL",
            reason="Bespoke non-standard geometry requires specialist peer review prior to construction release.",
            check_ids=["custom_aeroelastic_wind_tunnel"],
        )

    use_tension_piles = any(z.morphology == "cable_stayed_canopy" for z in zones)
    title_clean = raw[:120].strip().rstrip(".")
    plan_id = f"bplan_{sha256(raw.encode('utf-8')).hexdigest()[:12]}"

    bp = UniversalStructureBlueprint(
        title=title_clean if len(title_clean) >= 2 else "First-Principles Bespoke Assembly",
        concept_summary=f"First-principles multi-zone bespoke decomposition ({', '.join(z.morphology for z in zones)})",
        structural_system=" + ".join(dict.fromkeys(z.structural_system for z in zones))[:950],
        design_code=design_code,
        soil_bearing_kpa=params["soil_bearing_kpa"],
        soil_bearing_source=params["soil_bearing_source"],
        wind_speed_m_s=params["wind_speed_m_s"],
        seismic_zone_factor=params["seismic_zone_factor"],
        nodes=nodes,
        members=members,
        surfaces=surfaces,
        subsystems={
            "auto_foundations": True,
            "foundation_system": "pile_cap" if use_tension_piles else "auto",
            "uplift_mitigation": "tension_piles" if use_tension_piles else "counterweight_ballast",
            "auto_grade_tie_beams": True,
            "auto_connections": True,
            "auto_rebar_cages": True,
        },
        metadata={
            "admission_mode": "bespoke_first_principles",
            "occupancy_domain": eff_occupancy,
            "zone_ids": [z.zone_id for z in zones],
        },
    )

    questions = _plain_english_clarifications(
        occupancy_domain=occupancy,
        morphologies=morphologies,
        assumed_inputs=assumed_inputs,
    )

    return BespokeAssemblyPlan(
        plan_id=plan_id,
        title=bp.title,
        occupancy_domain=eff_occupancy,
        admission_mode="bespoke_first_principles",
        jurisdiction=jurisdiction,
        design_code=design_code,
        zones=zones,
        blueprint=bp,
        freeform_recipes=freeform_recipes,
        specialist_review_badges=list(dedup_badges.values()),
        assumed_inputs=assumed_inputs,
        clarification_questions=questions,
    )
