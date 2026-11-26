# Final visual polish — targeted consistency review

October 24, 2026. The Textured Graphite & Soft Stone palette and all layouts are retained. This pass addresses only homepage rendering, card hierarchy and satellite capture consistency. Local source changes; no deployment.

## Exactly what changed

### 1. Homepage materials and lighting

`frontend/components/landing/EngineeringTerrain.tsx`

- Added one shared, disposable MeshStandardMaterial for the marketing bridge's deck concrete, piers and pier caps. Roughness is 0.94, metalness is zero. Low-amplitude world-space concrete grain adjusts diffuse color by at most 1.4% and roughness by at most 0.02; it attenuates at distance to avoid shimmering.
- Reused the terrain's existing noise field to perturb its shading normal very slightly. No extra noise samples, textures, geometry, passes or draw calls were introduced.
- Rebalanced the terrain's diffuse fill/directional terms from 0.62/0.58 to 0.48/0.76, with a slightly more oblique illumination direction. Raised the existing earth/ridge blend weight from 0.22 to 0.27, keeping the current palette.
- Reduced ambient light from 1.25 to 0.95 and adjusted the directional light from 2.8 at [-8,15,9] to 3.05 at [-9,12,8], retaining warm-neutral light color.
- Moved radial atmosphere fade from 13–25 to 18–31 scene units and reduced distance-fog contribution from 0.30 to 0.16. This reveals terrain relief instead of obscuring it with fog.
- Added restrained analytical contact darkening at the eight existing pier-foot locations, fading with bridge visibility. This is local contact occlusion in the terrain shader, not a new shadow-map or screen-space rendering pass.
- Geometry, camera, composition, animation, height calculations and reduced-motion logic were not changed. No engineering renderer or engineering-critical material was edited.

### 2. UI depth and hierarchy

`frontend/app/globals.css`

- Raised the top stop of the existing card gradient from #2C312C to #30352F and floating-panel top stop from #353A34 to #3A3F37. Existing lower stops and the graphite palette remain.
- Raised the thin inner-highlight alpha from 0.055 to 0.075; changed small/medium neutral-shadow alpha from 0.22/0.28 to 0.26/0.30. Shadow offsets and surface dimensions remain unchanged.
- The login panel's existing top rule uses the existing brass token.

`frontend/components/dashboard/dashboard-hub.css`

- The active sidebar destination's existing left border uses brass. No new border width, padding or layout change was introduced.

No large white surfaces, new type styles or unrelated aesthetic changes were added.

### 3. Site-analysis satellite investigation

The older [rectangle capture](../porcelain-charcoal/analysis-1440.png) was compared with new captures of the same unmodified map. The map settles to consistent natural satellite imagery without changing its style.

Evidence collected before modifying source:

- Canvas and every ancestor had opacity 1, filter none, mask none, clip-path none and normal blend mode. See [compositing and response evidence](map-evidence/evidence.json).
- The satellite raster style has no opacity, brightness, contrast or saturation adjustment; it retains default raster fade behavior.
- All 20 observed World Imagery tile responses returned HTTP 200. Raw provider tiles were saved without filtering under `map-evidence/`.
- The [unmodified settled capture](map-evidence/settled.png) has no bright rectangle/dark surround. The new before captures also did not reproduce a persistent seam.

The evidence is consistent with incomplete tile loading/raster fade captured before idle, rather than a theme overlay, clipping mask or persistent rendering defect. The exact older frame cannot be reconstructed from its screenshot alone; no persistent map defect was reproduced.

`frontend/components/map/MapView.tsx`

- Added an observational `data-map-ready` attribute. It becomes false on data loading and true on idle only when `map.loaded()` and `map.areTilesLoaded()` are true. Map sources, raster paint, geographic layers, controls and overlays are unchanged.

`frontend/e2e/theme-review.spec.ts`

- Desktop analysis screenshots now wait for that readiness signal instead of relying only on a fixed 1.5-second delay. Existing shader/error and form checks remain.

`frontend/e2e/final-polish.spec.ts` (new)

- Captures the requested before/after homepage, dashboard and analysis routes at 390px and 1440px.
- Records settled map captures and optional tile/compositing evidence.
- Records a bounded, identical before/after browser frame-time and WebGL draw-call sample.

No cosmetic map filter or imagery adjustment was applied.

## Before and after screenshots

Desktop (1440px):

- Homepage: [before](before/home-1440.png) · [after](after/home-1440.png)
- Dashboard: [before](before/dashboard-1440.png) · [after](after/dashboard-1440.png)
- Site analysis: [before](before/analysis-1440.png) · [after, tile-ready](after/analysis-1440.png)
- Settled analysis: [before](before/analysis-settled-1440.png) · [after](after/analysis-settled-1440.png)

Mobile (390px):

- Homepage: [before](before/home-390.png) · [after](after/home-390.png)
- Dashboard: [before](before/dashboard-390.png) · [after](after/dashboard-390.png)
- Site analysis: [before](before/analysis-390.png) · [after](after/analysis-390.png)

Additional login, settings and workspace captures at both sizes are in `../textured-graphite/`; these were refreshed by the six-route regression check. Mobile keeps the existing desktop-required workspace screen.

## Validation

- TypeScript and production build: passed.
- Eight UI checks passed: before/after route capture checks at both widths, performance sample, six-route shader/theme checks at both widths, form focus/hover check and existing homepage responsive tests at 390px/768px.
- No WebGL shader compilation errors or context loss were observed.
- Existing map-imagery unit suite: 3 tests passed. Vitest reports an existing configuration deprecation notice.
- Targeted ESLint on all modified TypeScript files: passed. `git diff --check`: passed with Windows line-ending notices.
- Full lint: same three pre-existing Next.js navigation warnings, zero errors, in `app/error.tsx:23`, `components/model-editor/FoundationSystemPanel.tsx:79`, and `components/settings/AuthStatusCard.tsx:17`. Those files were not edited in this pass. The zero-warning policy makes the command fail.
- Contrast at the brightest elevated gradient stop: main text 9.29:1, secondary text 5.63:1 and muted text 4.54:1. Card-top muted text 5.27:1; primary CTA text 12.95:1; strong input border against its background 4.01:1. These are token-pair checks, not a full accessibility audit.
- Desktop and mobile screenshots were visually inspected. Engineering workspace axis/grid colors and site-analysis imagery/overlays retain their existing rendering. No project edits, analyses, authentication submissions, backend or database changes were performed.

## Performance evidence and limits

[Before sample](performance-before.json) · [after sample](performance-after.json)

Both samples used the same 1440px viewport, active homepage and 120 browser frame intervals after initial settling:

- Mean frame interval: 5.558 ms before, 5.557 ms after.
- p95 interval: 5.70 ms before and after.
- Counted drawArrays/drawElements calls: 33,154 in both samples.
- Context loss: false in both samples.

This is a bounded local browser sample, not a GPU timer query, complete draw-call profiler or cross-device performance guarantee. It detected no local frame-pacing regression; the new material/contact effects add shader arithmetic without adding render passes or geometry. External map tile delivery remains network-dependent.
