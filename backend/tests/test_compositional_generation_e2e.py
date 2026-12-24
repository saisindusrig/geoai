"""End-to-end compositional 3D generation & regression tests across >= 30 diverse prompts.

Verifies:
  1. Genuine geometric differentiation across 32 substantially distinct architectural,
     structural, geotechnical, MEPF, and heavy-civil prompts (never repetitive boxes).
  2. True open courtyard voids, L-shape contours, podium setbacks, stepped terraces,
     cantilevers, pitched/vaulted/sawtooth/domed roofs, diagrids, glulam timber, facades,
     foundations, basements, stilts, helipads, solar canopies, and coordinated MEPF.
  3. Explicit user requirement priority over site-derived defaults.
  4. Honest reporting of conflicting & unsupported requirements without silent clamping.
  5. Complete `generation_request_hash` cache key isolation (distinct prompts -> distinct
     hashes; identical prompts -> deterministic idempotency).
  6. Unified backend dispatch (`UnifiedStructureRouter`, `site_tools`, `/design/generate`)
     plus valid GLB and IFC4/IFC4X3 exports on generated revisions.
"""

from __future__ import annotations

import hashlib
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.security import get_current_user, get_current_user_id
from app.db import session
from app.db.models import DesignScenario, GeneratedFile, ModelRevision, Project, StructureGeneration, User
from app.domain.structure_intent import StructureGenerationIntent
from app.main import app
from app.services import jobs
from app.services.assistant import site_tools
from app.services.design.engineering_brief import build_engineering_brief
from app.services.design.finalization_pipeline import validate_generated_glb
from app.services.design.semantic_intent import build_semantic_design_spec
from app.services.design.unified_router import UnifiedStructureRouter, intent_from_legacy_parameters
from app.services.design.universal_compiler import compile_universal_design
from app.services.exports.gltf_export import generate_glb
from app.services.exports.ifc_export import generate_ifc


def _parcel_boundary() -> dict:
    return {
        "type": "Polygon",
        "coordinates": [[[77.5940, 12.9710], [77.59445, 12.9710], [77.59445, 12.97142], [77.5940, 12.97142], [77.5940, 12.9710]]],
    }


def _alignment_line() -> dict:
    return {
        "type": "LineString",
        "coordinates": [[77.5920, 12.9712], [77.5930, 12.9715], [77.5940, 12.9719]],
    }


def _geom_signature(doc: dict) -> tuple[str, dict[str, int], tuple[float, float, float, float, float, float]]:
    comps = doc.get("components") or []
    cats: dict[str, int] = {}
    xs: list[float] = []
    ys: list[float] = []
    zs: list[float] = []
    normalized_items = []
    for c in comps:
        cat = str(c.get("category") or "misc")
        cats[cat] = cats.get(cat, 0) + 1
        pos = (c.get("transform") or {}).get("position") or [0.0, 0.0, 0.0]
        geom = c.get("geometry") or {}
        if geom.get("kind") == "cylinder" and isinstance(geom.get("start"), list) and isinstance(geom.get("end"), list):
            pts = (geom["start"], geom["end"])
            for p in pts:
                xs.append(float(p[0]))
                ys.append(float(p[1]))
                zs.append(float(p[2]))
            normalized_items.append((cat, "cyl", round(geom.get("radius_m") or 0.1, 3), round(geom["start"][0], 2), round(geom["end"][2], 2)))
        else:
            sz = geom.get("size") or [1.0, 1.0, 1.0]
            xs.append(float(pos[0]) - float(sz[0]) * 0.5)
            xs.append(float(pos[0]) + float(sz[0]) * 0.5)
            ys.append(float(pos[1]) - float(sz[1]) * 0.5)
            ys.append(float(pos[1]) + float(sz[1]) * 0.5)
            zs.append(float(pos[2]) - float(sz[2]) * 0.5)
            zs.append(float(pos[2]) + float(sz[2]) * 0.5)
            normalized_items.append((cat, "box", round(float(sz[0]), 2), round(float(sz[1]), 2), round(float(sz[2]), 2), round(float(pos[2]), 2)))
    normalized_items.sort()
    sig = hashlib.sha256(json.dumps(normalized_items).encode()).hexdigest()
    bbox = (round(min(xs), 2), round(max(xs), 2), round(min(ys), 2), round(max(ys), 2), round(min(zs), 2), round(max(zs), 2))
    return sig, cats, bbox


