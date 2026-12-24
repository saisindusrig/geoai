"""Gate 2 Challenger Regression Tests: Ingestion Security, Jargon Linter Bypass,
Solver Isolation Guard Bypass, Concurrency/LRU Race, IDOR & Dimension Conflicts.
"""

from __future__ import annotations

import hashlib
import io
import json
import struct
from concurrent.futures import ThreadPoolExecutor, as_completed
from uuid import uuid4

import ezdxf
import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app.api.routes import site_assistant as route
from app.core.config import settings
from app.core.security import get_current_user_id
from app.db.models import Project
from app.db.session import get_db
from app.services.assistant import site_provider, site_tools
from app.services.assistant.jargon_linter import lint_plain_english
from app.services.assistant.steel_intelligence import (
    SteelIntelligenceAdapter,
    validate_clarification_questions_plain_english,
)
from app.services.governance.solver_guard import (
    SolverIsolationError,
    sanitize_tool_proposal,
)
from app.services.ingestion import store as ingest_store
from app.services.ingestion.gateway import ingest_attachment
from test_engineering_guidance import prepare
from test_site_workspace import site_db  # noqa: F401


def _make_app(db_session, user_id_getter) -> FastAPI:
    app = FastAPI()
    app.include_router(route.router)
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_current_user_id] = user_id_getter
    return app


@pytest.fixture
def challenger_env(site_db, tmp_path, monkeypatch):  # noqa: F811
    prepare(site_db)
    # Add a second project owned by User 1 for cross-project IDOR probes
    site_db.add(Project(id=3, user_id=1, name="User1 Second Project", project_type="building"))
    site_db.commit()

    storage_dir = tmp_path / "storage"
    storage_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "LOCAL_STORAGE_DIR", str(storage_dir))
    monkeypatch.setattr(settings, "ASSISTANT_HISTORY_DB", str(tmp_path / "history.db"))
    monkeypatch.setattr(settings, "ASSISTANT_INFERENCE_APPROVED", True)
    monkeypatch.setattr(settings, "ASSISTANT_BUDGET_USD", 2.0)
    monkeypatch.setattr(settings, "ASSISTANT_DAILY_TOKENS", 1_000_000)
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-only-no-network")
    monkeypatch.setattr(settings, "GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta")

    async def catalogue():
        return list(site_provider.MODELS)

    monkeypatch.setattr(route.gemini, "available_assistant_models", catalogue)
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("Unmocked network forbidden")),
    )

    active_user = {"id": 1}
    app = _make_app(site_db, lambda: active_user["id"])
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client, site_db, monkeypatch, app, active_user, storage_dir


def _make_crisp_png() -> bytes:
    img = Image.new("RGB", (128, 128), "white")
    draw = ImageDraw.Draw(img)
    draw.rectangle([10, 10, 118, 118], outline="black", width=4)
    draw.line([(10, 64), (118, 64)], fill="black", width=3)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_dxf(
    *,
    insunits: int = 4,
    span_x: float = 18000.0,
    span_y: float = 30000.0,
    zero_extent: bool = False,
    huge_overflow: bool = False,
) -> bytes:
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = insunits
    doc.layers.add("GRID")
    msp = doc.modelspace()
    if zero_extent:
        msp.add_line((0.0, 0.0), (0.0, 0.0), dxfattribs={"layer": "GRID"})
    elif huge_overflow:
        msp.add_line((-1e308, 0.0), (1e308, 0.0), dxfattribs={"layer": "GRID"})
    else:
        msp.add_line((0.0, 0.0), (span_x, 0.0), dxfattribs={"layer": "GRID"})
        msp.add_line((0.0, 0.0), (0.0, span_y), dxfattribs={"layer": "GRID"})
    buf = io.StringIO()
    doc.write(buf)
    return buf.getvalue().encode("utf-8")


def _ingest(client: TestClient, filename: str, content: bytes, *, project_id: int | None = 1):
    data = {"project_id": str(project_id)} if project_id is not None else {}
    return client.post(
        "/api/assistant/attachments/ingest",
        files={"file": (filename, content, "application/octet-stream")},
        data=data,
    )


