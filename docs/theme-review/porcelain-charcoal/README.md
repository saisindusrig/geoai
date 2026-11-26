# StruvoCivil — Porcelain & Charcoal

Historical comparison report. Superseded by [Textured Graphite & Soft Stone](../textured-graphite/README.md).

Implemented October 24, 2026. This is the current theme, superseding the slate and warm-graphite explorations. Source changes are local; no deployment was performed.

## Visual result

- Charcoal shells, sidebars, toolbars, inspector panels, assistant surfaces, and map controls frame warm porcelain project cards, shared data/settings cards, and the authentication form.
- The central CSS palette defines both dark and light material systems. A reusable `material-porcelain` scope selects readable ink, borders, inputs, button states, and semantic badges for light content. The existing shared Card component uses that scope; dashboard project cards and the login panel reuse it without changing their structure.
- Porcelain cards have faint vertical shading, thin stone borders, delicate inner highlights, and neutral shadows. Project cards have distinct hover boundaries; selected navigation remains restrained sage.
- Light forms use dark primary buttons. Dark chrome and the homepage use porcelain buttons with dark text. Brass is reserved for small details such as the login panel's top rule.
- The homepage keeps its composition, typography, CTA placement, coordinate annotations, technical linework, and terrain scene. Reduced presentation shading and slightly brighter marketing-scene lights improve bridge visibility. Model materials, geometry, animation logic, and engineering workspace rendering are unchanged.
- Technical canvases are excluded from the porcelain material scope. The local 3D grid, coordinate axes, satellite imagery, engineering overlays, map providers, and editing logic retain their existing behavior.
- No layout dimensions, spacing systems, type families, authentication logic, APIs, calculations, databases, or project data were changed. Existing unrelated checkout changes were preserved.

## Implementation files

- `frontend/app/globals.css` — central dark/light primitives, material scopes, surface shading, shared controls, focus indicators, and authentication styling.
- `frontend/components/ui/card.tsx` — reuse the porcelain material scope in shared cards, preserving props and structure.
- `frontend/components/dashboard/dashboard-hub.css` — porcelain project cards, stone borders, context-specific text, hover and selected states.
- `frontend/components/landing/engineering-home.css` — porcelain CTAs, warm-white headline, restrained accents, and presentation shading.
- `frontend/components/landing/EngineeringTerrain.tsx` — marketing-scene ambient/directional lighting only.
- `frontend/components/map/WorkspacePanels.module.css` — retained shared-token chrome, focus and panel elevation refinements from the preceding visual pass; no viewport changes.
- `frontend/app/icon.svg` — favicon palette, unchanged geometry.
- `frontend/public/brand/animated-dark.svg`
- `frontend/public/brand/main-dark.svg`
- `frontend/public/brand/secondary-dark.svg`
- `frontend/public/brand/simplified-dark.svg`
- `frontend/public/brand/submark-dark.svg` — the five dark logo variants use the current dark-text/sage palette with unchanged vector geometry.
- `frontend/e2e/theme-review.spec.ts` — six-route desktop/mobile screenshot coverage and a non-submitting form focus/hover check.

## Validation

- TypeScript (`npx tsc --noEmit`): passed.
- Production build (`npm run build`), including TypeScript and static generation: passed.
- Existing homepage responsive checks at 390px and 768px: passed.
- Theme route checks at 390px and 1440px: passed across homepage, login, dashboard, settings, local workspace, and analysis.
- Porcelain form input color/focus and dark-button hover check: passed; no form was submitted.
- Targeted lint on the modified TypeScript components and theme test: passed.
- Full lint: three pre-existing Next.js navigation warnings, zero errors, in `app/error.tsx:23`, `components/model-editor/FoundationSystemPanel.tsx:79`, and `components/settings/AuthStatusCard.tsx:17`. These files were not edited for the theme. The repository's zero-warning policy makes the full lint command fail.
- `git diff --check`: passed, with Windows line-ending conversion notices.
- Text contrast measurements: primary light-surface ink 15.84:1, secondary light-surface ink 7.84:1, readable muted ink on secondary porcelain 4.66:1, porcelain CTA text 14.29:1, dark-button text 13.10:1, secondary dark-surface text 7.57:1. Focus sage on secondary porcelain is 5.09:1; strong input borders on that surface are 3.35:1. The specified lighter muted-light primitive remains available for nonessential decoration, while small readable copy uses the darker semantic token.
- Desktop and mobile screenshots were visually inspected. The 390px workspace preserves the existing desktop-required screen. The desktop workspace retains its dark grid and axis colors. Satellite imagery rendered in the analysis capture without a theme filter; external tile loading can still vary. No site analysis or project editing was executed.

## Screenshots

Each route has a 390px and 1440px capture in this directory:

- `home-390.png`, `home-1440.png`
- `login-390.png`, `login-1440.png`
- `dashboard-390.png`, `dashboard-1440.png`
- `settings-390.png`, `settings-1440.png`
- `workspace-390.png`, `workspace-1440.png`
- `analysis-390.png`, `analysis-1440.png`

Earlier slate captures remain in the parent directory; the interrupted graphite pass has its before/after captures under `../warm-graphite/`. Those are historical artifacts, not the current theme.

The review preview runs at `http://127.0.0.1:3012` using the repository's existing local API proxy configuration. The original preview process was left untouched. Installed Edge was used for UI tests; the bundled Playwright browser was unavailable. The isolated preview was restarted when its development cache served stale CSS.