# 32 diverse real-world engineering prompts spanning buildings, roofs, structural systems,
# foundations, MEPF, and civil infrastructure.
DIVERSE_PROMPTS: list[tuple[str, dict]] = [
    ("5-story glass curtain wall corporate office 28m x 20m with deep piles and full MEPF", {"type": "building", "expect_cat": "glazing", "expect_mep": True}),
    ("4-story brick punched-masonry campus courtyard building 32m x 26m with central open court", {"type": "building", "expect_cat": "masonry_walls", "expect_massing": "courtyard"}),
    ("3-story L-shape medical clinic 26m x 22m with louvered brise-soleil and HVAC", {"type": "building", "expect_cat": "solar_louvers", "expect_massing": "l_shape"}),
    ("9-story podium + setback composite steel tower 34m x 28m with rooftop helipad", {"type": "building", "expect_cat": "helipad", "expect_massing": "podium_tower"}),
    ("4-story stepped terrace eco resort hotel 28m x 22m with balconies", {"type": "building", "expect_cat": "balconies", "expect_massing": "stepped_terrace"}),
    ("6-story twin tower atrium headquarters 36m x 24m with skybridge and raft foundation", {"type": "building", "expect_cat": "raft", "expect_massing": "atrium_twin"}),
    ("3-story cantilevered overhang gallery 24m x 16m with steel frame and precast ribbed facade", {"type": "building", "expect_cat": "bracing", "expect_massing": "cantilever_overhang"}),
    ("2-story open-air mass timber glulam pavilion 22m x 16m with cantilever canopy roof", {"type": "building", "expect_cat": "timber", "expect_massing": "pavilion"}),
    ("Single-story brick house 16m x 12m with steep pitched gable roof and strip footing", {"type": "building", "expect_cat": "masonry_walls", "expect_roof": "gable"}),
    ("2-story coastal stilt house 14m x 12m elevated on stilts with gable roof", {"type": "building", "expect_roof": "gable", "expect_name": "stilt_pier_"}),
    ("7-story structural steel moment frame office 26m x 20m with bolted baseplates and solar roof", {"type": "building", "expect_cat": "base_plates", "expect_solar": True}),
    ("8-story steel diagrid exoskeleton skyscraper 26m x 26m with deep pile foundation", {"type": "building", "expect_cat": "bracing", "expect_piles": True}),
    ("Industrial PEB steel warehouse 42m x 24m with sawtooth skylight roof and overhead EOT crane runway", {"type": "industrial", "expect_cat": "trusses", "expect_name": "crane_runway_girder_s"}),
    ("2-story cultural exhibition hall 36m x 24m with barrel vault arched roof", {"type": "building", "expect_name": "vault_panel_"}),
    ("Circular domed civic museum auditorium 30m x 30m with dome roof and round RCC columns", {"type": "building", "expect_name": "dome_tier_"}),
    ("3-story municipal hall 28m x 20m with four-slope hip roof and open colonnade ground level", {"type": "building", "expect_name": "hip_"}),
    ("B+G+4 hospital building 34m x 24m with basement parking, raft slab, and full MEPF networks", {"type": "building", "expect_name": "basement_excavation_cut", "expect_mep": True}),
    ("4-story bare reinforced concrete moment frame structure 20m x 16m no MEPF structure only", {"type": "building", "expect_no_mep": True}),
    ("3-story commercial retail plaza 30m x 22m with post-tensioned flat slabs and rooftop solar", {"type": "building", "expect_cat": "pt_ducts"}),
    ("4-level multi-level parking garage with helical circulation ramp and stair core", {"type": "master", "expect_master": "STRUC-02-023"}),
    ("120m span cable-stayed bridge across river alignment with A-frame pylons", {"type": "civil_aligned", "expect_arch": "bridge_cable_stayed"}),
    ("Concrete tied arch highway bridge over river valley alignment", {"type": "civil_aligned", "expect_arch": "bridge_arch"}),
    ("Steel Warren truss crossing bridge 90m alignment", {"type": "civil_aligned", "expect_arch": "bridge_truss"}),
    ("Post-tensioned box girder bridge along alignment", {"type": "civil_aligned", "expect_arch": "bridge_box_girder"}),
    ("Urban multi-span elevated flyover viaduct corridor", {"type": "civil_aligned", "expect_arch": "flyover_viaduct"}),
    ("Twin-tube metro tunnel alignment with concrete segmental rings", {"type": "civil_aligned", "registry_id": "STRUC-09-001"}),
    ("30m high concrete gravity dam with gated ogee spillway and stilling basin", {"type": "master", "expect_master": "STRUC-11-001"}),
    ("Elevated cylindrical concrete overhead water tank on braced staging", {"type": "civil_unaligned", "registry_id": "STRUC-12-007"}),
    ("132/33kV outdoor electrical substation switchyard and control building", {"type": "master", "expect_master": "STRUC-14-013", "min_comps": 3}),
    ("Utility-scale solar PV farm 5MW array with battery storage", {"type": "master", "expect_master": "STRUC-14-005"}),
    ("Cantilever RCC retaining wall with heel/toe slab and drainage filter", {"type": "civil_aligned", "expect_arch": "retaining_wall"}),
    ("Reinforced concrete marine berth jetty wharf with mooring piles", {"type": "master", "expect_master": "STRUC-13-001", "min_comps": 3}),
]


