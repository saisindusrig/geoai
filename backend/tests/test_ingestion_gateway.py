"""Black-box acceptance tests for Milestone M4: Unified Multi-Format Ingestion Gateway.

Validates contracts specified in SPEC.md §1 & §2.3:
1. POST /api/assistant/attachments/ingest multipart upload, strict IngestedAttachmentSummary
   schema (ConfigDict(extra="forbid", allow_inf_nan=False)), SHA-256 provenance digest,
   and durable SQLite + bounded disk store persistence across restarts.
2. Magic-byte firewall rejecting spoofed extensions (.png, .jpg, .webp, .pdf, .glb,
   .ifc, .step, .dxf, .dwg) and enforcing the 25 MB upload limit.
3. Raster / messy sketch & PDF pre-flight (raster_pdf_preflight.py):
   - blurry image (laplacian < 60 -> requires_clarification=True, ESTIMATED_LOW_CONF)
   - crisp image contrast & EXIF orientation handling
   - vector vs scanned PDF classification without pypdf/pymupdf
4. 2D CAD (cad_2d_ingestor.py):
   - valid DXF extracting $INSUNITS, layers, spans, and dimensions
   - $INSUNITS mismatch (e.g. mm with span 12.0) quarantined cleanly
   - corrupt/empty DXF quarantined cleanly
   - .dwg quarantined cleanly with plain-English DXF/IFC/PDF fallback instructions
5. 3D Semantic BIM/CAD (bim_cad_3d_ingestor.py):
   - .ifc extracting storeys and typed steel elements (IFC_PARSED)
   - .step parsed via bounded OCP/worker (CAD_PARSED)
6. Raw 3D meshes (mesh_3d_ingestor.py):
   - .glb / .stl / .obj via trimesh tagged GEOMETRY_REFERENCE_ONLY with
     readiness_cap="PRELIMINARY" and never inferring steel grades or sections.
7. Security & /api/assistant/turn integration:
   - IDOR protection (403/404 when User B uses User A's attachment_id or project_id)
   - Turn.attachment_ids wiring into user_body (ingestedAttachments), turn_tools
     read-only pruning bypass, and autonomous exec_context forwarding
   - backward compatibility for legacy attached_image / attached_file without attachment_ids
"""

from __future__ import annotations

import base64
import hashlib
import importlib
import io
import json
import math
import shutil
import sys
import tempfile
import time
import zlib
from pathlib import Path
from typing import Any
from uuid import uuid4

import ezdxf
import httpx
import ifcopenshell
import numpy as np
import pytest
import trimesh
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFilter
from pydantic import ValidationError

from app.api.routes import site_assistant as route
from app.core.config import settings
from app.core.security import get_current_user_id
from app.db.session import get_db
from app.services.assistant import site_provider, site_tools
from test_engineering_guidance import prepare
from test_site_workspace import site_db  # noqa: F401  (pytest fixture)


# ---------------------------------------------------------------------------
# Lazy contract & fixture helpers
# ---------------------------------------------------------------------------


def _summary_model():
    """Resolve IngestedAttachmentSummary from the ingestion package."""
    for mod_name in (
        "app.services.ingestion",
        "app.services.ingestion.gateway",
        "app.services.ingestion.models",
    ):
        try:
            mod = importlib.import_module(mod_name)
        except ImportError:
            continue
        cls = getattr(mod, "IngestedAttachmentSummary", None)
        if cls is not None:
            return cls
    raise AssertionError("IngestedAttachmentSummary could not be imported from app.services.ingestion")


def _make_app(db_session, user_id: int = 1) -> FastAPI:
    app = FastAPI()
    app.include_router(route.router)
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_current_user_id] = lambda: user_id
    return app


@pytest.fixture
def assistant(site_db, tmp_path, monkeypatch):  # noqa: F811
    prepare(site_db)
    storage_dir = tmp_path / "storage"
    storage_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "LOCAL_STORAGE_DIR", str(storage_dir))
    monkeypatch.setattr(settings, "ASSISTANT_HISTORY_DB", str(tmp_path / "history.db"))
    monkeypatch.setattr(settings, "ASSISTANT_INFERENCE_APPROVED", True)
    monkeypatch.setattr(settings, "ASSISTANT_BUDGET_USD", 1.0)
    monkeypatch.setattr(settings, "ASSISTANT_DAILY_TOKENS", 1_000_000)
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-only-no-network")
    monkeypatch.setattr(settings, "GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta")

    async def catalogue():
        return list(site_provider.MODELS)

    monkeypatch.setattr(route.gemini, "available_assistant_models", catalogue)

    def network_forbidden(*a, **k):
        raise AssertionError("Unmocked network forbidden")

    monkeypatch.setattr(httpx, "AsyncClient", network_forbidden)

    app = _make_app(site_db, user_id=1)
    with TestClient(app) as client:
        yield client, site_db, monkeypatch, app, storage_dir


def _turn_payload(**changes: Any) -> dict[str, Any]:
    return {
        "request_id": str(uuid4()),
        "message": "Explain saved evidence",
        "page": "/projects/1/workspace",
        "project_id": 1,
        "revision_id": 1,
        "selected_ids": ["beam"],
        "dirty": False,
        **changes,
    }


def _frames(response) -> list[dict[str, Any]]:
    return [json.loads(s[6:]) for s in response.text.split("\n\n") if s.startswith("data: ")]


async def _ok_stream(messages, model, tools):
    yield {"type": "delta", "text": "Provider test response"}
    yield {
        "type": "completion",
        "message": {"role": "assistant", "content": "Provider test response"},
        "usage": {"prompt_tokens": 4, "completion_tokens": 3},
    }


def _ingest(
    client: TestClient,
    filename: str,
    content: bytes,
    *,
    mime: str = "application/octet-stream",
    project_id: int | None = 1,
):
    data = {"project_id": str(project_id)} if project_id is not None else {}
    return client.post(
        "/api/assistant/attachments/ingest",
        files={"file": (filename, content, mime)},
        data=data,
    )


# ---------------------------------------------------------------------------
# Synthetic multi-format fixture builders
# ---------------------------------------------------------------------------


def _make_crisp_png(width: int = 256, height: int = 256) -> bytes:
    img = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(img)
    for pos in range(16, min(width, height), 32):
        draw.line([(pos, 12), (pos, height - 12)], fill="black", width=3)
        draw.line([(12, pos), (width - 12, pos)], fill="black", width=3)
    draw.rectangle([20, 20, width - 20, height - 20], outline="black", width=4)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_blurry_png(width: int = 256, height: int = 256) -> bytes:
    img = Image.new("L", (width, height), 128)
    draw = ImageDraw.Draw(img)
    draw.rectangle([64, 64, width - 64, height - 64], fill=136)
    blurred = img.filter(ImageFilter.GaussianBlur(radius=18))
    buf = io.BytesIO()
    blurred.save(buf, format="PNG")
    return buf.getvalue()


def _make_exif_rotated_jpeg(width: int = 320, height: int = 160, orientation: int = 6) -> bytes:
    img = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(img)
    for x in range(20, width, 40):
        draw.line([(x, 10), (x, height - 10)], fill="black", width=3)
    draw.rectangle([10, 10, width - 10, height - 10], outline="black", width=3)
    exif = img.getexif()
    exif[274] = orientation  # Orientation tag (6 = Rotate 90 CW)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif.tobytes(), quality=95)
    return buf.getvalue()