# ---------------------------------------------------------------------------
# 1. Ingestion Security, Path Traversal, Polyglots, Concurrency & IDOR
# ---------------------------------------------------------------------------


def test_path_traversal_filenames_sanitized_and_uuid_stored(challenger_env):
    client, _db, _mp, _app, _user, storage_dir = challenger_env

    for fname, data in [
        ("../../etc/passwd.dxf", _make_dxf(insunits=4, span_x=24000.0, span_y=30000.0)),
        (r"C:\evil\foo.png", _make_crisp_png()),
        (r"..\..\evil\bar.png", _make_crisp_png()),
    ]:
        r = _ingest(client, fname, data)
        assert r.status_code == 200, r.text
        fn = r.json()["filename"]
        assert "/" not in fn and "\\" not in fn and ".." not in fn

    for bad_name in ("foo.png\x00.exe", "..."):
        r = _ingest(client, bad_name, _make_crisp_png())
        assert r.status_code == 422

    # Ensure no files escaped assistant_ingest
    ingest_root = (storage_dir / "assistant_ingest").resolve()
    for p in ingest_root.rglob("*.bin"):
        assert p.resolve().parent == ingest_root


def test_polyglot_spoofed_magic_and_external_uris_quarantined_or_rejected(challenger_env):
    client, *_ = challenger_env

    quarantine_cases = [
        ("png_garbage.png", b"\x89PNG\r\n\x1a\n" + b"GARBAGE_NOT_AN_IHDR"),
        ("png_polyglot.png", b"\x89PNG\r\n\x1a\n<html><script>alert(1)</script></html>"),
        ("jpg_garbage.jpg", b"\xff\xd8\xff\xe0" + b"NOT_A_JPEG"),
        ("webp_garbage.webp", b"RIFF\x14\x00\x00\x00WEBPVP8 " + b"\x00" * 12),
        ("gltf_file.gltf", json.dumps({"asset": {"version": "2.0"}, "buffers": [{"uri": "file:///etc/passwd", "byteLength": 10}]}).encode()),
        ("gltf_http.gltf", json.dumps({"asset": {"version": "2.0"}, "images": [{"uri": "http://169.254.169.254/latest"}]}).encode()),
        ("dxf_bin_garbage.dxf", b"AutoCAD Binary DXF\r\n\x1a\x00" + b"\xff" * 64),
        ("pdf_empty.pdf", b"%PDF-1.4\n%%EOF\n"),
    ]
    for fname, payload in quarantine_cases:
        r = _ingest(client, fname, payload)
        assert r.status_code == 200, f"{fname}: {r.status_code} {r.text}"
        assert r.json()["quarantined"] is True, f"{fname} should be quarantined"

    r_bad_flate = _ingest(
        client,
        "pdf_bad_flate.pdf",
        b"%PDF-1.4\n1 0 obj\n<< /Length 10 /Filter /FlateDecode >>\nstream\nBADZLIB\nendstream\nendobj\n",
    )
    assert r_bad_flate.status_code == 200
    assert r_bad_flate.json()["requires_clarification"] is True

    reject_cases = [
        ("zip_as_dxf.dxf", b"PK\x03\x04\x14\x00\x00\x00\x08\x00", 422),
        ("zip_as_stl.stl", b"PK\x03\x04\x14\x00\x00\x00\x08\x00", 422),
        ("zip_as_txt.txt", b"PK\x03\x04\x14\x00\x00\x00\x08\x00", 422),
        ("empty.dxf", b"", 422),
        ("huge.pdf", b"%PDF-1.4\n" + b"0" * (25 * 1024 * 1024 + 8), 413),
    ]
    for fname, payload, expected_code in reject_cases:
        r = _ingest(client, fname, payload)
        assert r.status_code == expected_code, f"{fname}: got {r.status_code}"


