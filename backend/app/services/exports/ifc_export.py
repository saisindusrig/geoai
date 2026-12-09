"""5-tier IFC4 (ISO-10303-21 STEP) exporter for StruvoCivil editable models."""

from __future__ import annotations

import math
import uuid
from datetime import datetime, timezone
from typing import Any

from app.core.disclaimer import DISCLAIMER

TIER_LABELS = {
    "subsurface_foundation": "Subsurface & Foundation",
    "primary_structural_core": "Primary Structural Core",
    "internal_structural_detail": "Internal Structural Detail",
    "decks_slabs": "Decks & Slabs",
    "outer_envelope_finishes": "Outer Envelope & Civil Finishes",
}

MATERIAL_DENSITY_KG_M3 = {
    "concrete": 2400.0,
    "steel": 7850.0,
    "rebar": 7850.0,
    "asphalt": 2300.0,
    "earth": 1800.0,
    "glass": 2500.0,
}


def _ifc_guid() -> str:
    """Return a 22-character IFC compressed GUID."""
    chars = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$"
    val = uuid.uuid4().int
    out = []
    for _ in range(22):
        out.append(chars[val % 64])
        val //= 64
    return "".join(reversed(out))


def _escape_step(text: str) -> str:
    return text.replace("\\", "\\\\").replace("'", "''")


def _deg_to_ifc_dms(deg_val: float) -> str:
    sign = -1 if deg_val < 0 else 1
    abs_deg = abs(deg_val)
    d = int(math.floor(abs_deg))
    rem_min = (abs_deg - d) * 60.0
    m = int(math.floor(rem_min))
    rem_sec = (rem_min - m) * 60.0
    s = int(math.floor(rem_sec))
    millionths = int(round((rem_sec - s) * 1_000_000))
    if millionths >= 1_000_000:
        millionths -= 1_000_000
        s += 1
    return f"({sign * d},{sign * m},{sign * s},{sign * millionths})"


def _classify_tier(comp: dict[str, Any]) -> str:
    tier = comp.get("structural_tier")
    if tier in TIER_LABELS:
        return str(tier)
    cat = str(comp.get("category", "")).lower()
    if any(k in cat for k in ("rebar", "pt_duct", "gusset")):
        return "internal_structural_detail"
    if any(k in cat for k in ("pile", "footing", "raft", "plinth", "abutment", "wingwall", "blinding", "excav", "found", "grading")):
        return "subsurface_foundation"
    if any(k in cat for k in ("deck", "slab", "stair", "ramp", "cantilever")):
        return "decks_slabs"
    if any(k in cat for k in ("railing", "barrier", "asphalt", "road", "cladding", "glazing", "facade", "roof", "marking", "lighting", "drain", "pipe", "wall")):
        return "outer_envelope_finishes"
    return "primary_structural_core"


def _ifc_entity_for_component(tier: str, category: str) -> str:
    cat = category.lower()
    if tier == "subsurface_foundation":
        if "pile_cap" in cat or "footing" in cat or "raft" in cat or "plinth" in cat or "blinding" in cat:
            return "IFCFOOTING"
        if "pile" in cat:
            return "IFCPILE"
        if "abutment" in cat or "wingwall" in cat:
            return "IFCWALL"
        return "IFCFOOTING"
    if tier == "primary_structural_core":
        if "column" in cat or "pier" in cat and "pier_cap" not in cat:
            return "IFCCOLUMN"
        if "beam" in cat or "girder" in cat or "pier_cap" in cat:
            return "IFCBEAM"
        if "shear" in cat or "core" in cat:
            return "IFCWALL"
        if "bearing" in cat:
            return "IFCBEARING"
        return "IFCMEMBER"
    if tier == "internal_structural_detail":
        if "pt_duct" in cat or "tendon" in cat:
            return "IFCTENDON"
        if "gusset" in cat or "fastener" in cat:
            return "IFCMECHANICALFASTENER"
        return "IFCREINFORCINGBAR"
    if tier == "decks_slabs":
        if "stair" in cat:
            return "IFCSTAIR"
        if "ramp" in cat:
            return "IFCRAMP"
        return "IFCSLAB"
    # outer_envelope_finishes
    if "railing" in cat or "barrier" in cat:
        return "IFCRAILING"
    if "curtain" in cat or "glaz" in cat or "cladding" in cat or "facade" in cat:
        return "IFCCURTAINWALL"
    if "roof" in cat:
        return "IFCROOF"
    return "IFCCOVERING"


