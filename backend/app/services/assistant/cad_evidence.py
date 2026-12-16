"""Read-only evidence from the saved model and the isolated exchange workers."""
from collections import Counter
from copy import deepcopy
import json
import math
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field
from app.db.models import ModelRevision
from app.experimental.cad_worker import WorkerFailure, run_catalog_worker
from app.services.design.catalog_cad import recipe_for, exchange_transform, sync_host_geometry
from app.services.design.opensees_benchmark import digest
from app.services.exports.ifc_export import _classify_tier, _ifc_entity_for_component

PAGE = 16
FACTORS = {"m":1.0, "cm":100.0, "mm":1000.0, "ft":1/0.3048, "in":1/0.0254}


class Inspection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    project_id: int = Field(gt=0)
    revision_id: int = Field(gt=0)
    component_ids: list[Annotated[str, Field(min_length=1, max_length=255)]] = Field(default_factory=list, max_length=PAGE)
    offset: int = Field(default=0, ge=0, le=100000)
    tolerance_mm: float = Field(default=0.1, ge=0, le=10)
    display_unit: Literal["m","cm","mm","ft","in"] = "m"


def _index(doc):
    components = doc.get("components", [])
    index = {c["id"]:c for c in components}
    if len(index) != len(components):
        raise ValueError("Duplicate component identity")
    return index


def _changes(index, previous):
    if previous is None:
        return None
    old = _index(previous.document_json)
    changed = sorted(k for k in old.keys() & index.keys() if digest(old[k]) != digest(index[k]))
    result = {"previousRevisionId":previous.id}
    for label, ids in (("added",sorted(index.keys()-old.keys())), ("removed",sorted(old.keys()-index.keys())), ("changed",changed)):
        result[label] = {"count":len(ids), "ids":ids[:50]}
    return result


def _references(c):
    links = (c.get("universal") or {}).get("connections") or {}
    refs = {links.get("host_component_id"), c.get("parent_id")}
    refs.update(item.get("target_component_id") for item in links.get("constraints", []))
    return {ref for ref in refs if ref}


def _transform(c):
    tf = exchange_transform(c)
    result = {}
    for key, default in (("position",[0,0,0]), ("rotation_deg",[0,0,0]), ("scale",[1,1,1])):
        values = tf.get(key,default)
        if len(values) != 3 or not all(type(v) in (int,float) and math.isfinite(v) for v in values):
            raise ValueError("Invalid placement")
        result[key] = values
    return result


def _quantity(c, metric):
    u = c.get("universal") or {}
    saved = u.get("quantities") or {}
    count = saved.get("count",1)
    if type(count) is not int or count <= 0:
        raise ValueError("Invalid component count")
    measured = {k:metric[k]*count for k in ("volume_m3", "surface_area_m2")}
    density = (u.get("material") or {}).get("density_kg_m3")
    if type(density) in (float,int) and math.isfinite(density) and density > 0:
        measured["mass_kg"] = measured["volume_m3"] * density
    delta = {k:v-saved[k] for k,v in measured.items() if type(saved.get(k)) in (float,int)}
    return {"count":count, "included":saved.get("included",True), "measured":measured, "saved":saved,
            "difference":delta, "mismatches":[k for k in delta if not math.isclose(saved[k], measured[k],rel_tol=1e-5,abs_tol=1e-10)]}


def _display(metric, unit):
    f = FACTORS[unit]
    result = {"unit":unit, "centroid":[v*f for v in metric["world_centroid_m"]],
              "surfaceArea":metric["surface_area_m2"]*f**2, "volume":metric["volume_m3"]*f**3}
    if metric["section"]:
        result["section"] = {k.split("_")[0]:v*f**(2 if k=="area_m2" else 4) for k,v in metric["section"].items()}
    return result


