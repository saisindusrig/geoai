# Gate 2M — fresh local website preview

24 October 2026, Asia/Calcutta. **Read-only UI preview RUNNING at http://127.0.0.1:3027. Full authenticated backend and normal-runtime cutover remain BLOCKED. Public launch remains BLOCKED. Stop after Gate 2M.**

## Startup method and current scope

New opt-in launcher: `D:\layout project\start-fresh-preview.ps1`. When no preview is running, use `./start-fresh-preview.ps1 -Build` to build its separate output and start it, or omit `-Build` to use the existing preview build. Occupied ports abort; no existing process is replaced. Ctrl+C in that launcher stops only its owned preview children. Current preview process identifiers are recorded in `running-preview.json`.

No project folder was copied. The original `frontend` is built using installed, checksum-verified portable Node 24.22.1 into **`frontend/.next-fresh-preview`**, with a dedicated TypeScript config. `next.config.ts` has an explicit `STRUVOCIVIL_FRESH_PREVIEW=true` branch; its ordinary default branches, ports and data-store configuration remain unchanged. Normal launchers were not edited or invoked. The preview controller refreshed only its own process tree after hardening; it did not target normal processes. Existing development watchers can observe shared-source edits, but no normal runtime/data-store cutover was performed.

The existing UI now recognizes a validated `fresh_preview` state. It has an always-visible read-only banner, disabled Google/Email login controls and a public **empty-only dashboard**. This state never accepts a legacy token/development identity and never initializes Firebase. Normal authentication modes retain their existing gates.

The preview uses a **closed local gateway on 127.0.0.1:8027**, not the full authenticated FastAPI backend. Its only successful read surfaces are health, inactive auth configuration and verified-empty project/folder lists. It implements no login, identity, account linking, numerical engine or private-project operations. Every other route, credential/development header and mutation is denied. This is not a substitute authentication service or a claim that protected workspace editing is qualified.

## Fresh paths and data isolation

The gateway verifies that Gate 2K's profile paths equal exactly:

- `D:\layout project\.fresh-local\gate2k\application.db`
- `D:\layout project\.fresh-local\gate2k\assistant-history.db`
- `D:\layout project\.fresh-local\gate2k\private-files`

It rejects missing/changed databases, modified empty-state fingerprints, original/unexpected profile paths, reparse aliases, unsafe fallback/seed flags or nonempty storage. SQLite opens only the two exact fresh paths in **read-only URI mode**; no SQLAlchemy engine, default database resolution, application `init_db`, seed routine or full backend is imported. New user/project/result creation is not available. Every project-list read revalidates empty stores before returning `[]`.

Python audit controls reject original/unexpected database opens and original backend storage access. The opt-in frontend process guard prevents dotenv/private-data reads, external DNS/connections and writes outside its preview output/evidence/config. Next's generated preview type declaration is redirected into that output, preserving normal `next-env.d.ts` and `tsconfig.json`. The frontend talks only to the dedicated gateway through the same-origin proxy, not normal API port 8001.

**Application-level confirmation:** direct original-project/file requests and attempted legacy/development identities all returned 403; the gateway's explicit original-DB/storage probes were rejected before opening them. Neither preview surface exposes historical data. These are trusted-code, local process/application controls, **not a hostile-code OS sandbox or new filesystem ACL qualification**. The regular Windows user still owns the checkout; production/real backend isolation needs additional qualification.

## Essential checks performed

- Default Turbopack preview build and TypeScript passed using the original source and dedicated output; scoped ESLint passed for the changed frontend paths. No package installation or project copy.
- Focused frontend mode checks passed: valid inactive profile, rejection of unsafe preview flags, no legacy identity, no SDK imports and no ID token. `frontend-mode-check.json`.
- Gateway isolation check denied both original databases and an original-storage probe; stores remained empty. `isolation-check.log`.
- Chrome checks at **1280×900 and 390×900** passed for branding/landing, disabled Google/Email login and the genuine empty dashboard. No page errors, external browser origins or downloads. `preview-checks.json`.
- Nine essential API cases passed: empty lists/inactive config 200; original project/file requests, legacy bearer, development identity and login/project mutations 403. No real credentials were used and no solver/analysis route was executed.
- Final fresh-store verification: **all 62 application tables and the assistant table still contain zero rows**, including users/projects/revisions/results/audits/usage/tasks. Private storage has zero files; both database hashes exactly match before-preview values. `fresh-state-after.json`, `status.json`.
- Normal launchers, backend auth/ADC/security files, normal generated type/config files and new empty database hashes match `protected-before.json`. Backend authentication/engineering methods were not changed. No additional cache cleanup occurred.

One browser repeat failed to launch Chrome under restricted desktop permissions; `browser-sandbox-launch-error.log` is retained. Repeating the same essential checks with normal desktop execution permissions passed. No broad backend/frontend/engineering suite or backup audit was run.

Screenshots: [landing](fresh-home-1280.png), [disabled login](fresh-login-1280.png), [empty dashboard](fresh-dashboard-1280.png), [mobile login](fresh-login-390.png). Desktop login/dashboard were visually inspected. A request to open the preview in the app browser was queued; the URL above is the reliable entry point.

## What remains blocked

The real backend cannot simply be started against these local stores: Firebase remains disabled and ADC blocked; enabling its existing legacy/development branch would violate this preview's requirements. Its development startup can seed data, while its production path requires qualified PostgreSQL/PostGIS/migrations and infrastructure. Those controls were not bypassed. The full 3D/engineering source and routes are preserved and compiled, but authenticated project editing, saved results and analyses remain unavailable in this zero-user preview. No fake project, demo account or historical result was inserted to make them appear functional.

Before any normal-runtime switch: qualify an actual fail-closed backend startup path, migrations/schema/infrastructure, least-privilege no-original-data access, approved Firebase identity/UID-link provisioning and full workspace functionality. Resolve the previously recorded backup qualification before any separately authorized cutover/destructive work; it was not repeated here. Obtain explicit cutover approval. Real accounts, cloud/billing, Firebase activation, inference, solvers and public launch remain unauthorized.

The preview is deliberately left running for review. **Stop after Gate 2M. No automatic cleanup or normal website switch.**
