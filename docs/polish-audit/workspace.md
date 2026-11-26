# Workspace UI refinement — 27 October 2026

Reviewed project 808 in the running desktop application, including the collapsed and expanded Layers inspector and a 1280 × 800 viewport. The project currently reports no editable model document. No geometry was created, edited, saved or deleted.

## Adjustments

- Header: 64px height, 20px project title and single-line actions. This resolves the oversized project name and wrapped New concept label.
- Workflow: 12px labels, 36px controls, 8px gaps and shared teal active states.
- Tool rail: consistent white surface, 12px outer radius, 6px controls, 4/8px rhythm and clear selected/disabled states. Replaced inherited dark button fills.
- Camera/navigation controls: matching white cards, 12px labels and 32px targets; moved navigation above presentation controls with clear spacing.
- Coordinates: moved from bottom center to top left beside the tool rail, preventing overlap with the enlarged presentation panel when the inspector is open.
- Inspector: shared palette, clearer selected tabs, 13px field scale, 36px input targets and additional bottom clearance for floating utilities.
- Dock: consistent spacing and slightly larger labels.
- Removed a self-referencing workspace muted-color variable and restored the shared border palette.
- Restrained 140–160ms control feedback; reduced-motion mode disables workspace transitions/animations. Canvas and inspector widths remain user-resizable. A fixed golden-ratio division would sacrifice useful drawing space, so this pass uses content-driven proportions and an 8px spacing rhythm.

## Validation and limits

- 23 checks passed across tool rail, mouse controls, desktop gate and site-data panel tests.
- Two scene-panel tests failed in unchanged SunStudyControls.tsx: the test viewer has no canvas, but code reads viewer.canvas.dataset.graphicsQuality.
- Targeted MapViewerArea lint and whitespace checks passed. WorkspacePageClient lint reports an existing ref write during render at currentManualProject.current; this pass only adds its stylesheet import.
- Browser verified Layers open/close and selected state, control visibility, and coordinate positioning. The 1280px document measured 1274px wide with no horizontal document overflow.
- Existing desktop gate remains in place. No claim is made for mobile editing or live solver/model-save verification.

Evidence: workspace-before.png, workspace-after.png, workspace-layers-before.png, workspace-layers-after.png, workspace-1280.png.
