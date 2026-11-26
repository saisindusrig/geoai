# StruvoCivil Atmospheric Slate / Ocean Steel refinement

Historical theme report. All theme experiments have been visually rolled back; see [Original UI restoration](rollback/README.md).

The targeted [final polish review](final-polish/README.md) records the latest material, hierarchy and map-capture changes.

Implemented October 24, 2026. Local source changes only; no deployment performed.

## Visual changes

- One central semantic palette in `frontend/app/globals.css`, exposed through the existing Tailwind v4 `@theme inline` configuration. Removed the conflicting late root palette.
- Slate backgrounds (#131C23), secondary surfaces (#17232B), cards (#1D2A34), elevated surfaces (#263640), steel accents (#8FB8C3), and restrained hover/pressed colors.
- Atmospheric page gradient, softer shadows, visible dividers, readable input placeholders, and consistent keyboard focus indicators.
- Homepage and dashboard legacy colors now reference shared tokens, including alpha colors through CSS color-mix. Existing type scale, spacing, responsive rules, and compositions are retained.
- Dashboard cards and toolbars have subtle surface separation; selected navigation uses a soft steel fill.
- Floating workspace panels use the shared palette, with semantic success badges. Shared glass surfaces have zero blur; the homepage FAQ panel no longer blurs the scene.
- Existing dark SVG brand assets and favicon retain their geometry with matching steel colors.
- Engineering map overlay token values are explicitly retained independently of the new UI palette. No rendering, geometry, imagery, provider, calculation, backend, or interaction code was changed.

## Changed implementation files

1. `frontend/app/globals.css` — semantic tokens, shared chrome, controls, tables, authentication surfaces, and assistant colors.
2. `frontend/components/landing/engineering-home.css` — homepage surfaces, text, CTA, decorative UI, and selected states.
3. `frontend/components/dashboard/dashboard-hub.css` — dashboard token overrides, cards, chrome, navigation, and dropdown colors.
4. `frontend/components/map/WorkspacePanels.module.css` — floating inspector/panel colors, selection, focus, button states, and success badges.
5. `frontend/app/icon.svg` — favicon colors.
6. `frontend/public/brand/animated-dark.svg` — dark vector logo colors.
7. `frontend/public/brand/main-dark.svg` — dark vector logo colors.
8. `frontend/public/brand/secondary-dark.svg` — dark vector logo colors.
9. `frontend/public/brand/simplified-dark.svg` — dark vector logo colors.
10. `frontend/public/brand/submark-dark.svg` — dark vector logo colors.
11. `frontend/e2e/theme-review.spec.ts` — read-only route/theme smoke checks and screenshot capture at 390px and 1440px.

## Validation

- `npx tsc --noEmit`: passed.
- `npm run build`: passed, including production TypeScript checking and static generation.
- `git diff --check`: passed (Git reports Windows line-ending conversion notices).
- `npm run lint`: blocked by three existing warnings, zero errors: `app/error.tsx:23`, `components/model-editor/FoundationSystemPanel.tsx:79`, and `components/settings/AuthStatusCard.tsx:17`. All are Next.js internal-navigation warnings; these files were not changed.
- Existing homepage responsive tests at 390px and 768px: 2 passed.
- New theme smoke checks at 390px and 1440px across home, login, dashboard, settings, local workspace, and analysis: 2 passed, covering 12 route/viewport combinations. Installed Edge was used because the bundled Playwright Chromium executable was absent and sandboxed Edge startup failed.
- Desktop homepage, dashboard, and local 3D sandbox inspected in the browser. Mobile screenshots inspected for homepage, dashboard, and the preserved desktop-only workspace message; authentication, settings, and analysis screenshots also captured.
- Measured text contrast: primary-button text 8.06:1; main text on elevated surfaces 10.64:1; secondary text on elevated surfaces 6.19:1; muted text on cards 4.61:1. Muted text on the lightest elevated surface is 3.92:1, so essential copy should use the secondary/foreground tokens there. This is not a full accessibility certification.
- Map imagery loading and engineering analysis execution were not validated; the analysis screenshot shows interface chrome and the existing not-run state. No analysis was started and no project data was changed.
- Existing unrelated authentication, API, configuration, and preview changes in the checkout were preserved.

## Review artifacts added

- `docs/theme-review/README.md` (this report)
- `docs/theme-review/home-390.png`
- `docs/theme-review/home-1440.png`
- `docs/theme-review/login-390.png`
- `docs/theme-review/login-1440.png`
- `docs/theme-review/dashboard-390.png`
- `docs/theme-review/dashboard-1440.png`
- `docs/theme-review/settings-390.png`
- `docs/theme-review/settings-1440.png`
- `docs/theme-review/workspace-390.png`
- `docs/theme-review/workspace-1440.png`
- `docs/theme-review/analysis-390.png`
- `docs/theme-review/analysis-1440.png`

The existing homepage tests also generated ignored `frontend/test-results/homepage-390.png` and `homepage-768.png`.
