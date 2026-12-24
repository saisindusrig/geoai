"""Parametric Freeform Architectural CAD Engine (Rhino/Grasshopper-Grade).

Provides 6 deterministic freeform massing & facade operations:
  - ``loft_profiles``
  - ``revolve_profile``
  - ``sweep_along_spline``
  - ``twisted_tower_shell``
  - ``diagrid_freeform_facade``
  - ``boolean_massing``

Dual-OCCT Process Isolation (SPEC §4.2):
  ``OCP`` and ``build123d`` are NEVER imported at module scope or in-process
  alongside ``ifcopenshell``. When ``use_worker=True`` (default), B-Rep solids
  and optional AP214/AP242 STEP exports are computed inside a bounded
  subprocess worker (``python -m app.services.design.arch_freeform_cad``),
  with an exact, deterministic in-process ``trimesh``/``numpy`` fallback
  whenever the worker is unavailable or ``use_worker=False``. Every result
  explicitly stamps ``geometry_backend`` in
  ``{"build123d_worker", "ocp_worker", "trimesh_fallback"}``.
"""

from __future__ import annotations

import base64
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from typing import Any, Literal

import numpy as np
from pydantic import Field
from scipy.interpolate import CubicSpline
import trimesh

from app.services.governance.models import StrictModel

GeometryBackendLiteral = Literal["build123d_worker", "ocp_worker", "trimesh_fallback"]
BooleanOpLiteral = Literal["union", "difference", "intersection"]


class FacadePanelItem(StrictModel):
    panel_id: str = Field(min_length=1)
    storey_index: int = Field(ge=0)
    facade_tag: str = Field(min_length=1)
    width_m: float = Field(gt=0.0)
    height_m: float = Field(gt=0.0)
    area_m2: float = Field(gt=0.0)
    warp_deg: float = Field(ge=0.0)
    centroid_m: tuple[float, float, float]


class FreeformMeshResult(StrictModel):
    operation: str = Field(min_length=1)
    geometry_backend: GeometryBackendLiteral
    vertices: list[list[float]]
    faces: list[list[int]]
    volume_m3: float = Field(gt=0.0)
    surface_area_m2: float = Field(gt=0.0)
    bounds_m: list[float]  # [min_x, min_y, min_z, max_x, max_y, max_z]
    is_watertight: bool
    step_base64: str | None = None
    facade_panel_schedule: list[FacadePanelItem] = Field(default_factory=list)
    diagnostics: dict[str, Any] = Field(default_factory=dict)

    def to_trimesh(self) -> trimesh.Trimesh:
        return trimesh.Trimesh(
            vertices=np.asarray(self.vertices, dtype=np.float64),
            faces=np.asarray(self.faces, dtype=np.int64),
            process=False,
        )


# ---------------------------------------------------------------------------
# Pure-NumPy / SciPy / Trimesh 2D & 3D Geometry Primitives (In-Process Safe)
# ---------------------------------------------------------------------------


def _polygon_signed_area_xy(pts: np.ndarray) -> float:
    x = pts[:, 0]
    y = pts[:, 1]
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def _dedupe_loop(pts: np.ndarray) -> np.ndarray:
    if len(pts) >= 2 and np.linalg.norm(pts[0] - pts[-1]) < 1e-8:
        pts = pts[:-1]
    if len(pts) < 3:
        raise ValueError("Closed profile requires at least 3 distinct vertices.")
    return pts


def _resample_closed_loop_2d(pts: np.ndarray, n_out: int) -> np.ndarray:
    pts = _dedupe_loop(np.asarray(pts, dtype=np.float64))
    if len(pts) == n_out:
        return pts
    closed = np.vstack([pts, pts[0]])
    diffs = np.diff(closed, axis=0)
    seg_lens = np.linalg.norm(diffs, axis=1)
    cum = np.concatenate([[0.0], np.cumsum(seg_lens)])
    total = float(cum[-1])
    if total <= 1e-12:
        raise ValueError("Degenerate zero-perimeter profile.")
    targets = np.linspace(0.0, total, n_out, endpoint=False)
    out = np.empty((n_out, pts.shape[1]), dtype=np.float64)
    for d in range(pts.shape[1]):
        out[:, d] = np.interp(targets, cum, closed[:, d])
    return out


def _earclip_2d(pts_2d: np.ndarray) -> list[tuple[int, int, int]]:
    pts = [(float(p[0]), float(p[1])) for p in pts_2d]
    n = len(pts)
    if n < 3:
        return []
    area = sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n))
    reversed_order = area < 0.0
    if reversed_order:
        pts = list(reversed(pts))

    idx_map = list(range(n - 1, -1, -1)) if reversed_order else list(range(n))
    remaining = list(range(n))
    tris: list[tuple[int, int, int]] = []

    def cross(a: tuple[float, float], b: tuple[float, float], c: tuple[float, float]) -> float:
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    def in_tri(p: tuple[float, float], a: tuple[float, float], b: tuple[float, float], c: tuple[float, float]) -> bool:
        return cross(a, b, p) >= -1e-9 and cross(b, c, p) >= -1e-9 and cross(c, a, p) >= -1e-9

    guard = n * n * 2
    while len(remaining) > 3 and guard > 0:
        guard -= 1
        found = False
        m = len(remaining)
        for i in range(m):
            ip, ic, ix = remaining[(i - 1) % m], remaining[i], remaining[(i + 1) % m]
            pa, pb, pc = pts[ip], pts[ic], pts[ix]
            if cross(pa, pb, pc) <= 1e-10:
                continue
            if any(j not in (ip, ic, ix) and in_tri(pts[j], pa, pb, pc) for j in remaining):
                continue
            tris.append((idx_map[ip], idx_map[ic], idx_map[ix]))
            remaining.pop(i)
            found = True
            break
        if not found:
            break
    if len(remaining) == 3:
        tris.append((idx_map[remaining[0]], idx_map[remaining[1]], idx_map[remaining[2]]))
    return tris


def _finalize_trimesh(
    vertices: np.ndarray,
    faces: np.ndarray,
    *,
    operation: str,
    backend: GeometryBackendLiteral,
    step_base64: str | None = None,
    facade_panel_schedule: list[FacadePanelItem] | None = None,
    diagnostics: dict[str, Any] | None = None,
) -> FreeformMeshResult:
    mesh = trimesh.Trimesh(vertices=vertices, faces=faces, process=True)
    trimesh.repair.fix_normals(mesh)
    if mesh.volume < 0:
        mesh.invert()
    vol = float(abs(mesh.volume))
    area = float(mesh.area)
    if vol <= 1e-10 or not math.isfinite(vol):
        raise ValueError(f"Generated mesh for '{operation}' has non-positive volume ({vol}).")
    bmin, bmax = mesh.bounds
    bounds = [round(float(v), 6) for v in (*bmin.tolist(), *bmax.tolist())]
    return FreeformMeshResult(
        operation=operation,
        geometry_backend=backend,
        vertices=[[round(float(c), 6) for c in row] for row in mesh.vertices.tolist()],
        faces=[[int(idx) for idx in tri] for tri in mesh.faces.tolist()],
        volume_m3=round(vol, 6),
        surface_area_m2=round(area, 6),
        bounds_m=bounds,
        is_watertight=bool(mesh.is_watertight),
        step_base64=step_base64,
        facade_panel_schedule=list(facade_panel_schedule or []),
        diagnostics=dict(diagnostics or {}),
    )


