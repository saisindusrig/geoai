from datetime import datetime, timedelta
from types import SimpleNamespace

from app.services.design.unified_context import build_unified_site_context
from app.services.geospatial.osm_overpass import _with_cache_metadata
from app.services.geospatial.terrain import save_project_dem


def test_dem_content_and_site_geometry_invalidate_snapshot(generation_store, sample_alignment):
    project = SimpleNamespace(id=generation_store[1], alignment_geojson=sample_alignment)
    dem = {"bounds": {"south": 12.9, "north": 13.1, "west": 77.5, "east": 77.7},
           "rows": 2, "cols": 2, "grid": [[30.0, 40.0], [35.0, 45.0]]}
    save_project_dem(project.id, dem)
    first = build_unified_site_context(project)
    assert len(first.dem_samples) == 3
    assert first.provenance["survey_dem"]["vertical_reference"] == "unknown"
    assert first.coordinate_frame.vertical.elevation_m is None
    dem["grid"][0][0] = 75.0
    save_project_dem(project.id, dem)
    updated = build_unified_site_context(project)
    assert updated.site_snapshot_hash != first.site_snapshot_hash
    assert updated.dem_samples[0] != first.dem_samples[0]
    project.alignment_geojson["coordinates"][1][0] += 0.0001
    assert build_unified_site_context(project).site_snapshot_hash != updated.site_snapshot_hash


def test_osm_live_and_degraded_expiration_are_distinct():
    live = _with_cache_metadata({"features": []}, "openstreetmap_overpass")
    degraded = _with_cache_metadata({"mock": True}, "synthetic_osm", fallback_reason="Offline")
    for response, seconds in ((live, 86400), (degraded, 60)):
        meta = response["cache"]
        assert datetime.fromisoformat(meta["expires_at"]) - datetime.fromisoformat(meta["created_at"]) == timedelta(seconds=seconds)
    assert live["cache"]["degraded"] is False
    assert degraded["cache"]["degraded"] is True
    assert build_unified_site_context(SimpleNamespace(), osm=degraded).degraded


def test_site_snapshot_separates_context_from_generation_request_hash(sample_alignment):
    from app.domain.structure_intent import DimensionSpecification, StructureGenerationIntent
    from app.services.design.unified_router import UnifiedStructureRouter

    project = SimpleNamespace(
        id=99, project_type="building", center_lng=77.5945, center_lat=12.9715,
        origin_lng=None, origin_lat=None, offset_h_m=None, alignment_geojson=sample_alignment,
    )
    router = UnifiedStructureRouter()
    p1 = router.prepare(project, StructureGenerationIntent(capability_id="isolated_footing", dimensions=DimensionSpecification(values={"width_m": 2.5})))
    p2 = router.prepare(project, StructureGenerationIntent(capability_id="isolated_footing", dimensions=DimensionSpecification(values={"width_m": 3.5})))
    assert p1.site.site_snapshot_hash == p2.site.site_snapshot_hash
    assert p1.generation_request_hash != p2.generation_request_hash


def test_site_analysis_route_caches_degraded_60s_and_live_86400s(generation_store, sample_boundary, monkeypatch):
    from fastapi.testclient import TestClient
    from app.api.routes import site_analysis as sa_route
    from app.core.security import get_current_user
    from app.db import session
    from app.db.models import Project, User
    from app.main import app

    class FakeRedis:
        def __init__(self):
            self.calls = []
            self.store = {}

        def get(self, k):
            return self.store.get(k)

        def setex(self, k, ttl, val):
            self.calls.append(ttl)
            self.store[k] = val

    sessions, _ = generation_store
    with sessions() as db:
        owner = db.query(User).first()
        db.expunge(owner)
        proj = Project(name="Cache TTL Test", user_id=owner.id, project_type="building", boundary_geojson=sample_boundary)
        db.add(proj)
        db.commit()
        pid = proj.id

    def get_test_db():
        with sessions() as db:
            yield db

    fake_redis = FakeRedis()
    monkeypatch.setattr(sa_route, "_get_redis", lambda: fake_redis)
    monkeypatch.setattr(sa_route.terrain, "sample_elevations", lambda pts, project_id=None, **_kw: _async_val({"elevations_m": [10.0] * len(pts), "assumed": False}))
    monkeypatch.setitem(app.dependency_overrides, session.get_db, get_test_db)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: owner)
    client = TestClient(app)

    monkeypatch.setattr(sa_route, "fetch_osm_features", lambda bbox: _async_val({"features": [], "mock": True, "degraded": True}))
    assert client.post(f"/api/projects/{pid}/site-analysis").status_code == 200
    assert fake_redis.calls[-1] == 60

    fake_redis.store.clear()
    monkeypatch.setattr(sa_route, "fetch_osm_features", lambda bbox: _async_val({"features": [], "mock": False, "degraded": False}))
    assert client.post(f"/api/projects/{pid}/site-analysis").status_code == 200
    assert fake_redis.calls[-1] == 86400


async def _async_val(val):
    return val


def test_utm_local_xy_matches_geodesic_at_high_latitude():
    from pyproj import Geod
    from app.services.design.geometry_utils import line_to_local_xy

    coords = [[10.0, 60.0], [10.01, 60.005]]
    xy = line_to_local_xy(coords, 10.0, 60.0)
    dx = xy[1][0] - xy[0][0]
    dy = xy[1][1] - xy[0][1]
    projected_dist = (dx * dx + dy * dy) ** 0.5
    geodesic_dist = Geod(ellps="WGS84").line_length([c[0] for c in coords], [c[1] for c in coords])
    assert abs(projected_dist - geodesic_dist) < 0.5
