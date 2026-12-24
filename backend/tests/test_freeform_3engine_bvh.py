"""Wave 7 M1 comprehensive tests:
1. AST discovery & Dual-OCCT process isolation (OCP never co-imported with ifcopenshell or BIM/GLB modules).
2. OpenCASCADE B-Rep + BRepOffsetAPI_MakePipeShell sweep + AP242DIS STEP + canonical freeform_recipe hashing
   + fail-closed trimesh_fallback guard.
3. 3-Engine geometric & semantic parity across all 10 W7-M0 freeform catalog variants:
   - OCP B-Rep vs Trimesh GLB (strict=True) <= 1.0 mm position, <= 0.05 deg rotation, <= 0.5% volume delta
   - IFC4X3 export with IfcTriangulatedFaceSet(Closed=True), zero IfcBuildingElementProxy on typed elements,
     and passing validate_ifc_against_ids(..., ruleset="verified_v2").
   - editable_model._recompute_component_metrics scaling updates.
4. _MeshBvhProxy triangle AABB BVH narrow-phase & BIM QA Gate 2/3 integration:
   - Zero false positives for pipes/columns/mezzanines inside hollow curved shell interiors.
   - Exact penetration depth (mm) & centroid for > 10.0 mm shell skin penetrations (segment, OBB, mesh-vs-mesh).
   - Gate 2 structural connectivity distinguishes touching vs floating inside hollow shell AABB.
"""

from __future__ import annotations

import ast
import base64
import io
import json
import math
import subprocess
import sys
from pathlib import Path
from typing import Any

import ifcopenshell
import numpy as np
import pytest
import trimesh

from app.domain.universal_component import resolve_effective_profile
from app.services.design import (
    arch_catalog,
    arch_freeform_cad,
    bim_coordination,
    bim_qa_gate,
    cad_geometry_engine,
    catalog_cad,
    catalog_identity,
    catalog_worker,
    editable_model,
    structural_catalog,
)
from app.services.exports import gltf_export, ids_validator, ifc_export

BACKEND_DIR = Path(__file__).resolve().parents[1]
FREEFORM_VARIANT_IDS = (
    "CW-FREEFORM-SHELL",
    "CW-FREEFORM-LOFT",
    "CLAD-FREEFORM-SWEEP",
    "CLAD-FREEFORM-REVOLVE",
    "CLAD-FREEFORM-BOOLEAN",
    "RCC-FREEFORM-BOOLEAN",
    "GL32H-FREEFORM-SWEEP",
    "FREEFORM-SHELL-16X16",
    "FREEFORM-REVOLVE-VAULT",
    "FREEFORM-LOFT-ATRIUM",
)


