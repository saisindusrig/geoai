"""5-tier IFC4 / IFC4X3 (ISO-10303-21 STEP) exporter for StruvoCivil editable models."""

from __future__ import annotations

import math
import uuid
from datetime import datetime, timezone
from typing import Any

from app.core.disclaimer import DISCLAIMER
from app.domain.universal_component import (
    UniversalGeometryMeta,
    compute_fastener_stress_metrics,
    compute_structural_section_properties,
    resolve_effective_profile,
)
from app.services.design.layer_taxonomy import classify_layer
from app.services.design.parametric_primitives import polygon_area_xy
from app.services.exports.ifc_semantics import (
    MATERIAL_DENSITY_KG_M3,
    MATERIAL_DISPLAY_NAMES,
    TIER_LABELS,
    build_struvo_civil_alignment_pset_dict,
    build_struvo_is800_pset_dict,
    build_struvo_mepf_pset_dict,
    build_struvo_rcc_pset_dict,
    build_struvo_timber_pset_dict,
    build_universal_pset_v2_fields,
    canonical_discipline,
    classify_ifc_entity as _ifc_entity_for_component,
    classify_tier as _classify_tier,
    is_steel_is800_component,
    resolve_crs_metadata,
    resolve_facility_spec,
    resolve_ifc_schema,
    resolve_mechanical_fastener_type,
    resolve_plate_role,
    resolve_weld_type,
)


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


def _euler_xyz_axes(rot_deg: list[float] | tuple[float, float, float]) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    """Return orthonormal (RefDirection u0, Axis u2) for R = Rz(rz) @ Ry(ry) @ Rx(rx)."""
    rx = math.radians(float(rot_deg[0]))
    ry = math.radians(float(rot_deg[1]))
    rz = math.radians(float(rot_deg[2]))
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)

    u0 = (cz * cy, sz * cy, -sy)
    u2 = (cz * sy * cx + sz * sx, sz * sy * cx - cz * sx, cy * cx)
    return u0, u2


def _ortho_ref_dir(u2: tuple[float, float, float]) -> tuple[float, float, float]:
    """Choose a deterministic unit vector perpendicular to unit vector u2."""
    zx, zy, zz = u2
    if abs(zz) < 0.99:
        rx, ry, rz = -zy, zx, 0.0
    else:
        rx, ry, rz = 1.0, 0.0, -zx / (zz if abs(zz) > 1e-6 else 1.0)
    # Gram-Schmidt orthogonalization against u2
    dot = rx * zx + ry * zy + rz * zz
    rx -= dot * zx
    ry -= dot * zy
    rz -= dot * zz
    mag = math.sqrt(rx * rx + ry * ry + rz * rz)
    if mag < 1e-8:
        return (1.0, 0.0, 0.0)
    return (rx / mag, ry / mag, rz / mag)


def _transform_point(
    pt: list[float] | tuple[float, float, float],
    scale: list[float],
    rot_deg: list[float],
    pos: list[float],
) -> tuple[float, float, float]:
    """Match editable_model.py endpoint transform: scale -> Rx -> Ry -> Rz -> +pos."""
    x = float(pt[0]) * float(scale[0])
    y = float(pt[1]) * float(scale[1])
    z = float(pt[2]) * float(scale[2])
    rx = math.radians(float(rot_deg[0]))
    ry = math.radians(float(rot_deg[1]))
    rz = math.radians(float(rot_deg[2]))
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)

    y1, z1 = y * cx - z * sx, y * sx + z * cx
    x2, z2 = x * cy + z1 * sy, -x * sy + z1 * cy
    x3, y3 = x2 * cz - y1 * sz, x2 * sz + y1 * cz
    return (float(pos[0]) + x3, float(pos[1]) + y3, float(pos[2]) + z2)


def _resolve_hex_and_alpha(comp: dict[str, Any], category: str) -> tuple[tuple[int, int, int], float]:
    spec = classify_layer(category)
    alpha = spec.rgba[3] / 255.0
    mat = comp.get("material")
    if isinstance(mat, dict):
        col = str(mat.get("color") or "").strip()
        if len(col) == 7 and col.startswith("#"):
            try:
                return (int(col[1:3], 16), int(col[3:5], 16), int(col[5:7], 16)), alpha
            except ValueError:
                pass
    return (spec.rgba[0], spec.rgba[1], spec.rgba[2]), alpha


def _component_world_z(comp: dict[str, Any]) -> float:
    geom = comp.get("geometry") or {}
    transform = comp.get("transform") or {}
    pos = transform.get("position") or comp.get("center") or [0.0, 0.0, 0.0]
    if str(geom.get("kind", "box")) in ("cylinder", "sweep"):
        s = geom.get("start") or [0.0, 0.0, 0.0]
        e = geom.get("end") or [0.0, 0.0, 1.0]
        return float(pos[2]) + 0.5 * (float(s[2]) + float(e[2]))
    return float(pos[2])


def _plan_storeys(document: dict[str, Any], components: list[dict[str, Any]]) -> list[tuple[str, float]]:
    """Return ordered list of (storey_name, elevation_m) for IFCBUILDINGSTOREY spatial breakdown."""
    proj_type = str(document.get("project_type") or "").lower()
    gen_params = document.get("generator_parameters") or {}
    dims = gen_params.get("dimensions") if isinstance(gen_params.get("dimensions"), dict) else gen_params

    explicit_floors: set[int] = set()
    for c in components:
        m = c.get("metadata") or {}
        if isinstance(m.get("floor_index"), int):
            explicit_floors.add(int(m["floor_index"]))
        elif isinstance(m.get("floor"), int):
            explicit_floors.add(int(m["floor"]))

    floors_param = 0
    if isinstance(dims, dict):
        try:
            floors_param = int(dims.get("floors") or dims.get("num_floors") or 0)
        except (TypeError, ValueError):
            floors_param = 0

    if proj_type == "building" and (floors_param >= 2 or len(explicit_floors) >= 2):
        floor_h = 3.6
        if isinstance(dims, dict) and dims.get("floor_height_m"):
            try:
                floor_h = max(2.4, float(dims["floor_height_m"]))
            except (TypeError, ValueError):
                floor_h = 3.6
        n_floors = max(floors_param, (max(explicit_floors) + 1) if explicit_floors else 2)
        storeys: list[tuple[str, float]] = [("Foundation & Substructure", -1.5)]
        for fl in range(n_floors):
            label = "Level 0 (Ground Floor)" if fl == 0 else f"Level {fl}"
            storeys.append((label, round(fl * floor_h, 3)))
        storeys.append(("Roof & Parapet Level", round(n_floors * floor_h, 3)))
        return storeys

    return [("Datum Level 0", 0.0)]


def _assign_storey_index(comp: dict[str, Any], tier: str, storeys: list[tuple[str, float]]) -> int:
    if len(storeys) <= 1:
        return 0
    if tier == "subsurface_foundation":
        return 0
    meta = comp.get("metadata") or {}
    for key in ("floor_index", "floor"):
        if isinstance(meta.get(key), int):
            idx = 1 + int(meta[key])
            if 1 <= idx < len(storeys):
                return idx
    zc = _component_world_z(comp)
    if zc < -0.15:
        return 0
    best_idx = 1
    for idx in range(1, len(storeys)):
        if zc >= storeys[idx][1] - 0.35:
            best_idx = idx
    return best_idx


def _lookup_steel_section(section_label: str) -> Any:
    """Look up exact rolled section properties (root_radius_mm, toe_radius_mm, flange_taper_deg)."""
    if not section_label:
        return None
    try:
        from app.services.design.steel_sections_catalog import get_section
        try:
            return get_section(section_label)
        except KeyError:
            import re
            compact = re.sub(r"\s+", "", section_label.upper())
            m = re.match(r"^(ISMB|ISHB|ISWB|ISMC)(\d+)", compact)
            if m:
                try:
                    return get_section(f"{m.group(1)} {m.group(2)}")
                except KeyError:
                    return None
    except Exception:
        return None
    return None


def _enrich_logeoref_bytes(
    ifc_bytes: bytes,
    crs_meta: dict[str, Any],
    eff_schema: str,
    project_name: str,
    document: dict[str, Any] | None = None,
    components: list[dict[str, Any]] | None = None,
) -> bytes:
    """Ensure LoGeoRef 10-50 and IFC4X3 steel/IS800 semantics on universal ifcopenshell bytes."""
    try:
        import ifcopenshell
    except Exception:
        return ifc_bytes

    text = ifc_bytes.decode("utf-8", errors="replace")
    model = ifcopenshell.file.from_string(text)
    sites = model.by_type("IfcSite")
    contexts = [
        c
        for c in model.by_type("IfcGeometricRepresentationContext")
        if c.is_a("IfcGeometricRepresentationContext") and not c.is_a("IfcGeometricRepresentationSubContext")
    ]
    if not sites or not contexts:
        return ifc_bytes

    site = sites[0]
    context = next(
        (
            c
            for c in contexts
            if str(getattr(c, "ContextType", "") or "").upper() == "MODEL"
            or getattr(c, "CoordinateSpaceDimension", None) == 3
        ),
        contexts[0],
    )
    addr = crs_meta.get("postal_address") or {}
    if site.SiteAddress is None:
        street = addr.get("street") or f"{project_name} Site"
        postal = model.create_entity(
            "IfcPostalAddress",
            Purpose="SITE",
            AddressLines=[street] if street else None,
            Town=addr.get("city") or None,
            Region=addr.get("region") or None,
            PostalCode=addr.get("postal_code") or None,
            Country=addr.get("country") or None,
        )
        site.SiteAddress = postal

    can_map_convert = (
        bool(crs_meta.get("has_geographic_origin"))
        and crs_meta.get("orthogonal_height") is not None
        and crs_meta.get("vertical_datum") != "unknown"
    )
    if can_map_convert:
        existing_proj = model.by_type("IfcProjectedCRS")
        proj_crs = existing_proj[0] if existing_proj else model.create_entity(
            "IfcProjectedCRS",
            Name=crs_meta["projected_crs"],
            GeodeticDatum=crs_meta["geodetic_datum"],
            VerticalDatum=crs_meta["vertical_datum"],
            MapProjection=crs_meta["map_projection"],
            MapZone=crs_meta["map_zone"],
        )
        if not model.by_type("IfcCoordinateOperation"):
            if eff_schema == "IFC4X3" and crs_meta.get("prefer_rigid_operation"):
                model.create_entity(
                    "IfcRigidOperation",
                    SourceCRS=context,
                    TargetCRS=proj_crs,
                    FirstCoordinate=model.create_entity("IfcLengthMeasure", float(crs_meta["eastings"])),
                    SecondCoordinate=model.create_entity("IfcLengthMeasure", float(crs_meta["northings"])),
                    Height=float(crs_meta["orthogonal_height"]),
                )
            else:
                model.create_entity(
                    "IfcMapConversion",
                    SourceCRS=context,
                    TargetCRS=proj_crs,
                    Eastings=float(crs_meta["eastings"]),
                    Northings=float(crs_meta["northings"]),
                    OrthogonalHeight=float(crs_meta["orthogonal_height"]),
                    XAxisAbscissa=float(crs_meta["x_axis_abscissa"]),
                    XAxisOrdinate=float(crs_meta["x_axis_ordinate"]),
                    Scale=1.0,
                )

    if components and (eff_schema == "IFC4X3" or any(is_steel_is800_component(c, document) for c in components)):
        _enrich_ifcopenshell_steel(model, context, document or {}, components, eff_schema)

    if components:
        _enrich_ifcopenshell_universal_and_discipline_psets(model, document or {}, components)

    return model.to_string().encode("utf-8")


