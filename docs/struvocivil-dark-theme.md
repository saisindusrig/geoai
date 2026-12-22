# StruvoCivil dark theme

StruvoCivil will follow the device’s light or dark appearance everywhere except the landing and marketing pages. Those pages will keep their current design in both modes.

## In scope

- Match the device on first load and when its appearance changes while the app is open. No separate app preference is needed.
- Apply this behavior to sign-in, registration, password recovery and public utilities.
- Cover the dashboard, projects, Assistant, engineering tools, viewer controls, reports, settings and administration.
- Use a full dark workspace when the device is dark. Change panels, toolbars, 2D drawing backgrounds and 3D environments together. Return to the light workspace when the device switches back.
- Keep a temporary white-sheet preview in the 2D editor. Only the sheet changes appearance during preview.
- Preserve material colors, map imagery and white print output. Keep engineering results, warning colors and selections easy to distinguish in both modes.

## Out of scope

- Keep the [home and landing page](../frontend/app/page.tsx) and marketing pages unchanged, including their navigation, footer and other shared sections when shown there.

## Proposed page boundaries

Treat [About](../frontend/app/about/page.tsx) as marketing. Let [Help](../frontend/app/help/page.tsx) and [Privacy](../frontend/app/privacy/page.tsx) follow the device because they provide support and policy information. Links in the landing page footer keep their current appearance.

Choose the theme by page, regardless of sign-in status. The [public page list](../frontend/lib/auth-routes.ts) includes sign-in, which should follow the device.

## Graphite and teal

**Use neutral graphite surfaces and StruvoCivil’s existing teal.** Keep the current white and teal design in light mode. The proposed shades below show how the same brand colors can work on a dark background. The drawing and layout are illustrative.

![Graphite drawing workspace with a teal button and a lighter teal selection](./struvocivil-dark-theme/graphite-teal.png)

| Use | Proposed colors |
| --- | --- |
| Workspace, drawing and model backgrounds | Graphite `#18191C` |
| Panels, menus and dialogs | Charcoal `#25272B` |
| Main text and secondary labels | `#F1F2F4` and `#B8C0CC` |
| Main buttons | [Current teal](../frontend/app/globals.css) `#0F766E` with white `#FFFFFF` text and a light teal outline |
| Links, focus rings, selected lines and handles | [Assistant’s lighter teal](../frontend/components/ai/site-assistant.css) `#75D4C5` |
| Active tools | Light teal text on `#1D4140` |

White text on the current teal button has a contrast ratio of 5.47 to 1. Against charcoal, dark teal gives 2.73 to 1 and light teal gives 8.53 to 1. These figures compare solid colors only. Check the rendered controls, fine lines and focus outlines in the app.

Keep warning and engineering colors distinct from teal selections. Use labels or icons alongside status colors. [Editable preview](./struvocivil-dark-theme/graphite-teal.svg) · [Earlier palette comparison](./struvocivil-dark-theme/palettes.png)

## Proposed behavior and checks

On a device in dark mode, opening the home page keeps its current design. Opening sign-in or a project then shows dark controls. Switching the device to light mode updates the controls without a reload. Returning home restores the original design.

### Startup and navigation

- The [theme provider](../frontend/components/ThemeProvider.tsx) currently forces light mode. Check first load, refresh, back and forward navigation, sign-in and sign-out with the device set opposite to an old saved preference. The device should win without flashing the wrong theme.
- Check the installed desktop app separately. Its [build script](../desktop/scripts/build-workspace.cjs) looks for the current theme wrapper to authorize the startup script. Preserve this behavior and verify the [desktop dashboard](../desktop/shell/main.cjs) opens correctly in both modes. Check the first app screen separately from the [installed web app’s splash screen](../frontend/app/manifest.ts).
- Extend the [theme tests](../frontend/e2e/theme-review.spec.ts) and [Assistant tests](../frontend/e2e/assistant-chat-refresh.spec.ts) to simulate actual device preferences. Compare screenshots in both modes, including Home and About. On narrow screens, verify the [Desktop Required message](../frontend/components/layout/DesktopWorkspaceGate.tsx) and return link. Test editing on supported desktop screens.

### Controls, charts and messages

- Separate dark teal button fills from light teal text, keyboard focus and chart marks. The [shared styles](../frontend/app/globals.css) and [chart colors](../frontend/lib/chart-theme.ts) currently reuse the same primary color. Check cost bars, elevation labels, legends and tooltips. Keep the landing page buttons unchanged.
- Check [sign-in](../frontend/app/login/login.css), autofill, dropdowns and [workspace inputs](../frontend/components/map/WorkspacePanels.module.css) in both modes. Check hover, focus, selection, disabled and error states. Verify keyboard focus stays visible when the system theme changes.
- Switch themes while a [floating menu](../frontend/components/layout/DrawingToolsToolbar.tsx), dialog, [notification](../frontend/components/ui/toaster.tsx) or Assistant panel is open. Check loading, empty, error and missing-page screens, including the [shared logo](../frontend/components/brand/BrandLogo.tsx). Keep text legible and preserve the current task.

### Drawing and model views

- Connect the [drawing editor](../frontend/components/viewport/Studio2DWorkbench.tsx) to the same device setting as its toolbar. Adapt its existing dark drawing colors to the chosen palette. Verify that lines, dimensions, grids and selected objects stay visible when the theme changes.
- Check the [alternate drawing viewer](../frontend/components/viewport/arch-cad/CadCraftWasmPane.tsx) separately. It uses fixed colors and currently redraws when the document changes. Both viewers should update without requiring an edit or resetting the camera, undo history or draft.
- Update the [3D viewer](../frontend/components/viewport/PrecisionCadViewport.tsx) background, edges and labels together. The hidden-line view currently uses white for both the background and model faces. Check that shape outlines remain clear without changing stored materials, geometry or analysis data.
- Switch themes with a project open. Verify that the view, selections and unsaved edits remain in place. Include a drawing with custom black strokes because the [drawing renderer](../frontend/components/viewport/arch-cad/Arch2DCanvasEngine.ts) can use saved colors directly. Improve screen contrast without changing saved colors.
- Compare the same sheet in print preview and PDF from both themes. Verify white sheets and legible dark lines. The [print styles](../frontend/app/globals.css) change the page background but cannot recolor pixels already drawn on a canvas. Keep [report preview controls](../frontend/components/project-results/ProtectedPdfPreview.tsx) themed and preserve document contents, uploaded drawings and map imagery.

### Temporary white-sheet preview

Use the existing [2D status bar control](../frontend/components/viewport/arch-cad/Arch2DStatusBar.tsx) to show white paper with legible linework. The surrounding canvas and tools continue to follow the device. In dark mode they stay graphite. The proposed labels and sample drawing below illustrate the change.

![The same drawing in dark mode and in white-sheet preview, with graphite controls in both views](./struvocivil-dark-theme/sheet-preview.png)

Closing the preview restores the device’s current appearance, even if it changed during preview. Leaving the editor clears the preview. Keep this choice local to the view. Opening or closing it must preserve zoom, position, selection, undo history and unsaved work.

Extend the [drawing test](../frontend/components/viewport/arch-cad/Arch2DWorkbench.test.tsx) to cover opening, closing, switching the system theme and reopening the editor. Verify that preview leaves the saved drawing, print settings and exported output unchanged. [Editable preview](./struvocivil-dark-theme/sheet-preview.svg)