def _make_webp() -> bytes:
    img = Image.open(io.BytesIO(_make_crisp_png(128, 128)))
    buf = io.BytesIO()
    img.save(buf, format="WEBP")
    return buf.getvalue()


def _build_minimal_pdf(*, vector: bool) -> bytes:
    """Build a valid PDF 1.4 without pypdf/pymupdf."""
    objects: list[bytes] = []

    if vector:
        stream_raw = (
            b"BT /F1 12 Tf 72 720 Td (SPAN 24.0 m ISMB 350 WAREHOUSE) Tj ET\n"
            b"0.5 w 50 50 m 550 50 l 550 300 l 50 300 l 50 50 l S\n"
            b"50 175 m 550 175 l S\n"
        )
        compressed = zlib.compress(stream_raw)
        objects = [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            (
                b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>"
            ),
            (
                f"<< /Length {len(compressed)} /Filter /FlateDecode >>\nstream\n".encode("ascii")
                + compressed
                + b"\nendstream"
            ),
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        ]
    else:
        img_w, img_h = 1600, 1200
        # Large image XObject painted with Do and no vector text/linework
        fake_raster = zlib.compress(b"\x80" * (img_w * 4))
        stream_raw = f"q {img_w} 0 0 {img_h} 0 0 cm /Im0 Do Q\n".encode("ascii")
        compressed = zlib.compress(stream_raw)
        objects = [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            (
                b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 1600 1200] "
                b"/Resources << /XObject << /Im0 5 0 R >> >> /Contents 4 0 R >>"
            ),
            (
                f"<< /Length {len(compressed)} /Filter /FlateDecode >>\nstream\n".encode("ascii")
                + compressed
                + b"\nendstream"
            ),
            (
                f"<< /Type /XObject /Subtype /Image /Width {img_w} /Height {img_h} "
                f"/ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /FlateDecode "
                f"/Length {len(fake_raster)} >>\nstream\n".encode("ascii")
                + fake_raster
                + b"\nendstream"
            ),
        ]

    parts: list[bytes] = [b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"]
    offsets: list[int] = [0]
    for idx, body in enumerate(objects, start=1):
        offsets.append(sum(len(p) for p in parts))
        parts.append(f"{idx} 0 obj\n".encode("ascii") + body + b"\nendobj\n")

    xref_offset = sum(len(p) for p in parts)
    xref_lines = [f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii")]
    for off in offsets[1:]:
        xref_lines.append(f"{off:010d} 00000 n \n".encode("ascii"))
    parts.extend(xref_lines)
    parts.append(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_offset}\n%%EOF\n"
        ).encode("ascii")
    )
    return b"".join(parts)


def _make_valid_dxf(*, insunits: int = 4, span_units: float = 24000.0) -> bytes:
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = insunits
    for layer_name in ("GRID", "COLUMNS", "DIMENSIONS"):
        if layer_name not in doc.layers:
            doc.layers.add(layer_name)
    msp = doc.modelspace()
    half = span_units / 2.0
    msp.add_line((0.0, 0.0), (span_units, 0.0), dxfattribs={"layer": "GRID"})
    msp.add_line((0.0, 0.0), (0.0, half), dxfattribs={"layer": "GRID"})
    msp.add_line((span_units, 0.0), (span_units, half), dxfattribs={"layer": "COLUMNS"})
    msp.add_line((0.0, half), (span_units, half), dxfattribs={"layer": "GRID"})
    msp.add_text("ISMB 350", dxfattribs={"layer": "COLUMNS", "height": span_units / 100.0, "insert": (span_units * 0.1, half * 0.5)})
    dim = msp.add_linear_dim(
        base=(0.0, -span_units * 0.1),
        p1=(0.0, 0.0),
        p2=(span_units, 0.0),
        dxfattribs={"layer": "DIMENSIONS"},
    )
    dim.render()
    buf = io.StringIO()
    doc.write(buf)
    return buf.getvalue().encode("utf-8")


def _make_empty_dxf() -> bytes:
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4
    buf = io.StringIO()
    doc.write(buf)
    return buf.getvalue().encode("utf-8")


def _make_corrupt_dxf() -> bytes:
    return (
        b"  0\nSECTION\n  2\nHEADER\n  9\n$ACADVER\n  1\nAC1024\n  0\nENDSEC\n"
        b"  0\nSECTION\n  2\nENTITIES\n  0\nLINE\n 10\nNOT_A_FLOAT\n  0\nENDSEC\n  0\nEOF\n"
    )


def _make_valid_ifc() -> bytes:
    f = ifcopenshell.file(schema="IFC4")
    proj = f.createIfcProject(ifcopenshell.guid.new(), Name="Steel Warehouse")
    site = f.createIfcSite(ifcopenshell.guid.new(), Name="Site")
    bldg = f.createIfcBuilding(ifcopenshell.guid.new(), Name="Main Bay")
    storey = f.createIfcBuildingStorey(ifcopenshell.guid.new(), Name="Ground Floor", Elevation=0.0)
    col = f.createIfcColumn(ifcopenshell.guid.new(), Name="C-1", ObjectType="ISMB 350")
    beam = f.createIfcBeam(ifcopenshell.guid.new(), Name="B-1", ObjectType="ISMB 400")
    member = f.createIfcMember(ifcopenshell.guid.new(), Name="BR-1", ObjectType="ISA 75x75x8")
    plate = f.createIfcPlate(ifcopenshell.guid.new(), Name="EP-1", ObjectType="END_PLATE")
    footing = f.createIfcFooting(ifcopenshell.guid.new(), Name="F-1", ObjectType="PAD_FOOTING")
    mat = f.createIfcMaterial(Name="E250BR")
    f.createIfcIShapeProfileDef(
        ProfileType="AREA",
        ProfileName="ISMB 350",
        OverallWidth=140.0,
        OverallDepth=350.0,
        WebThickness=8.1,
        FlangeThickness=14.2,
    )
    f.createIfcRelAggregates(ifcopenshell.guid.new(), RelatingObject=proj, RelatedObjects=[site])
    f.createIfcRelAggregates(ifcopenshell.guid.new(), RelatingObject=site, RelatedObjects=[bldg])
    f.createIfcRelAggregates(ifcopenshell.guid.new(), RelatingObject=bldg, RelatedObjects=[storey])
    f.createIfcRelContainedInSpatialStructure(
        ifcopenshell.guid.new(),
        RelatingStructure=storey,
        RelatedElements=[col, beam, member, plate, footing],
    )
    f.createIfcRelAssociatesMaterial(
        ifcopenshell.guid.new(),
        RelatedObjects=[col, beam, member, plate],
        RelatingMaterial=mat,
    )
    return f.to_string().encode("utf-8")


def _make_valid_step() -> bytes:
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer

    shape = BRepPrimAPI_MakeBox(2.0, 0.4, 0.5).Shape()
    writer = STEPControl_Writer()
    writer.Transfer(shape, STEPControl_AsIs)
    with tempfile.TemporaryDirectory() as tmpdir:
        out = Path(tmpdir) / "beam.step"
        writer.Write(str(out))
        return out.read_bytes()