def test_concurrent_multipart_uploads_and_lru_eviction_race(challenger_env):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.db.models import Base, User

    _client, _db, _mp, _app, _user, storage_dir = challenger_env
    # Use a real file-backed SQLite engine so each thread gets its own SQLite connection
    # instead of sharing a single StaticPool connection across threads.
    conc_db_path = storage_dir.parent / "concurrent_app.db"
    conc_engine = create_engine(
        f"sqlite:///{conc_db_path}",
        connect_args={"check_same_thread": False, "timeout": 10},
    )
    Base.metadata.create_all(bind=conc_engine)
    SessionFactory = sessionmaker(bind=conc_engine, autoflush=False, autocommit=False)
    seed = SessionFactory()
    try:
        seed.add(User(id=1, name="One", email="one@site.test"))
        seed.flush()
        seed.add(Project(id=1, user_id=1, name="Site", project_type="building"))
        seed.commit()
    finally:
        seed.close()

    def _per_request_db():
        session = SessionFactory()
        try:
            yield session
        finally:
            session.close()

    app_local = FastAPI()
    app_local.include_router(route.router)
    app_local.dependency_overrides[get_db] = _per_request_db
    app_local.dependency_overrides[get_current_user_id] = lambda: 1

    def upload_worker(idx: int) -> int:
        with TestClient(app_local, raise_server_exceptions=False) as tc:
            resp = tc.post(
                "/api/assistant/attachments/ingest",
                files={"file": (f"conc_{idx}.png", _make_crisp_png(), "image/png")},
                data={"project_id": "1"},
            )
            return resp.status_code

    try:
        with ThreadPoolExecutor(max_workers=8) as ex:
            codes = [f.result() for f in as_completed([ex.submit(upload_worker, i) for i in range(16)])]
        assert all(c == 200 for c in codes), codes
    finally:
        conc_engine.dispose()

    def lru_worker(idx: int) -> str:
        payload = b"%PDF-1.4\n" + bytes([65 + (idx % 26)]) * 4096
        aid = f"race-{idx}-{uuid4().hex[:8]}"
        summ = ingest_store.IngestedAttachmentSummary(
            attachment_id=aid,
            filename=f"r_{idx}.pdf",
            sha256=hashlib.sha256(payload).hexdigest(),
            byte_size=len(payload),
            detected_format="pdf_vector",
            quarantined=False,
            provenance_tag="CAD_PARSED",
        )
        ingest_store.save_attachment(
            user_id=1,
            project_id=1,
            summary=summ,
            raw_bytes=payload,
            max_total_bytes=12_000,
        )
        return aid

    with ThreadPoolExecutor(max_workers=8) as ex:
        aids = [f.result() for f in as_completed([ex.submit(lru_worker, i) for i in range(24)])]

    stats = ingest_store.cache_stats()
    assert stats["total_bytes"] <= 12_000
    readable = 0
    for aid in aids:
        try:
            s, blob = ingest_store.read_attachment_bytes(aid, user_id=1, project_id=1)
            assert len(blob) == s.byte_size
            readable += 1
        except ingest_store.AttachmentNotFoundError:
            pass
    assert readable >= 1


def test_idor_cross_user_and_cross_project_attachment_isolation(challenger_env):
    client, _db, mp, _app, active_user, _ = challenger_env
    mp.setattr(
        site_provider,
        "stream",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("Provider must not run on IDOR")),
    )

    r_own = _ingest(client, "u1.png", _make_crisp_png(), project_id=1)
    assert r_own.status_code == 200
    att_id = r_own.json()["attachment_id"]

    # User 2 cannot ingest into User 1's project
    active_user["id"] = 2
    r_cross_ingest = _ingest(client, "evil.png", _make_crisp_png(), project_id=1)
    assert r_cross_ingest.status_code in (403, 404)

    # User 2 cannot reuse User 1's attachment_id in /turn across any project_id
    for pid in (None, 1, 2):
        r_turn = client.post(
            "/api/assistant/turn",
            json={
                "request_id": str(uuid4()),
                "message": "Read this",
                "page": "/dashboard",
                "project_id": pid,
                "attachment_ids": [att_id],
            },
        )
        assert r_turn.status_code in (403, 404)

    # User 1 cannot reuse project 1's attachment in project 3
    active_user["id"] = 1
    r_cross_proj = client.post(
        "/api/assistant/turn",
        json={
            "request_id": str(uuid4()),
            "message": "Read this",
            "page": "/projects/3/workspace",
            "project_id": 3,
            "attachment_ids": [att_id],
        },
    )
    assert r_cross_proj.status_code == 403


