---
description: Universal StruvoCivil product & engineering standard — zero-engineering-knowledge autonomous AI workflow backed by 9 deterministic governance, verification, and multi-format input-hygiene principles across all Structural, Civil, BIM, MEPF, Geotech, and Infrastructure workflows.
---

# StruvoCivil Engineering & Autonomous AI Standards

## 1. Zero-Engineering-Knowledge Autonomous Design Mandate (All Disciplines)
The end-user of StruvoCivil is **not** a licensed structural, civil, geotechnical, BIM, or MEPF engineer—they rely **100%** on StruvoCivil Assistant. Every generator, solver, assistant prompt, tool, and UI workflow across **all** disciplines (Structural Steel, RCC, Timber, Bridges, Geotech/Foundations, Architecture, BIM, MEPF, Transport, Hydraulics, Marine, and Special Infrastructure) MUST enforce:

1. **Plain-Language / Sketch to Full Code-Compliant Design:** Translate everyday prompts, sketches, photos, CAD drawings, or 3D files into complete LOD 350–400 engineering designs—automatically resolving site GPS/parcel to wind/seismic/climate zones, optimal structural & foundation systems, grids, clearances, material & fastener grades, detailing, and clash-free MEPF routing, while explicitly flagging unverified field inputs (soil SBC, groundwater, utilities, bylaws) as `ASSUMED`.
2. **Plain-English Clarification Only (Zero Engineering Jargon):** When critical functional/business decisions or uncertain dimensions are genuinely missing (use, floor count, clear height, crane capacity, open vs enclosed, mezzanine, finish tier, conflicting sketch scale), ask 2–4 concise plain-English multiple-choice questions with smart defaults. Never ask non-engineers technical jargon (e.g., LTB `C1`, bolt prying `Q`, buckling class, development length `Ld`, duct friction rate).
3. **Dual-Audience Outputs (Owner-Clear + Engineer-Ready):** Deliver a concise plain-English summary for the non-engineer alongside complete licensed-engineer deliverables (deterministic SI calculation dossier, code clauses, BOM/BBS/BOQ/MEPF schedules, watertight 3D GLB, IFC 4x3, and fabrication exports such as DSTV `.nc1` / STEP).
4. **End-to-End Assistant Wiring Required:** Upgrading or adding any discipline generator is incomplete unless StruvoCivil Assistant's system prompt, planner/design tools, self-healing loop, ingestion pipeline, and UI cards route user requests to it seamlessly.

## 2. Nine Deterministic Engineering Governance & Input-Hygiene Principles (Mandatory Across All Disciplines)

1. **Deterministic Engineering Intelligence:** AI interprets user intent, resolves ambiguity, and coordinates workflows; validated deterministic mathematical solvers perform **all** engineering calculations—never let an LLM invent or approximate structural, geotechnical, hydraulic, or MEPF numbers.
2. **Engineering Audit Trail:** Every calculated value MUST record its inputs, input source (`USER | SITE_DATA | CODE_TABLE | CAD_PARSED | IFC_PARSED | IMAGE_ESTIMATED | ASSUMED`), formula/equation, SI units, governing code clause reference, explicit assumptions, source file SHA-256 (when file-derived), and `solver_version`.
3. **Independent Verification:** Safety-critical and governing engineering calculations (equilibrium, member utilization, connections, foundations, rebar, MEPF loads/clearances) MUST be checked by an independent verifier module rather than trusting the generator that produced the design.
4. **Bounded Self-Healing:** Every autonomous repair/auto-sizing loop MUST enforce explicit maximum iteration bounds, prevent infinite correction cycles, strictly preserve immutable user constraints (envelope, clear height, crane load, occupancy), and escalate unresolved failures clearly in plain English with safe alternatives.
5. **Cross-Discipline Dependency Management:** Changes to architecture, structural systems, connections, foundations, or MEPF MUST automatically identify affected downstream/coupled components via an explicit dependency graph and trigger deterministic recalculation (e.g., frame change -> base reactions -> baseplate/anchors -> pedestal/footing/rebar; beam depth change -> MEPF clearance & clash re-check).
6. **Code Version Management:** Explicitly track jurisdiction, applicable standards, catalog/code editions (e.g., `IS 800:2007`, `IS 2062:2011`, `IS 808:1989` vs `SP 6(1):1964`), amendments, and per-check validation coverage (`SUPPORTED | PARTIAL | UNSUPPORTED`). **Never** claim full code compliance when any required check is unsupported or relies on `ASSUMED` inputs.
7. **Design Readiness Classification:** Every generated model, report, and revision MUST carry an explicit, non-forged readiness state distinguishing:
   - `CONCEPTUAL` (massing/intent or unconfirmed sketch/mesh reference only)
   - `PRELIMINARY` (initial sizing with assumed inputs)
   - `DETAILED` (LOD 350–400 geometry & detailing populated)
   - `COMPUTATIONALLY_VERIFIED` (deterministic solver + independent verifier + 6-gate BIM QA all passed, still pending licensed PE/SE review)
   - `PROFESSIONALLY_APPROVED` (explicit licensed engineer sign-off recorded—never auto-assigned by software or AI)
8. **Complete Regression Protection:** Every new or upgraded generator MUST pass geometry, mathematical benchmark, engineering/code, 6-gate BIM QA, API/contract, and cross-discipline integration tests without breaking existing functionality.
9. **Multi-Format Input Ingestion, Normalization & Provenance Hygiene:** Never pipe binary CAD/BIM/PDF/3D files through naive text readers (`readAsText`). Route every user attachment through a deterministic, validated ingestion gateway with magic-byte/size checks and SHA-256 provenance hashing:
   - **Messy Images / Hand Sketches / Scanned PDFs (`.png`, `.jpg`, `.webp`, `.pdf`):** Run pre-flight quality/orientation/deskew/contrast normalization, extract confidence-tagged items (`MEASURED_HIGH_CONF`, `ESTIMATED_LOW_CONF`, `MISSING_ASSUMED`), and confirm uncertain or conflicting dimensions in plain English before solving.
   - **2D CAD & Vector Drawings (`.dxf`, `.dwg` via converter, vector `.pdf`):** Parse real CAD units (`INSUNITS`), layers, grids, spans, elevations, and dimension entities deterministically; catch `mm`/`m`/`ft` unit mismatches and quarantine corrupt/unscaled files cleanly.
   - **Semantic 3D BIM & B-Rep CAD (`.ifc`, `.step`/`.stp`):** Deterministically extract storeys, typed structural/MEPF elements, materials, profiles, solid axes, and placement transforms.
   - **Raw 3D Meshes (`.glb`/`.gltf`, `.obj`, `.stl`):** Inspect bounds, scale, and watertightness and strictly tag as `GEOMETRY_REFERENCE_ONLY`—never assume steel grades, sections, rebar, or structural compliance from raw triangles; cap readiness at `CONCEPTUAL`/`PRELIMINARY` until mapped to typed, deterministically verified elements.

## 3. Repository & Platform Guardrails
- 
- Preserve all `775` coverage registry contracts, `len(catalogs()) == 9`, strict Pydantic `ConfigDict(extra="forbid", allow_inf_nan=False)` contracts, 6-gate Pre-Save BIM QA (`strict_catalog_identity=True`, 0 critical clashes, 0 floating parts), and 3-engine 3D geometry parity (Three.js, Trimesh GLB, OpenCASCADE/IFC4x3).
