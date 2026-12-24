"""Scale & engine benchmark CLI for the StruvoCivil Universal 2D CAD Kernel.

Usage:
    python scripts/benchmark_cad2d.py --sizes 1000,10000,50000 --json
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys
import time
from typing import Any

_BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))

from app.services.cad_2d.qualify import qualify_all_engines
from app.services.cad_2d.registry import get_engine_qualification_status
from app.services.cad_kernel.dxf_codec import diff_dxf_against_kernel, export_to_dxf, import_from_dxf
from app.services.cad_kernel.geometry import solve_osnap
from app.services.cad_kernel.models import (
    Arc2D,
    BSpline2D,
    CadDocumentV1,
    Circle2D,
    Line2D,
    Wall2D,
    verify_cad_sheet_geometry,
)
from app.services.cad_kernel.spatial_index import SpatialIndex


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


def _build_synthetic_cad_doc(total_items: int) -> CadDocumentV1:
    cols = max(10, int(math.ceil(math.sqrt(total_items))))
    walls: list[Wall2D] = []
    entities: list[Any] = []
    wall_quota = max(4, min(200, total_items // 20))
    ent_quota = max(0, total_items - wall_quota)

    for i in range(wall_quota):
        r, c = divmod(i, cols)
        x0 = float(c) * 4.0
        y0 = float(r) * 4.0
        walls.append(
            Wall2D(
                entity_id=f"bench_w_{i}",
                layer="A-WALL",
                start=(x0, y0),
                end=(x0 + 3.5, y0),
                thickness_m=0.23,
                height_m=3.2,
            )
        )

    for i in range(ent_quota):
        r, c = divmod(i, cols)
        x0 = float(c) * 2.0
        y0 = float(r) * 2.0
        mod = i % 10
        if mod < 6:
            entities.append(
                Line2D(
                    entity_id=f"bench_ln_{i}",
                    layer="A-GRID" if i % 4 == 0 else "0",
                    start=(x0, y0),
                    end=(x0 + 1.5, y0 + 0.5),
                )
            )
        elif mod == 6 or mod == 7:
            entities.append(
                Arc2D(
                    entity_id=f"bench_arc_{i}",
                    layer="A-ARCH",
                    center=(x0 + 0.8, y0 + 0.8),
                    radius_m=0.75,
                    start_deg=0.0,
                    end_deg=120.0,
                )
            )
        elif mod == 8:
            entities.append(
                Circle2D(
                    entity_id=f"bench_cir_{i}",
                    layer="A-ARCH",
                    center=(x0 + 1.0, y0 + 1.0),
                    radius_m=0.55,
                )
            )
        else:
            entities.append(
                BSpline2D(
                    entity_id=f"bench_spl_{i}",
                    layer="A-ANNO",
                    control_points=[
                        (x0, y0),
                        (x0 + 0.5, y0 + 0.9),
                        (x0 + 1.2, y0 - 0.3),
                        (x0 + 1.8, y0 + 0.4),
                    ],
                    degree=3,
                )
            )

    return CadDocumentV1(entities=entities, walls=walls)


def benchmark_scale(size: int, *, query_samples: int = 80, dxf_sample_cap: int = 1000) -> dict[str, Any]:
    t0 = time.perf_counter()
    doc = _build_synthetic_cad_doc(size)
    build_ms = (time.perf_counter() - t0) * 1000.0

    t1 = time.perf_counter()
    sidx = SpatialIndex.from_document(doc, include_rooms=False)
    spatial_build_ms = (time.perf_counter() - t1) * 1000.0

    cols = max(10, int(math.ceil(math.sqrt(size))))
    query_times_ms: list[float] = []
    hits_total = 0
    for q_idx in range(query_samples):
        r = (q_idx * 7) % cols
        c = (q_idx * 13) % cols
        qx = float(c) * 2.0 + 0.5
        qy = float(r) * 2.0 + 0.2
        tq0 = time.perf_counter()
        if q_idx % 3 == 0:
            hits = sidx.query_crossing(qx - 2.0, qy - 2.0, qx + 2.0, qy + 2.0)
            hits_total += len(hits)
        elif q_idx % 3 == 1:
            hits = sidx.query_point(qx, qy, tolerance_m=0.8)
            hits_total += len(hits)
        else:
            nr = sidx.nearest(qx, qy)
            hits_total += 1 if nr is not None else 0
        query_times_ms.append((time.perf_counter() - tq0) * 1000.0)

    query_sorted = sorted(query_times_ms)
    p50_ms = _percentile(query_sorted, 50.0)
    p95_ms = _percentile(query_sorted, 95.0)
    max_ms = query_sorted[-1] if query_sorted else 0.0

    # OSNAP spatial grid benchmark (endpoints, centers, intersections, arcs, circles, splines)
    osnap_entities = list(doc.entities) + list(doc.walls)
    doc_hash = f"bench_{size}_{len(osnap_entities)}"
    t_osnap_warm = time.perf_counter()
    solve_osnap((0.0, 0.0), osnap_entities, tolerance_m=0.8, doc_hash=doc_hash)
    osnap_index_build_ms = (time.perf_counter() - t_osnap_warm) * 1000.0

    osnap_times_ms: list[float] = []
    osnap_hits = 0
    for q_idx in range(query_samples):
        r = (q_idx * 7) % cols
        c = (q_idx * 13) % cols
        qx = float(c) * 2.0 + 0.25
        qy = float(r) * 2.0 + 0.15
        to0 = time.perf_counter()
        snap = solve_osnap((qx, qy), osnap_entities, tolerance_m=0.8, doc_hash=doc_hash)
        osnap_times_ms.append((time.perf_counter() - to0) * 1000.0)
        if snap is not None:
            osnap_hits += 1

    osnap_sorted = sorted(osnap_times_ms)
    osnap_p50_ms = _percentile(osnap_sorted, 50.0)
    osnap_p95_ms = _percentile(osnap_sorted, 95.0)
    osnap_max_ms = osnap_sorted[-1] if osnap_sorted else 0.0

    tv0 = time.perf_counter()
    ver = verify_cad_sheet_geometry(doc)
    verify_ms = (time.perf_counter() - tv0) * 1000.0

    dxf_sample_n = min(size, dxf_sample_cap)
    dxf_doc = doc if dxf_sample_n == size else _build_synthetic_cad_doc(dxf_sample_n)
    td0 = time.perf_counter()
    dxf_bytes = export_to_dxf(dxf_doc, as_bytes=True)
    dxf_export_ms = (time.perf_counter() - td0) * 1000.0
    assert isinstance(dxf_bytes, bytes)

    td1 = time.perf_counter()
    restored = import_from_dxf(dxf_bytes)
    dxf_import_ms = (time.perf_counter() - td1) * 1000.0

    dxf_text = dxf_bytes.decode("utf-8", errors="ignore")
    td2 = time.perf_counter()
    diff_ops = diff_dxf_against_kernel(dxf_text, dxf_doc)
    dxf_diff_ms = (time.perf_counter() - td2) * 1000.0

    return {
        "target_size": size,
        "entity_count": len(doc.entities),
        "wall_count": len(doc.walls),
        "indexed_count": len(sidx),
        "build_ms": round(build_ms, 3),
        "spatial_index_build_ms": round(spatial_build_ms, 3),
        "spatial_query_samples": query_samples,
        "spatial_query_p50_ms": round(p50_ms, 4),
        "spatial_query_p95_ms": round(p95_ms, 4),
        "spatial_query_max_ms": round(max_ms, 4),
        "spatial_query_hits_total": hits_total,
        "spatial_p95_under_10ms": p95_ms < 10.0,
        "osnap_index_build_ms": round(osnap_index_build_ms, 3),
        "osnap_p50_ms": round(osnap_p50_ms, 4),
        "osnap_p95_ms": round(osnap_p95_ms, 4),
        "osnap_max_ms": round(osnap_max_ms, 4),
        "osnap_hits": osnap_hits,
        "osnap_p50_under_8ms": osnap_p50_ms <= 8.0,
        "osnap_p95_under_16ms": osnap_p95_ms <= 16.0,
        "verify_ms": round(verify_ms, 3),
        "verify_under_250ms": verify_ms <= 250.0,
        "verify_under_500ms": verify_ms <= 500.0,
        "verify_passed": bool(ver["passed"]),
        "dxf_codec": {
            "sample_size": dxf_sample_n,
            "dxf_bytes": len(dxf_bytes),
            "export_ms": round(dxf_export_ms, 3),
            "import_ms": round(dxf_import_ms, 3),
            "diff_ms": round(dxf_diff_ms, 3),
            "roundtripped_entities": len(restored.entities),
            "roundtripped_walls": len(restored.walls),
            "diff_op_count": len(diff_ops),
        },
    }


def run_benchmark(sizes: list[int]) -> dict[str, Any]:
    results = [benchmark_scale(sz) for sz in sizes]
    engine_status = get_engine_qualification_status()
    qualification = qualify_all_engines(run_golden_corpus=True)
    engines_out: list[dict[str, Any]] = []
    engine_skip_codes: dict[str, str] = {}
    for eng in engine_status["engines"]:
        row = dict(eng)
        if not row.get("available"):
            row.setdefault("skip_code", "SKIPPED_NO_BINARY")
            engine_skip_codes[str(row.get("engine_id") or "unknown")] = str(row["skip_code"])
        engines_out.append(row)
    return {
        "schema_version": "cad2d-benchmark/1",
        "sizes": sizes,
        "scale_benchmarks": results,
        "engines": engines_out,
        "engine_skip_codes": engine_skip_codes,
        "qualification_summary": qualification,
    }


def evaluate_cad2d_slas(payload: dict[str, Any]) -> dict[str, Any]:
    rows = list(payload.get("scale_benchmarks") or [])
    breaches: list[str] = []
    small_verify_times: list[float] = []
    for row in rows:
        sz = int(row.get("target_size") or 0)
        if float(row.get("osnap_p50_ms", 999.0)) > 8.0:
            breaches.append(f"size={sz}: osnap_p50_ms={row['osnap_p50_ms']} > 8.0 ms")
        if float(row.get("osnap_p95_ms", 999.0)) > 16.0:
            breaches.append(f"size={sz}: osnap_p95_ms={row['osnap_p95_ms']} > 16.0 ms")
        if not row.get("verify_passed"):
            breaches.append(f"size={sz}: verify_passed=False")
        if sz <= 5000:
            vms = float(row.get("verify_ms", 999.0))
            small_verify_times.append(vms)
            if vms > 500.0:
                breaches.append(f"size={sz}: verify_ms={vms} > 500.0 ms")
    if small_verify_times:
        med_verify = _percentile(sorted(small_verify_times), 50.0)
        if med_verify > 250.0:
            breaches.append(f"<=5000 median verify_ms={med_verify:.3f} > 250.0 ms")
    return {
        "passed": len(breaches) == 0,
        "breaches": breaches,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark StruvoCivil 2D CAD Kernel & Engines.")
    parser.add_argument(
        "--sizes",
        default="400,401,5000,25000",
        help="Comma-separated entity counts to benchmark (default: 400,401,5000,25000).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON output.",
    )
    parser.add_argument(
        "--enforce-sla",
        action="store_true",
        help="Exit non-zero if any OSNAP or background-check SLA threshold is breached.",
    )
    args = parser.parse_args(argv)
    sizes = [int(part.strip()) for part in str(args.sizes).split(",") if part.strip()]
    if not sizes or any(s <= 0 for s in sizes):
        parser.error("--sizes must contain positive integers.")

    payload = run_benchmark(sizes)
    sla = evaluate_cad2d_slas(payload)
    payload["sla_evaluation"] = sla
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        for row in payload["scale_benchmarks"]:
            print(
                f"n={row['target_size']:>6d} | build={row['build_ms']:7.2f}ms | "
                f"osnap_p50={row['osnap_p50_ms']:6.3f}ms osnap_p95={row['osnap_p95_ms']:6.3f}ms | "
                f"query_p95={row['spatial_query_p95_ms']:6.3f}ms | "
                f"verify={row['verify_ms']:6.2f}ms | "
                f"dxf({row['dxf_codec']['sample_size']})={row['dxf_codec']['export_ms']:6.2f}ms"
            )
        if not sla["passed"]:
            print("SLA BREACHES:", "; ".join(sla["breaches"]), file=sys.stderr)
    if args.enforce_sla and not sla["passed"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