# ---------------------------------------------------------------------------
# 2. Reproducible Bug Regressions (Uncovered in Gate 2 Empirical Probes)
# ---------------------------------------------------------------------------


def test_dxf_infinite_span_overflow_does_not_500(challenger_env):
    """Regression: DXF with -1e308..+1e308 coordinates causes span_x=inf and unhandled HTTP 500."""
    client, *_ = challenger_env
    r = _ingest(client, "huge_span.dxf", _make_dxf(insunits=6, huge_overflow=True))
    assert r.status_code != 500, f"Unhandled HTTP 500 on DXF span overflow: {r.text}"
    assert r.status_code in (200, 422)
    if r.status_code == 200:
        assert r.json()["quarantined"] is True


def test_dxf_zero_extent_geometry_quarantined_regardless_of_insunits(challenger_env):
    """Regression: Zero-extent DXF (0,0)-(0,0) with $INSUNITS=6 (m) must be quarantined."""
    client, *_ = challenger_env
    r = _ingest(client, "zero_extent_m.dxf", _make_dxf(insunits=6, zero_extent=True))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["quarantined"] is True, f"Zero-extent DXF was not quarantined: {body}"


@pytest.mark.parametrize(
    "jargon_sentence",
    [
        "Confirm beam factor C_1 before sizing.",
        "Confirm beam factor c1 before sizing.",
        "Use H.S.F.G. bolts at the eaves.",
        "Reinforce the panel-zone with a doubler.",
        "Check CCD-cone anchor breakout.",
        "Check lambda-LT for the roof rafter.",
        "Check prying_force on the end plate.",
        "Verify V_pz in the joint.",
        "Verify vpz in the joint.",
        "Provide anchorage L_d into the pedestal.",
        "Apply gamma-m0 partial safety factor.",
        "Use a slab-base plate.",
    ],
)
def test_jargon_linter_catches_punctuation_case_and_unicode_variants(jargon_sentence: str):
    """Regression: Punctuation/case/hyphen/underscore variants must not bypass lint_plain_english."""
    res = lint_plain_english(jargon_sentence)
    assert res.passed is False, f"Jargon linter bypassed by: {jargon_sentence!r}"
    assert len(res.violations) >= 1

    # Also verify SteelIntelligenceAdapter's clarification validator catches it
    hits = validate_clarification_questions_plain_english(
        [{"id": "q1", "question": jargon_sentence, "options": ["Option A", "Option B"]}]
    )
    assert len(hits) >= 1, f"validate_clarification_questions_plain_english missed: {jargon_sentence!r}"


@pytest.mark.parametrize(
    "payload,strict",
    [
        ({"Readiness_State": "PROFESSIONALLY_APPROVED"}, False),
        ({"compliance_claim_allowed": "true"}, False),
        ({"Compliance_Claim_Allowed": True}, False),
        ({"readinessState": "PROFESSIONALLY_APPROVED"}, True),
        ({"meta": {"readinessState": "PROFESSIONALLY_APPROVED"}}, True),
        ({"complianceClaimAllowed": True}, True),
        ({"max_ur": 0.35}, True),
        ({"urMax": 0.35}, True),
        ({"utilizationRatio": 0.35}, True),
    ],
)
def test_solver_isolation_blocks_case_and_camelcase_governance_overrides(payload: dict, strict: bool):
    """Regression: Mixed-case and camelCase/alias governance/utilization fields must not bypass solver_guard."""
    with pytest.raises(SolverIsolationError):
        sanitize_tool_proposal(payload, strict=strict)


