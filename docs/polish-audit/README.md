# StruvoCivil focused UI/UX refinement

Scope: public homepage, workflow, infrastructure explorer, technical answers and launch handoff. This is a refinement of the existing structure and ivory/ink/teal identity, not a new design. Screenshots were captured from the running local application on 27 October 2026. The browser viewport changed between some captures; images are qualitative evidence, not pixel-aligned comparisons.

## Findings and implemented adjustments

1. **Homepage — improved.** Small navigation and introductory labels weakened the hierarchy. Navigation is now 14px; the product label is 11px; body copy is 16px with 1.625 line height and a 420px measure. Hero spacing follows 24/32px intervals. The existing display heading and architectural model remain.
2. **Workflow — refined, limited visual verification.** Stage buttons now have 56px minimum height, a restrained hover surface and consistent 160ms transitions. Mobile stage controls receive a nearly opaque paper surface. Existing workflow behavior is covered by the passing component suite.
3. **Infrastructure explorer — improved and interaction checked.** Small controls floated directly on terrain. They now sit in one white 12px-radius card with 20px padding, 12px labels, 44px minimum targets and teal selected indicators. Road selection and Right-arrow navigation to Bridge were verified in the browser. Decorative component-list text was removed from this control card to reduce noise.
4. **Technical answers — improved and interaction checked.** The previous dark text glow and translucent answer surface competed with the terrain. The glow is removed, the answer card is 96% white, and its border uses the shared palette. A .618:1 column ratio gives approximately 38:62 of the available column width to introduction and answers, with a 6% gutter. This ratio is used where it helps the hierarchy, not imposed on every element. FAQ expansion was verified.
5. **Launch handoff — route checked.** The primary action still leads to login with the new-project return destination. Authenticated project workflows were outside this pass.

## Shared details

- Section spacing scales between 64px and 112px; cards use 16px mobile / 24px desktop interior spacing where appropriate.
- Main actions retain the existing teal, with 44–48px minimum heights and readable secondary links.
- Footer links have 44px targets and more bottom clearance for floating utilities.
- Reduced-motion mode disables homepage animation, transitions and smooth scrolling.
- Mobile rules stack the technical columns, increase the hero heading and left-align scene controls. A fresh mobile browser capture was not completed in this pass; mobile layout remains a follow-up verification item.
- The assistant still overlays a small area at the bottom right; no assistant behavior was changed.

## Evidence

See `01-home-before.png`, `01-home-after.png`, `02-explorer-before.png`, `02-explorer-after.png`, `03-technical-before.png` and `03-technical-after.png` in this folder.

## Validation

- 35 homepage/terrain/visibility/site geometry tests passed across four files.
- Homepage TypeScript configuration passed (`npx tsc --noEmit -p tsconfig.homepage.json --pretty false`).
- Browser checks: navigation anchors, FAQ expansion, system selection, keyboard tab switching, launch destination.
- This pass does not establish full-site accessibility, conversion performance, mobile visual acceptance, or authenticated backend/PDF correctness.

Preview: http://127.0.0.1:3047/

Start later: double-click `D:\layout project\start-ui-preview.bat`.