def test_thirty_two_prompts_produce_distinct_consistent_3d_geometry(monkeypatch):
    monkeypatch.setattr("app.services.design.unified_context.load_project_dem", lambda _: None)
    router = UnifiedStructureRouter()
    seen_hashes: dict[str, str] = {}
    seen_geom_sigs: dict[str, str] = {}
    results_checked = 0

    for idx, (prompt, expect) in enumerate(DIVERSE_PROMPTS):
        kind = expect["type"]
        if kind == "master":
            # Master structure catalog dispatch via UnifiedStructureRouter
            rid = expect.get("registry_id") or expect.get("expect_master")
            project = SimpleNamespace(
                id=100 + idx,
                project_type="unclassified",
                name=f"Prompt {idx+1}",
                units="metric",
                center_lng=77.5942,
                center_lat=12.9712,
                origin_lng=None,
                origin_lat=None,
                offset_h_m=None,
                boundary_geojson=_parcel_boundary(),
                alignment_geojson=None,
            )
            intent = StructureGenerationIntent(
                master_registry_id=rid,
                brief=prompt,
                generation_mode="high_detail",
            )
            prepared = router.prepare(project, intent)
            doc, output = router.build_model(project, SimpleNamespace(id=200 + idx, input_parameters_json={}), prepared)
        else:
            has_align = kind == "civil_aligned"
            project = SimpleNamespace(
                id=100 + idx,
                project_type="road" if has_align else "building",
                name=f"Prompt {idx+1}",
                units="metric",
                center_lng=77.5942,
                center_lat=12.9712,
                origin_lng=None,
                origin_lat=None,
                offset_h_m=None,
                boundary_geojson=None if has_align else _parcel_boundary(),
                alignment_geojson=_alignment_line() if has_align else None,
            )
            sem = build_semantic_design_spec(prompt_notes=prompt, has_alignment=has_align)
            if kind == "civil_aligned":
                arch = expect.get("expect_arch")
                if expect.get("registry_id"):
                    intent = StructureGenerationIntent(
                        master_registry_id=expect["registry_id"],
                        brief=prompt,
                        generation_mode="high_detail",
                    )
                else:
                    intent = intent_from_legacy_parameters(
                        "bridge",
                        {"archetype": arch, **sem.dimensions},
                        generation_mode="high_detail",
                        brief=prompt,
                    )
            elif kind == "civil_unaligned":
                intent = StructureGenerationIntent(
                    master_registry_id=expect["registry_id"],
                    brief=prompt,
                    generation_mode="high_detail",
                )
            else:
                intent = intent_from_legacy_parameters(
                    "building",
                    {
                        **sem.dimensions,
                        "archetype": sem.archetype,
                        "foundation_type": sem.foundation_type,
                        "semantic_profile": sem.semantic_profile.model_dump(mode="json"),
                    },
                    generation_mode="high_detail",
                    brief=prompt,
                )
            prepared = router.prepare(project, intent)
            doc, output = router.build_model(project, SimpleNamespace(id=200 + idx, input_parameters_json={}), prepared)

        # Every single generated prompt must produce valid decodable GLB and non-empty editable components
        comps = doc["components"]
        min_comps = int(expect.get("min_comps", 4))
        assert len(comps) >= min_comps, f"Prompt {idx+1} produced too few components: {prompt}"
        glb_bytes = generate_glb(output["geometry_spec"], strict=True)
        validate_generated_glb(glb_bytes)

        # Ensure zero generic box / rectangular_prism fallbacks
        for c in comps:
            prof = ((c.get("universal") or {}).get("geometry") or {}).get("profile", "")
            assert prof not in ("generic_box", "rectangular_prism"), f"Fallback profile leaked in prompt {idx+1}: {prof}"

        sig, cats, bbox = _geom_signature(doc)
        assert prepared.generation_request_hash not in seen_hashes, (
            f"Hash collision between '{seen_hashes[prepared.generation_request_hash]}' and '{prompt}'"
        )
        seen_hashes[prepared.generation_request_hash] = prompt
        assert sig not in seen_geom_sigs, (
            f"Identical geometry produced for '{seen_geom_sigs[sig]}' and '{prompt}'"
        )
        seen_geom_sigs[sig] = prompt

        # Specific structural / architectural compliance assertions
        names = [str(c.get("name") or "") for c in comps]
        if "expect_cat" in expect:
            assert cats.get(expect["expect_cat"], 0) > 0, f"Prompt {idx+1} missing category {expect['expect_cat']}: {sorted(cats)}"
        if expect.get("expect_mep"):
            assert any(k.startswith("mep_") for k in cats), f"Prompt {idx+1} missing MEPF categories: {sorted(cats)}"
        if expect.get("expect_no_mep"):
            assert not any(k.startswith("mep_") for k in cats), f"Prompt {idx+1} leaked MEPF despite 'no mepf': {sorted(cats)}"
        if expect.get("expect_solar"):
            assert cats.get("solar_panels", 0) > 0
        if expect.get("expect_piles"):
            assert cats.get("piles", 0) > 0
        if "expect_name" in expect:
            assert any(expect["expect_name"] in n for n in names), f"Prompt {idx+1} missing component matching {expect['expect_name']}"
        if expect.get("expect_massing") == "courtyard":
            # Verify central open courtyard void has ZERO floor slabs or interior columns around (0, 0)
            center_cols_or_slabs = [
                c for c in comps
                if c.get("category") in ("columns", "slabs")
                and abs(float(c["transform"]["position"][0])) < 3.0
                and abs(float(c["transform"]["position"][1])) < 2.0
            ]
            assert center_cols_or_slabs == [], f"Courtyard void was filled: {[c['name'] for c in center_cols_or_slabs]}"
        if expect.get("expect_massing") == "l_shape":
            # NE quadrant (+X > 3, +Y > 3) must remain unbuilt open plaza in our L-shape decomposition
            ne_slabs = [
                c for c in comps
                if c.get("category") == "slabs"
                and float(c["transform"]["position"][0]) > 4.0
                and float(c["transform"]["position"][1]) > 4.0
            ]
            assert ne_slabs == [], f"L-shape NE garden void was filled: {[c['name'] for c in ne_slabs]}"
        if expect.get("expect_massing") == "podium_tower":
            ground_slabs = [c for c in comps if c.get("category") == "slabs" and "ground_slab" in c.get("name", "")]
            top_slabs = [c for c in comps if c.get("category") == "slabs" and "floor_slab_f9" in c.get("name", "")]
            assert ground_slabs and top_slabs
            assert ground_slabs[0]["geometry"]["size"][0] > top_slabs[0]["geometry"]["size"][0]

        results_checked += 1

    assert results_checked == 32
    assert len(seen_hashes) == 32
    assert len(seen_geom_sigs) == 32


