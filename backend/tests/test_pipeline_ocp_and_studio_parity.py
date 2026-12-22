"""Track 5 tests: OCP parity across all 12 pipeline parts, studio adapters, Gate 1 tightening & catalog counts."""

from __future__ import annotations

import pytest

from app.domain.project_pipeline import ConceptBaseline, PipelineZoneSpec
from app.services.assistant.studio_intelligence_adapters import run_studio_pipeline
from app.services.design import catalog_cad, catalog_worker
from app.services.design.bim_qa_gate import evaluate_pre_save_bim_qa
from app.services.design.catalog_identity import (
    get_catalog_registry_index,
    is_registered_catalog_id,
    is_registered_variant,
    resolve_catalog_identity,
)
from app.services.governance.readiness import evaluate_lod_status
from app.services.pipeline.part_slicers import build_part_components, catalog_parts_for_zone


def test_catalog_registry_counts_and_coverage_contract():
    from app.core.coverage_registry import load_coverage_registry
    from tests.test_native_catalog import catalogs

    assert len(catalogs()) == 9
    idx = get_catalog_registry_index()
    assert len(idx) == 155, f"Expected 155 catalog items, got {len(idx)}"
    domains = {e["domain"] for e in idx.values()}
    assert len(domains) == 9, f"Expected 9 catalog domains, got {len(domains)}: {domains}"
    reg = load_coverage_registry()
    assert reg["summary"]["total_registry_entries"] == 775


@pytest.mark.parametrize("typology", ["office", "hangar", "road"])
def test_all_12_pipeline_parts_registered_identity_and_ocp_parity(typology: str):
    zone = PipelineZoneSpec(
        zone_id=f"z-{typology}",
        title=f"Zone {typology.title()}",
        typology=typology,  # type: ignore[arg-type]
        primary_studio="structural" if typology != "road" else "civil",
        width_m=24.0 if typology != "road" else 14.0,
        depth_m=18.0 if typology != "road" else 80.0,
        height_m=10.8 if typology == "office" else 6.5,
        floors=3 if typology == "office" else 1,
    )
    concept = ConceptBaseline(
        baseline_id="b-1",
        title="OCP Parity Test",
        zones=[zone],
        soil_sbc_kpa=180.0,
        soil_source="ASSUMED",
    )
    parts = catalog_parts_for_zone(zone, concept_approved=True)
    built_so_far: list[dict] = []
    seen_profiles: set[str] = set()
    ocp_errors: list[str] = []

    for part in parts:
        if part.state == "inapplicable":
            continue
        comps, metrics = build_part_components(
            concept=concept,
            zone=zone,
            part=part,
            existing_components=built_so_far,
        )
        assert comps, f"{typology}:{part.part_id} produced 0 components"
        if part.part_id == "1a_foundations":
            assert metrics["preliminary_reaction_kn"] != 280.0 or typology == "hangar"
            assert metrics["preliminary_reaction_kn"] > 0
        if part.part_id == "4b_roads_corridors":
            assert isinstance(metrics.get("alignment_spec"), dict)
            assert len(metrics["alignment_spec"]["pis_xy_m"]) >= 2

        for comp in comps:
            cid = comp.get("catalog_id")
            vid = (comp.get("identity") or {}).get("variant")
            assert is_registered_catalog_id(cid), f"Unregistered catalog_id {cid} in {comp['id']}"
            assert is_registered_variant(cid, vid), f"Unregistered variant {vid} for {cid} in {comp['id']}"
            u = comp.get("universal") or {}
            for domain_key in ("identity", "geometry", "material", "placement", "engineering", "quantities", "bim"):
                assert domain_key in u, f"Missing universal.{domain_key} in {comp['id']}"
            prof = (u.get("geometry") or {}).get("profile")
            key = f"{cid}:{vid}:{prof}"
            if key not in seen_profiles:
                seen_profiles.add(key)
                try:
                    recipe = catalog_cad.recipe_for(comp)
                    catalog_worker.evaluate(recipe, False)
                except Exception as exc:
                    ocp_errors.append(f"{comp['id']} ({key}): {exc}")

        if part.part_id == "1b_primary_frame" and typology == "hangar":
            for c in comps:
                m = c.get("metadata") or {}
                assert m.get("piece_mark") and m.get("steel_profile") == "I_SECTION" and m.get("section_name")

        if part.part_id == "2b_connections_rebar":
            cats = {c.get("catalog_id") for c in comps}
            assert "hw.bolt.anchor_cast_in" in cats
            if typology == "office":
                assert "det.rebar.longitudinal" in cats

        built_so_far.extend(comps)

    assert ocp_errors == [], f"OCP evaluation errors for {typology}: {ocp_errors}"

    # Verify Gate 1 passes on all accumulated components (without connectivity/clash since partial mock)
    doc = {"schema_version": 1, "components": built_so_far, "metadata": {}}
    qa = evaluate_pre_save_bim_qa(
        doc,
        strict_catalog_identity=True,
        check_connectivity=False,
        check_clashes=False,
        check_rebar=False,
        check_4d=False,
    )
    assert qa["passed"], f"Gate 1 failed for {typology}: {qa['violations'][:3]}"


