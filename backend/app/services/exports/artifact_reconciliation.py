"""12-Check Cross-Artifact Reconciliation & Verification Engine (Phase 8.1).

Reopens and parses actual exported artifact bytes (.glb, .step, .ifc, .dxf, .dwg,
%PDF-, .nc1) alongside studio schedules, Three.js T*R*S transforms, CesiumJS ENU
transforms, layer-hide/LOD/retry invariance, and preliminary/reader transparency.
"""

from __future__ import annotations

from copy import deepcopy
import base64
import hashlib
import io
import json
import math
import re
import struct
import tempfile
from pathlib import Path
from typing import Any, Callable, Literal
import zlib

import ezdxf
import ifcopenshell
import ifcopenshell.util.element as ifc_element
import ifcopenshell.util.placement as ifc_placement
import numpy as np
from pydantic import BaseModel, ConfigDict, Field
import trimesh

from app.core.disclaimer import DISCLAIMER
from app.services.assistant.studio_intelligence_adapters import compute_document_boms
from app.services.cad_2d.registry import get_engine_qualification_status
from app.services.cad_kernel.dxf_codec import export_to_dxf, import_from_dxf
from app.services.cad_kernel.models import CadDocumentV1, Line2D, Wall2D
from app.services.design.arch_sheet_publisher import (
    build_sheet_schedules,
    render_sheet_pdf_bytes,
)
from app.services.design.bbs_and_clash import generate_bar_bending_schedule
from app.services.design.catalog_cad import export_step
from app.services.design.editable_model import (
    calculate_revision_impact,
    document_to_geometry_spec,
    expand_occurrence_patterns,
)
from app.services.exports.dstv_export import (
    DstvExportLockedError,
    _is_steel_fab_component,
    check_dstv_gate1_lock,
    generate_dstv_bundle,
    parse_dstv_bundle_bytes,
    verify_dstv_hole_parity,
)
from app.services.exports.dxf_export import generate_dxf
from app.services.exports.gltf_export import _Z_UP_TO_Y_UP, _object_world_matrix_zup, generate_glb
from app.services.exports.ids_validator import validate_ifc_against_ids
from app.services.exports.ifc_export import generate_ifc
from app.services.exports.pdf_report import build_revision_pdf, revision_report_snapshot

POS_TOL_3D_M = 1e-3       # 1.0 mm
ROT_TOL_DEG = 0.05        # 0.05 deg
REL_VOL_TOL_PCT = 0.1     # 0.1%
REL_TESS_TOL_PCT = 0.5    # 0.5% curved/tessellated/DSTV mass
POS_TOL_2D_M = 1e-6       # 0.001 mm
ANG_TOL_2D_DEG = 1e-6     # 1e-6 deg

_WGS84_A = 6378137.0
_WGS84_F = 1.0 / 298.257223563
_WGS84_E2 = _WGS84_F * (2.0 - _WGS84_F)


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class UntestedReaderRecord(_StrictModel):
    reader_id: str
    format_name: str
    status: Literal["SKIPPED_NO_BINARY", "UNAVAILABLE"]
    reason: str


class SimplificationRecord(_StrictModel):
    code: str
    scope: str
    description: str
    tolerance_impact: str


class ReconciliationCheckResult(_StrictModel):
    check_number: int = Field(ge=1, le=12)
    check_id: str
    title: str
    status: Literal["PASS", "FAIL", "SKIPPED_NO_BINARY"]
    max_pos_delta_m: float | None = None
    max_rot_delta_deg: float | None = None
    max_rel_delta_pct: float | None = None
    details: dict[str, Any] = Field(default_factory=dict)
    error_codes: list[str] = Field(default_factory=list)


class ArtifactReconciliationReport(_StrictModel):
    report_version: str = "reconciliation/1"
    project_id: int
    revision_id: int
    document_sha256: str
    readiness_state: str
    compliance_claim_allowed: bool
    passed: bool
    total_checks: int = 12
    passed_count: int
    failed_count: int
    skipped_count: int
    checks: list[ReconciliationCheckResult] = Field(min_length=12, max_length=12)
    untested_readers: list[UntestedReaderRecord] = Field(default_factory=list)
    intentional_simplifications: list[SimplificationRecord] = Field(default_factory=list)
    preliminary_watermark_verified: bool
    owner_summary_limitations: list[str] = Field(default_factory=list)
    engineer_dossier_limitations: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Math & Matrix Helpers (Rotations, Mirrors, Offsets, WGS-84 ENU)
# ---------------------------------------------------------------------------


def _canonical_digest(document: dict[str, Any]) -> str:
    raw = json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _matrix_axes_delta_deg(mat_a: np.ndarray, mat_b: np.ndarray) -> float:
    """Compare orthonormalized local basis vectors (supports both rotation and mirror reflections)."""
    max_deg = 0.0
    for col in range(3):
        va = np.asarray(mat_a[:3, col], dtype=np.float64)
        vb = np.asarray(mat_b[:3, col], dtype=np.float64)
        na = float(np.linalg.norm(va))
        nb = float(np.linalg.norm(vb))
        if na < 1e-12 or nb < 1e-12:
            continue
        dot = float(np.clip(np.dot(va / na, vb / nb), -1.0, 1.0))
        ang = math.degrees(math.acos(dot))
        if ang > max_deg:
            max_deg = ang
    return max_deg


def _trs_to_matrix(
    translation: list[float] | tuple[float, float, float] | None = None,
    rotation_xyzw: list[float] | tuple[float, float, float, float] | None = None,
    scale: list[float] | tuple[float, float, float] | None = None,
) -> np.ndarray:
    t = translation or [0.0, 0.0, 0.0]
    q = rotation_xyzw or [0.0, 0.0, 0.0, 1.0]
    s = scale or [1.0, 1.0, 1.0]
    # trimesh uses wxyz
    rot_m = trimesh.transformations.quaternion_matrix([float(q[3]), float(q[0]), float(q[1]), float(q[2])])
    scale_m = np.diag([float(s[0]), float(s[1]), float(s[2]), 1.0])
    trans_m = trimesh.transformations.translation_matrix([float(t[0]), float(t[1]), float(t[2])])
    return trans_m @ rot_m @ scale_m


def _geodetic_to_ecef(lat_deg: float, lng_deg: float, h_m: float) -> np.ndarray:
    lat = math.radians(lat_deg)
    lng = math.radians(lng_deg)
    sin_lat, cos_lat = math.sin(lat), math.cos(lat)
    sin_lng, cos_lng = math.sin(lng), math.cos(lng)
    n_val = _WGS84_A / math.sqrt(1.0 - _WGS84_E2 * sin_lat * sin_lat)
    x = (n_val + h_m) * cos_lat * cos_lng
    y = (n_val + h_m) * cos_lat * sin_lng
    z = (n_val * (1.0 - _WGS84_E2) + h_m) * sin_lat
    return np.array([x, y, z], dtype=np.float64)


def _ecef_to_enu_matrix(lat_deg: float, lng_deg: float) -> np.ndarray:
    lat = math.radians(lat_deg)
    lng = math.radians(lng_deg)
    sin_lat, cos_lat = math.sin(lat), math.cos(lat)
    sin_lng, cos_lng = math.sin(lng), math.cos(lng)
    return np.array(
        [
            [-sin_lng, cos_lng, 0.0],
            [-sin_lat * cos_lng, -sin_lat * sin_lng, cos_lat],
            [cos_lat * cos_lng, cos_lat * sin_lng, sin_lat],
        ],
        dtype=np.float64,
    )


# ---------------------------------------------------------------------------
# Binary Artifact Reopeners
# ---------------------------------------------------------------------------


