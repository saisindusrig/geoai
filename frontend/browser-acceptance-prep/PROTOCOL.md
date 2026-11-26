# UNEXECUTED — synthetic desktop 3D acceptance preparation

26 October 2026. Review-ready source, not isolation, transfer, build, browser, GPU, security or engineering acceptance. No application code changes. No runtime or screenshots produced.

## Existing evidence and selected architecture

The recorded scene-context-readiness run passed 35 mocked/jsdom tests, scoped homepage TypeScript and lint. It establishes observer lifecycle behavior only. The actual renderer uses a demand Canvas, procedural Three.js geometry, reduced-motion settings and the existing illustrative fallback. Context-loss handling subscribes before querying the existing context; it does not restore/retry a lost renderer. Neither a WebGL canvas nor powerPreference=high-performance proves hardware acceleration.

Sources inspected: app/page.tsx, app/layout.tsx, components/landing/HomePage.tsx, EngineeringTerrain.tsx, sceneContext.ts and existing scene tests, engineeringSite.ts, engineering-home.css, SessionBoundary.tsx, relevant firebase-auth/api contracts, next.config.ts, existing Playwright configuration/homepage test, and the earlier guest-prep passive-homepage.mjs. No original engineering JSON was read. Prior qualification/preservation reports were reviewed; no isolation-harness file was modified.

Installed @playwright/test package metadata identifies 1.61.1. Its existing types accept the prepared APIs after scoped checking. No package or browser was installed, imported for execution or launched. Browser binary/support-file admission remains separate.

Do NOT use the existing general playwright.config.ts or e2e/homepage.spec.ts for this run: the former can start npm dev and reuse an existing server; the latter forces unsafe SwiftShader flags and asserts obsolete homepage text. Neither was edited. This separate config has no webServer, no retries, no persistent profile, no automatic browser discovery and no unsafe/software-renderer flags. Files are outside default e2e test discovery and the prepared test uses a non-default .acceptance.ts name.

## Exact synthetic inputs

- Existing unchanged procedural homepage sources: engineeringSite.ts documents synthetic terrain and a scene-unit scale of 10 metres. No engineering records, survey, project IDs, database, saved models or solver inputs are needed for this observation.
- Viewports: exactly 1280x900 and 1600x900; deviceScaleFactor=1, desktop mouse, reducedMotion=reduce. Fresh browser context per case, empty storage/profile, no supplied permissions, service workers blocked, downloads disabled.
- synthetic-auth.json is the only API response manufactured: fresh_preview, no identity, no Firebase readiness, no password login or registration. SessionBoundary requires this public contract before mounting the homepage. It is a synthetic public configuration, not authenticated access or backend ownership proof.
- Browser routes fulfill GET /api/auth/config or GET /local-api/api/auth/config on http://127.0.0.1:3001 only. All other APIs, writes, login, assistant, files, projects, unknown URLs/methods, WebSockets and popups are denied/reported. No fake users or tokens are provided.
- The staged build must use an explicitly reviewed same-origin NEXT_PUBLIC_API_URL=/local-api with Firebase/provider flags disabled. Do not read/copy existing .env files, enable legacy auth, or alter application auth logic. Existing defaults can otherwise attempt localhost:8001; a failed request is not permission to allow that destination. The normal launchers/environment remain unchanged.
- Exact staticTargets must be independently derived from the isolated production build manifest and reviewed assets, including required root metadata/chunks/styles. Empty placeholder targets intentionally block execution. No broad /_next wildcard or observed-network auto-admission. Only root document navigation is allowed; static exact targets may include an explicitly reviewed query string. No backend or external terrain/CDN.

The browser's auth response interception is sufficient to express a passive homepage test, not to qualify the server. A separately qualified loopback-only static/API gateway or server boundary must deny unknown server-side traffic and native-process network access. Do not start a backend for this test.

## Scenarios and evidence

Four executable test definitions x two desktop projects = eight UNEXECUTED cases. One deferred test definition x two projects = two explicitly FIX ME / UNQUALIFIED cases. There are zero executed browser tests and zero runtime PASS results.