def test_explicit_user_requirements_beat_site_defaults_and_flag_conflicts():
    project = SimpleNamespace(
        id=901,
        name="Small Footprint On Large Parcel",
        project_type="building",
        boundary_geojson=_parcel_boundary(),  # ~49m x 46m plot
        alignment_geojson=None,
    )
    # 1. Explicit small building must NOT be overwritten by site inscribed rectangle
    small_brief = build_engineering_brief(
        project,
        site_constraints={"inscribedMaxWidthM": 42.0, "inscribedMaxDepthM": 38.0, "primaryFrontageSide": "S"},
        prompt_notes="2-story brick house 16m x 12m with gable roof and strip footing",
    )
    assert small_brief.design_spec.dimensions.floors == 2
    assert small_brief.design_spec.dimensions.width_m == 16.0
    assert small_brief.design_spec.dimensions.depth_m == 12.0
    assert small_brief.design_spec.semantic_profile.roof_style == "gable"
    assert small_brief.design_spec.foundation_type == "strip_footing"

    # 2. Conflicting + oversized + unsupported requirements are preserved & explicitly surfaced
    conflict_brief = build_engineering_brief(
        project,
        site_constraints={"inscribedMaxWidthM": 32.0, "inscribedMaxDepthM": 28.0},
        prompt_notes=(
            "Single-story podium tower stilt house 46m x 36m with underground basement, "
            "nuclear reactor core and maglev propulsion"
        ),
    )
    # Preserves requested dimensions instead of silently clamping 46m down to 32m!
    assert conflict_brief.design_spec.dimensions.width_m == 46.0
    assert conflict_brief.design_spec.dimensions.depth_m == 36.0
    conflict_codes = {c["code"] for c in conflict_brief.design_spec.semantic_profile.conflicting_requirements}
    assert {
        "PODIUM_TOWER_SINGLE_FLOOR",
        "BASEMENT_ON_STILT_OR_FLOATING",
        "FOOTPRINT_EXCEEDS_SITE_ENVELOPE",
    }.issubset(conflict_codes)
    unsup = conflict_brief.design_spec.semantic_profile.unsupported_requirements
    assert len(unsup) >= 2
    assert any("nuclear" in u["requirement"].lower() for u in unsup)
    assert any("maglev" in u["requirement"].lower() for u in unsup)


def test_cache_hash_uniqueness_and_ifc_export_across_entry_points(generation_store, monkeypatch):
    sessions, project_id = generation_store
    with sessions() as db:
        proj = db.get(Project, project_id)
        proj.boundary_geojson = _parcel_boundary()
        proj.project_type = "building"
        db.commit()

    monkeypatch.setattr("app.services.design.unified_context.load_project_dem", lambda _: None)
    router = UnifiedStructureRouter()
    with sessions() as db:
        proj = db.get(Project, project_id)
        owner_id = proj.user_id

        i1 = intent_from_legacy_parameters("building", {"floors": 4, "width_m": 24.0, "depth_m": 18.0}, generation_mode="high_detail", brief="Courtyard office with louvers")
        i2 = intent_from_legacy_parameters("building", {"floors": 4, "width_m": 24.0, "depth_m": 18.0}, generation_mode="high_detail", brief="Steel diagrid office with gable roof")
        i3 = intent_from_legacy_parameters("building", {"floors": 4, "width_m": 24.0, "depth_m": 18.0}, generation_mode="balanced", brief="Courtyard office with louvers")

        p1 = router.prepare(proj, i1, db=db)
        p1_repeat = router.prepare(proj, i1, db=db)
        p2 = router.prepare(proj, i2, db=db)
        p3 = router.prepare(proj, i3, db=db)

        assert p1.generation_request_hash == p1_repeat.generation_request_hash
        assert p1.generation_request_hash != p2.generation_request_hash
        assert p1.generation_request_hash != p3.generation_request_hash

        # Dispatch both through sync UnifiedStructureRouter -> finalization_pipeline -> IFC4 export
        r1 = router.dispatch(db, proj, owner_id, i1.model_copy(update={"execution_mode": "sync_revision"}))
        r2 = router.dispatch(db, proj, owner_id, i2.model_copy(update={"execution_mode": "sync_revision"}))
        assert r1["scenario_id"] != r2["scenario_id"]
        assert r1["final_glb_url"] != r2["final_glb_url"]

        rev1 = db.get(ModelRevision, r1["model_revision_id"])
        rev2 = db.get(ModelRevision, r2["model_revision_id"])
        assert rev1 is not None and rev2 is not None
        assert _geom_signature(rev1.document_json)[0] != _geom_signature(rev2.document_json)[0]
        ifc_text = generate_ifc(rev2.document_json)
        assert b"ISO-10303-21;" in ifc_text and b"END-ISO-10303-21;" in ifc_text


