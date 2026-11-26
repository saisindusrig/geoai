# Architectural Atlas — Home and Login

Implemented 30 October 2026. Preview: http://127.0.0.1:3047/

## Visual direction

Warm ivory, deep ink and mineral teal create a restrained architectural identity. The homepage combines large editorial typography with the existing live terrain scene, now framed as a spatial study. Infrastructure choices become a 3:2 card matrix; workflow controls become discrete stage cards. Technical answers use a quiet paper surface, and the final project entry is a dark illuminated panel.

Login shares the same palette and geometry. A 1.618:1 desktop grid gives the brand context approximately 61.8% of the column space and the form 38.2%, excluding the gutter. On mobile, the form comes first and the brand panel follows. The decorative terrain curves use the existing SVG.

## Concrete system

- Spacing: 8, 13, 21, 34 and 55px, with fluid outer gutters and section spacing.
- Shapes: 3:2 infrastructure cards; 34px outer cards; login uses 13px inner field radii plus 21px card inset. Large panels have a subtle top highlight and two diffuse shadow layers.
- Type: tightly tracked display headings, 14–16px body text with 1.65–1.7 line height, and quiet monospaced metadata. Introductory copy is kept to a narrow reading measure.
- Controls: 44–55px primary targets, 180ms cubic-bezier transitions, explicit keyboard focus and .98 press feedback. Reduced-motion rules remove decorative transitions and transforms.
- Mobile: workflow tabs precede the active stage card, infrastructure cards stay in two columns, technical answers stack, and the homepage Assistant launcher becomes a compact icon while retaining its accessible name.

## Source changes in this pass

- frontend/components/landing/HomePage.tsx: stylesheet import and an aria-hidden decorative model frame.
- frontend/components/landing/home-atlas.css: homepage presentation.
- frontend/app/login/LoginPageInner.tsx: stylesheet import and an aria-hidden brand signature.
- frontend/app/login/login-composition.css: login presentation.

No authentication handlers, props, state bindings, scene geometry, engineering math, backend code, API payloads, qualification files, compliance workflows or retained evidence assets were changed in this pass. Existing working-tree changes from other work were preserved.

## Validation

- 30 tests passed: HomePage (14), LoginPageInner (10), sceneVisibility (6).
- Targeted ESLint passed with zero warnings.
- Homepage TypeScript configuration passed.
- Browser verified homepage navigation, workflow stage switching, infrastructure arrow-key selection, FAQ expansion, launch-to-login handoff, password visibility and registration-mode switching.
- Desktop and 390px mobile screenshots reviewed. At 390px, the document and the measured workflow, infrastructure and FAQ panels had no horizontal overflow.
- No credentials were submitted and no live engineering calculation or provider request was initiated.
- A full application production build and full accessibility audit were not performed.

Screenshots in this folder: home-desktop.png, home-mobile.png, login-desktop.png, login-mobile.png, workflow-desktop.png, workflow-mobile.png, infrastructure-desktop.png and answers-desktop.png.
