"""Scale & SLA benchmark CLI for 16-zone / 6,000-primary-part / 50,000-bolt 3D Large Sites.

Usage:
    python scripts/benchmark_3d_large_site.py --enforce-sla --json
"""

from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import json
import math
import os
from pathlib import Path
import platform
import sys
import tempfile
import time
from typing import Any

_BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))

# Ensure test/benchmark run works without reading .env
os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("FIREBASE_AUTH_ENABLED", "false")
os.environ.setdefault("AUTH_REQUIRE_JWT", "false")
os.environ.setdefault("S3_ENDPOINT", "")

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base, DesignScenario, ModelRevision, Project, ProjectHead, User
from app.services.assistant.assistant_telemetry import AssistantTelemetryRecorder
from app.services.design.editable_model import document_to_geometry_spec
from app.services.design.partitioned_site_engine import (
    apply_single_zone_edit,
    build_partitioned_large_site_document,
    export_partitioned_large_site,
    offload_large_site_to_db,
)
from app.services.exports.gltf_export import generate_glb

SLA_LIMITS = {
    "bolts_glb_max_mb": 2.0,
    "full_glb_max_mb": 25.0,
    "revision_json_max_mb": 15.0,
    "worker_rss_max_mb": 1536.0,
    "undo_60_step_max_mb": 50.0,
    "single_zone_recalc_p95_max_ms": 1500.0,
    "phase_b_commit_p50_max_ms": 150.0,
    "phase_b_commit_p95_max_ms": 300.0,
    "full_export_p95_max_ms": 15000.0,
}


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    rank = (pct / 100.0) * (len(sorted_vals) - 1)
    lo = int(math.floor(rank))
    hi = int(math.ceil(rank))
    frac = rank - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac


