"use client";

import Link from "next/link";
import { Box, FileSpreadsheet, FileText, Image as ImageIcon, Layers, ShieldCheck } from "lucide-react";
import PublicSiteFooter from "@/components/landing/PublicSiteFooter";
import PublicHeroContours from "@/components/public/PublicHeroContours";
import PublicSiteHeader from "@/components/public/PublicSiteHeader";

const EXPORT_ROWS = [
  {
    format: "GLB",
    category: "3D scene mesh",
    use: "Share lightweight interactive 3D concept geometry across browsers, viewers, and presentations.",
  },
  {
    format: "PDF",
    category: "Engineering summary",
    use: "Distribute readable planning reports, key assumptions, and preliminary review packages.",
  },
  {
    format: "CSV",
    category: "Quantity schedule",
    use: "Open preliminary BOQ quantities and cost lines directly in spreadsheet and estimating tools.",
  },
  {
    format: "GeoJSON",
    category: "Site alignment",
    use: "Move parcel outlines, corridor centerlines, and site geometry into GIS mapping tools.",
  },
  {
    format: "STEP",
    category: "CAD B-Rep solid",
    use: "Coordinate solid mechanical and structural geometry in downstream CAD workflows.",
  },
  {
    format: "IFC4",
    category: "Open BIM model",
    use: "Hand off coordinated multi-discipline BIM elements into downstream review and authoring tools.",
  },
] as const;

const INPUT_GROUPS = [
  {
    icon: ImageIcon,
    kicker: "Images & scanned PDFs",
    title: "Sketches, photos & scans",
    formats: "PNG · JPG · WEBP · Scanned PDF",
    points: [
      "Pre-flight orientation, deskew, and contrast normalization.",
      "Extracted items carry confidence tags so uncertain dimensions are confirmed in plain English.",
    ],
  },
  {
    icon: FileText,
    kicker: "2D vector drawings",
    title: "CAD & vector plans",
    formats: "DXF · DWG (via converter) · Vector PDF",
    points: [
      "Parses drawing units, layers, grids, spans, elevations, and dimension entities.",
      "Flags mm / m / ft unit mismatches and isolates unscaled or corrupt files cleanly.",
    ],
  },
  {
    icon: Layers,
    kicker: "Semantic 3D models",
    title: "BIM & B-Rep CAD",
    formats: "IFC · STEP / STP",
    points: [
      "Extracts storeys, typed structural or MEPF elements, materials, profiles, and placement transforms.",
      "Preserves structured model hierarchy rather than flattening to unlabelled triangles.",
    ],
  },
  {
    icon: Box,
    kicker: "Geometry reference only",
    title: "Raw 3D meshes",
    formats: "GLB / GLTF · OBJ · STL",
    points: [
      "Strictly tagged as GEOMETRY_REFERENCE_ONLY after bounds, scale, and watertightness inspection.",
      "Never infers steel grades, rebar, or code compliance from raw triangles; capped at early readiness.",
    ],
  },
] as const;

