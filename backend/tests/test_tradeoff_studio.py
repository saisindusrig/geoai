"""Unit tests for Site Trade-Off Studio (rates, domain normalization, constraint filtering, evidenced measures & ranking)."""

from __future__ import annotations

from copy import deepcopy
from types import SimpleNamespace
from uuid import uuid4

from app.api.routes.site_assistant import Context
from app.db.models import Project, RateItem, User
from app.domain.assistant_drafts import EvidencedTradeoffMeasureContract
from app.services.assistant import site_tools
from app.services.assistant.tradeoff_studio import build_site_tradeoff_studio
from app.services.calculations import cost as cost_service
from app.services.governance.models import ImmutableUserConstraints


def _seed(db_session, *, project_type="bridge", with_geometry: bool = False):
    user = User(email=f"tradeoff_{project_type}_{uuid4().hex[:8]}@test.com", name="Engineer", password_hash="x")
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    proj = Project(
        user_id=user.id,
        name=f"Tradeoff {project_type}",
        project_type=project_type,
        location_name="Pune Corridor",
        boundary_geojson=(
            {
                "type": "Polygon",
                "coordinates": [[[73.85, 18.52], [73.852, 18.52], [73.852, 18.522], [73.85, 18.522], [73.85, 18.52]]],
            }
            if with_geometry and project_type not in ("bridge", "road", "railway", "tunnel", "pipeline", "culvert", "interchange")
            else None
        ),
        alignment_geojson=(
            {
                "type": "LineString",
                "coordinates": [[73.85, 18.52], [73.852, 18.521]],
            }
            if with_geometry and project_type in ("bridge", "road", "railway", "tunnel", "pipeline", "culvert", "interchange")
            else None
        ),
    )
    db_session.add(proj)
    db_session.commit()
    db_session.refresh(proj)
    return user, proj


def test_bridge_tradeoffs_returns_3_options_with_cost_carbon_schedule_and_prompts(db_session):
    user, proj = _seed(db_session, project_type="bridge")
    req = Context(page=f"/projects/{proj.id}/workspace", project_id=proj.id)

    res = site_tools.execute("generate_site_tradeoffs", {"priority": "lowest_cost", "deck_width_m": 14.0}, db_session, user.id, req)
    assert res["kind"] == "tradeoff_studio"
    assert res["domain"] == "bridge"
    assert len(res["options"]) == 3

    recommended = [o for o in res["options"] if o["recommended"]]
    assert len(recommended) == 1
    cheapest = min(res["options"], key=lambda o: o["costCrInr"])
    assert recommended[0]["id"] == cheapest["id"]

    for opt in res["options"]:
        assert opt["costCrInr"] > 0
        assert opt["costStatus"] == "COMPLETE"
        assert opt["concreteM3"] > 0
        assert opt["steelTonnes"] > 0
        assert opt["embodiedCarbonTco2e"] > 0
        assert opt["durationMonths"] > 0
        assert "Generate Option" in opt["generatePrompt"]


def test_building_tradeoffs_fastest_schedule_recommends_steel_frame(db_session):
    user, proj = _seed(db_session, project_type="building")
    req = Context(page=f"/projects/{proj.id}/workspace", project_id=proj.id)

    res = site_tools.execute("generate_site_tradeoffs", {"floors": 6, "priority": "fastest_schedule"}, db_session, user.id, req)
    assert res["kind"] == "tradeoff_studio"
    assert res["domain"] == "building"
    assert len(res["options"]) == 3

    recommended = next(o for o in res["options"] if o["recommended"])
    assert recommended["archetype"] == "building_steel_frame"
    fastest = min(res["options"], key=lambda o: o["durationMonths"])
    assert recommended["id"] == fastest["id"]


def test_all_domain_branches_normalize_id_and_site_fit_score(db_session):
    domains = (
        "bridge",
        "building",
        "road",
        "railway",
        "tunnel",
        "pipeline",
        "culvert",
        "interchange",
        "dam",
        "wastewater",
        "retaining_wall",
        "substation",
        "solar_farm",
    )
    for dom in domains:
        user, proj = _seed(db_session, project_type=dom)
        metrics = {"alignmentLengthM": 160.0} if dom in ("bridge", "road", "railway", "tunnel", "pipeline", "culvert", "interchange") else {"boundaryAreaSqm": 2400.0}
        res = build_site_tradeoff_studio(
            proj,
            metrics,
            db=db_session,
            user_id=user.id,
            source_revision_id=42,
        )
        assert res["sourceRevisionId"] == 42
        assert len(res["options"]) >= 2
        assert res["recommendedOptionId"] is not None
        for opt in res["options"]:
            assert isinstance(opt["id"], str) and opt["id"]
            assert isinstance(opt["siteFitScore"], (int, float))
            assert 0 <= opt["siteFitScore"] <= 100
            assert opt["costStatus"] == "COMPLETE"
            assert opt["costCrInr"] is not None and opt["costCrInr"] > 0