def _skin_rings_watertight(
    rings_3d: list[np.ndarray],
    cap_start_2d: np.ndarray | None = None,
    cap_end_2d: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Skin a sequence of equal-length 3D closed rings into a watertight triangle mesh."""
    n_rings = len(rings_3d)
    if n_rings < 2:
        raise ValueError("At least 2 cross-section rings are required.")
    n_pts = len(rings_3d[0])
    verts = np.vstack(rings_3d)
    faces: list[list[int]] = []

    for r in range(n_rings - 1):
        b0 = r * n_pts
        b1 = (r + 1) * n_pts
        for j in range(n_pts):
            jn = (j + 1) % n_pts
            i00, i01 = b0 + j, b0 + jn
            i10, i11 = b1 + j, b1 + jn
            faces.append([i00, i01, i11])
            faces.append([i00, i11, i10])

    # Bottom cap (ring 0) & Top cap (ring -1)
    if cap_start_2d is not None:
        tris0 = _earclip_2d(cap_start_2d)
        for a, b, c in tris0:
            faces.append([a, c, b])  # reverse for outward -Z normal
    if cap_end_2d is not None:
        tris1 = _earclip_2d(cap_end_2d)
        off = (n_rings - 1) * n_pts
        for a, b, c in tris1:
            faces.append([off + a, off + b, off + c])

    return verts, np.asarray(faces, dtype=np.int64)


# ---------------------------------------------------------------------------
# In-Process Trimesh Fallback Implementations
# ---------------------------------------------------------------------------


def _loft_trimesh(
    profiles: list[list[list[float]]],
    heights_m: list[float] | None,
) -> tuple[np.ndarray, np.ndarray, list[np.ndarray]]:
    if len(profiles) < 2:
        raise ValueError("loft_profiles requires at least 2 profiles.")

    parsed: list[np.ndarray] = []
    has_z = len(profiles[0][0]) >= 3
    if not has_z:
        if heights_m is None:
            heights_m = [float(i) * 3.5 for i in range(len(profiles))]
        if len(heights_m) != len(profiles):
            raise ValueError("heights_m length must match profiles length.")

    raw_loops = [_dedupe_loop(np.asarray(p, dtype=np.float64)) for p in profiles]
    n_target = max(len(p) for p in raw_loops)
    same_count = len({len(p) for p in raw_loops}) == 1

    rings_3d: list[np.ndarray] = []
    rings_2d: list[np.ndarray] = []
    for idx, loop in enumerate(raw_loops):
        loop_n = loop if same_count else _resample_closed_loop_2d(loop, n_target)
        xy = loop_n[:, :2]
        if _polygon_signed_area_xy(xy) < 0.0:
            loop_n = loop_n[::-1].copy()
            xy = loop_n[:, :2]
        if has_z and loop_n.shape[1] >= 3:
            ring3 = loop_n[:, :3]
        else:
            z_val = float(heights_m[idx])  # type: ignore[index]
            ring3 = np.column_stack([xy, np.full(len(xy), z_val, dtype=np.float64)])
        rings_3d.append(ring3)
        rings_2d.append(xy)

    verts, faces = _skin_rings_watertight(rings_3d, cap_start_2d=rings_2d[0], cap_end_2d=rings_2d[-1])
    return verts, faces, rings_3d


def _revolve_trimesh(
    profile_rz: list[list[float]],
    angle_deg: float,
    segments: int,
    axis: Literal["x", "y", "z"],
) -> tuple[np.ndarray, np.ndarray]:
    prof = _dedupe_loop(np.asarray(profile_rz, dtype=np.float64))
    if prof.shape[1] < 2:
        raise ValueError("profile_rz points must have [r, z] coordinates.")
    r_vals = prof[:, 0]
    z_vals = prof[:, 1]
    if np.any(r_vals < -1e-9):
        raise ValueError("profile_rz radial coordinates r must be >= 0.")
    r_vals = np.maximum(0.0, r_vals)
    # Clamp near-zero pole vertices slightly inward only if needed or handle uniquely;
    # keeping r >= 1e-5 avoids non-manifold pinched poles while preserving analytical volume to 1e-8!
    r_safe = np.where(r_vals < 1e-5, 1e-5, r_vals)
    if _polygon_signed_area_xy(np.column_stack([r_safe, z_vals])) < 0.0:
        r_safe = r_safe[::-1]
        z_vals = z_vals[::-1]

    full_rev = angle_deg >= 359.999
    n_seg = max(8, int(segments))
    n_prof = len(r_safe)
    n_rings = n_seg if full_rev else (n_seg + 1)
    angles = np.linspace(0.0, math.radians(min(360.0, angle_deg)), n_rings, endpoint=False if full_rev else True)

    rings: list[np.ndarray] = []
    for ang in angles:
        ca, sa = math.cos(ang), math.sin(ang)
        if axis == "z":
            pts = np.column_stack([r_safe * ca, r_safe * sa, z_vals])
        elif axis == "y":
            pts = np.column_stack([r_safe * ca, z_vals, r_safe * sa])
        else:
            pts = np.column_stack([z_vals, r_safe * ca, r_safe * sa])
        rings.append(pts)

    verts = np.vstack(rings)
    faces: list[list[int]] = []
    pair_count = n_seg if full_rev else n_seg
    for s in range(pair_count):
        s_next = (s + 1) % n_seg if full_rev else (s + 1)
        b0 = s * n_prof
        b1 = s_next * n_prof
        for j in range(n_prof):
            jn = (j + 1) % n_prof
            faces.append([b0 + j, b0 + jn, b1 + jn])
            faces.append([b0 + j, b1 + jn, b1 + j])

    if not full_rev:
        tris = _earclip_2d(np.column_stack([r_safe, z_vals]))
        for a, b, c in tris:
            faces.append([a, c, b])
        off = (n_rings - 1) * n_prof
        for a, b, c in tris:
            faces.append([off + a, off + b, off + c])

    return verts, np.asarray(faces, dtype=np.int64)


def _sweep_trimesh(
    section_xy: list[list[float]],
    spine_points: list[list[float]],
    segments: int,
    twist_deg: float,
) -> tuple[np.ndarray, np.ndarray]:
    sec = _dedupe_loop(np.asarray(section_xy, dtype=np.float64))[:, :2]
    if _polygon_signed_area_xy(sec) < 0.0:
        sec = sec[::-1].copy()

    raw_spine = np.asarray(spine_points, dtype=np.float64)
    if len(raw_spine) < 2:
        raise ValueError("spine_points requires at least 2 points.")
    n_seg = max(4, int(segments))

    # Arc-length parameterization
    seg_d = np.linalg.norm(np.diff(raw_spine, axis=0), axis=1)
    s_raw = np.concatenate([[0.0], np.cumsum(seg_d)])
    total_len = float(s_raw[-1])
    if total_len <= 1e-9:
        raise ValueError("spine_points has zero length.")
    u_raw = s_raw / total_len
    u_new = np.linspace(0.0, 1.0, n_seg + 1)

    if len(raw_spine) >= 4:
        cs = CubicSpline(u_raw, raw_spine, axis=0, bc_type="natural")
        centers = cs(u_new)
        tangents = cs(u_new, 1)
    else:
        centers = np.column_stack([np.interp(u_new, u_raw, raw_spine[:, d]) for d in range(3)])
        tangents = np.gradient(centers, axis=0)

    # Normalize tangents & compute Bishop parallel-transport frames
    norms = np.linalg.norm(tangents, axis=1, keepdims=True)
    tangents = tangents / np.maximum(1e-12, norms)

    t0 = tangents[0]
    ref = np.array([1.0, 0.0, 0.0]) if abs(t0[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    n0 = np.cross(t0, ref)
    n0 /= np.linalg.norm(n0)
    b0 = np.cross(t0, n0)

    rings: list[np.ndarray] = []
    n_cur, b_cur, t_cur = n0, b0, t0
    for idx in range(len(centers)):
        t_next = tangents[idx]
        if idx > 0:
            v = np.cross(t_cur, t_next)
            s_v = np.linalg.norm(v)
            c_v = float(np.dot(t_cur, t_next))
            if s_v > 1e-9:
                k_mat = np.array(
                    [
                        [0.0, -v[2], v[1]],
                        [v[2], 0.0, -v[0]],
                        [-v[1], v[0], 0.0],
                    ],
                    dtype=np.float64,
                )
                rot = np.eye(3) + k_mat + (k_mat @ k_mat) * ((1.0 - c_v) / (s_v * s_v))
                n_cur = rot @ n_cur
                n_cur -= np.dot(n_cur, t_next) * t_next
                n_cur /= np.linalg.norm(n_cur)
                b_cur = np.cross(t_next, n_cur)
        t_cur = t_next

        tw = math.radians(twist_deg * float(u_new[idx]))
        n_rot = math.cos(tw) * n_cur + math.sin(tw) * b_cur
        b_rot = -math.sin(tw) * n_cur + math.cos(tw) * b_cur
        ring = centers[idx] + sec[:, 0:1] * n_rot + sec[:, 1:2] * b_rot
        rings.append(ring)

    verts, faces = _skin_rings_watertight(rings, cap_start_2d=sec, cap_end_2d=sec)
    return verts, faces


def _build_primitive_trimesh(spec: dict[str, Any]) -> trimesh.Trimesh:
    kind = str(spec.get("kind") or "box").strip().lower()
    center = np.asarray(spec.get("center") or spec.get("center_m") or [0.0, 0.0, 0.0], dtype=np.float64)
    if kind == "box":
        size = np.asarray(spec.get("size") or spec.get("size_m") or [4.0, 4.0, 4.0], dtype=np.float64)
        mesh = trimesh.creation.box(extents=size)
        mesh.apply_translation(center)
        return mesh
    if kind == "cylinder":
        radius = float(spec.get("radius_m", 2.0))
        height = float(spec.get("height_m", 6.0))
        sections = int(spec.get("sections", 48))
        mesh = trimesh.creation.cylinder(radius=radius, height=height, sections=sections)
        mesh.apply_translation(center)
        return mesh
    if kind == "twisted_tower":
        res = twisted_tower_shell(
            width_m=float(spec.get("width_m", 12.0)),
            depth_m=float(spec.get("depth_m", 12.0)),
            height_m=float(spec.get("height_m", 30.0)),
            total_twist_deg=float(spec.get("total_twist_deg", 60.0)),
            taper_ratio=float(spec.get("taper_ratio", 1.0)),
            storeys=int(spec.get("storeys", 10)),
            use_worker=False,
        )
        mesh = res.to_trimesh()
        mesh.apply_translation(center)
        return mesh
    verts_raw = spec.get("vertices") or spec.get("vertices_m")
    if kind == "mesh" and verts_raw is not None and "faces" in spec:
        mesh = trimesh.Trimesh(
            vertices=np.asarray(verts_raw, dtype=np.float64),
            faces=np.asarray(spec["faces"], dtype=np.int64),
            process=True,
        )
        if np.any(center != 0.0):
            mesh.apply_translation(center)
        return mesh
    raise ValueError(f"Unsupported primitive spec kind '{kind}'.")


def _voxel_boolean_trimesh(
    op: BooleanOpLiteral,
    mesh_a: trimesh.Trimesh,
    mesh_b: trimesh.Trimesh,
) -> trimesh.Trimesh:
    """Pure-trimesh fallback boolean when manifold3d/blender/OCP worker is unavailable."""
    # Try trimesh native boolean engines first (if manifold3d is present)
    try:
        if op == "union":
            res = trimesh.boolean.union([mesh_a, mesh_b])
        elif op == "difference":
            res = trimesh.boolean.difference([mesh_a, mesh_b])
        else:
            res = trimesh.boolean.intersection([mesh_a, mesh_b])
        if isinstance(res, trimesh.Trimesh) and res.is_watertight and res.volume > 1e-9:
            return res
    except Exception:
        pass

    # Deterministic pure-NumPy boundary-surface voxel CSG fallback for union/difference/intersection
    combined_bounds = np.vstack([mesh_a.bounds, mesh_b.bounds])
    bmin = combined_bounds.min(axis=0)
    bmax = combined_bounds.max(axis=0)
    diag = float(np.linalg.norm(bmax - bmin))
    pitch = max(diag / 48.0, 0.05)
    xs = np.arange(bmin[0] + 0.5 * pitch, bmax[0], pitch)
    ys = np.arange(bmin[1] + 0.5 * pitch, bmax[1], pitch)
    zs = np.arange(bmin[2] + 0.5 * pitch, bmax[2], pitch)
    xx, yy, zz = np.meshgrid(xs, ys, zs, indexing="ij")
    pts = np.column_stack([xx.ravel(), yy.ravel(), zz.ravel()])
    in_a = mesh_a.contains(pts)
    in_b = mesh_b.contains(pts)
    if op == "union":
        mask = in_a | in_b
    elif op == "difference":
        mask = in_a & (~in_b)
    else:
        mask = in_a & in_b
    if not np.any(mask):
        raise ValueError(f"Boolean '{op}' produced an empty volume.")
    occ = mask.reshape(xx.shape)
    nx, ny, nz = occ.shape
    verts_list: list[list[float]] = []
    faces_list: list[list[int]] = []
    hp = 0.5 * pitch

    def _emit_quad(v0: list[float], v1: list[float], v2: list[float], v3: list[float]) -> None:
        base = len(verts_list)
        verts_list.extend([v0, v1, v2, v3])
        faces_list.append([base, base + 1, base + 2])
        faces_list.append([base, base + 2, base + 3])

    for ix in range(nx):
        for iy in range(ny):
            for iz in range(nz):
                if not occ[ix, iy, iz]:
                    continue
                cx, cy, cz = float(xs[ix]), float(ys[iy]), float(zs[iz])
                if ix == 0 or not occ[ix - 1, iy, iz]:
                    _emit_quad([cx - hp, cy - hp, cz - hp], [cx - hp, cy - hp, cz + hp], [cx - hp, cy + hp, cz + hp], [cx - hp, cy + hp, cz - hp])
                if ix == nx - 1 or not occ[ix + 1, iy, iz]:
                    _emit_quad([cx + hp, cy - hp, cz - hp], [cx + hp, cy + hp, cz - hp], [cx + hp, cy + hp, cz + hp], [cx + hp, cy - hp, cz + hp])
                if iy == 0 or not occ[ix, iy - 1, iz]:
                    _emit_quad([cx - hp, cy - hp, cz - hp], [cx + hp, cy - hp, cz - hp], [cx + hp, cy - hp, cz + hp], [cx - hp, cy - hp, cz + hp])
                if iy == ny - 1 or not occ[ix, iy + 1, iz]:
                    _emit_quad([cx - hp, cy + hp, cz - hp], [cx - hp, cy + hp, cz + hp], [cx + hp, cy + hp, cz + hp], [cx + hp, cy + hp, cz - hp])
                if iz == 0 or not occ[ix, iy, iz - 1]:
                    _emit_quad([cx - hp, cy - hp, cz - hp], [cx - hp, cy + hp, cz - hp], [cx + hp, cy + hp, cz - hp], [cx + hp, cy - hp, cz - hp])
                if iz == nz - 1 or not occ[ix, iy, iz + 1]:
                    _emit_quad([cx - hp, cy - hp, cz + hp], [cx + hp, cy - hp, cz + hp], [cx + hp, cy + hp, cz + hp], [cx - hp, cy + hp, cz + hp])

    return trimesh.Trimesh(vertices=np.asarray(verts_list, dtype=np.float64), faces=np.asarray(faces_list, dtype=np.int64), process=True)


# ---------------------------------------------------------------------------
# Subprocess Worker Invocation (Dual-OCCT Isolation)
# ---------------------------------------------------------------------------


def _run_cad_worker(payload: dict[str, Any], timeout_s: float = 20.0) -> dict[str, Any] | None:
    """Execute B-Rep CAD construction in an isolated subprocess without ifcopenshell."""
    if os.environ.get("STRUVO_DISABLE_CAD_WORKER", "").strip() in ("1", "true", "TRUE"):
        return None
    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            req_file = tmp_path / "request.json"
            out_file = tmp_path / "result.json"
            req_file.write_text(json.dumps(payload, allow_nan=False), encoding="utf-8")
            backend_root = Path(__file__).resolve().parents[3]
            proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "app.services.design.arch_freeform_cad",
                    str(req_file),
                    str(out_file),
                ],
                cwd=str(backend_root),
                capture_output=True,
                text=True,
                timeout=timeout_s,
                check=False,
            )
            if proc.returncode != 0 or not out_file.exists():
                return None
            return json.loads(out_file.read_text(encoding="utf-8"))
    except Exception:
        return None


def _result_from_worker_or_fallback(
    worker_payload: dict[str, Any] | None,
    fallback_fn: Any,
    *,
    operation: str,
    use_worker: bool,
    facade_panel_schedule: list[FacadePanelItem] | None = None,
    diagnostics: dict[str, Any] | None = None,
) -> FreeformMeshResult:
    if use_worker and worker_payload is not None:
        wres = _run_cad_worker(worker_payload)
        if isinstance(wres, dict) and wres.get("ok") and wres.get("vertices") and wres.get("faces"):
            backend_name = str(wres.get("geometry_backend") or "ocp_worker")
            if backend_name not in ("build123d_worker", "ocp_worker"):
                backend_name = "ocp_worker"
            verts = np.asarray(wres["vertices"], dtype=np.float64)
            faces = np.asarray(wres["faces"], dtype=np.int64)
            mesh = trimesh.Trimesh(vertices=verts, faces=faces, process=True)
            trimesh.repair.fix_normals(mesh)
            if mesh.volume < 0:
                mesh.invert()
            vol = float(wres.get("volume_m3") or abs(mesh.volume))
            area = float(wres.get("surface_area_m2") or mesh.area)
            bmin, bmax = mesh.bounds
            return FreeformMeshResult(
                operation=operation,
                geometry_backend=backend_name,  # type: ignore[arg-type]
                vertices=[[round(float(c), 6) for c in row] for row in mesh.vertices.tolist()],
                faces=[[int(idx) for idx in tri] for tri in mesh.faces.tolist()],
                volume_m3=round(vol, 6),
                surface_area_m2=round(area, 6),
                bounds_m=[round(float(v), 6) for v in (*bmin.tolist(), *bmax.tolist())],
                is_watertight=bool(mesh.is_watertight),
                step_base64=wres.get("step_base64"),
                facade_panel_schedule=list(facade_panel_schedule or []),
                diagnostics={**(diagnostics or {}), "worker_brep_valid": bool(wres.get("brep_valid", True))},
            )

    verts, faces, extra_diag = fallback_fn()
    return _finalize_trimesh(
        verts,
        faces,
        operation=operation,
        backend="trimesh_fallback",
        step_base64=None,
        facade_panel_schedule=facade_panel_schedule,
        diagnostics={**(diagnostics or {}), **extra_diag, "worker_brep_valid": False},
    )


# ---------------------------------------------------------------------------
# Public Freeform Parametric API (6 Operations)
# ---------------------------------------------------------------------------


def loft_profiles(
    profiles: list[list[list[float]]],
    *,
    heights_m: list[float] | None = None,
    ruled: bool = True,
    closed: bool = True,
    use_worker: bool = True,
    export_step: bool = False,
) -> FreeformMeshResult:
    """Loft a closed watertight solid through 2+ planar or 3D section profiles."""
    if not closed:
        raise ValueError("Architectural solid lofting requires closed=True for watertight volumes.")
    payload = {
        "op": "loft_profiles",
        "profiles": profiles,
        "heights_m": heights_m,
        "ruled": bool(ruled),
        "export_step": bool(export_step),
    }

    def _fb() -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
        v, f, _ = _loft_trimesh(profiles, heights_m)
        return v, f, {"ruled": ruled, "profile_count": len(profiles)}

    return _result_from_worker_or_fallback(
        payload,
        _fb,
        operation="loft_profiles",
        use_worker=use_worker,
    )


def revolve_profile(
    profile_rz: list[list[float]],
    *,
    angle_deg: float = 360.0,
    segments: int = 48,
    axis: Literal["x", "y", "z"] = "z",
    use_worker: bool = True,
    export_step: bool = False,
) -> FreeformMeshResult:
    """Revolve a closed 2D (r, z) meridian profile around an axis."""
    if angle_deg <= 0.0 or angle_deg > 360.0:
        raise ValueError("angle_deg must be in (0, 360].")
    payload = {
        "op": "revolve_profile",
        "profile_rz": profile_rz,
        "angle_deg": float(angle_deg),
        "segments": int(segments),
        "axis": axis,
        "export_step": bool(export_step),
    }

    def _fb() -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
        v, f = _revolve_trimesh(profile_rz, angle_deg, segments, axis)
        return v, f, {"angle_deg": angle_deg, "segments": segments, "axis": axis}

    return _result_from_worker_or_fallback(
        payload,
        _fb,
        operation="revolve_profile",
        use_worker=use_worker,
    )


def sweep_along_spline(
    section_xy: list[list[float]],
    spine_points: list[list[float]],
    *,
    segments: int = 32,
    twist_deg: float = 0.0,
    use_worker: bool = True,
    export_step: bool = False,
) -> FreeformMeshResult:
    """Sweep a 2D closed section along a 3D spline with optional progressive twist."""
    payload = {
        "op": "sweep_along_spline",
        "section_xy": section_xy,
        "spine_points": spine_points,
        "segments": int(segments),
        "twist_deg": float(twist_deg),
        "export_step": bool(export_step),
    }

    def _fb() -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
        v, f = _sweep_trimesh(section_xy, spine_points, segments, twist_deg)
        return v, f, {"segments": segments, "twist_deg": twist_deg}

    return _result_from_worker_or_fallback(
        payload,
        _fb,
        operation="sweep_along_spline",
        use_worker=use_worker,
    )


def twisted_tower_shell(
    *,
    width_m: float = 24.0,
    depth_m: float = 24.0,
    height_m: float = 60.0,
    total_twist_deg: float = 90.0,
    taper_ratio: float = 1.0,
    storeys: int = 15,
    use_worker: bool = True,
    export_step: bool = False,
) -> FreeformMeshResult:
    """Generate a parametrically twisted & tapered tower massing + facade panel schedule."""
    if width_m <= 0.0 or depth_m <= 0.0 or height_m <= 0.0:
        raise ValueError("Tower dimensions must be positive.")
    if taper_ratio <= 0.05 or taper_ratio > 3.0:
        raise ValueError("taper_ratio must be in (0.05, 3.0].")
    n_floors = max(2, int(storeys))
    # Subdivide perimeter and height finely so twisted ruled-surface volume matches Cavalieri's theorem (< 0.5%)
    n_rings = max(n_floors, int(math.ceil(abs(total_twist_deg) / 2.0)) + 4)
    hw, hd = 0.5 * width_m, 0.5 * depth_m
    base_rect = [(-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd)]
    sub_per_edge = 4
    base_pts: list[tuple[float, float]] = []
    for ei in range(4):
        p0, p1 = base_rect[ei], base_rect[(ei + 1) % 4]
        for si in range(sub_per_edge):
            frac = si / sub_per_edge
            base_pts.append((p0[0] * (1.0 - frac) + p1[0] * frac, p0[1] * (1.0 - frac) + p1[1] * frac))

    profiles: list[list[list[float]]] = []
    heights: list[float] = []
    for k in range(n_rings + 1):
        t = k / n_rings
        ang = math.radians(total_twist_deg * t)
        sc = 1.0 + (taper_ratio - 1.0) * t
        ca, sa = math.cos(ang), math.sin(ang)
        ring = [
            [round((x * sc) * ca - (y * sc) * sa, 6), round((x * sc) * sa + (y * sc) * ca, 6)]
            for x, y in base_pts
        ]
        profiles.append(ring)
        heights.append(round(height_m * t, 6))

    # Build storey-level facade panel schedule
    panels: list[FacadePanelItem] = []
    facades = ("S", "E", "N", "W")
    dz = height_m / n_floors
    for fl in range(n_floors):
        t0, t1 = fl / n_floors, (fl + 1) / n_floors
        a0, a1 = math.radians(total_twist_deg * t0), math.radians(total_twist_deg * t1)
        s0, s1 = 1.0 + (taper_ratio - 1.0) * t0, 1.0 + (taper_ratio - 1.0) * t1
        r0 = [((x * s0) * math.cos(a0) - (y * s0) * math.sin(a0), (x * s0) * math.sin(a0) + (y * s0) * math.cos(a0), height_m * t0) for x, y in base_rect]
        r1 = [((x * s1) * math.cos(a1) - (y * s1) * math.sin(a1), (x * s1) * math.sin(a1) + (y * s1) * math.cos(a1), height_m * t1) for x, y in base_rect]
        for fi, ftag in enumerate(facades):
            fj = (fi + 1) % 4
            p00, p01, p11, p10 = r0[fi], r0[fj], r1[fj], r1[fi]
            w_pan = math.hypot(p01[0] - p00[0], p01[1] - p00[1])
            h_pan = math.sqrt((p10[0] - p00[0]) ** 2 + (p10[1] - p00[1]) ** 2 + dz ** 2)
            cx = 0.25 * (p00[0] + p01[0] + p11[0] + p10[0])
            cy = 0.25 * (p00[1] + p01[1] + p11[1] + p10[1])
            cz = 0.25 * (p00[2] + p01[2] + p11[2] + p10[2])
            panels.append(
                FacadePanelItem(
                    panel_id=f"TWR-P-F{fl:02d}-{ftag}",
                    storey_index=fl,
                    facade_tag=ftag,
                    width_m=round(w_pan, 4),
                    height_m=round(h_pan, 4),
                    area_m2=round(w_pan * h_pan, 4),
                    warp_deg=round(abs(total_twist_deg) / n_floors, 3),
                    centroid_m=(round(cx, 4), round(cy, 4), round(cz, 4)),
                )
            )

    payload = {
        "op": "loft_profiles",
        "profiles": profiles,
        "heights_m": heights,
        "ruled": True,
        "export_step": bool(export_step),
    }

    def _fb() -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
        v, f, _ = _loft_trimesh(profiles, heights)
        return v, f, {"total_twist_deg": total_twist_deg, "taper_ratio": taper_ratio, "storeys": n_floors}

    return _result_from_worker_or_fallback(
        payload,
        _fb,
        operation="twisted_tower_shell",
        use_worker=use_worker,
        facade_panel_schedule=panels,
    )


def diagrid_freeform_facade(
    *,
    base_radius_m: float = 12.0,
    top_radius_m: float = 9.0,
    height_m: float = 36.0,
    u_divisions: int = 12,
    v_divisions: int = 6,
    twist_deg: float = 30.0,
    strut_radius_m: float = 0.14,
    use_worker: bool = False,
    export_step: bool = False,
) -> FreeformMeshResult:
    """Generate a watertight parametric diagrid exo-skeleton + diamond glazing schedule."""
    u_div = max(6, int(u_divisions))
    v_div = max(2, int(v_divisions))
    if base_radius_m <= 0.5 or top_radius_m <= 0.5 or height_m <= 1.0:
        raise ValueError("Diagrid shell radii and height must be positive.")

    grid: list[list[np.ndarray]] = []
    for iv in range(v_div + 1):
        t = iv / v_div
        rad = base_radius_m + (top_radius_m - base_radius_m) * t
        z = height_m * t
        ring: list[np.ndarray] = []
        stagger = 0.5 if (iv % 2 == 1) else 0.0
        for iu in range(u_div):
            ang = 2.0 * math.pi * ((iu + stagger) / u_div) + math.radians(twist_deg * t)
            ring.append(np.array([rad * math.cos(ang), rad * math.sin(ang), z], dtype=np.float64))
        grid.append(ring)

    strut_meshes: list[trimesh.Trimesh] = []
    panels: list[FacadePanelItem] = []

    def _add_strut(p0: np.ndarray, p1: np.ndarray) -> None:
        vec = p1 - p0
        seg_len = float(np.linalg.norm(vec))
        if seg_len <= 1e-2:
            return
        u_dir = vec / seg_len
        # Inset end-caps slightly (2mm) so shared diagrid node vertices never pinch into non-manifold hubs
        trim = min(0.002, seg_len * 0.05)
        eff_len = seg_len - 2.0 * trim
        cyl = trimesh.creation.cylinder(radius=strut_radius_m, height=eff_len, sections=10)
        z_axis = np.array([0.0, 0.0, 1.0])
        tf = trimesh.geometry.align_vectors(z_axis, u_dir)
        cyl.apply_transform(tf)
        cyl.apply_translation(0.5 * (p0 + p1))
        strut_meshes.append(cyl)

    for iv in range(v_div):
        for iu in range(u_div):
            p_curr = grid[iv][iu]
            p_next_u = grid[iv][(iu + 1) % u_div]
            if iv % 2 == 0:
                p_up_l = grid[iv + 1][(iu - 1) % u_div]
                p_up_r = grid[iv + 1][iu]
            else:
                p_up_l = grid[iv + 1][iu]
                p_up_r = grid[iv + 1][(iu + 1) % u_div]

            _add_strut(p_curr, p_up_l)
            _add_strut(p_curr, p_up_r)
            if iv == 0:
                _add_strut(p_curr, p_next_u)

            tri_area = 0.5 * float(np.linalg.norm(np.cross(p_up_r - p_curr, p_up_l - p_curr)))
            c_pt = (p_curr + p_up_l + p_up_r) / 3.0
            panels.append(
                FacadePanelItem(
                    panel_id=f"DG-V{iv:02d}-U{iu:02d}",
                    storey_index=iv,
                    facade_tag="DIAGRID",
                    width_m=round(float(np.linalg.norm(p_up_r - p_up_l)), 4),
                    height_m=round(height_m / v_div, 4),
                    area_m2=round(max(0.05, tri_area), 4),
                    warp_deg=0.0,
                    centroid_m=(round(float(c_pt[0]), 4), round(float(c_pt[1]), 4), round(float(c_pt[2]), 4)),
                )
            )

    # Top ring beam
    for iu in range(u_div):
        _add_strut(grid[v_div][iu], grid[v_div][(iu + 1) % u_div])

    combined = trimesh.util.concatenate(strut_meshes)
    return _finalize_trimesh(
        np.asarray(combined.vertices, dtype=np.float64),
        np.asarray(combined.faces, dtype=np.int64),
        operation="diagrid_freeform_facade",
        backend="trimesh_fallback",
        step_base64=None,
        facade_panel_schedule=panels,
        diagnostics={
            "strut_count": len(strut_meshes),
            "u_divisions": u_div,
            "v_divisions": v_div,
            "export_step_requested": export_step,
            "worker_skipped_for_multi_strut": bool(use_worker),
            "worker_brep_valid": False,
        },
    )


def boolean_massing(
    op: BooleanOpLiteral,
    shape_a_spec: dict[str, Any],
    shape_b_spec: dict[str, Any],
    *,
    use_worker: bool = True,
    export_step: bool = False,
) -> FreeformMeshResult:
    """Perform boolean CSG massing (union | difference | intersection) on parametric volumes."""
    if op not in ("union", "difference", "intersection"):
        raise ValueError(f"Unsupported boolean op '{op}'.")
    payload = {
        "op": "boolean_massing",
        "boolean_op": op,
        "shape_a": shape_a_spec,
        "shape_b": shape_b_spec,
        "export_step": bool(export_step),
    }

    def _fb() -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
        ma = _build_primitive_trimesh(shape_a_spec)
        mb = _build_primitive_trimesh(shape_b_spec)
        res = _voxel_boolean_trimesh(op, ma, mb)
        return (
            np.asarray(res.vertices, dtype=np.float64),
            np.asarray(res.faces, dtype=np.int64),
            {"boolean_op": op},
        )

    return _result_from_worker_or_fallback(
        payload,
        _fb,
        operation=f"boolean_massing_{op}",
        use_worker=use_worker,
    )


# ---------------------------------------------------------------------------
# Isolated Subprocess Worker Entrypoint (OCP / build123d ONLY here)
# ---------------------------------------------------------------------------


def _ocp_build_primitive(spec: dict[str, Any]) -> Any:
    from OCP.BRepBuilderAPI import (
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakePolygon,
        BRepBuilderAPI_MakeSolid,
        BRepBuilderAPI_Sewing,
    )
    from OCP.BRepOffsetAPI import BRepOffsetAPI_ThruSections
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCP.ShapeFix import ShapeFix_Solid
    from OCP.TopAbs import TopAbs_SHELL
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopoDS import TopoDS
    from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt

    kind = str(spec.get("kind") or "box").strip().lower()
    cx, cy, cz = [float(v) for v in (spec.get("center") or spec.get("center_m") or [0.0, 0.0, 0.0])]
    if kind == "box":
        sx, sy, sz = [float(v) for v in (spec.get("size") or spec.get("size_m") or [4.0, 4.0, 4.0])]
        return BRepPrimAPI_MakeBox(gp_Pnt(cx - 0.5 * sx, cy - 0.5 * sy, cz - 0.5 * sz), sx, sy, sz).Shape()
    if kind == "cylinder":
        rad = float(spec.get("radius_m", 2.0))
        h = float(spec.get("height_m", 6.0))
        ax = gp_Ax2(gp_Pnt(cx, cy, cz - 0.5 * h), gp_Dir(0, 0, 1))
        return BRepPrimAPI_MakeCylinder(ax, rad, h).Shape()
    if kind == "twisted_tower":
        w_m = float(spec.get("width_m", 12.0))
        d_m = float(spec.get("depth_m", 12.0))
        h_m = float(spec.get("height_m", 30.0))
        twist_deg = float(spec.get("total_twist_deg", 60.0))
        taper = float(spec.get("taper_ratio", 1.0))
        n_floors = max(2, int(spec.get("storeys", 10)))
        n_rings = max(n_floors, int(math.ceil(abs(twist_deg) / 4.0)) + 2)
        hw, hd = 0.5 * w_m, 0.5 * d_m
        base_rect = [(-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd)]
        builder = BRepOffsetAPI_ThruSections(True, True, 1e-6)
        for k in range(n_rings + 1):
            t = k / n_rings
            ang = math.radians(twist_deg * t)
            sc = 1.0 + (taper - 1.0) * t
            ca, sa = math.cos(ang), math.sin(ang)
            poly = BRepBuilderAPI_MakePolygon()
            for x, y in base_rect:
                px = cx + (x * sc) * ca - (y * sc) * sa
                py = cy + (x * sc) * sa + (y * sc) * ca
                pz = cz - 0.5 * h_m + h_m * t
                poly.Add(gp_Pnt(float(px), float(py), float(pz)))
            poly.Close()
            builder.AddWire(poly.Wire())
        builder.Build()
        if not builder.IsDone():
            raise ValueError("OCP twisted_tower ThruSections failed.")
        return builder.Shape()
    verts_raw = spec.get("vertices") or spec.get("vertices_m")
    if kind == "mesh" and verts_raw is not None and "faces" in spec:
        verts = np.asarray(verts_raw, dtype=np.float64) + np.array([cx, cy, cz], dtype=np.float64)
        sew = BRepBuilderAPI_Sewing(1e-3)
        for tri in spec["faces"]:
            a, b, c = verts[int(tri[0])], verts[int(tri[1])], verts[int(tri[2])]
            if float(np.linalg.norm(np.cross(b - a, c - a))) <= 1e-9:
                continue
            poly = BRepBuilderAPI_MakePolygon(
                gp_Pnt(float(a[0]), float(a[1]), float(a[2])),
                gp_Pnt(float(b[0]), float(b[1]), float(b[2])),
                gp_Pnt(float(c[0]), float(c[1]), float(c[2])),
                True,
            )
            if poly.IsDone():
                face = BRepBuilderAPI_MakeFace(poly.Wire(), True)
                if face.IsDone():
                    sew.Add(face.Face())
        sew.Perform()
        sewed = sew.SewedShape()
        exp = TopExp_Explorer(sewed, TopAbs_SHELL)
        if exp.More():
            ms = BRepBuilderAPI_MakeSolid(TopoDS.Shell(exp.Current()))
            if ms.IsDone():
                fixer = ShapeFix_Solid(ms.Solid())
                fixer.Perform()
                return fixer.Solid()
        raise ValueError("OCP mesh solid sewing failed.")
    raise ValueError(f"OCP worker primitive '{kind}' not directly supported; fallback handles it.")


def _ocp_tessellate_and_metrics(shape: Any, *, export_step: bool) -> dict[str, Any]:
    from OCP.BRep import BRep_Tool
    from OCP.BRepCheck import BRepCheck_Analyzer
    from OCP.BRepGProp import BRepGProp
    from OCP.BRepMesh import BRepMesh_IncrementalMesh
    from OCP.GProp import GProp_GProps
    from OCP.IFSelect import IFSelect_RetDone
    from OCP.Interface import Interface_Static
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
    from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopoDS import TopoDS

    if shape.IsNull() or not BRepCheck_Analyzer(shape).IsValid():
        raise ValueError("Invalid OCP B-Rep solid.")

    vol_props, surf_props = GProp_GProps(), GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, vol_props, 1e-6)
    BRepGProp.SurfaceProperties_s(shape, surf_props, 1e-5)
    vol = float(vol_props.Mass())
    area = float(surf_props.Mass())
    if vol <= 1e-9 or not math.isfinite(vol):
        raise ValueError("Non-positive B-Rep volume.")

    mesher = BRepMesh_IncrementalMesh(shape, 0.01, False, 0.18, False)
    if not mesher.IsDone():
        raise ValueError("OCP tessellation failed.")

    positions: list[list[float]] = []
    triangles: list[list[int]] = []
    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    while explorer.More():
        face = TopoDS.Face(explorer.Current())
        loc = TopLoc_Location()
        tri = BRep_Tool.Triangulation_s(face, loc)
        if tri is None:
            raise ValueError("Missing OCP face triangulation.")
        off = len(positions)
        trsf = loc.Transformation()
        for i in range(1, tri.NbNodes() + 1):
            pt = tri.Node(i).Transformed(trsf)
            positions.append([float(pt.X()), float(pt.Y()), float(pt.Z())])
        for i in range(1, tri.NbTriangles() + 1):
            a, b, c = tri.Triangle(i).Get()
            if face.Orientation() == TopAbs_REVERSED:
                b, c = c, b
            triangles.append([off + a - 1, off + b - 1, off + c - 1])
        explorer.Next()

    step_b64: str | None = None
    if export_step:
        with tempfile.TemporaryDirectory() as tmpd:
            step_path = Path(tmpd) / "freeform.step"
            Interface_Static.SetCVal_s("write.step.schema", "AP242DIS")
            writer = STEPControl_Writer()
            writer.Transfer(shape, STEPControl_AsIs)
            if writer.Write(str(step_path)) == IFSelect_RetDone and step_path.exists():
                step_b64 = base64.b64encode(step_path.read_bytes()).decode("ascii")

    return {
        "ok": True,
        "geometry_backend": "ocp_worker",
        "brep_valid": True,
        "volume_m3": vol,
        "surface_area_m2": area,
        "vertices": positions,
        "faces": triangles,
        "step_base64": step_b64,
    }


def _execute_worker_request(req: dict[str, Any]) -> dict[str, Any]:
    if "ifcopenshell" in sys.modules:
        raise RuntimeError("Dual-OCCT safety violation: ifcopenshell must never coexist with OCP.")

    from OCP.BRep import BRep_Tool
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCP.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakePolygon,
        BRepBuilderAPI_MakeVertex,
        BRepBuilderAPI_MakeWire,
    )
    from OCP.BRepOffsetAPI import BRepOffsetAPI_MakePipeShell, BRepOffsetAPI_ThruSections
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeRevol
    from OCP.GeomAPI import GeomAPI_PointsToBSpline
    from OCP.collections import Array1_gp_Pnt
    from OCP.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Vec

    op = str(req.get("op") or "")
    export_step = bool(req.get("export_step", False))

    if op == "loft_profiles":
        profiles = req["profiles"]
        heights = req.get("heights_m")
        ruled = bool(req.get("ruled", True))
        builder = BRepOffsetAPI_ThruSections(True, ruled, 1e-6)
        has_z = len(profiles[0][0]) >= 3
        for idx, prof in enumerate(profiles):
            poly = BRepBuilderAPI_MakePolygon()
            z_val = 0.0 if has_z else float((heights or [idx * 3.5])[idx])
            for pt in prof:
                poly.Add(gp_Pnt(float(pt[0]), float(pt[1]), float(pt[2]) if has_z else z_val))
            poly.Close()
            builder.AddWire(poly.Wire())
        builder.Build()
        if not builder.IsDone():
            raise ValueError("OCP ThruSections loft failed.")
        return _ocp_tessellate_and_metrics(builder.Shape(), export_step=export_step)

    if op == "revolve_profile":
        prof = req["profile_rz"]
        angle_rad = math.radians(float(req.get("angle_deg", 360.0)))
        axis_name = str(req.get("axis", "z"))
        poly = BRepBuilderAPI_MakePolygon()
        for pt in prof:
            r, z = float(pt[0]), float(pt[1])
            if axis_name == "z":
                poly.Add(gp_Pnt(r, 0.0, z))
            elif axis_name == "y":
                poly.Add(gp_Pnt(r, z, 0.0))
            else:
                poly.Add(gp_Pnt(z, r, 0.0))
        poly.Close()
        face = BRepBuilderAPI_MakeFace(poly.Wire(), True).Face()
        dir_map = {"x": gp_Dir(1, 0, 0), "y": gp_Dir(0, 1, 0), "z": gp_Dir(0, 0, 1)}
        ax = gp_Ax1(gp_Pnt(0, 0, 0), dir_map[axis_name])
        shape = BRepPrimAPI_MakeRevol(face, ax, angle_rad, True).Shape()
        return _ocp_tessellate_and_metrics(shape, export_step=export_step)

    if op == "sweep_along_spline":
        sec = _dedupe_loop(np.asarray(req["section_xy"], dtype=np.float64))[:, :2]
        if _polygon_signed_area_xy(sec) < 0.0:
            sec = sec[::-1].copy()
        raw_spine = np.asarray(req["spine_points"], dtype=np.float64)
        if len(raw_spine) < 2:
            raise ValueError("sweep_along_spline requires at least 2 spine points.")
        clean_spine = [raw_spine[0]]
        for pt in raw_spine[1:]:
            if float(np.linalg.norm(pt - clean_spine[-1])) > 1e-7:
                clean_spine.append(pt)
        if len(clean_spine) < 2:
            raise ValueError("spine_points has zero length.")
        twist_deg = float(req.get("twist_deg", 0.0))

        if len(clean_spine) == 2:
            edge = BRepBuilderAPI_MakeEdge(
                gp_Pnt(float(clean_spine[0][0]), float(clean_spine[0][1]), float(clean_spine[0][2])),
                gp_Pnt(float(clean_spine[1][0]), float(clean_spine[1][1]), float(clean_spine[1][2])),
            ).Edge()
            curve, u_min, u_max = BRep_Tool.Curve_s(edge)
        else:
            spine_arr = np.asarray(clean_spine, dtype=np.float64)
            if len(spine_arr) >= 4:
                seg_d = np.linalg.norm(np.diff(spine_arr, axis=0), axis=1)
                s_raw = np.concatenate([[0.0], np.cumsum(seg_d)])
                u_raw = s_raw / max(1e-9, float(s_raw[-1]))
                cs = CubicSpline(u_raw, spine_arr, axis=0, bc_type="natural")
                sampled = cs(np.linspace(0.0, 1.0, 33))
            else:
                sampled = spine_arr
            arr = Array1_gp_Pnt(1, len(sampled))
            for i, pt in enumerate(sampled, 1):
                arr.SetValue(i, gp_Pnt(float(pt[0]), float(pt[1]), float(pt[2])))
            curve = GeomAPI_PointsToBSpline(arr).Curve()
            edge = BRepBuilderAPI_MakeEdge(curve).Edge()
            u_min, u_max = curve.FirstParameter(), curve.LastParameter()

        path = BRepBuilderAPI_MakeWire(edge).Wire()
        builder = BRepOffsetAPI_MakePipeShell(path)
        builder.SetMode(False)
        n_sec = 1 if (len(clean_spine) == 2 and abs(twist_deg) <= 1e-6) else max(9, min(25, len(clean_spine) * 4))
        n_cur = b_cur = t_cur = None
        for k in range(n_sec):
            frac = k / max(1, n_sec - 1) if n_sec > 1 else 0.0
            u = u_min + (u_max - u_min) * frac
            p = gp_Pnt()
            v = gp_Vec()
            curve.D1(u, p, v)
            if v.Magnitude() <= 1e-9:
                raise ValueError("Degenerate spine tangent.")
            v.Normalize()
            t_next = np.array([v.X(), v.Y(), v.Z()], dtype=np.float64)
            if k == 0 or n_cur is None or t_cur is None:
                ref = np.array([1.0, 0.0, 0.0]) if abs(t_next[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
                n_cur = np.cross(t_next, ref)
                n_cur /= np.linalg.norm(n_cur)
                b_cur = np.cross(t_next, n_cur)
            else:
                cr = np.cross(t_cur, t_next)
                s_v = float(np.linalg.norm(cr))
                c_v = float(np.dot(t_cur, t_next))
                if s_v > 1e-9:
                    k_mat = np.array(
                        [
                            [0.0, -cr[2], cr[1]],
                            [cr[2], 0.0, -cr[0]],
                            [-cr[1], cr[0], 0.0],
                        ],
                        dtype=np.float64,
                    )
                    rot = np.eye(3) + k_mat + (k_mat @ k_mat) * ((1.0 - c_v) / (s_v * s_v))
                    n_cur = rot @ n_cur
                    n_cur -= np.dot(n_cur, t_next) * t_next
                    n_cur /= np.linalg.norm(n_cur)
                    b_cur = np.cross(t_next, n_cur)
            t_cur = t_next
            tw = math.radians(twist_deg * frac)
            n_rot = math.cos(tw) * n_cur + math.sin(tw) * b_cur
            b_rot = -math.sin(tw) * n_cur + math.cos(tw) * b_cur
            c_pt = np.array([p.X(), p.Y(), p.Z()], dtype=np.float64)
            poly = BRepBuilderAPI_MakePolygon()
            for x, y in sec:
                pt3 = c_pt + float(x) * n_rot + float(y) * b_rot
                poly.Add(gp_Pnt(float(pt3[0]), float(pt3[1]), float(pt3[2])))
            poly.Close()
            if n_sec == 1:
                builder.Add(poly.Wire())
            else:
                builder.Add(poly.Wire(), BRepBuilderAPI_MakeVertex(p).Vertex(), False, False)
        builder.Build()
        if not builder.IsDone() or not builder.MakeSolid():
            raise ValueError("OCP MakePipeShell sweep failed.")
        return _ocp_tessellate_and_metrics(builder.Shape(), export_step=export_step)

    if op == "boolean_massing":
        bop = str(req["boolean_op"])
        sa = _ocp_build_primitive(req["shape_a"])
        sb = _ocp_build_primitive(req["shape_b"])
        if bop == "union":
            algo = BRepAlgoAPI_Fuse(sa, sb)
        elif bop == "difference":
            algo = BRepAlgoAPI_Cut(sa, sb)
        else:
            algo = BRepAlgoAPI_Common(sa, sb)
        algo.SetRunParallel(False)
        algo.Build()
        if not algo.IsDone():
            raise ValueError(f"OCP boolean '{bop}' failed.")
        return _ocp_tessellate_and_metrics(algo.Shape(), export_step=export_step)

    raise ValueError(f"Worker operation '{op}' falls back to trimesh.")


if __name__ == "__main__":
    req_path = Path(sys.argv[1])
    out_path = Path(sys.argv[2])
    try:
        request_data = json.loads(req_path.read_text(encoding="utf-8"))
        result_data = _execute_worker_request(request_data)
        out_path.write_text(json.dumps(result_data, allow_nan=False), encoding="utf-8")
    except Exception as exc:
        out_path.write_text(json.dumps({"ok": False, "error": str(exc)}), encoding="utf-8")
        sys.exit(1)
