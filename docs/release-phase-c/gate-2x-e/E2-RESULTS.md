# Gate 2X-E2 — Desktop homepage build-input review

25 October 2026. **Bounded review completed. Input closure remains incomplete; isolation, transfer and execution are not approved.** No application source changed. This report narrows the candidate homepage inputs; it does not certify a complete production build.

## Read boundary and method

Read E1-RESULTS.md, then only its nine named source tokens and individually named public artwork/static catalogue. Extensionless tokens were resolved through the finite E1 suffix set: `.ts`, `.tsx`, `.d.ts`, `.js`, `.jsx`, `/index.ts`, `/index.tsx`, `/index.js`, `/index.jsx`. All nine resolved uniquely. Named ancestors/leaves had no reported reparse/provider-link indication; no directory listing or recursive search occurred. This does not establish hardlink identity, race-resistant admission or OS isolation.

SVG review used a non-rendering XML reader with DTD prohibited and resolver disabled. PNG review inspected signature/IHDR/chunk boundaries only, without image decoding or a browser. Catalogue review parsed the explicitly authorized static source JSON as data. No imported module, package script, application tool or native helper was executed. All paths below are relative to `D:\layout project` unless otherwise stated. Public/catalogue hashes below are new candidate fingerprints, not an original-data preservation comparison.

## Nine resolved source candidates

All: read-reviewed, **not transfer-approved**. No newly named transitive target was opened, statted or extension-resolved.

| Exact source | Findings / remaining boundary |
|---|---|
| frontend/components/landing/StructuralDetails.tsx | React/Three instanced procedural bridge/road/pipeline/dam members; imports engineeringSite, also reviewed here. Layout effect updates instance matrices/bounds. No external model, texture, API, persistence or solver call identified. Marketing geometry is illustrative, not an engineering calculation. |
| frontend/components/landing/engineeringSite.ts | Explicit synthetic homepage site,10m per scene unit; pure terrain/alignment/grade/profile helpers and illustrative approach-earthwork arithmetic. No imports, network or persistence. No function executed or engineering validation claimed. |
| frontend/lib/download.ts | Imports previously reviewed api/toast; deduplicates in-flight path, fetches binary, creates Blob URL and clicks download anchor; revokes after1s. No automatic retry. Excluded from passive actions; backend/accounting effects remain unknown. |
| frontend/lib/site-suggestions.ts | Pure supplied-geometry suggestion construction; NEW geo and project-catalog imports plus reviewed types. Type-only use by projectStore does not require executing suggestion generation; TypeScript still needs its source dependency closure. |
| frontend/lib/design-mesh-layers.ts | Layer grouping/labels, WeakMap pending visibility and readiness listeners/promises; caller-supplied Cesium-model mutations and dev logs. Only reviewed types import. No direct fetch found. Not required to exercise model visibility on homepage. |
| frontend/lib/cesium-scene.ts | Imports NEW geo and reviewed map-draw/types; Cesium imports are type-only/typeof-import. defaultScene3DLayers returns flags without creating a viewer or fetching terrain. Other exported helpers can call terrain sampling/WorldTerrain through a supplied Cesium namespace. ArcGIS elevation URL literal is present; do not invoke those helpers or infer safety of callers. |
| frontend/lib/map-draw.ts | Imports NEW geo plus reviewed types. Geometry/measurement helpers, explicit DOMParser KML parser and Blob/anchor GeoJSON downloader. No KML/import/export operation admitted; pure defaultCorridorWidth is distinct from those actions. |
| frontend/lib/construction.ts | NEW civicspan type import. Construction type/default lists and local conceptual planner function; no direct provider/API call. Legacy Nemotron wording and offline-concept behavior exist in source. Callers were not followed: this is not evidence of active AI fallback, nor authorization to invoke it. No wording/formula changed. |
| frontend/lib/generation-job.ts | Standalone job-stage/mode types, labels and status helpers; no imports/network/persistence. Closes E1's named job-type token only, not job execution. |

Bounded private-key-header/Google-key/GitHub-token pattern checks found no matches in the nine texts. No actual environment/credential values were inspected. This is not comprehensive secret certification.

**Three further tokens, NOT READ:**