def _make_mesh_bytes(fmt: str) -> bytes:
    mesh = trimesh.creation.box(extents=(6.0, 0.4, 0.5))
    exported = mesh.export(file_type=fmt)
    return exported.encode("utf-8") if isinstance(exported, str) else bytes(exported)


# ===========================================================================
# 1. Multipart Upload, Strict Schema, SHA-256 & Durable Store Persistence
# ===========================================================================


def test_ingest_multipart_strict_schema_sha256_and_durable_persistence(assistant):
    client, db, _mp, _app, storage_dir = assistant
    IngestedAttachmentSummary = _summary_model()

    # Strict schema enforcement: extra="forbid" and allow_inf_nan=False
    raw = _make_crisp_png()
    expected_sha = hashlib.sha256(raw).hexdigest()
    resp = _ingest(client, "warehouse_sketch.png", raw, mime="image/png", project_id=1)
    assert resp.status_code == 200, resp.text
    body = resp.json()

    summary = IngestedAttachmentSummary.model_validate(body)
    assert summary.attachment_id
    assert summary.filename == "warehouse_sketch.png"
    assert summary.sha256 == expected_sha
    assert summary.byte_size == len(raw)
    assert summary.detected_format == "png"
    assert summary.quarantined is False

    # Verify ConfigDict(extra="forbid", allow_inf_nan=False) directly on model
    with pytest.raises(ValidationError):
        IngestedAttachmentSummary.model_validate({**body, "unexpected_field": 123})
    with pytest.raises(ValidationError):
        IngestedAttachmentSummary.model_validate({**body, "preflight_quality": {"laplacian_var": math.nan}})

    # Verify bounded disk directory exists under LOCAL_STORAGE_DIR/assistant_ingest
    ingest_dir = storage_dir / "assistant_ingest"
    assert ingest_dir.exists() and any(ingest_dir.rglob("*")), "Expected persisted artifacts in LOCAL_STORAGE_DIR/assistant_ingest"

    # Simulate server restart by building a brand-new FastAPI app + TestClient reading same disk/SQLite
    from app.services.ingestion import store as ingest_store  # noqa: F401

    restarted_app = _make_app(db, user_id=1)
    captured_messages: list[Any] = []

    async def capture_stream(messages, model, tools):
        captured_messages.extend(messages)
        yield {"type": "delta", "text": "Read persisted attachment."}
        yield {
            "type": "completion",
            "message": {"role": "assistant", "content": "Read persisted attachment."},
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        }

    with TestClient(restarted_app) as fresh_client:
        _mp.setattr(site_provider, "stream", capture_stream)
        turn_resp = fresh_client.post(
            "/api/assistant/turn",
            json=_turn_payload(message="Inspect uploaded sketch", attachment_ids=[summary.attachment_id]),
        )
        assert turn_resp.status_code == 200, turn_resp.text
        evs = _frames(turn_resp)
        assert evs[-1]["task"]["status"] == "SUCCEEDED"

    user_msg = captured_messages[-1]["content"]
    user_text = user_msg[0]["text"] if isinstance(user_msg, list) else user_msg
    parsed_body = json.loads(user_text)
    assert "ingestedAttachments" in parsed_body
    assert parsed_body["ingestedAttachments"][0]["sha256"] == expected_sha


# ===========================================================================
# 2. Magic-Byte Firewall & Upload Size Limit
# ===========================================================================


