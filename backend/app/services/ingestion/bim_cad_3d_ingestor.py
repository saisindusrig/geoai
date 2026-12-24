"""Semantic 3D BIM & B-Rep CAD ingestor (.ifc via ifcopenshell, .step/.stp via bounded OCP subprocess)."""

from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from .store import ConfidenceLevelLiteral, IngestedAttachmentSummary

_BACKEND_DIR = Path(__file__).resolve().parents[3]

_IFC_DISCIPLINE_TYPES: dict[str, tuple[str, ...]] = {
    "structural": (
        "IfcColumn",
        "IfcBeam",
        "IfcMember",
        "IfcPlate",
        "IfcFooting",
        "IfcSlab",
        "IfcWall",
        "IfcPile",
        "IfcRoof",
        "IfcMechanicalFastener",
        "IfcBuildingElementProxy",
    ),
    "architecture": (
        "IfcSpace",
        "IfcDoor",
        "IfcWindow",
        "IfcCurtainWall",
        "IfcStair",
        "IfcRamp",
        "IfcCovering",
    ),
    "mepf": (
        "IfcDuctSegment",
        "IfcPipeSegment",
        "IfcCableCarrierSegment",
        "IfcFlowTerminal",
        "IfcDistributionFlowElement",
        "IfcFlowController",
    ),
    "civil": (
        "IfcAlignment",
        "IfcBridge",
        "IfcRoad",
        "IfcRailway",
        "IfcGeotechnicalStratum",
        "IfcBorehole",
    ),
}

_STRUCTURAL_IFC_TYPES = tuple(
    ifc_type
    for types in _IFC_DISCIPLINE_TYPES.values()
    for ifc_type in types
)


def _safe_float(val: Any) -> float | None:
    if val is None:
        return None
    try:
        num = float(val)
        return round(num, 6) if math.isfinite(num) else None
    except (TypeError, ValueError):
        return None


def _extract_ifc_length_unit(model: Any) -> str:
    try:
        for ua in model.by_type("IfcUnitAssignment"):
            for unit in getattr(ua, "Units", ()) or ():
                if getattr(unit, "UnitType", None) == "LENGTHUNIT":
                    if unit.is_a("IfcSIUnit"):
                        prefix = getattr(unit, "Prefix", None) or ""
                        name = getattr(unit, "Name", None) or "METRE"
                        return f"{prefix}{name}".strip()
                    if unit.is_a("IfcConversionBasedUnit"):
                        return str(getattr(unit, "Name", None) or "CONVERSION_UNIT")
    except Exception:
        pass
    return "UNKNOWN"