- `frontend/lib/geo`: imported by site-suggestions, cesium-scene and map-draw; runtime helper closure matters to the shared root/store graph.
- `frontend/lib/project-catalog`: site-suggestions import; type-check/source closure remains even if bundling removes type-only consumers.
- `frontend/lib/civicspan`: construction type import; type-check/source closure remains.

Exact finite candidates for each token T, requiring separate read approval: `T.ts`, `T.tsx`, `T.d.ts`, `T.js`, `T.jsx`, `T/index.ts`, `T/index.tsx`, `T/index.js`, `T/index.jsx`. Do not follow their imports automatically. “Missing closure” means unreviewed, not proven absent.

## Public artwork and static catalogue

Of15 named public candidates,14 were present as regular files:10 SVGs and4 PNGs. **`frontend/public/icon.svg` was absent at that exact path.** No substitute icon path was searched. Prior documentation naming it does not prove the current root still requests it; the metadata entrypoint was not re-read under this nine-source scope. Resolve that reference in a separately authorized source review before asserting a404 or proposing a fix.

SVGs had SVG roots and expected viewBoxes: main380×260, secondary/animated470×140, simplified360×110, submark120×140. No script/foreignObject/image/iframe/audio/video elements, event/href/src attributes, DTD/entity declarations or import patterns were identified. Each had one `url(#j)` internal paint reference, not an external fetch. No text/title/desc/metadata tags were found by the bounded lexical check. This is source inspection, not visual brand verification, full sanitizer proof or provenance sign-off.

PNGs had valid signature/bounded chunk structure, only IHDR/IDAT/IEND chunks and no trailing bytes. Dimensions below are **observed headers**, not decoded-image or CRC validation. App-icon filenames180/192/512 contain360/384/1024px images respectively; whether metadata intentionally uses2× artwork needs consumer review. No automatic resize/replacement.

| Exact public path | Bytes / dimensions | SHA-256 |
|---|---|---|
| frontend/public/brand-social.png |20558 /1200×630 | aec87a4b10ba3d21eb6b34b86cada7ac667183fa10f9fbf32b703ba55bef93e5 |
| frontend/public/brand/app-icon-180.png |23202 /360×360 |3416d25083dfc0a01289c180ed7a8083c816d321f399e13ef7a2ce1e9c015790 |
| frontend/public/brand/app-icon-192.png |24403 /384×384 |a823557c0cdd944c741c9b8dc7c70ae90a4916796cca328fd9ff07177573cf5e |
| frontend/public/brand/app-icon-512.png |75459 /1024×1024 |630b14288a4439303ab49f573ab107de15941ef20c3cc44e53b1775004a8f05e |
| frontend/public/brand/main-dark.svg |21567 /380×260 |ab0bc2ee14e6028b53797d70f441a8f5e4df3e8bdd166a6de3fe6f90b61061b6 |
| frontend/public/brand/main-light.svg |21567 /380×260 |bb8c29d33e387fb3e56ce249b41ef89d4f55a6cd65f620e1230d60b858a896fc |
| frontend/public/brand/secondary-dark.svg |7463 /470×140 |20aee7999770498872d3c2337f76273059bf54f1460c27f39e5a7cd70ccffbb6 |
| frontend/public/brand/secondary-light.svg |7463 /470×140 |6d619a67e25cb0ca1c852a51055fb47cd8aef72473e210a2706ea053304e8718 |
| frontend/public/brand/simplified-dark.svg |8366 /360×110 |192fe2a8b7042c9c9b977e568c06ea0685c3ea2b9f6760609377c50e9f899c47 |
| frontend/public/brand/simplified-light.svg |8366 /360×110 |3c79ceb910da2dcb47e5117d267ef55d9e87f2d6f497fb54f8be652f589a8690 |
| frontend/public/brand/submark-dark.svg |1380 /120×140 |f378987d94623d109bdd5fc45735d70548bb1e3443266514de390fd9dbec34ea |
| frontend/public/brand/submark-light.svg |1380 /120×140 |683eb1706d5f79234d82bc6b454b215dc9b8c0329993545226591e86bb0b3ef7 |
| frontend/public/brand/animated-dark.svg |8014 /470×140 |63f62c948ddb664a1386f93302e3f6774c86d1e7ec9168fadcfa21e1634433ff |
| frontend/public/brand/animated-light.svg |8014 /470×140 |5b287d92a6d17fab20615730f4bfdc34d81a713673ed020e97c6663eb051ae5f |