@pytest.mark.parametrize(
    "filename,spoofed_bytes,mime",
    [
        ("spoof.png", b"ASCII text disguised as a PNG image", "image/png"),
        ("spoof.jpg", b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR", "image/jpeg"),
        ("spoof.webp", b"RIFF\x24\x00\x00\x00AVI LIST", "image/webp"),
        ("spoof.pdf", b"<html><body>Not a PDF</body></html>", "application/pdf"),
        ("spoof.glb", b"solid fake\nendsolid fake", "model/gltf-binary"),
        ("spoof.ifc", b"HEADER; FILE_SCHEMA(('IFC4')); ENDSEC;", "application/octet-stream"),
        ("spoof.step", b"plain text not ISO-10303-21", "application/step"),
        ("spoof.dxf", b"\x00\xff\xfe\xfdNOT_DXF_BINARY_DATA", "application/dxf"),
        ("spoof.dwg", b"NOT_A_DWG_HEADER_BYTES_1234", "application/acad"),
    ],
    ids=[
        "png_ascii",
        "jpg_png_magic",
        "webp_avi_riff",
        "pdf_html",
        "glb_stl_ascii",
        "ifc_no_iso_header",
        "step_plain_text",
        "dxf_binary_garbage",
        "dwg_bad_header",
    ],
)
def test_magic_byte_firewall_rejects_spoofed_extensions(assistant, filename, spoofed_bytes, mime):
    client, *_ = assistant
    resp = _ingest(client, filename, spoofed_bytes, mime=mime, project_id=1)
    assert resp.status_code != 500
    if resp.status_code in (400, 415, 422):
        detail = resp.json().get("detail")
        assert detail
    else:
        assert resp.status_code == 200
        summary = _summary_model().model_validate(resp.json())
        assert summary.quarantined is True
        assert summary.quarantine_reason


def test_ingest_enforces_25mb_upload_limit(assistant):
    client, *_ = assistant
    oversized = b"%PDF-1.4\n" + (b"0" * (25 * 1024 * 1024 + 1024))
    resp = _ingest(client, "huge_drawing.pdf", oversized, mime="application/pdf", project_id=1)
    assert resp.status_code in (400, 413, 422)


# ===========================================================================
# 3. Raster & PDF Pre-Flight (raster_pdf_preflight.py)
# ===========================================================================


def test_raster_preflight_blurry_vs_crisp_and_exif_and_webp(assistant):
    client, *_ = assistant
    IngestedAttachmentSummary = _summary_model()
    from app.services.ingestion import raster_pdf_preflight  # noqa: F401

    # Blurry image -> laplacian < 60, requires_clarification=True, ESTIMATED_LOW_CONF
    blur_bytes = _make_blurry_png()
    r_blur = _ingest(client, "blurry_sketch.png", blur_bytes, mime="image/png")
    assert r_blur.status_code == 200, r_blur.text
    s_blur = IngestedAttachmentSummary.model_validate(r_blur.json())
    assert s_blur.detected_format == "png"
    assert s_blur.quarantined is False
    assert s_blur.provenance_tag == "IMAGE_ESTIMATED"
    assert s_blur.requires_clarification is True
    assert s_blur.clarification_reasons
    assert s_blur.readiness_cap == "PRELIMINARY"
    assert "ESTIMATED_LOW_CONF" in s_blur.confidence_summary.values()
    lap_values = [
        v for k, v in s_blur.preflight_quality.items()
        if isinstance(v, (int, float)) and ("laplac" in k.lower() or "blur" in k.lower() or "sharp" in k.lower())
    ]
    assert lap_values and min(lap_values) < 60.0

    # Crisp image -> high laplacian >= 60, contrast present
    crisp_bytes = _make_crisp_png()
    r_crisp = _ingest(client, "crisp_plan.png", crisp_bytes, mime="image/png")
    assert r_crisp.status_code == 200, r_crisp.text
    s_crisp = IngestedAttachmentSummary.model_validate(r_crisp.json())
    assert s_crisp.detected_format == "png"
    assert s_crisp.quarantined is False
    assert s_crisp.provenance_tag == "IMAGE_ESTIMATED"
    crisp_lap = [
        v for k, v in s_crisp.preflight_quality.items()
        if isinstance(v, (int, float)) and ("laplac" in k.lower() or "blur" in k.lower() or "sharp" in k.lower())
    ]
    assert crisp_lap and max(crisp_lap) >= 60.0
    assert any("contrast" in k.lower() or "dynamic_range" in k.lower() for k in s_crisp.preflight_quality)

    # EXIF-rotated JPEG -> normalized without crash, orientation recorded
    jpeg_bytes = _make_exif_rotated_jpeg(orientation=6)
    r_jpg = _ingest(client, "site_photo.jpg", jpeg_bytes, mime="image/jpeg")
    assert r_jpg.status_code == 200, r_jpg.text
    s_jpg = IngestedAttachmentSummary.model_validate(r_jpg.json())
    assert s_jpg.detected_format == "jpeg"
    assert s_jpg.quarantined is False
    assert any("orient" in k.lower() or "exif" in k.lower() for k in s_jpg.preflight_quality)

    # WEBP support
    r_webp = _ingest(client, "sketch.webp", _make_webp(), mime="image/webp")
    assert r_webp.status_code == 200, r_webp.text
    s_webp = IngestedAttachmentSummary.model_validate(r_webp.json())
    assert s_webp.detected_format == "webp"
    assert s_webp.quarantined is False


def test_pdf_vector_vs_scanned_classification_without_pypdf_or_pymupdf(assistant, monkeypatch):
    client, *_ = assistant
    IngestedAttachmentSummary = _summary_model()

    # Explicitly block pypdf / PyPDF2 / fitz / pymupdf to enforce pure-Python/zlib classifier
    for blocked in ("pypdf", "pypdf2", "PyPDF2", "fitz", "pymupdf"):
        monkeypatch.setitem(sys.modules, blocked, None)

    vec_pdf = _build_minimal_pdf(vector=True)
    r_vec = _ingest(client, "framing_plan.pdf", vec_pdf, mime="application/pdf")
    assert r_vec.status_code == 200, r_vec.text
    s_vec = IngestedAttachmentSummary.model_validate(r_vec.json())
    assert s_vec.detected_format == "pdf_vector"
    assert s_vec.quarantined is False

    scan_pdf = _build_minimal_pdf(vector=False)
    r_scan = _ingest(client, "scanned_blueprint.pdf", scan_pdf, mime="application/pdf")
    assert r_scan.status_code == 200, r_scan.text
    s_scan = IngestedAttachmentSummary.model_validate(r_scan.json())
    assert s_scan.detected_format == "pdf_scanned"
    assert s_scan.quarantined is False
    assert s_scan.requires_clarification is True or "ESTIMATED_LOW_CONF" in s_scan.confidence_summary.values()


# ===========================================================================
# 4. 2D CAD (cad_2d_ingestor.py): DXF, Unit Mismatch, Corrupt DXF & DWG
# ===========================================================================


def test_cad_2d_valid_dxf_extracts_insunits_layers_spans_and_dimensions(assistant):
    client, *_ = assistant
    IngestedAttachmentSummary = _summary_model()
    from app.services.ingestion import cad_2d_ingestor  # noqa: F401

    dxf_bytes = _make_valid_dxf(insunits=4, span_units=24000.0)
    resp = _ingest(client, "portal_frame.dxf", dxf_bytes, mime="application/dxf")
    assert resp.status_code == 200, resp.text
    s = IngestedAttachmentSummary.model_validate(resp.json())

    assert s.detected_format == "dxf"
    assert s.quarantined is False
    assert s.provenance_tag == "CAD_PARSED"
    assert "MEASURED_HIGH_CONF" in s.confidence_summary.values()

    facts_dump = json.dumps(s.extracted_facts)
    assert "GRID" in facts_dump and "COLUMNS" in facts_dump
    assert any(tok in facts_dump.lower() for tok in ("insunits", "unit"))
    assert any(tok in facts_dump.lower() for tok in ("span", "extent", "bounds"))
    assert any(tok in facts_dump.lower() for tok in ("dimension", "ismb 350", "text", "label"))


@pytest.mark.parametrize(
    "filename,builder",
    [
        ("unit_mismatch_mm_small.dxf", lambda: _make_valid_dxf(insunits=4, span_units=12.0)),
        ("unitless_ambiguous.dxf", lambda: _make_valid_dxf(insunits=0, span_units=12.0)),
        ("empty_drawing.dxf", _make_empty_dxf),
        ("corrupt_entities.dxf", _make_corrupt_dxf),
    ],
    ids=["unit_mismatch_mm_small", "unitless_ambiguous", "empty_drawing", "corrupt_entities"],
)
def test_cad_2d_quarantines_unit_mismatch_and_corrupt_or_empty_dxf(assistant, filename, builder):
    client, *_ = assistant
    IngestedAttachmentSummary = _summary_model()

    resp = _ingest(client, filename, builder(), mime="application/dxf")
    assert resp.status_code == 200, resp.text
    s = IngestedAttachmentSummary.model_validate(resp.json())
    assert s.detected_format == "dxf"
    assert s.quarantined is True
    assert s.quarantine_reason and len(s.quarantine_reason.strip()) >= 8


def test_cad_2d_dwg_quarantined_with_plain_english_fallback_when_converter_absent(assistant, monkeypatch):
    client, *_ = assistant
    IngestedAttachmentSummary = _summary_model()

    # Ensure external DWG converter is unavailable in the test environment
    for env_key in ("ODA_FILE_CONVERTER_PATH", "LIBREDWG_PATH", "LIBREDWG_DWG2DXF_PATH", "DWG2DXF_PATH"):
        monkeypatch.delenv(env_key, raising=False)
    orig_which = shutil.which
    monkeypatch.setattr(
        shutil,
        "which",
        lambda cmd, *a, **kw: None if any(k in str(cmd).lower() for k in ("oda", "dwg", "teigha")) else orig_which(cmd, *a, **kw),
    )

    dwg_bytes = b"AC1032" + b"\x00" * 128
    resp = _ingest(client, "legacy_shed.dwg", dwg_bytes, mime="application/acad")
    assert resp.status_code == 200, resp.text
    s = IngestedAttachmentSummary.model_validate(resp.json())
    assert s.detected_format == "dwg"
    assert s.quarantined is True
    msg = f"{s.quarantine_reason or ''} {' '.join(s.clarification_reasons)}".upper()
    assert "DXF" in msg and ("IFC" in msg or "PDF" in msg)


# ===========================================================================
# 5. 3D Semantic BIM / CAD (bim_cad_3d_ingestor.py): .ifc & .step
# ===========================================================================


def test_bim_cad_3d_ifc_extracts_storeys_and_steel_elements(assistant):
    client, *_ = assistant
    IngestedAttachmentSummary = _summary_model()
    from app.services.ingestion import bim_cad_3d_ingestor  # noqa: F401

    ifc_bytes = _make_valid_ifc()
    resp = _ingest(client, "steel_warehouse.ifc", ifc_bytes, mime="application/octet-stream")
    assert resp.status_code == 200, resp.text
    s = IngestedAttachmentSummary.model_validate(resp.json())

    assert s.detected_format == "ifc"
    assert s.quarantined is False
    assert s.provenance_tag == "IFC_PARSED"
    assert "MEASURED_HIGH_CONF" in s.confidence_summary.values()

    facts_dump = json.dumps(s.extracted_facts)
    assert "Ground Floor" in facts_dump or "storey" in facts_dump.lower()
    assert "IfcColumn" in facts_dump or "column" in facts_dump.lower()
    assert "IfcBeam" in facts_dump or "beam" in facts_dump.lower()
    assert "E250BR" in facts_dump or "ISMB 350" in facts_dump


def test_bim_cad_3d_step_parsed_via_ocp_with_cad_parsed_provenance(assistant):
    client, *_ = assistant
    IngestedAttachmentSummary = _summary_model()

    step_bytes = _make_valid_step()
    resp = _ingest(client, "steel_beam.step", step_bytes, mime="application/step")
    assert resp.status_code == 200, resp.text
    s = IngestedAttachmentSummary.model_validate(resp.json())

    assert s.detected_format == "step"
    assert s.quarantined is False
    assert s.provenance_tag == "CAD_PARSED"
    assert s.extracted_facts


# ===========================================================================
# 6. Raw 3D Meshes (mesh_3d_ingestor.py): .glb / .stl / .obj
# ===========================================================================


@pytest.mark.parametrize("fmt", ["glb", "stl", "obj"])
def test_mesh_3d_raw_meshes_tagged_geometry_reference_only_and_preliminary_cap(assistant, fmt):
    client, *_ = assistant
    IngestedAttachmentSummary = _summary_model()
    from app.services.ingestion import mesh_3d_ingestor  # noqa: F401

    mesh_bytes = _make_mesh_bytes(fmt)
    resp = _ingest(client, f"concept_massing.{fmt}", mesh_bytes)
    assert resp.status_code == 200, resp.text
    s = IngestedAttachmentSummary.model_validate(resp.json())

    assert s.detected_format == fmt
    assert s.quarantined is False
    assert s.provenance_tag == "GEOMETRY_REFERENCE_ONLY"
    assert s.readiness_cap == "PRELIMINARY"

    facts_dump = json.dumps(s.extracted_facts).lower()
    assert any(k in facts_dump for k in ("bounds", "extent", "dimensions", "bbox"))
    assert any(k in facts_dump for k in ("triangle", "face", "watertight"))

    # Mandatory rule: raw triangles MUST NEVER infer steel grades, sections, or full compliance
    for forbidden_inference in ("ismb", "ishb", "ismc", "e250", "e350", "fe410", "computationally_verified"):
        assert forbidden_inference not in facts_dump


# ===========================================================================
# 7. Security (IDOR) & /api/assistant/turn Integration + Backward Compatibility
# ===========================================================================


def test_idor_protection_on_ingest_and_turn_attachment_ids(assistant):
    client, db, mp, app, _ = assistant

    def forbidden_stream(*a, **k):
        raise AssertionError("Provider must not be invoked on unauthorized attachment_ids")

    mp.setattr(site_provider, "stream", forbidden_stream)

    # User 1 cannot ingest an attachment onto User 2's project (project_id=2)
    r_cross_proj = _ingest(client, "sketch.png", _make_crisp_png(), mime="image/png", project_id=2)
    assert r_cross_proj.status_code in (403, 404)

    # User 1 ingests onto owned project 1
    r_own = _ingest(client, "sketch.png", _make_crisp_png(), mime="image/png", project_id=1)
    assert r_own.status_code == 200
    att_id = r_own.json()["attachment_id"]

    # Switch active user to User 2: passing User 1's attachment_id to /turn must fail with 403 or 404
    app.dependency_overrides[get_current_user_id] = lambda: 2
    r_idor = client.post(
        "/api/assistant/turn",
        json=_turn_payload(project_id=2, revision_id=None, selected_ids=[], attachment_ids=[att_id]),
    )
    assert r_idor.status_code in (403, 404)

    # Non-existent attachment_id must also fail cleanly before provider call
    app.dependency_overrides[get_current_user_id] = lambda: 1
    r_missing = client.post(
        "/api/assistant/turn",
        json=_turn_payload(attachment_ids=["missing-attachment-id-0000"]),
    )
    assert r_missing.status_code in (403, 404, 422)


def test_turn_attachment_ids_bypass_read_only_pruning_inject_user_body_and_forward_exec_context(assistant):
    client, _db, mp, _app, _ = assistant

    # Turn schema preserves legacy fields and accepts attachment_ids (max 10)
    t_ok = route.Turn(**_turn_payload(attachment_ids=["a1", "a2"]))
    assert t_ok.attachment_ids == ["a1", "a2"]
    with pytest.raises(ValidationError):
        route.Turn(**_turn_payload(attachment_ids=[f"id-{i}" for i in range(11)]))

    # turn_tools bypasses read-only pruning for attachment_ids and attached_file (matching attached_image)
    plain_read = route.Turn(**_turn_payload(message="Explain this drawing", revision_id=None, selected_ids=[]))
    with_att_ids = route.Turn(**_turn_payload(message="Explain this drawing", revision_id=None, selected_ids=[], attachment_ids=["att-1"]))
    with_att_file = route.Turn(
        **_turn_payload(
            message="Explain this drawing",
            revision_id=None,
            selected_ids=[],
            attached_file={"name": "notes.txt", "mime": "text/plain", "content": "span 20m"},
        )
    )
    plain_names = {t["function"]["name"] for t in route.turn_tools(plain_read)}
    att_id_names = {t["function"]["name"] for t in route.turn_tools(with_att_ids)}
    att_file_names = {t["function"]["name"] for t in route.turn_tools(with_att_file)}
    assert "build_master_structure" not in plain_names
    assert "build_master_structure" in att_id_names
    assert "build_master_structure" in att_file_names

    # Upload a real DXF + raw mesh and wire them through /api/assistant/turn
    dxf_resp = _ingest(client, "shed.dxf", _make_valid_dxf(insunits=4, span_units=24000.0), mime="application/dxf")
    assert dxf_resp.status_code == 200
    dxf_summary = dxf_resp.json()

    captured_messages: list[Any] = []
    captured_contexts: list[Any] = []

    orig_dispatch = site_tools.dispatch_model_tool

    def spy_dispatch(name, args, db_sess, owner_id, exec_ctx):
        captured_contexts.append(exec_ctx)
        return orig_dispatch(name, args, db_sess, owner_id, exec_ctx)

    async def tool_then_reply(messages, model, tools):
        captured_messages.append(messages)
        if len(captured_messages) == 1:
            yield {
                "type": "completion",
                "message": {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {"id": "call-ctx", "type": "function", "function": {"name": "read_context", "arguments": "{}"}}
                    ],
                },
                "usage": {"prompt_tokens": 12, "completion_tokens": 6},
            }
        else:
            yield {"type": "delta", "text": "Ingested CAD drawing verified."}
            yield {
                "type": "completion",
                "message": {"role": "assistant", "content": "Ingested CAD drawing verified."},
                "usage": {"prompt_tokens": 20, "completion_tokens": 8},
            }

    mp.setattr(site_tools, "dispatch_model_tool", spy_dispatch)
    mp.setattr(site_provider, "stream", tool_then_reply)

    resp = client.post(
        "/api/assistant/turn",
        json=_turn_payload(
            message="Explain this CAD shed",
            autonomous_mode=True,
            attachment_ids=[dxf_summary["attachment_id"]],
        ),
    )
    assert resp.status_code == 200, resp.text
    evs = _frames(resp)
    assert evs[-1]["task"]["status"] == "SUCCEEDED"

    # Verify user_body carries ingestedAttachments with exact provenance metadata
    first_round_user_msg = next(m for m in reversed(captured_messages[0]) if m["role"] == "user")
    user_text = first_round_user_msg["content"][0]["text"] if isinstance(first_round_user_msg["content"], list) else first_round_user_msg["content"]
    user_body = json.loads(user_text)
    ingested_list = user_body.get("ingestedAttachments")
    assert isinstance(ingested_list, list) and len(ingested_list) == 1
    entry = ingested_list[0]
    assert entry["sha256"] == dxf_summary["sha256"]
    assert entry["detected_format"] == "dxf"
    assert entry["provenance_tag"] == "CAD_PARSED"
    assert entry["quarantined"] is False
    assert "confidence_summary" in entry
    assert "readiness_cap" in entry

    # Verify autonomous exec_context forwards attachment_ids, ingested_artifacts, and _ingested_artifacts
    assert captured_contexts, "Expected dispatch_model_tool to receive exec_context"
    ctx = captured_contexts[0]
    assert getattr(ctx, "attachment_ids", None) == [dxf_summary["attachment_id"]]
    assert getattr(ctx, "ingested_artifacts", None)
    assert getattr(ctx, "_ingested_artifacts", None)
    assert ctx._ingested_artifacts[0]["sha256"] == dxf_summary["sha256"]


