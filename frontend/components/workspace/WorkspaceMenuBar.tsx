"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";

import type { EditableModelEditor } from "@/hooks/useEditableModelEditor";
import { downloadFile } from "@/lib/download";
import { cn } from "@/lib/utils";
import { useProjectStore } from "@/stores/projectStore";

interface WorkspaceMenuBarProps {
  projectId: number;
  editor: EditableModelEditor;
  canSave: boolean;
  onSave: () => void;
  hasBoundary: boolean;
  hasAlignment: boolean;
  hasModel: boolean;
}

type MenuId = "file" | "edit" | "site" | "view" | "simulate" | "inspect" | "help";

interface MenuItem {
  id: string;
  label: string;
  shortcut?: string;
  disabled?: boolean;
  checked?: boolean;
  separatorBefore?: boolean;
  onSelect: () => void;
}

export default function WorkspaceMenuBar({
  projectId,
  editor,
  canSave,
  onSave,
  hasBoundary,
  hasAlignment,
  hasModel,
}: WorkspaceMenuBarProps) {
  const router = useRouter();
  const [openMenu, setOpenMenu] = useState<MenuId | null>(null);
  const barRef = useRef<HTMLDivElement | null>(null);

  const activeTool = useProjectStore((s) => s.activeTool);
  const activateTool = useProjectStore((s) => s.activateTool);
  const groundOpacity = useProjectStore((s) => s.groundOpacity);
  const setGroundOpacity = useProjectStore((s) => s.setGroundOpacity);
  const simMode = useProjectStore((s) => s.simMode);
  const setSimMode = useProjectStore((s) => s.setSimMode);
  const resetSimulation = useProjectStore((s) => s.resetSimulation);
  const floodEnabled = useProjectStore((s) => s.floodEnabled);
  const setFloodEnabled = useProjectStore((s) => s.setFloodEnabled);
  const gradingPreviewEnabled = useProjectStore((s) => s.gradingPreviewEnabled);
  const setGradingPreviewEnabled = useProjectStore((s) => s.setGradingPreviewEnabled);
  const spatialHazardsEnabled = useProjectStore((s) => s.spatialHazardsEnabled);
  const setSpatialHazardsEnabled = useProjectStore((s) => s.setSpatialHazardsEnabled);
  const vectorTilesEnabled = useProjectStore((s) => s.vectorTilesEnabled);
  const setVectorTilesEnabled = useProjectStore((s) => s.setVectorTilesEnabled);
  const siteHistoryUndo = useProjectStore((s) => s.siteHistoryUndo);
  const siteHistoryRedo = useProjectStore((s) => s.siteHistoryRedo);
  const undoSiteGeometry = useProjectStore((s) => s.undoSiteGeometry);
  const redoSiteGeometry = useProjectStore((s) => s.redoSiteGeometry);

  useEffect(() => {
    if (!openMenu) return;
    const onPointerDown = (e: PointerEvent) => {
      if (barRef.current && !barRef.current.contains(e.target as Node)) {
        setOpenMenu(null);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpenMenu(null);
    };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [openMenu]);

  const [presentationView, setPresentationView] = useState<"site" | "model">("site");
  useEffect(() => {
    const onPresentation = (event: Event) => {
      setPresentationView((event as CustomEvent<string>).detail === "model" ? "model" : "site");
    };
    window.addEventListener("geoai:presentation-view", onPresentation);
    return () => window.removeEventListener("geoai:presentation-view", onPresentation);
  }, []);

  const hasSelection = editor.selectedIds.length > 0;
  const canUndo = editor.canUndo || siteHistoryUndo.length > 0;
  const canRedo = editor.canRedo || siteHistoryRedo.length > 0;

  const menus: Array<{ id: MenuId; label: string; items: MenuItem[] }> = [
    {
      id: "file",
      label: "File",
      items: [
        {
          id: "save",
          label: "Save Changes",
          shortcut: "Ctrl+S",
          disabled: !canSave || editor.saving,
          onSelect: onSave,
        },
        {
          id: "export-glb",
          label: "Export 3D Model (.glb)",
          disabled: !editor.baseRevision,
          separatorBefore: true,
          onSelect: () => {
            const rev = editor.baseRevision ? `?revision_id=${editor.baseRevision.id}` : "";
            void downloadFile(
              `/api/projects/${projectId}/exports/model.glb${rev}`,
              `project-${projectId}-model.glb`,
            );
          },
        },
        {
          id: "export-ifc",
          label: "Export BIM (.ifc)",
          disabled: !editor.baseRevision,
          onSelect: () => {
            const rev = editor.baseRevision ? `?revision_id=${editor.baseRevision.id}` : "";
            void downloadFile(
              `/api/projects/${projectId}/exports/model.ifc${rev}`,
              `project-${projectId}-model.ifc`,
            );
          },
        },
        {
          id: "reports",
          label: "Reports & Export Center",
          onSelect: () => router.push(`/projects/${projectId}/report`),
        },
        {
          id: "dashboard",
          label: "Back to Projects",
          separatorBefore: true,
          onSelect: () => router.push("/dashboard"),
        },
      ],
    },
    {
      id: "edit",
      label: "Edit",
      items: [
        {
          id: "undo",
          label: "Undo",
          shortcut: "Ctrl+Z",
          disabled: !canUndo,
          onSelect: () => {
            if (editor.canUndo) editor.undo();
            else if (siteHistoryUndo.length > 0) undoSiteGeometry();
          },
        },
        {
          id: "redo",
          label: "Redo",
          shortcut: "Ctrl+Y",
          disabled: !canRedo,
          onSelect: () => {
            if (editor.canRedo) editor.redo();
            else if (siteHistoryRedo.length > 0) redoSiteGeometry();
          },
        },
        {
          id: "tool-select",
          label: "Select Object",
          shortcut: "V",
          checked: editor.tool === "select" && activeTool === "select",
          separatorBefore: true,
          onSelect: () => {
            activateTool("select");
            editor.setTool("select");
          },
        },
        {
          id: "tool-move",
          label: "Move Selection",
          shortcut: "G",
          disabled: !hasSelection,
          checked: editor.tool === "translate",
          onSelect: () => editor.setTool("translate"),
        },
        {
          id: "tool-rotate",
          label: "Rotate Selection",
          shortcut: "R",
          disabled: !hasSelection,
          checked: editor.tool === "rotate",
          onSelect: () => editor.setTool("rotate"),
        },
        {
          id: "tool-scale",
          label: "Scale Selection",
          shortcut: "S",
          disabled: !hasSelection,
          checked: editor.tool === "scale",
          onSelect: () => editor.setTool("scale"),
        },
        {
          id: "duplicate",
          label: "Duplicate Selected",
          disabled: !hasSelection,
          separatorBefore: true,
          onSelect: () => editor.duplicateSelected(),
        },
        {
          id: "delete",
          label: "Delete Selected",
          disabled: !hasSelection,
          onSelect: () => editor.deleteSelected(),
        },
      ],
    },
    {
      id: "site",
      label: "Site",
      items: [
        {
          id: "search-place",
          label: "Search Places / Coordinates",
          onSelect: () => window.dispatchEvent(new CustomEvent("geoai:open-location-search")),
        },
        {
          id: "draw-rect",
          label: "Draw Rectangular Boundary",
          checked: activeTool === "draw-rectangle",
          separatorBefore: true,
          onSelect: () => activateTool("draw-rectangle"),
        },
        {
          id: "draw-poly",
          label: "Draw Polygon Boundary",
          checked: activeTool === "draw-polygon",
          onSelect: () => activateTool("draw-polygon"),
        },
        {
          id: "edit-boundary",
          label: "Edit Site Boundary",
          disabled: !hasBoundary,
          checked: activeTool === "edit-boundary",
          onSelect: () => activateTool("edit-boundary"),
        },
        {
          id: "draw-line",
          label: "Draw Alignment Centerline",
          checked: activeTool === "draw-line",
          separatorBefore: true,
          onSelect: () => activateTool("draw-line"),
        },
        {
          id: "edit-alignment",
          label: "Edit Alignment",
          disabled: !hasAlignment,
          checked: activeTool === "edit-alignment",
          onSelect: () => activateTool("edit-alignment"),
        },
        {
          id: "site-data",
          label: "Site Evidence & Survey Data",
          separatorBefore: true,
          onSelect: () => window.dispatchEvent(new CustomEvent("geoai:open-site-data")),
        },
      ],
    },
    {
      id: "view",
      label: "View",
      items: [
        {
          id: "fit-all",
          label: "Fit Entire Model",
          shortcut: "Home",
          onSelect: () => window.dispatchEvent(new CustomEvent("geoai:fit-project")),
        },
        {
          id: "focus-selected",
          label: "Focus Selected",
          shortcut: "F",
          disabled: !hasSelection,
          onSelect: () =>
            window.dispatchEvent(
              new CustomEvent("geoai:locate-component", { detail: editor.selectedIds[0] }),
            ),
        },
        {
          id: "site-view",
          label: "Site & Earth View",
          checked: presentationView === "site",
          separatorBefore: true,
          onSelect: () =>
            window.dispatchEvent(new CustomEvent("geoai:presentation", { detail: "site" })),
        },
        {
          id: "model-view",
          label: "Isolated 3D Model View",
          checked: presentationView === "model",
          disabled: !hasModel,
          onSelect: () =>
            window.dispatchEvent(new CustomEvent("geoai:presentation", { detail: "model" })),
        },
        {
          id: "sun-study",
          label: "Scene & Sunlight Study",
          separatorBefore: true,
          onSelect: () => window.dispatchEvent(new CustomEvent("geoai:open-scene-controls")),
        },
        {
          id: "subsurface",
          label: "Inspect Piles / Subsurface",
          checked: groundOpacity < 0.999,
          onSelect: () => setGroundOpacity(groundOpacity < 0.999 ? 1.0 : 0.28),
        },
      ],
    },
    {
      id: "simulate",
      label: "Simulate",
      items: [
        {
          id: "sim-4d",
          label: "4D Construction Sequencing",
          checked: simMode === "4d",
          onSelect: () => {
            if (simMode === "4d") resetSimulation();
            else setSimMode("4d");
          },
        },
        {
          id: "sim-flood",
          label: "Flood & HFL Simulator",
          checked: floodEnabled,
          separatorBefore: true,
          onSelect: () => setFloodEnabled(!floodEnabled),
        },
        {
          id: "sim-grading",
          label: "3D Earthwork Cut & Fill",
          checked: gradingPreviewEnabled,
          onSelect: () => setGradingPreviewEnabled(!gradingPreviewEnabled),
        },
        {
          id: "sim-hazards",
          label: "Watershed & Terrain Hazards",
          checked: spatialHazardsEnabled,
          separatorBefore: true,
          onSelect: () => setSpatialHazardsEnabled(!spatialHazardsEnabled),
        },
        {
          id: "sim-vector",
          label: "Crisp Vector Tiles (2x)",
          checked: vectorTilesEnabled,
          onSelect: () => setVectorTilesEnabled(!vectorTilesEnabled),
        },
      ],
    },
    {
      id: "inspect",
      label: "Inspect",
      items: [
        {
          id: "dock-quantities",
          label: "Quantities & BOQ",
          onSelect: () => window.dispatchEvent(new CustomEvent("geoai:dock-tab", { detail: "QUANTITIES" })),
        },
        {
          id: "dock-profile",
          label: "Alignment Profile",
          onSelect: () => window.dispatchEvent(new CustomEvent("geoai:dock-tab", { detail: "PROFILE" })),
        },
        {
          id: "dock-section",
          label: "Cross Section",
          onSelect: () => window.dispatchEvent(new CustomEvent("geoai:dock-tab", { detail: "SECTION" })),
        },
        {
          id: "dock-conflicts",
          label: "Design Conflicts",
          onSelect: () => window.dispatchEvent(new CustomEvent("geoai:dock-tab", { detail: "CONFLICTS" })),
        },
        {
          id: "dock-validation",
          label: "Support Validation",
          onSelect: () => window.dispatchEvent(new CustomEvent("geoai:dock-tab", { detail: "VALIDATION" })),
        },
        {
          id: "open-assistant",
          label: "StruvoCivil Assistant",
          separatorBefore: true,
          onSelect: () => window.dispatchEvent(new Event("geoai:open-site-assistant")),
        },
      ],
    },
    {
      id: "help",
      label: "Help",
      items: [
        {
          id: "tools-guide",
          label: "Workspace Tools & Controls Guide",
          onSelect: () => window.dispatchEvent(new Event("geoai:open-workspace-help")),
        },
      ],
    },
  ];

  return (
    <nav
      ref={barRef}
      aria-label="Workspace menu bar"
      className="flex items-center gap-0.5 text-xs"
    >
      {menus.map((menu) => {
        const isOpen = openMenu === menu.id;
        return (
          <div key={menu.id} className="relative">
            <button
              type="button"
              aria-expanded={isOpen}
              aria-haspopup="menu"
              onClick={() => setOpenMenu(isOpen ? null : menu.id)}
              onMouseEnter={() => {
                if (openMenu && openMenu !== menu.id) setOpenMenu(menu.id);
              }}
              className={cn(
                "rounded-md px-2 py-1 text-[11px] font-medium transition-colors",
                isOpen
                  ? "bg-[#f0fdfa] text-[#0f766e]"
                  : "text-muted-foreground hover:bg-surface-hover hover:text-foreground",
              )}
            >
              {menu.label}
            </button>

            {isOpen && (
              <div
                role="menu"
                aria-label={`${menu.label} menu`}
                className="absolute left-0 top-full z-[140] mt-1 w-60 rounded-xl border border-border bg-white/95 p-1 shadow-xl backdrop-blur-md"
              >
                {menu.items.map((item) => (
                  <div key={item.id}>
                    {item.separatorBefore && <div className="my-1 border-t border-border" />}
                    <button
                      type="button"
                      role="menuitem"
                      disabled={item.disabled}
                      onClick={() => {
                        setOpenMenu(null);
                        item.onSelect();
                      }}
                      className="flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-[11px] text-foreground transition-colors hover:bg-[#f0fdfa] hover:text-[#0f766e] disabled:cursor-not-allowed disabled:opacity-40"
                    >
                      <span className="flex items-center gap-1.5 truncate">
                        <span className="inline-block w-3 text-center text-[10px] font-semibold text-primary">
                          {item.checked ? "✓" : ""}
                        </span>
                        <span className="truncate">{item.label}</span>
                      </span>
                      {item.shortcut && (
                        <span className="shrink-0 font-mono text-[10px] text-muted-foreground">
                          {item.shortcut}
                        </span>
                      )}
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        );
      })}
    </nav>
  );
}