def test_sketch_vs_text_dimension_conflict_detection_and_pdf_vector_spans():
    """Regression: Prompt vs PDF-vector span conflict and natural '24 m steel warehouse' must trigger clarification."""
    adapter = SteelIntelligenceAdapter()

    # Baseline DXF conflict with explicit '24m x 30m' works
    dxf_bytes = _make_dxf(insunits=4, span_x=18000.0, span_y=30000.0)
    dxf_summary = ingest_attachment(dxf_bytes, filename="plan_18m.dxf", user_id=1, project_id=1).model_dump(mode="json")
    basis_explicit = adapter.infer_design_basis(
        prompt="Design a 24m x 30m steel warehouse in Pune",
        site_context={"city": "Pune"},
        ingested_artifacts=[dxf_summary],
    )
    assert basis_explicit.requires_clarification is True

    # Natural prompt '24 m steel warehouse' vs 18 m DXF currently misses dimension extraction
    basis_natural = adapter.infer_design_basis(
        prompt="Design a 24 m steel warehouse in Pune with 8m clear height",
        site_context={"city": "Pune"},
        ingested_artifacts=[dxf_summary],
    )
    assert basis_natural.requires_clarification is True, (
        "Failed to detect conflict between '24 m steel warehouse' and 18.0 m DXF"
    )

    # Vector PDF containing 'SPAN 18.0 m' vs '24m x 30m' prompt
    pdf_artifact = {
        "attachment_id": "pdf-1",
        "sha256": "a" * 64,
        "detected_format": "pdf_vector",
        "provenance_tag": "CAD_PARSED",
        "readiness_cap": "PRELIMINARY",
        "quarantined": False,
        "extracted_facts": {"text_snippets": ["SPAN 18.0 m ISMB 350 WAREHOUSE"]},
    }
    basis_pdf = adapter.infer_design_basis(
        prompt="Design a 24m x 30m steel warehouse in Pune",
        site_context={"city": "Pune"},
        ingested_artifacts=[pdf_artifact],
    )
    assert basis_pdf.requires_clarification is True, (
        "Failed to detect conflict between '24m x 30m' prompt and vector PDF 'SPAN 18.0 m'"
    )


def test_cp1252_crlf_dxf_and_pin_idor_isolation(challenger_env):
    """Regression: cp1252 CRLF DXF decodes cleanly (6,000 mm = 6.0 m) and pin_attachments enforces IDOR."""
    client, _db, _mp, _app, active_user, _ = challenger_env

    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4
    msp = doc.modelspace()
    msp.add_line((0.0, 0.0), (6000.0, 0.0), dxfattribs={"layer": "GRID"})
    msp.add_line((0.0, 0.0), (0.0, 4000.0), dxfattribs={"layer": "GRID"})
    msp.add_text("BEAM \u00d820 BOLT \u00b12mm", dxfattribs={"height": 200.0, "insert": (100.0, 100.0)})
    buf = io.StringIO()
    doc.write(buf)
    raw_cp1252 = buf.getvalue().replace("\n", "\r\n").encode("cp1252")

    r = _ingest(client, "legacy_cp1252.dxf", raw_cp1252, project_id=1)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["quarantined"] is False
    assert body["extracted_facts"]["bounds_m"]["span_x_m"] == pytest.approx(6.0, abs=1e-6)
    att_id = body["attachment_id"]

    # User 2 must not be able to pin User 1's attachment
    with pytest.raises(ingest_store.AttachmentAccessError):
        ingest_store.pin_attachments([att_id], user_id=2, project_id=1)
    # Cross-project pin by User 1 onto project 3 must also fail
    with pytest.raises(ingest_store.AttachmentAccessError):
        ingest_store.pin_attachments([att_id], user_id=1, project_id=3)
    assert ingest_store.pin_attachments([att_id], user_id=1, project_id=1) == 1