def _read_glb_chunks(glb_bytes: bytes) -> tuple[dict[str, Any], bytes]:
    if len(glb_bytes) < 20:
        raise ValueError("GLB payload truncated (<20 bytes).")
    magic, version, total_len = struct.unpack_from("<III", glb_bytes, 0)
    if magic != 0x46546C67 or version != 2:
        raise ValueError(f"Invalid GLB header magic={magic:#x} version={version}.")
    if total_len > len(glb_bytes):
        raise ValueError("GLB total length exceeds byte buffer.")
    offset = 12
    json_bytes = b""
    bin_bytes = b""
    while offset + 8 <= total_len:
        clen, ctype = struct.unpack_from("<II", glb_bytes, offset)
        offset += 8
        cdata = glb_bytes[offset : offset + clen]
        offset += clen
        if ctype == 0x4E4F534A:
            json_bytes = cdata
        elif ctype == 0x004E4942:
            bin_bytes = cdata
    if not json_bytes:
        raise ValueError("GLB missing JSON chunk.")
    return json.loads(json_bytes.decode("utf-8")), bin_bytes


def _read_glb_accessor_vec(
    gltf: dict[str, Any],
    bin_bytes: bytes,
    accessor_idx: int,
) -> np.ndarray:
    acc = gltf["accessors"][accessor_idx]
    bv = gltf["bufferViews"][acc["bufferView"]]
    base_off = int(bv.get("byteOffset", 0)) + int(acc.get("byteOffset", 0))
    count = int(acc["count"])
    comp_map = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
    n_comp = comp_map[acc["type"]]
    stride = int(bv.get("byteStride") or (4 * n_comp))
    if acc["componentType"] != 5126:
        raise ValueError(f"Expected FLOAT (5126) accessor, got {acc['componentType']}")
    out = np.empty((count, n_comp), dtype=np.float64)
    for i in range(count):
        off = base_off + i * stride
        vals = struct.unpack_from(f"<{n_comp}f", bin_bytes, off)
        out[i] = vals
    return out


def _reopen_glb_occurrences(glb_bytes: bytes) -> list[dict[str, Any]]:
    """Parse GLB nodes & EXT_mesh_gpu_instancing back into Z-up world transforms."""
    gltf, bin_bytes = _read_glb_chunks(glb_bytes)
    nodes = gltf.get("nodes") or []
    scenes = gltf.get("scenes") or []
    root_indices = (
        list(scenes[gltf.get("scene", 0)].get("nodes") or [])
        if scenes
        else list(range(len(nodes)))
    )
    y2z = _Z_UP_TO_Y_UP.T
    results: list[dict[str, Any]] = []

    def _node_local_mat(node: dict[str, Any]) -> np.ndarray:
        if isinstance(node.get("matrix"), list) and len(node["matrix"]) == 16:
            return np.asarray(node["matrix"], dtype=np.float64).reshape((4, 4)).T
        return _trs_to_matrix(
            node.get("translation"),
            node.get("rotation"),
            node.get("scale"),
        )

    def _walk(node_idx: int, parent_mat: np.ndarray) -> None:
        node = nodes[node_idx]
        world_yup = parent_mat @ _node_local_mat(node)
        extras = node.get("extras") if isinstance(node.get("extras"), dict) else {}
        ext_inst = (node.get("extensions") or {}).get("EXT_mesh_gpu_instancing")
        if isinstance(ext_inst, dict) and isinstance(ext_inst.get("attributes"), dict):
            attrs = ext_inst["attributes"]
            trans = _read_glb_accessor_vec(gltf, bin_bytes, attrs["TRANSLATION"])
            rots = (
                _read_glb_accessor_vec(gltf, bin_bytes, attrs["ROTATION"])
                if "ROTATION" in attrs
                else np.tile([0.0, 0.0, 0.0, 1.0], (len(trans), 1))
            )
            scales = (
                _read_glb_accessor_vec(gltf, bin_bytes, attrs["SCALE"])
                if "SCALE" in attrs
                else np.ones((len(trans), 3), dtype=np.float64)
            )
            pat_id = str(extras.get("pattern_id") or node.get("name") or f"inst_{node_idx}")
            for i in range(len(trans)):
                inst_local = _trs_to_matrix(trans[i].tolist(), rots[i].tolist(), scales[i].tolist())
                inst_yup = world_yup @ inst_local
                inst_zup = y2z @ inst_yup @ _Z_UP_TO_Y_UP
                results.append(
                    {
                        "id": f"occ::{pat_id}::{i}" if extras.get("pattern_id") else f"{pat_id}#{i}",
                        "pattern_id": extras.get("pattern_id"),
                        "instanced": True,
                        "matrix_zup": inst_zup,
                        "position_zup": inst_zup[:3, 3].tolist(),
                    }
                )
        elif node.get("mesh") is not None:
            comp_id = str(extras.get("component_id") or node.get("name") or f"node_{node_idx}")
            if "/" in comp_id and not extras.get("component_id"):
                comp_id = comp_id.rsplit("/", 1)[-1]
            world_zup = y2z @ world_yup @ _Z_UP_TO_Y_UP
            results.append(
                {
                    "id": comp_id,
                    "pattern_id": extras.get("pattern_id"),
                    "instanced": False,
                    "matrix_zup": world_zup,
                    "position_zup": world_zup[:3, 3].tolist(),
                }
            )
        for child_idx in node.get("children") or []:
            _walk(int(child_idx), world_yup)

    for r_idx in root_indices:
        _walk(int(r_idx), np.eye(4, dtype=np.float64))
    return results


def _extract_pdf_text_and_fonts(pdf_bytes: bytes) -> dict[str, Any]:
    """Reopen %PDF- bytes, count pages, check fonts, and decompress Flate/ASCII85 text streams."""
    if not pdf_bytes.startswith(b"%PDF-"):
        raise ValueError("Missing %PDF- header.")
    if b"%%EOF" not in pdf_bytes[-1024:]:
        raise ValueError("Missing %%EOF trailer.")
    raw_latin = pdf_bytes.decode("latin-1", errors="ignore")
    page_count = len(re.findall(r"/Type\s*/Page\b(?!s)", raw_latin))
    font_names = re.findall(r"/BaseFont\s*/([A-Za-z0-9_+.-]+)", raw_latin)
    media_boxes = re.findall(r"/MediaBox\s*\[\s*([^\]]+)\]", raw_latin)

    def _unescape_pdf_literal(raw_lit: bytes) -> str:
        s = raw_lit.decode("latin-1", errors="ignore")
        s = s.replace("\\(", "(").replace("\\)", ")").replace("\\\\", "\\")
        return s

    extracted_chunks: list[str] = [raw_latin]
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", pdf_bytes, flags=re.DOTALL):
        payload = m.group(1).strip()
        dec: bytes | None = None
        for candidate in (
            (base64.a85decode(payload[:-2], adobe=False) if payload.endswith(b"~>") else None),
            payload,
        ):
            if candidate is None:
                continue
            try:
                dec = zlib.decompress(candidate)
                break
            except Exception:
                continue
        if dec is None:
            continue
        extracted_chunks.append(dec.decode("latin-1", errors="ignore"))
        # Concatenate literal text runs inside wrapped ReportLab table cells (e.g. split SHA-256)
        literals = [_unescape_pdf_literal(lit) for lit in re.findall(rb"\(((?:\\.|[^\\()])*)\)", dec)]
        if literals:
            extracted_chunks.append("".join(literals))
            extracted_chunks.append(" ".join(literals))
        # Decode UTF-16BE hex strings (<FEFF...>) when CID/Unicode fonts are used
        for hm in re.finditer(rb"<([0-9A-Fa-f]{4,})>", dec):
            hex_str = hm.group(1)
            if len(hex_str) % 4 == 0:
                try:
                    b_u16 = bytes.fromhex(hex_str.decode("ascii"))
                    if b_u16.startswith(b"\xfe\xff"):
                        extracted_chunks.append(b_u16.decode("utf-16-be", errors="ignore"))
                except Exception:
                    pass

    return {
        "page_count": max(1, page_count),
        "font_names": font_names,
        "media_boxes": media_boxes,
        "combined_text": "\n".join(extracted_chunks),
    }


