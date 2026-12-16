import pytest

from app.core.generator_capabilities import GENERATOR_CAPABILITY_MATRIX
from app.domain.routing_errors import InvalidDesignBasisError
from app.domain.structure_intent import ValidatedDesignBasis
from app.services.design.unified_engineering import evaluate_unified_engineering, validate_design_basis


@pytest.mark.parametrize("jurisdiction", ["IN", "US", "EU", "UK"])
def test_missing_checks_are_explicit_and_invalid_grade_rejected(jurisdiction):
    capability = GENERATOR_CAPABILITY_MATRIX["compiler.building_rcc_frame"]
    basis = ValidatedDesignBasis(jurisdiction=jurisdiction, materials={"structural_steel_grade": "unknown"})
    with pytest.raises(InvalidDesignBasisError):
        validate_design_basis(basis, capability)
    result = evaluate_unified_engineering({"components": [{}]}, {}, ValidatedDesignBasis(jurisdiction=jurisdiction), capability)
    assert result["state"] == "preliminary"
    checks = {check["check_id"]: check for check in result["checks"]}
    assert checks["editable_geometry"]["status"] == "PASS"
    assert checks["detailing_clearance"]["status"] == "NOT_APPLICABLE"
    assert checks["input.wind_speed_ms"]["status"] == "BLOCKED_MISSING_INPUT"
    assert checks["structural_and_discipline_utilization"]["status"] == "BLOCKED_MISSING_INPUT"


def test_all_17_categories_execute_engineering_audit_with_missing_and_full_inputs(monkeypatch):
    from types import SimpleNamespace
    from app.core.generator_capabilities import REGISTRY_GENERATION_CONTRACTS
    from app.domain.structure_intent import StructureGenerationIntent
    from app.services.design.unified_router import UnifiedStructureRouter

    monkeypatch.setattr("app.services.design.unified_context.load_project_dem", lambda _: None)
    router = UnifiedStructureRouter()
    project = SimpleNamespace(
        id=17, project_type="unclassified", center_lng=77.5945, center_lat=12.9715,
        origin_lng=None, origin_lat=None, offset_h_m=None,
        alignment_geojson={"type": "LineString", "coordinates": [[77.59, 12.97], [77.592, 12.971]]},
    )
    rep_by_cat = {}
    for contract in REGISTRY_GENERATION_CONTRACTS.values():
        if contract.registry_id.startswith("STRUC-") and contract.disposition == "generation" and contract.category_number not in rep_by_cat:
            rep_by_cat[contract.category_number] = contract.registry_id
    assert set(rep_by_cat) == set(range(1, 18))

    full_basis = ValidatedDesignBasis(
        jurisdiction="IN", soil_bearing_kpa=250.0, wind_speed_ms=44.0,
        seismic_zone="III", live_load_kpa=4.0,
    )
    for cat in range(1, 18):
        rid = rep_by_cat[cat]
        prep_missing = router.prepare(project, StructureGenerationIntent(master_registry_id=rid))
        doc_m, out_m = router.build_model(project, SimpleNamespace(id=cat, input_parameters_json={}), prep_missing)
        eval_m = out_m["engineering_evaluation"]
        assert eval_m["state"] == "preliminary"
        assert eval_m["requires_professional_signoff"] is True

        prep_full = router.prepare(project, StructureGenerationIntent(master_registry_id=rid, design_basis=full_basis))
        _, out_f = router.build_model(project, SimpleNamespace(id=cat, input_parameters_json={}), prep_full)
        eval_f = out_f["engineering_evaluation"]
        assert eval_f["state"] == "evaluated_preliminary", f"Category {cat} ({rid}) returned {eval_f}"
        assert eval_f["requires_professional_signoff"] is True
        util = next(c for c in eval_f["checks"] if c["check_id"] == "structural_and_discipline_utilization")
        assert util["status"] in ("PASS", "FAIL"), f"Category {cat} ({rid}) util status={util}"
