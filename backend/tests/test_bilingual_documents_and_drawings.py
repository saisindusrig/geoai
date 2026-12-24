"""Wave 8 Tests: Bilingual Indic Fonts, ReportLab Zero-Tofu PDFs & Non-Overlapping Dual-Language 2D Drawings."""

from __future__ import annotations

import io
from types import SimpleNamespace

import ezdxf
import pytest

from app.core.security import get_current_user
from app.db.models import DesignScenario, ModelRevision, Project, ProjectHead, User
from app.domain.user_preferences import UserLanguage
from app.main import app
from app.services.cad_kernel.dxf_codec import diff_dxf_against_kernel, export_to_dxf, import_from_dxf
from app.services.cad_kernel.models import (
    CadDocumentV1,
    Dimension2D,
    RoomZone2D,
    Text2D,
    Wall2D,
)
from app.services.design.arch_sheet_publisher import (
    publish_sheet_batch_zip,
    render_sheet_dxf_bytes,
    render_sheet_pdf_bytes,
    render_sheet_svg_bytes,
)
from app.services.exports.artifact_reconciliation import _extract_pdf_text_and_fonts
from app.services.exports.bilingual_formatter import (
    SUPPORTED_LANGUAGES,
    format_canonical_dimension_once,
    has_target_script,
    register_reportlab_bilingual_fonts,
    resolve_bilingual_label_boxes,
    translate_drawing_label,
    translate_phrase,
    validate_font_manifest,
    verify_font_glyph_coverage,
)
from app.services.exports.pdf_report import build_pdf, build_revision_pdf, revision_report_snapshot


def test_font_manifest_26_ttfs_present_checksummed_and_registered() -> None:
    manifest_res = validate_font_manifest(verify_sha256=True)
    assert manifest_res.total_fonts == 26
    assert manifest_res.verified_fonts == 26
    assert manifest_res.missing_files == []
    assert manifest_res.checksum_mismatches == []
    assert manifest_res.passed is True

    reg_res = register_reportlab_bilingual_fonts(verify_sha256=False)
    assert reg_res.passed is True
    assert len(reg_res.registered_reportlab_fonts) == 26


@pytest.mark.parametrize("lang", SUPPORTED_LANGUAGES)
def test_all_10_languages_zero_tofu_and_pdf_dual_audience_separation(lang: UserLanguage) -> None:
    phrases = [
        translate_phrase("report_title", lang),
        translate_phrase("preliminary_stamp", lang),
        translate_phrase("owner_signoff_notice", lang),
        translate_phrase("sec_project_summary", lang),
        translate_drawing_label("Office", lang),
        translate_drawing_label("Kitchen", lang),
    ]
    for txt in phrases:
        cov = verify_font_glyph_coverage(txt, lang)
        assert cov.passed is True, f"{lang}: missing glyphs {cov.missing_codepoints} in {txt!r}"
        assert has_target_script(txt, lang)

    project = SimpleNamespace(
        id=101,
        name="Civic Hub",
        project_type="building",
        units="metric",
        location_name="Bengaluru",
        center_lat=12.9716,
        center_lng=77.5946,
        status="draft",
        accuracy_tier="preliminary",
    )
    scenario = SimpleNamespace(
        id=11,
        assumptions_json=["Soil SBC 220 kPa assumed pending geotech borelog."],
        design_output_json={
            "summary": "Three-storey commercial building with 24 m x 16 m footprint." if lang == "en" else "",
            "geometry": {"width_m": 24.0, "depth_m": 16.0, "floors": 3},
            "calculated": {
                "cost_summary": {
                    "total_low": 1000000,
                    "total_medium": 1200000,
                    "total_high": 1450000,
                    "currency": "INR",
                    "contingency_percent": 10,
                }
            },
        },
    )
    eng_audit = {
        "designBasis": {
            "codeSuite": "IS 456:2000 / IS 800:2007 / IS 1893:2016",
            "concreteGrade": "M30",
            "rebarGrade": "Fe500D",
            "steelGrade": "E350",
            "seismicZone": "III",
            "seismicZoneFactorZ": 0.16,
            "basicWindSpeedMs": 33,
            "designWindPressureKpa": 0.65,
            "soilSbcKpa": 220,
            "soilSbcProvenance": "ASSUMED",
        },
        "overallStatus": "PASS",
        "maxUtilization": 0.72,
        "checks": [
            {
                "check": "Flexural Capacity",
                "codeClause": "IS 456 Cl. 38.1",
                "formula": "Mu = 0.87*fy*Ast*d*(1 - Ast*fy/(bd*fck))",
                "substitution": "142.5 kNm <= 198.0 kNm",
                "demand": "142.5 kNm",
                "capacity": "198.0 kNm",
                "utilization": 0.72,
                "status": "PASS",
            }
        ],
    }

    pdf_bytes = build_pdf(project, None, scenario, None, engineering_audit=eng_audit, language=lang)
    assert pdf_bytes.startswith(b"%PDF-")
    parsed = _extract_pdf_text_and_fonts(pdf_bytes)
    assert parsed["page_count"] >= 2
    assert len(parsed["font_names"]) >= 1
    # Authoritative English dossier & code clauses preserved across all languages
    assert "IS 456 Cl. 38.1" in parsed["combined_text"]
    assert "Flexural Capacity" in parsed["combined_text"]
    if lang != "en":
        assert any("NotoSans" in fn for fn in parsed["font_names"]), f"Expected NotoSans TTF embedded for {lang}: {parsed['font_names']}"