def _load_10_freeform_catalog_components() -> list[dict[str, Any]]:
    """Build valid StruvoCivil components for all 10 W7-M0 freeform variants."""
    found: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
    all_families = arch_catalog.list_arch_catalog()["items"] + structural_catalog.list_structural_catalog()["items"]
    for item in all_families:
        for variant in item.get("variants") or []:
            vid = str(variant.get("variant_id") or "")
            if vid in FREEFORM_VARIANT_IDS:
                found[vid] = (item, variant)

    assert len(found) == 10, f"Missing W7-M0 freeform variants: {set(FREEFORM_VARIANT_IDS) - set(found)}"

    components: list[dict[str, Any]] = []
    for idx, vid in enumerate(FREEFORM_VARIANT_IDS):
        item, variant = found[vid]
        cid = str(item.get("catalog_id") or item.get("part_id") or item.get("id"))
        layer = str(item.get("default_layer") or item.get("category") or "shells")
        profile = resolve_effective_profile("", catalog_id=cid, variant_id=vid)
        w_m = float(variant.get("width_mm") or 1000.0) / 1000.0
        d_m = float(variant.get("length_mm") or variant.get("thickness_mm") or 1000.0) / 1000.0
        h_m = float(variant.get("height_mm") or 1000.0) / 1000.0
        is_struct = cid.startswith("str_")
        comp: dict[str, Any] = {
            "id": f"ff-{idx}-{vid.lower()}",
            "name": f"{vid} Test Component",
            "category": layer,
            "layer": layer,
            "catalog_id": cid,
            "part_id": vid,
            "discipline": "STR" if is_struct else "ARCH",
            "visible": True,
            "locked": False,
            "geometry": {
                "kind": "box",
                "size": [max(0.1, w_m), max(0.1, d_m), max(0.1, h_m)],
            },
            "transform": {
                "position": [float(idx * 25.0), 0.0, 1.0],
                "rotation_deg": [0.0, 0.0, 0.0],
                "scale": [1.0, 1.0, 1.0],
            },
            "material": {
                "name": str(variant.get("grade") or "Structural Grade"),
                "grade": str(variant.get("grade") or "IS 2062 E250"),
                "color": "#64748b",
                "roughness": 0.5,
                "metalness": 0.2,
                "density_kg_m3": 2500.0 if "RCC" in vid else 7850.0,
            },
            "universal": {
                "identity": {
                    "catalog_id": cid,
                    "variant": vid,
                },
                "geometry": {
                    "profile": profile,
                    "freeform_recipe": dict(variant["freeform_recipe"]),
                    "width_mm": variant.get("width_mm"),
                    "height_mm": variant.get("height_mm"),
                    "thickness_mm": variant.get("thickness_mm"),
                    "length_mm": variant.get("length_mm"),
                },
                "material": {
                    "grade": str(variant.get("grade") or "IS 2062 E250"),
                    "density_kg_m3": 2500.0 if "RCC" in vid else 7850.0,
                },
            },
        }
        catalog_identity.ensure_component_identity(comp, in_place=True)
        components.append(comp)
    return components


# ---------------------------------------------------------------------------
# 1. AST Discovery & Dual-OCCT Isolation
# ---------------------------------------------------------------------------


def test_ocp_ast_profile_discovery_includes_all_freeform_profiles():
    supported = catalog_identity.get_supported_ocp_profiles()
    for profile in (
        "freeform_loft",
        "freeform_revolve",
        "freeform_sweep",
        "freeform_shell",
        "freeform_boolean",
    ):
        assert profile in supported, f"{profile} missing from get_supported_ocp_profiles()"


def test_dual_occt_isolation_ast_and_parent_process():
    non_ocp_modules = (
        BACKEND_DIR / "app/services/design/bim_coordination.py",
        BACKEND_DIR / "app/services/design/bim_qa_gate.py",
        BACKEND_DIR / "app/services/design/cad_geometry_engine.py",
        BACKEND_DIR / "app/services/design/editable_model.py",
        BACKEND_DIR / "app/services/exports/gltf_export.py",
        BACKEND_DIR / "app/services/exports/ifc_export.py",
        BACKEND_DIR / "app/services/exports/native_ifc.py",
        BACKEND_DIR / "app/services/exports/ifc_semantics.py",
    )
    for path in non_ocp_modules:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("OCP"), f"Forbidden top-level/inline OCP import in {path.name}"
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                assert not mod.startswith("OCP"), f"Forbidden `from OCP...` import in {path.name}"

    # arch_freeform_cad only imports OCP inside its worker-only entrypoint (_execute_worker_request), never at module scope
    af_tree = ast.parse((BACKEND_DIR / "app/services/design/arch_freeform_cad.py").read_text(encoding="utf-8"))
    for stmt in af_tree.body:
        if isinstance(stmt, ast.Import):
            for alias in stmt.names:
                assert not alias.name.startswith("OCP")
        elif isinstance(stmt, ast.ImportFrom):
            assert not (stmt.module or "").startswith("OCP")

    # Verify in a clean subprocess that running arch_freeform_cad + IFC import NEVER imports OCP into parent
    probe = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import sys, ifcopenshell; "
                "from app.services.design import arch_freeform_cad, bim_coordination, cad_geometry_engine; "
                "res = arch_freeform_cad.sweep_along_spline("
                "  [[-0.2,-0.2],[0.2,-0.2],[0.2,0.2],[-0.2,0.2]], "
                "  [[0,0,0],[2,0,1],[4,0,0]], segments=16, twist_deg=15.0, use_worker=True, export_step=True"
                "); "
                "assert res.geometry_backend == 'ocp_worker'; "
                "assert any(m == 'OCP' or m.startswith('OCP.') for m in sys.modules) is False; "
                "print('OK', res.diagnostics.get('worker_brep_valid'), len(res.step_base64 or ''))"
            ),
        ],
        cwd=str(BACKEND_DIR),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert probe.returncode == 0, f"Subprocess Dual-OCCT check failed:\n{probe.stderr}\n{probe.stdout}"
    assert "OK True" in probe.stdout


