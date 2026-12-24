"""Raw 3D mesh ingestor (.glb, .gltf, .obj, .stl) via trimesh.

Mandatory safety rule: raw triangle meshes NEVER infer steel grades, IS 808
sections, bolt capacities, rebar, or structural compliance. They are strictly
tagged `GEOMETRY_REFERENCE_ONLY` with `readiness_cap="PRELIMINARY"`.
"""

from __future__ import annotations

import io
import json
import math
from typing import Any

import numpy as np
import trimesh

from .store import IngestedAttachmentSummary


def _check_gltf_external_uris(raw_bytes: bytes) -> str | None:
    try:
        doc = json.loads(raw_bytes.decode("utf-8"))
    except Exception as exc:
        return f"Invalid glTF JSON: {str(exc)[:140]}"
    if not isinstance(doc, dict):
        return "glTF root must be a JSON object."
    for group_key in ("buffers", "images"):
        items = doc.get(group_key)
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            uri = item.get("uri")
            if isinstance(uri, str) and uri.strip() and not uri.strip().startswith("data:"):
                return (
                    f"External glTF URI '{uri[:80]}' is not permitted; export a self-contained .glb "
                    "or embedded data-URI .gltf."
                )
    return None


def _implied_scale_hint(max_extent: float) -> str:
    if max_extent > 500.0:
        return "likely_millimetres_unverified"
    if max_extent >= 0.1:
        return "likely_metres_unverified"
    return "sub_meter_or_tiny_unverified"