def _component_dims_and_volume(comp: dict[str, Any]) -> tuple[str, float, float, float, float]:
    geom = comp.get("geometry") or {}
    kind = str(geom.get("kind", "box"))
    if kind in ("cylinder", "sweep"):
        s = geom.get("start") or [0.0, 0.0, 0.0]
        e = geom.get("end") or [0.0, 0.0, 3.0]
        dx, dy, dz = float(e[0]) - float(s[0]), float(e[1]) - float(s[1]), float(e[2]) - float(s[2])
        length = max(0.05, math.sqrt(dx * dx + dy * dy + dz * dz))
        r = max(0.01, float(geom.get("radius_m", 0.25)))
        vol = math.pi * r * r * length
        return "circle", r * 2.0, r * 2.0, length, vol
    size = geom.get("size") or [1.0, 1.0, 1.0]
    sx = max(0.05, float(size[0]))
    sy = max(0.05, float(size[1]))
    sz = max(0.05, float(geom.get("height_m") or size[2] or 1.0))
    return "rect", sx, sy, sz, sx * sy * sz


def generate_ifc(
    document: dict[str, Any],
    project_name: str = "StruvoCivil Project",
    revision_id: int | None = None,
) -> bytes:
    """Export an editable-model document to valid IFC4 (ISO-10303-21 STEP) bytes."""
    origin = document.get("origin") or {}
    lat = float(origin.get("lat") or 0.0)
    lng = float(origin.get("lng") or 0.0)
    elev = float(origin.get("elevation_m") or 0.0)
    components: list[dict[str, Any]] = [
        c for c in (document.get("components") or []) if c.get("visible", True)
    ]

    lines: list[str] = []
    next_id = 1

    def add(stmt: str) -> int:
        nonlocal next_id
        eid = next_id
        next_id += 1
        lines.append(f"#{eid}={stmt};")
        return eid

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    app_name = "StruvoCivil"
    desc = _escape_step(f"{DISCLAIMER} (Revision {revision_id or 'latest'})")

    # Core IFC4 owner / units / geometric context
    person = add("IFCPERSON($,$,'StruvoCivil Engineer',$,$,$,$,$)")
    org = add(f"IFCORGANIZATION($,'{app_name}',$,$,$)")
    p_and_o = add(f"IFCPERSONANDORGANIZATION(#{person},#{org},$)")
    app = add(f"IFCAPPLICATION(#{org},'4.0','{app_name}','StruvoCivil')")
    owner_hist = add(f"IFCOWNERHISTORY(#{p_and_o},#{app},$,.ADDED.,$,#{p_and_o},#{app},0)")

    origin_pt = add("IFCCARTESIANPOINT((0.,0.,0.))")
    dir_z = add("IFCDIRECTION((0.,0.,1.))")
    dir_x = add("IFCDIRECTION((1.,0.,0.))")
    world_axis = add(f"IFCAXIS2PLACEMENT3D(#{origin_pt},#{dir_z},#{dir_x})")
    context = add(
        f"IFCGEOMETRICREPRESENTATIONCONTEXT($,'Model',3,1.E-05,#{world_axis},$)"
    )
    sub_context = add(
        f"IFCGEOMETRICREPRESENTATIONSUBCONTEXT('Body','Model',*,*,*,*,#{context},$,.MODEL_VIEW.,$)"
    )

    unit_len = add("IFCSIUNIT(*,.LENGTHUNIT.,$,.METRE.)")
    unit_area = add("IFCSIUNIT(*,.AREAUNIT.,$,.SQUARE_METRE.)")
    unit_vol = add("IFCSIUNIT(*,.VOLUMEUNIT.,$,.CUBIC_METRE.)")
    unit_mass = add("IFCSIUNIT(*,.MASSUNIT.,.KILO.,.GRAM.)")
    units = add(f"IFCUNITASSIGNMENT((#{unit_len},#{unit_area},#{unit_vol},#{unit_mass}))")

    ifc_project = add(
        f"IFCPROJECT('{_ifc_guid()}',#{owner_hist},'{_escape_step(project_name)}','{desc}',$,$,$,(#{context}),#{units})"
    )

    site_placement = add(f"IFCLOCALPLACEMENT($,#{world_axis})")
    ifc_site = add(
        f"IFCSITE('{_ifc_guid()}',#{owner_hist},'{_escape_step(project_name)} Site',$,$,#{site_placement},$,$,.ELEMENT.,{_deg_to_ifc_dms(lat)},{_deg_to_ifc_dms(lng)},{elev:.3f},$,$)"
    )
    bldg_placement = add(f"IFCLOCALPLACEMENT(#{site_placement},#{world_axis})")
    ifc_building = add(
        f"IFCBUILDING('{_ifc_guid()}',#{owner_hist},'{_escape_step(project_name)} Structure',$,$,#{bldg_placement},$,$,.ELEMENT.,$,$,$)"
    )
    storey_placement = add(f"IFCLOCALPLACEMENT(#{bldg_placement},#{world_axis})")
    ifc_storey = add(
        f"IFCBUILDINGSTOREY('{_ifc_guid()}',#{owner_hist},'Datum Level 0',$,$,#{storey_placement},$,$,.ELEMENT.,0.)"
    )

    add(f"IFCRELAGGREGATES('{_ifc_guid()}',#{owner_hist},$,$,#{ifc_project},(#{ifc_site}))")
    add(f"IFCRELAGGREGATES('{_ifc_guid()}',#{owner_hist},$,$,#{ifc_site},(#{ifc_building}))")
    add(f"IFCRELAGGREGATES('{_ifc_guid()}',#{owner_hist},$,$,#{ifc_building},(#{ifc_storey}))")

    # 5 canonical tier spatial zones
    tier_elements: dict[str, list[int]] = {k: [] for k in TIER_LABELS}
    all_element_ids: list[int] = []

    for comp in components:
        tier = _classify_tier(comp)
        category = str(comp.get("category", "structure"))
        name = _escape_step(str(comp.get("name") or comp.get("id") or category))
        mat_family = str(comp.get("material_family") or "concrete").lower()
        layer_group = str(comp.get("layer_group") or category)
        shape_kind, sx, sy, sz, vol_m3 = _component_dims_and_volume(comp)
        density = MATERIAL_DENSITY_KG_M3.get(mat_family, 2400.0)
        weight_kg = vol_m3 * density

        pos = (comp.get("transform") or {}).get("position") or [0.0, 0.0, 0.0]
        px, py, pz = float(pos[0]), float(pos[1]), float(pos[2])

        pt = add(f"IFCCARTESIANPOINT(({px:.4f},{py:.4f},{pz:.4f}))")
        axis = add(f"IFCAXIS2PLACEMENT3D(#{pt},#{dir_z},#{dir_x})")
        local_pl = add(f"IFCLOCALPLACEMENT(#{storey_placement},#{axis})")

        prof_pt = add("IFCCARTESIANPOINT((0.,0.))")
        prof_axis = add(f"IFCAXIS2PLACEMENT2D(#{prof_pt},$)")
        if shape_kind == "circle":
            profile = add(f"IFCCIRCLEPROFILEDEF(.AREA.,$,#{prof_axis},{sx * 0.5:.4f})")
        else:
            profile = add(f"IFCRECTANGLEPROFILEDEF(.AREA.,$,#{prof_axis},{sx:.4f},{sy:.4f})")

        solid_pt = add(f"IFCCARTESIANPOINT((0.,0.,{-sz * 0.5:.4f}))")
        solid_axis = add(f"IFCAXIS2PLACEMENT3D(#{solid_pt},#{dir_z},#{dir_x})")
        solid = add(f"IFCEXTRUDEDAREASOLID(#{profile},#{solid_axis},#{dir_z},{sz:.4f})")
        shape_rep = add(
            f"IFCSHAPEREPRESENTATION(#{sub_context},'Body','SweptSolid',(#{solid}))"
        )
        prod_shape = add(f"IFCPRODUCTDEFINITIONSHAPE($,$,(#{shape_rep}))")

        ifc_cls = _ifc_entity_for_component(tier, category)
        elem_id = add(
            f"{ifc_cls}('{_ifc_guid()}',#{owner_hist},'{name}','{_escape_step(category)}',$,#{local_pl},#{prod_shape},'{_escape_step(str(comp.get('id') or name))}')"
        )
        all_element_ids.append(elem_id)
        tier_elements[tier].append(elem_id)

        p_tier = add(f"IFCPROPERTYSINGLEVALUE('structural_tier',$,IFCTEXT('{_escape_step(tier)}'),$)")
        p_layer = add(f"IFCPROPERTYSINGLEVALUE('layer_group',$,IFCTEXT('{_escape_step(layer_group)}'),$)")
        p_mat = add(f"IFCPROPERTYSINGLEVALUE('material_family',$,IFCTEXT('{_escape_step(mat_family)}'),$)")
        p_vol = add(f"IFCPROPERTYSINGLEVALUE('volume_m3',$,IFCREAL({vol_m3:.4f}),$)")
        p_wt = add(f"IFCPROPERTYSINGLEVALUE('weight_kg',$,IFCREAL({weight_kg:.2f}),$)")
        pset = add(
            f"IFCPROPERTYSET('{_ifc_guid()}',#{owner_hist},'StruvoCivil_TierProperties',$,(#{p_tier},#{p_layer},#{p_mat},#{p_vol},#{p_wt}))"
        )
        add(f"IFCRELDEFINESBYPROPERTIES('{_ifc_guid()}',#{owner_hist},$,$,(#{elem_id}),#{pset})")

        q_vol = add(f"IFCQUANTITYVOLUME('NetVolume',$,$,{vol_m3:.4f},$)")
        q_wt = add(f"IFCQUANTITYWEIGHT('GrossWeight',$,$,{weight_kg:.2f},$)")
        qset = add(
            f"IFCELEMENTQUANTITY('{_ifc_guid()}',#{owner_hist},'Pset_QuantityTakeOff',$,'StruvoCivil',(#{q_vol},#{q_wt}))"
        )
        add(f"IFCRELDEFINESBYPROPERTIES('{_ifc_guid()}',#{owner_hist},$,$,(#{elem_id}),#{qset})")

    if all_element_ids:
        refs = ",".join(f"#{eid}" for eid in all_element_ids)
        add(f"IFCRELCONTAINEDINSPATIALSTRUCTURE('{_ifc_guid()}',#{owner_hist},$,$,({refs}),#{ifc_storey})")

    zone_ids: list[int] = []
    for tier_key, tier_label in TIER_LABELS.items():
        zone_id = add(
            f"IFCSPATIALZONE('{_ifc_guid()}',#{owner_hist},'{_escape_step(tier_label)}','{_escape_step(tier_key)}',$,#{storey_placement},$,$,.NOTDEFINED.)"
        )
        zone_ids.append(zone_id)
        if tier_elements[tier_key]:
            z_refs = ",".join(f"#{eid}" for eid in tier_elements[tier_key])
            add(f"IFCRELREFERENCEDINSPATIALSTRUCTURE('{_ifc_guid()}',#{owner_hist},$,$,({z_refs}),#{zone_id})")
    add(f"IFCRELAGGREGATES('{_ifc_guid()}',#{owner_hist},$,$,#{ifc_building},({','.join(f'#{z}' for z in zone_ids)}))")

    header = "\n".join([
        "ISO-10303-21;",
        "HEADER;",
        "FILE_DESCRIPTION(('ViewDefinition [CoordinationView_V2.0]'),'2;1');",
        f"FILE_NAME('{_escape_step(project_name)}.ifc','{now_iso}',('StruvoCivil'),('StruvoCivil'),'IFC4 Exporter','StruvoCivil','Preliminary');",
        "FILE_SCHEMA(('IFC4'));",
        "ENDSEC;",
        "DATA;",
    ])
    footer = "\nENDSEC;\nEND-ISO-10303-21;\n"
    return (header + "\n" + "\n".join(lines) + footer).encode("utf-8")