def test_missing_null_and_unmapped_rates_never_fabricate_costs(db_session, monkeypatch):
    user, proj = _seed(db_session, project_type="building")
    metrics = {"boundaryAreaSqm": 1500.0}

    # 1. Partial null rate override -> PARTIAL_EXCLUSIONS and costCrInr/costMUsd are None
    res_partial = build_site_tradeoff_studio(
        proj,
        metrics,
        floors=5,
        db=db_session,
        user_id=user.id,
        rate_overrides={"CONC-M35": None},
    )
    for opt in res_partial["options"]:
        assert opt["costCrInr"] is None
        assert opt["costMUsd"] is None
        assert opt["costStatus"] == "PARTIAL_EXCLUSIONS"
        assert "CONC-M35" in opt["unpricedItemCodes"]

    # 2. All rates explicitly None -> UNKNOWN and costCrInr/costMUsd are None
    res_unknown = build_site_tradeoff_studio(
        proj,
        metrics,
        floors=5,
        db=db_session,
        user_id=user.id,
        rate_overrides={"CONC-M35": None, "STEEL-FE500": None, "STEEL-STRUCT": None},
    )
    for opt in res_unknown["options"]:
        assert opt["costCrInr"] is None
        assert opt["costMUsd"] is None
        assert opt["costStatus"] == "UNKNOWN"
        assert set(opt["unpricedItemCodes"]) >= {"CONC-M35", "STEEL-FE500"}

    # 3. Missing fallback rate in cost.DEFAULT_FALLBACK_RATES -> PARTIAL_EXCLUSIONS
    monkeypatch.delitem(cost_service.DEFAULT_FALLBACK_RATES, "CONC-M35", raising=False)
    res_missing_fb = build_site_tradeoff_studio(proj, metrics, floors=5, db=db_session, user_id=user.id)
    assert all(o["costStatus"] == "PARTIAL_EXCLUSIONS" and o["costCrInr"] is None for o in res_missing_fb["options"])

    # 4. Unmapped custom quantity code -> PARTIAL_EXCLUSIONS
    res_unmapped = build_site_tradeoff_studio(
        proj,
        metrics,
        candidate_options=[
            {
                "id": "custom_1",
                "title": "Custom Unmapped",
                "quantities": [{"item_code": "MYSTERY-CLADDING-99", "unit": "sqm", "quantity": 500.0}],
                "durationMonths": 8.0,
            }
        ],
    )
    assert res_unmapped["options"][0]["costCrInr"] is None
    assert res_unmapped["options"][0]["costStatus"] == "UNKNOWN"
    assert "MYSTERY-CLADDING-99" in res_unmapped["options"][0]["unpricedItemCodes"]


def test_rate_overrides_and_db_rates_rerank_lowest_cost(db_session):
    user, proj = _seed(db_session, project_type="building")
    metrics = {"boundaryAreaSqm": 1600.0}

    # Baseline default rates: RCC frame (option_a) is cheaper than Steel composite (option_c)
    res_base = build_site_tradeoff_studio(
        proj,
        metrics,
        floors=5,
        priority="lowest_cost",
        db=db_session,
        user_id=user.id,
    )
    assert res_base["recommendedOptionId"] == "option_a"

    # When concrete rate spikes via rate_overrides and steel drops, steel frame (option_c) becomes cheaper
    res_re = build_site_tradeoff_studio(
        proj,
        metrics,
        floors=5,
        priority="lowest_cost",
        db=db_session,
        user_id=user.id,
        rate_overrides={"CONC-M35": 55000.0, "STEEL-FE500": 40.0, "STEEL-STRUCT": 45.0},
    )
    assert res_re["recommendedOptionId"] == "option_c"

    # DB RateItem overrides are consulted dynamically
    db_session.add(
        RateItem(
            user_id=user.id,
            region="default",
            item_code="CONC-M35",
            item_name="Concrete M35",
            unit="m3",
            rate=55000.0,
            currency="INR",
        )
    )
    db_session.add(
        RateItem(
            user_id=user.id,
            region="default",
            item_code="STEEL-STRUCT",
            item_name="Structural Steel",
            unit="kg",
            rate=45.0,
            currency="INR",
        )
    )
    db_session.commit()
    res_db = build_site_tradeoff_studio(
        proj,
        metrics,
        floors=5,
        priority="lowest_cost",
        db=db_session,
        user_id=user.id,
    )
    assert res_db["recommendedOptionId"] == "option_c"
    assert res_db["rateBasis"]["usesFallbackDefaults"] is False