def _enrich_ifcopenshell_universal_and_discipline_psets(
    model: Any,
    document: dict[str, Any],
    components: list[dict[str, Any]],
) -> None:
    """Ensure every IFC element has canonical Pset_StruvoCivil_UniversalComponent and discipline Psets."""
    import ifcopenshell
    import ifcopenshell.util.element as ifc_element

    new = model.create_entity
    for proj in model.by_type("IfcProject"):
        if not getattr(proj, "Name", None) or not str(proj.Name).strip():
            proj.Name = "StruvoCivil Project"
        if not getattr(proj, "Description", None) or not str(proj.Description).strip():
            proj.Description = DISCLAIMER

    comp_by_id = {str(c.get("id")): c for c in components if c.get("id")}
    comp_by_name = {str(c.get("name")): c for c in components if c.get("name")}
    mat_cache: dict[str, Any] = {}

    def _to_ifc_prop(k: str, v: Any) -> Any:
        if isinstance(v, bool):
            val_ent = new("IfcBoolean", v)
        elif isinstance(v, int):
            val_ent = new("IfcInteger", int(v))
        elif isinstance(v, float):
            val_ent = new("IfcReal", float(v))
        else:
            val_ent = new("IfcText", str(v))
        return new("IfcPropertySingleValue", k, None, val_ent, None)

    def _upsert_pset(ent: Any, pset_name: str, props_dict: dict[str, Any]) -> None:
        existing_pset = None
        for rel in getattr(ent, "IsDefinedBy", None) or []:
            pdef = getattr(rel, "RelatingPropertyDefinition", None)
            if pdef is not None and pdef.is_a("IfcPropertySet") and getattr(pdef, "Name", None) == pset_name:
                existing_pset = pdef
                break
        if existing_pset is not None:
            existing_by_name = {
                getattr(p, "Name", ""): p
                for p in (getattr(existing_pset, "HasProperties", None) or [])
                if getattr(p, "Name", None)
            }
            new_props = list(getattr(existing_pset, "HasProperties", None) or [])
            for k, v in props_dict.items():
                if k in existing_by_name:
                    prop_ent = existing_by_name[k]
                    if isinstance(v, bool):
                        prop_ent.NominalValue = new("IfcBoolean", v)
                    elif isinstance(v, int):
                        prop_ent.NominalValue = new("IfcInteger", int(v))
                    elif isinstance(v, float):
                        prop_ent.NominalValue = new("IfcReal", float(v))
                    else:
                        prop_ent.NominalValue = new("IfcText", str(v))
                else:
                    new_props.append(_to_ifc_prop(k, v))
            existing_pset.HasProperties = new_props
        else:
            pset = new(
                "IfcPropertySet",
                GlobalId=ifcopenshell.guid.new(),
                Name=pset_name,
                HasProperties=[_to_ifc_prop(k, v) for k, v in props_dict.items()],
            )
            new(
                "IfcRelDefinesByProperties",
                GlobalId=ifcopenshell.guid.new(),
                RelatedObjects=[ent],
                RelatingPropertyDefinition=pset,
            )

    for ent in model.by_type("IfcElement"):
        if ent.is_a("IfcFeatureElement") or ent.is_a("IfcOpeningElement") or ent.is_a("IfcVoidingFeature"):
            continue
        if ent.is_a("IfcElementAssembly"):
            continue
        tag = str(getattr(ent, "Tag", None) or "").strip()
        name = str(getattr(ent, "Name", None) or "").strip()
        comp = comp_by_id.get(tag) or comp_by_name.get(name) or {
            "id": tag or name or f"elem-{ent.id()}",
            "name": name or tag or ent.is_a(),
            "category": ent.is_a(),
        }
        v2_props = build_universal_pset_v2_fields(comp, document)
        _upsert_pset(ent, "Pset_StruvoCivil_UniversalComponent", v2_props)

        disc = v2_props["Discipline"]
        if disc == "structural_steel":
            _upsert_pset(ent, "Pset_StruvoIS800", build_struvo_is800_pset_dict(comp, document, ifc_entity=ent.is_a().upper()))
        elif disc == "structural_rcc":
            _upsert_pset(ent, "Pset_StruvoRCC", build_struvo_rcc_pset_dict(comp, document))
        elif disc == "mepf":
            _upsert_pset(ent, "Pset_StruvoMEPF", build_struvo_mepf_pset_dict(comp, document))
        elif disc == "civil_alignment":
            _upsert_pset(ent, "Pset_StruvoCivilAlignment", build_struvo_civil_alignment_pset_dict(comp, document))
        elif disc == "timber":
            _upsert_pset(ent, "Pset_StruvoTimber", build_struvo_timber_pset_dict(comp, document))

        if not (ifc_element.get_materials(ent) or []):
            mat_fam = v2_props["MaterialFamily"]
            if mat_fam not in mat_cache:
                mat_label = MATERIAL_DISPLAY_NAMES.get(mat_fam, mat_fam.title())
                mat_cache[mat_fam] = new("IfcMaterial", Name=mat_label, Category=mat_fam)
            new(
                "IfcRelAssociatesMaterial",
                GlobalId=ifcopenshell.guid.new(),
                RelatedObjects=[ent],
                RelatingMaterial=mat_cache[mat_fam],
            )


def _enrich_ifcopenshell_steel(
    model: Any,
    context: Any,
    document: dict[str, Any],
    components: list[dict[str, Any]],
    eff_schema: str,
) -> None:
    """Attach IFC4X3 steel features (FilletRadius, Voiding, Clipping, Fasteners, Assemblies, Pset_StruvoIS800)."""
    import ifcopenshell

    new = model.create_entity
    comp_by_id = {str(c.get("id")): c for c in components if c.get("id")}
    elem_by_cid: dict[str, Any] = {}
    for ent in model.by_type("IfcElement"):
        tag = getattr(ent, "Tag", None)
        if tag and str(tag) in comp_by_id:
            elem_by_cid[str(tag)] = ent

    # Ensure rolled I-shape profiles carry FilletRadius
    for prof in model.by_type("IfcIShapeProfileDef"):
        if getattr(prof, "FilletRadius", None) in (None, 0.0):
            sec = _lookup_steel_section(str(getattr(prof, "ProfileName", "") or ""))
            if sec is not None and sec.root_radius_mm > 0:
                prof.FilletRadius = round(sec.root_radius_mm / 1000.0, 4)
            else:
                tw = float(getattr(prof, "WebThickness", 0.008) or 0.008)
                tf = float(getattr(prof, "FlangeThickness", 0.012) or 0.012)
                prof.FilletRadius = round(min(tw, tf) * 0.8, 4)

    sub_contexts = model.by_type("IfcGeometricRepresentationSubContext")
    body_ctx = next(
        (
            sc
            for sc in sub_contexts
            if str(getattr(sc, "ContextIdentifier", "") or "").upper() == "BODY"
            and getattr(sc, "ParentContext", None) == context
        ),
        sub_contexts[0] if sub_contexts else context,
    )

    def _add_is800_pset(ifc_obj: Any, comp_dict: dict[str, Any], entity_cls: str) -> None:
        pset_map = build_struvo_is800_pset_dict(comp_dict, document, ifc_entity=entity_cls)

        def _make_val(v: Any) -> Any:
            if isinstance(v, bool):
                return new("IfcBoolean", v)
            if isinstance(v, float):
                return new("IfcReal", float(v))
            if isinstance(v, int):
                return new("IfcInteger", int(v))
            return new("IfcText", str(v))

        existing_pset = None
        for rel in getattr(ifc_obj, "IsDefinedBy", None) or []:
            pdef = getattr(rel, "RelatingPropertyDefinition", None)
            if pdef is not None and pdef.is_a("IfcPropertySet") and getattr(pdef, "Name", None) == "Pset_StruvoIS800":
                existing_pset = pdef
                break
        if existing_pset is not None:
            existing_by_name = {
                getattr(p, "Name", ""): p
                for p in (getattr(existing_pset, "HasProperties", None) or [])
                if getattr(p, "Name", None)
            }
            merged = list(getattr(existing_pset, "HasProperties", None) or [])
            for k, v in pset_map.items():
                if k in existing_by_name:
                    existing_by_name[k].NominalValue = _make_val(v)
                else:
                    merged.append(new("IfcPropertySingleValue", k, None, _make_val(v), None))
            existing_pset.HasProperties = merged
            return

        prop_list = [
            new("IfcPropertySingleValue", k, None, _make_val(v), None)
            for k, v in pset_map.items()
        ]
        pset = new(
            "IfcPropertySet",
            GlobalId=ifcopenshell.guid.new(),
            Name="Pset_StruvoIS800",
            HasProperties=prop_list,
        )
        new(
            "IfcRelDefinesByProperties",
            GlobalId=ifcopenshell.guid.new(),
            RelatedObjects=[ifc_obj],
            RelatingPropertyDefinition=pset,
        )

    for cid, ent in list(elem_by_cid.items()):
        comp = comp_by_id[cid]
        meta = comp.get("metadata") if isinstance(comp.get("metadata"), dict) else {}
        ecls = ent.is_a().upper()
        if ecls == "IFCPLATE":
            ent.ObjectType = resolve_plate_role(comp)
            if hasattr(ent, "PredefinedType"):
                ent.PredefinedType = "USERDEFINED"
        elif ecls == "IFCMECHANICALFASTENER":
            mf_t = resolve_mechanical_fastener_type(comp)
            if hasattr(ent, "PredefinedType"):
                ent.PredefinedType = mf_t
            ent.NominalDiameter = round(max(0.006, float(meta.get("bolt_dia_mm") or meta.get("stud_dia_mm") or 20.0) / 1000.0), 4)
            ent.NominalLength = round(max(0.02, float(meta.get("bolt_length_mm") or 90.0) / 1000.0), 4)
        elif ecls == "IFCFASTENER":
            ent.ObjectType = resolve_weld_type(comp)
            if hasattr(ent, "PredefinedType"):
                ent.PredefinedType = "WELD"

        if eff_schema == "IFC4X3" or is_steel_is800_component(comp, document):
            _add_is800_pset(ent, comp, ecls)

        # Voiding features (copes, scallops, bolt holes, grout vent holes)
        void_specs: list[dict[str, Any]] = []
        for cp in meta.get("copes") or []:
            if isinstance(cp, dict):
                void_specs.append({"kind": "NOTCH", "label": "COPE", **cp})
        for sc in meta.get("scallops") or []:
            if isinstance(sc, dict):
                void_specs.append({"kind": "CUTOUT", "label": "SCALLOP", **sc})
        for bh in meta.get("bolt_holes") or meta.get("holes") or []:
            if isinstance(bh, dict):
                void_specs.append({"kind": "HOLE", "label": "HOLE", **bh})
        if meta.get("grout_vent_hole_mm") and float(meta["grout_vent_hole_mm"]) >= 10.0:
            void_specs.append({"kind": "HOLE", "label": "GROUT_VENT_HOLE", "diameter_mm": float(meta["grout_vent_hole_mm"])})
        for idx_v, vs in enumerate(void_specs):
            v_kind = str(vs.get("kind") or "HOLE").upper()
            v_lbl = str(vs.get("label") or v_kind)
            p2 = new("IfcCartesianPoint", [0.0, 0.0])
            ax2 = new("IfcAxis2Placement2D", p2, None)
            if v_kind == "HOLE" or vs.get("diameter_mm"):
                rad_m = max(0.005, float(vs.get("diameter_mm") or vs.get("radius_mm", 12.0) * 2.0) / 2000.0)
                v_prof = new("IfcCircleProfileDef", "AREA", v_lbl, ax2, rad_m)
                v_depth = max(0.01, float(vs.get("depth_mm") or 40.0) / 1000.0)
            else:
                vx = max(0.01, float(vs.get("length_mm") or 50.0) / 1000.0)
                vy = max(0.01, float(vs.get("depth_mm") or 30.0) / 1000.0)
                v_prof = new("IfcRectangleProfileDef", "AREA", v_lbl, ax2, vx, vy)
                v_depth = max(0.01, float(vs.get("thickness_mm") or 40.0) / 1000.0)
            v_pt = new("IfcCartesianPoint", [0.0, 0.0, 0.0])
            v_ax = new("IfcAxis2Placement3D", v_pt, new("IfcDirection", [0.0, 0.0, 1.0]), new("IfcDirection", [1.0, 0.0, 0.0]))
            v_solid = new("IfcExtrudedAreaSolid", v_prof, v_ax, new("IfcDirection", [0.0, 0.0, 1.0]), v_depth)
            v_rep = new("IfcShapeRepresentation", body_ctx, "Body", "SweptSolid", [v_solid])
            v_ps = new("IfcProductDefinitionShape", None, None, [v_rep])
            v_pl = new("IfcLocalPlacement", ent.ObjectPlacement, v_ax)
            if eff_schema == "IFC4X3":
                v_ent = new("IfcVoidingFeature", GlobalId=ifcopenshell.guid.new(), Name=f"{cid}_{v_lbl}_{idx_v+1}", ObjectType=v_lbl, ObjectPlacement=v_pl, Representation=v_ps, PredefinedType=v_kind)
            else:
                o_pre = "RECESS" if v_kind in ("NOTCH", "CUTOUT") else "OPENING"
                v_ent = new("IfcOpeningElement", GlobalId=ifcopenshell.guid.new(), Name=f"{cid}_{v_lbl}_{idx_v+1}", ObjectType=v_lbl, ObjectPlacement=v_pl, Representation=v_ps, PredefinedType=o_pre)
            new("IfcRelVoidsElement", GlobalId=ifcopenshell.guid.new(), RelatingBuildingElement=ent, RelatedOpeningElement=v_ent)

        # Miter / cut-back clipping
        if any(meta.get(k) for k in ("miter_start_deg", "miter_end_deg", "cut_back_start_mm", "cut_back_end_mm", "miter_cuts")):
            rep_obj = getattr(ent, "Representation", None)
            if rep_obj and rep_obj.Representations:
                for sr in rep_obj.Representations:
                    if sr.Items:
                        base_item = sr.Items[0]
                        miter_deg = float(meta.get("miter_end_deg") or meta.get("miter_start_deg") or 15.0)
                        rad_m = math.radians(max(-60.0, min(60.0, miter_deg)))
                        cut_pt = new("IfcCartesianPoint", [0.0, 0.0, max(0.05, float(meta.get("length_m") or 1.0) * 0.5)])
                        cut_dir = new("IfcDirection", [math.sin(rad_m), 0.0, math.cos(rad_m)])
                        cut_ax = new("IfcAxis2Placement3D", cut_pt, cut_dir, new("IfcDirection", [1.0, 0.0, 0.0]))
                        half_sp = new("IfcHalfSpaceSolid", new("IfcPlane", cut_ax), False)
                        sr.Items = [new("IfcBooleanClippingResult", "DIFFERENCE", base_item, half_sp)]
                        sr.RepresentationType = "Clipping"
                        break

        # Synthesize explicit IfcFastener (WELD) entities if welds metadata is present
        for w_idx, w_spec in enumerate(meta.get("welds") or []):
            if not isinstance(w_spec, dict):
                continue
            w_type = str(w_spec.get("weld_type") or w_spec.get("type") or "SHOP_WELD").strip().upper()
            if w_type not in ("SHOP_WELD", "SITE_WELD"):
                w_type = "SITE_WELD" if "SITE" in w_type or "FIELD" in w_type else "SHOP_WELD"
            w_ax = new("IfcAxis2Placement3D", new("IfcCartesianPoint", [0.0, 0.0, 0.0]), new("IfcDirection", [0.0, 0.0, 1.0]), new("IfcDirection", [1.0, 0.0, 0.0]))
            w_pl = new("IfcLocalPlacement", ent.ObjectPlacement, w_ax)
            w_ent = new(
                "IfcFastener",
                GlobalId=ifcopenshell.guid.new(),
                Name=f"{cid}_{w_type}_{w_idx+1}",
                ObjectType=w_type,
                ObjectPlacement=w_pl,
                PredefinedType="WELD",
            )
            _add_is800_pset(w_ent, {**comp, "metadata": {**meta, "weld_type": w_type}}, "IFCFASTENER")
            for rel in list(getattr(ent, "Decomposes", None) or []):
                asm_obj = getattr(rel, "RelatingObject", None)
                if asm_obj and asm_obj.is_a("IfcElementAssembly") and w_type == "SHOP_WELD":
                    rel.RelatedObjects = list(rel.RelatedObjects) + [w_ent]
                    break
            else:
                for rel in list(getattr(ent, "ContainedInStructure", None) or []):
                    rel.RelatedElements = list(rel.RelatedElements) + [w_ent]
                    break

    # Group unassembled steel parts sharing piece_mark into IfcElementAssembly & attach Pset_StruvoIS800
    existing_asms = {asm.Name: asm for asm in model.by_type("IfcElementAssembly") if getattr(asm, "Name", None)}
    for asm in existing_asms.values():
        _add_is800_pset(asm, {"id": asm.Name, "name": asm.Name, "material_family": "steel", "metadata": {"piece_mark": asm.Name}}, "IFCELEMENTASSEMBLY")

    unassembled_by_pm: dict[tuple[Any, str], list[tuple[Any, dict[str, Any]]]] = {}
    for cid, ent in elem_by_cid.items():
        if ent.is_a().upper() == "IFCMECHANICALFASTENER":
            continue
        if getattr(ent, "Decomposes", None):
            continue
        comp = comp_by_id[cid]
        meta = comp.get("metadata") if isinstance(comp.get("metadata"), dict) else {}
        pm = str(meta.get("piece_mark") or meta.get("PieceMark") or "").strip()
        if not pm:
            continue
        cont_rels = list(getattr(ent, "ContainedInStructure", None) or [])
        st_obj = cont_rels[0].RelatingStructure if cont_rels else None
        if st_obj is not None:
            unassembled_by_pm.setdefault((st_obj, pm), []).append((ent, comp))

    for (st_obj, pm), items_pm in unassembled_by_pm.items():
        members = [it[0] for it in items_pm]
        asm = new(
            "IfcElementAssembly",
            GlobalId=ifcopenshell.guid.new(),
            Name=pm,
            ObjectType=pm,
            AssemblyPlace="FACTORY",
            PredefinedType="GIRDER",
        )
        new("IfcRelAggregates", GlobalId=ifcopenshell.guid.new(), RelatingObject=asm, RelatedObjects=members)
        for rel in model.by_type("IfcRelContainedInSpatialStructure"):
            if rel.RelatingStructure == st_obj:
                kept = [el for el in rel.RelatedElements if el not in members]
                kept.append(asm)
                rel.RelatedElements = kept
                break
        _add_is800_pset(asm, items_pm[0][1], "IFCELEMENTASSEMBLY")

    # Link mechanical fasteners via IfcRelConnectsWithRealizingElements
    fasteners = [
        (cid, ent)
        for cid, ent in elem_by_cid.items()
        if ent.is_a().upper() == "IFCMECHANICALFASTENER"
    ]
    structural_hosts = [
        (cid, ent)
        for cid, ent in elem_by_cid.items()
        if ent.is_a().upper() in ("IFCBEAM", "IFCCOLUMN", "IFCMEMBER", "IFCPLATE", "IFCFOOTING", "IFCSLAB")
    ]
    for f_cid, f_ent in fasteners:
        f_comp = comp_by_id[f_cid]
        f_meta = f_comp.get("metadata") if isinstance(f_comp.get("metadata"), dict) else {}
        conn_ids = f_meta.get("connected_element_ids")
        paired: list[Any] = []
        if isinstance(conn_ids, (list, tuple)) and len(conn_ids) >= 2:
            for c_ref in conn_ids:
                if str(c_ref) in elem_by_cid and elem_by_cid[str(c_ref)] not in paired:
                    paired.append(elem_by_cid[str(c_ref)])
        if len(paired) < 2 and len(structural_hosts) >= 2:
            f_pos = (f_comp.get("transform") or {}).get("position") or [0.0, 0.0, 0.0]
            ranked = sorted(
                structural_hosts,
                key=lambda item: sum(
                    (float(((comp_by_id[item[0]].get("transform") or {}).get("position") or [0, 0, 0])[i]) - float(f_pos[i])) ** 2
                    for i in range(3)
                ),
            )
            paired = [ranked[0][1], ranked[1][1]]
        if len(paired) >= 2:
            new(
                "IfcRelConnectsWithRealizingElements",
                GlobalId=ifcopenshell.guid.new(),
                Name=f"{f_cid}_connection",
                RelatingElement=paired[0],
                RelatedElement=paired[1],
                RealizingElements=[f_ent],
                ConnectionType="BOLTED",
            )