def test_turn_backward_compatibility_with_legacy_attached_image_and_attached_file(assistant):
    client, _db, mp, _app, _ = assistant
    seen_messages: list[Any] = []

    async def capture_stream(messages, model, tools):
        seen_messages.append(messages)
        yield {"type": "delta", "text": "Legacy attachment ok."}
        yield {
            "type": "completion",
            "message": {"role": "assistant", "content": "Legacy attachment ok."},
            "usage": {"prompt_tokens": 8, "completion_tokens": 4},
        }

    mp.setattr(site_provider, "stream", capture_stream)

    png_b64 = base64.b64encode(_make_crisp_png(64, 64)).decode("ascii")
    r_img = client.post(
        "/api/assistant/turn",
        json=_turn_payload(
            message="What is in this image?",
            attached_image=f"data:image/png;base64,{png_b64}",
            attached_image_name="legacy.png",
        ),
    )
    assert r_img.status_code == 200, r_img.text
    assert _frames(r_img)[-1]["task"]["status"] == "SUCCEEDED"
    assert any(
        isinstance(m["content"], list) and any(p.get("type") == "image_url" for p in m["content"])
        for m in seen_messages[0]
    )

    seen_messages.clear()
    r_file = client.post(
        "/api/assistant/turn",
        json=_turn_payload(
            message="Summarize attached brief",
            attached_file={"name": "brief.txt", "mime": "text/plain", "content": "Clear span 18m, eave 7m"},
        ),
    )
    assert r_file.status_code == 200, r_file.text
    assert _frames(r_file)[-1]["task"]["status"] == "SUCCEEDED"
    user_body = json.loads(seen_messages[0][-1]["content"])
    assert user_body["attachedFile"]["name"] == "brief.txt"


