# Gate 2X-E3 — Final bounded homepage dependency review

25 October 2026. **Authorized source review completed. The procedural scene's previously identified first-party dependencies have been reviewed; the complete homepage/root/type graph is NOT closed.** One newly named module remains unread. Offline artifacts, isolation, transfer, production build and desktop browser acceptance remain separate, unqualified requirements.

## Scope and source findings

Read E2-RESULTS.md first. Resolved only the three authorized tokens through `.ts`, `.tsx`, `.d.ts`, `.js`, `.jsx`, `/index.ts`, `/index.tsx`, `/index.js`, `/index.jsx` candidates. Each had exactly one match. Checked named ancestors/leaves for reparse/provider links; none was reported. No directory enumeration or automatic dependency traversal. These checks do not establish hardlink identity or race-resistant filesystem admission.

Read the three resolved texts and the two exact approved metadata entrypoints. No asset, historical/generated JSON, package, environment or newly discovered target was opened or statted. Bounded private-key-header/Google-key/GitHub-token patterns found no matches in these five texts; not comprehensive secret certification. No source functions were executed or numerical calculations performed.

| Exact file, relative to D:\layout project | Source-only result |
|---|---|
| frontend/lib/geo.ts | Imports only the previously reviewed GeoJSONGeometry type from `@/lib/types`. Spherical approximation, bounds, polygon/line and formatting helpers. No network, storage, file or solver calls identified. Review is not mathematical/engineering qualification. |
| frontend/lib/project-catalog.ts | Imports reviewed ProjectType plus **new `@/lib/asset-types`**. Static options/families/units and label lookup; `projectTypeLabel` can call assetDefinition. Imported module initialization and further imports remain unknown. Do not assume tree-shaking removes it from the relevant build/type graph. |
| frontend/lib/civicspan.ts | No imports. SiteContext/GeoPoint/BridgeSpec types, stages and conceptual local-plan helpers. Legacy Nemotron/API-key setup wording exists, but no provider/network call in this file. No planner invoked; source presence does not establish active AI fallback or approved engineering functionality. |
| frontend/app/layout.tsx | Imports next Metadata, brand, globals.css, ThemeProvider, DashboardShell, Toaster, SiteUtilities, SiteAssistant, fonts and SessionBoundary—all previously named/reviewed identities. Metadata invokes publicSiteUrl; helper not re-read. Root mounts SessionBoundary around shell and global utilities/assistant. Icon/manifest references below. |
| frontend/app/manifest.ts | Imports next MetadataRoute type and previously reviewed brand constants. Returns metadata for `/`, standalone display and dark colors; three icon entries below. No new module beyond the known set. |

**New import requirement, NOT READ or probed:** `frontend/lib/asset-types`, from project-catalog.ts:1. Its finite future resolution candidates are:

```text
frontend/lib/asset-types.ts
frontend/lib/asset-types.tsx
frontend/lib/asset-types.d.ts
frontend/lib/asset-types.js
frontend/lib/asset-types.jsx
frontend/lib/asset-types/index.ts
frontend/lib/asset-types/index.tsx
frontend/lib/asset-types/index.js
frontend/lib/asset-types/index.jsx
```

These are candidate names, not confirmed existing files or read/transfer approval. The previously reviewed static `backend/app/core/asset-types.json` does not establish the wrapper's contents or imports. Do not open `frontend/lib/asset-types.generated.json` to close this gap; historical generated output remains excluded. Stop at new imports during any later authorized wrapper review.

## Current icon and manifest references

Source line references use the five texts read here. Asset observations are carried from E2, **not refreshed asset reads**.

- `frontend/app/layout.tsx:17` sets favicon `/icon.svg` and Apple icon `/brand/app-icon-180.png`.
- Layout line18 sets `/manifest.webmanifest`; lines19–20 use `/brand-social.png`, with Open Graph dimensions1200×630. That agrees with E2's recorded social PNG header dimensions.
- `frontend/app/manifest.ts:9` declares `/icon.svg` as SVG, sizes `any`, purpose `any`; `/brand/app-icon-192.png` as PNG192×192; `/brand/app-icon-512.png` as PNG512×512, both purpose `any`.
- E2 found `frontend/public/icon.svg` absent. The current source therefore confirms an **unresolved referenced icon**, not merely an obsolete documentation entry. No unapproved route handler, alternate metadata-file icon or public substitute was searched, so an actual HTTP404 is **not established**. No source or asset fix made.

**2× artwork intent is not verified.** E2 recorded360×360,384×384 and1024×1024 physical PNG headers for filenames180,192 and512. Current manifest declarations are192×192 and512×512, with no density descriptor, explanatory comment or other intentional2× declaration. The Apple entry supplies no size or density. Doubling alone is insufficient evidence of intended behavior; the two manifest size declarations differ from recorded intrinsic dimensions. Whether this was deliberate, and whether a future correction should change declarations or artwork, needs a separate owner/design decision and scoped authorization. Do not infer installation/icon-selection acceptance from source review. No mobile layouts/tests or image regeneration performed.

## Source-closure assessment