def generate_ifc(
    document: dict[str, Any],
    project_name: str = "StruvoCivil Project",
    revision_id: int | None = None,
    *,
    schema: str = "auto",
    fallback_lat: float | None = None,
    fallback_lng: float | None = None,
    fallback_elev_m: float | None = None,
) -> bytes:
    """Export an editable-model document to valid IFC4 or IFC4X3 (ISO-10303-21 STEP) bytes."""
    origin = document.get("origin") or {}
    site_ctx = document.get("site_context") or {}
    lat_raw = origin.get("lat")
    lng_raw = origin.get("lng")
    lat: float | None = float(lat_raw) if lat_raw is not None else None
    lng: float | None = float(lng_raw) if lng_raw is not None else None
    has_geographic_origin = lat is not None and lng is not None and (abs(lat) > 1e-6 or abs(lng) > 1e-6)

    if not has_geographic_origin:
        if fallback_lat is not None and fallback_lng is not None and (
            abs(float(fallback_lat)) > 1e-6 or abs(float(fallback_lng)) > 1e-6
        ):
            lat = float(fallback_lat)
            lng = float(fallback_lng)
            has_geographic_origin = True
        else:
            gp = document.get("generator_parameters") or {}
            if isinstance(gp, dict):
                glat = gp.get("lat") or gp.get("center_lat")
                glng = gp.get("lng") or gp.get("center_lng")
                if glat is not None and glng is not None:
                    try:
                        lat, lng = float(glat), float(glng)
                        has_geographic_origin = abs(lat) > 1e-6 or abs(lng) > 1e-6
                    except (TypeError, ValueError):
                        pass

    raw_elev = origin.get("elevation_m")
    if raw_elev is None:
        raw_elev = site_ctx.get("ground_elevation_m")
    if raw_elev is None and fallback_elev_m is not None:
        raw_elev = float(fallback_elev_m)
    absolute_elevation: float | None = float(raw_elev) if raw_elev is not None else None

    generation_frame = (document.get("metadata") or {}).get("coordinate_frame")
    vertical_kind = origin.get("vertical_datum") or site_ctx.get("vertical_datum")
    if generation_frame is not None:
        # Unified geometry is local ENU. Map conversion requires a qualified
        # datum and a verified local-to-projected transformation for that model.
        lat, lng = generation_frame.get("origin_latitude"), generation_frame.get("origin_longitude")
        has_geographic_origin = lat is not None and lng is not None
        vertical = generation_frame.get("vertical") or {}
        vertical_kind = vertical.get("kind")
        absolute_elevation = vertical.get("elevation_m") if vertical_kind != "unknown" else None

    eff_schema = resolve_ifc_schema(document, schema)
    crs_meta = resolve_crs_metadata(
        {
            "lat": lat,
            "lng": lng,
            "elevation_m": absolute_elevation,
            "vertical_datum": vertical_kind,
            "target_vertical_datum": origin.get("target_vertical_datum") or site_ctx.get("target_vertical_datum"),
            "geoid_grid": origin.get("geoid_grid") or site_ctx.get("geoid_grid"),
            "heading_deg": float(origin.get("heading_deg") or 0.0),
            "crs": origin.get("crs"),
            "address": origin.get("address") or site_ctx.get("address"),
            "coordinate_operation": origin.get("coordinate_operation"),
        },
        document,
    )
    fac_spec = resolve_facility_spec(document, eff_schema)
    align_payload = dict(document.get("alignment_summary") or {})
    if not align_payload and isinstance(document.get("spec"), dict):
        spec_d = document["spec"]
        align_payload = dict(spec_d.get("alignment") or {})
        if not align_payload and spec_d.get("span_length_m"):
            align_payload = {"span_length_m": spec_d.get("span_length_m")}

    from app.services.design.editable_model import expand_occurrence_patterns

    components: list[dict[str, Any]] = [
        c for c in expand_occurrence_patterns(document) if c.get("visible", True)
    ]

    if any(c.get("universal") for c in components):
        from app.services.design.catalog_cad import native_results, attach_results, sync_host_geometry, exchange_transform
        from app.experimental.cad_worker import run_catalog_worker
        from copy import deepcopy

        components = deepcopy(components)
        sync_host_geometry(components)
        results = native_results(components)
        attach_results(components, results)
        meshes = {}
        items = []
        for c,result in zip(components,results):
            cad = {k:v for k,v in result.items() if k != "mesh"}
            meshes[cad["hash"]] = result["mesh"]
            tf = exchange_transform(c)
            rmodel = (c.get("metadata") or {}).get("reinforcement_model")
            item_payload = {
                "id": c["id"],
                "name": c.get("name"),
                "cad": cad,
                "material": c.get("material"),
                "universal": c.get("universal"),
                "entity": _ifc_entity_for_component(_classify_tier(c), c.get("category", ""), c, schema=eff_schema),
                "transform": {
                    "position": tf.get("position", c.get("center", [0, 0, 0])),
                    "rotation_deg": tf.get("rotation_deg", c.get("rotation_deg", [0, 0, 0])),
                    "scale": tf.get("scale", [1, 1, 1]),
                },
            }
            if isinstance(rmodel, dict) and rmodel.get("bars"):
                item_payload["metadata"] = {
                    "reinforcement_model": {
                        "code_profile_id": str(rmodel.get("code_profile_id") or ""),
                        "bar_count": sum(int(b.get("count") or 1) for b in rmodel["bars"]),
                        "total_weight_kg": round(
                            sum(float(b.get("weight_kg") or 0.0) * int(b.get("count") or 1) for b in rmodel["bars"]),
                            2,
                        ),
                    }
                }
            items.append(item_payload)
        fac_for_native = (
            {**fac_spec, "entity": "IfcFacility", "predefined_type": None, "object_type": "TUNNEL"}
            if fac_spec.get("entity") == "IfcTunnel"
            else fac_spec
        )
        can_map_convert = (
            bool(has_geographic_origin)
            and crs_meta.get("orthogonal_height") is not None
            and crs_meta.get("vertical_datum") != "unknown"
        )
        raw_ifc = run_catalog_worker("ifc",{"components":items,"meshes":meshes,"name":project_name,
            "revision":revision_id,"project_id":document.get("project_id",project_name),
            "schema":eff_schema,"crs":crs_meta,"facility":fac_for_native,"alignment":align_payload,
            "origin":{"lat":lat,"lng":lng,"elevation_m":absolute_elevation,"heading_deg":float(origin.get("heading_deg") or 0)},
            "map_conversion": can_map_convert})
        return _enrich_logeoref_bytes(
            raw_ifc,
            crs_meta,
            eff_schema,
            project_name,
            document=document,
            components=components,
        )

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
    true_north = add(f"IFCDIRECTION(({crs_meta['true_north_x']:.6f},{crs_meta['true_north_y']:.6f}))")
    context = add(
        f"IFCGEOMETRICREPRESENTATIONCONTEXT($,'Model',3,1.E-05,#{world_axis},#{true_north})"
    )
    sub_context = add(
        f"IFCGEOMETRICREPRESENTATIONSUBCONTEXT('Body','Model',*,*,*,*,#{context},$,.MODEL_VIEW.,$)"
    )

    plan_context = add(
        f"IFCGEOMETRICREPRESENTATIONCONTEXT($,'Plan',2,1.E-05,#{world_axis},#{true_north})"
    )
    footprint_sub_ctx = add(
        f"IFCGEOMETRICREPRESENTATIONSUBCONTEXT('FootPrint','Plan',*,*,*,*,#{plan_context},$,.PLAN_VIEW.,$)"
    )
    axis_sub_ctx = add(
        f"IFCGEOMETRICREPRESENTATIONSUBCONTEXT('Axis','Plan',*,*,*,*,#{plan_context},$,.PLAN_VIEW.,$)"
    )
    annotation_sub_ctx = add(
        f"IFCGEOMETRICREPRESENTATIONSUBCONTEXT('Annotation','Plan',*,*,*,*,#{plan_context},$,.PLAN_VIEW.,$)"
    )

    unit_len = add("IFCSIUNIT(*,.LENGTHUNIT.,$,.METRE.)")
    unit_area = add("IFCSIUNIT(*,.AREAUNIT.,$,.SQUARE_METRE.)")
    unit_vol = add("IFCSIUNIT(*,.VOLUMEUNIT.,$,.CUBIC_METRE.)")
    unit_mass = add("IFCSIUNIT(*,.MASSUNIT.,.KILO.,.GRAM.)")
    units = add(f"IFCUNITASSIGNMENT((#{unit_len},#{unit_area},#{unit_vol},#{unit_mass}))")

    ifc_project = add(
        f"IFCPROJECT('{_ifc_guid()}',#{owner_hist},'{_escape_step(project_name)}','{desc}',$,$,$,(#{context},#{plan_context}),#{units})"
    )

    can_map_convert = (
        bool(has_geographic_origin)
        and crs_meta.get("orthogonal_height") is not None
        and crs_meta.get("vertical_datum") != "unknown"
    )
    if can_map_convert:
        proj_crs = add(
            f"IFCPROJECTEDCRS('{_escape_step(crs_meta['projected_crs'])}',$,"
            f"'{crs_meta['geodetic_datum']}','{crs_meta['vertical_datum']}',"
            f"'{crs_meta['map_projection']}','{crs_meta['map_zone']}',$)"
        )
        if eff_schema == "IFC4X3" and crs_meta.get("prefer_rigid_operation"):
            add(
                f"IFCRIGIDOPERATION(#{context},#{proj_crs},"
                f"IFCLENGTHMEASURE({crs_meta['eastings']:.3f}),"
                f"IFCLENGTHMEASURE({crs_meta['northings']:.3f}),"
                f"{crs_meta['orthogonal_height']:.3f})"
            )
        else:
            add(
                f"IFCMAPCONVERSION(#{context},#{proj_crs},{crs_meta['eastings']:.3f},{crs_meta['northings']:.3f},"
                f"{crs_meta['orthogonal_height']:.3f},{crs_meta['x_axis_abscissa']:.6f},{crs_meta['x_axis_ordinate']:.6f},1.)"
            )

    addr = crs_meta.get("postal_address") or {}
    street = _escape_step(addr.get("street") or f"{project_name} Site")
    town = f"'{_escape_step(addr['city'])}'" if addr.get("city") else "$"
    region = f"'{_escape_step(addr['region'])}'" if addr.get("region") else "$"
    pcode = f"'{_escape_step(addr['postal_code'])}'" if addr.get("postal_code") else "$"
    country = f"'{_escape_step(addr['country'])}'" if addr.get("country") else "$"
    site_addr = add(
        f"IFCPOSTALADDRESS(.SITE.,$,$,$,('{street}'),$,{town},{region},{pcode},{country})"
    )

    site_placement = add(f"IFCLOCALPLACEMENT($,#{world_axis})")
    ref_lat = _deg_to_ifc_dms(lat) if has_geographic_origin and lat is not None else "$"
    ref_lng = _deg_to_ifc_dms(lng) if has_geographic_origin and lng is not None else "$"
    ref_elev = f"{absolute_elevation:.3f}" if (absolute_elevation is not None and crs_meta.get("vertical_datum") != "unknown") else "$"
    ifc_site = add(
        f"IFCSITE('{_ifc_guid()}',#{owner_hist},'{_escape_step(project_name)} Site',$,$,#{site_placement},$,$,.ELEMENT.,{ref_lat},{ref_lng},{ref_elev},$,#{site_addr})"
    )
    bldg_placement = add(f"IFCLOCALPLACEMENT(#{site_placement},#{world_axis})")
    fac_entity_upper = fac_spec["entity"].upper()
    part_entity_upper = fac_spec["part_entity"].upper()
    if eff_schema == "IFC4X3" and fac_entity_upper != "IFCBUILDING":
        ptype_tok = f".{fac_spec['predefined_type']}." if fac_spec.get("predefined_type") else "$"
        otype_tok = f"'{_escape_step(fac_spec['object_type'])}'" if fac_spec.get("object_type") else "$"
        if fac_entity_upper == "IFCFACILITY":
            ifc_building = add(
                f"IFCFACILITY('{_ifc_guid()}',#{owner_hist},'{_escape_step(project_name)} Structure',$,{otype_tok},#{bldg_placement},$,$,.COMPLEX.)"
            )
        else:
            ifc_building = add(
                f"{fac_entity_upper}('{_ifc_guid()}',#{owner_hist},'{_escape_step(project_name)} Structure',$,{otype_tok},#{bldg_placement},$,$,.COMPLEX.,{ptype_tok})"
            )
    else:
        ifc_building = add(
            f"IFCBUILDING('{_ifc_guid()}',#{owner_hist},'{_escape_step(project_name)} Structure',$,$,#{bldg_placement},$,$,.ELEMENT.,$,$,$)"
        )

    storey_specs = _plan_storeys(document, components)
    storey_ids: list[int] = []
    storey_placements: list[int] = []
    storey_elements: list[list[int]] = []
    for st_name, st_elev in storey_specs:
        if abs(st_elev) < 1e-6:
            st_axis = world_axis
        else:
            st_pt = add(f"IFCCARTESIANPOINT((0.,0.,{st_elev:.4f}))")
            st_axis = add(f"IFCAXIS2PLACEMENT3D(#{st_pt},#{dir_z},#{dir_x})")
        st_pl = add(f"IFCLOCALPLACEMENT(#{bldg_placement},#{st_axis})")
        if eff_schema == "IFC4X3" and part_entity_upper != "IFCBUILDINGSTOREY":
            if part_entity_upper == "IFCFACILITYPARTCOMMON":
                st_id = add(
                    f"IFCFACILITYPARTCOMMON('{_ifc_guid()}',#{owner_hist},'{_escape_step(st_name)}',$,$,#{st_pl},$,$,.ELEMENT.,.LONGITUDINAL.,.NOTDEFINED.)"
                )
            else:
                st_id = add(
                    f"{part_entity_upper}('{_ifc_guid()}',#{owner_hist},'{_escape_step(st_name)}',$,$,#{st_pl},$,$,.ELEMENT.,.LONGITUDINAL.,.NOTDEFINED.)"
                )
        else:
            st_id = add(
                f"IFCBUILDINGSTOREY('{_ifc_guid()}',#{owner_hist},'{_escape_step(st_name)}',$,$,#{st_pl},$,$,.ELEMENT.,{st_elev:.3f})"
            )
        storey_ids.append(st_id)
        storey_placements.append(st_pl)
        storey_elements.append([])

    add(f"IFCRELAGGREGATES('{_ifc_guid()}',#{owner_hist},$,$,#{ifc_project},(#{ifc_site}))")
    add(f"IFCRELAGGREGATES('{_ifc_guid()}',#{owner_hist},$,$,#{ifc_site},(#{ifc_building}))")
    fac_agg_children = [f"#{sid}" for sid in storey_ids]
    if eff_schema == "IFC4X3" and fac_entity_upper != "IFCBUILDING":
        al_pl = add(f"IFCLOCALPLACEMENT(#{bldg_placement},#{world_axis})")
        al_id = add(
            f"IFCALIGNMENT('{_ifc_guid()}',#{owner_hist},'{_escape_step(project_name)} Alignment',$,$,#{al_pl},$,.USERDEFINED.)"
        )
        fac_agg_children.append(f"#{al_id}")
    add(
        f"IFCRELAGGREGATES('{_ifc_guid()}',#{owner_hist},$,$,#{ifc_building},({','.join(fac_agg_children)}))"
    )

    # Shared 2D profile origin + caches for compact STEP output
    prof_pt_2d = add("IFCCARTESIANPOINT((0.,0.))")
    prof_axis_2d = add(f"IFCAXIS2PLACEMENT2D(#{prof_pt_2d},$)")
    dir_cache: dict[tuple[float, float, float], int] = {
        (0.0, 0.0, 1.0): dir_z,
        (1.0, 0.0, 0.0): dir_x,
    }
    circle_prof_cache: dict[tuple[str, float], int] = {}
    rect_prof_cache: dict[tuple[str, float, float], int] = {}
    style_cache: dict[tuple[int, int, int, int], int] = {}
    material_elements: dict[str, list[int]] = {}

    def get_dir(vec: tuple[float, float, float]) -> int:
        key = (round(vec[0], 6), round(vec[1], 6), round(vec[2], 6))
        if key not in dir_cache:
            dir_cache[key] = add(f"IFCDIRECTION(({key[0]:.6f},{key[1]:.6f},{key[2]:.6f}))")
        return dir_cache[key]

    def get_circle_prof(label: str, radius: float) -> int:
        r_round = round(max(0.002, radius), 5)
        key = (label, r_round)
        if key not in circle_prof_cache:
            circle_prof_cache[key] = add(
                f"IFCCIRCLEPROFILEDEF(.AREA.,'{label}',#{prof_axis_2d},{r_round:.5f})"
            )
        return circle_prof_cache[key]

    def get_rect_prof(label: str, bx: float, by: float) -> int:
        rx_r = round(max(0.005, bx), 5)
        ry_r = round(max(0.005, by), 5)
        key = (label, rx_r, ry_r)
        if key not in rect_prof_cache:
            rect_prof_cache[key] = add(
                f"IFCRECTANGLEPROFILEDEF(.AREA.,'{label}',#{prof_axis_2d},{rx_r:.5f},{ry_r:.5f})"
            )
        return rect_prof_cache[key]

    def get_surface_style(rgb: tuple[int, int, int], alpha: float) -> int:
        a_byte = max(25, min(255, int(round(alpha * 255))))
        key = (rgb[0], rgb[1], rgb[2], a_byte)
        if key not in style_cache:
            col_id = add(
                f"IFCCOLOURRGB($,{rgb[0] / 255.0:.4f},{rgb[1] / 255.0:.4f},{rgb[2] / 255.0:.4f})"
            )
            transp = round(max(0.0, min(0.90, 1.0 - alpha)), 3)
            rend_id = add(
                f"IFCSURFACESTYLERENDERING(#{col_id},{transp:.3f},$,$,$,$,$,$,.NOTDEFINED.)"
            )
            hex_tag = f"Style_{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}"
            style_cache[key] = add(f"IFCSURFACESTYLE('{hex_tag}',.BOTH.,(#{rend_id}))")
        return style_cache[key]

    # 5 canonical tier spatial zones
    tier_elements: dict[str, list[int]] = {k: [] for k in TIER_LABELS}
    elem_records: list[dict[str, Any]] = []
    elem_id_by_comp_id: dict[str, int] = {}
    steel_assemblies: dict[tuple[int, str], dict[str, Any]] = {}

    def _emit_pset_struvo_is800(target_ids: list[int], comp_dict: dict[str, Any], entity_cls: str) -> None:
        pset_map = build_struvo_is800_pset_dict(comp_dict, document, ifc_entity=entity_cls)
        is800_props: list[int] = []
        for k, v in pset_map.items():
            if isinstance(v, bool):
                val_tok = f"IFCBOOLEAN({'.T.' if v else '.F.'})"
            elif isinstance(v, float):
                val_tok = f"IFCREAL({float(v):.4f})"
            elif isinstance(v, int):
                val_tok = f"IFCINTEGER({int(v)})"
            else:
                val_tok = f"IFCTEXT('{_escape_step(str(v))}')"
            is800_props.append(add(f"IFCPROPERTYSINGLEVALUE('{_escape_step(k)}',$,{val_tok},$)"))
        is800_pset = add(
            f"IFCPROPERTYSET('{_ifc_guid()}',#{owner_hist},'Pset_StruvoIS800',$,({','.join(f'#{ip}' for ip in is800_props)}))"
        )
        refs = ",".join(f"#{tid}" for tid in target_ids)
        add(f"IFCRELDEFINESBYPROPERTIES('{_ifc_guid()}',#{owner_hist},$,$,({refs}),#{is800_pset})")

    for comp in components:
        tier = _classify_tier(comp)
        category = str(comp.get("category", "structure"))
        name = _escape_step(str(comp.get("name") or comp.get("id") or category))
        mat_family = str(comp.get("material_family") or classify_layer(category).material_family or "concrete").lower()
        layer_group = str(comp.get("layer_group") or category)

        st_idx = _assign_storey_index(comp, tier, storey_specs)
        st_elev = storey_specs[st_idx][1]
        st_pl = storey_placements[st_idx]

        transform = comp.get("transform") or {}
        pos = transform.get("position") or comp.get("center") or [0.0, 0.0, 0.0]
        px, py, pz = float(pos[0]), float(pos[1]), float(pos[2])
        raw_rot = transform.get("rotation_deg") or comp.get("rotation_deg") or [
            0.0,
            0.0,
            float(comp.get("rotation_z_deg") or 0.0),
        ]
        rot_deg = [float(raw_rot[0]), float(raw_rot[1]), float(raw_rot[2])]
        raw_scale = transform.get("scale") or [1.0, 1.0, 1.0]
        scx, scy, scz = float(raw_scale[0]), float(raw_scale[1]), float(raw_scale[2])

        meta = comp.get("metadata") or {}
        geom_dict = comp.get("geometry") or {}
        params_dict = comp.get("parameters") or {}
        kind = str(geom_dict.get("kind") or comp.get("kind") or "box")
        section_label = _escape_step(str(meta.get("section_label") or category))

        batched_segments = meta.get("batched_segments") or comp.get("segments")
        solid_ids: list[int] = []
        vol_m3 = 0.0
        shape_kind = "rect"

        if isinstance(batched_segments, list) and len(batched_segments) > 0:
            # Multi-solid assembly (rebar cages with 135-deg hooks, M24 HSFG bolt clusters, headed Nelson shear studs)
            shape_kind = "batched_solids"
            pt = add(f"IFCCARTESIANPOINT(({px:.4f},{py:.4f},{pz - st_elev:.4f}))")
            axis = add(f"IFCAXIS2PLACEMENT3D(#{pt},#{dir_z},#{dir_x})")
            local_pl = add(f"IFCLOCALPLACEMENT(#{st_pl},#{axis})")

            for seg in batched_segments:
                if not isinstance(seg, dict):
                    continue
                if seg.get("kind") == "box":
                    sc = seg.get("center") or [px, py, pz]
                    ss = seg.get("size") or [0.04, 0.04, 0.04]
                    bx = max(0.005, float(ss[0]))
                    by = max(0.005, float(ss[1]))
                    bz = max(0.005, float(ss[2]))
                    srot = seg.get("rotation_deg") or [0.0, 0.0, float(seg.get("rotation_z_deg") or 0.0)]
                    su0, su2 = _euler_xyz_axes([float(srot[0]), float(srot[1]), float(srot[2])])
                    ox = (float(sc[0]) - px) - 0.5 * bz * su2[0]
                    oy = (float(sc[1]) - py) - 0.5 * bz * su2[1]
                    oz = (float(sc[2]) - pz) - 0.5 * bz * su2[2]
                    s_pt = add(f"IFCCARTESIANPOINT(({ox:.4f},{oy:.4f},{oz:.4f}))")
                    s_ax = add(f"IFCAXIS2PLACEMENT3D(#{s_pt},#{get_dir(su2)},#{get_dir(su0)})")
                    prof = get_rect_prof(section_label, bx, by)
                    solid_ids.append(add(f"IFCEXTRUDEDAREASOLID(#{prof},#{s_ax},#{dir_z},{bz:.4f})"))
                    vol_m3 += bx * by * bz
                else:
                    s0 = seg.get("start") or [px, py, pz]
                    s1 = seg.get("end") or [px, py, pz + 0.04]
                    r = max(0.003, float(seg.get("radius_m") or 0.012))
                    dx = float(s1[0]) - float(s0[0])
                    dy = float(s1[1]) - float(s0[1])
                    dz = float(s1[2]) - float(s0[2])
                    seg_len = math.sqrt(dx * dx + dy * dy + dz * dz)
                    if seg_len < 1e-4:
                        dx, dy, dz = 0.0, 0.0, 0.01
                        seg_len = 0.01
                    su2 = (dx / seg_len, dy / seg_len, dz / seg_len)
                    su0 = _ortho_ref_dir(su2)
                    ox = float(s0[0]) - px
                    oy = float(s0[1]) - py
                    oz = float(s0[2]) - pz
                    s_pt = add(f"IFCCARTESIANPOINT(({ox:.4f},{oy:.4f},{oz:.4f}))")
                    s_ax = add(f"IFCAXIS2PLACEMENT3D(#{s_pt},#{get_dir(su2)},#{get_dir(su0)})")
                    prof = get_circle_prof(section_label, r)
                    solid_ids.append(add(f"IFCEXTRUDEDAREASOLID(#{prof},#{s_ax},#{dir_z},{seg_len:.4f})"))
                    vol_m3 += math.pi * r * r * seg_len

        if not solid_ids:
            if kind in ("cylinder", "sweep"):
                shape_kind = "circle"
                raw_s = geom_dict.get("start") or comp.get("start") or [0.0, 0.0, 0.0]
                raw_e = geom_dict.get("end") or comp.get("end") or [0.0, 0.0, 1.0]
                ws = _transform_point(raw_s, [scx, scy, scz], rot_deg, [px, py, pz])
                we = _transform_point(raw_e, [scx, scy, scz], rot_deg, [px, py, pz])
                dx, dy, dz = we[0] - ws[0], we[1] - ws[1], we[2] - ws[2]
                length = math.sqrt(dx * dx + dy * dy + dz * dz)
                if length < 1e-4:
                    dx, dy, dz = 0.0, 0.0, 0.05
                    length = 0.05
                u2 = (dx / length, dy / length, dz / length)
                u0 = _ortho_ref_dir(u2)
                mx = 0.5 * (ws[0] + we[0])
                my = 0.5 * (ws[1] + we[1])
                mz = 0.5 * (ws[2] + we[2])
                r = max(0.01, float(geom_dict.get("radius_m") or comp.get("radius_m") or 0.25) * max(scx, scy))

                pt = add(f"IFCCARTESIANPOINT(({mx:.4f},{my:.4f},{mz - st_elev:.4f}))")
                axis = add(f"IFCAXIS2PLACEMENT3D(#{pt},#{get_dir(u2)},#{get_dir(u0)})")
                local_pl = add(f"IFCLOCALPLACEMENT(#{st_pl},#{axis})")

                profile = get_circle_prof(section_label, r)
                solid_pt = add(f"IFCCARTESIANPOINT((0.,0.,{-length * 0.5:.4f}))")
                solid_axis = add(f"IFCAXIS2PLACEMENT3D(#{solid_pt},#{dir_z},#{dir_x})")
                solid_ids.append(add(f"IFCEXTRUDEDAREASOLID(#{profile},#{solid_axis},#{dir_z},{length:.4f})"))
                vol_m3 = math.pi * r * r * length
            else:
                size = geom_dict.get("size") or comp.get("size") or [1.0, 1.0, 1.0]
                sx = max(0.02, float(size[0]) * scx)
                sy = max(0.02, float(size[1]) * scy)
                base_h = float(geom_dict.get("height_m") or comp.get("height_m") or size[2] or 1.0)
                sz = max(0.01, base_h * scz)

                u0, u2 = _euler_xyz_axes(rot_deg)
                pt = add(f"IFCCARTESIANPOINT(({px:.4f},{py:.4f},{pz - st_elev:.4f}))")
                axis = add(f"IFCAXIS2PLACEMENT3D(#{pt},#{get_dir(u2)},#{get_dir(u0)})")
                local_pl = add(f"IFCLOCALPLACEMENT(#{st_pl},#{axis})")

                footprint_xy = (
                    comp.get("footprint_xy")
                    or geom_dict.get("footprint_xy")
                    or params_dict.get("footprint_xy")
                )
                steel_profile = str(meta.get("steel_profile") or "").upper()
                u_obj = comp.get("universal") if isinstance(comp.get("universal"), dict) else None
                u_g = (u_obj.get("geometry") or {}) if u_obj else {}
                u_id = (u_obj.get("identity") or {}) if u_obj else {}
                eff_prof = resolve_effective_profile(
                    str(u_g.get("profile") or ""),
                    str(u_id.get("catalog_id") or ""),
                    str(u_id.get("variant") or ""),
                ) if u_g else ""

                if (
                    (steel_profile == "I_SECTION" or eff_prof in ("i_section", "h_section", "plate_girder", "castellated_beam"))
                    and (meta.get("depth_m") is not None or u_g.get("height_mm") is not None)
                    and (meta.get("flange_w_m") is not None or u_g.get("flange_width_mm") is not None or u_g.get("width_mm") is not None)
                ):
                    shape_kind = "i_shape"
                    cat_sec = _lookup_steel_section(section_label)
                    ow = max(0.04, float(meta.get("flange_w_m") or ((u_g.get("flange_width_mm") or u_g.get("width_mm") or 150.0) / 1000.0)) * scx)
                    od = max(0.06, float(meta.get("depth_m") or ((u_g.get("height_mm") or 300.0) / 1000.0)) * scy)
                    tw = max(0.005, min(ow * 0.45, float(meta.get("web_thk_m") or ((u_g.get("web_thickness_mm") or (od * 45.0)) / 1000.0)) * scx))
                    tf = max(0.006, min(od * 0.40, float(meta.get("flange_thk_m") or ((u_g.get("flange_thickness_mm") or (od * 75.0)) / 1000.0)) * scy))
                    raw_r1 = (
                        meta.get("root_radius_mm")
                        or u_g.get("root_radius_mm")
                        or (cat_sec.root_radius_mm if cat_sec is not None and cat_sec.root_radius_mm > 0 else None)
                        or (min(tw, tf) * 800.0)
                    )
                    fillet_r = round(max(0.002, float(raw_r1) / 1000.0), 4)
                    raw_r2 = meta.get("toe_radius_mm") or u_g.get("toe_radius_mm") or (cat_sec.toe_radius_mm if cat_sec is not None else 0.0)
                    toe_tok = f"{round(float(raw_r2) / 1000.0, 4):.4f}" if raw_r2 and float(raw_r2) > 0 else "$"
                    taper_deg = meta.get("flange_taper_deg") or (cat_sec.flange_taper_deg if cat_sec is not None else None)
                    slope_tok = (
                        f"{math.radians(abs(float(taper_deg) - 90.0)):.4f}"
                        if taper_deg is not None and abs(float(taper_deg) - 90.0) > 0.1
                        else "$"
                    )
                    profile = add(
                        f"IFCISHAPEPROFILEDEF(.AREA.,'{section_label}',#{prof_axis_2d},{ow:.4f},{od:.4f},{tw:.4f},{tf:.4f},{fillet_r:.4f},{toe_tok},{slope_tok})"
                    )
                    area_m2 = (
                        float(meta["steel_area_m2"]) * scx * scy
                        if meta.get("steel_area_m2")
                        else (2.0 * ow * tf + max(0.005, od - 2.0 * tf) * tw)
                    )
                    vol_m3 = area_m2 * sz
                elif eff_prof in ("rhs_tube", "shs_tube"):
                    shape_kind = "rhs_hollow"
                    wt_h = max(0.003, min(min(sx, sy) * 0.4, float(u_g.get("wall_thickness_mm") or 8.0) / 1000.0))
                    r_in_h = round(wt_h * 1.5, 4)
                    r_out_h = round(wt_h * 2.0, 4)
                    profile = add(
                        f"IFCRECTANGLEHOLLOWPROFILEDEF(.AREA.,'{section_label}',#{prof_axis_2d},{sx:.4f},{sy:.4f},{wt_h:.4f},{r_in_h:.4f},{r_out_h:.4f})"
                    )
                    vol_m3 = max(0.0, sx * sy - max(0.0, sx - 2 * wt_h) * max(0.0, sy - 2 * wt_h)) * sz
                elif eff_prof in ("c_channel", "l_angle", "t_section", "z_purlin"):
                    ow_s = max(0.03, float(u_g.get("flange_width_mm") or u_g.get("leg_width_mm") or sx * 1000.0) / 1000.0)
                    od_s = max(0.04, float(u_g.get("height_mm") or sy * 1000.0) / 1000.0)
                    tw_s = max(0.003, min(ow_s * 0.4, float(u_g.get("web_thickness_mm") or 8.0) / 1000.0))
                    tf_s = max(0.004, min(od_s * 0.4, float(u_g.get("flange_thickness_mm") or tw_s * 1000.0) / 1000.0))
                    fr_s = round(min(tw_s, tf_s) * 0.8, 4)
                    if eff_prof == "c_channel":
                        shape_kind = "c_shape"
                        profile = add(f"IFCUSHAPEPROFILEDEF(.AREA.,'{section_label}',#{prof_axis_2d},{od_s:.4f},{ow_s:.4f},{tw_s:.4f},{tf_s:.4f},{fr_s:.4f},0.,0.)")
                    elif eff_prof == "l_angle":
                        shape_kind = "l_shape"
                        profile = add(f"IFCLSHAPEPROFILEDEF(.AREA.,'{section_label}',#{prof_axis_2d},{od_s:.4f},{ow_s:.4f},{tw_s:.4f},{fr_s:.4f},0.,0.)")
                    elif eff_prof == "t_section":
                        shape_kind = "t_shape"
                        profile = add(f"IFCTSHAPEPROFILEDEF(.AREA.,'{section_label}',#{prof_axis_2d},{od_s:.4f},{ow_s:.4f},{tw_s:.4f},{tf_s:.4f},{fr_s:.4f},0.,0.,0.)")
                    else:
                        shape_kind = "z_shape"
                        profile = add(f"IFCZSHAPEPROFILEDEF(.AREA.,'{section_label}',#{prof_axis_2d},{od_s:.4f},{ow_s:.4f},{tw_s:.4f},{tf_s:.4f},{fr_s:.4f},0.)")
                    vol_m3 = (od_s * tw_s + 2.0 * max(0.0, ow_s - tw_s) * tf_s) * sz
                elif isinstance(footprint_xy, list) and len(footprint_xy) >= 3:
                    shape_kind = "polygon"
                    scaled_fp = [[float(pt_xy[0]) * scx, float(pt_xy[1]) * scy] for pt_xy in footprint_xy]
                    pt_ids = [
                        add(f"IFCCARTESIANPOINT(({p2[0]:.4f},{p2[1]:.4f}))")
                        for p2 in scaled_fp
                    ]
                    if (
                        abs(scaled_fp[0][0] - scaled_fp[-1][0]) > 1e-6
                        or abs(scaled_fp[0][1] - scaled_fp[-1][1]) > 1e-6
                    ):
                        pt_ids.append(pt_ids[0])
                    poly_id = add(f"IFCPOLYLINE(({','.join(f'#{pid}' for pid in pt_ids)}))")
                    profile = add(f"IFCARBITRARYCLOSEDPROFILEDEF(.AREA.,'{section_label}',#{poly_id})")
                    if meta.get("steel_area_m2"):
                        vol_m3 = float(meta["steel_area_m2"]) * scx * scy * sz
                    else:
                        poly_area = polygon_area_xy(scaled_fp)
                        vol_m3 = (poly_area if poly_area > 1e-6 else (sx * sy)) * sz
                else:
                    snipe_m = float(meta.get("corner_snipe_mm") or meta.get("snipe_mm") or 0.0) / 1000.0
                    if snipe_m > 0.002 and snipe_m < min(sx, sy) * 0.4:
                        shape_kind = "polygon"
                        hx, hy = sx * 0.5, sy * 0.5
                        snipe_pts = [
                            (-hx + snipe_m, -hy),
                            (hx - snipe_m, -hy),
                            (hx, -hy + snipe_m),
                            (hx, hy - snipe_m),
                            (hx - snipe_m, hy),
                            (-hx + snipe_m, hy),
                            (-hx, hy - snipe_m),
                            (-hx, -hy + snipe_m),
                            (-hx + snipe_m, -hy),
                        ]
                        pt_ids = [add(f"IFCCARTESIANPOINT(({p2[0]:.4f},{p2[1]:.4f}))") for p2 in snipe_pts]
                        poly_id = add(f"IFCPOLYLINE(({','.join(f'#{pid}' for pid in pt_ids)}))")
                        profile = add(f"IFCARBITRARYCLOSEDPROFILEDEF(.AREA.,'{section_label}',#{poly_id})")
                        vol_m3 = max(1e-6, (sx * sy - 2.0 * snipe_m * snipe_m)) * sz
                    else:
                        shape_kind = "rect"
                        profile = get_rect_prof(section_label, sx, sy)
                        vol_m3 = sx * sy * sz

                solid_pt = add(f"IFCCARTESIANPOINT((0.,0.,{-sz * 0.5:.4f}))")
                solid_axis = add(f"IFCAXIS2PLACEMENT3D(#{solid_pt},#{dir_z},#{dir_x})")
                ext_solid = add(f"IFCEXTRUDEDAREASOLID(#{profile},#{solid_axis},#{dir_z},{sz:.4f})")
                solid_ids.append(ext_solid)

        rgb, alpha = _resolve_hex_and_alpha(comp, category)
        style_id = get_surface_style(rgb, alpha)
        add(f"IFCSTYLEDITEM(#{solid_ids[0]},(#{style_id}),$)")

        rep_type = "SweptSolid"
        rep_items = list(solid_ids)
        has_miter = any(
            meta.get(k) not in (None, 0, 0.0, False, [])
            for k in ("miter_start_deg", "miter_end_deg", "cut_back_start_mm", "cut_back_end_mm", "miter_cuts")
        )
        if has_miter and len(solid_ids) == 1:
            rep_type = "Clipping"
            curr_op = solid_ids[0]
            miter_specs: list[tuple[str, float, float]] = []
            if meta.get("miter_end_deg") or meta.get("cut_back_end_mm"):
                miter_specs.append(("end", float(meta.get("miter_end_deg") or 0.0), float(meta.get("cut_back_end_mm") or 0.0) / 1000.0))
            if meta.get("miter_start_deg") or meta.get("cut_back_start_mm"):
                miter_specs.append(("start", float(meta.get("miter_start_deg") or 0.0), float(meta.get("cut_back_start_mm") or 0.0) / 1000.0))
            if not miter_specs:
                miter_specs.append(("end", 15.0, 0.0))
            half_len_m = max(0.05, float(meta.get("length_m") or 1.0) * 0.5)
            for end_side, m_deg, cb_m in miter_specs:
                rad_m = math.radians(max(-60.0, min(60.0, m_deg)))
                if end_side == "end":
                    z_cut = max(0.01, half_len_m - cb_m)
                    n_dir = (math.sin(rad_m), 0.0, math.cos(rad_m))
                else:
                    z_cut = min(-0.01, -half_len_m + cb_m)
                    n_dir = (-math.sin(rad_m), 0.0, -math.cos(rad_m))
                c_pt = add(f"IFCCARTESIANPOINT((0.,0.,{z_cut:.4f}))")
                c_ax = add(f"IFCAXIS2PLACEMENT3D(#{c_pt},#{get_dir(n_dir)},#{dir_x})")
                c_pl = add(f"IFCPLANE(#{c_ax})")
                c_hs = add(f"IFCHALFSPACESOLID(#{c_pl},.F.)")
                curr_op = add(f"IFCBOOLEANCLIPPINGRESULT(.DIFFERENCE.,#{curr_op},#{c_hs})")
            rep_items = [curr_op]

        density = MATERIAL_DENSITY_KG_M3.get(mat_family, 2400.0)
        weight_kg = vol_m3 * density
        univ = comp.get("universal") if isinstance(comp.get("universal"), dict) else None
        if univ and isinstance(univ.get("quantities"), dict):
            uq = univ["quantities"]
            if isinstance(uq.get("volume_m3"), (int, float)) and float(uq["volume_m3"]) > 0:
                vol_m3 = float(uq["volume_m3"])
            if isinstance(uq.get("mass_kg"), (int, float)) and float(uq["mass_kg"]) > 0:
                weight_kg = float(uq["mass_kg"])

        solid_refs = ",".join(f"#{sid}" for sid in rep_items)
        shape_rep = add(
            f"IFCSHAPEREPRESENTATION(#{sub_context},'Body','{rep_type}',({solid_refs}))"
        )
        prod_shape = add(f"IFCPRODUCTDEFINITIONSHAPE($,$,(#{shape_rep}))")

        ifc_cls = _ifc_entity_for_component(tier, category, comp, schema=eff_schema)
        if eff_schema == "IFC4X3":
            ifc_cls = {
                "IFCWALLSTANDARDCASE": "IFCWALL",
                "IFCSLABSTANDARDCASE": "IFCSLAB",
                "IFCBEAMSTANDARDCASE": "IFCBEAM",
                "IFCCOLUMNSTANDARDCASE": "IFCCOLUMN",
            }.get(ifc_cls, ifc_cls)
        tag_esc = _escape_step(str(comp.get("id") or name))
        desc_esc = _escape_step(category)
        if ifc_cls == "IFCPLATE":
            plate_role = resolve_plate_role(comp)
            elem_id = add(
                f"IFCPLATE('{_ifc_guid()}',#{owner_hist},'{name}','{desc_esc}','{plate_role}',#{local_pl},#{prod_shape},'{tag_esc}',.USERDEFINED.)"
            )
        elif ifc_cls == "IFCMECHANICALFASTENER":
            mf_type = resolve_mechanical_fastener_type(comp)
            nom_dia_m = max(0.006, float(meta.get("bolt_dia_mm") or meta.get("stud_dia_mm") or 20.0) / 1000.0)
            nom_len_m = max(0.02, float(meta.get("bolt_length_mm") or (140.0 if mf_type == "STUDSHEARCONNECTOR" else 90.0)) / 1000.0)
            elem_id = add(
                f"IFCMECHANICALFASTENER('{_ifc_guid()}',#{owner_hist},'{name}','{desc_esc}','{mf_type}',#{local_pl},#{prod_shape},'{tag_esc}',{nom_dia_m:.4f},{nom_len_m:.4f},.{mf_type}.)"
            )
        elif ifc_cls == "IFCFASTENER":
            wtype = resolve_weld_type(comp)
            elem_id = add(
                f"IFCFASTENER('{_ifc_guid()}',#{owner_hist},'{name}','{desc_esc}','{wtype}',#{local_pl},#{prod_shape},'{tag_esc}',.WELD.)"
            )
        elif ifc_cls == "IFCPILE":
            elem_id = add(
                f"IFCPILE('{_ifc_guid()}',#{owner_hist},'{name}','{desc_esc}',$,#{local_pl},#{prod_shape},'{tag_esc}',.NOTDEFINED.,$)"
            )
        elif ifc_cls == "IFCREINFORCINGBAR":
            elem_id = add(
                f"IFCREINFORCINGBAR('{_ifc_guid()}',#{owner_hist},'{name}','{desc_esc}',$,#{local_pl},#{prod_shape},'{tag_esc}',$,$,$,$,.NOTDEFINED.,$)"
            )
        elif ifc_cls == "IFCTENDON":
            elem_id = add(
                f"IFCTENDON('{_ifc_guid()}',#{owner_hist},'{name}','{desc_esc}',$,#{local_pl},#{prod_shape},'{tag_esc}',$,.NOTDEFINED.,$,$,$,$,$,$,$)"
            )
        else:
            elem_id = add(
                f"{ifc_cls}('{_ifc_guid()}',#{owner_hist},'{name}','{desc_esc}',$,#{local_pl},#{prod_shape},'{tag_esc}',.NOTDEFINED.)"
            )

        piece_mark_val = str(
            meta.get("piece_mark")
            or meta.get("PieceMark")
            or ((univ or {}).get("construction") or {}).get("piece_mark")
            or ((univ or {}).get("construction") or {}).get("assembly_id")
            or ""
        ).strip()
        is_site_weld = ifc_cls == "IFCFASTENER" and resolve_weld_type(comp) == "SITE_WELD"
        if piece_mark_val and (eff_schema == "IFC4X3" or is_steel_is800_component(comp, document)) and ifc_cls != "IFCMECHANICALFASTENER" and not is_site_weld:
            asm_rec = steel_assemblies.setdefault(
                (st_idx, piece_mark_val),
                {
                    "st_idx": st_idx,
                    "st_pl": st_pl,
                    "piece_mark": piece_mark_val,
                    "member_ids": [],
                    "comp": comp,
                    "mat_family": mat_family,
                },
            )
            asm_rec["member_ids"].append(elem_id)
        else:
            storey_elements[st_idx].append(elem_id)

        tier_elements[tier].append(elem_id)
        material_elements.setdefault(mat_family, []).append(elem_id)
        if comp.get("id"):
            elem_id_by_comp_id[str(comp["id"])] = elem_id
        elem_records.append(
            {
                "elem_id": elem_id,
                "comp": comp,
                "ifc_cls": ifc_cls,
                "st_idx": st_idx,
                "st_pl": st_pl,
                "local_pl": local_pl,
                "pos_m": [px, py, pz],
                "piece_mark": piece_mark_val,
                "mat_family": mat_family,
            }
        )

        # Voiding features (copes, scallops, bolt holes, grout vent holes)
        void_specs: list[dict[str, Any]] = []
        for cp in meta.get("copes") or []:
            if isinstance(cp, dict):
                void_specs.append({"kind": "NOTCH", "label": "COPE", **cp})
        for sc in meta.get("scallops") or []:
            if isinstance(sc, dict):
                void_specs.append({"kind": "CUTOUT", "label": "SCALLOP", **sc})
        for bh in meta.get("bolt_holes") or meta.get("holes") or []:
            if isinstance(bh, dict):
                void_specs.append({"kind": "HOLE", "label": "HOLE", **bh})
        if meta.get("grout_vent_hole_mm") and float(meta["grout_vent_hole_mm"]) >= 10.0:
            void_specs.append({"kind": "HOLE", "label": "GROUT_VENT_HOLE", "diameter_mm": float(meta["grout_vent_hole_mm"])})
        for idx_v, vs in enumerate(void_specs):
            v_kind = str(vs.get("kind") or "HOLE").upper()
            v_lbl = _escape_step(str(vs.get("label") or v_kind))
            if v_kind == "HOLE" or vs.get("diameter_mm"):
                rad_m = max(0.005, float(vs.get("diameter_mm") or float(vs.get("radius_mm") or 12.0) * 2.0) / 2000.0)
                v_prof = get_circle_prof(v_lbl, rad_m)
                v_depth = max(0.01, float(vs.get("depth_mm") or 40.0) / 1000.0)
            else:
                vx = max(0.01, float(vs.get("length_mm") or 50.0) / 1000.0)
                vy = max(0.01, float(vs.get("depth_mm") or 30.0) / 1000.0)
                v_prof = get_rect_prof(v_lbl, vx, vy)
                v_depth = max(0.01, float(vs.get("thickness_mm") or 40.0) / 1000.0)
            v_ax = add(f"IFCAXIS2PLACEMENT3D(#{origin_pt},#{dir_z},#{dir_x})")
            v_solid = add(f"IFCEXTRUDEDAREASOLID(#{v_prof},#{v_ax},#{dir_z},{v_depth:.4f})")
            v_srep = add(f"IFCSHAPEREPRESENTATION(#{sub_context},'Body','SweptSolid',(#{v_solid}))")
            v_ps = add(f"IFCPRODUCTDEFINITIONSHAPE($,$,(#{v_srep}))")
            v_pl = add(f"IFCLOCALPLACEMENT(#{local_pl},#{v_ax})")
            v_name = _escape_step(f"{name}_{v_lbl}_{idx_v + 1}")
            if eff_schema == "IFC4X3":
                v_ent_id = add(
                    f"IFCVOIDINGFEATURE('{_ifc_guid()}',#{owner_hist},'{v_name}','{v_lbl}','{v_lbl}',#{v_pl},#{v_ps},'{v_name}',.{v_kind}.)"
                )
            else:
                o_pre = "RECESS" if v_kind in ("NOTCH", "CUTOUT") else "OPENING"
                v_ent_id = add(
                    f"IFCOPENINGELEMENT('{_ifc_guid()}',#{owner_hist},'{v_name}','{v_lbl}','{v_lbl}',#{v_pl},#{v_ps},'{v_name}',.{o_pre}.)"
                )
            add(f"IFCRELVOIDSELEMENT('{_ifc_guid()}',#{owner_hist},$,$,#{elem_id},#{v_ent_id})")

        # Synthesize explicit IfcFastener (WELD) entities when welds metadata is present
        for w_idx, w_spec in enumerate(meta.get("welds") or []):
            if not isinstance(w_spec, dict):
                continue
            w_type = str(w_spec.get("weld_type") or w_spec.get("type") or "SHOP_WELD").strip().upper()
            if w_type not in ("SHOP_WELD", "SITE_WELD"):
                w_type = "SITE_WELD" if "SITE" in w_type or "FIELD" in w_type else "SHOP_WELD"
            w_len_m = max(0.02, float(w_spec.get("length_mm") or 120.0) / 1000.0)
            w_leg_m = max(0.004, float(w_spec.get("leg_mm") or 6.0) / 1000.0)
            w_prof = get_rect_prof("WELD", w_leg_m, w_leg_m)
            w_ax = add(f"IFCAXIS2PLACEMENT3D(#{origin_pt},#{dir_z},#{dir_x})")
            w_solid = add(f"IFCEXTRUDEDAREASOLID(#{w_prof},#{w_ax},#{dir_z},{w_len_m:.4f})")
            w_srep = add(f"IFCSHAPEREPRESENTATION(#{sub_context},'Body','SweptSolid',(#{w_solid}))")
            w_ps = add(f"IFCPRODUCTDEFINITIONSHAPE($,$,(#{w_srep}))")
            w_pl = add(f"IFCLOCALPLACEMENT(#{local_pl},#{w_ax})")
            w_name = _escape_step(f"{name}_{w_type}_{w_idx + 1}")
            w_id = add(
                f"IFCFASTENER('{_ifc_guid()}',#{owner_hist},'{w_name}','{w_type}','{w_type}',#{w_pl},#{w_ps},'{w_name}',.WELD.)"
            )
            material_elements.setdefault("steel", []).append(w_id)
            tier_elements["internal_structural_detail"].append(w_id)
            w_comp_stub = {
                "id": f"{comp.get('id') or name}_weld_{w_idx+1}",
                "name": w_name,
                "category": "fasteners",
                "catalog_id": comp.get("catalog_id") or "str_steel_weld",
                "material_family": "steel",
                "metadata": {**meta, "weld_type": w_type},
            }
            w_v2_fields = build_universal_pset_v2_fields(w_comp_stub, document)
            if eff_schema == "IFC4X3" or is_steel_is800_component(comp, document) or w_v2_fields["Discipline"] == "structural_steel":
                _emit_pset_struvo_is800([w_id], w_comp_stub, "IFCFASTENER")
            w_u_props = [
                add(f"IFCPROPERTYSINGLEVALUE('ComponentId',$,IFCTEXT('{_escape_step(str(w_v2_fields['ComponentId']))}'),$)"),
                add(f"IFCPROPERTYSINGLEVALUE('Discipline',$,IFCTEXT('{_escape_step(str(w_v2_fields['Discipline']))}'),$)"),
                add(f"IFCPROPERTYSINGLEVALUE('CatalogId',$,IFCTEXT('{_escape_step(str(w_v2_fields['CatalogId']))}'),$)"),
                add(f"IFCPROPERTYSINGLEVALUE('MaterialFamily',$,IFCTEXT('{_escape_step(str(w_v2_fields['MaterialFamily']))}'),$)"),
                add(f"IFCPROPERTYSINGLEVALUE('RequestedLOD',$,IFCINTEGER({int(w_v2_fields['RequestedLOD'])}),$)"),
                add(f"IFCPROPERTYSINGLEVALUE('AchievedLOD',$,IFCINTEGER({int(w_v2_fields['AchievedLOD'])}),$)"),
                add(f"IFCPROPERTYSINGLEVALUE('DesignStatus',$,IFCTEXT('{_escape_step(str(w_v2_fields['DesignStatus']))}'),$)"),
                add(f"IFCPROPERTYSINGLEVALUE('CodeUtilizationRatio',$,IFCREAL({float(w_v2_fields['CodeUtilizationRatio']):.4f}),$)"),
            ]
            w_u_pset = add(
                f"IFCPROPERTYSET('{_ifc_guid()}',#{owner_hist},'Pset_StruvoCivil_UniversalComponent',$,({','.join(f'#{p}' for p in w_u_props)}))"
            )
            add(f"IFCRELDEFINESBYPROPERTIES('{_ifc_guid()}',#{owner_hist},$,$,(#{w_id}),#{w_u_pset})")
            if w_type == "SHOP_WELD" and piece_mark_val:
                asm_rec = steel_assemblies.setdefault(
                    (st_idx, piece_mark_val),
                    {
                        "st_idx": st_idx,
                        "st_pl": st_pl,
                        "piece_mark": piece_mark_val,
                        "member_ids": [],
                        "comp": comp,
                        "mat_family": "steel",
                    },
                )
                asm_rec["member_ids"].append(w_id)
            else:
                storey_elements[st_idx].append(w_id)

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

        # Pset_StruvoCivil_Engineering: embeds section profile, steel area, governing code & utilization for Revit/Tekla/ETABS
        eng_props = [
            add(f"IFCPROPERTYSINGLEVALUE('SectionLabel',$,IFCTEXT('{section_label}'),$)"),
            add(f"IFCPROPERTYSINGLEVALUE('SteelProfile',$,IFCTEXT('{_escape_step(str(meta.get('steel_profile') or shape_kind))}'),$)"),
        ]
        if meta.get("steel_area_m2") is not None:
            eng_props.append(add(f"IFCPROPERTYSINGLEVALUE('SteelAreaM2',$,IFCREAL({float(meta['steel_area_m2']):.5f}),$)"))
        if meta.get("bolt_count") is not None:
            eng_props.append(add(f"IFCPROPERTYSINGLEVALUE('BoltCount',$,IFCINTEGER({int(meta['bolt_count'])}),$)"))
        if meta.get("stud_count") is not None:
            eng_props.append(add(f"IFCPROPERTYSINGLEVALUE('ShearStudCount',$,IFCINTEGER({int(meta['stud_count'])}),$)"))
        if meta.get("utilization") is not None:
            eng_props.append(add(f"IFCPROPERTYSINGLEVALUE('UtilizationRatio',$,IFCREAL({float(meta['utilization']):.3f}),$)"))
        if meta.get("code_clause"):
            eng_props.append(add(f"IFCPROPERTYSINGLEVALUE('GoverningCodeClause',$,IFCTEXT('{_escape_step(str(meta['code_clause']))}'),$)"))
        rmodel = meta.get("reinforcement_model")
        if isinstance(rmodel, dict) and rmodel.get("bars"):
            eng_props.append(add(f"IFCPROPERTYSINGLEVALUE('ReinforcementCodeProfile',$,IFCTEXT('{_escape_step(str(rmodel.get('code_profile_id') or ''))}'),$)"))
            eng_props.append(add(f"IFCPROPERTYSINGLEVALUE('ReinforcementBarCount',$,IFCINTEGER({sum(int(b.get('count') or 1) for b in rmodel['bars'])}),$)"))
            eng_props.append(add(f"IFCPROPERTYSINGLEVALUE('ReinforcementTotalWeightKg',$,IFCREAL({sum(float(b.get('weight_kg') or 0.0) * int(b.get('count') or 1) for b in rmodel['bars']):.2f}),$)"))
        eng_pset = add(
            f"IFCPROPERTYSET('{_ifc_guid()}',#{owner_hist},'Pset_StruvoCivil_Engineering',$,({','.join(f'#{ep}' for ep in eng_props)}))"
        )
        add(f"IFCRELDEFINESBYPROPERTIES('{_ifc_guid()}',#{owner_hist},$,$,(#{elem_id}),#{eng_pset})")

        def _emit_pset(target_ids: list[int], pset_name: str, pset_map: dict[str, Any]) -> None:
            p_items: list[int] = []
            for k, v in pset_map.items():
                if v is None:
                    continue
                if isinstance(v, bool):
                    val_tok = f"IFCBOOLEAN({'.T.' if v else '.F.'})"
                elif isinstance(v, float):
                    val_tok = f"IFCREAL({float(v):.4f})"
                elif isinstance(v, int):
                    val_tok = f"IFCINTEGER({int(v)})"
                else:
                    val_tok = f"IFCTEXT('{_escape_step(str(v))}')"
                p_items.append(add(f"IFCPROPERTYSINGLEVALUE('{_escape_step(k)}',$,{val_tok},$)"))
            if not p_items:
                return
            pset_ent = add(
                f"IFCPROPERTYSET('{_ifc_guid()}',#{owner_hist},'{_escape_step(pset_name)}',$,({','.join(f'#{ip}' for ip in p_items)}))"
            )
            refs = ",".join(f"#{tid}" for tid in target_ids)
            add(f"IFCRELDEFINESBYPROPERTIES('{_ifc_guid()}',#{owner_hist},$,$,({refs}),#{pset_ent})")

        if (eff_schema == "IFC4X3" and is_steel_is800_component(comp, document)) or meta.get("math_to_bim") is not None:
            _emit_pset_struvo_is800([elem_id], comp, ifc_cls)

        v2_fields = build_universal_pset_v2_fields(comp, document)
        disc_v2 = v2_fields["Discipline"]
        if disc_v2 == "structural_steel" and not ((eff_schema == "IFC4X3" and is_steel_is800_component(comp, document)) or meta.get("math_to_bim") is not None):
            _emit_pset_struvo_is800([elem_id], comp, ifc_cls)
        elif disc_v2 == "structural_rcc":
            _emit_pset([elem_id], "Pset_StruvoRCC", build_struvo_rcc_pset_dict(comp, document))
        elif disc_v2 == "mepf":
            _emit_pset([elem_id], "Pset_StruvoMEPF", build_struvo_mepf_pset_dict(comp, document))
        elif disc_v2 == "civil_alignment":
            _emit_pset([elem_id], "Pset_StruvoCivilAlignment", build_struvo_civil_alignment_pset_dict(comp, document))
        elif disc_v2 == "timber":
            _emit_pset([elem_id], "Pset_StruvoTimber", build_struvo_timber_pset_dict(comp, document))

        u_props = [
            add(f"IFCPROPERTYSINGLEVALUE('ComponentId',$,IFCTEXT('{_escape_step(str(v2_fields['ComponentId']))}'),$)"),
            add(f"IFCPROPERTYSINGLEVALUE('Discipline',$,IFCTEXT('{_escape_step(str(v2_fields['Discipline']))}'),$)"),
            add(f"IFCPROPERTYSINGLEVALUE('CatalogId',$,IFCTEXT('{_escape_step(str(v2_fields['CatalogId']))}'),$)"),
            add(f"IFCPROPERTYSINGLEVALUE('MaterialFamily',$,IFCTEXT('{_escape_step(str(v2_fields['MaterialFamily']))}'),$)"),
            add(f"IFCPROPERTYSINGLEVALUE('RequestedLOD',$,IFCINTEGER({int(v2_fields['RequestedLOD'])}),$)"),
            add(f"IFCPROPERTYSINGLEVALUE('AchievedLOD',$,IFCINTEGER({int(v2_fields['AchievedLOD'])}),$)"),
            add(f"IFCPROPERTYSINGLEVALUE('DesignStatus',$,IFCTEXT('{_escape_step(str(v2_fields['DesignStatus']))}'),$)"),
            add(f"IFCPROPERTYSINGLEVALUE('CodeUtilizationRatio',$,IFCREAL({float(v2_fields['CodeUtilizationRatio']):.4f}),$)"),
        ]
        if univ:
            u_id = univ.get("identity") or {}
            u_geom = univ.get("geometry") or {}
            u_mat = univ.get("material") or {}
            u_bim = univ.get("bim") or {}
            u_eng = univ.get("engineering") or {}
            u_con = univ.get("construction") or {}
            u_props.extend([
                add(f"IFCPROPERTYSINGLEVALUE('Variant',$,IFCTEXT('{_escape_step(str(u_id.get('variant') or ''))}'),$)"),
                add(f"IFCPROPERTYSINGLEVALUE('Revision',$,IFCINTEGER({int(u_id.get('revision') or 1)}),$)"),
                add(f"IFCPROPERTYSINGLEVALUE('Profile',$,IFCTEXT('{_escape_step(str(u_geom.get('profile') or ''))}'),$)"),
                add(f"IFCPROPERTYSINGLEVALUE('DimensionSource',$,IFCTEXT('{_escape_step(str(u_geom.get('dimension_source') or 'standard_catalog'))}'),$)"),
                add(f"IFCPROPERTYSINGLEVALUE('MaterialGrade',$,IFCTEXT('{_escape_step(str(u_mat.get('grade') or ''))}'),$)"),
                add(f"IFCPROPERTYSINGLEVALUE('MaterialFinish',$,IFCTEXT('{_escape_step(str(u_mat.get('finish') or ''))}'),$)"),
            ])
            if u_eng.get("standards"):
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('Standards',$,IFCTEXT('{_escape_step(', '.join(str(s) for s in u_eng['standards']))}'),$)"))
            if u_con.get("assembly_id"):
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('AssemblyId',$,IFCTEXT('{_escape_step(str(u_con['assembly_id']))}'),$)"))
            if u_con.get("assembly_role"):
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('AssemblyRole',$,IFCTEXT('{_escape_step(str(u_con['assembly_role']))}'),$)"))
            if u_geom.get("bar_mark"):
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('BarMark',$,IFCTEXT('{_escape_step(str(u_geom['bar_mark']))}'),$)"))
            if u_geom.get("shape_code"):
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('ShapeCode',$,IFCTEXT('{_escape_step(str(u_geom['shape_code']))}'),$)"))
            if u_geom.get("cover_m") is not None:
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('CoverM',$,IFCREAL({float(u_geom['cover_m']):.4f}),$)"))
            u_qty = univ.get("quantities") or {}
            if u_qty.get("length_m") is not None:
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('CutLengthM',$,IFCREAL({float(u_qty['length_m']):.4f}),$)"))
            if u_geom.get("override_approved"):
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('OverrideApproved',$,IFCTEXT('TRUE'),$)"))
            if u_geom.get("code_profile_id"):
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('CodeProfileId',$,IFCTEXT('{_escape_step(str(u_geom['code_profile_id']))}'),$)"))
            if u_geom.get("shape_standard"):
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('ShapeStandard',$,IFCTEXT('{_escape_step(str(u_geom['shape_standard']))}'),$)"))
            if u_geom.get("cover_reference_surface"):
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('CoverReferenceSurface',$,IFCTEXT('{_escape_step(str(u_geom['cover_reference_surface']))}'),$)"))
            if u_geom.get("bend_radius_mm") is not None:
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('BendRadiusMm',$,IFCREAL({float(u_geom['bend_radius_mm']):.2f}),$)"))
            if u_geom.get("mandrel_factor") is not None:
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('MandrelFactor',$,IFCREAL({float(u_geom['mandrel_factor']):.2f}),$)"))
            if u_geom.get("zone_tag"):
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('ZoneTag',$,IFCTEXT('{_escape_step(str(u_geom['zone_tag']))}'),$)"))
            if u_geom.get("lap_length_mm") is not None:
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('LapLengthMm',$,IFCREAL({float(u_geom['lap_length_mm']):.1f}),$)"))
            if u_geom.get("development_length_mm") is not None:
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('DevelopmentLengthMm',$,IFCREAL({float(u_geom['development_length_mm']):.1f}),$)"))
            if u_geom.get("bundle_count") is not None:
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('BundleCount',$,IFCINTEGER({int(u_geom['bundle_count'])}),$)"))
            if u_geom.get("fabrication_tolerance_mm") is not None:
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('FabricationToleranceMm',$,IFCREAL({float(u_geom['fabrication_tolerance_mm']):.1f}),$)"))
            if u_geom.get("placement_tolerance_mm") is not None:
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('PlacementToleranceMm',$,IFCREAL({float(u_geom['placement_tolerance_mm']):.1f}),$)"))
            if u_geom.get("crs"):
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('CRS',$,IFCTEXT('{_escape_step(str(u_geom['crs']))}'),$)"))
            if u_geom.get("vertical_datum"):
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('VerticalDatum',$,IFCTEXT('{_escape_step(str(u_geom['vertical_datum']))}'),$)"))
            if u_geom.get("embedment_m") is not None:
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('EmbedmentM',$,IFCREAL({float(u_geom['embedment_m']):.3f}),$)"))
            if u_geom.get("cut_volume_m3") is not None:
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('CutVolumeM3',$,IFCREAL({float(u_geom['cut_volume_m3']):.3f}),$)"))
            if u_geom.get("fill_volume_m3") is not None:
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('FillVolumeM3',$,IFCREAL({float(u_geom['fill_volume_m3']):.3f}),$)"))
            if u_eng.get("missing_evidence"):
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('MissingEvidence',$,IFCTEXT('{_escape_step('; '.join(str(m) for m in u_eng['missing_evidence']))}'),$)"))
            if u_geom.get("section_shape"):
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('SectionShape',$,IFCTEXT('{_escape_step(str(u_geom['section_shape']))}'),$)"))
            if u_geom.get("end_release_i"):
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('EndReleaseI',$,IFCTEXT('{_escape_step(str(u_geom['end_release_i']))}'),$)"))
            if u_geom.get("end_release_j"):
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('EndReleaseJ',$,IFCTEXT('{_escape_step(str(u_geom['end_release_j']))}'),$)"))
            if u_geom.get("support_restraint") and u_geom.get("support_restraint") != "none":
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('SupportRestraint',$,IFCTEXT('{_escape_step(str(u_geom['support_restraint']))}'),$)"))
            bim_props_dict = u_bim.get("properties") or {}
            if bim_props_dict.get("AnalyticalMaxMomentKNm") is not None:
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('AnalyticalMaxMomentKNm',$,IFCREAL({float(bim_props_dict['AnalyticalMaxMomentKNm']):.3f}),$)"))
            if bim_props_dict.get("NetAreaM2") is not None:
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('NetAreaM2',$,IFCREAL({float(bim_props_dict['NetAreaM2']):.4f}),$)"))
            if u_geom.get("floor_index") is not None:
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('FloorIndex',$,IFCINTEGER({int(u_geom['floor_index'])}),$)"))
            if u_geom.get("room_name"):
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('RoomName',$,IFCTEXT('{_escape_step(str(u_geom['room_name']))}'),$)"))
            if u_geom.get("pit_depth_m") is not None:
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('PitDepthM',$,IFCREAL({float(u_geom['pit_depth_m']):.3f}),$)"))
            if u_geom.get("headroom_m") is not None:
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('HeadroomM',$,IFCREAL({float(u_geom['headroom_m']):.3f}),$)"))
            if u_geom.get("system_id"):
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('SystemId',$,IFCTEXT('{_escape_step(str(u_geom['system_id']))}'),$)"))
            if u_geom.get("service_discipline"):
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('ServiceDiscipline',$,IFCTEXT('{_escape_step(str(u_geom['service_discipline']))}'),$)"))
            if u_geom.get("nominal_dia_mm") is not None:
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('NominalDiaMm',$,IFCREAL({float(u_geom['nominal_dia_mm']):.1f}),$)"))
            if u_geom.get("flow_rate") is not None:
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('FlowRate',$,IFCREAL({float(u_geom['flow_rate']):.2f}),$)"))
            if u_bim.get("render_resolution"):
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('RenderResolution',$,IFCTEXT('{_escape_step(str(u_bim['render_resolution']))}'),$)"))
            if u_bim.get("lod_tbd_requirement"):
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('LodTbdRequirement',$,IFCTEXT('{_escape_step(str(u_bim['lod_tbd_requirement']))}'),$)"))
            if u_bim.get("verified_accuracy_mm") is not None:
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('VerifiedAccuracyMm',$,IFCREAL({float(u_bim['verified_accuracy_mm']):.2f}),$)"))
            if u_con.get("install_day") is not None:
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('InstallDay',$,IFCINTEGER({int(u_con['install_day'])}),$)"))
            if u_con.get("removal_day") is not None:
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('RemovalDay',$,IFCINTEGER({int(u_con['removal_day'])}),$)"))
            eff_p_val = resolve_effective_profile(
                str(u_geom.get("profile") or ""),
                str(u_id.get("catalog_id") or ""),
                str(u_id.get("variant") or ""),
            )
            if eff_p_val:
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('EffectiveProfile',$,IFCTEXT('{_escape_step(eff_p_val)}'),$)"))
            if u_qty.get("volume_m3") is not None:
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('AnalyticalVolumeM3',$,IFCREAL({float(u_qty['volume_m3']):.6f}),$)"))
            if u_qty.get("mass_kg") is not None:
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('AnalyticalMassKg',$,IFCREAL({float(u_qty['mass_kg']):.4f}),$)"))
            if eff_p_val in (
                "i_section", "h_section", "plate_girder", "castellated_beam", "tapered_peb",
                "c_channel", "l_angle", "t_section", "z_purlin", "shs_tube", "rhs_tube", "chs_tube",
                "rcc_beam", "rcc_column", "glulam_member", "clt_panel",
            ):
                sp_meta = UniversalGeometryMeta.model_validate({**u_geom, "profile": eff_p_val})
                sp_m = compute_structural_section_properties(sp_meta)
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('SectionAreaM2',$,IFCREAL({sp_m['A_m2']:.6f}),$)"))
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('MomentOfInertiaYM4',$,IFCREAL({sp_m['Iy_m4']:.8e}),$)"))
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('MomentOfInertiaZM4',$,IFCREAL({sp_m['Iz_m4']:.8e}),$)"))
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('PlasticModulusYM3',$,IFCREAL({sp_m['Zpy_m3']:.8e}),$)"))
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('TorsionalConstantJM4',$,IFCREAL({sp_m['J_m4']:.8e}),$)"))
            elif eff_p_val in ("hex_bolt", "tc_bolt", "anchor_bolt", "threaded_rod", "socket_screw", "anchor") and u_geom.get("diameter_mm"):
                fsm_meta = UniversalGeometryMeta.model_validate({**u_geom, "profile": eff_p_val})
                fsm = compute_fastener_stress_metrics(fsm_meta)
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('ThreadPitchMm',$,IFCREAL({fsm['pitch_mm']:.3f}),$)"))
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('TensileStressAreaMm2',$,IFCREAL({fsm['tensile_stress_area_mm2']:.3f}),$)"))
                u_props.append(add(f"IFCPROPERTYSINGLEVALUE('MinorDiameterMm',$,IFCREAL({fsm['core_diameter_d3_mm']:.3f}),$)"))
        u_pset = add(
            f"IFCPROPERTYSET('{_ifc_guid()}',#{owner_hist},'Pset_StruvoCivil_UniversalComponent',$,({','.join(f'#{up}' for up in u_props)}))"
        )
        add(f"IFCRELDEFINESBYPROPERTIES('{_ifc_guid()}',#{owner_hist},$,$,(#{elem_id}),#{u_pset})")

    # Emit IfcElementAssembly (PieceMark) groups
    for (_st_i, _pm), asm in steel_assemblies.items():
        if not asm["member_ids"]:
            continue
        pm_esc = _escape_step(asm["piece_mark"])
        asm_ax = add(f"IFCAXIS2PLACEMENT3D(#{origin_pt},#{dir_z},#{dir_x})")
        asm_pl = add(f"IFCLOCALPLACEMENT(#{asm['st_pl']},#{asm_ax})")
        asm_id = add(
            f"IFCELEMENTASSEMBLY('{_ifc_guid()}',#{owner_hist},'{pm_esc}','Steel Fabrication Assembly','{pm_esc}',#{asm_pl},$,'{pm_esc}',.FACTORY.,.GIRDER.)"
        )
        m_refs = ",".join(f"#{mid}" for mid in asm["member_ids"])
        add(f"IFCRELAGGREGATES('{_ifc_guid()}',#{owner_hist},$,$,#{asm_id},({m_refs}))")
        storey_elements[asm["st_idx"]].append(asm_id)
        material_elements.setdefault(asm["mat_family"], []).append(asm_id)
        _emit_pset_struvo_is800([asm_id], asm["comp"], "IFCELEMENTASSEMBLY")

    # Emit IfcRelConnectsWithRealizingElements for mechanical fasteners (bolts, studs, anchors)
    structural_hosts = [
        r for r in elem_records
        if r["ifc_cls"] in ("IFCBEAM", "IFCCOLUMN", "IFCMEMBER", "IFCPLATE", "IFCFOOTING", "IFCSLAB")
    ]
    for rec in elem_records:
        if rec["ifc_cls"] != "IFCMECHANICALFASTENER":
            continue
        f_meta = rec["comp"].get("metadata") if isinstance(rec["comp"].get("metadata"), dict) else {}
        conn_ids = f_meta.get("connected_element_ids")
        paired_ids: list[int] = []
        if isinstance(conn_ids, (list, tuple)) and len(conn_ids) >= 2:
            for c_ref in conn_ids:
                eid_ref = elem_id_by_comp_id.get(str(c_ref))
                if eid_ref is not None and eid_ref not in paired_ids:
                    paired_ids.append(eid_ref)
        if len(paired_ids) < 2 and len(structural_hosts) >= 2:
            f_pos = rec["pos_m"]
            ranked = sorted(
                structural_hosts,
                key=lambda h: sum((h["pos_m"][k] - f_pos[k]) ** 2 for k in range(3)),
            )
            paired_ids = [ranked[0]["elem_id"], ranked[1]["elem_id"]]
        if len(paired_ids) >= 2:
            conn_type = "STUDSHEAR" if resolve_mechanical_fastener_type(rec["comp"]) == "STUDSHEARCONNECTOR" else "BOLTED"
            add(
                f"IFCRELCONNECTSWITHREALIZINGELEMENTS('{_ifc_guid()}',#{owner_hist},'FastenerConnection',$,$,#{paired_ids[0]},#{paired_ids[1]},(#{rec['elem_id']}),'{conn_type}')"
            )

    for st_idx, elem_list in enumerate(storey_elements):
        if elem_list:
            refs = ",".join(f"#{eid}" for eid in elem_list)
            add(f"IFCRELCONTAINEDINSPATIALSTRUCTURE('{_ifc_guid()}',#{owner_hist},$,$,({refs}),#{storey_ids[st_idx]})")

    for mat_fam, elem_list in material_elements.items():
        if not elem_list:
            continue
        mat_label = _escape_step(MATERIAL_DISPLAY_NAMES.get(mat_fam, mat_fam.title()))
        mat_id = add(f"IFCMATERIAL('{mat_label}',$,'{_escape_step(mat_fam)}')")
        refs = ",".join(f"#{eid}" for eid in elem_list)
        add(f"IFCRELASSOCIATESMATERIAL('{_ifc_guid()}',#{owner_hist},$,$,({refs}),#{mat_id})")

    zone_ids: list[int] = []
    base_st_pl = storey_placements[0]
    for tier_key, tier_label in TIER_LABELS.items():
        zone_id = add(
            f"IFCSPATIALZONE('{_ifc_guid()}',#{owner_hist},'{_escape_step(tier_label)}','{_escape_step(tier_key)}',$,#{base_st_pl},$,$,.NOTDEFINED.)"
        )
        zone_ids.append(zone_id)
        if tier_elements[tier_key]:
            z_refs = ",".join(f"#{eid}" for eid in tier_elements[tier_key])
            add(f"IFCRELREFERENCEDINSPATIALSTRUCTURE('{_ifc_guid()}',#{owner_hist},$,$,({z_refs}),#{zone_id})")
    add(f"IFCRELAGGREGATES('{_ifc_guid()}',#{owner_hist},$,$,#{ifc_building},({','.join(f'#{z}' for z in zone_ids)}))")

    schema_header = "IFC4X3_ADD2" if eff_schema == "IFC4X3" else "IFC4"
    header = "\n".join([
        "ISO-10303-21;",
        "HEADER;",
        "FILE_DESCRIPTION(('ViewDefinition [CoordinationView_V2.0]'),'2;1');",
        f"FILE_NAME('{_escape_step(project_name)}.ifc','{now_iso}',('StruvoCivil'),('StruvoCivil'),'{schema_header} Exporter','StruvoCivil','Preliminary');",
        f"FILE_SCHEMA(('{schema_header}'));",
        "ENDSEC;",
        "DATA;",
    ])
    footer = "\nENDSEC;\nEND-ISO-10303-21;\n"
    return (header + "\n" + "\n".join(lines) + footer).encode("utf-8")