def test_approve_proposal_re_resolves_ingested_artifacts_when_attachment_ids_set(assistant):
    client, db, mp, _app, _ = assistant
    resp = _ingest(client, "shed_ref.dxf", _make_valid_dxf(insunits=4, span_units=24000.0), mime="application/dxf", project_id=1)
    assert resp.status_code == 200
    att_summary = resp.json()
    att_id = att_summary["attachment_id"]

    async def propose_stream(messages, model, tools):
        if tools:
            yield {
                "type": "completion",
                "message": {
                    "role": "assistant",
                    "content": "Preparing proposal.",
                    "tool_calls": [
                        {
                            "id": "prop-1",
                            "type": "function",
                            "function": {
                                "name": "build_master_structure",
                                "arguments": json.dumps({"project_id": 1, "registry_id": "STRUC-01-001"}),
                            },
                        }
                    ],
                },
                "usage": {"prompt_tokens": 10, "completion_tokens": 5},
            }
        else:
            yield {
                "type": "completion",
                "message": {"role": "assistant", "content": "Proposal ready for approval."},
                "usage": {"prompt_tokens": 10, "completion_tokens": 5},
            }

    mp.setattr(site_provider, "stream", propose_stream)
    req_id = str(uuid4())
    turn_r = client.post(
        "/api/assistant/turn",
        json=_turn_payload(
            request_id=req_id,
            revision_id=None,
            message="Build shed matching uploaded drawing",
            attachment_ids=[att_id],
        ),
    )
    assert turn_r.status_code == 200, turn_r.text
    evs = _frames(turn_r)
    task = evs[-1]["task"]
    assert task["status"] == "SUCCEEDED"
    proposal_res = next(
        e["result"]
        for e in evs
        if e.get("type") == "tool_result" and isinstance(e.get("result"), dict) and e["result"].get("kind") == "review_proposal"
    )

    seen_requests: list[Any] = []

    def spy_execute(name, args, db_sess, owner_id, request_obj):
        seen_requests.append(request_obj)
        return {"kind": "model_updated", "projectId": 1, "revisionId": 9, "saved": True}

    mp.setattr(site_tools, "execute", spy_execute)

    app_r = client.post(
        "/api/assistant/approve-proposal",
        json={
            "task_id": task["id"],
            "proposal_id": proposal_res["proposalId"],
            "approve": True,
            "page": "/projects/1/workspace",
            "project_id": 1,
            "revision_id": None,
            "selected_ids": ["beam"],
            "dirty": False,
        },
    )
    assert app_r.status_code == 200, app_r.text
    assert seen_requests, "Expected site_tools.execute to be called by approve-proposal"
    re_resolved = getattr(seen_requests[-1], "_ingested_artifacts", None)
    assert isinstance(re_resolved, list) and len(re_resolved) == 1
    assert re_resolved[0]["attachment_id"] == att_id
    assert re_resolved[0]["sha256"] == att_summary["sha256"]