def test_gate1_and_resolver_reject_unregistered_variants_metadata_and_profiles():
    cid, fam, vid, dom = resolve_catalog_identity({
        "id": "x1",
        "catalog_id": "str_rcc_column",
        "identity": {"variant": "FAKE-VARIANT-999"},
    })
    assert cid == "str_rcc_column"
    assert vid != "FAKE-VARIANT-999" and is_registered_variant(cid, vid)

    base = {
        "id": "c1",
        "category": "columns",
        "catalog_id": "str_rcc_column",
        "identity": {"component_id": "c1", "catalog_id": "str_rcc_column", "variant": "RCC-COL-400X400"},
        "geometry": {"kind": "box", "size": [0.4, 0.4, 3.0]},
        "transform": {"position": [0, 0, 1.5], "rotation_deg": [0, 0, 0], "scale": [1, 1, 1]},
        "metadata": {"catalog_id": "str_rcc_column", "variant_id": "RCC-COL-400X400"},
    }
    # Unregistered variant
    bad_var = {**base, "identity": {**base["identity"], "variant": "BOGUS-VAR"}}
    r1 = evaluate_pre_save_bim_qa({"components": [bad_var]}, check_connectivity=False, check_clashes=False, check_rebar=False, check_4d=False)
    assert not r1["passed"] and any(v["code"] == "UNREGISTERED_VARIANT_ID" for v in r1["violations"])

    # Unregistered metadata.catalog_id
    bad_meta = {**base, "metadata": {"catalog_id": "unregistered.fake.id"}}
    r2 = evaluate_pre_save_bim_qa({"components": [bad_meta]}, check_connectivity=False, check_clashes=False, check_rebar=False, check_4d=False)
    assert not r2["passed"] and any(v["code"] == "UNREGISTERED_CATALOG_ID" for v in r2["violations"])

    # Unsupported OCP profile
    bad_prof = {
        **base,
        "universal": {
            "identity": {"component_id": "c1", "catalog_id": "str_rcc_column", "variant": "RCC-COL-400X400"},
            "geometry": {"profile": "nonexistent_ocp_shape_xyz"},
        },
    }
    r3 = evaluate_pre_save_bim_qa({"components": [bad_prof]}, check_connectivity=False, check_clashes=False, check_rebar=False, check_4d=False)
    assert not r3["passed"] and any(v["code"] == "UNSUPPORTED_OCP_PROFILE" for v in r3["violations"])


def test_evaluate_lod_status_distinguishes_300_350_and_400():
    assert evaluate_lod_status([])["lod_level"] == 0
    bare_col = {
        "id": "c1",
        "category": "columns",
        "catalog_id": "str_rcc_column",
        "universal": {"geometry": {"profile": "rcc_column"}, "material": {"family": "concrete"}, "quantities": {"volume_m3": 0.5}},
    }
    assert evaluate_lod_status([bare_col])["lod_level"] == 300
    assert evaluate_lod_status([bare_col])["lod_detailed"] is False

    rebar = {
        "id": "r1",
        "category": "rebar",
        "catalog_id": "det.rebar.longitudinal",
        "metadata": {"rebar_cage": True},
        "universal": {"geometry": {"profile": "rebar_bar"}, "material": {"family": "steel"}, "quantities": {"mass_kg": 12.0}},
    }
    assert evaluate_lod_status([bare_col, rebar])["lod_level"] == 350
    assert evaluate_lod_status([bare_col, rebar])["lod_detailed"] is True

    steel_col = {
        **bare_col,
        "metadata": {"piece_mark": "C1", "steel_profile": "I_SECTION", "section_name": "ISMB 400"},
    }
    assert evaluate_lod_status([steel_col, rebar])["lod_level"] == 400