1. **Procedural illustration subgraph: named first-party gap resolved on recorded review evidence.** E2 reviewed EngineeringTerrain, StructuralDetails and engineeringSite dependencies; the identified scene imports resolve to reviewed React/Three/R3F packages and these scene sources. The source-generated illustration requires no original CAD, saved result, survey, GLB or engineering JSON. Package internals and actual runtime rendering are outside this conclusion. The earlier scene/page files were not all re-read/fingerprinted today, so this is not a fresh immutable snapshot or bundler proof.
2. **Existing homepage plus root/shared/type graph: NOT CLOSED.** The new asset-types wrapper remains unread through project-catalog/site-suggestions' source/type dependency chain. Type-only consumers may not execute that chain in the homepage bundle but still require resolution for full TypeScript coverage. Root imports the shared shell/session/assistant code; public-route handling does not remove their import or lifecycle obligations. Missing icon reference also remains unresolved. No bundler/tree-shaking assumptions may silently discard these inputs.
3. **Normal full production build source set: NOT CLOSED.** A passive `/` browser target does not limit Next's normal build to `/`. The complete positive route/type/import inventory,13 synthetic fixture contracts, catalogue generation and historical `.next-phase1/dev/types/routes.d.ts` / `root-params.d.ts` regeneration problem from E2 remain unresolved. No original fixture read, copied historical build, fake declaration, reduced tsconfig, removed route, suppressed error or build-system switch is proposed.
4. **No runtime/security acceptance follows.** SessionBoundary's disabled public configuration contract and guest-only response producer still need review. Keep assistant closed and deny demo seeding, history, inference, auth, save/apply, solver, upload/download/export and unknown requests. Browser interception alone cannot contain SSR/native/request-context traffic. The conceptual helpers reviewed here grant no auth bypass or permission to generate/edit geometry.

## Independent artifact and execution gates

No installed package metadata, lockfile, executable or archive was inspected in E3. Requirements carried from E2:

- Exact retained official Node24.22.1 portable archive/location, signed-checksum evidence, approved guest architecture, per-file extraction inventory and matching bundled npm identity/closure. Bundled npm version remains unknown here; no global-runtime substitution.
- Unchanged package-lock and full offline Windows JS/native/optional/peer closure. Prior recorded Next16.4.2/React19.2.4 and Cesium1.142.0 are documentary versions, not current installed-artifact proof. Three/R3F exact versions, export/type closure, native build workers, PostCSS/Tailwind and transitive hashes/provenance remain unqualified.
- Exact Playwright browser/support revision, executable paths and hashes. Future approved metadata review would include named package.json/browsers.json paths from E2, not host browser/profile copying or automatic downloads.
- Cesium's normal prebuild/type/resource requirements remain distinct from the Three homepage scene. Exact Worker/ThirdParty/Assets/Widgets files need positive admission; no whole-directory transfer or external terrain/Ion access.
- VM management channels, synthetic-only child/grandchild canaries, filesystem/link/environment/network denial, safe media/extraction/export, resource headroom and independent operator sign-off remain unqualified. Owner-reported4GB RAM/80GB disk is not production-build feasibility or WebGL proof. No VM access or operation occurred.

## Shortest practical route forward

1. **Finish the one known bounded source gap:** separately authorize the finite asset-types wrapper review above; stop if it introduces further unreviewed source. Resolve the concrete icon-reference/dimension decision separately—no automatic artwork/source changes. A missing optional icon must remain a documented failure/exception, never silently treated as successful asset acceptance.
2. **Consolidate admission work into one reviewed preparation packet:** authorize exact existing config/lock/tool metadata paths and retained artifact locations, then complete a positive per-file source/package/asset/fixture manifest. Include full-build route/type requirements, guest-only generated catalogue/types and the exact disabled auth-config/passive harness contracts. No recursive protected-data scan or whole node_modules/public copy. Known unresolved entries remain blocked; this report does not grant those reads.
3. **Qualify isolation before application execution:** independently review management-channel policy and synthetic-only canary evidence for initial/native child/grandchild and approved Node workers. Address resource capacity and the frozen checkpoint/AVHDX constraints without accessing that chain. Approve exact media and sanitized-output handling; source review cannot replace this gate.
4. **Explicitly approve transfer and guest execution after the required prerequisites pass:** admit only the reviewed manifest, verify guest-only inputs, then run unchanged production build/full TypeScript under the proven boundary. Never weaken configuration or swap to a reduced homepage to obtain a pass.
5. **Only after a successful production build:** run passive `/` observation at1280×900 and1600×900 with desktop fine pointer, synthetic disabled auth configuration and denied host/external networking. Record real scene versus fallback and resource/request failures. No account/project/editor actions, live services or mobile tests. Transfer/build/browser approvals are not granted by this task.

## Preservation and stop record

Only `docs/release-phase-c/gate-2x-e/E3-RESULTS.md` created. No application source/configuration/assets/launchers or prior reports modified. No original databases, CAD, engineering evidence/results, history/accounting, accounts, secrets, backups, historical/generated JSON or VM disks/checkpoints accessed, statted, fingerprinted or changed. No application/module/test/build/browser/solver execution, new engineering calculation, network/download/install, transfer or VM operation. Filesystem/string review and report authoring only; no protected-data comparison was attempted.

**STOP after E3. Source review is bounded evidence, not complete input closure, isolation PASS, transfer approval, build/browser acceptance, engineering approval, real authentication or launch readiness. Public launch remains BLOCKED.**