def test_assistant_tools_and_api_share_unified_persistence_pipeline(generation_store, monkeypatch):
    from app.services.design.finalization_pipeline import run_unified_design_job

    sessions, project_id = generation_store
    monkeypatch.setattr(session, "SessionLocal", sessions)
    monkeypatch.setattr(settings, "USE_ARQ_WORKER", False)
    monkeypatch.setattr(jobs, "_get_redis", lambda: None)
    monkeypatch.setattr("app.services.design.unified_context.load_project_dem", lambda _: None)

    async def _fast_osm(bbox):
        return {
            "mock": False,
            "features": [
                {
                    "type": "Feature",
                    "properties": {"category": "road", "highway": "primary", "name": "South Avenue"},
                    "geometry": {"type": "LineString", "coordinates": [[77.5938, 12.9709], [77.5948, 12.9709]]},
                },
            ],
        }

    async def _fast_elev(points, project_id=None, pre_resolved=None):
        return {"elevations_m": [893.8 for _ in points], "assumed": False, "provider": "test-dem"}

    monkeypatch.setattr("app.services.geospatial.osm_overpass.fetch_osm_features", _fast_osm)
    monkeypatch.setattr("app.services.geospatial.terrain.sample_elevations", _fast_elev)

    with sessions() as db:
        proj = db.get(Project, project_id)
        proj.boundary_geojson = _parcel_boundary()
        proj.project_type = "building"
        owner_id = proj.user_id
        db.commit()

        req = SimpleNamespace(
            project_id=project_id,
            revision_id=None,
            selected_ids=[],
            dirty=False,
            page=f"/projects/{project_id}/workspace",
        )

        # 1. explore_architecture_options must emit 4 materially distinct generatePrompt specs
        options_out = site_tools.execute(
            "explore_architecture_options",
            {"project_id": project_id, "target_floors": 4, "program": "office"},
            db,
            owner_id,
            req,
        )
        opts = options_out["options"]
        assert len(opts) == 4
        assert len({o["massingStyle"] for o in opts}) == 4
        assert len({o["generatePrompt"] for o in opts}) == 4
        assert len({(o["structuralSystem"], o["roofStyle"], o["facadeStyle"]) for o in opts}) == 4

        # Prevent async asyncio background thread races inside sync test; execute synchronously via run_unified_design_job
        dispatched_jobs: list[tuple[int, int, str]] = []

        def _fake_submit(project_id, scenario_id, job_id=None, **kw):
            jid = str(job_id or f"job-{scenario_id}")
            dispatched_jobs.append((project_id, scenario_id, jid))
            return jid

        monkeypatch.setattr(
            "app.services.design.finalization_pipeline.jobs.submit_design_generation",
            _fake_submit,
        )

        # 2. generate_3d_model (courtyard vs steel diagrid gable)
        gen1 = site_tools.execute(
            "generate_3d_model",
            {
                "project_id": project_id,
                "structure_type": "building",
                "floors": 4,
                "building_width_m": 26.0,
                "building_depth_m": 20.0,
                "massing_style": "courtyard",
                "facade_style": "punched_masonry",
                "roof_style": "flat",
                "prompt_notes": "4-story brick courtyard campus building 26m x 20m",
            },
            db,
            owner_id,
            req,
        )
        gen2 = site_tools.execute(
            "generate_3d_model",
            {
                "project_id": project_id,
                "structure_type": "building",
                "floors": 6,
                "building_width_m": 24.0,
                "building_depth_m": 18.0,
                "structural_system": "diagrid_braced",
                "roof_style": "gable",
                "facade_style": "curtain_wall",
                "include_mepf": False,
                "prompt_notes": "6-story steel diagrid tower 24m x 18m with gable roof, no MEPF",
            },
            db,
            owner_id,
            req,
        )
        assert gen1["generationRequestHash"] != gen2["generationRequestHash"]
        assert gen1["scenarioId"] != gen2["scenarioId"]

        sg1 = db.get(StructureGeneration, gen1["scenarioId"])
        sg2 = db.get(StructureGeneration, gen2["scenarioId"])
        assert sg1 is not None and sg2 is not None
        res1 = run_unified_design_job(project_id, gen1["scenarioId"], sg1.job_id)
        res2 = run_unified_design_job(project_id, gen2["scenarioId"], sg2.job_id)
        rev1 = db.get(ModelRevision, res1["model_revision_id"])
        rev2 = db.get(ModelRevision, res2["model_revision_id"])
        assert rev1 is not None and rev2 is not None
        assert _geom_signature(rev1.document_json)[0] != _geom_signature(rev2.document_json)[0]

        # 3. edit_3d_model recalculates full geometry with updated semantic traits
        edit_out = site_tools.execute(
            "edit_3d_model",
            {
                "project_id": project_id,
                "fix_summary": "Switch massing to L-shape with louvered brise-soleil and restore MEPF",
                "massing_style": "l_shape",
                "facade_style": "louvered_brise_soleil",
                "include_mepf": True,
            },
            db,
            owner_id,
            req,
        )
        assert edit_out["generationRequestHash"] not in (gen1["generationRequestHash"], gen2["generationRequestHash"])
        sg3 = db.get(StructureGeneration, edit_out["scenarioId"])
        assert sg3 is not None
        res3 = run_unified_design_job(project_id, edit_out["scenarioId"], sg3.job_id)
        rev3 = db.get(ModelRevision, res3["model_revision_id"])
        assert rev3 is not None
        assert _geom_signature(rev3.document_json)[0] not in (
            _geom_signature(rev1.document_json)[0],
            _geom_signature(rev2.document_json)[0],
        )

        # 4. build_master_structure uses shared UnifiedStructureRouter + finalization_pipeline + GLB persistence
        master_out = site_tools.execute(
            "build_master_structure",
            {
                "project_id": project_id,
                "brief_text": "3-story stepped terrace commercial pavilion 28m x 20m with solar canopy and strip footing",
                "jurisdiction": "IN",
                "floors": 3,
                "width_m": 28.0,
                "depth_m": 20.0,
                "foundation_type": "strip_footing",
                "massing_style": "stepped_terrace",
                "include_mepf": True,
            },
            db,
            owner_id,
            req,
        )
        assert master_out["kind"] == "master_build_0_to_100"
        assert len(master_out["buildStages"]) == 6
        assert master_out["revisionId"] is not None
        assert master_out["modelUrl"]
        assert "requirementsReport" in master_out
        gf_count = db.query(GeneratedFile).filter_by(design_scenario_id=master_out["scenarioId"]).count()
        assert gf_count >= 1
        rev_master = db.get(ModelRevision, master_out["revisionId"])
        assert rev_master is not None
        assert _geom_signature(rev_master.document_json)[0] != _geom_signature(rev1.document_json)[0]