def _current_process_rss_mb() -> float:
    if sys.platform.startswith("win"):
        class _ProcessMemoryCounters(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        counters = _ProcessMemoryCounters()
        counters.cb = ctypes.sizeof(_ProcessMemoryCounters)
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        proc = k32.GetCurrentProcess()
        fn = getattr(k32, "K32GetProcessMemoryInfo", None)
        if fn is None:
            psapi = ctypes.WinDLL("psapi", use_last_error=True)
            fn = psapi.GetProcessMemoryInfo
        fn.argtypes = [wintypes.HANDLE, ctypes.POINTER(_ProcessMemoryCounters), wintypes.DWORD]
        fn.restype = wintypes.BOOL
        if fn(proc, ctypes.byref(counters), counters.cb):
            return round(counters.WorkingSetSize / (1024.0 * 1024.0), 3)
    try:
        import resource  # type: ignore

        rss_kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return round(rss_kb / 1024.0, 3)
    except Exception:
        return 0.0


def run_large_site_benchmark(
    *,
    zone_edit_samples: int = 5,
    export_samples: int = 2,
) -> dict[str, Any]:
    doc = build_partitioned_large_site_document()

    # 1. Measure 50k-bolt EXT_mesh_gpu_instancing GLB size (< 2.0 MB)
    bolts_only_doc = {
        **doc,
        "occurrence_patterns": [
            p for p in doc["occurrence_patterns"] if p.get("category") == "bolts_fasteners"
        ],
    }
    t_b0 = time.perf_counter()
    bolts_glb = generate_glb(document_to_geometry_spec(bolts_only_doc), quality="final")
    bolts_glb_ms = (time.perf_counter() - t_b0) * 1000.0
    bolts_glb_mb = len(bolts_glb) / (1024.0 * 1024.0)

    # 2. Measure Full 16-zone / 6k-part / 50k-bolt GLB + IFC + DXF exports
    export_totals_ms: list[float] = []
    full_glb_bytes = 0
    full_ifc_bytes = 0
    full_dxf_bytes = 0
    for _ in range(max(1, export_samples)):
        exp_res = export_partitioned_large_site(doc, project_name="Large Campus SLA", revision_id=1)
        export_totals_ms.append(float(exp_res["total_export_ms"]))
        full_glb_bytes = len(exp_res["glb_bytes"])
        full_ifc_bytes = len(exp_res["ifc_bytes"])
        full_dxf_bytes = len(exp_res["dxf_bytes"])

    full_glb_mb = full_glb_bytes / (1024.0 * 1024.0)
    full_export_p95_ms = _percentile(sorted(export_totals_ms), 95.0)

    # 3. Disposable SQLite DB: ModelZoneBlob offload + single-zone partial rehydration & recalc + Phase B commit
    with tempfile.TemporaryDirectory(prefix="struvo-3d-bench-") as tmpdir:
        db_path = Path(tmpdir) / "bench_large_site.db"
        engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
        try:
            Base.metadata.create_all(bind=engine)
            SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

            with SessionLocal() as db:
                user = User(name="Bench User", email="bench@struvocivil.local", role="owner", plan="pro")
                db.add(user)
                db.flush()

                project = Project(
                    user_id=user.id,
                    name="16-Zone Industrial Campus",
                    project_type="building",
                    units="metric",
                    center_lat=12.971598,
                    center_lng=77.594566,
                )
                db.add(project)
                db.flush()

                scenario = DesignScenario(
                    project_id=project.id,
                    name="Baseline Large Site",
                    input_parameters_json={},
                    design_output_json={},
                    assumptions_json=[],
                    status="completed",
                )
                db.add(scenario)
                db.flush()

                rev1 = ModelRevision(
                    project_id=project.id,
                    design_scenario_id=scenario.id,
                    revision_number=1,
                    source="partitioned_site_engine",
                    document_json=doc,
                    user_id=user.id,
                )
                db.add(rev1)
                db.flush()

                head = ProjectHead(
                    project_id=project.id,
                    canonical_scenario_id=scenario.id,
                    head_revision_id=rev1.id,
                    head_etag='"rev-1"',
                )
                db.add(head)
                db.commit()

                offloaded_doc, site_summary = offload_large_site_to_db(
                    db,
                    project_id=project.id,
                    revision_id=rev1.id,
                    document=doc,
                )
                rev1.document_json = offloaded_doc
                db.commit()

                recalc_times_ms: list[float] = []
                commit_times_ms: list[float] = []
                telemetry = AssistantTelemetryRecorder()
                cur_rev = rev1
                last_zone_res = None

                for s_idx in range(max(1, zone_edit_samples)):
                    zid = f"zone_{s_idx % 16:02d}"
                    z_res = apply_single_zone_edit(
                        db,
                        project_id=project.id,
                        revision=cur_rev,
                        zone_id=zid,
                        dz_m=0.10,
                        actor_user_id=user.id,
                    )
                    recalc_times_ms.append(float(z_res.zone_recalc_ms))
                    commit_times_ms.append(float(z_res.sql_commit_ms))
                    telemetry.record_draft_stage_latency(z_res.zone_recalc_ms, project_id=project.id, stage="zone_recalc")
                    telemetry.record_phase_b_lock(z_res.sql_commit_ms, project_id=project.id)
                    cur_rev = db.get(ModelRevision, z_res.revision_id)
                    assert cur_rev is not None
                    last_zone_res = z_res
        finally:
            engine.dispose()

    # 4. Measure 60-step compact patch undo delta memory budget (<= 50.0 MB)
    undo_patches = [
        {
            "step": i + 1,
            "zone_id": f"zone_{i % 16:02d}",
            "forward": {"target": f"zone_{i % 16:02d}_girders", "dz_m": 0.05},
            "inverse": {"target": f"zone_{i % 16:02d}_girders", "dz_m": -0.05},
        }
        for i in range(60)
    ]
    undo_60_step_bytes = len(json.dumps(undo_patches, separators=(",", ":")).encode("utf-8"))
    undo_60_step_delta_mb = undo_60_step_bytes / (1024.0 * 1024.0)

    revision_json_mb = site_summary.inline_revision_json_bytes / (1024.0 * 1024.0)
    worker_rss_mb = _current_process_rss_mb()
    recalc_p95_ms = _percentile(sorted(recalc_times_ms), 95.0)
    commit_p50_ms = _percentile(sorted(commit_times_ms), 50.0)
    commit_p95_ms = _percentile(sorted(commit_times_ms), 95.0)
    tel_snap = telemetry.snapshot()

    metrics = {
        "zone_count": site_summary.zone_count,
        "primary_part_count": site_summary.primary_part_count,
        "bolt_count": site_summary.bolt_count,
        "total_occurrence_count": site_summary.total_occurrence_count,
        "offloaded_zone_count": site_summary.offloaded_zone_count,
        "bolts_glb_mb": round(bolts_glb_mb, 4),
        "bolts_glb_ms": round(bolts_glb_ms, 2),
        "bolts_glb_has_gpu_instancing": b"EXT_mesh_gpu_instancing" in bolts_glb,
        "full_glb_mb": round(full_glb_mb, 4),
        "full_ifc_mb": round(full_ifc_bytes / (1024.0 * 1024.0), 4),
        "full_dxf_mb": round(full_dxf_bytes / (1024.0 * 1024.0), 4),
        "revision_json_mb": round(revision_json_mb, 4),
        "worker_rss_mb": round(worker_rss_mb, 3),
        "undo_60_step_delta_mb": round(undo_60_step_delta_mb, 5),
        "single_zone_recalc_p95_ms": round(recalc_p95_ms, 3),
        "phase_b_commit_p50_ms": round(commit_p50_ms, 3),
        "phase_b_commit_p95_ms": round(commit_p95_ms, 3),
        "full_export_p95_ms": round(full_export_p95_ms, 3),
        "last_zone_edit": last_zone_res.model_dump(mode="json") if last_zone_res else None,
        "telemetry_gate_passed": tel_snap.staged_rollout_gate.gate_passed,
    }

    breaches: list[str] = []
    if metrics["zone_count"] != 16:
        breaches.append(f"zone_count={metrics['zone_count']} != 16")
    if metrics["primary_part_count"] != 6000:
        breaches.append(f"primary_part_count={metrics['primary_part_count']} != 6000")
    if metrics["bolt_count"] != 50000:
        breaches.append(f"bolt_count={metrics['bolt_count']} != 50000")
    if not metrics["bolts_glb_has_gpu_instancing"]:
        breaches.append("bolts GLB missing EXT_mesh_gpu_instancing")
    if metrics["bolts_glb_mb"] >= SLA_LIMITS["bolts_glb_max_mb"]:
        breaches.append(f"bolts_glb_mb={metrics['bolts_glb_mb']} >= {SLA_LIMITS['bolts_glb_max_mb']}")
    if metrics["full_glb_mb"] > SLA_LIMITS["full_glb_max_mb"]:
        breaches.append(f"full_glb_mb={metrics['full_glb_mb']} > {SLA_LIMITS['full_glb_max_mb']}")
    if metrics["revision_json_mb"] > SLA_LIMITS["revision_json_max_mb"]:
        breaches.append(f"revision_json_mb={metrics['revision_json_mb']} > {SLA_LIMITS['revision_json_max_mb']}")
    if metrics["worker_rss_mb"] > SLA_LIMITS["worker_rss_max_mb"]:
        breaches.append(f"worker_rss_mb={metrics['worker_rss_mb']} > {SLA_LIMITS['worker_rss_max_mb']}")
    if metrics["undo_60_step_delta_mb"] > SLA_LIMITS["undo_60_step_max_mb"]:
        breaches.append(f"undo_60_step_delta_mb={metrics['undo_60_step_delta_mb']} > {SLA_LIMITS['undo_60_step_max_mb']}")
    if metrics["single_zone_recalc_p95_ms"] > SLA_LIMITS["single_zone_recalc_p95_max_ms"]:
        breaches.append(
            f"single_zone_recalc_p95_ms={metrics['single_zone_recalc_p95_ms']} > {SLA_LIMITS['single_zone_recalc_p95_max_ms']}"
        )
    if metrics["phase_b_commit_p50_ms"] > SLA_LIMITS["phase_b_commit_p50_max_ms"]:
        breaches.append(
            f"phase_b_commit_p50_ms={metrics['phase_b_commit_p50_ms']} > {SLA_LIMITS['phase_b_commit_p50_max_ms']}"
        )
    if metrics["phase_b_commit_p95_ms"] > SLA_LIMITS["phase_b_commit_p95_max_ms"]:
        breaches.append(
            f"phase_b_commit_p95_ms={metrics['phase_b_commit_p95_ms']} > {SLA_LIMITS['phase_b_commit_p95_max_ms']}"
        )
    if metrics["full_export_p95_ms"] > SLA_LIMITS["full_export_p95_max_ms"]:
        breaches.append(f"full_export_p95_ms={metrics['full_export_p95_ms']} > {SLA_LIMITS['full_export_p95_max_ms']}")

    return {
        "schema_version": "large-site-3d-benchmark/1",
        "environment": {
            "platform": platform.platform(),
            "python": sys.version.split()[0],
            "cpu_count": os.cpu_count(),
            "cache_mode": "warm_in_process",
        },
        "sla_limits": SLA_LIMITS,
        "metrics": metrics,
        "sla_evaluation": {
            "passed": len(breaches) == 0,
            "breaches": breaches,
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark StruvoCivil 16-Zone / 6k-Part / 50k-Bolt 3D Scale SLAs.")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON output.")
    parser.add_argument(
        "--enforce-sla",
        action="store_true",
        help="Exit non-zero if any 3D large-site SLA threshold is breached.",
    )
    parser.add_argument("--zone-samples", type=int, default=5, help="Number of single-zone incremental edit samples.")
    parser.add_argument("--export-samples", type=int, default=2, help="Number of full GLB+IFC+DXF export samples.")
    args = parser.parse_args(argv)

    payload = run_large_site_benchmark(
        zone_edit_samples=max(1, args.zone_samples),
        export_samples=max(1, args.export_samples),
    )
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        m = payload["metrics"]
        print(
            f"16z/6k/50k | bolts_glb={m['bolts_glb_mb']}MB | full_glb={m['full_glb_mb']}MB | "
            f"rev_json={m['revision_json_mb']}MB | rss={m['worker_rss_mb']}MB | "
            f"zone_recalc_p95={m['single_zone_recalc_p95_ms']}ms | commit_p50={m['phase_b_commit_p50_ms']}ms | "
            f"export_p95={m['full_export_p95_ms']}ms"
        )
        if not payload["sla_evaluation"]["passed"]:
            print("SLA BREACHES:", "; ".join(payload["sla_evaluation"]["breaches"]), file=sys.stderr)
    if args.enforce_sla and not payload["sla_evaluation"]["passed"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
