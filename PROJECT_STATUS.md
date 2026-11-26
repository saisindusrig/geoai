# StruvoCivil Project Status

## Technology stack

Next.js, React, TypeScript, Tailwind CSS, Three.js/Cesium, FastAPI, Python 3.12, PostgreSQL/PostGIS, and Redis/Arq.

## Repository layout

- `frontend/` contains the Next.js application and its UI components, pages, and tests.
- `backend/` contains the FastAPI application, domain and service code, and backend tests.
- `backend/alembic/versions/` contains database migrations.
- `docs/release-phase-c/` contains Release Phase-C plans, qualification records, and offline bundle evidence.
- `scripts/` contains local qualification, verification, and development utilities.

## Qualification and release status

Completed milestones include the Ubuntu 24.04 offline bundle, the APT `_apt` sandbox fix, PostgreSQL migration `013` for durable recovery, and `ADVANCED_STRUCTURAL_BAY_POC_PASS`.

Pending work includes Trial 04B night regressions, engineering and BOQ fixtures, and the MVP homepage.