def ingest_mesh_3d(
    raw_bytes: bytes,
    *,
    attachment_id: str,
    filename: str,
    sha256: str,
    detected_format: str,
) -> IngestedAttachmentSummary:
    """Inspect bounds, implied scale, watertightness, and triangle count for a raw 3D mesh."""
    if detected_format == "gltf":
        uri_err = _check_gltf_external_uris(raw_bytes)
        if uri_err is not None:
            return IngestedAttachmentSummary(
                attachment_id=attachment_id,
                filename=filename,
                sha256=sha256,
                byte_size=len(raw_bytes),
                detected_format="gltf",
                quarantined=True,
                quarantine_reason=uri_err,
                preflight_quality={"mesh_valid": False},
                extracted_facts={
                    "reference_only_notice": (
                        "Raw 3D mesh inspected as GEOMETRY_REFERENCE_ONLY. Structural sections, steel grades, "
                        "bolts, rebar, and code compliance are NOT inferred from triangles."
                    )
                },
                confidence_summary={
                    "mesh_bounds": "MISSING_ASSUMED",
                    "structural_sections": "MISSING_ASSUMED",
                    "material_grades": "MISSING_ASSUMED",
                },
                provenance_tag="GEOMETRY_REFERENCE_ONLY",
                readiness_cap="PRELIMINARY",
                requires_clarification=True,
                clarification_reasons=[uri_err],
            )

    try:
        loaded = trimesh.load(io.BytesIO(raw_bytes), file_type=detected_format, force="scene")
        if isinstance(loaded, trimesh.Scene):
            meshes = [g for g in loaded.geometry.values() if isinstance(g, trimesh.Trimesh)]
        elif isinstance(loaded, trimesh.Trimesh):
            meshes = [loaded]
        else:
            meshes = []
    except Exception as exc:
        return IngestedAttachmentSummary(
            attachment_id=attachment_id,
            filename=filename,
            sha256=sha256,
            byte_size=len(raw_bytes),
            detected_format=detected_format,  # type: ignore[arg-type]
            quarantined=True,
            quarantine_reason=f"3D mesh could not be parsed safely: {str(exc)[:180]}",
            preflight_quality={"mesh_valid": False},
            extracted_facts={
                "reference_only_notice": (
                    "Raw 3D mesh inspected as GEOMETRY_REFERENCE_ONLY. Structural sections, steel grades, "
                    "bolts, rebar, and code compliance are NOT inferred from triangles."
                )
            },
            confidence_summary={
                "mesh_bounds": "MISSING_ASSUMED",
                "structural_sections": "MISSING_ASSUMED",
                "material_grades": "MISSING_ASSUMED",
            },
            provenance_tag="GEOMETRY_REFERENCE_ONLY",
            readiness_cap="PRELIMINARY",
            requires_clarification=True,
            clarification_reasons=["Uploaded 3D mesh appears corrupt or unreadable; re-export as binary .glb, .obj, or .stl."],
        )

    triangle_count = sum(int(len(m.faces)) for m in meshes)
    vertex_count = sum(int(len(m.vertices)) for m in meshes)
    if not meshes or triangle_count == 0 or vertex_count == 0:
        return IngestedAttachmentSummary(
            attachment_id=attachment_id,
            filename=filename,
            sha256=sha256,
            byte_size=len(raw_bytes),
            detected_format=detected_format,  # type: ignore[arg-type]
            quarantined=True,
            quarantine_reason="3D mesh contains zero triangles or vertices.",
            preflight_quality={"mesh_valid": True, "mesh_count": len(meshes), "triangle_count": 0, "vertex_count": 0},
            extracted_facts={
                "reference_only_notice": (
                    "Raw 3D mesh inspected as GEOMETRY_REFERENCE_ONLY. Structural sections, steel grades, "
                    "bolts, rebar, and code compliance are NOT inferred from triangles."
                )
            },
            confidence_summary={
                "mesh_bounds": "MISSING_ASSUMED",
                "structural_sections": "MISSING_ASSUMED",
                "material_grades": "MISSING_ASSUMED",
            },
            provenance_tag="GEOMETRY_REFERENCE_ONLY",
            readiness_cap="PRELIMINARY",
            requires_clarification=True,
            clarification_reasons=["The uploaded 3D mesh contains no triangles; verify export settings and re-upload."],
        )

    all_mins = []
    all_maxs = []
    for m in meshes:
        if m.bounds is not None and np.all(np.isfinite(m.bounds)):
            all_mins.append(m.bounds[0])
            all_maxs.append(m.bounds[1])

    if not all_mins:
        return IngestedAttachmentSummary(
            attachment_id=attachment_id,
            filename=filename,
            sha256=sha256,
            byte_size=len(raw_bytes),
            detected_format=detected_format,  # type: ignore[arg-type]
            quarantined=True,
            quarantine_reason="3D mesh contains non-finite vertex coordinates.",
            preflight_quality={"mesh_valid": False, "triangle_count": triangle_count, "vertex_count": vertex_count},
            extracted_facts={},
            confidence_summary={"mesh_bounds": "MISSING_ASSUMED"},
            provenance_tag="GEOMETRY_REFERENCE_ONLY",
            readiness_cap="PRELIMINARY",
            requires_clarification=True,
            clarification_reasons=["The 3D mesh contains invalid NaN/Infinite coordinates."],
        )

    bmin = np.min(np.vstack(all_mins), axis=0)
    bmax = np.max(np.vstack(all_maxs), axis=0)
    extents = bmax - bmin
    max_extent = float(np.max(extents))
    if not math.isfinite(max_extent) or max_extent <= 1e-9:
        return IngestedAttachmentSummary(
            attachment_id=attachment_id,
            filename=filename,
            sha256=sha256,
            byte_size=len(raw_bytes),
            detected_format=detected_format,  # type: ignore[arg-type]
            quarantined=True,
            quarantine_reason="3D mesh has zero or non-finite bounding extent.",
            preflight_quality={
                "mesh_valid": False,
                "mesh_count": len(meshes),
                "triangle_count": triangle_count,
                "vertex_count": vertex_count,
            },
            extracted_facts={
                "reference_only_notice": (
                    "Raw 3D mesh inspected as GEOMETRY_REFERENCE_ONLY. Structural sections, steel grades, "
                    "bolts, rebar, and code compliance are NOT inferred from triangles."
                )
            },
            confidence_summary={
                "mesh_bounds": "MISSING_ASSUMED",
                "scale_units": "MISSING_ASSUMED",
                "structural_sections": "MISSING_ASSUMED",
                "material_grades": "MISSING_ASSUMED",
            },
            provenance_tag="GEOMETRY_REFERENCE_ONLY",
            readiness_cap="PRELIMINARY",
            requires_clarification=True,
            clarification_reasons=["The 3D mesh has zero spatial extent; verify export scale and re-upload."],
        )

    watertight = all(bool(m.is_watertight) for m in meshes)
    bounds_dict = {
        "min_xyz": [round(float(v), 4) for v in bmin],
        "max_xyz": [round(float(v), 4) for v in bmax],
        "extents_xyz": [round(float(v), 4) for v in extents],
    }

    total_area_raw = sum(float(m.area) for m in meshes if math.isfinite(float(m.area)))
    total_vol_raw = (
        sum(abs(float(m.volume)) for m in meshes if math.isfinite(float(m.volume)))
        if watertight
        else None
    )
    scale_hint = _implied_scale_hint(max_extent)
    scale_outlier = max_extent > 1_000_000.0 or max_extent < 0.05

    clarification_reasons: list[str] = []
    if not watertight:
        clarification_reasons.append(
            "Uploaded raw 3D mesh is not watertight; confirm whether it is a visual massing envelope only."
        )
    if scale_outlier:
        clarification_reasons.append(
            f"Raw 3D mesh maximum extent ({max_extent:.4g} raw units) is outside typical metre bounds; confirm whether units are mm, cm, m, or ft."
        )

    return IngestedAttachmentSummary(
        attachment_id=attachment_id,
        filename=filename,
        sha256=sha256,
        byte_size=len(raw_bytes),
        detected_format=detected_format,  # type: ignore[arg-type]
        quarantined=False,
        quarantine_reason=None,
        preflight_quality={
            "mesh_valid": True,
            "mesh_count": len(meshes),
            "triangle_count": triangle_count,
            "vertex_count": vertex_count,
            "watertight": watertight,
            "is_watertight": watertight,
            "scale_outlier": scale_outlier,
        },
        extracted_facts={
            "mesh_count": len(meshes),
            "triangle_count": triangle_count,
            "vertex_count": vertex_count,
            "watertight": watertight,
            "is_watertight": watertight,
            "bounds_raw": bounds_dict,
            "surface_area_raw": round(total_area_raw, 4) if math.isfinite(total_area_raw) else None,
            "volume_raw": round(total_vol_raw, 4) if (total_vol_raw is not None and math.isfinite(total_vol_raw)) else None,
            "implied_scale_hint": scale_hint,
            "scale_unit_status": "UNVERIFIED",
            "reference_only_notice": (
                "Raw 3D mesh inspected as GEOMETRY_REFERENCE_ONLY. Structural sections, steel grades, "
                "bolts, rebar, and code compliance are NOT inferred from triangles."
            ),
        },
        confidence_summary={
            "mesh_bounds": "ESTIMATED_LOW_CONF",
            "scale_units": "MISSING_ASSUMED",
            "structural_sections": "MISSING_ASSUMED",
            "material_grades": "MISSING_ASSUMED",
            "code_compliance": "MISSING_ASSUMED",
        },
        provenance_tag="GEOMETRY_REFERENCE_ONLY",
        readiness_cap="PRELIMINARY",
        requires_clarification=bool(clarification_reasons),
        clarification_reasons=clarification_reasons,
    )