export default function FormatsPageView() {
  return (
    <div className="sc-pub-page sc-formats-page">
      <PublicSiteHeader active={null} sectionLabel="Formats & Standards" />

      <section className="sc-doc-hero" aria-labelledby="formats-heading">
        <PublicHeroContours viewBox="0 0 1440 340" opacity={0.5} />

        <div className="sc-doc-hero-inner">
          <div>
            <span className="sc-pub-badge sc-doc-badge">
              Interoperability
            </span>
            <h1 id="formats-heading">Formats &amp; standards</h1>
            <p className="sc-doc-lead">
              Reference for StruvoCivil export formats, input file checks, and standard-coverage
              labels.
            </p>
            <div className="sc-doc-hero-actions">
              <Link href="/walkthrough" className="sc-btn-primary">
                Watch product walkthrough
              </Link>
              <Link href="/help-center" className="sc-btn-secondary">
                Explore Help Center
              </Link>
            </div>
          </div>

          <div className="sc-doc-meta-card" aria-label="Supported exports summary">
            <div className="sc-doc-meta-row">
              <span>Exports</span>
              <strong>GLB · PDF · CSV · GeoJSON · STEP · IFC4</strong>
            </div>
            <div className="sc-doc-meta-row">
              <span>Inputs</span>
              <strong>Sketches, PDF, DXF/DWG, IFC/STEP, meshes</strong>
            </div>
            <div className="sc-doc-meta-row">
              <span>Compliance</span>
              <strong>Explicit coverage tags per check</strong>
            </div>
          </div>
        </div>
      </section>

      <main className="sc-doc-main">
        <section className="sc-doc-section" aria-labelledby="formats-exports-heading">
          <div className="sc-doc-section-head">
            <h2 id="formats-exports-heading">Export deliverables</h2>
            <span className="sc-doc-pill">
              <FileSpreadsheet size={13} strokeWidth={1.85} aria-hidden="true" />
              Coordinated outputs
            </span>
          </div>
          <p>
            Exported schedules and models stay aligned with the active saved revision. Always review
            assumptions and obtain licensed professional verification before construction.
          </p>

          <p className="sc-doc-table-hint">Swipe horizontally to view all columns</p>
          <div className="sc-doc-table-wrap">
            <table className="sc-doc-table">
              <thead>
                <tr>
                  <th>Format</th>
                  <th>Deliverable type</th>
                  <th>Downstream use</th>
                </tr>
              </thead>
              <tbody>
                {EXPORT_ROWS.map((row) => (
                  <tr key={row.format}>
                    <td>{row.format}</td>
                    <td>{row.category}</td>
                    <td>{row.use}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <section className="sc-doc-section" aria-labelledby="formats-inputs-heading">
          <h2 id="formats-inputs-heading">Input ingestion &amp; file handling</h2>
          <p>
            Every attachment is routed through a dedicated format checker with size checks, unit
            validation, and provenance tracking rather than being treated as plain text.
          </p>

          <div className="sc-doc-grid-2">
            {INPUT_GROUPS.map((group) => {
              const Icon = group.icon;
              return (
                <article key={group.title} className="sc-doc-card">
                  <span className="sc-doc-card-icon" aria-hidden="true">
                    <Icon size={18} strokeWidth={1.85} />
                  </span>
                  <span className="sc-doc-card-kicker">{group.kicker}</span>
                  <h3>{group.title}</h3>
                  <p style={{ fontFamily: "var(--font-mono)", fontSize: 12.5, color: "var(--sc-accent)" }}>
                    {group.formats}
                  </p>
                  <ul className="sc-doc-card-list">
                    {group.points.map((point) => (
                      <li key={point}>{point}</li>
                    ))}
                  </ul>
                </article>
              );
            })}
          </div>
        </section>

        <section className="sc-doc-section" aria-labelledby="formats-coverage-heading">
          <h2 id="formats-coverage-heading">Standards &amp; code-coverage labels</h2>
          <p>
            StruvoCivil tracks jurisdiction, code edition, and per-check validation status
            explicitly. A model is never labeled fully code-compliant when any check is unsupported
            or depends on assumed field inputs.
          </p>

          <div className="sc-doc-grid-3">
            <article className="sc-doc-card">
              <span className="sc-doc-status" data-tone="supported">
                Supported
              </span>
              <h3>Deterministic check implemented</h3>
              <p>
                Calculated by a validated solver with recorded inputs, units, and clause references.
                Still pending licensed engineer review.
              </p>
            </article>

            <article className="sc-doc-card">
              <span className="sc-doc-status" data-tone="partial">
                Partial
              </span>
              <h3>Limited or assumed inputs</h3>
              <p>
                Preliminary screening is available, but unverified site values or partial rule
                coverage require manual confirmation.
              </p>
            </article>

            <article className="sc-doc-card">
              <span className="sc-doc-status" data-tone="unsupported">
                Unsupported
              </span>
              <h3>Requires external engineering check</h3>
              <p>
                Outside automated check scope. Must be evaluated by a licensed engineer in
                dedicated analysis tools.
              </p>
            </article>
          </div>

          <aside className="sc-doc-note">
            <span className="sc-doc-note-title">
              <ShieldCheck size={14} strokeWidth={1.85} aria-hidden="true" />
              Safety &amp; provenance
            </span>
            <p>
              See how uploaded files and readiness statuses are protected on our{" "}
              <Link href="/security" className="sc-doc-inline-link">
                Security &amp; Trust page
              </Link>{" "}
              and inside the{" "}
              <Link
                href="/help-center?article=readiness-statuses"
                className="sc-doc-inline-link"
              >
                public Help Center
              </Link>
              .
            </p>
          </aside>
        </section>
      </main>

      <PublicSiteFooter />
    </div>
  );
}
