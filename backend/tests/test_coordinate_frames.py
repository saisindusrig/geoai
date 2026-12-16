from types import SimpleNamespace

import pytest

from app.domain.routing_errors import MissingGeometryOrCrsError
from app.domain.structure_intent import VerticalReference
from app.services.design.unified_context import build_unified_site_context, local_vertical_offset, transform_absolute_elevation


def test_three_coordinate_frames_and_original_unverified_z():
    coords = [[77.0, 12.0, 150.0], [77.001, 12.0, 167.0]]
    project = SimpleNamespace(origin_lng=77.0, origin_lat=12.0,
                              alignment_geojson={"type": "LineString", "coordinates": coords})
    site = build_unified_site_context(project, requires_alignment=True)
    assert site.coordinate_frame.projected_epsg == 32643
    assert site.alignment_geographic["coordinates"] == coords
    assert site.alignment_local["coordinates"][0] == pytest.approx((0, 0), abs=1e-4)
    assert site.alignment_local["coordinates"][1][0] == pytest.approx(108.9, abs=0.1)
    assert len(site.alignment_projected["coordinates"][0]) == 2
    assert site.coordinate_frame.vertical.kind == "unknown"


@pytest.mark.parametrize("epsg", [4326, 2263, 987654])
def test_invalid_or_non_metric_projected_crs_fails(epsg):
    with pytest.raises(MissingGeometryOrCrsError):
        build_unified_site_context(SimpleNamespace(engineering_crs_epsg=epsg, origin_lng=77.0, origin_lat=12.0))


def test_vertical_offset_requires_matching_identified_datum():
    datum = {"kind": "mean_sea_level", "datum_id": "survey-control-1", "source": "survey"}
    start = VerticalReference(**datum, elevation_m=100.0)
    measured = VerticalReference(**datum, elevation_m=111.0)
    different = measured.model_copy(update={"datum_id": "survey-control-2"})
    assert local_vertical_offset(measured, start) == 11
    assert local_vertical_offset(different, start) is None
    assert local_vertical_offset(VerticalReference(elevation_m=111.0), start) is None


def test_vertical_conversion_keeps_unknown_and_local_datums_separate():
    ellipsoid = VerticalReference(kind="ellipsoidal", datum_id="EPSG:4979", source="survey", elevation_m=160.0)
    local = VerticalReference(kind="local", datum_id="site_benchmark", source="survey")
    assert transform_absolute_elevation(77.0, 12.0, ellipsoid, ellipsoid) == 160.0
    assert transform_absolute_elevation(77.0, 12.0, ellipsoid, local) is None
    assert transform_absolute_elevation(77.0, 12.0, VerticalReference(elevation_m=160.0), ellipsoid) is None


def test_short_curved_bridge_corridor_smooth_elevation_without_midpoint_cusp():
    from app.services.design.alignment_geometry import AlignmentContext
    from app.services.design.universal_compiler import compile_universal_design
    from app.services.design.universal_spec import SpecDimensions, UniversalStructuralSpec

    pts = [(0.0, 0.0), (15.0, 8.0), (30.0, 20.0), (45.0, 25.0)]
    total_len = sum(((pts[i + 1][0] - pts[i][0]) ** 2 + (pts[i + 1][1] - pts[i][1]) ** 2) ** 0.5 for i in range(len(pts) - 1))
    align = AlignmentContext(
        mode="alignment",
        length_m=total_len,
        centerline_xy=pts,
        center_lng=77.59,
        center_lat=12.97,
        coords_lnglat=[],
    )
    spec = UniversalStructuralSpec(
        archetype="bridge_cable_stayed",
        project_type="bridge",
        dimensions=SpecDimensions(length_m=total_len, width_m=12.0, span_count=2, clearance_m=6.0),
    )
    out = compile_universal_design(spec, alignment_ctx=align)
    deck_segs = sorted(
        [obj for obj in out["geometry_spec"]["objects"] if obj.get("kind") == "box" and obj.get("layer") == "deck"],
        key=lambda obj: obj["center"][0],
    )
    assert len(deck_segs) >= 3
    mid = len(deck_segs) // 2
    assert deck_segs[mid]["center"][2] >= deck_segs[0]["center"][2]
    assert deck_segs[mid]["center"][2] >= deck_segs[-1]["center"][2]
