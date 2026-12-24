"""Comprehensive tests for W5-M1: Standards Lookup, SSRF/PII Guard, 7-Case Impact, Evidence & Reference Context."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
import socket
import subprocess
import sys
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
import httpx
from pydantic import ValidationError
import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.routes.standards import router as standards_router
from app.core.config import settings
from app.core.project_access import upsert_project_member
from app.core.security import get_current_user_id
from app.db.models import (
    AssistantDraftSession,
    AuditLog,
    Base,
    DesignScenario,
    ModelRevision,
    Project,
    ProjectEvent,
    ProjectHead,
    ReferenceSourceRecord,
    User,
)
from app.db.readiness import relational_contract_errors
from app.db.session import get_db
from app.services.assistant.reference_context import references, resolve_evidence
from app.services.assistant.storage import insert, rows
from app.services.governance.code_registry import REGISTERED_CODES
from app.services.governance.standards_impact import (
    CURRENT_SOLVER_VERSION,
    StandardCandidateInput,
    assess_standards_impact,
)
from app.services.governance.standards_lookup import (
    OFFICIAL_STANDARDS_DOMAINS,
    StandardLookupQuery,
    StandardsLookupSecurityError,
    StandardsSanitizationError,
    build_outbound_query_params,
    canonical_payload_sha256,
    lookup_standard,
    seed_or_upsert_reference_source_record,
    strip_private_content_for_lookup,
    validate_official_standards_url,
)
from app.services.site_profiles.evidence import EvidenceCollector, list_project_evidence
from test_site_workspace import profile, site_db

BACKEND_ROOT = Path(__file__).resolve().parents[1]


def _make_project_with_revision(
    db,
    *,
    owner_id: int = 1,
    project_id: int = 10,
    pinned_codes: list[dict[str, Any]] | None = None,
    solver_version: str = CURRENT_SOLVER_VERSION,
    jurisdiction: str = "IN",
    components: list[dict[str, Any]] | None = None,
    signed_off: bool = False,
) -> tuple[Project, ModelRevision]:
    if db.get(User, owner_id) is None:
        db.add(User(id=owner_id, name=f"User {owner_id}", email=f"u{owner_id}@standards.test"))
        db.flush()

    proj = Project(
        id=project_id,
        user_id=owner_id,
        name=f"Standards Project {project_id}",
        project_type="warehouse",
    )
    db.add(proj)
    db.flush()

    scen = DesignScenario(project_id=project_id, name="Main Scenario")
    db.add(scen)
    db.flush()

    default_cov = pinned_codes if pinned_codes is not None else [
        {
            "code_id": "IS_800_2007",
            "jurisdiction": "IN",
            "standard": "IS 800:2007",
            "edition": "3rd Revision (Reaffirmed)",
            "amendments": ["Amendment 1"],
            "catalog_edition": "SP6_1964",
            "check_coverage": {"flexure_and_shear": "SUPPORTED"},
            "unsupported_reasons": {},
        }
    ]
    default_comps = components if components is not None else [
        {
            "id": "col-1",
            "category": "columns",
            "metadata": {"element_uid": "uid-col-1", "standards": ["IS 800:2007"]},
        },
        {
            "id": "beam-1",
            "category": "beams",
            "metadata": {"element_uid": "uid-beam-1", "standards": ["IS 800:2007"]},
        },
    ]

    doc = {
        "components": default_comps,
        "metadata": {
            "jurisdiction": jurisdiction,
            "studios": {"structural": {"status": "published"}},
            "governance": {
                "readiness_state": "COMPUTATIONALLY_VERIFIED",
                "readiness_blockers": [],
                "compliance_claim_allowed": True,
                "compliance_disclaimer": "Verified under deterministic solver.",
                "assumed_inputs": [],
                "code_coverage": default_cov,
                "audit_entries": [],
                "independent_verification": None,
                "dependency_trace": [],
                "solver_version": solver_version,
            },
        },
    }
    rev = ModelRevision(
        project_id=project_id,
        design_scenario_id=scen.id,
        revision_number=1,
        document_json=doc,
        source="generated",
        user_id=owner_id,
    )
    db.add(rev)
    db.flush()

    head = ProjectHead(
        project_id=project_id,
        canonical_scenario_id=scen.id,
        head_revision_id=rev.id,
        head_etag='"rev-1"',
        collaborative_mode=True,
        event_sequence=0,
    )
    db.add(head)
    db.flush()

    if signed_off:
        db.add(
            AuditLog(
                user_id=owner_id,
                project_id=project_id,
                action="engineering.signoff",
                entity_type="model_revision",
                entity_id=str(rev.id),
                metadata_json={"status": "PROFESSIONALLY_APPROVED", "license_id": "PE-IN-9999"},
            )
        )
        db.flush()

    db.commit()
    return proj, rev


def test_migration_021_reference_source_records_schema(tmp_path):
    db_path = tmp_path / "mig_021.db"
    url = f"sqlite:///{db_path.as_posix()}"
    env = os.environ.copy()
    env["DATABASE_URL"] = url

    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "021"], cwd=BACKEND_ROOT, env=env, check=True)
    engine = create_engine(url)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == "021"
        inspector = inspect(conn)
        table = ReferenceSourceRecord.__table__
        assert inspector.has_table("reference_source_records")
        actual_cols = {c["name"]: c for c in inspector.get_columns("reference_source_records")}
        assert set(actual_cols) == set(table.columns.keys())
        for col in table.columns:
            assert not (not col.nullable and actual_cols[col.name]["nullable"])
        assert relational_contract_errors(inspector, table) == []

    # Verify downgrade 021 -> 020 and re-upgrade 020 -> 021 cleanly
    subprocess.run([sys.executable, "-m", "alembic", "downgrade", "020"], cwd=BACKEND_ROOT, env=env, check=True)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == "020"
        assert not inspect(conn).has_table("reference_source_records")

    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "021"], cwd=BACKEND_ROOT, env=env, check=True)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == "021"
        assert inspect(conn).has_table("reference_source_records")
    engine.dispose()


def test_official_domain_allowlist_and_ssrf_guards(db_session):
    assert len(OFFICIAL_STANDARDS_DOMAINS) == 18
    for dom in OFFICIAL_STANDARDS_DOMAINS:
        assert validate_official_standards_url(f"https://{dom}/standards/spec") == f"https://{dom}/standards/spec"

    for bad_url in (
        "http://bis.gov.in/standards/is-800",
        "https://evil.example.com/is-800",
        "https://bis.gov.in.evil.com/is-800",
        "https://sub.bis.gov.in/is-800",
        "https://user:pass@bis.gov.in/is-800",
        "https://bis.gov.in:8443/is-800",
        "https://127.0.0.1/is-800",
        "https://169.254.169.254/latest/meta-data",
        "https://10.0.0.1/internal",
        "https://[::1]/local",
        "https://localhost/admin",
    ):
        with pytest.raises(StandardsLookupSecurityError):
            validate_official_standards_url(bad_url)

    # DNS resolving to private IP must be blocked by SSRF guard
    def _private_dns(host, port, type=0):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.20.30.40", 443))]

    with pytest.raises(StandardsLookupSecurityError, match="private, loopback, or reserved"):
        lookup_standard(
            db_session,
            StandardLookupQuery(code_id="IS_800_2007"),
            offline_only=False,
            resolver=_private_dns,
        )

    # Redirect escape from allowlisted host to non-allowlisted or metadata IP must be blocked
    def _public_dns(host, port, type=0):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]

    def _redirect_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"Location": "http://169.254.169.254/latest/meta-data"})

    with pytest.raises(StandardsLookupSecurityError):
        lookup_standard(
            db_session,
            StandardLookupQuery(code_id="IS_800_2007"),
            offline_only=False,
            resolver=_public_dns,
            transport=httpx.MockTransport(_redirect_handler),
        )


def test_pii_and_private_content_sanitizer():
    # Extra private keys rejected by closed schema
    for forbidden_payload in (
        {"code_id": "IS_800_2007", "project_id": 42},
        {"code_id": "IS_800_2007", "user_id": 7},
        {"code_id": "IS_800_2007", "coordinates": [77.59, 12.97]},
        {"code_id": "IS_800_2007", "drawing": {"walls": []}},
        {"code_id": "IS_800_2007", "prompt": "Design a 10-storey warehouse"},
        {"code_id": "IS_800_2007", "site_data": {"sbc": 180}},
    ):
        with pytest.raises(ValidationError):
            StandardLookupQuery.model_validate(forbidden_payload)

    # Inline PII / coordinates / private tokens rejected inside string fields
    for bad_subject in (
        "Contact engineer@struvocivil.com for IS 800",
        "Site at 12.9716, 77.5946 steel beam",
        "Check project_id=42 roof truss",
        "Phone +1-555-234-5678 compliance",
    ):
        with pytest.raises((ValidationError, StandardsSanitizationError)):
            StandardLookupQuery(subject=bad_subject, jurisdiction="IN")

    # Stripping helper removes private keys and preserves only public query params
    clean_query, stripped = strip_private_content_for_lookup(
        {
            "code_id": "IS_800_2007",
            "jurisdiction": "in",
            "subject": "Lateral torsional buckling",
            "project_id": 99,
            "user_id": 12,
            "coordinates": [77.5, 12.9],
            "prompt": "Secret owner prompt",
            "drawing_data": {"components": []},
        }
    )
    assert set(stripped) == {"coordinates", "drawing_data", "project_id", "prompt", "user_id"}
    outbound = build_outbound_query_params(clean_query)
    assert outbound == {
        "code_id": "IS_800_2007",
        "subject": "Lateral torsional buckling",
        "jurisdiction": "IN",
    }


def test_offline_first_lookup_cache_ttl_expiry_and_no_executable_rules(db_session, monkeypatch):
    now = datetime(2026, 6, 1, 12, 0, 0, tzinfo=timezone.utc)
    raw_body = json.dumps(
        {
            "standard_name": "IS 800:2007",
            "edition": "3rd Revision (Reaffirmed)",
            "amendment": "Amendment 1",
            "jurisdiction": "IN",
            "local_adoption_status": "ADOPTED",
            "access_rights": "PUBLIC_OPEN",
            "python_code": "import os; os.system('evil')",
            "executable_rule": "lambda x: x * 999",
        }
    ).encode("utf-8")

    def _public_dns(host, port, type=0):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]

    def _ok_handler(request: httpx.Request) -> httpx.Response:
        assert "project_id" not in str(request.url)
        return httpx.Response(200, content=raw_body, headers={"content-type": "application/json"})

    res = lookup_standard(
        db_session,
        StandardLookupQuery(code_id="IS_800_2007"),
        offline_only=False,
        now_utc=now,
        resolver=_public_dns,
        transport=httpx.MockTransport(_ok_handler),
    )
    assert res.from_cache is False
    assert res.offline_fallback is False
    assert res.executable_rules_emitted is False
    assert res.content_sha256 == hashlib.sha256(raw_body).hexdigest()
    assert "python_code" not in res.metadata and "executable_rule" not in res.metadata
    assert "python_code" not in json.dumps(res.metadata)

    # Within TTL -> served from cache with no network
    monkeypatch.setattr(settings, "STANDARDS_OFFLINE_ONLY", True)
    cached_res = lookup_standard(
        db_session,
        StandardLookupQuery(code_id="IS_800_2007"),
        now_utc=now + timedelta(minutes=10),
    )
    assert cached_res.from_cache is True
    assert cached_res.offline_fallback is True
    assert cached_res.content_sha256 == res.content_sha256
    assert cached_res.unresolved_question is None

    # Expired TTL in offline mode -> still serves cached record with explicit unresolved_question
    stale_res = lookup_standard(
        db_session,
        StandardLookupQuery(code_id="IS_800_2007"),
        cache_ttl_seconds=60,
        now_utc=now + timedelta(hours=2),
    )
    assert stale_res.from_cache is True
    assert stale_res.offline_fallback is True
    assert stale_res.unresolved_question is not None

    # Network failure on remote fetch falls back to cache with offline_fallback=True
    monkeypatch.setattr(settings, "STANDARDS_OFFLINE_ONLY", False)

    def _failing_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("upstream unreachable")

    fallback_res = lookup_standard(
        db_session,
        StandardLookupQuery(code_id="IS_800_2007"),
        cache_ttl_seconds=60,
        now_utc=now + timedelta(hours=3),
        resolver=_public_dns,
        transport=httpx.MockTransport(_failing_handler),
    )
    assert fallback_res.from_cache is True
    assert fallback_res.offline_fallback is True
    assert fallback_res.unresolved_question is not None


def test_standards_impact_all_7_cases_and_no_signoff_transfer(db_session):
    # Project pinned to an older IS 800 edition, current ACI_318_19, and prior PE sign-off
    proj, rev = _make_project_with_revision(
        db_session,
        project_id=20,
        signed_off=True,
        solver_version="struvocivil-solver/1.0.0",
        pinned_codes=[
            {
                "code_id": "IS_800_2007",
                "jurisdiction": "IN",
                "standard": "IS 800:2007",
                "edition": "2007 Base",
                "amendments": [],
                "catalog_edition": "SP6_1964",
                "check_coverage": {"flexure_and_shear": "SUPPORTED"},
                "unsupported_reasons": {},
            },
            {
                "code_id": "IS_456_2000",
                "jurisdiction": "IN",
                "standard": "IS 456:2000",
                "edition": "4th Revision (Reaffirmed 2025)",
                "amendments": [],
                "catalog_edition": None,
                "check_coverage": {"pedestal_bearing_and_footing_flexure": "SUPPORTED"},
                "unsupported_reasons": {},
            },
            {
                "code_id": "IS_2062_2011",
                "jurisdiction": "IN",
                "standard": "IS 2062:2011",
                "edition": "2011",
                "amendments": ["Thickness-tiered fy/fu", "Through-thickness Z15/Z25/Z35"],
                "catalog_edition": "IS_2062_2011",
                "check_coverage": {"thickness_tiered_yield": "SUPPORTED"},
                "unsupported_reasons": {},
            },
            {
                "code_id": "IS_1893_PART_1_2016",
                "jurisdiction": "IN",
                "standard": "IS 1893 (Part 1):2016",
                "edition": "6th Revision (In force)",
                "amendments": [],
                "catalog_edition": None,
                "check_coverage": {"seismic_base_shear_drift": "SUPPORTED"},
                "unsupported_reasons": {},
            },
            {
                "code_id": "IS_875_PART_1_3_2015",
                "jurisdiction": "IN",
                "standard": "IS 875 (Part 1-3):2015",
                "edition": "Part 1 (1987), Part 2 (1987), Part 3 (2015)",
                "amendments": [],
                "catalog_edition": None,
                "check_coverage": {"wind_speed_pressure_uplift": "SUPPORTED"},
                "unsupported_reasons": {},
            },
            {
                "code_id": "IS_13920_2016",
                "jurisdiction": "IN",
                "standard": "IS 13920:2016",
                "edition": "1st Revision (2016)",
                "amendments": [],
                "catalog_edition": None,
                "check_coverage": {"ductile_beam_flexure_shear": "SUPPORTED"},
                "unsupported_reasons": {},
            },
        ],
    )

    sha_ok = "a" * 64
    sha_exp = "b" * 64

    # 1. UNCHANGED (matching solver version first)
    unchanged_res = assess_standards_impact(
        db_session,
        project_id=proj.id,
        revision_id=rev.id,
        current_solver_version="struvocivil-solver/1.0.0",
        candidates=[
            StandardCandidateInput(
                source_key="IS_456_2000",
                latest_edition="4th Revision (Reaffirmed 2025)",
                local_adoption_status="ADOPTED",
                access_rights="PUBLIC_OPEN",
                source_sha256=sha_ok,
            )
        ],
        stage_draft=True,
        emit_events=False,
    )
    assert unchanged_res.items[0].impact_status == "UNCHANGED"
    assert unchanged_res.staged_draft_id is None
    assert unchanged_res.signoff_transferred is False

    # 2. NOT_ADOPTED_OR_INAPPLICABLE + 3. APPLICABLE_SUPPORTED + 4. APPLICABLE_UNSUPPORTED
    # + 5. ACCESS_EXPIRED & SOURCE_UNAVAILABLE + 6. SOLVER_SUPERSEDED + 7. OUT_OF_SCOPE
    full_res = assess_standards_impact(
        db_session,
        project_id=proj.id,
        revision_id=rev.id,
        current_solver_version=CURRENT_SOLVER_VERSION,
        assessment_date="2026-06-01",
        candidates=[
            # Case 2: Published draft/future effective date -> NOT_ADOPTED_OR_INAPPLICABLE
            StandardCandidateInput(
                source_key="IS_13920_2016",
                latest_edition="2nd Revision (2026)",
                effective_date="2027-01-01",
                local_adoption_status="PENDING",
                access_rights="PUBLIC_OPEN",
                source_sha256=sha_ok,
            ),
            # Case 3: Applicable edition supported in REGISTERED_CODES -> APPLICABLE_SUPPORTED
            StandardCandidateInput(
                source_key="IS_800_2007",
                latest_edition=REGISTERED_CODES["IS_800_2007"].edition,
                amendment="Amendment 1",
                local_adoption_status="ADOPTED",
                access_rights="PUBLIC_OPEN",
                source_sha256=sha_ok,
            ),
            # Case 4: Applicable unsupported new amendment -> APPLICABLE_UNSUPPORTED
            StandardCandidateInput(
                source_key="IS_2062_2011",
                latest_edition="2011",
                amendment="Amendment 99 (Unimplemented High-Temp)",
                local_adoption_status="ADOPTED",
                access_rights="PUBLIC_OPEN",
                source_sha256=sha_ok,
            ),
            # Case 5a: Expired access -> ACCESS_EXPIRED
            StandardCandidateInput(
                source_key="IS_1893_PART_1_2016",
                latest_edition="6th Revision (In force)",
                access_rights="EXPIRED",
                status="EXPIRED",
                offline_fallback=True,
                source_sha256=sha_exp,
            ),
            # Case 5b: Unavailable source -> SOURCE_UNAVAILABLE
            StandardCandidateInput(
                source_key="IS_875_PART_1_3_2015",
                latest_edition=None,
                access_rights="UNAVAILABLE",
                status="UNAVAILABLE",
                offline_fallback=True,
            ),
            # Case 6: Unchanged edition but older solver_version -> SOLVER_SUPERSEDED
            StandardCandidateInput(
                source_key="IS_456_2000",
                latest_edition="4th Revision (Reaffirmed 2025)",
                local_adoption_status="ADOPTED",
                access_rights="PUBLIC_OPEN",
                source_sha256=sha_ok,
            ),
            # Case 7: Out-of-scope standard (e.g. UK marine standard on an IN warehouse) -> OUT_OF_SCOPE
            StandardCandidateInput(
                source_key="BS_6349_2013",
                latest_edition="2013+A1:2018",
                jurisdiction="UK",
                local_adoption_status="ADOPTED",
                access_rights="PUBLIC_OPEN",
                source_sha256=sha_ok,
            ),
        ],
        stage_draft=True,
        emit_events=True,
    )

    by_key = {item.source_key: item for item in full_res.items}
    assert by_key["IS_13920_2016"].impact_status == "NOT_ADOPTED_OR_INAPPLICABLE"
    assert by_key["IS_800_2007"].impact_status == "APPLICABLE_SUPPORTED"
    assert set(by_key["IS_800_2007"].affected_element_ids) == {"uid-col-1", "uid-beam-1"}
    assert by_key["IS_2062_2011"].impact_status == "APPLICABLE_UNSUPPORTED"
    assert by_key["IS_1893_PART_1_2016"].impact_status == "ACCESS_EXPIRED"
    assert by_key["IS_1893_PART_1_2016"].source_sha256 == sha_exp
    assert by_key["IS_875_PART_1_3_2015"].impact_status == "SOURCE_UNAVAILABLE"
    assert by_key["IS_456_2000"].impact_status == "SOLVER_SUPERSEDED"
    assert by_key["BS_6349_2013"].impact_status == "OUT_OF_SCOPE"

    # Never transfer PROFESSIONALLY_APPROVED onto updated drafts
    assert full_res.signoff_transferred is False
    assert full_res.prior_signoff_present is True
    assert full_res.prior_signoff_invalidated is True
    assert all(item.signoff_transferred is False for item in full_res.items)

    # Compliance claim blocked on unsupported amendment
    assert full_res.compliance_claim_blocked is True
    assert any("IS 2062:2011" in c for c in full_res.blocked_clauses)

    # Isolated update draft staged; ProjectHead untouched
    assert full_res.staged_draft_id is not None
    draft_row = db_session.get(AssistantDraftSession, full_res.staged_draft_id)
    assert draft_row is not None and draft_row.status == "ACTIVE"
    assert db_session.get(ProjectHead, proj.id).head_revision_id == rev.id
    assert full_res.staged_draft["reviewPackage"]["readinessState"] != "PROFESSIONALLY_APPROVED"
    assert full_res.staged_draft["reviewPackage"]["signoffTransferred"] is False

    # SSE event emitted for standards.update_detected
    events = db_session.query(ProjectEvent).filter_by(project_id=proj.id, event_type="standards.update_detected").all()
    assert len(events) == 1
    assert events[0].payload_json["signoffTransferred"] is False


def test_evidence_standards_and_superseded_retention(site_db):
    collector = EvidenceCollector(1)
    e1 = collector.add_standard_evidence(
        record_kind="STANDARD",
        source_key="IS_800_2007",
        standard_name="IS 800:2007",
        edition="2007 Base",
        jurisdiction="IN",
        publisher="Bureau of Indian Standards",
        source_url="https://bis.gov.in/standards/is-800-2007",
        access_rights="PUBLIC_OPEN",
        local_adoption_status="ADOPTED",
    )
    e2 = collector.add_standard_evidence(
        record_kind="AMENDMENT",
        source_key="IS_800_2007",
        standard_name="IS 800:2007",
        edition="3rd Revision (Reaffirmed)",
        amendment="Amendment 1",
        jurisdiction="IN",
        publisher="Bureau of Indian Standards",
        source_url="https://bis.gov.in/standards/is-800-2007-am1",
        access_rights="PUBLIC_OPEN",
        local_adoption_status="ADOPTED",
        supersedes_id=e1,
    )
    e3 = collector.add_standard_evidence(
        record_kind="PRODUCT_NOTICE",
        source_key="PROD_CHILLER_X1",
        standard_name="ASHRAE Chiller Safety Bulletin",
        edition="2026-04",
        jurisdiction="US",
        publisher="ASHRAE",
        source_url="https://ashrae.org/notices/chiller-x1",
        access_rights="PUBLIC_OPEN",
        local_adoption_status="ADOPTED",
    )
    collector.persist(site_db)
    site_db.commit()

    all_ev = list_project_evidence(site_db, 1, include_superseded=True)
    by_id = {r["id"]: r for r in all_ev}
    assert e1 in by_id and e2 in by_id and e3 in by_id
    # Original superseded record is retained and flagged as superseded
    assert by_id[e1]["superseded"] is True
    assert by_id[e2]["superseded"] is False
    assert by_id[e2]["supersedesId"] == e1
    assert by_id[e3]["observation"]["recordKind"] == "PRODUCT_NOTICE"

    # Also verify ReferenceSourceRecord retains superseded edition rows
    r1 = seed_or_upsert_reference_source_record(
        site_db,
        source_key="AISC_360_22",
        publisher="AISC",
        domain="aisc.org",
        source_url="https://aisc.org/standards/aisc-360-16",
        jurisdiction="US",
        standard_name="ANSI/AISC 360",
        edition="2016",
    )
    r2 = seed_or_upsert_reference_source_record(
        site_db,
        source_key="AISC_360_22",
        publisher="AISC",
        domain="aisc.org",
        source_url="https://aisc.org/standards/aisc-360-22",
        jurisdiction="US",
        standard_name="ANSI/AISC 360-22",
        edition="2022",
    )
    site_db.commit()
    site_db.refresh(r1)
    assert r1.status == "SUPERSEDED"
    assert r1.superseded_by_id == r2.id
    assert r2.status == "ACTIVE"


def test_reference_context_uncapped_beyond_8_and_20_records(site_db):
    data = profile(site_db)[3]["version"]
    profile_version_id = data["id"]

    collector = EvidenceCollector(1)
    new_ids: list[str] = []
    for i in range(25):
        eid = collector.add(
            {"kind": "USER_PROVIDED", "sourceRecordId": f"doc-{i}", "actorId": "1"},
            {"note": f"Evidence item {i}"},
        )
        new_ids.append(eid)
    collector.persist(site_db)
    for eid in new_ids:
        insert(site_db, "site_profile_evidence", id=f"spe-{eid[:16]}", project_id=1, profile_version_id=profile_version_id, evidence_id=eid)
    site_db.commit()

    context = {"siteProfileVersionId": profile_version_id}
    refs = references(site_db, 1, context)
    assert len(refs["evidenceReference"]) >= 25

    resolved = resolve_evidence(site_db, 1, context, [], [], [])
    assert len(resolved) >= 25
    assert set(new_ids).issubset(set(resolved))


def test_standards_api_routes_rbac_lookup_and_impact(db_session):
    owner = User(id=1, name="Owner", email="owner@standards.test")
    editor = User(id=2, name="Editor", email="editor@standards.test")
    viewer = User(id=3, name="Viewer", email="viewer@standards.test")
    outsider = User(id=4, name="Outsider", email="outsider@standards.test")
    db_session.add_all([owner, editor, viewer, outsider])
    db_session.flush()

    proj, rev = _make_project_with_revision(db_session, owner_id=1, project_id=30, signed_off=True)
    upsert_project_member(db_session, proj, 2, "editor", ["structural"])
    upsert_project_member(db_session, proj, 3, "viewer", ["structural"])
    seed_or_upsert_reference_source_record(
        db_session,
        source_key="IS_800_2007",
        publisher="Bureau of Indian Standards",
        domain="bis.gov.in",
        source_url="https://bis.gov.in/standards/is-800-2007",
        jurisdiction="IN",
        standard_name="IS 800:2007",
        edition="3rd Revision (Reaffirmed)",
        amendment="Amendment 1",
    )
    db_session.commit()

    current_uid = {"id": 1}
    app = FastAPI()
    app.include_router(standards_router)
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_current_user_id] = lambda: current_uid["id"]

    with TestClient(app) as client:
        # Non-member -> 404
        current_uid["id"] = 4
        assert client.get("/api/projects/30/standards/status").status_code == 404

        # Viewer -> 200 on status & lookup, 403 on assess-impact with stage_draft=True
        current_uid["id"] = 3
        st_resp = client.get("/api/projects/30/standards/status?offline_only=true")
        assert st_resp.status_code == 200
        st_data = st_resp.json()
        assert st_data["signoffTransferred"] is False
        assert st_data["signoffWarning"] == "Existing PE/SE sign-off does not transfer"

        lk_resp = client.post(
            "/api/projects/30/standards/lookup?offline_only=true",
            json={"code_id": "IS_800_2007", "jurisdiction": "IN"},
        )
        assert lk_resp.status_code == 200
        assert lk_resp.json()["offline_fallback"] is True
        assert lk_resp.json()["executable_rules_emitted"] is False

        # PII / SSRF rejection at API boundary
        assert client.post(
            "/api/projects/30/standards/lookup",
            json={"code_id": "IS_800_2007", "project_id": 30},
        ).status_code == 422
        assert client.post(
            "/api/projects/30/standards/lookup",
            json={"source_url": "https://169.254.169.254/latest/meta-data"},
        ).status_code in (400, 422)

        assert client.post(
            "/api/projects/30/standards/assess-impact",
            json={"stage_draft": True},
        ).status_code == 403

        # Editor -> 200 on assess-impact with stage_draft=True
        current_uid["id"] = 2
        imp_resp = client.post(
            "/api/projects/30/standards/assess-impact",
            json={
                "revision_id": rev.id,
                "studio_id": "structural",
                "stage_draft": True,
                "candidates": [
                    {
                        "source_key": "IS_800_2007",
                        "latest_edition": "3rd Revision (Reaffirmed)",
                        "amendment": "Amendment 1",
                        "local_adoption_status": "ADOPTED",
                        "access_rights": "PUBLIC_OPEN",
                    }
                ],
                "current_solver_version": "struvocivil-solver/2.5.0",
            },
        )
        assert imp_resp.status_code == 200
        imp_data = imp_resp.json()
        assert imp_data["signoffTransferred"] is False
        assert imp_data["signoffWarning"] == "Existing PE/SE sign-off does not transfer"
        assert imp_data["items"][0]["impactStatus"] == "SOLVER_SUPERSEDED"
        assert imp_data["stagedDraftId"] is not None


def test_www_alias_redirect_allowed_and_status_fallback_avoids_http_500(db_session, monkeypatch):
    assert validate_official_standards_url("https://www.iso.org/standard/83610.html") == "https://www.iso.org/standard/83610.html"
    for bad_sub in (
        "https://evil.iso.org/standard/83610.html",
        "https://www.bis.gov.in.evil.com/is-800",
        "http://www.iso.org/standard/83610.html",
    ):
        with pytest.raises(StandardsLookupSecurityError):
            validate_official_standards_url(bad_sub)

    def _public_dns(host, port, type=0):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]

    def _www_redirect(request: httpx.Request) -> httpx.Response:
        if request.url.host == "iso.org":
            return httpx.Response(301, headers={"Location": "https://www.iso.org/standard/eurocode-3.json"})
        return httpx.Response(
            200,
            content=json.dumps(
                {
                    "standard_name": "ISO / Eurocode Reference",
                    "edition": "2024",
                    "jurisdiction": "EU",
                    "local_adoption_status": "ADOPTED",
                    "access_rights": "PUBLIC_OPEN",
                }
            ).encode("utf-8"),
            headers={"content-type": "application/json"},
        )

    res_redir = lookup_standard(
        db_session,
        StandardLookupQuery(source_url="https://iso.org/standard/eurocode-3"),
        offline_only=False,
        resolver=_public_dns,
        transport=httpx.MockTransport(_www_redirect),
    )
    assert res_redir.domain == "www.iso.org"
    assert res_redir.from_cache is False

    # GET /api/projects/{id}/standards/status gracefully falls back instead of HTTP 500 when live check hits blocked redirect
    user = User(id=91, name="Status Owner", email="status_owner@standards.test")
    db_session.add(user)
    db_session.flush()
    proj, _ = _make_project_with_revision(db_session, owner_id=91, project_id=91, signed_off=False)
    seed_or_upsert_reference_source_record(
        db_session,
        source_key="IS_800_2007",
        publisher="Bureau of Indian Standards",
        domain="bis.gov.in",
        source_url="https://bis.gov.in/standards/is-800-2007",
        jurisdiction="IN",
        standard_name="IS 800:2007",
        edition="3rd Revision (Reaffirmed)",
        amendment="Amendment 1",
    )
    db_session.commit()

    def _raise_redirect_guard(*args, **kwargs):
        raise StandardsLookupSecurityError("SSRF_REDIRECT_BLOCKED", "Blocked redirect test")

    import app.api.routes.standards as standards_route_mod

    original_assess = standards_route_mod.assess_standards_impact

    def _guarded_assess(*args, **kwargs):
        if kwargs.get("offline_only") is not True:
            _raise_redirect_guard()
        return original_assess(*args, **kwargs)

    monkeypatch.setattr(standards_route_mod, "assess_standards_impact", _guarded_assess)

    app = FastAPI()
    app.include_router(standards_router)
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_current_user_id] = lambda: 91

    with TestClient(app) as client:
        # Default GET /status uses fast cache/offline read (avoids 70s+ blocking workspace loads)
        st_fast = client.get(f"/api/projects/{proj.id}/standards/status")
        assert st_fast.status_code == 200, st_fast.text
        assert st_fast.json()["offlineOnly"] is True

        # Explicit live check (?offline_only=false) gracefully falls back instead of HTTP 500
        st_resp = client.get(f"/api/projects/{proj.id}/standards/status?offline_only=false")
        assert st_resp.status_code == 200, st_resp.text
        st_json = st_resp.json()
        assert "liveFetchFallbackReason" in st_json
        assert any("unavailable" in n.lower() for n in st_json.get("advisoryNotices", []))
