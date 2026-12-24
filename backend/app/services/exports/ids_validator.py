"""buildingSMART IDS 1.0 XML parser & IFC4 / IFC4X3 validator (stdlib ET + ifcopenshell)."""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any, Literal
import xml.etree.ElementTree as ET

import ifcopenshell
import ifcopenshell.util.element as ifc_element

IDS_NS = "http://standards.buildingsmart.org/IDS"
XS_NS = "http://www.w3.org/2001/XMLSchema"

DEFAULT_IDS_PATH = Path(__file__).resolve().parents[2] / "core" / "ids" / "struvocivil_preliminary_v1.ids"
VERIFIED_V2_IDS_PATH = Path(__file__).resolve().parents[2] / "core" / "ids" / "struvocivil_verified_v2.ids"

RulesetLiteral = Literal["preliminary_v1", "verified_v2"]


def resolve_ids_path(
    ids_path: str | Path | None = None,
    *,
    ruleset: RulesetLiteral = "preliminary_v1",
) -> Path:
    if ids_path is not None:
        return Path(ids_path)
    if ruleset == "verified_v2":
        return VERIFIED_V2_IDS_PATH
    return DEFAULT_IDS_PATH


def _local_tag(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def _find_child(parent: ET.Element, local_name: str) -> ET.Element | None:
    for child in parent:
        if _local_tag(child.tag) == local_name:
            return child
    return None


def _find_children(parent: ET.Element, local_name: str) -> list[ET.Element]:
    return [child for child in parent if _local_tag(child.tag) == local_name]


def _parse_value_constraint(elem: ET.Element | None) -> dict[str, Any] | None:
    """Parse an IDS <ids:simpleValue> or <xs:restriction> constraint node."""
    if elem is None:
        return None

    sv = _find_child(elem, "simpleValue")
    if sv is not None:
        return {"kind": "simple", "value": (sv.text or "").strip()}

    restr = _find_child(elem, "restriction")
    if restr is not None:
        base = str(restr.attrib.get("base") or "xs:string")
        enumerations = [
            str(e.attrib.get("value") or "")
            for e in _find_children(restr, "enumeration")
        ]
        patterns = [
            str(p.attrib.get("value") or "")
            for p in _find_children(restr, "pattern")
        ]
        bounds: dict[str, float] = {}
        for bname in ("minInclusive", "maxInclusive", "minExclusive", "maxExclusive"):
            bnode = _find_child(restr, bname)
            if bnode is not None and "value" in bnode.attrib:
                bounds[bname] = float(bnode.attrib["value"])
        min_len_node = _find_child(restr, "minLength")
        max_len_node = _find_child(restr, "maxLength")
        return {
            "kind": "restriction",
            "base": base,
            "enumerations": enumerations,
            "patterns": patterns,
            "bounds": bounds,
            "min_length": int(min_len_node.attrib["value"]) if min_len_node is not None and "value" in min_len_node.attrib else None,
            "max_length": int(max_len_node.attrib["value"]) if max_len_node is not None and "value" in max_len_node.attrib else None,
        }

    # Direct text fallback
    txt = (elem.text or "").strip()
    if txt:
        return {"kind": "simple", "value": txt}
    return None


def _matches_constraint(value: Any, constraint: dict[str, Any] | None, *, scale_factor: float = 1.0) -> tuple[bool, str | None]:
    """Check whether a raw IFC value satisfies an IDS simpleValue or xs:restriction."""
    if constraint is None:
        return True, None
    if value is None:
        return False, "Missing required value (None)"

    kind = constraint.get("kind")
    if kind == "simple":
        expected = str(constraint.get("value") or "")
        actual = str(value).strip()
        if actual.upper() == expected.upper():
            return True, None
        # Also allow numeric equality for simpleValue numeric matches
        try:
            if abs(float(value) * scale_factor - float(expected)) <= 1e-9:
                return True, None
        except (TypeError, ValueError):
            pass
        return False, f"Expected {expected!r}, got {actual!r}"

    base = str(constraint.get("base") or "xs:string").lower()
    if any(t in base for t in ("integer", "int", "decimal", "double", "float")):
        try:
            num = float(value) * scale_factor
        except (TypeError, ValueError):
            return False, f"Expected numeric ({base}), got {value!r}"
        if "integer" in base or base.endswith(":int"):
            if abs(num - round(num)) > 1e-9:
                return False, f"Expected integer, got {num!r}"
        enums = constraint.get("enumerations") or []
        if enums and all(abs(num - float(e)) > 1e-9 for e in enums):
            return False, f"Numeric value {num} not in allowed enumeration {enums}"
        bounds = constraint.get("bounds") or {}
        if "minInclusive" in bounds and num < bounds["minInclusive"] - 1e-12:
            return False, f"Value {num} < minInclusive {bounds['minInclusive']}"
        if "maxInclusive" in bounds and num > bounds["maxInclusive"] + 1e-12:
            return False, f"Value {num} > maxInclusive {bounds['maxInclusive']}"
        if "minExclusive" in bounds and num <= bounds["minExclusive"]:
            return False, f"Value {num} <= minExclusive {bounds['minExclusive']}"
        if "maxExclusive" in bounds and num >= bounds["maxExclusive"]:
            return False, f"Value {num} >= maxExclusive {bounds['maxExclusive']}"
        return True, None

    text = str(value)
    if not text.strip():
        return False, "Empty/whitespace string violates IDS required non-empty rule"
    enums = constraint.get("enumerations") or []
    if enums and text not in enums:
        return False, f"Value {text!r} not in allowed enumeration {enums}"
    for pat in constraint.get("patterns") or []:
        flags = 0
        eff_pat = pat
        if eff_pat.startswith("(?i)"):
            flags |= re.IGNORECASE
            eff_pat = eff_pat[4:]
        if not re.match(eff_pat, text, flags):
            return False, f"Value {text!r} rejected by IDS pattern {pat!r}"
    min_len = constraint.get("min_length")
    max_len = constraint.get("max_length")
    if min_len is not None and len(text) < min_len:
        return False, f"Length {len(text)} < minLength {min_len}"
    if max_len is not None and len(text) > max_len:
        return False, f"Length {len(text)} > maxLength {max_len}"
    return True, None


def _get_ifc_length_scale_to_meters(model: ifcopenshell.file) -> float:
    """Return scale factor to convert model IFC length measures into SI meters."""
    for unit in model.by_type("IfcSIUnit"):
        if str(getattr(unit, "UnitType", "") or "").upper() == "LENGTHUNIT":
            prefix = str(getattr(unit, "Prefix", "") or "").upper()
            if prefix == "MILLI":
                return 0.001
            if prefix == "CENTI":
                return 0.01
            if prefix == "KILO":
                return 1000.0
            return 1.0
    return 1.0


def _parse_facet(node: ET.Element) -> dict[str, Any]:
    tag = _local_tag(node.tag)
    cardinality = str(node.attrib.get("cardinality") or "required").strip().lower()
    facet: dict[str, Any] = {
        "facet_type": tag,
        "cardinality": cardinality,
        "instructions": str(node.attrib.get("instructions") or ""),
    }
    if tag == "entity":
        facet["name"] = _parse_value_constraint(_find_child(node, "name"))
        facet["predefinedType"] = _parse_value_constraint(_find_child(node, "predefinedType"))
    elif tag == "attribute":
        facet["name"] = _parse_value_constraint(_find_child(node, "name"))
        facet["value"] = _parse_value_constraint(_find_child(node, "value"))
    elif tag == "property":
        facet["propertySet"] = _parse_value_constraint(_find_child(node, "propertySet"))
        facet["baseName"] = _parse_value_constraint(_find_child(node, "baseName"))
        facet["value"] = _parse_value_constraint(_find_child(node, "value"))
        facet["dataType"] = str(node.attrib.get("dataType") or "").upper()
    elif tag == "classification":
        facet["system"] = _parse_value_constraint(_find_child(node, "system"))
        facet["value"] = _parse_value_constraint(_find_child(node, "value"))
    elif tag == "material":
        facet["value"] = _parse_value_constraint(_find_child(node, "value"))
    elif tag == "partOf":
        facet["relation"] = str(node.attrib.get("relation") or "").upper()
        ent_node = _find_child(node, "entity")
        facet["entity"] = _parse_facet(ent_node) if ent_node is not None else None
    return facet


def audit_ids_template(
    ids_path: str | Path | None = None,
    *,
    ruleset: RulesetLiteral = "preliminary_v1",
) -> dict[str, Any]:
    """Audit an IDS 1.0 XML file against StruvoCivil's 5 IDS authoring invariants."""
    path = resolve_ids_path(ids_path, ruleset=ruleset)
    tree = ET.parse(path)
    root = tree.getroot()
    prohibited_count = 0
    geometry_facets = 0
    spec_count = 0
    pset_names: set[str] = set()
    entity_names: set[str] = set()
    for elem in root.iter():
        ltag = _local_tag(elem.tag)
        if ltag == "specification":
            spec_count += 1
        if str(elem.attrib.get("cardinality") or "").lower() == "prohibited":
            prohibited_count += 1
        if ltag in ("geometry", "boundingBox", "mesh", "coordinates"):
            geometry_facets += 1
        if ltag == "propertySet":
            sv = _find_child(elem, "simpleValue")
            if sv is not None and (sv.text or "").strip():
                pset_names.add((sv.text or "").strip())
        if ltag == "specification":
            app_node = _find_child(elem, "applicability")
            if app_node is not None:
                for ent_node in _find_children(app_node, "entity"):
                    nc = _parse_value_constraint(_find_child(ent_node, "name"))
                    if nc:
                        if nc.get("kind") == "simple" and nc.get("value"):
                            entity_names.add(str(nc["value"]).upper())
                        for ev in nc.get("enumerations") or []:
                            entity_names.add(str(ev).upper())
    return {
        "ids_path": str(path),
        "specification_count": spec_count,
        "uses_prohibited_cardinality": prohibited_count > 0,
        "prohibited_count": prohibited_count,
        "uses_geometry_facets": geometry_facets > 0,
        "property_sets": sorted(pset_names),
        "applicable_entity_types": sorted(entity_names),
        "compliant_with_authoring_rules": prohibited_count == 0 and geometry_facets == 0 and spec_count > 0,
    }


def _entity_matches_facet(
    entity: ifcopenshell.entity_instance,
    facet: dict[str, Any],
    *,
    length_scale_m: float = 1.0,
    cache: dict[str, dict[int, Any]] | None = None,
) -> tuple[bool, str | None]:
    """Evaluate a single IDS facet against an IFC entity (explicit concrete types, no inheritance)."""
    ftype = facet["facet_type"]
    cardinality = facet.get("cardinality", "required")

    if ftype == "entity":
        cls_name = entity.is_a().upper()
        ok, err = _matches_constraint(cls_name, facet.get("name"))
        if not ok:
            return False, f"Entity type {cls_name}: {err}"
        if facet.get("predefinedType") is not None:
            ptype = getattr(entity, "PredefinedType", None)
            ok_p, err_p = _matches_constraint(ptype, facet["predefinedType"])
            if not ok_p:
                return False, f"PredefinedType {ptype!r}: {err_p}"
        return True, None

    if ftype == "attribute":
        attr_c = facet.get("name") or {}
        attr_name = str(attr_c.get("value") or "")
        raw_val = getattr(entity, attr_name, None) if attr_name and hasattr(entity, attr_name) else None
        if raw_val is None or (isinstance(raw_val, str) and not raw_val.strip()):
            if cardinality == "optional":
                return True, None
            return False, f"Required attribute {attr_name!r} is missing or blank"
        ok, err = _matches_constraint(raw_val, facet.get("value"))
        return ok, (f"Attribute {attr_name!r}: {err}" if not ok else None)

    if ftype == "property":
        pset_c = facet.get("propertySet") or {}
        prop_c = facet.get("baseName") or {}
        pset_name = str(pset_c.get("value") or "")
        prop_name = str(prop_c.get("value") or "")
        eid = entity.id() if cache is not None else None
        if cache is not None and eid is not None and eid in cache["psets"]:
            psets = cache["psets"][eid]
        else:
            psets = ifc_element.get_psets(entity) or {}
            if cache is not None and eid is not None:
                cache["psets"][eid] = psets
        pset_dict = psets.get(pset_name)
        if not isinstance(pset_dict, dict) or prop_name not in pset_dict:
            if cardinality == "optional":
                return True, None
            return False, f"Required property {pset_name}.{prop_name} is missing"
        val = pset_dict.get(prop_name)
        if val is None or (isinstance(val, str) and not val.strip()):
            if cardinality == "optional":
                return False, f"Property {pset_name}.{prop_name} is blank"
            return False, f"Required property {pset_name}.{prop_name} is blank"
        dtype = facet.get("dataType") or ""
        scale = length_scale_m if dtype == "IFCLENGTHMEASURE" else 1.0
        ok, err = _matches_constraint(val, facet.get("value"), scale_factor=scale)
        return ok, (f"Property {pset_name}.{prop_name}: {err}" if not ok else None)

    if ftype == "material":
        eid = entity.id() if cache is not None else None
        if cache is not None and eid is not None and eid in cache["materials"]:
            mats = cache["materials"][eid]
        else:
            mats = ifc_element.get_materials(entity) or []
            if cache is not None and eid is not None:
                cache["materials"][eid] = mats
        if not mats:
            if cardinality == "optional":
                return True, None
            return False, "Required material association is missing"
        if facet.get("value") is not None:
            for m in mats:
                mname = getattr(m, "Name", None) or getattr(m, "LayerSetName", None)
                ok, _ = _matches_constraint(mname, facet["value"])
                if ok:
                    return True, None
            return False, f"Material does not satisfy {facet['value']}"
        return True, None

    if ftype == "classification":
        refs = [
            rel.RelatingClassification
            for rel in (getattr(entity, "HasAssociations", None) or [])
            if rel.is_a("IfcRelAssociatesClassification") and getattr(rel, "RelatingClassification", None) is not None
        ]
        if not refs:
            if cardinality == "optional":
                return True, None
            return False, "Required classification association is missing"
        if facet.get("value") is not None or facet.get("system") is not None:
            for ref in refs:
                code = getattr(ref, "Identification", None) or getattr(ref, "ItemReference", None) or getattr(ref, "Name", None)
                sys_ref = getattr(ref, "ReferencedSource", None)
                sys_name = getattr(sys_ref, "Name", None) if sys_ref is not None else None
                ok_v, _ = _matches_constraint(code, facet.get("value"))
                ok_s, _ = _matches_constraint(sys_name, facet.get("system"))
                if ok_v and ok_s:
                    return True, None
            return False, "Classification reference does not match IDS constraint"
        return True, None

    if ftype == "partOf":
        eid = entity.id() if cache is not None else None
        if cache is not None and eid is not None and eid in cache["parents"]:
            parents = cache["parents"][eid]
        else:
            parents = []
            container = ifc_element.get_container(entity)
            if container is not None:
                parents.append(container)
            for rel in getattr(entity, "Decomposes", None) or []:
                rel_obj = getattr(rel, "RelatingObject", None)
                if rel_obj is not None:
                    parents.append(rel_obj)
            if cache is not None and eid is not None:
                cache["parents"][eid] = parents
        if not parents:
            if cardinality == "optional":
                return True, None
            return False, "Element is not contained in or partOf any spatial/parent container"
        parent_ent_facet = facet.get("entity")
        if parent_ent_facet is not None:
            for p in parents:
                ok, _ = _entity_matches_facet(p, parent_ent_facet, length_scale_m=length_scale_m, cache=cache)
                if ok:
                    return True, None
            p_types = [p.is_a() for p in parents]
            return False, f"Parent containers {p_types} do not match IDS partOf entity constraint"
        return True, None

    return True, None


def validate_ifc_against_ids(
    ifc_path_or_bytes: str | bytes | Path,
    ids_path: str | Path | None = None,
    *,
    ruleset: RulesetLiteral = "preliminary_v1",
) -> dict[str, Any]:
    """Validate an IFC4 / IFC4X3 STEP model against a buildingSMART IDS 1.0 XML specification."""
    eff_ids_path = resolve_ids_path(ids_path, ruleset=ruleset)
    if not eff_ids_path.exists():
        raise FileNotFoundError(f"IDS specification file not found: {eff_ids_path}")

    if isinstance(ifc_path_or_bytes, bytes):
        ifc_text = ifc_path_or_bytes.decode("utf-8", errors="replace")
        model = ifcopenshell.file.from_string(ifc_text)
    elif isinstance(ifc_path_or_bytes, Path):
        model = ifcopenshell.open(str(ifc_path_or_bytes))
    else:
        raw_str = str(ifc_path_or_bytes)
        if "ISO-10303-21" in raw_str and "\n" in raw_str:
            model = ifcopenshell.file.from_string(raw_str)
        else:
            model = ifcopenshell.open(raw_str)

    ifc_schema = str(model.schema or "IFC4").upper()
    norm_schema = "IFC4X3_ADD2" if ifc_schema.startswith("IFC4X3") else ifc_schema
    length_scale_m = _get_ifc_length_scale_to_meters(model)

    tree = ET.parse(eff_ids_path)
    root = tree.getroot()
    info_node = _find_child(root, "info")
    ids_title = ""
    ids_version = "1.0"
    if info_node is not None:
        tnode = _find_child(info_node, "title")
        vnode = _find_child(info_node, "version")
        ids_title = (tnode.text or "").strip() if tnode is not None else ""
        ids_version = (vnode.text or "1.0").strip() if vnode is not None else "1.0"

    specs_parent = _find_child(root, "specifications")
    spec_nodes = _find_children(specs_parent, "specification") if specs_parent is not None else []
    all_entities = list(model)
    entity_cache: dict[str, dict[int, Any]] = {"psets": {}, "materials": {}, "parents": {}}

    spec_results: list[dict[str, Any]] = []
    findings: list[dict[str, Any]] = []
    passed_specs = 0
    failed_specs = 0

    for spec in spec_nodes:
        spec_name = str(spec.attrib.get("name") or "UnnamedSpecification")
        ifc_versions_raw = str(spec.attrib.get("ifcVersion") or "IFC4 IFC4X3_ADD2").upper().split()
        schema_applies = (not ifc_versions_raw) or (norm_schema in ifc_versions_raw) or (ifc_schema in ifc_versions_raw)
        if not schema_applies:
            spec_results.append(
                {
                    "name": spec_name,
                    "ifc_versions": ifc_versions_raw,
                    "skipped": True,
                    "passed": True,
                    "applicable_count": 0,
                    "passed_count": 0,
                    "failed_count": 0,
                    "failures": [],
                }
            )
            passed_specs += 1
            continue

        app_node = _find_child(spec, "applicability")
        req_node = _find_child(spec, "requirements")
        min_occurs = int(app_node.attrib.get("minOccurs") or 0) if app_node is not None else 0
        max_occurs_raw = app_node.attrib.get("maxOccurs") if app_node is not None else "unbounded"
        max_occurs = None if (max_occurs_raw is None or max_occurs_raw == "unbounded") else int(max_occurs_raw)

        app_facets = [_parse_facet(ch) for ch in (list(app_node) if app_node is not None else [])]
        req_facets = [_parse_facet(ch) for ch in (list(req_node) if req_node is not None else [])]

        applicable_entities: list[ifcopenshell.entity_instance] = []
        for ent in all_entities:
            if not hasattr(ent, "GlobalId"):
                continue
            if app_facets and all(_entity_matches_facet(ent, f, length_scale_m=length_scale_m, cache=entity_cache)[0] for f in app_facets):
                applicable_entities.append(ent)

        failures: list[dict[str, Any]] = []
        passed_count = 0

        if len(applicable_entities) < min_occurs:
            failures.append(
                {
                    "entity_id": None,
                    "entity_type": None,
                    "global_id": None,
                    "name": None,
                    "reason": f"Specification {spec_name} expected >= {min_occurs} applicable entity, found {len(applicable_entities)}",
                }
            )
        if max_occurs is not None and len(applicable_entities) > max_occurs:
            failures.append(
                {
                    "entity_id": None,
                    "entity_type": None,
                    "global_id": None,
                    "name": None,
                    "reason": f"Specification {spec_name} expected <= {max_occurs} applicable entity, found {len(applicable_entities)}",
                }
            )

        for ent in applicable_entities:
            ent_errors: list[str] = []
            for rf in req_facets:
                ok, err = _entity_matches_facet(ent, rf, length_scale_m=length_scale_m, cache=entity_cache)
                if not ok and err:
                    ent_errors.append(err)
            if ent_errors:
                failures.append(
                    {
                        "entity_id": ent.id(),
                        "entity_type": ent.is_a(),
                        "global_id": getattr(ent, "GlobalId", None),
                        "name": getattr(ent, "Name", None),
                        "reason": "; ".join(ent_errors),
                    }
                )
            else:
                passed_count += 1

        spec_passed = len(failures) == 0
        if spec_passed:
            passed_specs += 1
        else:
            failed_specs += 1
            for fail in failures[:20]:
                findings.append(
                    {
                        "specification": spec_name,
                        "severity": "error",
                        "entity_type": fail["entity_type"],
                        "global_id": fail["global_id"],
                        "name": fail["name"],
                        "message": fail["reason"],
                    }
                )

        spec_results.append(
            {
                "name": spec_name,
                "ifc_versions": ifc_versions_raw,
                "skipped": False,
                "passed": spec_passed,
                "applicable_count": len(applicable_entities),
                "passed_count": passed_count,
                "failed_count": len(failures),
                "failures": failures,
            }
        )

    return {
        "passed": failed_specs == 0,
        "ids_title": ids_title,
        "ids_version": ids_version,
        "ids_path": str(eff_ids_path),
        "ifc_schema": ifc_schema,
        "total_specifications": len(spec_results),
        "passed_specifications": passed_specs,
        "failed_specifications": failed_specs,
        "specifications": spec_results,
        "findings": findings,
    }