def inspect_document(document, args, previous=None):
    index = _index(document)
    ids = args.component_ids or list(index)[args.offset:args.offset+PAGE]
    if not ids or len(set(ids)) != len(ids) or any(i not in index for i in ids) or (args.component_ids and args.offset):
        raise ValueError("Choose a valid page or distinct saved component IDs")
    selected = set(ids)
    linked = {k for k,c in index.items() if _references(c) & selected}
    linked.update(ref for k in ids for ref in _references(index[k]))
    parts = {key:deepcopy(index[key]) for key in index if key in linked or key in selected}
    sync_host_geometry(list(parts.values()))
    items, rows = [], {}
    for key in ids:
        c = parts[key]
        u = c.get("universal") or {}
        bim, material = u.get("bim") or {}, u.get("material") or c.get("material") or {}
        missing = []
        for name, value in (("catalog_id",(u.get("identity") or {}).get("catalog_id")),
                            ("material",material.get("name") or material.get("grade")),
                            ("ifc_entity",bim.get("ifc_entity")),
                            ("classification",bim.get("uniformat_code") or bim.get("uniclass_code")),
                            ("dimension_source",(u.get("geometry") or {}).get("dimension_source") or (u.get("engineering") or {}).get("source_type"))):
            if not value:
                missing.append(name)
        refs = _references(c)
        row = rows[key] = {"id":key,"name":c.get("name") or key,"category":c.get("category"),
            "visible":c.get("visible",True),"identity":u.get("identity"),"material":material,
            "engineering":u.get("engineering"),"bim":bim,"connections":u.get("connections"),
            "dependencies":sorted(refs),"missingReferences":sorted(refs-index.keys()),"missingBim":missing,
            "dependentIds":[k for k in parts if key in _references(parts[k])][:50]}
        try:
            recipe = recipe_for(c)
            row["dimensions"] = recipe["dimensions"]
            row["transform"] = _transform(c)
            items.append(dict(id=key,recipe=recipe,transform=row["transform"]))
        except (ValueError, KeyError, TypeError, AttributeError, IndexError):
            row["error"] = "UNSUPPORTED_GEOMETRY"
    result = {"contacts":[], "metrics":{}}
    if items:
        result = json.loads(run_catalog_worker("inspect", {"items":items,"tolerance_mm":args.tolerance_mm}))
    exchange = []
    totals = Counter()
    for key, metric in result["metrics"].items():
        row, c = rows[key], parts[key]
        if "error" in metric:
            row["error"] = metric["error"]
            continue
        row["cad"] = metric
        row["display"] = _display(metric,args.display_unit)
        row["quantity"] = q = _quantity(c,metric)
        if q["included"]:
            totals.update(q["measured"])
        if "mass_kg" not in q["measured"]:
            row["missingBim"].append("density_kg_m3")
        entity = _ifc_entity_for_component(_classify_tier(c),c.get("category",""),c)
        exchange.append({"id":key,"cad":metric,"universal":c.get("universal"),"entity":entity})
    if exchange:
        try:
            definitions = json.loads(run_catalog_worker("inspect_ifc", {"items":exchange}))
            for item,definition in zip(exchange,definitions,strict=True):
                row = rows[item["id"]]
                row["ifc4"] = definition
                if definition["entity"] == "IfcBuildingElementProxy":
                    row["missingBim"].append("specific_ifc_class")
        except (ValueError, WorkerFailure):
            for item in exchange:
                rows[item["id"]]["missingBim"].append("ifc4_schema_check")
    contacts = result["contacts"]
    connected = {k for pair in contacts if pair["kind"] in ("contact","intersection") for k in pair["ids"]}
    unknown = {k for pair in contacts if pair["kind"]=="unresolved" for k in pair["ids"]}
    for row in rows.values():
        row["stepPreflight"] = bool(row.get("cad") and row["visible"])
        row["ifcPreflight"] = bool(row["stepPreflight"] and row.get("ifc4") and not row["missingReferences"] and not row["missingBim"])
    return {"kind":"cad_inspection", "total":len(index), "inspected":len(ids),
            "nextOffset":args.offset+len(ids) if not args.component_ids and args.offset+len(ids)<len(index) else None,
            "fullDocument":len(index)==len(ids), "toleranceMm":args.tolerance_mm, "items":list(rows.values()),
            "contacts":contacts, "isolatedInSelection":sorted(set(ids)-connected-unknown) if len(ids)>1 and all("cad" in row for row in rows.values()) else [],
            "changes":_changes(index,previous),"quantityTotals":dict(totals),
            "notice":"Pairs and quantities cover inspected components only. Intersections may be intentional. "
                     "Mass uses declared density. Preflight is not file validation or engineering approval."}


def inspect_revision(db, revision, args):
    if revision.id != args.revision_id or revision.project_id != args.project_id:
        raise ValueError("Saved revision changed")
    previous = db.query(ModelRevision).filter(
        ModelRevision.project_id==revision.project_id, ModelRevision.design_scenario_id==revision.design_scenario_id,
        ModelRevision.revision_number<revision.revision_number).order_by(ModelRevision.revision_number.desc()).first()
    return inspect_document(revision.document_json, args, previous)