| Case | Deterministic procedure | Required observation and disposition |
| --- | --- | --- |
| Initial WebGL/draw/layout | Open only / with reduced motion and fresh storage | Exactly one expected canvas; WEBGL2 observed from application getContext; nonzero drawing buffer; not lost; positive-count draw submissions; correct hero and no horizontal overflow. These are necessary signals, not visible scene/hardware proof. |
| Camera/layers | Scroll homepage container to #projects, select Bridge; Top-down then Perspective; hide/restore Terrain | aria-pressed transitions, new draw submissions after changes, same canvas identity, one canvas, no navigation/API writes. Independent screenshots must show actual expected camera and terrain changes. DOM toggles alone do not pass visual acceptance. |
| Runtime loss | Use actual WEBGL_lose_context on that observed canvas only | Real loss flag/event on the retained canvas reference; canvas removed; existing labelled illustrative fallback appears. Missing extension is UNQUALIFIED, not PASS. No automatic restoration is expected or claimed. |
| Initialization denial | Before page load, test-only getContext wrapper returns null for WebGL requests | Existing fallback appears, canvas absent. This is controlled fault injection, not proof of a physical GPU failure or OS-level isolation. Never count it as 3D rendering success. |
| Pre-attachment loss | Deferred: independently review a narrow browser timing intervention at the specific observer attachment, request genuine loss via extension, verify real isContextLost, prevent that observer from receiving a later loss event, then resume its normal initial sample | No approved reliable timing seam exists in the unchanged bundle. Synthetic dispatchEvent or forged isContextLost cannot prove this case. Separate instrumentation review/authorization and a reliable attested ordering witness are required; no production edit is proposed. Remains FIX ME and prevents complete context-lifecycle acceptance. |
| Renderer class | Separate operator inspection in an approved isolated GPU-capable environment | Hardware, software or UNKNOWN based on correlated browser graphics status and active WebGL implementation. Tests intentionally record NOT_QUALIFIED and never collect unmasked vendor/device identifiers. Software scene acceptance cannot become physical-GPU acceptance. |

observe-webgl.ts wraps actual context creation and native draw entrypoints only in the disposable browser realm. It never creates a second renderer, rewrites geometry or imports application state. A submission can still fail GL/shader/visibility requirements: no gl.getError drain or invented framebuffer correctness claim is used. Independent scene review is mandatory. Instrumentation itself needs independent review and an approved uninstrumented confirmation run before broad runtime claims; it is not production code.

Expected screenshots per viewport, named by the runner in unique test output directories:
- hero-viewport.png / hero-scene.png: synthetic terrain, valley/alignment/initial bridge concept, existing typography; reject blank/uniform canvas, loading-only view or fallback.
- bridge-top-down-viewport.png / bridge-top-down-scene.png: Bridge selected, top-down camera; compare with reviewed source expectations.
- terrain-hidden-viewport.png / terrain-hidden-scene.png and terrain-restored equivalents: terrain visibly changes while conceptual structures remain consistent.
- runtime-loss-fallback-viewport.png / runtime-loss-fallback-scene.png: explicit illustrative unavailable label and SVG, no active canvas.
- initialization-denied-fallback-viewport.png / initialization-denied-fallback-scene.png: same fallback under controlled creation denial.

Limitations: screenshot presence/visibility/contrast, keyboard focus, camera orientation and meaningful scene differences need independent visual disposition. Fallback is inside the existing aria-hidden decorative scene; these tests do not certify screen-reader accessibility. Camera interaction is via existing controls, not an invented orbit/pan feature. No export, Save, project navigation or assistant action is exercised. Saved-model/approval readiness is outside this test.

## Independent prerequisites and separate authorizations

