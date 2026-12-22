"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";

import type { EditableModelEditor } from "@/hooks/useEditableModelEditor";
import { downloadFile } from "@/lib/download";
import { cn } from "@/lib/utils";
import { useProjectStore } from "@/stores/projectStore";
import { useWorkspaceHistory } from "@/hooks/useWorkspaceHistory";
import { deleteWorkspaceSelection, requestWorkspacePresentation, selectWorkspaceDrawingTool, selectWorkspaceTool, workspaceEditActions } from "@/lib/workspace-edit-actions";
import { getCivilLandXmlUrl } from "@/lib/site-assistant";
import { STUDIO_LIST } from "@/lib/studio-registry";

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
  const activeStudio = useProjectStore((s) => s.activeStudio);
  const setActiveStudio = useProjectStore((s) => s.setActiveStudio);
  const viewportMode = useProjectStore((s) => s.viewportMode);
  const setViewportMode = useProjectStore((s) => s.setViewportMode);
  const setStudioDrawerOpen = useProjectStore((s) => s.setStudioDrawerOpen);
  const history = useWorkspaceHistory(editor);
  const eligibility = workspaceEditActions(editor);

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
          id: "export-step",
          label: "Export CAD (.step)",
          disabled: !editor.baseRevision,
          onSelect: () => {
            if (!editor.baseRevision) return;
            void downloadFile(
              `/api/projects/${projectId}/exports/model.step?revision_id=${editor.baseRevision.id}`,
              `project-${projectId}-model.step`,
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
          id: "export-landxml",
          label: "Export Alignment (LandXML 1.2)",
          onSelect: () => {
            void downloadFile(
              getCivilLandXmlUrl(projectId),
              `project-${projectId}-alignment.xml`,
            );
          },
        },
        {
          id: "cad2d-import-underlay",
          label: "Import 2D Underlay / DXF / PDF…",
          separatorBefore: true,
          onSelect: () => {
            if (activeStudio === "architecture" && viewportMode !== "canvas_2d" && viewportMode !== "split_2d_3d") {
              setViewportMode("split_2d_3d");
            }
            window.dispatchEvent(new CustomEvent("struvo:cad2d-import"));
          },
        },
        {
          id: "cad2d-export-dxf",
          label: "Export 2D CAD (.dxf)",
          onSelect: () => {
            void downloadFile(
              `/api/v2/projects/${projectId}/cad2d/exports/sheet.dxf`,
              `project-${projectId}-sheet.dxf`,
            );
          },
        },
        {
          id: "cad2d-export-pdf",
          label: "Plot 2D Vector Sheet (.pdf)",
          onSelect: () => {
            void downloadFile(
              `/api/v2/projects/${projectId}/cad2d/exports/sheet.pdf`,
              `project-${projectId}-sheet.pdf`,
            );
          },
        },
        {
          id: "cad2d-export-svg",
          label: "Export 2D Vector (.svg)",
          onSelect: () => {
            void downloadFile(
              `/api/v2/projects/${projectId}/cad2d/exports/sheet.svg`,
              `project-${projectId}-sheet.svg`,
            );
          },
        },
        {
          id: "cad2d-batch-publish",
          label: "Batch Publish 2D Sheet Set (.zip)",
          onSelect: () => {
            void downloadFile(
              `/api/v2/projects/${projectId}/cad2d/exports/sheet.zip?publish=true`,
              `project-${projectId}-sheet-set.zip`,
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
          disabled: !history.undoTarget,
          onSelect: history.undo,
        },
        {
          id: "redo",
          label: "Redo",
          shortcut: "Ctrl+Y",
          disabled: !history.redoTarget,
          onSelect: history.redo,
        },
        {
          id: "tool-select",
          label: "Select Object",
          shortcut: "V",
          checked: editor.tool === "select" && activeTool === "select",
          separatorBefore: true,
          onSelect: () => selectWorkspaceTool(editor, "select"),
        },
        {
          id: "tool-move",
          label: "Move Selection",
          shortcut: "G",
          disabled: Boolean(eligibility.transform),
          checked: editor.tool === "translate",
          onSelect: () => selectWorkspaceTool(editor, "translate"),
        },
        {
          id: "tool-rotate",
          label: "Rotate Selection",
          shortcut: "R",
          disabled: Boolean(eligibility.transform),
          checked: editor.tool === "rotate",
          onSelect: () => selectWorkspaceTool(editor, "rotate"),
        },
        {
          id: "tool-scale",
          label: "Scale Selection",
          shortcut: "S",
          disabled: Boolean(eligibility.scale),
          checked: editor.tool === "scale",
          onSelect: () => selectWorkspaceTool(editor, "scale"),
        },
        {
          id: "duplicate",
          label: "Duplicate Selected",
          disabled: Boolean(eligibility.duplicate),
          separatorBefore: true,
          onSelect: () => editor.duplicateSelected(),
        },
        {
          id: "delete",
          label: "Delete Selected",
          disabled: Boolean(eligibility.delete),
          onSelect: () => deleteWorkspaceSelection(editor),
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
          onSelect: () => selectWorkspaceDrawingTool(editor, "draw-rectangle"),
        },
        {
          id: "draw-poly",
          label: "Draw Polygon Boundary",
          checked: activeTool === "draw-polygon",
          onSelect: () => selectWorkspaceDrawingTool(editor, "draw-polygon"),
        },
        {
          id: "edit-boundary",
          label: "Edit Site Boundary",
          disabled: !hasBoundary,
          checked: activeTool === "edit-boundary",
          onSelect: () => selectWorkspaceDrawingTool(editor, "edit-boundary"),
        },
        {
          id: "draw-line",
          label: "Draw Alignment Centerline",
          checked: activeTool === "draw-line",
          separatorBefore: true,
          onSelect: () => selectWorkspaceDrawingTool(editor, "draw-line"),
        },
        {
          id: "edit-alignment",
          label: "Edit Alignment",
          disabled: !hasAlignment,
          checked: activeTool === "edit-alignment",
          onSelect: () => selectWorkspaceDrawingTool(editor, "edit-alignment"),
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
          onSelect: () => window.dispatchEvent(new Event("geoai:fit-selection")),
        },
        {
          id: "site-view",
          label: "Site & Earth View",
          checked: presentationView === "site",
          separatorBefore: true,
          onSelect: () => requestWorkspacePresentation("site"),
        },
        {
          id: "model-view",
          label: "Isolated 3D Model View",
          checked: presentationView === "model",
          disabled: !hasModel,
          onSelect: () => requestWorkspacePresentation("model"),
        },
        {
          id: "view-split-2d-3d",
          label: "2D + 3D Split View",
          checked: viewportMode === "split_2d_3d",
          separatorBefore: true,
          onSelect: () => setViewportMode("split_2d_3d"),
        },
        {
          id: "view-canvas-2d",
          label: "2D Engineering Sheet",
          checked: viewportMode === "canvas_2d",
          onSelect: () => setViewportMode("canvas_2d"),
        },
        ...STUDIO_LIST.map((st, idx) => ({
          id: `switch-studio-${st.id}`,
          label: `Studio: ${st.label}`,
          checked: activeStudio === st.id,
          separatorBefore: idx === 0,
          onSelect: () => setActiveStudio(st.id),
        })),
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
          id: "studio-schedules",
          label: "Studio Schedules & BOQ Drawer",
          separatorBefore: true,
          onSelect: () => setStudioDrawerOpen(true),
        },
        {
          id: "studio-inspector",
          label: "Studio Solver Inspector",
          onSelect: () => window.dispatchEvent(new Event("geoai:open-studio-inspector")),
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
                  ? "bg-[#f0fdfa] text-[#0f766e] dark:bg-white/12 dark:text-white"
                  : "text-muted-foreground hover:bg-surface-hover hover:text-foreground",
              )}
            >
              {menu.label}
            </button>

            {isOpen && (
              <div
                role="menu"
                aria-label={`${menu.label} menu`}
                className="absolute left-0 top-full z-[140] mt-1 w-60 rounded-xl border border-border bg-white/95 p-1 shadow-xl backdrop-blur-md dark:bg-[#25272B]/95"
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
                      className="flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-[11px] text-foreground transition-colors hover:bg-[#f0fdfa] hover:text-[#0f766e] disabled:cursor-not-allowed disabled:opacity-40 dark:hover:bg-white/10 dark:hover:text-white"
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