def test_hard_constraint_rejection_before_ranking_for_aisle_height_crane_and_envelope(db_session):
    user, proj = _seed(db_session, project_type="building")
    metrics = {"boundaryAreaSqm": 1800.0}

    # option_a has 5.4m clear aisle (cheapest), option_b has 6.4m, option_c has 8.0m.
    # Require min_aisle_width_m = 6.0 -> option_a MUST be rejected BEFORE ranking and NEVER recommended!
    res = build_site_tradeoff_studio(
        proj,
        metrics,
        floors=5,
        priority="lowest_cost",
        min_aisle_width_m=6.0,
        constraints=ImmutableUserConstraints(
            clear_eave_height_m=3.7,
            custom_locked_fields={"min_aisle_width_m": 6.0},
        ),
    )
    rejected_ids = {o["id"] for o in res["rejectedOptions"]}
    valid_ids = {o["id"] for o in res["options"]}
    assert "option_a" in rejected_ids
    assert "option_a" not in valid_ids
    assert res["recommendedOptionId"] != "option_a"
    rej_a = next(o for o in res["rejectedOptions"] if o["id"] == "option_a")
    assert "min_aisle_width_m" in rej_a["violatedConstraints"]
    assert "clear_eave_height_m" in rej_a["violatedConstraints"]
    assert rej_a["recommended"] is False

    # Rejected option must also be absent from all multiHeadingGroups
    for grp in res["multiHeadingGroups"].values():
        assert "option_a" not in grp["optionIds"]
        assert all(o["id"] != "option_a" for o in grp["options"])

    # Crane / footprint constraint impossible for all standard options -> all rejected
    res_all_rej = build_site_tradeoff_studio(
        proj,
        metrics,
        constraints=ImmutableUserConstraints(crane_capacity_t=25.0),
    )
    assert res_all_rej["options"] == []
    assert res_all_rej["recommendedOptionId"] is None
    assert len(res_all_rej["rejectedOptions"]) == 3


def test_multi_heading_ranking_shortlist_no_improvement_and_zero_mutation(db_session):
    user, proj = _seed(db_session, project_type="building", with_geometry=True)
    metrics = {"boundaryAreaSqm": 1600.0}
    metrics_snapshot = deepcopy(metrics)
    proj_name_before = proj.name

    res = build_site_tradeoff_studio(
        proj,
        metrics,
        floors=5,
        priority="greater_capacity",
        shortlist_option_ids=["option_a", "option_c"],
        source_revision_id=17,
    )
    assert res["sourceRevisionId"] == 17
    assert {o["id"] for o in res["options"]} == {"option_a", "option_c"}
    assert set(res["multiHeadingGroups"].keys()) == {"lowest_cost", "greater_capacity", "easier_construction"}
    assert res["multiHeadingGroups"]["lowest_cost"]["heading"] == "Lower Cost"
    assert res["multiHeadingGroups"]["greater_capacity"]["heading"] == "Greater Capacity"
    assert res["multiHeadingGroups"]["easier_construction"]["heading"] == "Easier Construction"

    # Greater capacity & easier construction priorities rank appropriately
    cap_opts = res["multiHeadingGroups"]["greater_capacity"]["options"]
    assert cap_opts[0]["capacityScore"] >= cap_opts[1]["capacityScore"]
    const_opts = res["multiHeadingGroups"]["easier_construction"]["options"]
    assert const_opts[0]["constructabilityScore"] >= const_opts[1]["constructabilityScore"]

    # Baseline already superior -> noOptionImprovesBaseline == True and no option recommended
    res_no_imp = build_site_tradeoff_studio(
        proj,
        metrics,
        floors=5,
        priority="lowest_cost",
        baseline_metrics={"costCrInr": 0.1, "durationMonths": 1.0, "siteFitScore": 99.0},
    )
    assert res_no_imp["noOptionImprovesBaseline"] is True
    assert res_no_imp["baselineComparisonMessage"] == "No option improves on current baseline"
    assert res_no_imp["recommendedOptionId"] is None
    assert all(o["recommended"] is False for o in res_no_imp["options"])

    # Zero state mutation on input dicts and project ORM
    assert metrics == metrics_snapshot
    assert proj.name == proj_name_before


def test_evidenced_measures_included_only_where_evidenced(db_session):
    # With real geometry -> space, time, and environment are evidenced & validate against Stage-1 contract
    _, proj_geo = _seed(db_session, project_type="building", with_geometry=True)
    res_ev = build_site_tradeoff_studio(proj_geo, {"boundaryAreaSqm": 1500.0}, floors=5)
    for opt in res_ev["options"]:
        axes = {m["axis"] for m in opt["evidencedMeasures"]}
        assert {"space", "time", "environment"}.issubset(axes)
        for m in opt["evidencedMeasures"]:
            EvidencedTradeoffMeasureContract.model_validate(m)

    # Without spatial geometry and with missing time/environment evidence -> omit unevidenced axes
    _, proj_bare = _seed(db_session, project_type="building", with_geometry=False)
    res_bare = build_site_tradeoff_studio(
        proj_bare,
        {"missingEvidenceAxes": ["time", "environment"]},
        floors=None,
    )
    for opt in res_bare["options"]:
        assert opt["evidencedMeasures"] == []


def test_non_mutating_when_called_with_plain_namespace():
    proj = SimpleNamespace(
        id=99,
        project_type="road",
        location_name="NH-48",
        alignment_geojson={"type": "LineString", "coordinates": [[77.1, 28.5], [77.105, 28.5]]},
        boundary_geojson=None,
        active_revision_id=7,
    )
    res = build_site_tradeoff_studio(proj, {"alignmentLengthM": 250.0}, priority="easier_construction")
    assert res["domain"] == "road"
    assert res["sourceRevisionId"] == 7
    assert res["recommendedOptionId"] == "modular_corridor"
