from collections import Counter

from app.core.coverage_registry import load_coverage_registry
from app.core.generator_capabilities import (
    CATEGORY_EXAMPLE_IDS_17,
    GATED_23_IDS,
    GENERATOR_CAPABILITY_MATRIX,
    PROMOTED_23_IDS,
    REGISTRY_GENERATION_CONTRACTS,
    REGISTRY_TEST_REFS,
)


def test_every_registry_entry_has_an_explicit_contract():
    registry = load_coverage_registry()
    source_counts = Counter(entry["source_document"] for entry in registry["entries"])
    assert source_counts == {"master_structures": 476, "asset_catalog": 197,
                             "component_list": 87, "universal_compiler_archetypes": 15}
    assert len(REGISTRY_GENERATION_CONTRACTS) == 775
    assert len(REGISTRY_TEST_REFS) == 775
    assert [e["test_ref"] for e in registry["entries"]] == [f"REG-{i:03d}" for i in range(1, 776)]
    assert len(CATEGORY_EXAMPLE_IDS_17) == 17
    assert len(PROMOTED_23_IDS) == 23
    assert len(GATED_23_IDS) == 0
    assert registry["summary"]["asset_catalog_supports_generation_count"] == 14
    assert not registry["summary"]["status_counts"].get("missing_component")
    aliases = []
    for entry in registry["entries"]:
        contract = REGISTRY_GENERATION_CONTRACTS[entry["registry_id"]]
        assert entry["test_ref"] == contract.test_ref
        assert entry["disposition"] == contract.disposition
        canonical = REGISTRY_GENERATION_CONTRACTS[contract.canonical_registry_id]
        assert canonical.capability_ids == contract.capability_ids
        assert canonical.registry_id == canonical.canonical_registry_id
        if entry.get("duplicate_of") and entry["source_document"] == "master_structures":
            aliases.append(contract)
        if entry["source_document"] == "component_list":
            assert contract.disposition == "composition_only"
        elif entry["source_document"] == "asset_catalog":
            assert bool(contract.capability_ids) == entry["supports_generation"]
        elif entry["source_document"] == "universal_compiler_archetypes":
            assert len(contract.capability_ids) >= 1
        assert contract.capability_ids or contract.reason
        assert all(key in GENERATOR_CAPABILITY_MATRIX for key in contract.capability_ids)
    assert len(aliases) == 20
    assert {contract.category_number for contract in REGISTRY_GENERATION_CONTRACTS.values()
            if contract.registry_id.startswith("STRUC-")} == set(range(1, 18))


def test_master_catalog_zero_generic_box_strict_cad_and_no_silent_clamping():
    import pytest
    from app.domain.routing_errors import DimensionOutOfEnvelopeError, UnsupportedCadProfileError
    from app.services.design.cad_geometry_engine import build_cad_universal_mesh
    from app.services.design.structure_assembly_catalog import (
        EmergencyStructureSpec,
        build_master_structure_catalog,
        generate_emergency_structure,
        generate_master_structure,
    )

    mcat = build_master_structure_catalog()
    emitted_profiles: set[str] = set()
    profile_samples: dict[str, dict] = {}
    for item in mcat["items"]:
        gen = generate_master_structure(item["registry_id"])
        for comp in gen["components"]:
            prof = ((comp.get("universal") or {}).get("geometry") or {}).get("profile") or ""
            assert prof not in ("", "generic_box", "rectangular_prism"), f"Disallowed fallback {prof} on {item['registry_id']}"
            emitted_profiles.add(prof)
            profile_samples.setdefault(prof, comp)

    assert len(emitted_profiles) >= 40
    for prof, comp_sample in profile_samples.items():
        mesh = build_cad_universal_mesh(comp_sample, strict=True)
        assert mesh is not None and not mesh.is_empty and len(mesh.faces) > 0, f"Empty CAD mesh for {prof}"

    with pytest.raises(UnsupportedCadProfileError):
        build_cad_universal_mesh({"universal": {"geometry": {"profile": "unknown_xyz", "width_mm": 500, "height_mm": 500, "length_mm": 500}}}, strict=True)

    # No silent min/max clamping on out-of-envelope bounds
    from types import SimpleNamespace
    from app.domain.structure_intent import DimensionSpecification, StructureGenerationIntent
    from app.services.design.unified_router import UnifiedStructureRouter

    with pytest.raises(DimensionOutOfEnvelopeError):
        generate_master_structure("STRUC-05-003", {"span_m": 120.0})
    router = UnifiedStructureRouter()
    site_proj = SimpleNamespace(
        id=1, project_type="unclassified", center_lng=77.59, center_lat=12.97,
        origin_lng=None, origin_lat=None, offset_h_m=None,
        alignment_geojson={"type": "LineString", "coordinates": [[77.59, 12.97], [77.592, 12.971]]},
    )
    with pytest.raises(DimensionOutOfEnvelopeError):
        router.prepare(site_proj, StructureGenerationIntent(
            master_registry_id="STRUC-11-005",
            dimensions=DimensionSpecification(values={"dam_height_m": 20.0, "water_depth_m": 25.0}),
        ))
    with pytest.raises(DimensionOutOfEnvelopeError):
        router.prepare(site_proj, StructureGenerationIntent(
            master_registry_id="STRUC-09-001",
            dimensions=DimensionSpecification(values={"outer_diameter_m": 6.0, "lining_thickness_m": 3.2}),
        ))
    emg = generate_emergency_structure(EmergencyStructureSpec(form="cyclone_shelter"))
    assert len(emg["components"]) > 0

    # Optional[T] / T | None unwrapping in dimension_bounds for VerifiedFacilityAssemblySpec
    from app.core.generator_capabilities import GENERATOR_CAPABILITY_MATRIX

    tm_bounds = GENERATOR_CAPABILITY_MATRIX["textile_mill"].dimension_bounds
    assert {"width_m", "length_m", "height_m", "floors"}.issubset(tm_bounds.keys())
    assert tm_bounds["floors"].integral is True
    assert tm_bounds["width_m"].integral is False
    tm_prep = router.prepare(
        site_proj,
        StructureGenerationIntent(
            master_registry_id="STRUC-05-016",
            dimensions=DimensionSpecification(values={"width_m": 28.0, "height_m": 10.0, "floors": 2}),
        ),
    )
    assert tm_prep.inputs["width_m"] == 28.0
    assert tm_prep.inputs["height_m"] == 10.0
    assert tm_prep.inputs["floors"] == 2