1. Named operator and independent reviewer accept the exact synthetic-only scope and the existing H01-H11 / M01-M04 isolation evidence. No-NIC or helper compilation alone is insufficient; V2 is only user-reported build evidence and the helper remains runtime-untested. Resolve process-tree, filesystem, management/redirection, environment, media/extraction, network and export requirements without probing original data.
2. Independently admit source/dependency/generated-input/browser/native artifact manifests, portable Node 24.22.1, Playwright and actual matching Windows Chromium/support files, licenses/signatures/hashes, and guest resources. Existing Playwright metadata specifies Chromium revision 1228, browser 149.0.7827.55; this run is headed, so admit the matching full Windows browser and its support closure, not merely a headless-shell executable. Metadata is not binary admission. No dependency download, transfer, build or VM activity is approved here. The recorded 4GB VM capacity and absence of qualified hardware WebGL remain unresolved resource/capability limitations.
3. Separately authorize staged source/media transfer and unchanged production build with legitimate catalogue/Next declarations and approved synthetic inputs. Protected historical JSON and the unresolved RC-flexure input cannot be silently admitted or fabricated to force a full build. Use new guest-only outputs and no original database/storage mounts.
4. Qualify the loopback-only serving process independently, including no original-data access, server/API/native-process request denial, no default backend exposure, no unknown outbound traffic, sanitized environment and disabled real authentication/inference. Do not use the host's already-running website or ordinary launchers as fixtures.
5. Separately authorize browser execution and instrumentation on the admitted GPU-capable boundary. Do not enable VM GPU/network/redirection, drivers or unsafe browser flags as part of this preparation. A software-only VM run can qualify limited behavior only; host RTX access needs its own proven boundary and permission.
6. Reviewer approves the exact static URL list, browser executable identity and dependency closure, run evidence root, one-hour approval window, bounded run, fallback exception policy, manual screenshot/GPU observations and sanitized export. Declarative JSON flags cannot manufacture that approval or enforce OS isolation.
7. Only then create execution-approval.json beside the staged config, based on the inactive template. That file is deliberately absent in this preparation. Fill references from independently accepted evidence, not self-attestations. Proposed guest root: C:\StruvoBrowserAcceptance\<32-lowercase-hex-runId>. Browser: <root>\tools\chromium\chrome.exe. Evidence directory must not already exist. Independently reject linked ancestors, unsafe ACLs/volumes, profile sharing, original mounts and host artifact fallbacks.

Once all relevant checks and the bounded execution itself are separately approved, a FUTURE command from the admitted guest frontend directory is:

    <approved-absolute-node.exe> node_modules/@playwright/test/cli.js test --config browser-acceptance-prep/playwright.config.ts

This command was NOT executed. The config will not start an application. The separately admitted serving process must already be running at guest-only 127.0.0.1:3001. workers=1, retries=0, 45s/case, 8min global timeout; dedicated fresh contexts; no trace/video/raw console/prompt/profile capture. Stop only owned processes through the separately approved supervisor; Playwright shutdown alone does not supervise the server. Expiry is checked at case start, requests and final receipt; operator/supervisor must independently enforce the overall deadline and shutdown on failure.

## Evidence and cleanup rules

Record source/build/browser manifests, tool versions, run ID, UTC times, per-case PASS/FAIL/UNQUALIFIED, positive draw/context counters, exact viewport, unexpected request/error counts, screenshot SHA-256s, independent reviewer identity/disposition and scope. Hash only approved synthetic artifacts. The current code writes policy/context/loss attachments and screenshots; it does not implement a signed acceptance report. Retain runner exit/timeout/failure/skip records even if no attachments could be produced. Any missing record/extension, failed screenshot, policy denial, unknown runtime state, page error or timeout blocks the affected case. No automatic retry or approval.

The deferred pre-attachment case, software-only execution and pending visual/GPU review prevent an all-cases PASS regardless of runner exit status. Aggregate acceptance is a separate human decision, not a green Playwright run. Retain successful partial results with narrow scope.

After separately authorized execution: close all owned browser contexts/browser; bound server/gateway shutdown through approved supervision; retain immutable-style synthetic evidence plus hashes. Export only reviewed JSON/text/PNG via approved method. Do not delete original records, reset VM/checkpoints, change mounts/networks or perform broad cleanup. Disposal of only the new guest test outputs requires its own operator procedure; this preparation performs no cleanup.

## Decision

READY to request independent review and conditional, separately authorized partial browser-test commissioning. NOT READY to execute now. Full pre-attachment timing acceptance, actual isolation, build/browser admission, loopback serving, GPU qualification and human scene review remain BLOCKED/UNQUALIFIED. No current browser, GPU, security, engineering or launch acceptance is granted.