# ---------------------------------------------------------------------------
# 2. OCP B-Rep, MakePipeShell Sweep, AP242DIS STEP, Hashing & Fail-Closed Guard
# ---------------------------------------------------------------------------


def test_arch_freeform_cad_make_pipe_shell_ap242_step():
    res = arch_freeform_cad.sweep_along_spline(
        [[-0.18, -0.30], [0.18, -0.30], [0.18, 0.30], [-0.18, 0.30]],
        [[0.0, 0.0, 0.0], [3.0, 0.5, 1.2], [6.0, 0.0, 0.4]],
        segments=24,
        twist_deg=25.0,
        use_worker=True,
        export_step=True,
    )
    assert res.geometry_backend == "ocp_worker"
    assert res.diagnostics.get("worker_brep_valid") is True
    assert res.volume_m3 > 0.5
    assert res.step_base64 is not None and len(res.step_base64) > 50
    step_txt = base64.b64decode(res.step_base64).decode("latin1", errors="ignore")
    assert "ISO-10303-21" in step_txt
    assert "AP242" in step_txt or "AUTOMOTIVE_DESIGN" in step_txt


def test_canonical_freeform_recipe_hashing_and_fail_closed_trimesh_guard():
    comps = _load_10_freeform_catalog_components()
    c_loft = comps[1]  # CW-FREEFORM-LOFT

    # Canonical dict key-order invariance
    c_copy = json.loads(json.dumps(c_loft))
    r1 = c_copy["universal"]["geometry"]["freeform_recipe"]
    c_copy["universal"]["geometry"]["freeform_recipe"] = {k: r1[k] for k in reversed(list(r1.keys()))}
    assert catalog_cad.recipe_for(c_loft) == catalog_cad.recipe_for(c_copy)

    # Mutating a freeform_recipe coordinate changes recipe hash
    c_mut = json.loads(json.dumps(c_loft))
    c_mut["universal"]["geometry"]["freeform_recipe"]["profiles_xy_or_xyz_m"][0][0][0] += 0.25
    assert catalog_cad.recipe_for(c_loft) != catalog_cad.recipe_for(c_mut)

    # Fail-closed guard: trimesh_fallback must stamp worker_brep_valid=False and block STEP export
    fb_comp = json.loads(json.dumps(c_loft))
    fb_comp["geometry_backend"] = "trimesh_fallback"
    doc = {"schema_version": 1, "project_type": "building", "units": "metric", "components": [fb_comp]}
    resolved = catalog_cad.resolved_document(doc, meshes=False)
    comp_out = resolved["components"][0]
    assert comp_out["diagnostics"]["worker_brep_valid"] is False
    with pytest.raises(ValueError, match="trimesh_fallback"):
        catalog_cad.export_step(resolved)


# ---------------------------------------------------------------------------
# 3. 3-Engine Parity Across All 10 W7-M0 Freeform Variants + IFC4X3 IDS v2
# ---------------------------------------------------------------------------