def test_store_ttl_and_lru_disk_eviction(assistant):
    from app.services.ingestion import store as ingest_store

    _client, _db, _mp, _app, storage_dir = assistant
    IngestedAttachmentSummary = _summary_model()
    ingest_dir = storage_dir / "assistant_ingest"

    def _make_summary(aid: str, raw: bytes) -> Any:
        return IngestedAttachmentSummary(
            attachment_id=aid,
            filename=f"{aid}.txt",
            sha256=hashlib.sha256(raw).hexdigest(),
            byte_size=len(raw),
            detected_format="txt",
            quarantined=False,
            preflight_quality={},
            extracted_facts={},
            confidence_summary={},
            provenance_tag="USER",
        )

    # 1. TTL expiry eviction removes both SQLite row and .bin file on disk
    raw_exp = b"A" * 100
    ingest_store.save_attachment(
        user_id=1,
        project_id=1,
        summary=_make_summary("att-exp", raw_exp),
        raw_bytes=raw_exp,
        ttl_seconds=0.02,
    )
    assert (ingest_dir / "att-exp.bin").is_file()
    time.sleep(0.05)
    evicted_ttl = ingest_store.cleanup_store()
    assert evicted_ttl >= 1
    assert not (ingest_dir / "att-exp.bin").exists()
    with pytest.raises(ingest_store.AttachmentNotFoundError):
        ingest_store.get_attachment_summary("att-exp", user_id=1, project_id=1)

    # 2. LRU overflow eviction removes least-recently-accessed entries when cache cap exceeded
    raw_old = b"B" * 600
    raw_keep = b"C" * 600
    ingest_store.save_attachment(user_id=1, project_id=1, summary=_make_summary("att-lru-1", raw_old), raw_bytes=raw_old)
    time.sleep(0.02)
    ingest_store.save_attachment(user_id=1, project_id=1, summary=_make_summary("att-lru-2", raw_keep), raw_bytes=raw_keep)
    time.sleep(0.02)
    # Touch att-lru-2 so att-lru-1 is the oldest accessed
    ingest_store.get_attachment_summary("att-lru-2", user_id=1, project_id=1)

    evicted_lru = ingest_store.cleanup_store(max_total_bytes=700)
    assert evicted_lru >= 1
    assert not (ingest_dir / "att-lru-1.bin").exists()
    assert (ingest_dir / "att-lru-2.bin").is_file()
    assert ingest_store.get_attachment_summary("att-lru-2", user_id=1, project_id=1).attachment_id == "att-lru-2"
    with pytest.raises(ingest_store.AttachmentNotFoundError):
        ingest_store.get_attachment_summary("att-lru-1", user_id=1, project_id=1)


def test_store_pin_migration_ttl_guard_and_normalized_raster_sidecar_cleanup(assistant):
    import sqlite3
    from app.services.ingestion import store as ingest_store

    client, _db, _mp, _app, storage_dir = assistant
    IngestedAttachmentSummary = _summary_model()
    ingest_dir = storage_dir / "assistant_ingest"

    # 1. Verify legacy SQLite table without `pinned` column migrates cleanly via ALTER TABLE
    ingest_dir.mkdir(parents=True, exist_ok=True)
    db_path = ingest_dir / "attachments.db"
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute("DROP TABLE IF EXISTS ingested_attachments")
        conn.execute(
            """
            CREATE TABLE ingested_attachments (
                attachment_id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                project_id INTEGER,
                sha256 TEXT NOT NULL,
                filename TEXT NOT NULL,
                detected_format TEXT NOT NULL,
                byte_size INTEGER NOT NULL,
                storage_relpath TEXT NOT NULL,
                summary_json TEXT NOT NULL,
                created_at REAL NOT NULL,
                last_accessed_at REAL NOT NULL,
                expires_at REAL NOT NULL
            )
            """
        )
        conn.commit()

    # 2. Ingest a raster PNG -> verify normalized deskewed+CLAHE sidecar is persisted and metadata recorded
    r_png = _ingest(client, "skewed_plan.png", _make_crisp_png(), mime="image/png", project_id=1)
    assert r_png.status_code == 200, r_png.text
    s_png = IngestedAttachmentSummary.model_validate(r_png.json())
    norm_rel = s_png.preflight_quality.get("normalized_relpath")
    norm_sha = s_png.preflight_quality.get("normalized_sha256")
    assert norm_rel == f"{s_png.attachment_id}.normalized.png"
    assert isinstance(norm_sha, str) and len(norm_sha) == 64
    assert "dynamic_range_before" in s_png.preflight_quality
    assert "dynamic_range_after" in s_png.preflight_quality
    sidecar_path = ingest_dir / norm_rel
    assert sidecar_path.is_file()
    sidecar_bytes = ingest_store.read_normalized_sidecar_bytes(s_png.attachment_id, user_id=1, project_id=1)
    assert sidecar_bytes is not None and hashlib.sha256(sidecar_bytes).hexdigest() == norm_sha

    # 3. Pin the attachment -> verify TTL & LRU eviction skip pinned=1, while unpinned sidecar is unlinked
    with sqlite3.connect(str(db_path)) as conn:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(ingested_attachments)").fetchall()}
        assert "pinned" in cols
    assert ingest_store.pin_attachments([s_png.attachment_id], user_id=1, project_id=1) == 1

    # Force expiry timestamp into the past on pinned attachment + save an unpinned expiring raster
    with sqlite3.connect(str(db_path)) as conn:
        conn.execute("UPDATE ingested_attachments SET expires_at = 1.0 WHERE attachment_id = ?", (s_png.attachment_id,))
        conn.commit()

    r_unpinned = _ingest(client, "unpinned.png", _make_crisp_png(), mime="image/png", project_id=1)
    assert r_unpinned.status_code == 200
    s_unpinned = IngestedAttachmentSummary.model_validate(r_unpinned.json())
    unpinned_sidecar = ingest_dir / f"{s_unpinned.attachment_id}.normalized.png"
    assert unpinned_sidecar.is_file()

    with sqlite3.connect(str(db_path)) as conn:
        conn.execute("UPDATE ingested_attachments SET expires_at = 1.0 WHERE attachment_id = ?", (s_unpinned.attachment_id,))
        conn.commit()

    evicted = ingest_store.cleanup_store(max_total_bytes=1)
    assert evicted >= 1
    assert not (ingest_dir / f"{s_unpinned.attachment_id}.bin").exists()
    assert not unpinned_sidecar.exists()
    assert sidecar_path.is_file()
    assert ingest_store.get_attachment_summary(s_png.attachment_id, user_id=1, project_id=1).attachment_id == s_png.attachment_id


def test_cad_2d_crlf_cp1252_and_extended_entities_and_nested_blocks(assistant):
    client, *_ = assistant
    IngestedAttachmentSummary = _summary_model()

    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 4
    blk = doc.blocks.new(name="COL_FRAME")
    blk.add_line((0.0, 0.0), (1000.0, 0.0))
    blk.add_attdef("MARK", insert=(100.0, 100.0))

    msp = doc.modelspace()
    msp.add_ellipse(center=(3000.0, 2000.0), major_axis=(1000.0, 0.0), ratio=0.5)
    msp.add_spline([(0.0, 0.0), (2000.0, 1500.0), (6000.0, 0.0)])
    hatch = msp.add_hatch(color=2)
    hatch.paths.add_polyline_path([(0.0, 0.0), (2000.0, 0.0), (2000.0, 1000.0), (0.0, 1000.0)], is_closed=True)
    msp.add_solid([(0.0, 0.0), (500.0, 0.0), (0.0, 500.0), (500.0, 500.0)])
    msp.add_3dface([(0.0, 0.0, 0.0), (1000.0, 0.0, 0.0), (1000.0, 1000.0, 0.0), (0.0, 1000.0, 0.0)])
    ins = msp.add_blockref("COL_FRAME", insert=(5000.0, 3000.0))
    ins.add_auto_attribs({"MARK": "C1 \u00d8200"})  # cp1252-representable diameter symbol

    buf = io.StringIO()
    doc.write(buf)
    cp1252_crlf_bytes = buf.getvalue().replace("\n", "\r\n").encode("cp1252")

    resp = _ingest(client, "extended_cp1252.dxf", cp1252_crlf_bytes, mime="application/dxf")
    assert resp.status_code == 200, resp.text
    s = IngestedAttachmentSummary.model_validate(resp.json())
    assert s.detected_format == "dxf"
    assert s.quarantined is False
    counts = s.extracted_facts["entity_counts"]
    for etype in ("ELLIPSE", "SPLINE", "HATCH", "SOLID", "3DFACE", "INSERT"):
        assert counts.get(etype, 0) >= 1, f"Missing {etype} in {counts}"
    assert s.extracted_facts["nested_block_entity_counts"].get("LINE", 0) >= 1
    assert any("C1" in attr.get("text", "") for attr in s.extracted_facts["block_attributes"])
    assert s.extracted_facts["bounds_m"]["span_x_m"] == pytest.approx(6.0, abs=1e-6)


