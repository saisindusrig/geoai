<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="frontend/public/brand/main-dark.svg" />
  <source media="(prefers-color-scheme: light)" srcset="frontend/public/brand/main-light.svg" />
  <img alt="StruvoCivil" src="frontend/public/brand/main-light.svg" height="56" />
</picture>

<h3>Model. Analyze. Design.</h3>
<p><strong>Geospatial 3D Civil &amp; Structural Planning Workspace on Real Terrain</strong></p>

[![CI](https://github.com/saisindusrig/geoai/actions/workflows/ci.yml/badge.svg)](https://github.com/saisindusrig/geoai/actions/workflows/ci.yml)
[![CAD Worker](https://github.com/saisindusrig/geoai/actions/workflows/cad-worker-linux.yml/badge.svg)](https://github.com/saisindusrig/geoai/actions/workflows/cad-worker-linux.yml)
[![Next.js](https://img.shields.io/badge/Next.js-16-000000?style=flat-square&logo=next.js)](https://nextjs.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-Python_3.11+-009688?style=flat-square&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![CesiumJS](https://img.shields.io/badge/3D-CesiumJS-6CADDF?style=flat-square&logo=cesium&logoColor=white)](https://cesium.com/platform/cesiumjs/)
[![IFC4](https://img.shields.io/badge/BIM-IFC4_Bridge-0f766e?style=flat-square)](#-open-source-bim--ifc4-bridge)

</div>

---

**StruvoCivil** is a browser-based engineering workspace for planning bridges, buildings, roads, culverts, pipelines, and hydraulic structures directly on real-world terrain. It unifies **CesiumJS 3D terrain**, **crisp vector tiles & spatial clash detection**, **5-tier editable structural assemblies**, **Open-Source IFC4 BIM import/export**, **approval-gated AI assistance**, and **deterministic BOQ, cost, and schedule calculators** into one reviewable workflow.

<div align="center">
  <img src="frontend/public/images/hero-planning-still.png" alt="StruvoCivil 3D terrain planning workspace" width="100%" />
</div>

> [!IMPORTANT]
> StruvoCivil produces **preliminary planning outputs** — not final structural drawings, legal construction approvals, or a substitute for licensed civil/structural/geotechnical engineers, surveyors, and authority sign-off.

---

## Visual Overview

| 3D Geospatial & Structural Workspace | Subsurface X-Ray & Section Cutaway |
| :---: | :---: |
| <img src="frontend/public/media/workspace-3d.png" alt="3D Geospatial Workspace" width="440" /> | <img src="frontend/public/media/xray-cutaway.png" alt="X-Ray and Section Cutaway" width="440" /> |
| *Real-terrain CesiumJS workspace with sun shadows, SSAO, IBL & GPU-instanced assemblies* | *Interactive Z/X section slicing, concrete X-ray, and subsurface foundation inspection* |

| Deterministic BOQ & Cost Estimate | Terrain Contours & Civil Massing |
| :---: | :---: |
| <img src="frontend/public/media/boq-estimate.png" alt="BOQ and Cost Estimate" width="440" /> | <img src="frontend/public/media/cards/bridge-map-3d.jpg" alt="Bridge on Topographic Terrain" width="440" /> |
| *Material quantities, IS-aligned schedules, and transparent cost ranges* | *Site-grounded bridge, building, and corridor assemblies over elevation contours* |

---

## Core Capabilities

### 1. Geospatial Workspace & Real-World Terrain
- **CesiumJS 3D Globe & Isolated Model Studio:** Seamlessly switch between georeferenced **Site & Earth View** and **Isolated 3D Model View** (with studio directional lighting, ENU ground reference grid, `TOP`/`BTM`/`N`/`S`/`E`/`W` camera gizmo, and unrestricted 360° orbit).
- **Real-World Terrain Relief & Sun Study:** Cesium World Terrain vertex normals & water mask, live solar azimuth/elevation clock, and zero-API-key **AWS Terrain Normals** directional hillshade synced to Sun mode.
- **Crisp Vector Tiles & Spatial Clash Engine:** High-DPI (`2x`) MapLibre/Protomaps vector overlays (roads, railways, buildings, boundaries) plus Turf.js + Shapely/PostGIS terrain-draped hazard & watershed zones (30m/50m river buffers, steep-grade cut slopes, corridor crossings, and setback conflicts).
- **Visual Realism & Performance:** Dynamic `Graphics Quality` presets (`Performance`, `Balanced`, `Auto`, `High`), Screen-Space Ambient Occlusion (SSAO), soft sun shadows, Image-Based Lighting (IBL), and `ModelInstanceCollection` GPU instancing for repeated piles, railings, bearings, and poles.

### 2. Open-Source BIM / IFC4 Bridge
- **5-Tier IFC4 Exporter (`GET /api/projects/{id}/exports/model.ifc`):** Exports any saved `ModelRevision` into valid ISO-10303-21 STEP `.ifc` (via `ifcopenshell` or pure-Python IFC4 writer fallback), georeferenced to project WGS84 coordinates (`IfcSite` `RefLatitude` / `RefLongitude` / `RefElevation`) across all 5 structural tiers with `StruvoCivil_TierProperties`.
- **External `.ifc` Architectural / MEP Overlay (`POST /api/projects/{id}/import-ifc`):** Import external `.ifc` files onto real GPS coordinates (`anchorLat`, `anchorLng`, `anchorAltM`, `headingDeg`) with click-to-inspect IFC metadata.

### 3. Approval-Gated AI & Deterministic Engineering
- **Workspace Assistant:** Site-aware assistant with context preflight, clarification, and approval-gated proposals — AI proposes bounded concepts while deterministic backend calculators remain the source of quantities, costs, and schedules.
- **Editable 3D Assemblies & Revisions:** Direct component selection, translate/rotate/scale transforms, undo/redo history, and revision-confirmed exports.
- **Reports & Export Center:** Revision-bound PDF reports, Excel BOQ (`.csv`), AutoCAD 3D DXF (`.dxf`), 2D longitudinal profile (`.svg`), 3D `.glb`, IFC4 `.ifc`, `.json`, and `.geojson`.

---

## Architecture

```mermaid
flowchart LR
    UI["Next.js 16 Workspace<br/>CesiumJS · MapLibre · Three.js · Zustand"] -->|REST / JSON| API["FastAPI Backend<br/>Projects · Design · BIM/IFC4 · BOQ · Exports"]
    API --> DB["PostGIS (Full) / SQLite (Local)"]
    API --> JOBS["Redis + Arq / Local In-Process"]
    API --> STORE["S3 / MinIO / Local Filesystem"]
    API --> AI["Nebius / OpenAI / Anthropic / Ollama"]
```

| Layer | Technology |
| --- | --- |
| **Frontend** | Next.js 16, React, TypeScript, Tailwind CSS, Zustand |
| **3D & GIS** | CesiumJS, MapLibre GL, PMTiles, Turf.js, Three.js |
| **Backend** | FastAPI, Python 3.11+, SQLAlchemy, Alembic, Pydantic, Shapely, `trimesh`, `ifcopenshell` |
| **Database** | PostGIS (production/full GIS) · SQLite (zero-setup local dev) |
| **Jobs & Storage** | Redis + Arq · S3 / MinIO (with local in-process & disk fallbacks) |

---

## Quick Start

### Prerequisites
- **Node.js 20+**
- **Python 3.11+**
- **Docker Desktop** *(optional — local development runs out-of-the-box with SQLite, in-process jobs, and local storage)*

### Run Locally

```bash
git clone https://github.com/saisindusrig/geoai.git
cd geoai
cp .env.example .env

# Optional: start PostGIS, Redis, and MinIO
docker compose up -d
```

**Terminal 1 — Backend API (`http://127.0.0.1:8001`):**
```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate  |  macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --port 8001
```

**Terminal 2 — Frontend Web App (`http://localhost:3001`):**
```bash
cd frontend
npm install
npm run dev
```

Open **`http://localhost:3001`** for the web app and **`http://127.0.0.1:8001/docs`** for the interactive OpenAPI docs. See [LOCAL_SETUP.md](./LOCAL_SETUP.md) for environment variables and detailed configuration.

---

## Validation & Tests

```bash
# Frontend
cd frontend
npm run lint
npx tsc --noEmit -p tsconfig.json
npm test

# Backend (local SQLite)
cd backend
python -c "from app.db.init_db import init_db; init_db()"
pytest -q tests
pytest -q civicspan_tests
```

> [!NOTE]
> `tests/` and `civicspan_tests/` are invoked separately because both directories contain a `test_civicspan.py` module.

---

## Accuracy Tiers

| Tier | Intended Use |
| --- | --- |
| `visual` | Concept & client visualization |
| `gis_grade` | Preliminary GIS & corridor planning |
| `survey_grade` | Survey-adjusted site geometry |
| `engineering_ready` | Highest input confidence *(outputs remain preliminary)* |

Full survey & PostGIS spatial workflows require PostgreSQL + PostGIS; SQLite environments automatically surface **Limited GIS mode** in Readiness & Settings.

---

## Repository Guide

```text
geoai/
├── frontend/             # Next.js 16 app, CesiumJS 3D workspace, MapLibre vector/hazard layers, Vitest
├── backend/              # FastAPI services, structural/BOQ calculators, IFC4/DXF/GLB/PDF exporters, pytest
├── docs/                 # Architecture decisions, contracts, acceptance evidence, deployment docs
├── .github/              # CI and Linux CAD worker verification workflows
├── docker-compose.yml    # Optional PostGIS, Redis, and MinIO stack
└── .env.example          # Environment configuration template
```

### Key Documentation
- [Local Setup](./LOCAL_SETUP.md)
- [Deployment Guide](./DEPLOYMENT.md)
- [Manual QA Checklist](./MANUAL_QA.md)
- [Staging Checklist](./STAGING_CHECKLIST.md)
- [BIM Foundation](./docs/BIM_FOUNDATION_V1.md)
- [CAD Integration Foundation](./docs/CAD_INTEGRATION_FOUNDATION_3B1.md)

---

## Contributing

Contributions are welcome for focused bug fixes, test coverage, accessibility improvements, geospatial interoperability, and documentation. Please branch from main, keep PRs scoped, and include verification output.

## License

This repository is currently marked for private/internal use. Add an explicit open-source license before redistributing or accepting external code contributions.
