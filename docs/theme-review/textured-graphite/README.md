# StruvoCivil — Textured Graphite & Soft Stone

Current theme, October 24, 2026. Local implementation; no deployment or project-data changes.

## What changed

- Removed the porcelain material scope and its light-text/control overrides. Shared cards, dashboard project cards, account/usage cards and the login panel now use graphite surfaces. Porcelain remains on primary buttons and small highlights.
- Central tokens use the requested background #1B1E1C, header/sidebar #191C1A, card #262B27, elevated surface #303530, border #414940, warm text #F0EEE7/#B7BDB5/#A3AAA2 and sage #95A69A. Subtle vertical shading, neutral outer shadows and thin inner highlights separate surfaces without white blocks or heavy blur.
- Project previews retain a darker field than their card body. Existing card dimensions, grid, filters and sidebar are preserved. Hover and focus remain visibly distinct.
- Login retains its layout and field dimensions, with a layered graphite panel, darker inputs, stronger borders and a porcelain sign-in button.
- Homepage-only material colors are grouped in `modelFinish`. The existing terrain shader uses subdued rock/ridge/earth colors, gentle slope-dependent matte shading, low-amplitude procedural variation and restrained contours. Shader output uses Three.js tone-mapping/color-space chunks to align the custom terrain's presentation with standard materials.
- The existing three noise samples are reused. No new textures, meshes, passes, dependencies or draw calls were introduced. This retains the existing custom terrain shader rather than replacing the rendering stack with a new PBR terrain system. Bridge concrete and water use the existing standard materials with scene-specific matte parameters.
- The river/reservoir are less teal and less reflective. Marketing concrete is slightly brighter and neutral. Warm-neutral scene lighting separates the bridge from the landscape. Geometry, camera placement, height functions, animation and reduced-motion behavior are unchanged.
- Engineering workspace materials, satellite imagery, coordinate axes, selections, measurements and technical overlays were not recolored. No global image/canvas filter was added.

## Files changed in this refinement

1. `frontend/app/globals.css` — graphite tokens, card/form surfaces and removal of the previous porcelain scope.
2. `frontend/components/ui/card.tsx` — shared material class renamed to graphite; structure and props preserved.
3. `frontend/components/dashboard/dashboard-hub.css` — remove porcelain project-card overrides and retain graphite previews, borders and focus states.
4. `frontend/components/landing/EngineeringTerrain.tsx` — marketing-only palette, terrain shading, material parameters and lighting.
5. `frontend/app/icon.svg` — current palette, unchanged geometry.
6. `frontend/public/brand/animated-dark.svg`
7. `frontend/public/brand/main-dark.svg`
8. `frontend/public/brand/secondary-dark.svg`
9. `frontend/public/brand/simplified-dark.svg`
10. `frontend/public/brand/submark-dark.svg` — dark vector brand palettes, unchanged geometry.
11. `frontend/e2e/theme-review.spec.ts` — updated route screenshots, form focus/hover checks and a WebGL shader-error check.

Documentation added/updated: this report, the parent theme index, and the historical Porcelain & Charcoal report's current-theme link. Twelve screenshots were added here (`home`, `login`, `dashboard`, `settings`, `workspace`, `analysis`, each at 390px and 1440px).

## Comparison with Porcelain & Charcoal

The original screenshots are preserved under `../porcelain-charcoal/`.

- Dashboard: large cream project bodies and placeholder fields are replaced with graphite card bodies and darker preview areas. Grid and card bounds remain the same.
- Login: the cream rectangle and dark submit button become an elevated graphite panel with a porcelain submit button; desktop/mobile structure is unchanged.
- Settings: white account, usage and status cards become coordinated graphite layers with readable metrics and restrained progress tracks.
- Homepage: the saturated teal river and green terrain become mineral-grey water and subdued stone/earth slopes. The bridge stays clearly distinct; headline, scene layout and CTAs retain their positions.
- Workspace: technical grid/axes retain their colors; interface chrome takes the shared graphite palette. The existing mobile desktop-required message remains.

## Validation

- `npx tsc --noEmit`: passed.
- `npm run build`: passed, including production TypeScript and static generation.
- Existing homepage responsive checks at 390px and 768px: 2 passed.
- Updated route/theme checks at 390px and 1440px: 2 passed, covering six routes and twelve screenshots. Graphite form foreground, focus and CTA hover check: 1 passed.
- No WebGL shader compilation errors were captured by the route checks.
- Targeted ESLint on the modified components and theme test: passed.
- `git diff --check`: passed, with Windows line-ending notices.
- Full lint retains three existing Next.js internal-navigation warnings, zero errors: `app/error.tsx:23`, `components/model-editor/FoundationSystemPanel.tsx:79`, `components/settings/AuthStatusCard.tsx:17`. These files were not changed by this refinement; the zero-warning policy makes full lint exit unsuccessfully.
- Measured contrast on the elevated surface: main text 10.78:1, secondary text 6.53:1, muted text 5.26:1 and sage detail text 4.89:1. Porcelain CTA text is 12.95:1. Strong input borders against the input background are 4.01:1. These are token-pair measurements, not a full accessibility certification.
- Desktop/mobile screenshots were inspected, including the final softened terrain, dashboard, login, settings and technical workspace. Comparison artifacts remain available in the prior theme directory.

## Limits

No engineering calculation, site analysis, model editing, authentication submission or database write was executed. Workspace preservation is supported by unchanged engineering source and visual inspection of the local grid/axis scene, not a complete engineering regression suite. External map tiles and status requests can finish after screenshot capture. No performance benchmark was run; the rendering-cost assessment is based on unchanged geometry/draw structure and reuse of the existing noise samples.

Review preview: `http://127.0.0.1:3012`. It uses the repository's existing local API proxy. The original preview process was left untouched. UI checks used installed Edge outside the sandbox because the bundled browser is unavailable.