def test_pdf_vector_scale_verification_prompt_and_explicit_scale(assistant):
    client, *_ = assistant
    IngestedAttachmentSummary = _summary_model()

    # Vector PDF without scale ratio prompts plain-English clarification while staying pdf_vector & non-quarantined
    vec_no_scale = _build_minimal_pdf(vector=True)
    r_noscale = _ingest(client, "no_scale_plan.pdf", vec_no_scale, mime="application/pdf")
    assert r_noscale.status_code == 200
    s_noscale = IngestedAttachmentSummary.model_validate(r_noscale.json())
    assert s_noscale.detected_format == "pdf_vector"
    assert s_noscale.quarantined is False
    assert s_noscale.requires_clarification is True
    assert s_noscale.clarification_reasons

    # Vector PDF with explicit SCALE 1:100 verifies scale without clarification
    stream_scaled = (
        b"BT /F1 12 Tf 72 720 Td (SCALE 1:100 SPAN 24.0 m ISMB 350) Tj ET\n"
        b"0.5 w 50 50 m 550 50 l 550 300 l 50 300 l 50 50 l S\n"
    )
    comp = zlib.compress(stream_scaled)
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        f"<< /Length {len(comp)} /Filter /FlateDecode >>\nstream\n".encode("ascii") + comp + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    parts = [b"%PDF-1.4\n"]
    offs = [0]
    for i, bdy in enumerate(objs, start=1):
        offs.append(sum(len(p) for p in parts))
        parts.append(f"{i} 0 obj\n".encode("ascii") + bdy + b"\nendobj\n")
    xref_off = sum(len(p) for p in parts)
    parts.append(f"xref\n0 {len(objs)+1}\n0000000000 65535 f \n".encode("ascii"))
    for o in offs[1:]:
        parts.append(f"{o:010d} 00000 n \n".encode("ascii"))
    parts.append(f"trailer\n<< /Size {len(objs)+1} /Root 1 0 R >>\nstartxref\n{xref_off}\n%%EOF\n".encode("ascii"))
    r_scaled = _ingest(client, "scaled_plan.pdf", b"".join(parts), mime="application/pdf")
    assert r_scaled.status_code == 200
    s_scaled = IngestedAttachmentSummary.model_validate(r_scaled.json())
    assert s_scaled.detected_format == "pdf_vector"
    assert s_scaled.requires_clarification is False
    assert s_scaled.confidence_summary["scale_calibration"] == "MEASURED_HIGH_CONF"


def test_bim_cad_3d_ifc_sandbox_hosted_openings_and_rotated_placements(assistant):
    client, *_ = assistant
    IngestedAttachmentSummary = _summary_model()

    f = ifcopenshell.file(schema="IFC4")
    proj = f.createIfcProject(ifcopenshell.guid.new(), Name="Rotated Assembly")
    site = f.createIfcSite(ifcopenshell.guid.new(), Name="Site")
    bldg = f.createIfcBuilding(ifcopenshell.guid.new(), Name="Bldg")
    storey = f.createIfcBuildingStorey(ifcopenshell.guid.new(), Name="Level 1", Elevation=0.0)

    # Parent assembly rotated 90 deg around Z at (10, 2, 0), child wall at local (3, 0, 0) -> world (10, 5, 0)
    parent_ap = f.createIfcAxis2Placement3D(
        Location=f.createIfcCartesianPoint((10.0, 2.0, 0.0)),
        Axis=f.createIfcDirection((0.0, 0.0, 1.0)),
        RefDirection=f.createIfcDirection((0.0, 1.0, 0.0)),
    )
    parent_pl = f.createIfcLocalPlacement(RelativePlacement=parent_ap)
    child_ap = f.createIfcAxis2Placement3D(
        Location=f.createIfcCartesianPoint((3.0, 0.0, 0.0)),
    )
    child_pl = f.createIfcLocalPlacement(PlacementRelTo=parent_pl, RelativePlacement=child_ap)

    wall = f.createIfcWall(ifcopenshell.guid.new(), Name="W-North", ObjectPlacement=child_pl)
    opening = f.createIfcOpeningElement(ifcopenshell.guid.new(), Name="OP-1")
    window = f.createIfcWindow(ifcopenshell.guid.new(), Name="WIN-1")
    mat = f.createIfcMaterial(Name="Concrete M25")
    f.createIfcRelVoidsElement(ifcopenshell.guid.new(), RelatingBuildingElement=wall, RelatedOpeningElement=opening)
    f.createIfcRelFillsElement(ifcopenshell.guid.new(), RelatingOpeningElement=opening, RelatedBuildingElement=window)
    f.createIfcRelAssociatesMaterial(ifcopenshell.guid.new(), RelatedObjects=[wall], RelatingMaterial=mat)
    f.createIfcRelAggregates(ifcopenshell.guid.new(), RelatingObject=proj, RelatedObjects=[site])
    f.createIfcRelAggregates(ifcopenshell.guid.new(), RelatingObject=site, RelatedObjects=[bldg])
    f.createIfcRelAggregates(ifcopenshell.guid.new(), RelatingObject=bldg, RelatedObjects=[storey])
    f.createIfcRelContainedInSpatialStructure(
        ifcopenshell.guid.new(),
        RelatingStructure=storey,
        RelatedElements=[wall, window],
    )

    resp = _ingest(client, "rotated_wall.ifc", f.to_string().encode("utf-8"))
    assert resp.status_code == 200, resp.text
    s = IngestedAttachmentSummary.model_validate(resp.json())
    assert s.quarantined is False
    assert s.provenance_tag == "IFC_PARSED"
    hosted = s.extracted_facts.get("hosted_openings") or []
    assert len(hosted) == 1
    assert hosted[0]["host_ifc_type"] == "IfcWall"
    assert hosted[0]["filling_ifc_type"] == "IfcWindow"

    wall_sample = next(e for e in s.extracted_facts["sample_elements"] if e["ifc_type"] == "IfcWall")
    assert wall_sample["world_origin"] == pytest.approx([10.0, 5.0, 0.0], abs=1e-4)
    assert wall_sample["material"] == "Concrete M25"
