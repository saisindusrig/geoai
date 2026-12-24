<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="frontend/public/brand/primary-logo-dark.svg" />
  <source media="(prefers-color-scheme: light)" srcset="frontend/public/brand/primary-logo.svg" />
  <img alt="StruvoCivil" src="frontend/public/brand/primary-logo.svg" height="96" />
</picture>

<p><strong>3D Civil &amp; Structural Planning Workspace on Real Terrain</strong></p>

<p>
  <a href="https://github.com/saisindusrig/geoai/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/saisindusrig/geoai/actions/workflows/ci.yml/badge.svg" /></a>
  <a href="https://github.com/saisindusrig/geoai/actions/workflows/cad-worker-linux.yml"><img alt="CAD Worker" src="https://github.com/saisindusrig/geoai/actions/workflows/cad-worker-linux.yml/badge.svg" /></a>
  <img alt="Next.js 16" src="https://img.shields.io/badge/Next.js-16-0f172a?style=flat-square&logo=next.js&logoColor=white" />
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-Python_3.11+-0f766e?style=flat-square&logo=fastapi&logoColor=white" />
  <img alt="CesiumJS" src="https://img.shields.io/badge/3D-CesiumJS-0f766e?style=flat-square&logo=cesium&logoColor=white" />
  <img alt="IFC4 BIM" src="https://img.shields.io/badge/BIM-IFC4-115e59?style=flat-square" />
</p>

<p>
  <a href="#visual-tour">Visual Tour</a> ·
  <a href="#capabilities">Capabilities</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#quick-start">Quick Start</a> ·
  <a href="#public-website-routes">Public Routes</a> ·
  <a href="#validation">Validation</a> ·
  <a href="#documentation">Docs</a>
</p>

</div>

<br />

<div align="center">
  <img src="frontend/public/media/cards/bridge-map-3d.jpg" alt="StruvoCivil cable-stayed bridge on contoured river valley terrain" width="100%" />
</div>

<br />

**StruvoCivil** is a browser-based workspace for planning buildings, bridges, roads, pipelines, and dams on real topographic terrain. It connects four disciplines (Architecture, Structural, MEPF, and Civil & Infra) with **CesiumJS 3D terrain**, **MapLibre vector tiles**, **5-layer editable assemblies**, **Section & X-Ray inspection**, **IFC4 BIM import/export**, and **deterministic BOQ and cost calculators**.

> [!IMPORTANT]
> StruvoCivil produces preliminary planning and coordination outputs. All engineering outputs require real site surveys, geotechnical investigation, and licensed professional verification before construction.

---

## Visual Tour

### Infrastructure & Building Concepts on Real Contours

| Bridges | Buildings | Roads |
| :---: | :---: | :---: |
| <img src="frontend/public/media/cards/bridge-map-3d.jpg" alt="3D cable-stayed bridge on contoured terrain" width="100%" /> | <img src="frontend/public/media/cards/building-map-3d.jpg" alt="3D multi-storey building on contoured urban plot" width="100%" /> | <img src="frontend/public/media/cards/road-map-3d.jpg" alt="3D highway corridor and interchange on graded terrain" width="100%" /> |
| *Cable-stayed & box-girder crossings fitted to valley contours* | *Shear-wall cores, moment frames, podiums & rooftop plant* | *Multi-lane corridors, curved ramps, culverts & cut/fill* |

### Inside the Workspace

| 3D Terrain Workspace | Section & X-Ray Inspection | Preliminary BOQ & Quantities |
| :---: | :---: | :---: |
| <img src="frontend/public/media/workspace-3d.png" alt="StruvoCivil 3D geospatial workspace" width="100%" /> | <img src="frontend/public/media/xray-cutaway.png" alt="StruvoCivil Section and X-Ray inspection panel" width="100%" /> | <img src="frontend/public/media/boq-estimate.png" alt="StruvoCivil Material Estimation and BOQ screen" width="100%" /> |
| *Georeferenced CesiumJS scene with live shadows, IBL & camera gizmo* | *Non-destructive Z/X slicing and concrete transparency* | *Phase-grouped concrete, steel, rebar & earthwork schedules* |

---

## Capabilities

### Four Connected Disciplines
- **Architecture:** Layouts, spaces, envelopes, and coordinated 2D/3D plans.
- **Structural:** Moment frames, shear-wall cores, foundations, rebar cages, and connections.
- **MEPF:** Air, water, power, and clash-checked routing corridors coordinated with structure.
- **Civil & Infra:** Bridges, roads, arch-viaducts, transmission pipelines, and arch-gravity dams.

