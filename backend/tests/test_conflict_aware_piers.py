from app.services.design.alignment_geometry import AlignmentContext, pier_stations
from app.services.design.flyover_generator import generate


def test_pier_stations_shifts_pier_outside_crossing_zone():
    # 120 m alignment, 5 piers -> uniform stations [0, 30, 60, 90, 120]
    # Road/river crossing at station 60 m with half-width 10 m ([50, 70])
    stations = pier_stations(120.0, 5, avoid_zones=[{"station_m": 60.0, "half_width_m": 10.0}])
    assert stations[0] == 0.0
    assert stations[-1] == 120.0
    assert all(not (50.0 <= s <= 70.0) for s in stations[1:-1])


def test_flyover_generator_places_piers_clear_of_avoid_stations():
    ctx = AlignmentContext(
        mode="alignment",
        length_m=120.0,
        centerline_xy=[(0.0, 0.0), (120.0, 0.0)],
        center_lng=77.59,
        center_lat=12.97,
        coords_lnglat=[[77.5895, 12.97], [77.5905, 12.97]],
    )
    params = {
        "pier_spacing_m": 30.0,
        "deck_width_m": 12.0,
        "clearance_m": 6.0,
        "avoid_stations": [{"station_m": 60.0, "half_width_m": 10.0, "kind": "waterways", "name": "River"}],
    }
    design = {"geometry": {"length_m": 120.0, "deck_width_m": 12.0, "clearance_m": 6.0, "pier_spacing_m": 30.0}}
    result = generate(params, design, alignment_ctx=ctx)
    piers = [o for o in result["geometry_spec"]["objects"] if o["name"].startswith("pier_") and not o["name"].startswith("pier_cap")]
    # No pier x-coordinate should fall inside [50, 70]
    assert len(piers) > 0
    for pier in piers:
        x = pier["start"][0]
        assert not (50.0 <= x <= 70.0), f"Pier {pier['name']} landed inside crossing zone at x={x}"