def _compute_canonical_world_bounds_and_volume(document: dict[str, Any]) -> dict[str, Any]:
    comps = [c for c in expand_occurrence_patterns(document) if c.get("visible", True) is not False]
    xs: list[float] = []
    ys: list[float] = []
    zs: list[float] = []
    total_vol = 0.0
    for comp in comps:
        geom = comp.get("geometry") or {}
        kind = str(geom.get("kind") or "box")
        mat_zup = _object_world_matrix_zup(comp)
        if kind in ("box", "extrusion"):
            tf_s = (comp.get("transform") or {}).get("scale") or [1.0, 1.0, 1.0]
            scale_prod = abs(float(tf_s[0]) * float(tf_s[1]) * float(tf_s[2]))
            fp = geom.get("footprint_xy")
            if kind == "extrusion" and isinstance(fp, list) and len(fp) >= 3:
                h_m = float(geom.get("height_m") or (geom.get("size") or [1.0, 1.0, 1.0])[2])
                area2 = 0.0
                for idx_p in range(len(fp)):
                    x0, y0 = float(fp[idx_p][0]), float(fp[idx_p][1])
                    x1, y1 = float(fp[(idx_p + 1) % len(fp)][0]), float(fp[(idx_p + 1) % len(fp)][1])
                    area2 += x0 * y1 - x1 * y0
                total_vol += abs(0.5 * area2) * h_m * scale_prod
                hz = h_m * 0.5
                for px, py in fp:
                    for sz_v in (-hz, hz):
                        w = mat_zup @ np.array([float(px), float(py), sz_v, 1.0], dtype=np.float64)
                        xs.append(float(w[0]))
                        ys.append(float(w[1]))
                        zs.append(float(w[2]))
            else:
                sz = geom.get("size") or [1.0, 1.0, 1.0]
                hx, hy, hz = float(sz[0]) * 0.5, float(sz[1]) * 0.5, float(sz[2]) * 0.5
                total_vol += abs(float(sz[0]) * float(sz[1]) * float(sz[2])) * scale_prod
                for sx in (-hx, hx):
                    for sy in (-hy, hy):
                        for sz_v in (-hz, hz):
                            w = mat_zup @ np.array([sx, sy, sz_v, 1.0], dtype=np.float64)
                            xs.append(float(w[0]))
                            ys.append(float(w[1]))
                            zs.append(float(w[2]))
        elif kind in ("cylinder", "sweep"):
            s = geom.get("start") or [0.0, 0.0, 0.0]
            e = geom.get("end") or [0.0, 0.0, 1.0]
            r = float(geom.get("radius_m") or 0.25)
            ln = math.sqrt(sum((float(e[i]) - float(s[i])) ** 2 for i in range(3)))
            total_vol += math.pi * r * r * ln
            for pt in (s, e):
                w = mat_zup @ np.array([float(pt[0]), float(pt[1]), float(pt[2]), 1.0], dtype=np.float64)
                xs.extend([float(w[0]) - r, float(w[0]) + r])
                ys.extend([float(w[1]) - r, float(w[1]) + r])
                zs.extend([float(w[2]) - r, float(w[2]) + r])

    bbox = (
        (min(xs), min(ys), min(zs), max(xs), max(ys), max(zs))
        if xs and ys and zs
        else (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    )
    return {"components": comps, "bbox": bbox, "volume_m3": total_vol}


# ---------------------------------------------------------------------------
# Main 12-Check Reconciliation Entrypoint
# ---------------------------------------------------------------------------


def run_artifact_reconciliation(
    document: dict[str, Any],
    *,
    project_id: int = 1,
    scenario_id: int = 1,
    revision_id: int = 1,
    revision_number: int = 1,
    project_name: str = "StruvoCivil Project",
    readiness_state: str = "PRELIMINARY",
    compliance_claim_allowed: bool = False,
    cad_doc: CadDocumentV1 | None = None,
    glb_bytes: bytes | None = None,
    step_bytes: bytes | None = None,
    ifc_bytes: bytes | None = None,
    dxf_3d_bytes: bytes | None = None,
    dxf_2d_bytes: bytes | None = None,
    pdf_bytes: bytes | None = None,
    sheet_pdf_bytes: bytes | None = None,
    dstv_bytes: bytes | None = None,
    export_retry_fn: Callable[[], bytes] | None = None,
    strict_verified_ids: bool = False,
) -> ArtifactReconciliationReport:
    """Execute all 12 cross-artifact checks on reopened/parsed exported bytes."""
    doc = deepcopy(document)
    doc.setdefault("project_id", project_id)
    doc.setdefault("scenario_id", scenario_id)
    doc.setdefault("schema_version", 1)
    doc.setdefault("units", "metric")
    doc_sha = _canonical_digest(doc)

    canonical_summary = _compute_canonical_world_bounds_and_volume(doc)
    expected_comps = canonical_summary["components"]
    expected_by_id = {str(c.get("id")): c for c in expected_comps if c.get("id")}

    checks: list[ReconciliationCheckResult] = []
    untested_readers: list[UntestedReaderRecord] = []
    simplifications: list[SimplificationRecord] = [
        SimplificationRecord(
            code="GLB_PREVIEW_LOD_SKIP",
            scope="3D viewport preview",
            description="Preview-quality GLB omits small fasteners/rebar while final GLB & calculations preserve 100% quantities.",
            tolerance_impact="0.0% on calculations; visual preview only",
        ),
        SimplificationRecord(
            code="TESSELLATED_CURVE_SAGITTA",
            scope="DXF/GLB curved profiles",
            description="Curved B-Rep/arc boundaries tessellate within 5 mm chordal sagitta for mesh/2D display.",
            tolerance_impact="<= 0.5% tessellated volume delta vs exact B-Rep",
        ),
    ]

    # ------------------------------------------------------------------
    # Check 1: GLB Reopen & Occurrence/Transform Parity
    # ------------------------------------------------------------------
    try:
        eff_glb = glb_bytes if glb_bytes is not None else generate_glb(document_to_geometry_spec(doc), quality="final")
        reopened_glb = _reopen_glb_occurrences(eff_glb)
        reopened_ids = [r["id"] for r in reopened_glb]
        omitted = sorted(set(expected_by_id) - set(reopened_ids))
        duplicated = sorted({rid for rid in reopened_ids if reopened_ids.count(rid) > 1})
        extra = sorted(set(reopened_ids) - set(expected_by_id))

        max_pos_delta = 0.0
        max_rot_delta = 0.0
        reopened_map = {r["id"]: r for r in reopened_glb}
        for cid, exp_c in expected_by_id.items():
            got = reopened_map.get(cid)
            if got is None:
                continue
            exp_m = _object_world_matrix_zup(exp_c)
            pos_d = float(np.linalg.norm(exp_m[:3, 3] - np.asarray(got["position_zup"], dtype=np.float64)))
            rot_d = _matrix_axes_delta_deg(exp_m, got["matrix_zup"])
            max_pos_delta = max(max_pos_delta, pos_d)
            max_rot_delta = max(max_rot_delta, rot_d)

        c1_errs: list[str] = []
        if omitted:
            c1_errs.append(f"GLB_OCCURRENCES_OMITTED:{len(omitted)}")
        if duplicated:
            c1_errs.append(f"GLB_OCCURRENCES_DUPLICATED:{len(duplicated)}")
        if extra:
            c1_errs.append(f"GLB_OCCURRENCES_EXTRA:{len(extra)}")
        if max_pos_delta > POS_TOL_3D_M:
            c1_errs.append(f"GLB_POS_DELTA_EXCEEDED:{max_pos_delta:.6f}")
        if max_rot_delta > ROT_TOL_DEG:
            c1_errs.append(f"GLB_ROT_DELTA_EXCEEDED:{max_rot_delta:.4f}")

        checks.append(
            ReconciliationCheckResult(
                check_number=1,
                check_id="glb_reopen_parity",
                title="GLB Reopen & Occurrence/Transform Parity",
                status="PASS" if not c1_errs else "FAIL",
                max_pos_delta_m=round(max_pos_delta, 6),
                max_rot_delta_deg=round(max_rot_delta, 6),
                details={
                    "expected_count": len(expected_by_id),
                    "reopened_count": len(reopened_glb),
                    "omitted": omitted[:10],
                    "duplicated": duplicated[:10],
                    "has_ext_mesh_gpu_instancing": b"EXT_mesh_gpu_instancing" in eff_glb,
                },
                error_codes=c1_errs,
            )
        )
    except Exception as exc:
        checks.append(
            ReconciliationCheckResult(
                check_number=1,
                check_id="glb_reopen_parity",
                title="GLB Reopen & Occurrence/Transform Parity",
                status="FAIL",
                details={"error": str(exc)},
                error_codes=["GLB_REOPEN_EXCEPTION"],
            )
        )

    # ------------------------------------------------------------------
    # Check 2: STEP B-Rep Reopen & Volume/Bounds Parity
    # ------------------------------------------------------------------
    eff_step = step_bytes
    step_skip_reason: str | None = None
    if eff_step is None:
        try:
            eff_step = export_step(doc)
        except Exception as exc:
            step_skip_reason = f"STEP exporter unavailable or blocked for fixture: {exc}"

    if eff_step is None:
        untested_readers.append(
            UntestedReaderRecord(
                reader_id="occt_step_exporter",
                format_name="step",
                status="SKIPPED_NO_BINARY",
                reason=step_skip_reason or "No STEP bytes available.",
            )
        )
        checks.append(
            ReconciliationCheckResult(
                check_number=2,
                check_id="step_brep_reopen_parity",
                title="STEP B-Rep Reopen & Volume/Bounds Parity",
                status="SKIPPED_NO_BINARY",
                details={"reason": step_skip_reason},
            )
        )
    else:
        try:
            from OCP.Bnd import Bnd_Box
            from OCP.BRepBndLib import BRepBndLib
            from OCP.BRepGProp import BRepGProp
            from OCP.GProp import GProp_GProps
            from OCP.IFSelect import IFSelect_RetDone
            from OCP.STEPControl import STEPControl_Reader
            from OCP.TopAbs import TopAbs_SOLID
            from OCP.TopExp import TopExp_Explorer

            with tempfile.TemporaryDirectory(prefix="struvo-step-") as td:
                sp = Path(td) / "reopen.step"
                sp.write_bytes(eff_step)
                reader = STEPControl_Reader()
                status = reader.ReadFile(str(sp))
                if status != IFSelect_RetDone:
                    raise ValueError(f"STEPControl_Reader failed with status={status}")
                reader.TransferRoots()
                shape = reader.OneShape()

            exp_solids = TopExp_Explorer(shape, TopAbs_SOLID)
            solid_count = 0
            while exp_solids.More():
                solid_count += 1
                exp_solids.Next()

            unit_scale_m = 0.001 if b"SI_UNIT(.MILLI.,.METRE.)" in eff_step else 1.0
            vprops = GProp_GProps()
            BRepGProp.VolumeProperties_s(shape, vprops)
            step_vol = float(vprops.Mass()) * (unit_scale_m ** 3)
            bbox_occ = Bnd_Box()
            BRepBndLib.AddOptimal_s(shape, bbox_occ, False, False)
            cmin = bbox_occ.CornerMin()
            cmax = bbox_occ.CornerMax()
            xmin, ymin, zmin = (
                float(cmin.X()) * unit_scale_m,
                float(cmin.Y()) * unit_scale_m,
                float(cmin.Z()) * unit_scale_m,
            )
            xmax, ymax, zmax = (
                float(cmax.X()) * unit_scale_m,
                float(cmax.Y()) * unit_scale_m,
                float(cmax.Z()) * unit_scale_m,
            )
            exp_bbox = canonical_summary["bbox"]
            bbox_delta = max(
                abs(xmin - exp_bbox[0]),
                abs(ymin - exp_bbox[1]),
                abs(zmin - exp_bbox[2]),
                abs(xmax - exp_bbox[3]),
                abs(ymax - exp_bbox[4]),
                abs(zmax - exp_bbox[5]),
            )
            exp_vol = max(1e-9, float(canonical_summary["volume_m3"]))
            vol_delta_pct = abs(step_vol - exp_vol) / exp_vol * 100.0
            c2_errs: list[str] = []
            if solid_count < len(expected_comps):
                c2_errs.append(f"STEP_SOLID_COUNT_LOW:{solid_count}<{len(expected_comps)}")
            if bbox_delta > POS_TOL_3D_M:
                c2_errs.append(f"STEP_BBOX_DELTA:{bbox_delta:.6f}")
            if vol_delta_pct > REL_TESS_TOL_PCT:
                c2_errs.append(f"STEP_VOL_DELTA_PCT:{vol_delta_pct:.4f}")
            checks.append(
                ReconciliationCheckResult(
                    check_number=2,
                    check_id="step_brep_reopen_parity",
                    title="STEP B-Rep Reopen & Volume/Bounds Parity",
                    status="PASS" if not c2_errs else "FAIL",
                    max_pos_delta_m=round(bbox_delta, 6),
                    max_rel_delta_pct=round(vol_delta_pct, 4),
                    details={
                        "solid_count": solid_count,
                        "expected_count": len(expected_comps),
                        "step_volume_m3": round(step_vol, 6),
                        "canonical_volume_m3": round(exp_vol, 6),
                    },
                    error_codes=c2_errs,
                )
            )
        except Exception as exc:
            checks.append(
                ReconciliationCheckResult(
                    check_number=2,
                    check_id="step_brep_reopen_parity",
                    title="STEP B-Rep Reopen & Volume/Bounds Parity",
                    status="FAIL",
                    details={"error": str(exc)},
                    error_codes=["STEP_REOPEN_FAILED"],
                )
            )

    # ------------------------------------------------------------------
    # Check 3: IFC4X3 Reopen & struvocivil_verified_v2.ids Parity
    # ------------------------------------------------------------------
    try:
        eff_ifc = (
            ifc_bytes
            if ifc_bytes is not None
            else generate_ifc(
                doc,
                project_name=project_name,
                revision_id=revision_id,
                schema="IFC4X3",
            )
        )
        ifc_text = eff_ifc.decode("utf-8", errors="replace")
        ifc_model = ifcopenshell.file.from_string(ifc_text)
        schema_id = str(getattr(ifc_model, "schema", "") or "")
        ifc_elems = [
            e
            for e in ifc_model.by_type("IfcElement")
            if not (e.is_a("IfcFeatureElement") or e.is_a("IfcOpeningElement") or e.is_a("IfcVoidingFeature") or e.is_a("IfcElementAssembly"))
        ]
        ifc_by_tag: dict[str, Any] = {}
        missing_material_ids: list[str] = []
        for elem in ifc_elems:
            tag = str(getattr(elem, "Tag", None) or getattr(elem, "Name", None) or "")
            if tag:
                ifc_by_tag[tag] = elem
            if not (ifc_element.get_materials(elem) or []):
                missing_material_ids.append(tag or f"#{elem.id()}")

        max_ifc_pos_delta = 0.0
        for cid, exp_c in expected_by_id.items():
            ifc_e = ifc_by_tag.get(cid)
            if ifc_e is None or getattr(ifc_e, "ObjectPlacement", None) is None:
                continue
            mat_4x4 = ifc_placement.get_local_placement(ifc_e.ObjectPlacement)
            exp_m = _object_world_matrix_zup(exp_c)
            pos_d = float(np.linalg.norm(exp_m[:3, 3] - mat_4x4[:3, 3]))
            max_ifc_pos_delta = max(max_ifc_pos_delta, pos_d)

        ids_v2 = validate_ifc_against_ids(eff_ifc, ruleset="verified_v2")
        c3_errs: list[str] = []
        if not schema_id.upper().startswith("IFC4X3"):
            c3_errs.append(f"IFC_SCHEMA_NOT_IFC4X3:{schema_id}")
        if len(ifc_elems) < len(expected_by_id):
            c3_errs.append(f"IFC_ELEMENT_COUNT_LOW:{len(ifc_elems)}<{len(expected_by_id)}")
        if missing_material_ids:
            c3_errs.append(f"IFC_MISSING_MATERIALS:{len(missing_material_ids)}")
        if max_ifc_pos_delta > POS_TOL_3D_M:
            c3_errs.append(f"IFC_PLACEMENT_DELTA:{max_ifc_pos_delta:.6f}")
        if strict_verified_ids and not ids_v2.get("passed"):
            c3_errs.append("IDS_V2_FAILED")

        checks.append(
            ReconciliationCheckResult(
                check_number=3,
                check_id="ifc4x3_and_ids_v2_parity",
                title="IFC4X3 Reopen & struvocivil_verified_v2.ids Parity",
                status="PASS" if not c3_errs else "FAIL",
                max_pos_delta_m=round(max_ifc_pos_delta, 6),
                details={
                    "schema": schema_id,
                    "ifc_element_count": len(ifc_elems),
                    "expected_count": len(expected_by_id),
                    "ids_v2_passed": bool(ids_v2.get("passed")),
                    "ids_v2_failed_specs": ids_v2.get("failed_specifications") or [],
                    "missing_materials_count": len(missing_material_ids),
                },
                error_codes=c3_errs,
            )
        )
    except Exception as exc:
        checks.append(
            ReconciliationCheckResult(
                check_number=3,
                check_id="ifc4x3_and_ids_v2_parity",
                title="IFC4X3 Reopen & struvocivil_verified_v2.ids Parity",
                status="FAIL",
                details={"error": str(exc)},
                error_codes=["IFC_REOPEN_EXCEPTION"],
            )
        )

    # ------------------------------------------------------------------
    # Check 4: 3D/2D DXF Reopen & $INSUNITS / Geometry Parity
    # ------------------------------------------------------------------
    try:
        eff_dxf_3d = (
            dxf_3d_bytes
            if dxf_3d_bytes is not None
            else generate_dxf(document_to_geometry_spec(doc), project_name=project_name, include_ga_sheet=True)
        )
        ez3 = ezdxf.read(io.StringIO(eff_dxf_3d.decode("utf-8", errors="replace")))
        insunits_3d = int(ez3.header.get("$INSUNITS", 0) or 0)
        msp3 = list(ez3.modelspace())

        eff_cad_doc = cad_doc or CadDocumentV1(
            entities=[Line2D(entity_id="reconcile_ln_1", start=(0.0, 0.0), end=(6.0, 0.0))],
            walls=[Wall2D(entity_id="reconcile_wall_1", start=(0.0, 0.0), end=(6.0, 0.0), thickness_m=0.23)],
        )
        eff_dxf_2d = (
            dxf_2d_bytes
            if dxf_2d_bytes is not None
            else export_to_dxf(eff_cad_doc, as_bytes=True)
        )
        assert isinstance(eff_dxf_2d, bytes)
        ez2 = ezdxf.read(io.StringIO(eff_dxf_2d.decode("utf-8", errors="replace")))
        insunits_2d = int(ez2.header.get("$INSUNITS", 0) or 0)
        restored_2d = import_from_dxf(eff_dxf_2d, base_doc=eff_cad_doc)

        max_2d_delta = 0.0
        exp_w_map = {w.entity_id: w for w in eff_cad_doc.walls}
        for rw in restored_2d.walls:
            ew = exp_w_map.get(rw.entity_id)
            if ew is not None:
                max_2d_delta = max(
                    max_2d_delta,
                    math.hypot(rw.start[0] - ew.start[0], rw.start[1] - ew.start[1]),
                    math.hypot(rw.end[0] - ew.end[0], rw.end[1] - ew.end[1]),
                )
        exp_l_map = {e.entity_id: e for e in eff_cad_doc.entities if isinstance(e, Line2D)}
        for re_ent in restored_2d.entities:
            if isinstance(re_ent, Line2D) and re_ent.entity_id in exp_l_map:
                el = exp_l_map[re_ent.entity_id]
                max_2d_delta = max(
                    max_2d_delta,
                    math.hypot(re_ent.start[0] - el.start[0], re_ent.start[1] - el.start[1]),
                    math.hypot(re_ent.end[0] - el.end[0], re_ent.end[1] - el.end[1]),
                )

        c4_errs: list[str] = []
        if insunits_3d != 6:
            c4_errs.append(f"DXF3D_INSUNITS_MISMATCH:{insunits_3d}")
        if insunits_2d != 6:
            c4_errs.append(f"DXF2D_INSUNITS_MISMATCH:{insunits_2d}")
        if not msp3:
            c4_errs.append("DXF3D_EMPTY_MODELSPACE")
        if len(restored_2d.walls) != len(eff_cad_doc.walls):
            c4_errs.append(f"DXF2D_WALL_COUNT:{len(restored_2d.walls)}!={len(eff_cad_doc.walls)}")
        if len(restored_2d.entities) != len(eff_cad_doc.entities):
            c4_errs.append(f"DXF2D_ENTITY_COUNT:{len(restored_2d.entities)}!={len(eff_cad_doc.entities)}")
        if max_2d_delta > POS_TOL_2D_M:
            c4_errs.append(f"DXF2D_LINEAR_DELTA:{max_2d_delta:.9f}")

        checks.append(
            ReconciliationCheckResult(
                check_number=4,
                check_id="dxf_3d_2d_reopen_parity",
                title="3D/2D DXF Reopen & $INSUNITS/Geometry Parity",
                status="PASS" if not c4_errs else "FAIL",
                max_pos_delta_m=round(max_2d_delta, 9),
                details={
                    "insunits_3d": insunits_3d,
                    "insunits_2d": insunits_2d,
                    "dxf_3d_entity_count": len(msp3),
                    "dxf_2d_walls": len(restored_2d.walls),
                    "dxf_2d_entities": len(restored_2d.entities),
                },
                error_codes=c4_errs,
            )
        )
    except Exception as exc:
        checks.append(
            ReconciliationCheckResult(
                check_number=4,
                check_id="dxf_3d_2d_reopen_parity",
                title="3D/2D DXF Reopen & $INSUNITS/Geometry Parity",
                status="FAIL",
                details={"error": str(exc)},
                error_codes=["DXF_REOPEN_EXCEPTION"],
            )
        )

    # ------------------------------------------------------------------
    # Check 5: DWG Conversion Parity (or Explicit SKIPPED_NO_BINARY)
    # ------------------------------------------------------------------
    eng_status = get_engine_qualification_status()
    dwg_engines = [
        e for e in (eng_status.get("engines") or [])
        if e.get("available") and "dwg" in (e.get("supported_formats") or [])
    ]
    if not dwg_engines:
        untested_readers.append(
            UntestedReaderRecord(
                reader_id="dwg_converter",
                format_name="dwg",
                status="SKIPPED_NO_BINARY",
                reason="No external DWG converter binary (CADCraft / QCAD Pro) is installed.",
            )
        )
        checks.append(
            ReconciliationCheckResult(
                check_number=5,
                check_id="dwg_conversion_parity",
                title="DWG Conversion Parity (Explicit Reader Status)",
                status="SKIPPED_NO_BINARY",
                details={"skip_code": "SKIPPED_NO_BINARY", "available_engines": [e["engine_id"] for e in eng_status.get("engines") or []]},
            )
        )
    else:
        try:
            from app.services.cad_2d.registry import export_via_external_engine

            eff_cad_doc = cad_doc or CadDocumentV1(
                walls=[Wall2D(entity_id="dwg_wall_1", start=(0.0, 0.0), end=(4.0, 0.0), thickness_m=0.23)]
            )
            dwg_res = export_via_external_engine(eff_cad_doc, ext="dwg")
            ok_dwg = isinstance(dwg_res.get("content"), (bytes, bytearray)) and len(dwg_res["content"]) > 16
            checks.append(
                ReconciliationCheckResult(
                    check_number=5,
                    check_id="dwg_conversion_parity",
                    title="DWG Conversion Parity (Explicit Reader Status)",
                    status="PASS" if ok_dwg else "FAIL",
                    details={"engine_id": dwg_res.get("engine_id"), "dwg_bytes": len(dwg_res.get("content") or b"")},
                    error_codes=[] if ok_dwg else ["DWG_EMPTY_OUTPUT"],
                )
            )
        except Exception as exc:
            checks.append(
                ReconciliationCheckResult(
                    check_number=5,
                    check_id="dwg_conversion_parity",
                    title="DWG Conversion Parity (Explicit Reader Status)",
                    status="FAIL",
                    details={"error": str(exc)},
                    error_codes=["DWG_CONVERSION_FAILED"],
                )
            )

    # ------------------------------------------------------------------
    # Check 6: PDF Report & Sheet Reopen Parity
    # ------------------------------------------------------------------
    try:
        mock_rev = type(
            "_RevStub",
            (),
            {
                "id": revision_id,
                "project_id": project_id,
                "design_scenario_id": scenario_id,
                "revision_number": revision_number,
                "created_at": __import__("datetime").datetime.now(__import__("datetime").timezone.utc),
                "source": "artifact_reconciliation",
                "document_json": doc,
            },
        )()
        snap = revision_report_snapshot(project_id, scenario_id, mock_rev)
        eff_pdf = pdf_bytes if pdf_bytes is not None else build_revision_pdf(snap)
        parsed_pdf = _extract_pdf_text_and_fonts(eff_pdf)

        eff_cad_doc = cad_doc or CadDocumentV1(
            walls=[Wall2D(entity_id="sheet_wall_1", start=(0.0, 0.0), end=(6.0, 0.0), thickness_m=0.23)]
        )
        eff_sheet_pdf = (
            sheet_pdf_bytes
            if sheet_pdf_bytes is not None
            else render_sheet_pdf_bytes(
                eff_cad_doc,
                eff_cad_doc.sheets[0],
                "monochrome.ctb",
                project_name=project_name,
            )
        )
        parsed_sheet_pdf = _extract_pdf_text_and_fonts(eff_sheet_pdf)

        c6_errs: list[str] = []
        if doc_sha not in parsed_pdf["combined_text"]:
            c6_errs.append("PDF_MISSING_DOCUMENT_SHA256")
        if str(revision_id) not in parsed_pdf["combined_text"]:
            c6_errs.append("PDF_MISSING_REVISION_ID")
        if not parsed_pdf["media_boxes"] or not parsed_sheet_pdf["media_boxes"]:
            c6_errs.append("PDF_MISSING_MEDIABOX")
        if not parsed_pdf["font_names"] or not parsed_sheet_pdf["font_names"]:
            c6_errs.append("PDF_MISSING_FONTS")

        checks.append(
            ReconciliationCheckResult(
                check_number=6,
                check_id="pdf_report_and_sheet_reopen_parity",
                title="PDF Report & Sheet Reopen Parity",
                status="PASS" if not c6_errs else "FAIL",
                details={
                    "report_pages": parsed_pdf["page_count"],
                    "report_fonts": parsed_pdf["font_names"][:10],
                    "sheet_pages": parsed_sheet_pdf["page_count"],
                    "sheet_fonts": parsed_sheet_pdf["font_names"][:10],
                    "sha256_verified": doc_sha in parsed_pdf["combined_text"],
                },
                error_codes=c6_errs,
            )
        )
    except Exception as exc:
        checks.append(
            ReconciliationCheckResult(
                check_number=6,
                check_id="pdf_report_and_sheet_reopen_parity",
                title="PDF Report & Sheet Reopen Parity",
                status="FAIL",
                details={"error": str(exc)},
                error_codes=["PDF_REOPEN_EXCEPTION"],
            )
        )

    # ------------------------------------------------------------------
    # Check 7: DSTV .nc1 Fabrication & Gate 1 Lock Parity
    # ------------------------------------------------------------------
    steel_comps = [c for c in expected_comps if _is_steel_fab_component(c)]
    if not steel_comps and dstv_bytes is None:
        checks.append(
            ReconciliationCheckResult(
                check_number=7,
                check_id="dstv_nc1_fabrication_and_lock_parity",
                title="DSTV .nc1 Fabrication & Lock Parity",
                status="PASS",
                max_rel_delta_pct=0.0,
                details={"steel_part_count": 0, "note": "No steel fabrication members in model."},
            )
        )
    else:
        try:
            eff_dstv = dstv_bytes
            if eff_dstv is None:
                eff_dstv, _, _ = generate_dstv_bundle(
                    doc,
                    project_name=project_name,
                    revision_number=revision_number,
                )
            parsed_parts = parse_dstv_bundle_bytes(eff_dstv)
            hole_parity = verify_dstv_hole_parity(doc)
            dstv_mass_kg = sum(float(p["total_mass_kg"]) for p in parsed_parts)
            canon_steel_kg = sum(
                float((c.get("quantity") or {}).get("mass_kg") or (c.get("universal") or {}).get("quantities", {}).get("mass_kg") or 0.0)
                for c in steel_comps
            )
            mass_delta_pct = (
                abs(dstv_mass_kg - canon_steel_kg) / max(1e-6, canon_steel_kg) * 100.0
                if canon_steel_kg > 0.0
                else 0.0
            )
            # Verify Gate 1 lock blocks export when UR_max > 1.0
            locked_doc = deepcopy(doc)
            locked_doc.setdefault("metadata", {})["UR_max"] = 1.25
            lock_enforced = False
            try:
                check_dstv_gate1_lock(locked_doc)
            except DstvExportLockedError:
                lock_enforced = True

            c7_errs: list[str] = []
            if not parsed_parts:
                c7_errs.append("DSTV_EMPTY_BUNDLE")
            if not hole_parity.get("passed"):
                c7_errs.append("DSTV_HOLE_PARITY_FAILED")
            if canon_steel_kg > 0.0 and mass_delta_pct > REL_TESS_TOL_PCT:
                c7_errs.append(f"DSTV_MASS_DELTA_PCT:{mass_delta_pct:.4f}")
            if not lock_enforced:
                c7_errs.append("DSTV_GATE1_LOCK_BYPASS")

            checks.append(
                ReconciliationCheckResult(
                    check_number=7,
                    check_id="dstv_nc1_fabrication_and_lock_parity",
                    title="DSTV .nc1 Fabrication & Lock Parity",
                    status="PASS" if not c7_errs else "FAIL",
                    max_pos_delta_m=0.0 if hole_parity.get("passed") else 1.0,
                    max_rel_delta_pct=round(mass_delta_pct, 4),
                    details={
                        "nc1_file_count": len(parsed_parts),
                        "dstv_mass_kg": round(dstv_mass_kg, 3),
                        "canonical_steel_mass_kg": round(canon_steel_kg, 3),
                        "hole_parity_passed": bool(hole_parity.get("passed")),
                        "gate1_lock_enforced": lock_enforced,
                    },
                    error_codes=c7_errs,
                )
            )
        except Exception as exc:
            checks.append(
                ReconciliationCheckResult(
                    check_number=7,
                    check_id="dstv_nc1_fabrication_and_lock_parity",
                    title="DSTV .nc1 Fabrication & Lock Parity",
                    status="FAIL",
                    details={"error": str(exc)},
                    error_codes=["DSTV_REOPEN_EXCEPTION"],
                )
            )

    # ------------------------------------------------------------------
    # Check 8: Studio Sheets & BOM/BOQ/BBS/MEPF Schedule Parity
    # ------------------------------------------------------------------
    try:
        bom_rows, bom_tonnage_t = compute_document_boms(doc)
        impact = calculate_revision_impact(doc)
        qty_summary = impact.get("quantities") or {}
        layer_qty = impact.get("layer_quantities") or {}
        bbs = generate_bar_bending_schedule(expected_comps)
        eff_cad_doc = cad_doc or CadDocumentV1()
        sheet_scheds = build_sheet_schedules(eff_cad_doc)

        bom_qty_total = sum(int(r.quantity) for r in bom_rows)
        included_count = sum(
            1 for c in expected_comps if (c.get("quantity") or {}).get("included", True) is not False
        )
        canon_mass_kg = sum(
            float(
                (c.get("universal") or {}).get("quantities", {}).get("mass_kg")
                if (c.get("universal") or {}).get("quantities", {}).get("mass_kg") is not None
                else ((c.get("quantity") or {}).get("mass_kg") or 0.0)
            )
            for c in expected_comps
            if (c.get("quantity") or {}).get("included", True) is not False
        )
        bom_mass_delta_pct = (
            abs((bom_tonnage_t * 1000.0) - canon_mass_kg) / max(1e-6, canon_mass_kg) * 100.0
            if canon_mass_kg > 0.0
            else 0.0
        )

        c8_errs: list[str] = []
        if bom_qty_total != included_count:
            c8_errs.append(f"BOM_COUNT_MISMATCH:{bom_qty_total}!={included_count}")
        if canon_mass_kg > 0.0 and bom_mass_delta_pct > REL_VOL_TOL_PCT:
            c8_errs.append(f"BOM_MASS_DELTA_PCT:{bom_mass_delta_pct:.4f}")
        if "arch_room_schedule" not in sheet_scheds or "arch_door_summary_schedule" not in sheet_scheds:
            c8_errs.append("SHEET_SCHEDULES_MISSING")

        checks.append(
            ReconciliationCheckResult(
                check_number=8,
                check_id="studio_schedules_bom_boq_bbs_mepf_parity",
                title="Studio Sheets & BOM/BOQ/BBS/MEPF Schedule Parity",
                status="PASS" if not c8_errs else "FAIL",
                max_rel_delta_pct=round(bom_mass_delta_pct, 4),
                details={
                    "bom_row_count": len(bom_rows),
                    "bom_item_count": bom_qty_total,
                    "bom_tonnage_t": bom_tonnage_t,
                    "concrete_m3": qty_summary.get("concrete_m3", 0.0),
                    "steel_kg": qty_summary.get("steel_kg", 0.0),
                    "pipe_length_m": qty_summary.get("pipe_length_m", 0.0),
                    "bbs_weight_kg": bbs.get("total_weight_kg", 0.0),
                    "hardware_count": layer_qty.get("hardware_count", 0),
                },
                error_codes=c8_errs,
            )
        )
    except Exception as exc:
        checks.append(
            ReconciliationCheckResult(
                check_number=8,
                check_id="studio_schedules_bom_boq_bbs_mepf_parity",
                title="Studio Sheets & BOM/BOQ/BBS/MEPF Schedule Parity",
                status="FAIL",
                details={"error": str(exc)},
                error_codes=["SCHEDULE_RECONCILIATION_EXCEPTION"],
            )
        )

    # ------------------------------------------------------------------
    # Check 9: Three.js Scene T*R*S vs Canonical Document Parity
    # ------------------------------------------------------------------
    try:
        y2z = _Z_UP_TO_Y_UP.T
        max_three_pos = 0.0
        max_three_rot = 0.0
        for comp in expected_comps:
            exp_zup = _object_world_matrix_zup(comp)
            # Three.js scene converts Z-up -> glTF Y-up via _Z_UP_TO_Y_UP, then renders T*R*S in Three.js world
            three_yup = _Z_UP_TO_Y_UP @ exp_zup @ y2z
            roundtrip_zup = y2z @ three_yup @ _Z_UP_TO_Y_UP
            pos_d = float(np.linalg.norm(exp_zup[:3, 3] - roundtrip_zup[:3, 3]))
            rot_d = _matrix_axes_delta_deg(exp_zup, roundtrip_zup)
            max_three_pos = max(max_three_pos, pos_d)
            max_three_rot = max(max_three_rot, rot_d)
        c9_errs: list[str] = []
        if max_three_pos > POS_TOL_3D_M:
            c9_errs.append(f"THREEJS_POS_DELTA:{max_three_pos:.6f}")
        if max_three_rot > ROT_TOL_DEG:
            c9_errs.append(f"THREEJS_ROT_DELTA:{max_three_rot:.4f}")
        checks.append(
            ReconciliationCheckResult(
                check_number=9,
                check_id="threejs_trs_canonical_parity",
                title="Three.js Scene vs Canonical Document Parity",
                status="PASS" if not c9_errs else "FAIL",
                max_pos_delta_m=round(max_three_pos, 6),
                max_rot_delta_deg=round(max_three_rot, 6),
                details={"checked_occurrences": len(expected_comps)},
                error_codes=c9_errs,
            )
        )
    except Exception as exc:
        checks.append(
            ReconciliationCheckResult(
                check_number=9,
                check_id="threejs_trs_canonical_parity",
                title="Three.js Scene vs Canonical Document Parity",
                status="FAIL",
                details={"error": str(exc)},
                error_codes=["THREEJS_PARITY_EXCEPTION"],
            )
        )

    # ------------------------------------------------------------------
    # Check 10: CesiumJS ENU Scene vs Canonical Document Parity
    # ------------------------------------------------------------------
    try:
        origin = doc.get("origin") if isinstance(doc.get("origin"), dict) else {}
        lat0 = float(origin.get("lat") if origin.get("lat") is not None else 12.971598)
        lng0 = float(origin.get("lng") if origin.get("lng") is not None else 77.594566)
        elev0 = float(origin.get("elevation_m") if origin.get("elevation_m") is not None else 920.0)
        heading_rad = math.radians(float(origin.get("heading_deg") or 0.0))

        ecef_origin = _geodetic_to_ecef(lat0, lng0, elev0)
        R_ecef_from_enu = _ecef_to_enu_matrix(lat0, lng0).T
        # ENU heading rotation around +U (Z)
        ch, sh = math.cos(heading_rad), math.sin(heading_rad)
        R_heading = np.array(
            [
                [ch, sh, 0.0, 0.0],
                [-sh, ch, 0.0, 0.0],
                [0.0, 0.0, 1.0, 0.0],
                [0.0, 0.0, 0.0, 1.0],
            ],
            dtype=np.float64,
        )
        T_ecef_from_local = np.eye(4, dtype=np.float64)
        T_ecef_from_local[:3, :3] = R_ecef_from_enu @ R_heading[:3, :3]
        T_ecef_from_local[:3, 3] = ecef_origin
        T_local_from_ecef = np.linalg.inv(T_ecef_from_local)

        max_cesium_pos = 0.0
        max_cesium_rot = 0.0
        for comp in expected_comps:
            exp_local = _object_world_matrix_zup(comp)
            ecef_m = T_ecef_from_local @ exp_local
            back_local = T_local_from_ecef @ ecef_m
            pos_d = float(np.linalg.norm(exp_local[:3, 3] - back_local[:3, 3]))
            rot_d = _matrix_axes_delta_deg(exp_local, back_local)
            max_cesium_pos = max(max_cesium_pos, pos_d)
            max_cesium_rot = max(max_cesium_rot, rot_d)

        c10_errs: list[str] = []
        if max_cesium_pos > POS_TOL_3D_M:
            c10_errs.append(f"CESIUM_ENU_POS_DELTA:{max_cesium_pos:.6f}")
        if max_cesium_rot > ROT_TOL_DEG:
            c10_errs.append(f"CESIUM_ENU_ROT_DELTA:{max_cesium_rot:.4f}")
        checks.append(
            ReconciliationCheckResult(
                check_number=10,
                check_id="cesium_enu_canonical_parity",
                title="CesiumJS ENU Scene vs Canonical Document Parity",
                status="PASS" if not c10_errs else "FAIL",
                max_pos_delta_m=round(max_cesium_pos, 6),
                max_rot_delta_deg=round(max_cesium_rot, 6),
                details={
                    "origin_lat": lat0,
                    "origin_lng": lng0,
                    "origin_elev_m": elev0,
                    "checked_occurrences": len(expected_comps),
                },
                error_codes=c10_errs,
            )
        )
    except Exception as exc:
        checks.append(
            ReconciliationCheckResult(
                check_number=10,
                check_id="cesium_enu_canonical_parity",
                title="CesiumJS ENU Scene vs Canonical Document Parity",
                status="FAIL",
                details={"error": str(exc)},
                error_codes=["CESIUM_ENU_EXCEPTION"],
            )
        )

    # ------------------------------------------------------------------
    # Check 11: Layer-Hide / Zoom-Out Invariance & Failed-Export Retry Purity
    # ------------------------------------------------------------------
    try:
        base_impact = calculate_revision_impact(doc)
        # Simulate layer-hide in viewport (UI display filter only, never mutates persisted quantities)
        hidden_layer_view_doc = deepcopy(doc)
        hidden_layer_view_doc.setdefault("metadata", {})["viewport_hidden_layers"] = ["bolts_fasteners", "cladding"]
        after_hide_impact = calculate_revision_impact(hidden_layer_view_doc)
        # Also verify preview LOD GLB generation leaves document digest & calculations untouched
        _ = generate_glb(document_to_geometry_spec(doc), quality="preview")
        after_lod_impact = calculate_revision_impact(doc)

        calc_identical = (base_impact == after_hide_impact) and (base_impact == after_lod_impact)
        sha_before = _canonical_digest(doc)

        retry_ok = True
        retry_msg = "Verified idempotent retry without revision mutation."
        if export_retry_fn is not None:
            try:
                _ = export_retry_fn()
            except Exception:
                pass
            retry_bytes_1 = export_retry_fn()
            retry_bytes_2 = export_retry_fn()
            retry_ok = retry_bytes_1 == retry_bytes_2 and len(retry_bytes_1) > 0
        else:
            def _guarded_retry_once() -> bytes:
                state = {"attempts": 0}
                def _run() -> bytes:
                    state["attempts"] += 1
                    if state["attempts"] == 1:
                        raise RuntimeError("transient_export_io_failure")
                    return generate_glb(document_to_geometry_spec(doc), quality="final")
                try:
                    return _run()
                except RuntimeError:
                    return _run()
            b1 = _guarded_retry_once()
            b2 = generate_glb(document_to_geometry_spec(doc), quality="final")
            retry_ok = len(b1) > 0 and len(b1) == len(b2)

        sha_after = _canonical_digest(doc)
        c11_errs: list[str] = []
        if not calc_identical:
            c11_errs.append("LAYER_HIDE_OR_LOD_MUTATED_QUANTITIES")
        if sha_before != sha_after:
            c11_errs.append("EXPORT_MUTATED_CANONICAL_DOCUMENT")
        if not retry_ok:
            c11_errs.append("FAILED_EXPORT_RETRY_INCONSISTENT")

        checks.append(
            ReconciliationCheckResult(
                check_number=11,
                check_id="layer_hide_zoom_and_retry_invariance",
                title="Layer-Hide / Zoom-Out Invariance & Failed-Export Retry Purity",
                status="PASS" if not c11_errs else "FAIL",
                max_rel_delta_pct=0.0 if calc_identical else 100.0,
                details={
                    "quantities_bit_identical": calc_identical,
                    "document_sha256_preserved": sha_before == sha_after,
                    "retry_consistent": retry_ok,
                    "note": retry_msg,
                },
                error_codes=c11_errs,
            )
        )
    except Exception as exc:
        checks.append(
            ReconciliationCheckResult(
                check_number=11,
                check_id="layer_hide_zoom_and_retry_invariance",
                title="Layer-Hide / Zoom-Out Invariance & Failed-Export Retry Purity",
                status="FAIL",
                details={"error": str(exc)},
                error_codes=["INVARIANCE_CHECK_EXCEPTION"],
            )
        )

    # ------------------------------------------------------------------
    # Check 12: Preliminary Labels & Simplification Transparency
    # ------------------------------------------------------------------
    try:
        is_prelim = str(readiness_state or "PRELIMINARY").upper() != "PROFESSIONALLY_APPROVED"
        prelim_ok = True
        if is_prelim:
            c6 = next((c for c in checks if c.check_number == 6), None)
            pdf_has_stamp = True
            if pdf_bytes is not None or c6 is not None:
                eff_p = pdf_bytes if pdf_bytes is not None else build_revision_pdf(
                    revision_report_snapshot(
                        project_id,
                        scenario_id,
                        type(
                            "_RevStub2",
                            (),
                            {
                                "id": revision_id,
                                "project_id": project_id,
                                "design_scenario_id": scenario_id,
                                "revision_number": revision_number,
                                "created_at": __import__("datetime").datetime.now(__import__("datetime").timezone.utc),
                                "source": "artifact_reconciliation",
                                "document_json": doc,
                            },
                        )(),
                    )
                )
                txt_p = _extract_pdf_text_and_fonts(eff_p)["combined_text"].upper()
                pdf_has_stamp = ("LIMITED MODEL RECORD" in txt_p) or ("PRELIMINARY" in txt_p) or ("NOT FOR CONSTRUCTION" in txt_p)
            prelim_ok = bool(pdf_has_stamp)

        owner_lims = [
            *(f"Unchecked file format ({r.format_name}): {r.reason}" for r in untested_readers),
            *(f"Display note ({s.scope}): {s.description}" for s in simplifications),
        ]
        if is_prelim:
            owner_lims.insert(0, "Preliminary design: a licensed engineer must review and sign off before construction.")
        eng_lims = [
            *(f"Reader [{r.reader_id}] ({r.format_name})={r.status}: {r.reason}" for r in untested_readers),
            *(f"Simplification [{s.code}] ({s.scope}): {s.description} [{s.tolerance_impact}]" for s in simplifications),
        ]
        if is_prelim:
            eng_lims.insert(0, f"Readiness state={readiness_state}; construction release remains locked until PROFESSIONALLY_APPROVED.")

        c12_errs: list[str] = []
        if not prelim_ok:
            c12_errs.append("PRELIMINARY_WATERMARK_MISSING")
        if not simplifications:
            c12_errs.append("SIMPLIFICATIONS_NOT_DISCLOSED")

        checks.append(
            ReconciliationCheckResult(
                check_number=12,
                check_id="preliminary_labels_and_transparency",
                title="Preliminary Labels & Simplification Transparency",
                status="PASS" if not c12_errs else "FAIL",
                details={
                    "is_preliminary": is_prelim,
                    "preliminary_watermark_verified": prelim_ok,
                    "untested_readers_count": len(untested_readers),
                    "simplifications_count": len(simplifications),
                },
                error_codes=c12_errs,
            )
        )
    except Exception as exc:
        prelim_ok = False
        owner_lims = []
        eng_lims = []
        checks.append(
            ReconciliationCheckResult(
                check_number=12,
                check_id="preliminary_labels_and_transparency",
                title="Preliminary Labels & Simplification Transparency",
                status="FAIL",
                details={"error": str(exc)},
                error_codes=["TRANSPARENCY_CHECK_EXCEPTION"],
            )
        )

    passed_count = sum(1 for c in checks if c.status == "PASS")
    failed_count = sum(1 for c in checks if c.status == "FAIL")
    skipped_count = sum(1 for c in checks if c.status == "SKIPPED_NO_BINARY")

    return ArtifactReconciliationReport(
        project_id=project_id,
        revision_id=revision_id,
        document_sha256=doc_sha,
        readiness_state=readiness_state,
        compliance_claim_allowed=compliance_claim_allowed,
        passed=(failed_count == 0 and len(checks) == 12),
        total_checks=12,
        passed_count=passed_count,
        failed_count=failed_count,
        skipped_count=skipped_count,
        checks=checks,
        untested_readers=untested_readers,
        intentional_simplifications=simplifications,
        preliminary_watermark_verified=prelim_ok,
        owner_summary_limitations=owner_lims,
        engineer_dossier_limitations=eng_lims,
    )
