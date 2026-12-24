"""IFC4 / IFC4X3 exchange of resolved CAD instances in an isolated IfcOpenShell child."""

from collections import defaultdict
from uuid import NAMESPACE_URL, uuid5
import math

import ifcopenshell
import ifcopenshell.validate

from app.services.exports.ifc_semantics import (
    build_struvo_civil_alignment_pset_dict,
    build_struvo_is800_pset_dict,
    build_struvo_mepf_pset_dict,
    build_struvo_rcc_pset_dict,
    build_struvo_timber_pset_dict,
    build_universal_pset_dict,
    build_universal_pset_v2_fields,
    resolve_crs_metadata,
)


def degrees(value):
    units = round(abs(value) * 3600_000_000)
    deg, remainder = divmod(units, 3600_000_000)
    minutes, remainder = divmod(remainder, 60_000_000)
    seconds, fraction = divmod(remainder, 1_000_000)
    return [int(v if value >= 0 else -v) for v in (deg, minutes, seconds, fraction)]


def properties(c):
    return build_universal_pset_dict(c)


def schema_classes(schema_name="IFC4"):
    wrapper_name = "IFC4X3_ADD2" if str(schema_name).upper().startswith("IFC4X3") else "IFC4"
    schema = ifcopenshell.ifcopenshell_wrapper.schema_by_name(wrapper_name)
    classes = {e.name().upper(): e.name() for e in schema.entities() if not e.is_abstract()}
    return schema, classes


def resolve_entity(c, schema, classes):
    requested = str(c.get("entity") or "IFCMEMBER").upper()
    legacy_alias = {
        "IFCWALLSTANDARDCASE": "IFCWALL",
        "IFCSLABSTANDARDCASE": "IFCSLAB",
        "IFCBEAMSTANDARDCASE": "IFCBEAM",
        "IFCCOLUMNSTANDARDCASE": "IFCCOLUMN",
        "IFCOPENINGSTANDARDCASE": "IFCOPENINGELEMENT",
    }
    requested = legacy_alias.get(requested, requested)
    entity = classes.get(requested, "IfcBuildingElementProxy")
    declaration = schema.declaration_by_name(entity)
    while declaration is not None and declaration.name() != "IfcElement":
        declaration = declaration.supertype()
    if declaration is None or entity in ("IfcOpeningElement", "IfcBuildingElementPart"):
        entity = "IfcBuildingElementProxy"
    if entity == "IfcWallStandardCase":
        entity = "IfcWall"
    return entity


def inspect_ifc(components, schema_name="IFC4"):
    schema, classes = schema_classes(schema_name)
    return [{"entity":resolve_entity(c, schema, classes),
             "Pset_StruvoCivil_UniversalComponent":properties(c)} for c in components]