`backend/app/core/asset-types.json`:166081bytes, SHA-256 `76b59357ea1257732bbf21ac5615c95c1b83cd3c54600a10b477c4940dcc4cd9`. Parsed as a static application catalogue:12 category definitions,197 asset-type definitions, no duplicate asset IDs. Top-level categories/assets; category keys id/label/icon; asset keys id/name/category/subtype/description/icon/geometryType/maturity/status/supportsGeneration/capabilities/aliases. No URL or selected secret/account/project/result-key patterns were identified. These are generic capability declarations, **not evidence that197 engineering capabilities work or that any design is qualified**. No user/model/result payload or file destination was identified in the observed schema. Static-source classification is supported; ownership/licensing and independent transfer approval remain unqualified.

`frontend/lib/asset-types.generated.json` was deliberately **not accessed or statted**. It remains guest-only prebuild output from the admitted catalogue/script, never historical host input. No historical Next declarations/build outputs were read.

## Smallest candidate homepage dependency profile

The goal is the **existing `/` production route**, not a newly authored reduced homepage or a component harness presented as the website. The following exact identities are carried from E1/prior reviews, not freshly re-read except the two E2 scene modules. They describe a candidate graph; no bundler or TypeScript resolver established reachability/tree-shaking.

**Visible homepage/scene candidate sources — carried-forward identities plus the two newly reviewed scene modules:**

```text
frontend/app/page.tsx
frontend/components/landing/HomePage.tsx
frontend/components/landing/EngineeringTerrain.tsx
frontend/components/landing/StructuralDetails.tsx
frontend/components/landing/engineeringSite.ts
frontend/components/landing/TransformationStory.tsx
frontend/components/landing/TechnicalOverview.tsx
frontend/components/landing/engineering-home.css
frontend/components/landing/BrandWordmark.tsx
frontend/components/brand/BrandLogo.tsx
frontend/lib/brand.ts
frontend/lib/utils.ts
```

The two newly reviewed scene modules close the **named scene-source gap** without external CAD/GLB/terrain/texture fixtures. Their geometry is manufactured in source. No saved engineering fixture is needed to depict this illustration. StructuralDetails uses React/Three instancing, EngineeringTerrain uses R3F Canvas/demand rendering; TransformationStory uses the synthetic site/profile. Default BrandWordmark needs both `secondary-dark.svg` and `simplified-dark.svg` even in desktop DOM; other BrandLogo callers/metadata can need additional admitted artwork. Do not silently prune required assets by CSS visibility or assumed tree-shaking.

**Existing root remains part of the production route:**

```text
frontend/app/layout.tsx
frontend/app/globals.css
frontend/app/manifest.ts
frontend/lib/fonts.ts
frontend/components/ThemeProvider.tsx
frontend/components/auth/SessionBoundary.tsx
frontend/components/auth/RequireAuth.tsx
frontend/components/layout/DashboardShell.tsx
frontend/components/layout/DesktopWorkspaceGate.tsx
frontend/components/layout/ProjectHeader.tsx
frontend/components/layout/SiteUtilities.tsx
frontend/components/motion/PageTransition.tsx
frontend/components/ui/toaster.tsx
frontend/components/ai/SiteAssistant.tsx
frontend/stores/projectStore.ts
```

Keep the E1 register's exact imports of these shared modules; this list is not a replacement complete manifest. Required named shared helper closure includes `frontend/lib/api.ts`, `firebase-auth.ts`, `auth-routes.ts`, `api-errors.ts`, `observability.ts`, `toast.ts`, `types.ts`, `navigation.ts`, `workspace-device.ts`, `useDemoProjectId.ts`, `frontend/hooks/useWorkspaceDevice.ts`, and assistant presentation/Markdown/site/workspace/primitive helpers already registered in E1. The nine E2 rows are shared source/type requirements, not nine new operations to exercise. In particular:

- Root SessionBoundary's auth-config request must receive an explicitly disabled, approved synthetic public response. Do not assume fail-closed configuration lets children render; exact schema/flags and fresh-preview behavior require source-contract confirmation. No credential, fake principal or development-token bypass.
- RequireAuth has public-path handling, but it does not certify every root effect. Keep SiteAssistant closed, no send/history/context/tool dispatch, and deny demo lookup (E1 source warns `/api/projects/demo` can seed).
- projectStore's top-level `defaultScene3DLayers()` does not create Cesium; shared geo/map/type closure still matters. No evidence here requires a Cesium globe on the homepage. Do not confuse the Three procedural homepage with `/model` or full 3D workspace qualification.

**Unchanged production build machinery:** carried candidate paths `frontend/package.json`, `package-lock.json`, `next.config.ts`, `tsconfig.json`, `next-env.d.ts`, `postcss.config.mjs`, `scripts/sync-asset-catalogue.js`, `scripts/copy-cesium.js`. Tool/test configs and source tests remain required where the unchanged TypeScript include graph reaches them. A homepage-only browser target does not make the standard Next build homepage-only. Full route inventory and13 synthetic fixture/type-import contracts in E1 remain blockers for a normal full build; they are not runtime permission to load historical JSON.

The old `.next-phase1/dev/types/routes.d.ts` and `root-params.d.ts` references still require a qualified **guest-only regeneration** procedure. No stale build copy, manual declaration, filtered tsconfig, removed routes, compiler-error suppression or production-config change is authorized.

## Offline artifact requirements — identified, not inspected

| Closure | Exact requirement / missing evidence |
|---|---|
| Node/npm | Retained official `node-v24.22.1-win-x64.zip`, conditional on approved guest AMD64; official signed checksum provenance and full safe per-file extraction manifest. Exact retained host location/digest must be supplied, not discovered. Bundle-relative `node.exe`, `npm.cmd`, `npx.cmd`, `node_modules/npm/package.json`, `node_modules/npm/bin/npm-cli.js`, `node_modules/npm/bin/npx-cli.js` plus complete closure. Bundled npm exact version UNKNOWN. No host/global runtime substitution. |
| Next/React/build native | E1 recorded Next16.4.2/React+DOM19.2.4, TS5.9.3, SWC win-x64 Next16.4.2, esbuild0.27.7, sharp0.35.5 and Tailwind oxide4.3.0; these are documentary lock versions, not installed-artifact proof. Need unchanged lock, exact registry integrity/provenance and every JS/native/optional/peer/DLL file plus lifecycle review. Current lock not re-read. |
| Three/R3F | `three`, `@react-three/fiber` and their exact locked peer/type/transitive dependencies. Future named metadata candidates: `frontend/node_modules/three/package.json`, `frontend/node_modules/@react-three/fiber/package.json`; **not read or statted**. Exact versions, export maps, type files, JS/native closure and checksums UNKNOWN here. No external scene asset identified in the four reviewed scene sources/history, but package internals are unqualified. |
| Cesium | E1 recorded1.142.0. Homepage scene is Three, but existing normal prebuild/type graph still requires Cesium qualification. Future metadata `frontend/node_modules/cesium/package.json`; resource root `frontend/node_modules/cesium/Build/Cesium`, guest output `frontend/public/cesium`. Exact Worker/ThirdParty/Widgets/Assets file closure UNKNOWN, no directory-copy authorization. Missing-package prebuild success is not proof. No external terrain/Ion/ArcGIS use admitted. |
| Browser | E1 recorded Playwright1.61.1. Future `frontend/node_modules/playwright-core/package.json` and `browsers.json` metadata, exact Chromium/headless-shell/support revision, executable path, signature/hash and Windows support files needed. All UNKNOWN/uninspected. No host browser/profile substitution. |
| Other shared packages | E1 names next-themes, framer-motion, lucide-react, zustand, clsx, tailwind-merge, class-variance-authority, Tailwind/PostCSS, Firebase app/auth and build/test packages. Disabled Firebase still needs build-time module resolution; it grants no SDK initialization. Full920-entry prior lock record is not a per-file transferable closure. |

No package tree, runtime executable, archive, browser cache, credentials or environment file was accessed. No downloads/registry calls. Optional Python/backend and solvers are unnecessary for the proposed illustration-only observation and remain excluded; backend security cannot be qualified by a synthetic gateway.