_IFC_WORKER_CODE = """
import json, math, sys
from pathlib import Path
import ifcopenshell
try:
    from ifcopenshell.util import placement as ifc_placement
except Exception:
    ifc_placement = None
try:
    from ifcopenshell.util import element as ifc_element
except Exception:
    ifc_element = None

_IFC_DISCIPLINE_TYPES = json.loads(sys.argv[3])
_STRUCTURAL_IFC_TYPES = tuple(t for types in _IFC_DISCIPLINE_TYPES.values() for t in types)

def _safe_float(val):
    if val is None:
        return None
    try:
        num = float(val)
        return round(num, 6) if math.isfinite(num) else None
    except (TypeError, ValueError):
        return None

def _extract_ifc_length_unit(model):
    try:
        for ua in model.by_type("IfcUnitAssignment"):
            for unit in getattr(ua, "Units", ()) or ():
                if getattr(unit, "UnitType", None) == "LENGTHUNIT":
                    if unit.is_a("IfcSIUnit"):
                        prefix = getattr(unit, "Prefix", None) or ""
                        name = getattr(unit, "Name", None) or "METRE"
                        return f"{prefix}{name}".strip()
                    if unit.is_a("IfcConversionBasedUnit"):
                        return str(getattr(unit, "Name", None) or "CONVERSION_UNIT")
    except Exception:
        pass
    return "UNKNOWN"

def _axis2_to_4x4(ap):
    loc = [0.0, 0.0, 0.0]
    if getattr(ap, "Location", None) and getattr(ap.Location, "Coordinates", None):
        coords = ap.Location.Coordinates
        loc = [float(coords[i]) if i < len(coords) else 0.0 for i in range(3)]
    z = [0.0, 0.0, 1.0]
    if getattr(ap, "Axis", None) and getattr(ap.Axis, "DirectionRatios", None):
        dr = ap.Axis.DirectionRatios
        z = [float(dr[i]) if i < len(dr) else 0.0 for i in range(3)]
    zn = math.sqrt(sum(c * c for c in z)) or 1.0
    z = [c / zn for c in z]
    x = [1.0, 0.0, 0.0]
    if getattr(ap, "RefDirection", None) and getattr(ap.RefDirection, "DirectionRatios", None):
        dr = ap.RefDirection.DirectionRatios
        x = [float(dr[i]) if i < len(dr) else 0.0 for i in range(3)]
    dot_xz = sum(a * b for a, b in zip(x, z))
    x = [x[i] - dot_xz * z[i] for i in range(3)]
    xn = math.sqrt(sum(c * c for c in x))
    if xn <= 1e-12:
        x = [0.0, 1.0, 0.0] if abs(z[0]) > 0.9 else [1.0, 0.0, 0.0]
        dot_xz = sum(a * b for a, b in zip(x, z))
        x = [x[i] - dot_xz * z[i] for i in range(3)]
        xn = math.sqrt(sum(c * c for c in x)) or 1.0
    x = [c / xn for c in x]
    y = [
        z[1] * x[2] - z[2] * x[1],
        z[2] * x[0] - z[0] * x[2],
        z[0] * x[1] - z[1] * x[0],
    ]
    return [
        [x[0], y[0], z[0], loc[0]],
        [x[1], y[1], z[1], loc[1]],
        [x[2], y[2], z[2], loc[2]],
        [0.0, 0.0, 0.0, 1.0],
    ]

def _mat4_mul(a, b):
    out = [[0.0] * 4 for _ in range(4)]
    for i in range(4):
        for j in range(4):
            out[i][j] = sum(a[i][k] * b[k][j] for k in range(4))
    return out

def _placement_matrix(obj_placement):
    if obj_placement is None:
        return None
    try:
        if ifc_placement is not None:
            mat = ifc_placement.get_local_placement(obj_placement)
            rows = [[round(float(v), 6) for v in row] for row in mat.tolist()]
            if all(math.isfinite(v) for row in rows for v in row):
                return rows
    except Exception:
        pass
    try:
        chain = []
        cur = obj_placement
        seen = set()
        while cur is not None and id(cur) not in seen and len(chain) < 32:
            seen.add(id(cur))
            rel = getattr(cur, "RelativePlacement", None)
            if rel is not None and rel.is_a("IfcAxis2Placement3D"):
                chain.append(_axis2_to_4x4(rel))
            cur = getattr(cur, "PlacementRelTo", None)
        acc = [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]
        for m in reversed(chain):
            acc = _mat4_mul(acc, m)
        rows = [[round(float(v), 6) for v in row] for row in acc]
        if all(math.isfinite(v) for row in rows for v in row):
            return rows
    except Exception:
        return None
    return None

def _element_material_name(el):
    try:
        if ifc_element is not None:
            mat = ifc_element.get_material(el)
            if mat is not None:
                name = getattr(mat, "Name", None) or getattr(mat, "LayerSetName", None)
                if name:
                    return str(name)
    except Exception:
        pass
    try:
        for rel in getattr(el, "HasAssociations", ()) or ():
            if rel.is_a("IfcRelAssociatesMaterial"):
                rm = getattr(rel, "RelatingMaterial", None)
                if rm is not None:
                    name = getattr(rm, "Name", None) or getattr(rm, "LayerSetName", None)
                    if name:
                        return str(name)
    except Exception:
        pass
    return None

ifc_path = Path(sys.argv[1])
out_path = Path(sys.argv[2])
try:
    model = ifcopenshell.open(str(ifc_path))
    schema = str(getattr(model, "schema", "UNKNOWN") or "UNKNOWN")
    length_unit = _extract_ifc_length_unit(model)

    storeys = []
    for st in model.by_type("IfcBuildingStorey")[:100]:
        storeys.append({
            "global_id": str(getattr(st, "GlobalId", "") or ""),
            "name": str(getattr(st, "Name", "") or ""),
            "elevation": _safe_float(getattr(st, "Elevation", None)),
        })

    element_counts = {}
    discipline_counts = {k: 0 for k in _IFC_DISCIPLINE_TYPES}
    sample_elements = []
    total_structural = 0
    type_to_disc = {ifc_type: disc for disc, types in _IFC_DISCIPLINE_TYPES.items() for ifc_type in types}

    for ifc_type in _STRUCTURAL_IFC_TYPES:
        try:
            items = model.by_type(ifc_type)
        except Exception:
            items = []
        if items:
            element_counts[ifc_type] = len(items)
            disc = type_to_disc.get(ifc_type, "structural")
            discipline_counts[disc] = discipline_counts.get(disc, 0) + len(items)
            total_structural += len(items)
            for el in items:
                if len(sample_elements) >= 60:
                    break
                mat4 = _placement_matrix(getattr(el, "ObjectPlacement", None))
                entry = {
                    "ifc_type": el.is_a(),
                    "global_id": str(getattr(el, "GlobalId", "") or ""),
                    "name": str(getattr(el, "Name", "") or ""),
                    "tag": str(getattr(el, "Tag", "") or "") or None,
                    "object_type": str(getattr(el, "ObjectType", "") or "") or None,
                    "predefined_type": str(getattr(el, "PredefinedType", "") or "") or None,
                }
                mat_name = _element_material_name(el)
                if mat_name:
                    entry["material"] = mat_name
                if mat4 is not None:
                    entry["world_origin"] = [mat4[0][3], mat4[1][3], mat4[2][3]]
                    entry["transform_4x4"] = mat4
                sample_elements.append(entry)

    materials = []
    seen_mats = set()
    for mat in model.by_type("IfcMaterial")[:100]:
        mname = str(getattr(mat, "Name", "") or "").strip()
        mcat = str(getattr(mat, "Category", "") or "").strip() or None
        key = f"{mname}|{mcat}"
        if mname and key not in seen_mats:
            seen_mats.add(key)
            materials.append({"name": mname, "category": mcat})

    profiles = []
    for prof in model.by_type("IfcProfileDef")[:100]:
        p_entry = {
            "profile_type": prof.is_a(),
            "name": str(getattr(prof, "ProfileName", "") or "") or None,
        }
        for dim_attr in ("OverallWidth", "OverallDepth", "WebThickness", "FlangeThickness", "XDim", "YDim", "Radius"):
            val = _safe_float(getattr(prof, dim_attr, None))
            if val is not None:
                p_entry[dim_attr] = val
        profiles.append(p_entry)

    voids_by_opening = {}
    for rel in model.by_type("IfcRelVoidsElement")[:500]:
        host = getattr(rel, "RelatingBuildingElement", None)
        opening = getattr(rel, "RelatedOpeningElement", None)
        if opening is not None:
            ogid = str(getattr(opening, "GlobalId", "") or "")
            if ogid:
                voids_by_opening[ogid] = {
                    "opening_global_id": ogid,
                    "opening_name": str(getattr(opening, "Name", "") or "") or None,
                    "host_global_id": str(getattr(host, "GlobalId", "") or "") if host is not None else None,
                    "host_ifc_type": host.is_a() if host is not None else None,
                    "host_name": str(getattr(host, "Name", "") or "") if host is not None else None,
                }

    fills_by_opening = {}
    for rel in model.by_type("IfcRelFillsElement")[:500]:
        opening = getattr(rel, "RelatingOpeningElement", None)
        filling = getattr(rel, "RelatedBuildingElement", None)
        if opening is not None and filling is not None:
            ogid = str(getattr(opening, "GlobalId", "") or "")
            if ogid:
                fills_by_opening[ogid] = {
                    "filling_global_id": str(getattr(filling, "GlobalId", "") or ""),
                    "filling_ifc_type": filling.is_a(),
                    "filling_name": str(getattr(filling, "Name", "") or "") or None,
                }

    hosted_openings = []
    for ogid, vinfo in list(voids_by_opening.items())[:200]:
        finfo = fills_by_opening.get(ogid, {})
        hosted_openings.append({**vinfo, **finfo})

    placements_sample = []
    for prod in model.by_type("IfcProduct")[:60]:
        mat4 = _placement_matrix(getattr(prod, "ObjectPlacement", None))
        if mat4 is not None:
            placements_sample.append({
                "global_id": str(getattr(prod, "GlobalId", "") or ""),
                "ifc_type": prod.is_a(),
                "name": str(getattr(prod, "Name", "") or "") or None,
                "world_origin": [mat4[0][3], mat4[1][3], mat4[2][3]],
                "transform_4x4": mat4,
            })

    result = {
        "ok": True,
        "schema": schema,
        "length_unit": length_unit,
        "storeys": storeys,
        "element_counts": element_counts,
        "discipline_counts": discipline_counts,
        "total_structural": total_structural,
        "sample_elements": sample_elements,
        "materials": materials,
        "profiles": profiles,
        "hosted_openings": hosted_openings,
        "opening_count": len(model.by_type("IfcOpeningElement")),
        "placements_sample": placements_sample,
        "placement_count": len(model.by_type("IfcLocalPlacement")),
        "product_count": len(model.by_type("IfcProduct")),
    }
    out_path.write_text(json.dumps(result, allow_nan=False), encoding="utf-8")
except Exception as exc:
    out_path.write_text(json.dumps({"ok": False, "error": str(exc)[:300]}), encoding="utf-8")
"""


