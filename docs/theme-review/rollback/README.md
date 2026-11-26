# Original UI restored — visual rollback only

October 24, 2026. No deployment performed.

## Baseline and method

The exact pre-experiment source was recovered from Git commit **b559aa1a** (`Update GeoAI website without generated local artifacts`, October 24, 2026, 11:56:04 +0530). This is the checkout baseline that preceded the first Atmospheric Slate / Ocean Steel changes in this conversation.

Each affected file's working-tree diff was compared with that source. The visual/material experiment hunks were saved as an audit patch and reverse-applied only for the 12 reviewed files below. No repository reset, commit revert, branch rollback or blind checkout of mixed functional files was performed.

All 12 resulting files have the **same Git blob hashes as the baseline**. There is no remaining Git diff for these files. See [verification.json](verification.json) for per-file identities. This restores the original design rather than approximating its palette.

## Files restored by reversing experiment hunks

1. `frontend/app/globals.css` — original theme variables, text colors, backgrounds, gradients, borders, shadows, glass treatment, controls, states and shared styling.
2. `frontend/components/landing/engineering-home.css` — original homepage styling, accents and shading.
3. `frontend/components/landing/EngineeringTerrain.tsx` — original illustrative terrain shader colors/lighting, water/concrete material parameters and presentation. Removed experiment-only concrete grain, normal perturbation, contact shading and material resources. Original geometry/camera/animation code is intact.
4. `frontend/components/dashboard/dashboard-hub.css` — original dashboard/project-card styling and navigation states.
5. `frontend/components/ui/card.tsx` — removed the experiment's material class, retaining the original component structure and behavior.
6. `frontend/components/map/WorkspacePanels.module.css` — original workspace panel styles and states.
7. `frontend/app/icon.svg`
8. `frontend/public/brand/animated-dark.svg`
9. `frontend/public/brand/main-dark.svg`
10. `frontend/public/brand/secondary-dark.svg`
11. `frontend/public/brand/simplified-dark.svg`
12. `frontend/public/brand/submark-dark.svg` — original vector colors. Comparison confirmed that the SVG differences were color-only; StruvoCivil wording and vector geometry are unchanged.

## Selectively edited validation file

`frontend/e2e/theme-review.spec.ts` now checks the original foreground, CTA colors and hover state instead of experimental palette values. It captures registration as well as login, uses a separate rollback artifact directory, and adds 1280px homepage/dashboard captures for comparison with historical screenshots. Shader checks, keyboard focus verification and map-readiness waits remain.

No application functionality was reverted in this file.

## Useful changes preserved

- `frontend/components/map/MapView.tsx` retains the tile-readiness signal and its loading/idle handlers, unchanged by this rollback.
- Current authentication/session behavior, login configuration notices, routes, API code and preview configuration were not reverted.
- Current backend, engineering, geometry, project data and databases were not edited by this rollback. UI checks were read-only; no analysis, model edit or authentication submission was executed.
- Immediately after reverse-applying the visual patch, hashes of all 21 independently modified tracked files matched the pre-rollback snapshot. Some backend files subsequently changed externally while validation was running; those changes were left in place, not overwritten. The verification record notes this concurrent drift.
- Historical theme screenshots/reports remain as archived evidence and do not affect the website.

The saved audit patch and preservation snapshots are in `.cache/theme-rollback/`.

## Screenshot comparison

The historical pre-theme references were located and visually compared at the same 1280px viewport:

- Homepage: [pre-theme reference](../../release-phase-c/gate-2f/after-home-1280.png) · [restored](home-1280.png)
- Dashboard: [pre-theme reference](../../release-phase-c/gate-2f/after-dashboard-1280.png) · [restored](dashboard-1280.png)

The original near-black green backgrounds, lime accents, headline colors, navigation treatment, project-card framing and terrain presentation are restored. Dashboard project names/counts differ because current data is preserved; development indicators and timing-dependent rendering also prevent a claim of whole-page pixel equality. Exact visual source identity is established separately by Git blob verification.

Current desktop/mobile captures:

- Homepage: [1440px](home-1440.png) · [390px](home-390.png)
- Dashboard: [1440px](dashboard-1440.png) · [390px](dashboard-390.png)
- Login: [1440px](login-1440.png) · [390px](login-390.png)
- Registration: [1440px](registration-1440.png) · [390px](registration-390.png)
- Settings: [1440px](settings-1440.png) · [390px](settings-390.png)
- Analysis: [1440px](analysis-1440.png) · [390px](analysis-390.png)
- 3D workspace: [1440px](workspace-1440.png) · [390px](workspace-390.png)

The desktop workspace retains its existing grid/axes and editing UI; mobile retains the existing desktop-required screen. Analysis screenshots wait for complete map tiles. Historical screenshots for every current dynamic state are not available, so those checks use source identity plus current route inspection rather than fabricated reference images.

## Validation results

- `npx tsc --noEmit`: passed.
- `npm run build`: passed, including production TypeScript and static generation.
- Six UI checks: passed. These cover seven routes at 390px and 1440px, 1280px homepage/dashboard comparisons, original form focus/hover states, and the existing 390px/768px homepage responsive checks.
- No WebGL shader compilation errors were observed by the route checks.
- Map-imagery unit suite: 3 tests passed (existing Vitest configuration deprecation notice).
- Targeted ESLint on the adjusted test: passed.
- `git diff --check`: passed; Git reports Windows line-ending notices in unrelated working-tree changes.
- Full lint: unchanged failure from three existing Next.js internal-navigation warnings, zero errors: `app/error.tsx:23`, `components/model-editor/FoundationSystemPanel.tsx:79`, `components/settings/AuthStatusCard.tsx:17`. None was edited for this rollback.

Preview: `http://127.0.0.1:3012/`, using the existing local API proxy. Only the review preview was restarted; no automatic deployment was performed. The original design's accessibility/contrast choices were restored as-is, with no new design improvements.