def write_ifc(data, path):
    eff_schema = str(data.get("schema") or "IFC4").upper()
    is_4x3 = eff_schema.startswith("IFC4X3")
    ifc_file_schema = "IFC4X3_ADD2" if is_4x3 else "IFC4"
    model = ifcopenshell.file(schema=ifc_file_schema)
    new = model.create_entity

    def guid(*keys):
        value = uuid5(NAMESPACE_URL, repr((data["project_id"], *keys)))
        return ifcopenshell.guid.compress(value.hex)

    def direction(xyz):
        return new("IfcDirection", [float(v) for v in xyz])

    def axis(pos=(0, 0, 0), rot=(0, 0, 0)):
        x, y, z = map(math.radians, rot)
        sx, sy, sz = math.sin(x), math.sin(y), math.sin(z)
        cx, cy, cz = math.cos(x), math.cos(y), math.cos(z)
        return new(
            "IfcAxis2Placement3D",
            new("IfcCartesianPoint", [float(v) for v in pos]),
            direction((cz * sy * cx + sz * sx, sz * sy * cx - cz * sx, cy * cx)),
            direction((cz * cy, sz * cy, -sy)),
        )

    heading = math.radians(data["origin"].get("heading_deg", 0))
    world_wcs = axis()
    context = new(
        "IfcGeometricRepresentationContext",
        None,
        "Model",
        3,
        1e-7,
        world_wcs,
        direction((-math.sin(heading), math.cos(heading))),
    )
    body_subcontext = new(
        "IfcGeometricRepresentationSubContext",
        ContextIdentifier="Body",
        ContextType="Model",
        ParentContext=context,
        TargetView="MODEL_VIEW",
    )
    plan_context = new(
        "IfcGeometricRepresentationContext",
        None,
        "Plan",
        2,
        1e-5,
        world_wcs,
        direction((-math.sin(heading), math.cos(heading))),
    )
    footprint_subcontext = new(
        "IfcGeometricRepresentationSubContext",
        ContextIdentifier="FootPrint",
        ContextType="Plan",
        ParentContext=plan_context,
        TargetView="PLAN_VIEW",
    )
    axis_subcontext = new(
        "IfcGeometricRepresentationSubContext",
        ContextIdentifier="Axis",
        ContextType="Plan",
        ParentContext=plan_context,
        TargetView="PLAN_VIEW",
    )
    annotation_subcontext = new(
        "IfcGeometricRepresentationSubContext",
        ContextIdentifier="Annotation",
        ContextType="Plan",
        ParentContext=plan_context,
        TargetView="PLAN_VIEW",
    )
    units = new(
        "IfcUnitAssignment",
        [
            new("IfcSIUnit", UnitType=unit + "UNIT", Name=name, Prefix=prefix)
            for unit, name, prefix in (
                ("LENGTH", "METRE", None),
                ("VOLUME", "CUBIC_METRE", None),
                ("AREA", "SQUARE_METRE", None),
                ("MASS", "GRAM", "KILO"),
            )
        ],
    )
    project = new(
        "IfcProject",
        GlobalId=guid("project"),
        Name=data["name"],
        UnitsInContext=units,
        RepresentationContexts=[context, plan_context],
        Phase="Preliminary",
        Description=f"Revision {data.get('revision') or 'latest'}",
    )
    origin = data["origin"]
    if is_4x3 and data.get("map_conversion", True):
        crs_meta = data.get("crs") or resolve_crs_metadata(origin)
        proj_crs = new(
            "IfcProjectedCRS",
            Name=crs_meta["projected_crs"],
            GeodeticDatum=crs_meta["geodetic_datum"],
            VerticalDatum=crs_meta["vertical_datum"],
            MapProjection=crs_meta["map_projection"],
            MapZone=crs_meta["map_zone"],
        )
        new(
            "IfcMapConversion",
            SourceCRS=context,
            TargetCRS=proj_crs,
            Eastings=float(crs_meta["eastings"]),
            Northings=float(crs_meta["northings"]),
            OrthogonalHeight=float(crs_meta["orthogonal_height"]),
            XAxisAbscissa=float(crs_meta["x_axis_abscissa"]),
            XAxisOrdinate=float(crs_meta["x_axis_ordinate"]),
        )
    site = new(
        "IfcSite",
        GlobalId=guid("site"),
        Name="Site",
        RefLatitude=degrees(origin["lat"]) if origin["lat"] is not None else None,
        RefLongitude=degrees(origin["lng"]) if origin["lng"] is not None else None,
        RefElevation=origin["elevation_m"],
    )
    fac = data.get("facility") or {}
    fac_entity = fac.get("entity") if is_4x3 else "IfcBuilding"
    part_entity = fac.get("part_entity") if is_4x3 else "IfcBuildingStorey"
    fac_kwargs = {"GlobalId": guid("building"), "Name": data["name"]}
    if is_4x3 and fac_entity != "IfcBuilding":
        fac_kwargs["CompositionType"] = "COMPLEX"
        if fac.get("predefined_type"):
            fac_kwargs["PredefinedType"] = fac["predefined_type"]
        if fac.get("object_type"):
            fac_kwargs["ObjectType"] = fac["object_type"]
    building = new(fac_entity or "IfcBuilding", **fac_kwargs)

    def aggregate(parent, children):
        new(
            "IfcRelAggregates",
            GlobalId=guid("aggregate", parent.GlobalId),
            RelatingObject=parent,
            RelatedObjects=children,
        )

    aggregate(project, [site])
    aggregate(site, [building])
    storeys, products, ports, shapes, materials = {}, {}, {}, {}, {}
    assemblies, containment = defaultdict(list), defaultdict(list)
    links = []

    def _footprint_rep(c):
        bounds = (c.get("cad") or {}).get("bounds_m")
        if not bounds or len(bounds) < 6:
            return None
        x0, y0, _, x1, y1, _ = [float(v) for v in bounds[:6]]
        if abs(x1 - x0) < 1e-6 or abs(y1 - y0) < 1e-6:
            return None
        pts_2d = [
            new("IfcCartesianPoint", [x0, y0]),
            new("IfcCartesianPoint", [x1, y0]),
            new("IfcCartesianPoint", [x1, y1]),
            new("IfcCartesianPoint", [x0, y1]),
            new("IfcCartesianPoint", [x0, y0]),
        ]
        poly = new("IfcPolyline", pts_2d)
        return new("IfcShapeRepresentation", footprint_subcontext, "FootPrint", "Curve2D", [poly])

    def representation(c):
        cad = c["cad"]
        key = cad["hash"]
        if key in shapes:
            # Each representation must belong to a single product definition (IFC4 WR11).
            # Its geometric items can be shared by identical placed instances.
            kind, body = shapes[key]
            return new("IfcShapeRepresentation", body_subcontext, "Body", kind, [body])
        g = (c.get("universal") or {}).get("geometry", {})
        scale = c["transform"].get("scale", [1, 1, 1])
        profile = None
        if (
            cad["profile"] in ("i_section", "h_section")
            and scale == [1, 1, 1]
            and g.get("web_thickness_mm")
            and cad.get("section")
            and g.get("flange_width_mm")
            and g.get("flange_thickness_mm")
        ):
            profile = new(
                "IfcIShapeProfileDef",
                ProfileType="AREA",
                OverallWidth=g["flange_width_mm"] / 1000,
                OverallDepth=g["height_mm"] / 1000,
                WebThickness=g["web_thickness_mm"] / 1000,
                FlangeThickness=g["flange_thickness_mm"] / 1000,
                FilletRadius=(g.get("root_radius_mm") or 0) / 1000 or None,
            )
        if cad["profile"] in (
            "box",
            "generic_box",
            "rcc_column",
            "rcc_beam",
            "glulam_member",
            "concrete_member",
        ):
            dims = [b - a for a, b in zip(cad["bounds_m"], cad["bounds_m"][3:])]
            if g.get("diameter_mm") and scale[0] == scale[1]:
                profile = new("IfcCircleProfileDef", ProfileType="AREA", Radius=dims[0] / 2)
            elif not g.get("diameter_mm"):
                profile = new("IfcRectangleProfileDef", ProfileType="AREA", XDim=dims[0], YDim=dims[1])
        if profile:
            depth = cad["bounds_m"][5] - cad["bounds_m"][2]
            body = new("IfcExtrudedAreaSolid", profile, axis((0, 0, -depth / 2)), direction((0, 0, 1)), depth)
            kind = "SweptSolid"
        else:
            mesh = data["meshes"][key]
            # Weld common face boundaries before setting the closed-shell flag.
            vertices, indices, faces, edges = [], {}, [], defaultdict(int)
            for point in mesh["positions"]:
                pt = tuple(round(float(v), 6) for v in point)
                indices.setdefault(pt, len(indices) + 1)
                vertices.append(indices[pt])
            for tri in mesh["triangles"]:
                a, b, d = [vertices[i] for i in tri]
                if a == b or a == d or b == d:
                    continue
                faces.append((a, b, d))
                for i, j in ((a, b), (b, d), (d, a)):
                    edges[min(i, j), max(i, j)] += 1
            body = new(
                "IfcTriangulatedFaceSet",
                Coordinates=new("IfcCartesianPointList3D", list(indices)),
                Closed=bool(faces) and all(count == 2 for count in edges.values()),
                CoordIndex=faces,
            )
            kind = "Tessellation"
        rep = new("IfcShapeRepresentation", body_subcontext, "Body", kind, [body])
        shapes[key] = (kind, body)
        return rep

    schema, classes = schema_classes(ifc_file_schema)
    for c in data["components"]:
        cid = c["id"]
        u = c.get("universal") or {}
        geom = u.get("geometry", {})
        floor = geom.get("floor_index") or 0
        if floor not in storeys:
            if is_4x3 and part_entity != "IfcBuildingStorey":
                storeys[floor] = new(
                    part_entity,
                    GlobalId=guid("level", floor),
                    Name=f"Facility Part {floor}",
                    CompositionType="ELEMENT",
                    UsageType=fac.get("usage_type") or "LONGITUDINAL",
                )
            else:
                storeys[floor] = new("IfcBuildingStorey", GlobalId=guid("level", floor), Name=f"Level {floor}")
        tf = c["transform"]
        place = new("IfcLocalPlacement", None, axis(tf["position"], tf["rotation_deg"]))
        entity = resolve_entity(c, schema, classes)
        try:
            reps = [representation(c)]
            fp_rep = _footprint_rep(c)
            if fp_rep is not None:
                reps.append(fp_rep)
            shape = new("IfcProductDefinitionShape", Representations=reps)
            obj = new(
                entity,
                GlobalId=guid("element", cid),
                Name=c.get("name") or cid,
                Tag=cid,
                ObjectPlacement=place,
                Representation=shape,
            )
        except Exception as exc:
            raise ValueError(f"{cid}: {exc}") from exc
        predefined = (u.get("bim") or {}).get("ifc_predefined_type")
        if predefined and hasattr(obj, "PredefinedType"):
            attr = next(
                a for a in schema.declaration_by_name(entity).all_attributes() if a.name() == "PredefinedType"
            )
            options = attr.type_of_attribute().declared_type().enumeration_items()
            if predefined.upper() in options and predefined.upper() != "USERDEFINED":
                obj.PredefinedType = predefined.upper()
        products[cid] = obj
        assembly = (u.get("construction") or {}).get("assembly_id")
        if assembly:
            assemblies[(floor, assembly)].append(obj)
        else:
            containment[floor].append(obj)
        material = u.get("material") or c.get("material") or {}
        grade = material.get("grade") or material.get("name") or material.get("family") or "Unspecified"
        material_key = (material.get("material_id"), material.get("family"), grade)
        if material_key not in materials:
            materials[material_key] = new("IfcMaterial", Name=grade, Category=material.get("family"))
        new(
            "IfcRelAssociatesMaterial",
            GlobalId=guid("material", cid),
            RelatedObjects=[obj],
            RelatingMaterial=materials[material_key],
        )
        props = []
        for key, value in properties(c).items():
            if value is None:
                continue
            typ = {bool: "IfcBoolean", float: "IfcReal", int: "IfcInteger"}.get(type(value), "IfcText")
            props.append(
                new(
                    "IfcPropertySingleValue",
                    key,
                    None,
                    new(typ, str(value) if typ == "IfcText" else value),
                    None,
                )
            )
        pset = new(
            "IfcPropertySet",
            GlobalId=guid("props", cid),
            Name="Pset_StruvoCivil_UniversalComponent",
            HasProperties=props,
        )
        q = u.get("quantities") or c["cad"]
        values = [
            new("IfcQuantity" + typ, label, None, None, int(round(float(q[key]))) if typ == "Count" else float(q[key]))
            for key, typ, label in (
                ("volume_m3", "Volume", "NetVolume"),
                ("mass_kg", "Weight", "NetWeight"),
                ("length_m", "Length", "Length"),
                ("surface_area_m2", "Area", "SurfaceArea"),
                ("count", "Count", "Count"),
            )
            if q.get(key)
        ]
        qto = new(
            "IfcElementQuantity", GlobalId=guid("quantities", cid), Name="Qto_StruvoCivil", Quantities=values
        )
        defs_to_attach = [pset, qto]

        v2_fields = build_universal_pset_v2_fields(c, data)
        disc_v2 = v2_fields["Discipline"]
        disc_map: dict[str, Any] | None = None
        disc_pset_name: str | None = None
        if disc_v2 == "structural_steel":
            disc_pset_name = "Pset_StruvoIS800"
            disc_map = build_struvo_is800_pset_dict(c, data, ifc_entity=entity.upper())
        elif disc_v2 == "structural_rcc":
            disc_pset_name = "Pset_StruvoRCC"
            disc_map = build_struvo_rcc_pset_dict(c, data)
        elif disc_v2 == "mepf":
            disc_pset_name = "Pset_StruvoMEPF"
            disc_map = build_struvo_mepf_pset_dict(c, data)
        elif disc_v2 == "civil_alignment":
            disc_pset_name = "Pset_StruvoCivilAlignment"
            disc_map = build_struvo_civil_alignment_pset_dict(c, data)
        elif disc_v2 == "timber":
            disc_pset_name = "Pset_StruvoTimber"
            disc_map = build_struvo_timber_pset_dict(c, data)
        if disc_pset_name and disc_map:
            d_props = []
            for dk, dv in disc_map.items():
                if dv is None:
                    continue
                dtyp = {bool: "IfcBoolean", float: "IfcReal", int: "IfcInteger"}.get(type(dv), "IfcText")
                d_props.append(
                    new(
                        "IfcPropertySingleValue",
                        dk,
                        None,
                        new(dtyp, str(dv) if dtyp == "IfcText" else dv),
                        None,
                    )
                )
            if d_props:
                defs_to_attach.append(
                    new(
                        "IfcPropertySet",
                        GlobalId=guid("disc_props", cid, disc_pset_name),
                        Name=disc_pset_name,
                        HasProperties=d_props,
                    )
                )

        for definition in defs_to_attach:
            new(
                "IfcRelDefinesByProperties",
                GlobalId=guid("definition", definition.GlobalId),
                RelatedObjects=[obj],
                RelatingPropertyDefinition=definition,
            )
        local_ports = []
        for i, spec in enumerate(geom.get("ports") or []):
            port = new("IfcDistributionPort", GlobalId=guid("port", cid, i), Name=spec.get("id") or str(i))
            if spec.get("pt_m"):
                port.ObjectPlacement = new("IfcLocalPlacement", None, axis(spec["pt_m"]))
            local_ports.append(port)
            if spec.get("connected_to"):
                links.append((port, spec["connected_to"]))
        if local_ports:
            ports[cid] = local_ports
            new("IfcRelNests", GlobalId=guid("ports", cid), RelatingObject=obj, RelatedObjects=local_ports)

    fac_children = list(storeys.values())
    if is_4x3 and fac_entity != "IfcBuilding":
        align_info = data.get("alignment") or {}
        seg_len = max(10.0, float(align_info.get("total_length_m") or align_info.get("span_length_m") or 120.0))
        align = new(
            "IfcAlignment",
            GlobalId=guid("alignment"),
            Name=f"{data['name']} Primary Alignment",
            PredefinedType="USERDEFINED",
        )
        h_align = new("IfcAlignmentHorizontal", GlobalId=guid("alignment_h"))
        h_seg = new(
            "IfcAlignmentSegment",
            GlobalId=guid("alignment_seg_0"),
            DesignParameters=new(
                "IfcAlignmentHorizontalSegment",
                StartPoint=new("IfcCartesianPoint", [0.0, 0.0]),
                StartDirection=0.0,
                StartRadiusOfCurvature=0.0,
                EndRadiusOfCurvature=0.0,
                SegmentLength=seg_len,
                PredefinedType="LINE",
            ),
        )
        new("IfcRelNests", GlobalId=guid("nest_h_seg"), RelatingObject=h_align, RelatedObjects=[h_seg])
        new("IfcRelNests", GlobalId=guid("nest_align"), RelatingObject=align, RelatedObjects=[h_align])
        fac_children.append(align)
    aggregate(building, fac_children)
    for (floor, name), members in assemblies.items():
        group = new(
            "IfcElementAssembly",
            GlobalId=guid("assembly", floor, name),
            Name=name,
            PredefinedType="NOTDEFINED",
        )
        aggregate(group, members)
        containment[floor].append(group)
    for floor, members in containment.items():
        new(
            "IfcRelContainedInSpatialStructure",
            GlobalId=guid("contains", floor),
            RelatedElements=members,
            RelatingStructure=storeys[floor],
        )
    assigned = set()
    for port, target in links:
        if target in ports and len(ports[target]) == 1 and target not in assigned:
            assigned.add(target)
            new(
                "IfcRelConnectsPorts",
                GlobalId=guid("connection", port.GlobalId),
                RelatingPort=port,
                RelatedPort=ports[target][0],
            )
    for c in data["components"]:
        u = c.get("universal") or {}
        host = (u.get("connections") or {}).get("host_component_id")
        if host not in products:
            continue
        obj = products[c["id"]]
        if c["cad"]["profile"] in ("door_assembly", "window_assembly"):
            opening = new(
                "IfcOpeningElement",
                GlobalId=guid("opening", c["id"]),
                Name="Hosted opening",
                ObjectPlacement=obj.ObjectPlacement,
                PredefinedType="OPENING",
            )
            new(
                "IfcRelVoidsElement",
                GlobalId=guid("void", c["id"]),
                RelatingBuildingElement=products[host],
                RelatedOpeningElement=opening,
            )
            new(
                "IfcRelFillsElement",
                GlobalId=guid("fill", c["id"]),
                RelatingOpeningElement=opening,
                RelatedBuildingElement=obj,
            )
        else:
            new(
                "IfcRelConnectsElements",
                GlobalId=guid("host", c["id"]),
                RelatingElement=products[host],
                RelatedElement=obj,
            )
    model.write(str(path))
    log = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(str(path), log)
    errors = [issue for issue in log.statements if issue["level"] == "error"]
    if errors:
        raise ValueError("IFC validation failed: " + errors[0]["message"])