def _run_bounded_worker(
    worker_code: str,
    *,
    input_filename: str,
    input_bytes: bytes,
    prefix: str,
    extra_args: tuple[str, ...] = (),
) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix=prefix) as tmpdir:
        root = Path(tmpdir)
        in_path = root / input_filename
        out_path = root / "result.json"
        in_path.write_bytes(input_bytes)

        allowed = {
            "PATH",
            "SYSTEMROOT",
            "WINDIR",
            "TEMP",
            "TMP",
            "PYTHONPATH",
            "PYTHONIOENCODING",
            "LANG",
            "LC_ALL",
            "USERPROFILE",
            "HOME",
        }
        env = {k: v for k, v in os.environ.items() if k.upper() in allowed}
        env.update(OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1", PYTHONNOUSERSITE="1")

        cmd = [
            sys.executable,
            "-c",
            worker_code,
            str(in_path),
            str(out_path),
            *extra_args,
        ]
        if os.name != "nt":
            cmd = [sys.executable, "-m", "app.experimental.cad_worker_bootstrap", "1024", "20", *cmd]

        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            cwd=str(_BACKEND_DIR),
            start_new_session=(os.name != "nt"),
        )
        close_job = None
        try:
            if os.name == "nt":
                from app.experimental.cad_worker import _windows_job

                close_job = _windows_job(proc, 1024, 20)
            proc.communicate(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
            return {"ok": False, "error": f"{prefix.strip('-')} inspection subprocess timed out (30s limit)."}
        finally:
            if close_job is not None:
                close_job()

        if not out_path.is_file():
            return {"ok": False, "error": f"Worker exited with code {proc.returncode} without output."}
        if out_path.stat().st_size > 16 * 1024 * 1024:
            return {"ok": False, "error": "Worker output exceeded 16 MB limit."}
        return json.loads(out_path.read_text(encoding="utf-8"))


def _run_ifc_subprocess(ifc_bytes: bytes) -> dict[str, Any]:
    return _run_bounded_worker(
        _IFC_WORKER_CODE,
        input_filename="model.ifc",
        input_bytes=ifc_bytes,
        prefix="struvo-ifc-",
        extra_args=(json.dumps(_IFC_DISCIPLINE_TYPES),),
    )


def ingest_ifc(
    raw_bytes: bytes,
    *,
    attachment_id: str,
    filename: str,
    sha256: str,
) -> IngestedAttachmentSummary:
    """Parse an IFC4 / IFC4X3 / IFC2X3 model deterministically inside a bounded subprocess sandbox."""
    data = _run_ifc_subprocess(raw_bytes)
    if not data.get("ok"):
        reason = str(data.get("error") or "IFC file could not be parsed via IfcOpenShell.")
        return IngestedAttachmentSummary(
            attachment_id=attachment_id,
            filename=filename,
            sha256=sha256,
            byte_size=len(raw_bytes),
            detected_format="ifc",
            quarantined=True,
            quarantine_reason=f"IFC file could not be parsed via IfcOpenShell: {reason[:180]}",
            preflight_quality={"ifc_valid": False},
            extracted_facts={},
            confidence_summary={"ifc_model": "MISSING_ASSUMED"},
            provenance_tag="IFC_PARSED",
            readiness_cap="PRELIMINARY",
            requires_clarification=True,
            clarification_reasons=["Uploaded IFC file is corrupt or unsupported; please re-export as IFC4 or IFC4X3."],
        )

    schema = str(data.get("schema") or "UNKNOWN")
    length_unit = str(data.get("length_unit") or "UNKNOWN")
    storeys = list(data.get("storeys") or [])
    element_counts = dict(data.get("element_counts") or {})
    discipline_counts = dict(data.get("discipline_counts") or {})
    total_structural = int(data.get("total_structural") or 0)
    sample_elements = list(data.get("sample_elements") or [])
    materials = list(data.get("materials") or [])
    profiles = list(data.get("profiles") or [])
    hosted_openings = list(data.get("hosted_openings") or [])
    opening_count = int(data.get("opening_count") or 0)
    placements_sample = list(data.get("placements_sample") or [])
    placements_count = int(data.get("placement_count") or 0)
    all_products_count = int(data.get("product_count") or 0)

    if total_structural == 0 and all_products_count == 0 and not storeys:
        return IngestedAttachmentSummary(
            attachment_id=attachment_id,
            filename=filename,
            sha256=sha256,
            byte_size=len(raw_bytes),
            detected_format="ifc",
            quarantined=True,
            quarantine_reason="IFC file contains no storeys or product elements.",
            preflight_quality={"ifc_valid": True, "schema": schema, "product_count": 0},
            extracted_facts={"schema": schema, "length_unit": length_unit},
            confidence_summary={"structural_elements": "MISSING_ASSUMED"},
            provenance_tag="IFC_PARSED",
            readiness_cap="PRELIMINARY",
            requires_clarification=True,
            clarification_reasons=["The IFC file has no building storeys or structural products; check export filters and re-upload."],
        )

    confidence_summary: dict[str, ConfidenceLevelLiteral] = {
        "schema_and_units": "MEASURED_HIGH_CONF" if length_unit != "UNKNOWN" else "ESTIMATED_LOW_CONF",
        "storeys": "MEASURED_HIGH_CONF" if storeys else "MISSING_ASSUMED",
        "structural_elements": "MEASURED_HIGH_CONF" if total_structural > 0 else "ESTIMATED_LOW_CONF",
        "materials": "MEASURED_HIGH_CONF" if materials else "MISSING_ASSUMED",
        "profiles": "MEASURED_HIGH_CONF" if profiles else "MISSING_ASSUMED",
        "placements": "MEASURED_HIGH_CONF" if placements_sample else "MISSING_ASSUMED",
    }
    if hosted_openings or opening_count > 0:
        confidence_summary["hosted_openings"] = "MEASURED_HIGH_CONF"
    readiness_cap = None if (total_structural > 0 and materials and profiles) else "PRELIMINARY"

    return IngestedAttachmentSummary(
        attachment_id=attachment_id,
        filename=filename,
        sha256=sha256,
        byte_size=len(raw_bytes),
        detected_format="ifc",
        quarantined=False,
        quarantine_reason=None,
        preflight_quality={
            "ifc_valid": True,
            "schema": schema,
            "length_unit": length_unit,
            "product_count": all_products_count,
            "placement_count": placements_count,
            "hosted_opening_count": len(hosted_openings),
        },
        extracted_facts={
            "schema": schema,
            "length_unit": length_unit,
            "storeys": storeys,
            "element_counts": element_counts,
            "discipline_counts": discipline_counts,
            "total_structural_elements": total_structural,
            "sample_elements": sample_elements,
            "materials": materials,
            "profiles": profiles,
            "hosted_openings": hosted_openings,
            "opening_count": opening_count,
            "placements_sample": placements_sample,
            "placement_count": placements_count,
        },
        confidence_summary=confidence_summary,
        provenance_tag="IFC_PARSED",
        readiness_cap=readiness_cap,
        requires_clarification=False,
        clarification_reasons=[],
    )


_STEP_WORKER_CODE = """
import json, math, sys
from pathlib import Path
from OCP.Bnd import Bnd_Box
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_Reader
from OCP.TopAbs import TopAbs_FACE, TopAbs_SHELL, TopAbs_SOLID
from OCP.TopExp import TopExp_Explorer

step_path = Path(sys.argv[1])
out_path = Path(sys.argv[2])
try:
    reader = STEPControl_Reader()
    status = reader.ReadFile(str(step_path))
    if status != IFSelect_RetDone:
        out_path.write_text(json.dumps({"ok": False, "error": f"STEPControl_Reader returned status {int(status)}"}), encoding="utf-8")
        sys.exit(0)
    nb_roots = int(reader.TransferRoots())
    shape = reader.OneShape()
    if shape.IsNull():
        out_path.write_text(json.dumps({"ok": False, "error": "STEP transfer produced a null shape"}), encoding="utf-8")
        sys.exit(0)
    def count_subshapes(kind):
        exp = TopExp_Explorer(shape, kind)
        n = 0
        while exp.More():
            n += 1
            exp.Next()
        return n
    solids = count_subshapes(TopAbs_SOLID)
    shells = count_subshapes(TopAbs_SHELL)
    faces = count_subshapes(TopAbs_FACE)
    bbox = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape, bbox, False, False)
    if bbox.IsVoid():
        bounds_mm = None
        extents_mm = None
    else:
        lo = bbox.CornerMin()
        hi = bbox.CornerMax()
        bounds_mm = [round(float(lo.X()), 4), round(float(lo.Y()), 4), round(float(lo.Z()), 4), round(float(hi.X()), 4), round(float(hi.Y()), 4), round(float(hi.Z()), 4)]
        extents_mm = [round(float(hi.X() - lo.X()), 4), round(float(hi.Y() - lo.Y()), 4), round(float(hi.Z() - lo.Z()), 4)]
    vol_props = GProp_GProps()
    surf_props = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, vol_props, 1e-6)
    BRepGProp.SurfaceProperties_s(shape, surf_props, 1e-5)
    volume_raw = float(vol_props.Mass())
    area_raw = float(surf_props.Mass())
    result = {
        "ok": True,
        "nb_roots": nb_roots,
        "solid_count": solids,
        "shell_count": shells,
        "face_count": faces,
        "bounds_mm": bounds_mm,
        "extents_mm": extents_mm,
        "volume_raw": round(volume_raw, 6) if math.isfinite(volume_raw) else None,
        "surface_area_raw": round(area_raw, 6) if math.isfinite(area_raw) else None,
    }
    out_path.write_text(json.dumps(result, allow_nan=False), encoding="utf-8")
except Exception as exc:
    out_path.write_text(json.dumps({"ok": False, "error": str(exc)[:300]}), encoding="utf-8")
"""


def _run_step_subprocess(step_bytes: bytes) -> dict[str, Any]:
    return _run_bounded_worker(
        _STEP_WORKER_CODE,
        input_filename="model.stp",
        input_bytes=step_bytes,
        prefix="struvo-step-",
    )


def ingest_step(
    raw_bytes: bytes,
    *,
    attachment_id: str,
    filename: str,
    sha256: str,
) -> IngestedAttachmentSummary:
    """Parse a STEP AP203/AP214/AP242 file via OCP STEPControl_Reader in a bounded subprocess."""
    data = _run_step_subprocess(raw_bytes)
    if not data.get("ok"):
        reason = str(data.get("error") or "STEP file could not be read by OpenCASCADE.")
        return IngestedAttachmentSummary(
            attachment_id=attachment_id,
            filename=filename,
            sha256=sha256,
            byte_size=len(raw_bytes),
            detected_format="step",
            quarantined=True,
            quarantine_reason=reason,
            preflight_quality={"step_valid": False},
            extracted_facts={},
            confidence_summary={"brep_solids": "MISSING_ASSUMED"},
            provenance_tag="CAD_PARSED",
            readiness_cap="PRELIMINARY",
            requires_clarification=True,
            clarification_reasons=[f"STEP CAD file failed B-Rep validation: {reason}"],
        )

    solid_count = int(data.get("solid_count") or 0)
    shell_count = int(data.get("shell_count") or 0)
    face_count = int(data.get("face_count") or 0)
    if solid_count == 0 and shell_count == 0 and face_count == 0:
        return IngestedAttachmentSummary(
            attachment_id=attachment_id,
            filename=filename,
            sha256=sha256,
            byte_size=len(raw_bytes),
            detected_format="step",
            quarantined=True,
            quarantine_reason="STEP file contains zero B-Rep solids, shells, or faces.",
            preflight_quality={"step_valid": True, "solid_count": 0, "shell_count": 0, "face_count": 0},
            extracted_facts={},
            confidence_summary={"brep_solids": "MISSING_ASSUMED"},
            provenance_tag="CAD_PARSED",
            readiness_cap="PRELIMINARY",
            requires_clarification=True,
            clarification_reasons=["The STEP file contains no B-Rep geometry; check export settings (AP214/AP242)."],
        )

    return IngestedAttachmentSummary(
        attachment_id=attachment_id,
        filename=filename,
        sha256=sha256,
        byte_size=len(raw_bytes),
        detected_format="step",
        quarantined=False,
        quarantine_reason=None,
        preflight_quality={
            "step_valid": True,
            "nb_roots": int(data.get("nb_roots") or 0),
            "solid_count": solid_count,
            "shell_count": shell_count,
            "face_count": face_count,
        },
        extracted_facts={
            "solid_count": solid_count,
            "shell_count": shell_count,
            "face_count": face_count,
            "bounds_mm": data.get("bounds_mm"),
            "extents_mm": data.get("extents_mm"),
            "volume_raw": data.get("volume_raw"),
            "surface_area_raw": data.get("surface_area_raw"),
            "note": "STEP B-Rep geometry parsed deterministically; structural material grades and loads require confirmation.",
        },
        confidence_summary={
            "brep_solids": "MEASURED_HIGH_CONF" if solid_count > 0 else "ESTIMATED_LOW_CONF",
            "bounds": "MEASURED_HIGH_CONF" if data.get("bounds_mm") else "MISSING_ASSUMED",
            "structural_semantics": "MISSING_ASSUMED",
        },
        provenance_tag="CAD_PARSED",
        readiness_cap="PRELIMINARY",
        requires_clarification=False,
        clarification_reasons=[],
    )