def test_bilingual_2d_labels_no_overlap_and_single_canonical_dimension() -> None:
    doc = CadDocumentV1(
        walls=[
            Wall2D(entity_id="w1", start=(0.0, 0.0), end=(6.0, 0.0), thickness_m=0.23),
            Wall2D(entity_id="w2", start=(6.0, 0.0), end=(6.0, 4.0), thickness_m=0.23),
            Wall2D(entity_id="w3", start=(6.0, 4.0), end=(0.0, 4.0), thickness_m=0.23),
            Wall2D(entity_id="w4", start=(0.0, 4.0), end=(0.0, 0.0), thickness_m=0.23),
        ],
        rooms=[
            RoomZone2D(
                entity_id="rm_ent_1",
                room_id="rm_1",
                name="Office 101",
                polygon_xy=[(0.0, 0.0), (3.0, 0.0), (3.0, 4.0), (0.0, 4.0)],
                area_m2=12.0,
                perimeter_m=14.0,
            ),
            RoomZone2D(
                entity_id="rm_ent_2",
                room_id="rm_2",
                name="Kitchen",
                polygon_xy=[(0.1, 0.1), (2.9, 0.1), (2.9, 3.9), (0.1, 3.9)],
                area_m2=10.64,
                perimeter_m=13.6,
            ),
        ],
        entities=[
            Text2D(entity_id="txt_1", position=(1.5, 2.0), text="Reception", height_m=0.25),
            Dimension2D(
                entity_id="dim_1",
                p1=(0.0, 0.0),
                p2=(6.0, 0.0),
                offset_m=-0.8,
                label_text="6.000 m / 6.000 m",
                associated_entity_ids=["w1"],
            ),
        ],
    )

    # Bounding-box collision resolver eliminates overlaps even for nearly coincident rooms/text
    plan = resolve_bilingual_label_boxes(
        [
            {"label_id": "r1", "text": "Office 101", "x": 1.5, "y": 2.0, "height": 0.28, "anchor": "middle", "kind": "room"},
            {"label_id": "r2", "text": "Kitchen", "x": 1.5, "y": 2.0, "height": 0.28, "anchor": "middle", "kind": "room"},
            {"label_id": "t1", "text": "Reception", "x": 1.5, "y": 2.0, "height": 0.25, "anchor": "start", "kind": "annotation"},
        ],
        language="hi",
        bilingual_drawing_labels=True,
    )
    assert plan.overlap_count == 0
    assert all(item.translated_text and has_target_script(item.translated_text, "hi") for item in plan.items)
    assert format_canonical_dimension_once(6.0, label_text="6.000 m / 6.000 m") == "6.000 m"

    # DXF export with bilingualDrawingLabels=True emits dual-language overlays & stays roundtrip-lossless
    dxf_bytes = export_to_dxf(doc, as_bytes=True, language="te", bilingual_drawing_labels=True)
    assert isinstance(dxf_bytes, bytes)
    ez = ezdxf.read(io.StringIO(dxf_bytes.decode("utf-8")))
    text_vals = [str(e.dxf.text) for e in ez.modelspace() if e.dxftype() == "TEXT"]
    assert any("కార్యాలయం" in tv for tv in text_vals)
    assert any("వంటగది" in tv for tv in text_vals)
    assert any("రిసెప్షన్" in tv for tv in text_vals)
    # Dimension appears once cleanly in XDATA / DXF without duplication
    dim_ents = [e for e in ez.modelspace() if e.dxftype() == "DIMENSION"]
    assert len(dim_ents) == 1
    restored = import_from_dxf(dxf_bytes, base_doc=doc)
    assert len(restored.rooms) == 2
    assert len(restored.entities) == 2
    assert diff_dxf_against_kernel(dxf_bytes, doc) == []

    # Sheet PDF, SVG, DXF & ZIP publisher support bilingual labels without errors
    sheet_pdf = render_sheet_pdf_bytes(
        doc, doc.sheets[0], "monochrome.ctb", project_name="Bilingual Sheet", language="ta", bilingual_drawing_labels=True
    )
    assert sheet_pdf.startswith(b"%PDF-")
    parsed_sheet = _extract_pdf_text_and_fonts(sheet_pdf)
    assert any("NotoSansTamil" in fn for fn in parsed_sheet["font_names"])

    sheet_svg = render_sheet_svg_bytes(
        doc, doc.sheets[0], "monochrome.ctb", project_name="Bilingual Sheet", language="kn", bilingual_drawing_labels=True
    ).decode("utf-8")
    assert "ಕಛೇರಿ" in sheet_svg
    assert "6.000 m" in sheet_svg

    sheet_dxf = render_sheet_dxf_bytes(
        doc, sheet=doc.sheets[0], project_name="Bilingual Sheet", language="ml", bilingual_drawing_labels=True
    )
    assert b"$INSUNITS" in sheet_dxf

    zip_bytes, manifest = publish_sheet_batch_zip(
        doc, project_id=1, project_name="Bilingual Sheet", language="gu", bilingual_drawing_labels=True
    )
    assert zip_bytes.startswith(b"PK\x03\x04")
    assert len(manifest["files"]) >= 3


