# StruvoCivil Assistant refinement — 28 October 2026

Implemented in components/ai/SiteAssistant.tsx and its scoped site-assistant.css. Removed two Assistant selectors from the shared forced-primary-color rule, which previously painted disabled Send buttons as active. Existing request, streaming, model choice, preview, approval, history and context bindings remain in place.

## Audit and adjustments across the 14 pillars

1. **Spacing and grid:** replaced 10/18/22px mixtures with 8/12/16/24/32px intervals. Header, status and conversation share a 24px desktop inset. Conversation retains flexible space; controls remain anchored.
2. **Concentric radii:** composer uses a 16px outer radius, 8px inset and 8px inner input/button radius. These values are linked through CSS variables. Panel radius is 20px; inset notices are 12px.
3. **Typography:** 14px conversation copy with 1.625 line height; 16px panel title; fluid 22–26px empty-state title; 12px supporting labels. Prose is capped at 70ch; narrow panels naturally use shorter lines. Mobile textarea uses 16px text to avoid input zoom.
4. **Optical alignment:** centered 18–20px icons, a 36px brand tile, consistent icon/text gaps and vertically aligned Send label/arrow. Status/availability labels share an optical left edge.
5. **Color and contrast:** ivory secondary surfaces, ink content and teal actions; muted warning/error surfaces preserve their meanings. Computed WCAG contrast: ink/white 14.33:1 (AAA), muted/white 5.50:1 (AA), white/teal 6.28:1 (AA), warning/tint 5.00:1 (AA), error/tint 5.39:1 (AA). No claim of blanket AAA compliance is made.
6. **Depth:** two diffused shadow layers and an inner top highlight replace the heavy shadow. Opaque reading surfaces maintain contrast over the 3D view.
7. **Interaction matrix:** default, hover, focus-visible, .98 press, disabled, loading, error and completion states are styled. Disabled Send uses a neutral surface and readable muted text. Existing send/stop/retry gating is preserved.
8. **Motion:** 160ms cubic-bezier control transitions and 200ms panel entrance. Busy indicators and history skeleton communicate work. Reduced-motion mode disables these effects.
9. **Ergonomics:** buttons, disclosures, selects and message actions have 44px minimum height. Header icon buttons are 44px square. Inline prose links retain text flow; the narrow resize separator retains keyboard operation rather than overlaying a large hit box on conversation content.
10. **Inputs:** integrated composer focus ring, clear placeholder, near-limit character count, linked explanatory text and stable action placement. Drafts remain editable when inference is unavailable, matching existing behavior.
11. **Icons:** consistent Lucide stroke treatment, 18px controls, 20px brand symbol and decorative icons hidden from assistive technology.
12. **Edge states:** pending history shows an announced loading state instead of prematurely showing empty conversation copy. Long text wraps, evidence scrolls, and Details has a bounded scroll region. Unavailable inference remains explicit.
13. **Hierarchy:** Send is the single colored action when enabled; secondary controls recede. Status bands are consolidated. The repeated brand name was removed from the empty-state heading.
14. **Minimalism:** fewer divider lines, integrated composer/footer and compact operational Details. Evidence remains collapsed by default.

## Validation

- 29 tests passed across SiteAssistant, AssistantMarkdown, assistant presentation and transport suites. Added a regression check for pending history, composer focus and focus restoration after Escape.
- Targeted ESLint passes with zero warnings. tsconfig.ai-workflow.json TypeScript validation passes; corrected two existing unsupported test-query options while preserving exact accessible-name matching.
- Browser verified expanded/compact panel, Details disclosure, keyboard resizing and Escape focus return.
- 390 × 844 panel measurements showed no internal horizontal overflow, 44px Send target and panel bottom within viewport. Short-screen Details scrolling was also refined to keep the composer reachable.
- The current local backend reports inference disabled pending activation. No AI request, spending activation, model edit, Apply or Save was performed. Live response streaming was covered by existing tests, not exercised against a provider.
- No full application build or complete accessibility audit was performed.

Evidence: assistant-before.png, assistant-after.png and assistant-mobile.png. Before/after comparison uses the current unavailable/empty conversation state.
