"""Tests for Plan 01 §1.1 Coverage Registry & Inventory API."""

from fastapi.testclient import TestClient

from app.core.coverage_registry import load_coverage_registry, search_coverage_registry
from app.main import app


def test_coverage_registry_accounts_for_all_source_entries():
    reg = load_coverage_registry()
    summary = reg["summary"]
    assert summary["master_structures_count"] == 479
    assert summary["master_categories_count"] == 17
    assert summary["component_collections_count"] == 12
    assert summary["component_groups_count"] == 84
    assert summary["component_sub_items_count"] == 685
    assert summary["asset_catalog_count"] == 197
    assert summary["asset_catalog_supports_generation_count"] == 14
    assert summary["archetypes_count"] == 15
    assert summary["total_registry_entries"] == 479 + 84 + 197 + 15

    ids = [e["registry_id"] for e in reg["entries"]]
    assert len(ids) == len(set(ids)), "All registry_id values must be unique and permanent"


def test_coverage_registry_search_filters():
    m20 = search_coverage_registry(query="fastener")
    assert m20["total_matched"] >= 1
    bridges = search_coverage_registry(query="cable-stayed", source_document="master_structures")
    assert any("cable" in e["raw_label"].lower() for e in bridges["entries"])
    det = search_coverage_registry(discipline="DET", source_document="component_list")
    assert len(det["entries"]) > 0
    assert all(e["discipline"] == "DET" for e in det["entries"])


def test_coverage_registry_api_endpoints():
    client = TestClient(app)
    r_sum = client.get("/api/catalog/coverage-registry/summary")
    assert r_sum.status_code == 200
    assert r_sum.json()["total_registry_entries"] == 775

    r_search = client.get("/api/catalog/coverage-registry", params={"q": "bolt", "limit": 20})
    assert r_search.status_code == 200
    body = r_search.json()
    assert body["total_matched"] >= 1
    assert len(body["entries"]) >= 1