def test_exports_routes_forward_user_language_and_bilingual_drawing_labels(client, db_session) -> None:
    user = User(
        name="Priya",
        email="priya@example.test",
        role="owner",
        plan="pro",
        preferences_json={"language": "hi", "bilingualDrawingLabels": True},
    )
    db_session.add(user)
    db_session.flush()

    proj = Project(
        user_id=user.id,
        name="Hindi Prefs Villa",
        project_type="building",
        units="metric",
        center_lat=12.9716,
        center_lng=77.5946,
    )
    db_session.add(proj)
    db_session.flush()

    scen = DesignScenario(
        project_id=proj.id,
        name="Scenario 1",
        input_parameters_json={},
        design_output_json={"summary": "Preliminary residential layout."},
        assumptions_json=["SBC 200 kPa assumed"],
        status="completed",
    )
    db_session.add(scen)
    db_session.flush()

    cad_doc = CadDocumentV1(
        walls=[Wall2D(entity_id="w1", start=(0.0, 0.0), end=(5.0, 0.0), thickness_m=0.23)],
        rooms=[
            RoomZone2D(
                entity_id="r1_ent",
                room_id="r1",
                name="Living Room",
                polygon_xy=[(0.0, 0.0), (5.0, 0.0), (5.0, 4.0), (0.0, 4.0)],
                area_m2=20.0,
                perimeter_m=18.0,
            )
        ],
    ).model_dump(mode="json")

    rev = ModelRevision(
        project_id=proj.id,
        design_scenario_id=scen.id,
        revision_number=1,
        source="test",
        document_json={
            "schema_version": 1,
            "project_id": proj.id,
            "scenario_id": scen.id,
            "project_type": "building",
            "units": "metric",
            "components": [
                {
                    "id": "slab-1",
                    "name": "Floor Slab",
                    "category": "slabs",
                    "catalog_id": "str_rcc_slab",
                    "identity": {"component_id": "slab-1", "catalog_id": "str_rcc_slab"},
                    "geometry": {"kind": "box", "size": [5.0, 4.0, 0.15]},
                    "transform": {"position": [2.5, 2.0, 0.0], "rotation_deg": [0.0, 0.0, 0.0], "scale": [1.0, 1.0, 1.0]},
                }
            ],
            "cad_2d": cad_doc,
        },
        user_id=user.id,
    )
    db_session.add(rev)
    db_session.flush()
    db_session.add(ProjectHead(project_id=proj.id, canonical_scenario_id=scen.id, head_revision_id=rev.id, head_etag='"r1"'))
    db_session.commit()

    app.dependency_overrides[get_current_user] = lambda: user
    try:
        res_pdf = client.get(f"/api/projects/{proj.id}/exports/pdf?mode=latest_saved&draft_preview=true")
        assert res_pdf.status_code == 200
        assert res_pdf.headers.get("X-Struvo-Language") == "hi"
        parsed = _extract_pdf_text_and_fonts(res_pdf.content)
        assert any("NotoSansDevanagari" in fn for fn in parsed["font_names"])

        res_exact = client.get(
            f"/api/projects/{proj.id}/exports/pdf?mode=exact_revision&scenario_id={scen.id}&revision_id={rev.id}&draft_preview=true"
        )
        assert res_exact.status_code == 200
        assert res_exact.headers.get("X-Struvo-Language") == "hi"

        res_dxf = client.get(f"/api/projects/{proj.id}/exports/model.dxf?revision_id={rev.id}&draft_preview=true")
        assert res_dxf.status_code == 200
        assert res_dxf.headers.get("X-Struvo-Language") == "hi"
        assert res_dxf.headers.get("X-Struvo-Bilingual-Labels") == "true"
        dxf_txt = res_dxf.content.decode("utf-8")
        assert "बैठक कक्ष" in dxf_txt
    finally:
        app.dependency_overrides.pop(get_current_user, None)
