"""PDF report generation with ReportLab (all 14 sections from the spec)."""

import io
import json
import hashlib
from copy import deepcopy
from pathlib import Path
from datetime import datetime, timezone
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (
    Image,
    PageBreak,
    Paragraph as _MarkupParagraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.core.disclaimer import DISCLAIMER
from app.domain.user_preferences import UserLanguage
from app.services.exports.bilingual_formatter import (
    format_bilingual_section_header,
    format_reportlab_markup,
    primary_reportlab_font_for_language,
    register_reportlab_bilingual_fonts,
    translate_owner_summary_payload,
    translate_phrase,
    verify_font_glyph_coverage,
)

styles = getSampleStyleSheet()
H1 = styles["Heading1"]
H2 = styles["Heading2"]
BODY = styles["BodyText"]
WARN = ParagraphStyle("warn", parent=BODY, textColor=colors.HexColor("#8a1f1f"), fontSize=8)
NOTE = ParagraphStyle("note", parent=BODY, textColor=colors.HexColor("#555555"), fontSize=9)


def _styles_for_language(language: UserLanguage) -> dict[str, ParagraphStyle]:
    register_reportlab_bilingual_fonts()
    if language == "en":
        return {"H1": H1, "H2": H2, "BODY": BODY, "WARN": WARN, "NOTE": NOTE}
    font_reg = primary_reportlab_font_for_language(language, bold=False)
    font_bold = primary_reportlab_font_for_language(language, bold=True)
    body = ParagraphStyle(f"body_{language}", parent=BODY, fontName=font_reg, leading=15)
    return {
        "H1": ParagraphStyle(f"h1_{language}", parent=H1, fontName=font_bold, leading=22),
        "H2": ParagraphStyle(f"h2_{language}", parent=H2, fontName=font_bold, leading=18),
        "BODY": body,
        "WARN": ParagraphStyle(f"warn_{language}", parent=WARN, fontName=font_reg, leading=12),
        "NOTE": ParagraphStyle(f"note_{language}", parent=NOTE, fontName=font_reg, leading=13),
    }


def Paragraph(text, style, *, language: UserLanguage = "en", bold: bool = False):
    """Report content is text, never executable ReportLab markup or URLs."""
    if language == "en":
        return _MarkupParagraph(escape(str(text)), style)
    return _MarkupParagraph(format_reportlab_markup(str(text), language, bold=bold), style)


def _bullets(items: list[str]) -> list:
    if not items:
        return [Paragraph("Data not available. Upload survey data or generate a design scenario first.", NOTE)]
    return [Paragraph(f"\u2022 {item}", BODY) for item in items]


def _bounded_rows(rows):
    """Preserve every character while allowing large JSON values to paginate."""
    return [(key if offset == 0 else f"{key} (continued)", str(value)[offset:offset + 512])
            for key, value in rows for offset in range(0, max(1, len(str(value))), 512)]


def _kv_table(rows: list[tuple[str, str]], *, bounded=False) -> Table:
    if bounded:
        rows = _bounded_rows(rows)
    table = Table([[_MarkupParagraph(f"<b>{escape(str(k))}</b>", BODY), Paragraph(str(v), BODY)] for k, v in rows],
                  colWidths=[6 * cm, 10 * cm])
    table.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    return table


def _design_review_section(review: dict | None) -> list:
    if not review:
        return [Paragraph("Design engineering review not available — generate a design scenario first.", NOTE)]
    out: list = []
    out.append(_kv_table([
        ("Validation status", review.get("validation_status", "n/a")),
        ("Validation score", str(review.get("validation_score", "n/a"))),
        ("Geometry mode", review.get("geometry_mode", "n/a")),
        ("Elevation mode", review.get("elevation_mode", "n/a")),
        ("Planning mode", review.get("planning_mode", "n/a")),
        ("Alignment-based", "Yes" if review.get("alignment_based") else "No"),
    ]))
    warnings = review.get("warnings") or []
    if warnings:
        out.append(Spacer(1, 0.3 * cm))
        out.append(Paragraph("Design validation warnings:", BODY))
        out.extend(_bullets(warnings[:8]))
    recs = review.get("recommendations") or []
    if recs:
        out.append(Spacer(1, 0.3 * cm))
        out.append(Paragraph("Recommendations:", BODY))
        out.extend(_bullets(recs[:6]))
    out.append(Spacer(1, 0.3 * cm))
    out.append(Paragraph(review.get("conceptual_disclaimer", ""), WARN))
    return out


def _validation_section(validation: dict | None) -> list:
    if not validation:
        return [Paragraph("Validation not run.", NOTE)]
    out: list = []
    out.append(_kv_table([
        ("Accuracy tier", validation.get("accuracy_tier", "visual")),
        ("Database mode", validation.get("database_mode", "unknown")),
        ("Ready for design", "Yes" if validation.get("ready_for_design") else "No"),
        ("Ready for BOQ", "Yes" if validation.get("ready_for_boq") else "No"),
    ]))
    warnings = validation.get("warnings") or []
    if warnings:
        out.append(Spacer(1, 0.3 * cm))
        out.append(Paragraph("Validation warnings:", BODY))
        out.extend(_bullets(warnings[:8]))
    steps = validation.get("recommended_next_steps") or []
    if steps:
        out.append(Spacer(1, 0.3 * cm))
        out.append(Paragraph("Recommended next steps:", BODY))
        out.extend(_bullets(steps[:6]))
    return out


def revision_report_snapshot(project_id, scenario_id, revision):
    """Detach only persisted model data. Never attach mutable/latest calculations."""
    document = deepcopy(revision.document_json)
    if (revision.project_id != project_id or revision.design_scenario_id != scenario_id
            or not isinstance(document, dict) or document.get("project_id") != project_id
            or document.get("scenario_id") != scenario_id or document.get("schema_version") != 1
            or document.get("units") != "metric" or not isinstance(document.get("components"), list)
            or any(not isinstance(c, dict) for c in document["components"])
            or not isinstance(document.get("structural_layout", {}), dict)):
        raise ValueError("SAVED_REPORT_SNAPSHOT_UNSUPPORTED")
    try:
        raw = json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError("SAVED_REPORT_SNAPSHOT_UNSUPPORTED") from exc
    return dict(mode="exact_revision", project_id=project_id, scenario_id=scenario_id,
                revision_id=revision.id, revision_number=revision.revision_number,
                saved_at=revision.created_at.isoformat(), source=revision.source,
                document_sha256=hashlib.sha256(raw.encode("utf-8")).hexdigest(),
                digest_format="sorted-json-utf8-v1", document=document)


def build_revision_pdf(
    snapshot,
    *,
    language: UserLanguage = "en",
    bilingual_headers: bool = True,
) -> bytes:
    """Saved model record, deliberately not a backfilled engineering calculation."""
    snap = deepcopy(snapshot)
    document = snap["document"]
    if snap["mode"] != "exact_revision" or document["project_id"] != snap["project_id"] or document["scenario_id"] != snap["scenario_id"]:
        raise ValueError("REPORT_SNAPSHOT_IDENTITY_MISMATCH")
    raw = json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    if hashlib.sha256(raw.encode("utf-8")).hexdigest() != snap["document_sha256"]:
        raise ValueError("REPORT_SNAPSHOT_DIGEST_MISMATCH")
    lang_styles = _styles_for_language(language)
    l_h1 = lang_styles["H1"]
    l_h2 = lang_styles["H2"]
    l_body = lang_styles["BODY"]
    l_warn = lang_styles["WARN"]
    l_note = lang_styles["NOTE"]
    buf = io.BytesIO()
    pdf = SimpleDocTemplate(buf, pagesize=A4, title=f"StruvoCivil Saved Model Revision {snap['revision_id']}")
    rev_title = (
        format_bilingual_section_header(
            "saved_revision_title",
            "StruvoCivil — Exact Saved Model Revision",
            language,
            bilingual=bilingual_headers,
        )
        if language != "en"
        else "StruvoCivil — Exact Saved Model Revision"
    )
    story = [
        Paragraph(rev_title, l_h1, language=language, bold=True),
        Paragraph(
            translate_phrase("owner_signoff_notice", language)
            if language != "en"
            else "LIMITED MODEL RECORD. Engineering calculations, design approval and certification are not included.",
            l_warn,
            language=language,
        ),
    ]
    story.append(_kv_table([(key, str(snap[key])) for key in (
        "mode", "project_id", "scenario_id", "revision_id", "revision_number", "saved_at", "source", "document_sha256", "digest_format")]))
    story.extend([Paragraph("Snapshot scope and exclusions", H2), Paragraph(
        "Only the immutable saved model document is represented. Unsaved drafts and previews are excluded. "
        "Historical project names, scenario inputs, mutable scenario assumptions, site analysis, BOQ, costs, "
        "solver results and engineering validation are not revision-snapshotted by this contract and are excluded. "
        "No latest result or current project placement is substituted. Stored metadata is provenance, not verified evidence or approval.", WARN)])
    story.append(Paragraph("Saved inputs and units", H2))
    story.append(_kv_table([("Model units", "metric: local ENU metres; rotations degrees; scale unitless"),
                           ("Project type (saved)", document.get("project_type", "unknown")),
                           ("Saved origin", json.dumps(document.get("origin", {}), sort_keys=True)),
                           ("Saved generator inputs (unverified)", json.dumps(document.get("generator_parameters", {}), sort_keys=True))], bounded=True))
    layout = document.get("structural_layout") or {}
    story.append(Paragraph("Saved layout assumptions and rule inputs (unqualified)", H2))
    story.append(Paragraph(json.dumps({key: layout.get(key) for key in ("assumptions", "rule_preset")}, ensure_ascii=False, sort_keys=True), BODY))
    story.append(Paragraph("Saved components", H2))
    for component in document["components"]:
        if not isinstance(component, dict):
            raise ValueError("SAVED_REPORT_SNAPSHOT_UNSUPPORTED")
        story.append(_kv_table([(key, json.dumps(component.get(key), ensure_ascii=False, sort_keys=True)) for key in (
            "id", "name", "category", "parent_id", "visible", "locked", "geometry", "transform", "material", "quantity", "metadata")], bounded=True))
        story.append(Spacer(1, .2 * cm))
    if not document["components"]:
        story.append(Paragraph("Saved model contains no components.", l_note))
    story.append(Paragraph("Saved document provenance (unverified)", H2))
    story.append(Paragraph(json.dumps(document.get("metadata", {}), ensure_ascii=False, sort_keys=True), BODY))
    story.append(Paragraph("Engineering limitations", H2))
    story.append(Paragraph("No calculation results or professional approvals are authenticated by this model record. "
                           "A complete engineering report requires independently qualified results bound to this exact document hash, revision, method and load case.", WARN))
    story.append(Paragraph(DISCLAIMER, WARN))
    pdf.build(story)
    return buf.getvalue()


def build_pdf(
    project,
    analysis,
    scenario,
    estimate,
    validation: dict | None = None,
    *,
    report_context=None,
    engineering_audit: dict | None = None,
    language: UserLanguage = "en",
    bilingual_headers: bool = True,
) -> bytes:
    lang_styles = _styles_for_language(language)
    l_h2 = lang_styles["H2"]
    l_body = lang_styles["BODY"]
    l_warn = lang_styles["WARN"]

    def _hdr(key: str, en_text: str):
        label = (
            format_bilingual_section_header(key, en_text, language, bilingual=bilingual_headers)
            if language != "en"
            else en_text
        )
        cov = verify_font_glyph_coverage(label, language, bold=True)
        if not cov.passed:
            label = en_text
        return Paragraph(label, l_h2 if language != "en" else H2, language=language, bold=True)

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, title=f"StruvoCivil Preliminary Plan - {project.name}")
    design = (scenario.design_output_json or {}) if scenario else {}
    calc = design.get("calculated", {})
    owner_tr = translate_owner_summary_payload(
        summary_text=(design.get("summary") if scenario else None),
        language=language,
    )
    story = []

    # 1. Cover page
    story.append(Spacer(1, 5 * cm))
    story.append(Image(str(Path(__file__).parent / "assets" / "struvocivil-main-light.png"), width=7.6 * cm, height=5.2 * cm))
    cover_title = f"{owner_tr['report_title']}: {project.name}"
    story.append(Paragraph(cover_title, l_h2, language=language, bold=True))
    story.append(Paragraph(f"Project type: {project.project_type.title()} | Units: {project.units} | Language: {language}", BODY))
    story.append(Paragraph(f"Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}", BODY))
    context = report_context or {"mode": "latest_saved", "project_id": project.id, "scenario_id": scenario.id if scenario else None}
    story.append(_kv_table([(key, str(value)) for key, value in context.items()]))
    story.append(Paragraph(owner_tr["signoff_notice"], l_warn, language=language))
    story.append(Paragraph("LATEST SAVED PLANNING STATE — not an exact model-revision report. "
                           "Project-level analysis and estimates may have independent timestamps and are not verified as matching a model revision. Unsaved work is excluded.", WARN))
    story.append(Spacer(1, 2 * cm))
    story.append(Paragraph(DISCLAIMER, WARN))
    story.append(PageBreak())

    # 2. Project summary (Owner-facing language + authoritative technical metrics)
    story.append(_hdr("sec_project_summary", "2. Project Summary"))
    summary_text = owner_tr["owner_summary"]
    story.append(Paragraph(summary_text, l_body if language != "en" else BODY, language=language))
    if language != "en":
        story.append(Paragraph(owner_tr["signoff_notice"], l_warn, language=language))
    loc = project.location_name or (
        f"{project.center_lat}, {project.center_lng}" if project.center_lat is not None else "Not set"
    )
    boundary_area = validation.get("boundary_area_sqm") if validation else None
    align_len = validation.get("alignment_length_m") if validation else None
    story.append(_kv_table([
        ("Location", loc),
        ("Status", project.status),
        ("Accuracy tier", getattr(project, "accuracy_tier", None) or validation.get("accuracy_tier", "visual") if validation else "visual"),
        ("Boundary area", f"{boundary_area:,.0f} sqm" if boundary_area else "Not available"),
        ("Alignment length", f"{align_len:,.0f} m" if align_len else "Not available"),
        ("AI provider", design.get("ai_provider", "Not generated")),
    ]))

    # 3 & 4. Map / model placeholders
    story.append(_hdr("sec_location_map", "3. Location Map"))
    story.append(Paragraph(
        "Interactive map available in the application. Export GeoJSON for GIS workflows.",
        BODY,
    ))
    story.append(_hdr("sec_3d_model", "4. 3D Model"))
    story.append(Paragraph(
        "Interactive 3D model available in the application when a design scenario has been generated.",
        BODY,
    ))

    # 5. Site analysis
    story.append(_hdr("sec_site_analysis", "5. Site Analysis & Terrain"))
    if analysis is not None:
        story.append(_kv_table([
            ("Area", f"{analysis.area_sqm:,.0f} sqm" if analysis.area_sqm else "n/a"),
            ("Perimeter", f"{analysis.perimeter_m:,.0f} m" if analysis.perimeter_m else "n/a"),
            ("Elevation range", f"{analysis.elevation_min_m} - {analysis.elevation_max_m} m"),
            ("Slope estimate", f"{analysis.slope_percent_estimate}%"),
        ]))
    else:
        story.append(Paragraph("Site analysis not run. Run site analysis from the map or analysis page.", NOTE))

    # Validation / survey grade
    story.append(_hdr("sec_survey_validation", "5b. Survey Grade & Validation"))
    story.extend(_validation_section(validation))

    design_review = design.get("design_review") if scenario else None
    story.append(_hdr("sec_design_review", "5c. Design Engineering Review"))
    story.extend(_design_review_section(design_review))

    # 6. Assumptions
    story.append(_hdr("sec_assumptions", "6. Input Assumptions"))
    story.extend(_bullets((scenario.assumptions_json if getattr(scenario, "assumptions_json", None) is not None else design.get("assumptions", [])) if scenario else []))

    # 7 & 8. Design concept + dimensions
    story.append(_hdr("sec_concept", "7. Proposed Design Concept"))
    if scenario and design.get("layers"):
        story.extend(_bullets([f"{l['name']}: {l['description']}" for l in design.get("layers", [])]))
    else:
        story.append(Paragraph("Data not available. Generate a design scenario first.", NOTE))

    story.append(_hdr("sec_dimensions", "8. Dimensions"))
    geom = design.get("geometry", {}) if scenario else {}
    if geom:
        story.append(_kv_table([(k, str(v)) for k, v in geom.items()]))
    else:
        story.append(Paragraph("Data not available.", NOTE))

    # 8b. Structural Analysis & Code-Compliance Calculation Sheet (Auditable Dossier — authoritative English)
    if engineering_audit:
        story.append(_hdr("sec_structural_dossier", "8b. Structural Analysis & Code-Compliance Calculation Sheet"))
        db_info = engineering_audit.get("designBasis") or {}
        if db_info:
            story.append(_kv_table([
                ("Governing Code Suite", str(db_info.get("codeSuite", "IS 456 / IS 800 / IS 1893"))),
                ("Concrete / Rebar / Steel Grades", f"{db_info.get('concreteGrade', 'M35')} / {db_info.get('rebarGrade', 'Fe500D')} / {db_info.get('steelGrade', 'E350')}"),
                ("Seismic Zone & Basic Wind Speed", f"Zone {db_info.get('seismicZone', 'III')} (Z={db_info.get('seismicZoneFactorZ', 0.16)}) | V_b={db_info.get('basicWindSpeedMs', 44)} m/s ({db_info.get('designWindPressureKpa', 1.16)} kPa)"),
                ("Soil Safe Bearing Capacity (SBC)", f"{db_info.get('soilSbcKpa', 220)} kPa [{db_info.get('soilSbcProvenance', 'ASSUMED')}]"),
                ("Overall Status / Max Utilization", f"{engineering_audit.get('overallStatus', 'PASS')} ({round(float(engineering_audit.get('maxUtilization', 0)) * 100, 1)}%)"),
            ]))
            story.append(Spacer(1, 0.25 * cm))
        solver = engineering_audit.get("solverSummary")
        if solver:
            eq = solver.get("equilibriumProof") or {}
            dr = solver.get("driftSummary") or {}
            story.append(Paragraph("3D 12-DOF Direct Stiffness Solver & Global Equilibrium Proof:", BODY))
            story.append(_kv_table([
                ("Analytical Model", f"{solver.get('nodeCount', 0)} nodes, {solver.get('memberCount', 0)} frame elements ([K]{{u}}={{F}})"),
                ("Global Equilibrium Proof", f"{'VERIFIED' if eq.get('verified') else 'FAILED'} (max residual = {eq.get('maxResidualKn', 0)} kN, Sigma Fz load={eq.get('totalVerticalLoadKn', 0)} kN vs reaction={eq.get('totalVerticalReactionKn', 0)} kN)"),
                ("Max Inter-Story / Pier Drift", f"{dr.get('maxInterStoryDriftRatio', 0)} vs limit {dr.get('allowableDriftRatio', 0.004)} ({dr.get('status', 'PASS')})"),
            ]))
            story.append(Spacer(1, 0.25 * cm))
        checks = engineering_audit.get("checks") or []
        if checks:
            c_rows = [["Check & Code Clause", "Formula & Substitution", "Demand / Cap.", "Util", "Status"]]
            for ck in checks:
                c_rows.append([
                    Paragraph(f"{ck.get('check', '')} ({ck.get('codeClause', '')})", BODY),
                    Paragraph(f"{ck.get('formula', '')} | {ck.get('substitution', '')}", BODY),
                    Paragraph(f"{ck.get('demand', '')} / {ck.get('capacity', '')}", BODY),
                    f"{round(float(ck.get('utilization', 0)) * 100, 1)}%",
                    str(ck.get("status", "")),
                ])
            c_tbl = Table(c_rows, colWidths=[4.2 * cm, 6.2 * cm, 3.2 * cm, 1.3 * cm, 1.6 * cm])
            c_tbl.setStyle(TableStyle([
                ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
                ("FONTSIZE", (0, 0), (-1, -1), 7),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]))
            story.append(c_tbl)
            story.append(Spacer(1, 0.3 * cm))

        # 8c. Detailed Schedules & 3D Quality Certificate (BBS, Steel Fabrication, Zero-Gap Audit)
        story.append(_hdr("sec_schedules_cert", "8c. Fabrication Schedules & 3D Zero-Gap / Clash Certificate"))
        rc_aud = engineering_audit.get("rebarClearanceAudit") or {}
        st_aud = engineering_audit.get("steelConnectionAudit") or {}
        st_fab = engineering_audit.get("steelFabricationSchedule") or {}
        bbs = engineering_audit.get("barBendingSchedule") or {}
        cert_rows = [
            ("Rebar-vs-PT 3D Clashes", f"{rc_aud.get('pt_rebar_clashes', 0)} clashes | Cover violations: {len(rc_aud.get('cover_violations') or [])}"),
            ("Bar Bending Schedule (BBS)", f"{bbs.get('total_steel_kg', 0):,.1f} kg total rebar across {bbs.get('total_bar_count', 0)} bars"),
        ]
        if st_fab:
            fast = st_fab.get("fasteners") or {}
            cert_rows.append(("IS 800 / AISC Steel Tonnage", f"{st_fab.get('totalSteelMassT', 0)} t ({st_fab.get('connectionPlateCount', 0)} plates, {st_fab.get('baseplateCount', 0)} baseplates)"))
            cert_rows.append(("Bolts & Shear Connectors", f"{fast.get('hsfgBoltsGr109', 0)} HSFG Gr.10.9 | {fast.get('anchorBolts', 0)} Anchor Bolts | {fast.get('compositeShearStuds19mm', 0)} Nelson Studs"))
        if st_aud:
            cert_rows.append(("3D Column-to-Baseplate Gap", f"{st_aud.get('maxBaseplateGapMm', 0.0)} mm (Status: {str(st_aud.get('status', 'pass')).upper()})"))
        story.append(_kv_table(cert_rows))
        story.append(Spacer(1, 0.3 * cm))

    # 9. BOQ
    story.append(_hdr("sec_boq", "9. Quantity Estimate / BOQ"))
    line_items = (estimate.line_items_json or []) if estimate else []
    unpriced_boq_count = 0
    if line_items:
        rows = [["Item", "Qty", "Unit", "Rate", "Amount"]]
        for li in line_items:
            raw_rate = li.get("rate")
            raw_amount = li.get("amount")
            is_unpriced = raw_rate is None or raw_amount is None or li.get("pricing_status") == "unknown"
            if is_unpriced:
                unpriced_boq_count += 1
            rate_str = "Unknown" if raw_rate is None else f"{raw_rate:,}"
            amount_str = "Unknown" if raw_amount is None else f"{raw_amount:,.0f}"
            rows.append([li["item_name"], f"{li['quantity']:,}", li["unit"], rate_str, amount_str])
        table = Table(rows, colWidths=[7 * cm, 2.5 * cm, 1.5 * cm, 2.5 * cm, 3 * cm])
        table.setStyle(TableStyle([
            ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
            ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
        ]))
        story.append(table)
        if unpriced_boq_count > 0:
            story.append(Spacer(1, 0.2 * cm))
            story.append(Paragraph(
                f"Partial planning total: {unpriced_boq_count} BOQ item(s) have unknown rates and are excluded from priced subtotals.",
                WARN,
            ))
    else:
        story.append(Paragraph("Data not available. Generate a design scenario first.", NOTE))

    # 10. Cost estimate
    story.append(_hdr("sec_cost", "10. Cost Estimate"))
    cost = calc.get("cost_summary", {})
    if cost:
        is_partial = (
            cost.get("total_status") == "PARTIAL_EXCLUSIONS"
            or (cost.get("unpriced_item_count") or 0) > 0
            or unpriced_boq_count > 0
        )
        cost_rows = [
            ("Low" + (" (Partial)" if is_partial else ""), f"{cost.get('total_low', 0):,.0f} {cost.get('currency', '')}"),
            ("Medium" + (" (Partial)" if is_partial else ""), f"{cost.get('total_medium', 0):,.0f} {cost.get('currency', '')}"),
            ("High" + (" (Partial)" if is_partial else ""), f"{cost.get('total_high', 0):,.0f} {cost.get('currency', '')}"),
            ("Contingency", f"{cost.get('contingency_percent', 0)}%"),
        ]
        if is_partial:
            cost_rows.append(("Total status", "Partial planning total (unpriced items excluded)"))
        story.append(_kv_table(cost_rows))
    else:
        story.append(Paragraph("Data not available. Generate a design scenario first.", NOTE))

    # 11. Construction sequence / timeline
    story.append(_hdr("sec_timeline", "11. Construction Sequence & Timeline"))
    seq = design.get("construction_sequence", []) if scenario else []
    if seq:
        story.extend([Paragraph(f"{i+1}. {step}", BODY) for i, step in enumerate(seq)])
    else:
        story.append(Paragraph("Data not available.", NOTE))

    # 12. Risks
    story.append(_hdr("sec_risks", "12. Risk Checklist & Limitations"))
    story.extend(_bullets(design.get("risks", []) if scenario else []))

    # 13. Required surveys/approvals
    story.append(_hdr("sec_approvals", "13. Required Surveys and Approvals"))
    story.extend(_bullets(design.get("required_permissions", []) if scenario else []))

    # 14. Disclaimer
    story.append(_hdr("sec_disclaimer", "14. Engineering Disclaimer"))
    story.append(Paragraph(DISCLAIMER, WARN))
    story.append(Spacer(1, 0.5 * cm))
    story.append(Paragraph(
        translate_phrase("preliminary_stamp", language),
        l_warn if language != "en" else WARN,
        language=language,
    ))

    footer_font = primary_reportlab_font_for_language(language, bold=False) if language != "en" else "Helvetica"
    footer_stamp = translate_phrase("preliminary_stamp", language)

    def _footer(canvas, doc_):
        canvas.saveState()
        canvas.setFont(footer_font, 6)
        canvas.setFillColor(colors.HexColor("#8a1f1f"))
        canvas.drawString(1.5 * cm, 0.8 * cm, footer_stamp)
        canvas.setFont("Helvetica", 6)
        canvas.drawRightString(A4[0] - 1.5 * cm, 0.8 * cm, f"Page {doc_.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return buf.getvalue()