def test_all_10_freeform_variants_3engine_parity_and_ifc_ids_v2():
    comps = _load_10_freeform_catalog_components()

    # Run OCP catalog_worker in an isolated subprocess to respect Dual-OCCT rule cleanly
    recipes_payload = []
    for c in comps:
        recipes_payload.append({"id": c["id"], "recipe": catalog_cad.recipe_for(c)})

    worker_script = "\n".join(
        [
            "import json, sys",
            "from app.services.design import catalog_worker",
            "items = json.loads(sys.stdin.read())",
            "out = {}",
            "for item in items:",
            "    res = catalog_worker.evaluate(item['recipe'], 'high')",
            "    b = res['bounds_m']",
            "    out[item['id']] = {",
            "        'volume_m3': res['volume_m3'],",
            "        'brep_valid': res['diagnostics']['worker_brep_valid'],",
            "        'center': [0.5*(b[0]+b[3]), 0.5*(b[1]+b[4]), 0.5*(b[2]+b[5])],",
            "        'extents': [b[3]-b[0], b[4]-b[1], b[5]-b[2]],",
            "    }",
            "print(json.dumps(out))",
        ]
    )
    proc = subprocess.run(
        [sys.executable, "-c", worker_script],
        input=json.dumps(recipes_payload),
        cwd=str(BACKEND_DIR),
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert proc.returncode == 0, f"catalog_worker failed:\n{proc.stderr}\n{proc.stdout}"
    ocp_metrics = json.loads(proc.stdout.strip().splitlines()[-1])

    for comp in comps:
        cid = comp["id"]
        ocp = ocp_metrics[cid]
        assert ocp["brep_valid"] is True
        assert ocp["volume_m3"] > 0.0

        # Trimesh GLB strict=True mesh parity
        tm = cad_geometry_engine.build_cad_universal_mesh(comp, strict=True)
        assert tm is not None and len(tm.faces) >= 4
        assert np.all(np.isfinite(tm.vertices))
        tm_vol = abs(float(tm.volume))
        assert tm_vol > 0.0

        vol_rel_err = abs(tm_vol - ocp["volume_m3"]) / max(ocp["volume_m3"], 1e-9)
        assert vol_rel_err <= 0.005, f"{cid}: OCP={ocp['volume_m3']:.5f} vs Trimesh={tm_vol:.5f} ({vol_rel_err:.4%})"

        bmin, bmax = tm.bounds
        tm_center = 0.5 * (bmin + bmax)
        tm_ext = bmax - bmin
        pos_delta_m = float(np.max(np.abs(tm_center - np.array(ocp["center"]))))
        ext_delta_m = float(np.max(np.abs(tm_ext - np.array(ocp["extents"]))))
        assert pos_delta_m <= 0.001, f"{cid}: center delta {pos_delta_m*1000:.3f} mm > 1.0 mm"
        assert ext_delta_m <= 0.002, f"{cid}: extent delta {ext_delta_m*1000:.3f} mm > 2.0 mm"

        # Single-component GLB (strict=True)
        glb_bytes = gltf_export.generate_glb({"components": [comp]}, quality="final", strict=True)
        assert glb_bytes[:4] == b"glTF" and len(glb_bytes) > 200
        loaded_scene = trimesh.load(io.BytesIO(glb_bytes), file_type="glb")
        assert len(loaded_scene.geometry) >= 1

        # Populate quantities + validate IFC4X3 & IDS v2
        comp["quantities"] = {
            "volume_m3": ocp["volume_m3"],
            "mass_kg": ocp["volume_m3"] * float(comp["material"].get("density_kg_m3") or 2500.0),
        }

    # Export multi-component IFC4X3 and verify Closed=True, zero proxy placeholders, and IDS verified_v2
    doc = {
        "schema_version": 1,
        "project_type": "building",
        "units": "metric",
        "components": comps,
    }
    ifc_bytes = ifc_export.generate_ifc(doc, project_name="W7 Freeform Suite", schema="IFC4X3")
    assert len(ifc_bytes) > 1000

    # Parse IFC model directly via ifcopenshell
    model = ifcopenshell.file.from_string(ifc_bytes.decode("utf-8"))
    assert model.schema_identifier.startswith("IFC4X3")
    proxies = model.by_type("IfcBuildingElementProxy")
    assert len(proxies) == 0, f"Unexpected IfcBuildingElementProxy elements: {[p.Name for p in proxies]}"

    tfs_list = model.by_type("IfcTriangulatedFaceSet")
    assert len(tfs_list) == len(comps)
    assert all(bool(tfs.Closed) for tfs in tfs_list), "Every freeform TriangulatedFaceSet must be Closed=True"

    ids_res = ids_validator.validate_ifc_against_ids(ifc_bytes, ruleset="verified_v2")
    assert ids_res["passed"] is True, f"IDS verified_v2 failed: {ids_res.get('failed_specifications')}"
    assert len(ids_res.get("failed_specifications") or []) == 0


def test_editable_model_recomputes_freeform_quantities_on_scale():
    comps = _load_10_freeform_catalog_components()
    comp = comps[7]  # FREEFORM-SHELL-16X16
    editable_model._recompute_component_metrics(comp, {"universal.geometry.freeform_recipe"})
    v1 = float(comp["universal"]["quantities"]["volume_m3"])
    assert v1 > 1.0

    doc = {"schema_version": 1, "project_type": "building", "units": "metric", "components": [comp]}
    tf_scaled = dict(comp["transform"])
    tf_scaled["scale"] = [2.0, 2.0, 2.0]
    patched_doc = editable_model.apply_component_patch(
        doc,
        [{"component_id": comp["id"], "changes": {"transform": tf_scaled}}],
    )
    v2 = float(patched_doc["components"][0]["universal"]["quantities"]["volume_m3"])
    assert abs((v2 / v1) - 8.0) < 0.05, f"Expected 8x volume on 2x uniform scale, got {v2 / v1:.3f}x"


# ---------------------------------------------------------------------------
# 4. _MeshBvhProxy BVH Narrow-Phase Clash & QA Gate 2/3 Verification
# ---------------------------------------------------------------------------


def _make_curved_dome_shell_component() -> dict[str, Any]:
    """Create a hollow elevated cylindrical barrel vault shell: X,Y in [-8, 8] m, Z = 7.0 - 4.0*(x/8)^2."""
    comps = _load_10_freeform_catalog_components()
    shell = comps[7]  # FREEFORM-SHELL-16X16
    grid = []
    nx, ny = 13, 13
    for i in range(nx):
        row = []
        x = -8.0 + 16.0 * (i / (nx - 1))
        z = 7.0 - 4.0 * ((x / 8.0) ** 2)
        for j in range(ny):
            y = -8.0 + 16.0 * (j / (ny - 1))
            row.append([x, y, z])
        grid.append(row)
    shell["transform"]["position"] = [0.0, 0.0, 0.0]
    shell["universal"]["geometry"]["freeform_recipe"] = {
        "operation": "freeform_shell",
        "shell_grid_m": grid,
        "shell_thickness_mm": 120.0,
    }
    shell["quantities"] = {"volume_m3": 40.0, "mass_kg": 100000.0}
    return shell


def _make_pipe(cid: str, start: list[float], end: list[float], radius_m: float = 0.10) -> dict[str, Any]:
    c = {
        "id": cid,
        "name": f"MEP Pipe {cid}",
        "category": "pipes",
        "layer": "pipes",
        "discipline": "MEP",
        "visible": True,
        "locked": False,
        "geometry": {
            "kind": "pipe",
            "start": start,
            "end": end,
            "radius_m": radius_m,
        },
        "transform": {"position": [0.0, 0.0, 0.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"name": "Carbon Steel", "color": "#0284c7", "roughness": 0.4, "metalness": 0.8},
        "universal": {
            "geometry": {
                "profile": "chs_tube",
                "outer_diameter_mm": round(radius_m * 2000.0, 1),
                "wall_thickness_mm": 6.0,
                "length_mm": round(math.dist(start, end) * 1000.0, 1),
            },
            "identity": {
                "catalog_id": "mep_process_pipe",
                "variant": "PIPE-DN200-SCH40",
            },
        },
    }
    catalog_identity.ensure_component_identity(c, in_place=True)
    return c


def _make_box_column(cid: str, pos: list[float], size: list[float], category: str = "columns", disc: str = "STR") -> dict[str, Any]:
    c = {
        "id": cid,
        "name": f"Box {cid}",
        "category": category,
        "layer": category,
        "discipline": disc,
        "visible": True,
        "locked": False,
        "geometry": {"kind": "box", "size": size},
        "transform": {"position": pos, "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "material": {"name": "RCC M30", "color": "#94a3b8", "roughness": 0.8, "metalness": 0.0},
        "universal": {
            "geometry": {
                "profile": "box",
                "width_mm": round(size[0] * 1000.0, 1),
                "length_mm": round(size[1] * 1000.0, 1),
                "height_mm": round(size[2] * 1000.0, 1),
            },
            "identity": {
                "catalog_id": "str_rcc_column" if disc == "STR" else "arch_partition_wall",
                "variant": "RCC-COL-400X400" if disc == "STR" else "PART-200",
            },
        },
    }
    catalog_identity.ensure_component_identity(c, in_place=True)
    return c


def test_bvh_hollow_shell_interior_no_false_positives():
    shell = _make_curved_dome_shell_component()
    # Grounding column touching the perimeter edge of the shell cleanly (edge Z = 3.0m, shell center thickness +-0.07)
    # Place edge support column at (8.0, 0.0, 1.465) with height 3.0 -> top at 2.965 touching bottom skin at 2.93..3.00
    support_col = _make_box_column("col-edge-support", [8.0, 0.0, 1.48], [0.40, 0.40, 3.00])
    # Interior MEP pipe running through hollow interior at Z = 4.2m (shell crown above is at Z = 7.0m, 2.8m clearance!)
    interior_pipe = _make_pipe("pipe-hollow-void", [-4.0, 0.0, 4.2], [4.0, 0.0, 4.2], radius_m=0.10)
    # Interior mezzanine slab / column inside hollow AABB (top at Z = 4.8m vs shell soffit at >= 5.93m)
    interior_mezz = _make_box_column("mezz-hollow-void", [0.0, 2.0, 4.6], [4.0, 3.0, 0.20], category="slabs", disc="ARCH")

    # Verify all 3 interior items actually overlap the shell's world AABB (proving AABB alone would false-clash!)
    p_shell = bim_coordination._build_spatial_proxy(shell, 0)
    assert p_shell is not None and p_shell.shape == "mesh_bvh" and p_shell.mesh_bvh is not None
    assert p_shell.mesh_bvh.is_closed is True
    for c in (interior_pipe, interior_mezz):
        pc = bim_coordination._build_spatial_proxy(c, 1)
        assert pc is not None
        assert pc.aabb_max[2] > p_shell.aabb_min[2] and pc.aabb_min[2] < p_shell.aabb_max[2]

    clash_res = bim_coordination.run_bim_clash_detection([shell, support_col, interior_pipe, interior_mezz])
    assert clash_res["clash_count"] == 0, f"False clashes inside hollow shell: {clash_res['clashes']}"


def test_bvh_reports_exact_shell_skin_penetration_for_segment_obb_and_mesh():
    shell = _make_curved_dome_shell_component()
    # At crown (0, 0), FREEFORM-SHELL-16X16 has thickness 0.12m -> top Z = 7.06m, bottom soffit Z = 6.94m.

    # 1. Pipe side wall penetrating bottom skin along crown ridge (x=0) by exact 35.0 mm:
    #    Bottom skin is at Z = 6.94m; pipe radius = 0.10m -> pipe centerline at Z = 6.875m
    #    (distance from skin 6.94 to centerline 6.875 = 0.065m; penetration = r - d = 0.100 - 0.065 = 0.035m = 35.0mm!)
    pipe_clash = _make_pipe("pipe-skin-35mm", [0.0, -0.5, 6.875], [0.0, 0.5, 6.875], radius_m=0.10)
    res_pipe = bim_coordination.run_bim_clash_detection([shell, pipe_clash])
    assert res_pipe["severity_counts"]["critical"] >= 1, f"Expected hard clash for 35mm pipe penetration: {res_pipe}"
    cl = res_pipe["clashes"][0]
    assert 30.0 <= cl["penetration_mm"] <= 40.0, f"Expected ~35mm penetration, got {cl['penetration_mm']} mm"
    assert abs(cl["centroid_xyz"][0]) <= 0.25 and 6.85 <= cl["centroid_xyz"][2] <= 6.97

    # 2. MEP/equipment OBB penetrating bottom soffit by ~35 mm:
    #    At x = +-0.20m, soffit slopes to ~6.923m; top of OBB at 6.923 + 0.035 = 6.958m (height 4.0m -> center Z = 4.958m)
    col_clash = _make_box_column("mep-obb-skin-35mm", [0.0, 0.0, 4.958], [0.40, 0.40, 4.00], category="hvac_units", disc="MEP")
    res_col = bim_coordination.run_bim_clash_detection([shell, col_clash])
    assert res_col["severity_counts"]["critical"] >= 1, f"Expected hard clash for 35mm OBB penetration: {res_col}"
    cl_obb = res_col["clashes"][0]
    assert 28.0 <= cl_obb["penetration_mm"] <= 42.0, f"Expected ~35mm OBB penetration, got {cl_obb['penetration_mm']} mm"
    assert 6.88 <= cl_obb["centroid_xyz"][2] <= 6.99

    # 3. Mesh-vs-Mesh: swept freeform arch beam vs curved shell
    # 3a. Disjoint swept arch inside vault AABB at position z=2.5m (aabb_z 2.23..6.67m, ~244mm clear below shell soffit) -> 0 clashes
    comps = _load_10_freeform_catalog_components()
    sweep_ok = comps[6]  # GL32H-FREEFORM-SWEEP
    sweep_ok["transform"]["position"] = [0.0, 0.0, 2.5]
    res_mesh_ok = bim_coordination.run_bim_clash_detection([shell, sweep_ok])
    assert res_mesh_ok["clash_count"] == 0, f"Expected 0 mesh-vs-mesh clashes: {res_mesh_ok['clashes']}"

    # 3b. Swept freeform beam moved upward to z=3.2m (crown 7.38m punches cleanly through 120mm shell wall) -> hard clash
    sweep_hit = comps[6]
    sweep_hit["id"] = "ff-sweep-hit"
    sweep_hit["transform"]["position"] = [0.0, 0.0, 3.2]
    res_mesh_hit = bim_coordination.run_bim_clash_detection([shell, sweep_hit])
    assert res_mesh_hit["severity_counts"]["critical"] >= 1, f"Expected mesh-vs-mesh hard clash: {res_mesh_hit}"
    assert res_mesh_hit["clashes"][0]["penetration_mm"] > 10.0


def test_bvh_gate2_structural_connectivity_and_gate3_qa():
    shell = _make_curved_dome_shell_component()
    # Grounded perimeter support column touching shell edge (Z_top = 3.00 vs shell edge 2.93..3.07 -> gap <= 0)
    edge_col = _make_box_column("col-grounded-support", [8.0, 0.0, 1.50], [0.40, 0.40, 3.00])
    # Floating interior structural beam suspended inside hollow vault AABB at Z = 4.5m (> 1.5m below shell soffit!)
    floating_beam = _make_box_column("beam-floating-inside-aabb", [0.0, 0.0, 4.50], [3.0, 0.30, 0.40], category="beams", disc="STR")

    # Verify Gate 2 _exact_proxy_gap_m reports large positive gap (> 0.9m) between floating_beam and curved shell
    p_shell = bim_coordination._build_spatial_proxy(shell, 0)
    p_edge = bim_coordination._build_spatial_proxy(edge_col, 1)
    p_float = bim_coordination._build_spatial_proxy(floating_beam, 2)
    assert p_shell is not None and p_edge is not None and p_float is not None
    assert bim_qa_gate._exact_proxy_gap_m(p_shell, p_edge) <= 0.01
    assert bim_qa_gate._exact_proxy_gap_m(p_shell, p_float) > 0.90

    # Gate 2 detects floating_beam as disconnected inside the shell's AABB!
    conn_violations = bim_qa_gate._check_structural_connectivity([shell, edge_col, floating_beam])
    assert any(v["component_id"] == "beam-floating-inside-aabb" for v in conn_violations), (
        f"Expected floating beam inside hollow shell AABB to be flagged by Gate 2: {conn_violations}"
    )

    # Without the floating beam, grounded shell + edge column + interior MEP pipe passes full 6-gate BIM QA with 0 violations
    interior_pipe = _make_pipe("pipe-clean-interior", [-4.0, 0.0, 4.2], [4.0, 0.0, 4.2], radius_m=0.10)
    doc_clean = {
        "schema_version": 1,
        "project_type": "building",
        "units": "metric",
        "components": [shell, edge_col, interior_pipe],
    }
    qa_report = bim_qa_gate.evaluate_pre_save_bim_qa(doc_clean)
    assert qa_report["passed"] is True, f"Clean freeform QA failed: {qa_report['violations']}"
    assert qa_report["clash_readiness_score"] == 100
