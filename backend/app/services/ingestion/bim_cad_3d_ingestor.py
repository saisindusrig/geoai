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

import ifcopenshell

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


def ingest_ifc(
    raw_bytes: bytes,
    *,
    attachment_id: str,
    filename: str,
    sha256: str,
) -> IngestedAttachmentSummary:
    """Parse an IFC4 / IFC4X3 / IFC2X3 model deterministically via ifcopenshell."""
    try:
        with tempfile.TemporaryDirectory(prefix="struvo-ifc-") as tmpdir:
            ifc_path = Path(tmpdir) / "model.ifc"
            ifc_path.write_bytes(raw_bytes)
            model = ifcopenshell.open(str(ifc_path))

            schema = str(getattr(model, "schema", "UNKNOWN") or "UNKNOWN")
            length_unit = _extract_ifc_length_unit(model)

            storeys: list[dict[str, Any]] = []
            for st in model.by_type("IfcBuildingStorey")[:100]:
                storeys.append(
                    {
                        "global_id": str(getattr(st, "GlobalId", "") or ""),
                        "name": str(getattr(st, "Name", "") or ""),
                        "elevation": _safe_float(getattr(st, "Elevation", None)),
                    }
                )

            element_counts: dict[str, int] = {}
            discipline_counts: dict[str, int] = {k: 0 for k in _IFC_DISCIPLINE_TYPES}
            sample_elements: list[dict[str, Any]] = []
            total_structural = 0
            type_to_disc = {
                ifc_type: disc
                for disc, types in _IFC_DISCIPLINE_TYPES.items()
                for ifc_type in types
            }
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
                        if len(sample_elements) >= 40:
                            break
                        sample_elements.append(
                            {
                                "ifc_type": el.is_a(),
                                "global_id": str(getattr(el, "GlobalId", "") or ""),
                                "name": str(getattr(el, "Name", "") or ""),
                                "tag": str(getattr(el, "Tag", "") or "") or None,
                                "object_type": str(getattr(el, "ObjectType", "") or "") or None,
                                "predefined_type": str(getattr(el, "PredefinedType", "") or "") or None,
                            }
                        )

            materials: list[dict[str, Any]] = []
            seen_mats: set[str] = set()
            for mat in model.by_type("IfcMaterial")[:100]:
                mname = str(getattr(mat, "Name", "") or "").strip()
                mcat = str(getattr(mat, "Category", "") or "").strip() or None
                key = f"{mname}|{mcat}"
                if mname and key not in seen_mats:
                    seen_mats.add(key)
                    materials.append({"name": mname, "category": mcat})

            profiles: list[dict[str, Any]] = []
            for prof in model.by_type("IfcProfileDef")[:100]:
                p_entry: dict[str, Any] = {
                    "profile_type": prof.is_a(),
                    "name": str(getattr(prof, "ProfileName", "") or "") or None,
                }
                for dim_attr in ("OverallWidth", "OverallDepth", "WebThickness", "FlangeThickness", "XDim", "YDim", "Radius"):
                    val = _safe_float(getattr(prof, dim_attr, None))
                    if val is not None:
                        p_entry[dim_attr] = val
                profiles.append(p_entry)

            placements_count = len(model.by_type("IfcLocalPlacement"))
            all_products_count = len(model.by_type("IfcProduct"))
    except Exception as exc:
        return IngestedAttachmentSummary(
            attachment_id=attachment_id,
            filename=filename,
            sha256=sha256,
            byte_size=len(raw_bytes),
            detected_format="ifc",
            quarantined=True,
            quarantine_reason=f"IFC file could not be parsed via IfcOpenShell: {str(exc)[:180]}",
            preflight_quality={"ifc_valid": False},
            extracted_facts={},
            confidence_summary={"ifc_model": "MISSING_ASSUMED"},
            provenance_tag="IFC_PARSED",
            readiness_cap="PRELIMINARY",
            requires_clarification=True,
            clarification_reasons=["Uploaded IFC file is corrupt or unsupported; please re-export as IFC4 or IFC4X3."],
        )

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
    }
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
    with tempfile.TemporaryDirectory(prefix="struvo-step-") as tmpdir:
        root = Path(tmpdir)
        step_path = root / "model.stp"
        out_path = root / "result.json"
        step_path.write_bytes(step_bytes)

        allowed = {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PYTHONPATH", "PYTHONIOENCODING", "LANG", "LC_ALL", "USERPROFILE", "HOME"}
        env = {k: v for k, v in os.environ.items() if k.upper() in allowed}
        env.update(OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1", PYTHONNOUSERSITE="1")

        cmd = [
            sys.executable,
            "-c",
            _STEP_WORKER_CODE,
            str(step_path),
            str(out_path),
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
            return {"ok": False, "error": "STEP inspection subprocess timed out (30s limit)."}
        finally:
            if close_job is not None:
                close_job()

        if not out_path.is_file():
            return {"ok": False, "error": f"STEP worker exited with code {proc.returncode} without output."}
        return json.loads(out_path.read_text(encoding="utf-8"))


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