def test_mega_project_zone_transforms_fixed_origin_cache_and_saved_result_fencing():
    from fastapi import HTTPException
    from app.domain.universal_component import UniversalComponentProperties
    from app.services.design.generation_cache import scenario_input_hash
    from app.services.design.mega_project_composer import (
        MegaProjectSpec,
        MegaProjectZoneSpec,
        _transform_and_namespace_zone,
        compile_mega_project,
    )
    from app.services.design.saved_result_view import project_records, saved_result_report_response

    # 1. All 6 missed transform fields + zero placement.parent_id drift
    raw_comps = [
        {
            "id": "main_col",
            "name": "Main Column",
            "category": "columns",
            "geometry": {"kind": "cylinder", "start": [0.0, 0.0, 0.0], "end": [0.0, 0.0, 4.0], "radius_m": 0.25},
            "transform": {"position": [1.0, 0.0, 0.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
            "metadata": {
                "connected_element_ids": ["tie_beam"],
                "assembly_id": "asm-1",
                "assembly_parent": "tie_beam",
                "assembly_spec": {"assembly_id": "asm-1", "origin_m": [1.0, 0.0, 0.0], "rotation_deg": [0.0, 0.0, 0.0], "host_component_id": "tie_beam"},
                "centerline_m": [[0.0, 0.0, 0.0], [2.0, 0.0, 0.0]],
                "alignment_spec": {"pis_xy_m": [[0.0, 0.0], [5.0, 0.0]]},
            },
            "universal": {
                "identity": {"component_id": "main_col", "catalog_id": "str_rcc_column", "family": "rcc", "variant": "RCC-COL-400X400"},
                "geometry": {"profile": "rcc_column", "ports": [{"id": "p1", "position_m": [1.0, 0.0, 0.0], "normal_local": [1.0, 0.0, 0.0]}]},
                "placement": {"position_m": [1.0, 0.0, 0.0], "rotation_deg": [0.0, 0.0, 0.0], "local_axes": {"x": [1.0, 0.0, 0.0], "y": [0.0, 1.0, 0.0], "z": [0.0, 0.0, 1.0]}},
                "connections": {"constraints": [{"constraint_type": "host_face", "target_component_id": "tie_beam"}]},
                "construction": {"parent_id": "tie_beam", "predecessor_ids": ["tie_beam"], "assembly_id": "asm-1"},
            },
        },
        {
            "id": "tie_beam",
            "name": "Tie Beam",
            "category": "beams",
            "geometry": {"kind": "box", "size": [2.0, 0.4, 0.5]},
            "transform": {"position": [2.0, 0.0, 4.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        },
    ]
    transformed, bounds = _transform_and_namespace_zone(
        raw_comps, zone_id="Z1", zone_title="Zone 1", origin_m=(10.0, 20.0, 0.0), yaw_deg=90.0
    )
    c0 = transformed[0]
    UniversalComponentProperties.model_validate(c0["universal"])
    assert "parent_id" not in c0["universal"]["placement"]
    assert c0["universal"]["placement"]["local_axes"]["x"] == pytest.approx((0.0, 1.0, 0.0), abs=1e-5)
    assert c0["universal"]["connections"]["constraints"][0]["target_component_id"] == "z1__tie_beam"
    assert c0["universal"]["construction"]["parent_id"] == "z1__tie_beam"
    assert c0["universal"]["construction"]["predecessor_ids"] == ["z1__tie_beam"]
    assert c0["universal"]["construction"]["assembly_id"] == "z1__asm-1"
    assert c0["metadata"]["connected_element_ids"] == ["z1__tie_beam"]
    assert c0["metadata"]["assembly_parent"] == "z1__tie_beam"
    assert c0["metadata"]["assembly_spec"]["origin_m"] == [10.0, 21.0, 0.0]
    assert c0["metadata"]["assembly_spec"]["host_component_id"] == "z1__tie_beam"
    assert c0["metadata"]["centerline_m"][1] == [10.0, 22.0, 0.0]
    assert c0["metadata"]["alignment_spec"]["pis_xy_m"][1] == [10.0, 25.0]
    assert c0["universal"]["geometry"]["ports"][0]["normal_local"] == pytest.approx([0.0, 1.0, 0.0], abs=1e-5)
    assert bounds[5] >= 4.0

    # 2. fixed_origin collision rejection vs explicit allow_overlap_with_zone_ids permission
    overlap_spec = MegaProjectSpec(
        project_title="Fixed Origin Overlap",
        zones=[
            MegaProjectZoneSpec(zone_id="z1", title="Pump House A", kind="master_structure", registry_id="STRUC-12-007", origin_m=(0.0, 0.0, 0.0), fixed_origin=True),
            MegaProjectZoneSpec(zone_id="z2", title="Pump House B", kind="master_structure", registry_id="STRUC-12-007", origin_m=(0.0, 0.0, 0.0), fixed_origin=True),
        ],
    )
    with pytest.raises(ValueError, match="Fixed-origin"):
        compile_mega_project(overlap_spec)

    allowed_spec = overlap_spec.model_copy(
        update={
            "zones": [
                overlap_spec.zones[0],
                overlap_spec.zones[1].model_copy(update={"allow_overlap_with_zone_ids": ["z1"]}),
            ]
        }
    )
    compiled_allowed = compile_mega_project(allowed_spec)
    assert compiled_allowed["zone_summaries"][1]["effectiveOriginM"] == [0.0, 0.0, 0.0]

    # 3. Complete generation_cache fingerprint
    h_base = scenario_input_hash(1, None, None, {"a": 1}, scenario_id=10, revision_id=2, site_snapshot_hash="abc", jurisdiction="IN", design_basis={"code": "IS"}, mode="balanced", user_id=7)
    assert h_base != scenario_input_hash(1, None, None, {"a": 1}, scenario_id=11, revision_id=2, site_snapshot_hash="abc", jurisdiction="IN", design_basis={"code": "IS"}, mode="balanced", user_id=7)
    assert h_base != scenario_input_hash(1, None, None, {"a": 1}, scenario_id=10, revision_id=3, site_snapshot_hash="abc", jurisdiction="IN", design_basis={"code": "IS"}, mode="balanced", user_id=7)
    assert h_base != scenario_input_hash(1, None, None, {"a": 1}, scenario_id=10, revision_id=2, site_snapshot_hash="def", jurisdiction="IN", design_basis={"code": "IS"}, mode="balanced", user_id=7)
    assert h_base != scenario_input_hash(1, None, None, {"a": 1}, scenario_id=10, revision_id=2, site_snapshot_hash="abc", jurisdiction="US", design_basis={"code": "IS"}, mode="balanced", user_id=7)

    # 4. Strict read-only admission in saved_result_view
    sha = "a" * 64
    other_sha = "b" * 64
    bad_rec = {
        "id": 99,
        "model_revision_id": 5,
        "status": "VERIFIED",
        "result": {"scenario_id": 10, "model_document_sha256": other_sha, "elements": [{"component_id": "c1", "samples": []}]},
    }
    admitted, rejected = project_records([bad_rec], revision_id=5, scenario_id=10, document_sha256=sha, component_ids={"c1"})
    assert admitted == [] and len(rejected) == 1 and rejected[0]["status"] == "UNQUALIFIED_OR_STALE"

    row = SimpleNamespace(id=1, project_id=1, model_revision_id=5, algorithm_version="1.0", result_json={"scenario_id": 10, "model_document_sha256": sha})
    with pytest.raises(HTTPException) as exc_info:
        saved_result_report_response(1, row, "VERIFIED", {}, expected_revision_id=6, expected_document_sha256=sha)
    assert exc_info.value.status_code == 409


def test_lod_400_honesty_null_safe_4d_cost_and_reality_capture_strict_bim():
    from app.domain.universal_component import UniversalComponentProperties
    from app.services.design.lod_sequencing_reality import (
        RealityCaptureRequest,
        SurveyPointSample,
        analyze_reality_capture_deviation,
        build_4d_construction_schedule,
        evaluate_lod_status,
    )

    # 1. LOD 400 honesty: primary structural component claiming achieved_lod=400 without assembly completeness/detailing is downgraded
    unverified_lod400 = [
        {
            "id": "col-incomplete",
            "name": "Bare Column",
            "category": "columns",
            "geometry": {"kind": "box", "size": [0.4, 0.4, 3.5]},
            "transform": {"position": [0.0, 0.0, 1.75], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
            "metadata": {"requires_fasteners": True},
            "universal": {
                "identity": {"component_id": "col-incomplete", "catalog_id": "str_steel_i_section", "family": "steel", "variant": "ISMB-300"},
                "geometry": {"profile": "i_section", "height_mm": 300.0, "width_mm": 140.0, "length_mm": 3500.0},
                "bim": {"ifc_entity": "IfcColumn", "requested_lod": 400, "achieved_lod": 400},
            },
        }
    ]
    lod_res = evaluate_lod_status(unverified_lod400)
    assert lod_res["lod_400_complete"] is False
    assert lod_res["assembly_completeness"]["passed"] is False
    assert "col-incomplete" in lod_res["lod_400_downgraded_ids"]
    assert lod_res["counts_by_achieved_lod"]["350"] == 1
    assert lod_res["counts_by_achieved_lod"]["400"] == 0

    # 2. Null-safe 4D cost aggregation when material_family is unknown (cost_usd=None, cost_local=None)
    unpriced_comp = {
        "id": "mystery-part",
        "name": "Unpriced Part",
        "category": "cladding",
        "material_family": "exotic_alloy_unknown",
        "geometry": {"kind": "box", "size": [2.0, 1.0, 0.5]},
        "transform": {"position": [0.0, 0.0, 1.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "universal": {
            "identity": {"component_id": "mystery-part", "catalog_id": "custom", "family": "exotic", "variant": "V1"},
            "geometry": {"profile": "steel_plate", "width_mm": 2000.0, "height_mm": 1000.0, "thickness_mm": 50.0},
            "material": {"family": "steel", "grade": "Custom", "density_kg_m3": 7850.0},
            "quantities": {"volume_m3": 0.1, "mass_kg": 785.0},
        },
    }
    # Force unknown material family via top-level + universal bypass on raw dict
    unpriced_comp["universal"]["material"]["family"] = "unknown_family"
    sched = build_4d_construction_schedule([unpriced_comp], simulation_day=80)
    assert sched["unpriced_task_count"] == 1
    assert sched["tasks"][0]["cost_usd"] is None
    assert sched["tasks"][0]["cost_local"] is None
    assert sched["tasks"][0]["pricing_status"] == "unknown"
    assert sched["time_linked_boq"]["unpriced_task_count"] == 1
    assert sched["time_linked_boq"]["total_status"] == "PARTIAL_EXCLUSIONS"

    # 3. Reality capture LOD 500 writes usibd_loa/gcp_rmse_m/crs inside bim.properties (strictly valid UniversalComponent)
    rc_comp = {
        "id": "pier-rc-1",
        "name": "Pier 1",
        "category": "columns",
        "geometry": {"kind": "box", "size": [1.0, 1.0, 4.0]},
        "transform": {"position": [0.0, 0.0, 2.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
        "universal": {
            "identity": {"component_id": "pier-rc-1", "catalog_id": "str_rcc_column", "family": "rcc", "variant": "RCC-COL-400X400"},
            "geometry": {"profile": "rcc_column", "width_mm": 1000.0, "height_mm": 1000.0, "length_mm": 4000.0},
            "bim": {"ifc_entity": "IfcColumn", "requested_lod": 300, "achieved_lod": 200},
        },
    }
    rc = analyze_reality_capture_deviation(
        RealityCaptureRequest(
            components=[rc_comp],
            survey_points=[SurveyPointSample(point_id="P1", component_id="pier-rc-1", x_m=0.0, y_m=0.0, z_m=2.0)],
            tolerance_mm=25.0,
            gcp_rmse_m=0.008,
            crs="EPSG:32643",
        )
    )
    assert "pier-rc-1" in rc["verified_lod500_component_ids"]
    u_validated = UniversalComponentProperties.model_validate(rc["components"][0]["universal"])
    assert u_validated.bim.achieved_lod == 500
    assert u_validated.bim.properties["usibd_loa"].startswith("LOA")
    assert u_validated.bim.properties["gcp_rmse_m"] == 0.008
    assert u_validated.bim.properties["crs"] == "EPSG:32643"
    assert u_validated.geometry.crs == "EPSG:32643"