def test_studio_adapters_mepf_multistorey_civil_ocp_and_rcc_deterministic():
    mepf = run_studio_pipeline(
        studio_id="mepf",
        prompt="Design MEPF for a 3-storey 24m x 18m office building in Bengaluru",
        parameters={"width_m": 24.0, "depth_m": 18.0, "floors": 3, "storey_height_m": 3.6},
        jurisdiction="IN",
    )
    mepf_ids = [c["id"] for c in mepf["document"]["components"]]
    assert "mep-duct-main-f1" in mepf_ids and "mep-duct-main-f2" in mepf_ids and "mep-duct-main-f3" in mepf_ids
    assert evaluate_lod_status(mepf["document"]["components"])["lod_level"] >= 350

    civil = run_studio_pipeline(
        studio_id="civil",
        prompt="Design a 120m highway corridor with 30m bridge in Pune",
        parameters={"mode": "highway", "design_speed_kmh": 80.0},
        jurisdiction="IN",
    )
    civil_comps = civil["document"]["components"]
    assert evaluate_lod_status(civil_comps)["lod_level"] >= 350
    for c in civil_comps:
        prof = ((c.get("universal") or {}).get("geometry") or {}).get("profile")
        assert prof not in ("road_pavement", "box_girder"), f"Legacy stub profile {prof} still in {c['id']}"

    rcc_small = run_studio_pipeline(
        studio_id="structural",
        prompt="Design a 2-storey 12m x 12m RCC office",
        parameters={"width_m": 12.0, "depth_m": 12.0, "floors": 2, "live_load_kpa": 3.0},
        jurisdiction="IN",
    )
    rcc_large = run_studio_pipeline(
        studio_id="structural",
        prompt="Design a 4-storey 30m x 24m RCC office",
        parameters={"width_m": 30.0, "depth_m": 24.0, "floors": 4, "live_load_kpa": 5.0},
        jurisdiction="IN",
    )
    assert len(rcc_large["document"]["components"]) > len(rcc_small["document"]["components"])
    assert evaluate_lod_status(rcc_small["document"]["components"])["lod_level"] >= 350


def test_supported_ocp_profiles_includes_catalog_geometry_and_ur_not_capped():
    from app.services.design.catalog_identity import get_supported_ocp_profiles
    from app.domain.project_pipeline import ConceptBaseline, PipelinePartRecord, PipelineZoneSpec
    from app.services.pipeline.part_slicers import build_part_components

    supported = get_supported_ocp_profiles()
    for prof in (
        "rectangular_prism",
        "aviation_apron_slab",
        "sports_pitch_slab",
        "blast_shield_wall",
        "rail_station_platform",
        "tunnel_cut_cover_box",
        "hyd_stilling_basin",
        "stepped_seating_tier",
    ):
        assert prof in supported, f"Expected catalog_geometry profile '{prof}' in get_supported_ocp_profiles()"

    # Overloaded 12-storey office on weak soil must report utilization > 1.0 (not capped at 0.95)
    zone = PipelineZoneSpec(
        zone_id="z_heavy",
        title="Heavy Tower",
        typology="office",
        primary_studio="structural",
        width_m=24.0,
        depth_m=24.0,
        height_m=42.0,
        floors=12,
    )
    concept = ConceptBaseline(
        baseline_id="b1",
        title="Heavy",
        soil_sbc_kpa=100.0,
        soil_source="SITE_DATA",
        zones=[zone],
    )
    part_ftg = PipelinePartRecord(
        zone_id="z_heavy",
        part_id="1a_foundations",
        title="Foundations",
        stage_id="outer_structure",
        owner_studio="structural",
    )
    _, metrics = build_part_components(concept=concept, zone=zone, part=part_ftg)
    assert metrics["bearing_utilization"] > 1.0, f"Expected overstressed UR > 1.0, got {metrics['bearing_utilization']}"
