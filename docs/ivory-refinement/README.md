# StruvoCivil visual refinement — 27 October 2026

Homepage follow-up: replaced the dark olive scene with an ivory architectural scale model. Limestone terrain, quiet contour lines, pale concrete, ink steel and muted teal water now match the UI. Removed dark section overlays and restored ink headings. The presentation palette lives in `components/landing/scene-theme.ts`; terrain geometry, camera choreography, scene controls and rendering lifecycle remain unchanged. Updated `EngineeringTerrain.tsx`, `StructuralDetails.tsx` and `engineering-home.css`. All 35 homepage tests, scoped homepage TypeScript and targeted ESLint passed. Browser checks confirmed rendering without shader/page errors, responsive layouts and working infrastructure tabs. See `home-scale-model-1440.png`, `home-scale-model-390.png` and `home-scene-results.json`.

Implemented the Architectural Ivory + Deep Ink presentation in the existing application. Existing working-tree changes were retained. No backend, authentication logic, engineering formulas, geometry operations, revision evidence, or PDF-generation code was changed by this refinement.

## Presentation changes

- Central semantic tokens, light native controls, white surfaces, stone borders, restrained shadows, teal actions and selected controls.
- Dashboard retains its navigation and collection layout; project cards use 12 px corners, 24 px content padding and 17 px titles.
- Workspace controls and inspector surfaces use white, legible labels, distinct selected states and preserved action labels. Cesium and the local Three.js sandbox read the viewport background from the CSS token. No camera or geometry logic changed.
- Reports inherit white cards, clearer heading hierarchy, tabular numbers, existing right-aligned numeric cells, and explicit caution/status colors. Export scope and revision-source panels have white surfaces. Existing warning text and revision selection behavior remain intact.
- Shared chart colors and tooltips use semantic tokens. Analysis errors, scenario highlights, layer controls and the engineering dock no longer depend on dark-theme colors.
- Landing navigation/document surfaces use ivory/white; illustrative terrain remains dark with light text. Existing light-background logo assets preserve logo geometry.
- Reduced-motion support and 140/160/180/200 ms control/navigation/card/inspector timing tokens.

## Tokens

Defined in `frontend/app/globals.css`: background `#F5F3EE`, card `#FFFFFF`, foreground `#182D35`, primary `#26687A`, border `#D8DFDC`, secondary text `#586C75`, viewport `#1B3039`, success `#2B7054`, warning `#86610F`.

Type scale: 30/22/17/14/13/12 px. Spacing tokens: 4/8/12/16/20/24/32/40/48 px. Existing compact engineering layouts retain their local sizes where necessary.

Measured text contrast on white/ivory: ink 14.33/12.92, secondary 5.50/4.96, teal 6.28/5.66, success 5.92/5.34, warning 5.63/5.08. These token pairs meet AA normal-text contrast; this is not a claim of a complete accessibility audit. See `contrast.json`.

## Verification

- 87 existing tests passed across 12 files: EditorWorkflow, EditorSaveStatus, PropertiesPanel, NumberField, RevisionsPanel, RevisionReportExport, NewProjectDialog, report page, SceneLayersPanel, EngineeringDockPanel, dashboard page and RiskList.
- Targeted ESLint passed for changed TS/TSX presentation components. Additional lint passed for SandboxGrid, chart-theme and theme-review.
- Full TypeScript check ran. It remains blocked by two pre-existing errors at `components/ai/SiteAssistant.test.tsx:14` and `:16`: unsupported `exact` option for role queries. No errors remained in the changed implementation files.
- Fixture-only browser review covered home, login, dashboard, local sandbox, report and settings at 1600×900, 1440×900, 1280×800, 768×1024 and 390×844. No document horizontal overflow or page errors were observed. Dashboard card radius was asserted as 12 px. The existing desktop-required editor gate remains at unsupported widths.
- Nine sandbox browser checks passed: canvas rendering, placing a column, confirming width input, undo, redo, local save, orbit changing rendered output, valid JSON backup export, and rendering after reload. These used a fresh browser context and synthetic data only. See `sandbox-results.json`.
- Login focus displayed the teal focus shadow. This is a focused check, not comprehensive keyboard coverage.
- The existing live theme-review spec was updated to the new palette, but not run against a connected backend. Browser scripts intercepted every API request and blocked external requests; no production data was accessed.

## Screenshots

Current captures are `after-{home,login,dashboard,workspace,report,settings}-{width}.png` in this folder. `after-model-edit-1440.png` shows a synthetic placed component. `visual-results.json` and `home-results.json` record the checks.

Historical before captures are in `../theme-review/rollback/`, including dashboard-1440.png, login-1440.png and workspace-1440.png. They predate this task and are reference images, not an identical-fixture before/after comparison. The live preview previously used for before capture was unavailable.

The last screenshot refresh (resetting restored homepage scroll) could not run because automatic approval review reached a usage limit. The last white-background refinement of report scope panels is not reflected in the saved report screenshots. All prior captures remain available.

## Files modified by this task

- `frontend/app/globals.css`
- `frontend/components/ThemeProvider.tsx`
- `frontend/components/dashboard/dashboard-hub.css`
- `frontend/components/map/WorkspacePanels.module.css`
- `frontend/components/map/CesiumView.tsx` (viewport background expression only)
- `frontend/components/sandbox/SandboxGrid.tsx` (background color only)
- `frontend/components/ui/{button,card,glass-card}.tsx`
- `frontend/components/brand/BrandLogo.tsx`
- `frontend/components/landing/BrandWordmark.tsx`
- `frontend/components/landing/engineering-home.css`
- `frontend/components/layout/{BottomSummaryBar,SidebarStatusCard,DrawingToolsToolbar}.tsx`
- `frontend/components/model-editor/SceneLayersPanel.tsx` (surface classes only)
- `frontend/components/project-results/ProjectResultShell.tsx`
- `frontend/app/projects/[id]/analysis/AnalysisPageClient.tsx` (status classes only)
- `frontend/app/projects/[id]/scenarios/page.tsx` (highlight class only)
- `frontend/lib/chart-theme.ts`
- `frontend/e2e/theme-review.spec.ts`
- This folder: review scripts, screenshots, synthetic backup and verification records.

## Remaining limits

Connected Cesium projects, live engineering calculations, every analysis/estimation/timeline screen, real PDF delivery and GPU performance were not comprehensively retested. The tests above support preservation of the exercised workflows, not a blanket no-regression claim. Small inherited metadata remains in dense engineering controls; some historic CSS rules remain overridden by semantic presentation rules. No dependencies were added, no production service was restarted, and no commit or deployment was made.