## Minimal passive desktop target — specification only

Conditional on independently qualified isolation, approved exact-file transfer/guest execution, resource sufficiency and complete build inputs:

1. Use only the guest-built **existing normal production application**, one approved guest-loopback origin, a new empty disposable browser profile and a separately reviewed synthetic public auth-config gateway. No external/host network, reused normal website, credentials or copied state. Deny all unknown requests, API writes, files/download paths and cloud endpoints across browser, SSR, native children and request-context traffic. `page.route` alone is not an OS boundary.
2. Open `/` at1280×900 and1600×900 with a desktop fine pointer. Observe title/StruvoCivil wordmark, dark/green layout, default scene, loading/error state and console/request failures. Keep assistant closed; no account operations. No launch/project/dashboard links, generated assistant links, clipboard, uploads/downloads, model save/apply, calculation/authorization or exports.
3. Smallest initial interaction set: scroll existing homepage, toggle local FAQ/story/scene visibility controls only after exact selector/callback review, and record the procedural bridge/terrain. No workspace route needed. Capture the initial scene before considering other illustrative systems. Use bounded waiting; fallback “3D unavailable” must be recorded as fallback, **not successful WebGL rendering**. Future screenshots PNG only, sanitized guest output; no capture performed now.
4. Verify request log contains only admitted app/static resources and synthetic public config, no `/api/projects/demo`, assistant turns/history, saved results or credentials. Reconcile approved guest profile/theme/cache writes separately from prohibited application/backend mutations. No original data access is required or permitted to prove this.
5. A missing asset, blocked config, unknown URL, child/network policy drift, OOM/timeout or renderer failure yields BLOCKED/FAIL evidence; never bypass auth, substitute software/hardware claims, relax transport, switch build systems or alter source to obtain a screenshot.

Guest4GB static RAM/4vCPU/80GB nominal disk, virtual graphics/WebGL and build headroom remain unmeasured. No VM operation. E1 H01–H11/M01–M04 independent canary, management-channel, media/extraction/link/environment/network and sanitized-export acceptance requirements remain in force; existing checkpoint/AVHDX chain untouched. No canary or transfer performed here.

## Exact blockers and next action

1. Three unread source tokens (`geo`, `project-catalog`, `civicspan`) plus any imports they reveal. Complete root and route/build/type reachability is still not established.
2. Missing exact `frontend/public/icon.svg` and app-icon dimensional declarations require current metadata-consumer confirmation, not asset regeneration. Public visual appearance/licensing/provenance and complete artifact admission remain unqualified.
3. Fresh source snapshot/manifest review of homepage/root/config/lock needed to finalize the minimal graph; nine-source permission did not authorize re-reading every E1 file. Generated catalogue/type procedure and complete unchanged production route/fixture scope remain unresolved.
4. Exact Node/npm/Three/R3F/Next/Cesium/browser per-file versions, hashes/provenance and locked offline native closure missing. Metadata paths above are future candidates, not read approval.
5. Reviewed disabled auth-config schema/passive guest harness, VM capacity/graphics, full independent isolation/channel/media/export evidence and separate transfer/execution approvals absent.

**Smallest actionable next step:** approve a read-only finite resolution/review of just `frontend/lib/geo`, `frontend/lib/project-catalog` and `frontend/lib/civicspan`, with the same suffix/link/stop rules. To settle the concrete metadata issue in that same bounded review, separately authorize exact re-reads of `frontend/app/layout.tsx` and `frontend/app/manifest.ts` only. Stop at their new targets; no asset fixes, tooling execution or VM work implied. After source closure, authorize named retained-tool/lock metadata review with exact artifact locations before any media preparation.

Only `docs/release-phase-c/gate-2x-e/E2-RESULTS.md` created. No application/launcher/configuration changes; no original database/CAD/engineering/history/accounting/account/credential/backup or VM-disk/checkpoint access, comparison or mutation. Public source catalogue is the explicitly authorized exception to JSON exclusion; no historical JSON/generated output read. No recursive scan, application/build/test/browser/solver execution, network/download/install, VM operation, packaging or transfer.

**STOP after E2. No complete input closure, isolation PASS, transfer approval, real authentication, engineering compliance or launch readiness is claimed.**