### Real-World Terrain & 3D Workspace
- Switch between georeferenced **Site & Earth View** and **Isolated 3D Model View** with ENU ground grids, directional lighting, and 360° orbit.
- **Terrain Relief & Vector Layers:** Cesium World Terrain normals, live solar clock, high-DPI MapLibre/Protomaps vector overlays, and Turf.js + Shapely/PostGIS spatial checks (river buffers, steep-grade cuts, corridor crossings, and setbacks).
- **Non-Destructive Inspection:** 5-layer structural breakdown (foundations, rebar & PT ducts, primary core, outer envelope, decks & slabs) with Section cutaway and X-Ray transparency that leave saved geometry and BOQ totals untouched.
- **Quality Controls:** Configurable graphics presets (`Performance`, `Balanced`, `Auto`, `High`), SSAO, shadows, IBL, and GPU instancing for repeated piles, railings, bearings, and poles.

### Multi-Format Inputs & Coordinated Exports
- **Inputs:** Hand sketches/photos/scanned PDFs (with confidence tagging), 2D CAD (`DXF`, converted `DWG`, vector `PDF`), semantic 3D BIM/CAD (`IFC`, `STEP`/`STP`), and raw 3D meshes (`GLB`/`GLTF`, `OBJ`, `STL` strictly tagged `GEOMETRY_REFERENCE_ONLY`).
- **Exports:** `GLB`, `PDF` summary report, `CSV` BOQ schedule, `GeoJSON` alignments, `STEP` solid geometry, and georeferenced **IFC4** (`GET /api/projects/{id}/exports/model.ifc`), plus external `.ifc` overlay import (`POST /api/projects/{id}/import-ifc`).

### Readiness & Governance
Every project tracks explicit readiness states so assumptions stay visible:

| Stage | Status | Meaning |
| --- | --- | --- |
| Early Idea | `CONCEPTUAL` | Rough massing or sketch reference; not for procurement or construction |
| First Estimate | `PRELIMINARY` | Initial sizing with one or more assumed site inputs |
| Detailed Model | `DETAILED` | Member sizes, wall thicknesses, foundations, and layouts populated |
| Checked by Software | `COMPUTATIONALLY_VERIFIED` | Deterministic solver, independent verifier, and quality checks passed |
| Engineer Approved | `PROFESSIONALLY_APPROVED` | Explicit sign-off recorded by a licensed engineer (never auto-set by AI) |

---

## Architecture

```mermaid
flowchart LR
    UI["Next.js 16 Frontend<br/>CesiumJS · R3F / Three.js · MapLibre · Zustand"] -->|REST / JSON| API["FastAPI Backend<br/>Projects · Design · BIM/IFC4 · BOQ · Exports"]
    API --> DB["PostGIS (Full GIS) / SQLite (Local)"]
    API --> JOBS["Redis + Arq / Local In-Process"]
    API --> STORE["S3 / MinIO / Local Disk"]
    API --> AI["Gemini / OpenAI / Anthropic / Ollama"]
```

| Layer | Stack |
| --- | --- |
| **Frontend** | Next.js 16, React 19, TypeScript, Tailwind CSS 4, Zustand, Zod |
| **3D & Geospatial** | CesiumJS, Three.js, React Three Fiber, Drei, MapLibre GL, Deck.gl, PMTiles, Turf.js |
| **Backend** | FastAPI, Python 3.11+, SQLAlchemy, Alembic, Pydantic v2, Shapely, `pyproj`, `trimesh` |
| **CAD / BIM** | `cadquery-ocp`, `build123d`, `ifcopenshell`, `ezdxf`, `sectionproperties`, `concreteproperties` |
| **Database & Jobs** | PostgreSQL + PostGIS (production) or SQLite (local), Redis + Arq, S3 / MinIO |
| **Testing** | Vitest, Playwright, `pytest` |

---

## Public Website Routes

All pre-login pages share a full-width light layout on desktop with automatic mobile views (`<= 760px` / `360px`) and require no account:

| Route | Purpose |
| --- | --- |
| `/` | Interactive 3D landing page (Bridge, Road, Pipeline, Dam, Building), layer walkthrough, features, FAQ |
| `/walkthrough` | Product reel, four-step workspace tour, and 3D gallery links |
| `/about` | Overview of the four disciplines, workflow, and open outputs |
| `/help-center` | Searchable visitor guides, quick topics, FAQs, and shareable article URLs |
| `/formats` | Export deliverables, input file handling, and code-coverage labels |
| `/changelog` | Current capabilities grouped by area |
| `/security` | Authentication, file-upload validation, browser storage, and readiness safeguards |
| `/privacy` | Public vs workspace data handling and third-party service overview |
| `/terms` | Terms of use and licensed engineering verification requirements |
| `/contact` | Deployment-managed support guidance (reads optional `NEXT_PUBLIC_CONTACT_EMAIL`) |

---

## Quick Start

### Prerequisites
- **Node.js 20+**
- **Python 3.11+**
- **Docker Desktop** *(optional: local dev runs out of the box with SQLite, in-process jobs, and local storage)*

### Setup

```bash
git clone https://github.com/saisindusrig/geoai.git
cd geoai
cp .env.example .env

# Optional: start PostGIS, Redis, and MinIO
docker compose up -d
```

**Terminal 1: Backend API (`http://127.0.0.1:8001`)**
```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate  |  macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --port 8001
```

**Terminal 2: Frontend App (`http://localhost:3001`)**
```bash
cd frontend
npm install
npm run dev
```

Open **`http://localhost:3001`** for the web app and **`http://127.0.0.1:8001/docs`** for the OpenAPI docs. Full environment options live in [LOCAL_SETUP.md](./LOCAL_SETUP.md).

---

## Validation

```bash
# Frontend
cd frontend
npm run lint
npx tsc --noEmit -p tsconfig.json
npm test

# Public website Playwright regression (against a running preview server)
PLAYWRIGHT_SKIP_WEBSERVER=true PLAYWRIGHT_BASE_URL=http://127.0.0.1:3500 npx playwright test e2e/public-pages.spec.ts

# Backend (local SQLite)
cd backend
python -c "from app.db.init_db import init_db; init_db()"
pytest -q tests
pytest -q civicspan_tests
```

> [!NOTE]
> Run `tests/` and `civicspan_tests/` separately because both directories define a `test_civicspan.py` module.

### Windows Git Helper (`github-update.bat`)
The repository includes a pre-commit security scanner in `scripts/git-security-check.ps1` invoked by `github-update.bat` before staging/pushing (blocks `.env`, private keys, credentials JSON, local SQLite `.db`/`.db-wal`/`.db-shm`, logs, and API key patterns):

```powershell
.\github-update.bat --preview         # Inspect local changes (read-only)
.\github-update.bat --security-check  # Scan working tree for secrets & DB files (read-only)
```

---

## Repository Structure

```text
geoai/
├── frontend/             # Next.js 16 app, CesiumJS/R3F workspace, public pages, Vitest & Playwright
├── backend/              # FastAPI API, deterministic solvers, IFC4/STEP/DXF/GLB/PDF exporters, pytest
├── desktop/              # Desktop companion files
├── scripts/              # Repo utility scripts (including pre-commit security scan)
├── docs/                 # Architecture specs, contracts, deployment guides, audit records
├── .github/workflows/    # CI, Linux CAD worker, and staging smoke workflows
├── docker-compose.yml    # Optional PostGIS, Redis, and MinIO stack
└── .env.example          # Environment template
```

## Documentation

| Document | Description |
| --- | --- |
| [LOCAL_SETUP.md](./LOCAL_SETUP.md) | Environment setup, local services, and configuration |
| [DEPLOYMENT.md](./DEPLOYMENT.md) | Production deployment guidance |
| [STAGING_CHECKLIST.md](./STAGING_CHECKLIST.md) | Staging readiness checks |
| [MANUAL_QA.md](./MANUAL_QA.md) | Manual QA checklist |
| [ENGINEERING_WORKSPACE.md](./ENGINEERING_WORKSPACE.md) | Engineering workspace architecture |
| [ASSET_CATALOGUE.md](./ASSET_CATALOGUE.md) | Structural & infrastructure asset catalogue |
| [BIM Foundation](./docs/BIM_FOUNDATION_V1.md) | BIM/IFC4 foundation contract |
| [CAD Integration](./docs/CAD_INTEGRATION_FOUNDATION_3B1.md) | CAD integration architecture |
| [SECURITY.md](./SECURITY.md) | Security practices and reporting |

---

## Contributing

Focused bug fixes, test coverage, accessibility improvements, geospatial interoperability, and documentation updates are welcome. Branch from `main`, keep pull requests scoped, and attach test output.

## License

This repository is currently private/internal. Add an explicit open-source license file before public redistribution or external licensing.
