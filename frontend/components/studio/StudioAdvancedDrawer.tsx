"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  Cpu,
  Database,
  GitBranch,
  Layers,
  ShieldCheck,
  Sliders,
  X,
} from "lucide-react";
import BearingCapacityPanel from "@/components/model-editor/BearingCapacityPanel";
import CadSoilPanel from "@/components/model-editor/CadSoilPanel";
import ElasticFramePanel from "@/components/model-editor/ElasticFramePanel";
import FootingFlexurePanel from "@/components/model-editor/FootingFlexurePanel";
import FootingTransportPanel from "@/components/model-editor/FootingTransportPanel";
import FoundationInterfacePanel from "@/components/model-editor/FoundationInterfacePanel";
import FoundationSystemPanel from "@/components/model-editor/FoundationSystemPanel";
import OpenSeesBenchmarkPanel from "@/components/model-editor/OpenSeesBenchmarkPanel";
import PhysicalColumnAnalysisPanel from "@/components/model-editor/PhysicalColumnAnalysisPanel";
import PhysicalFramePanel from "@/components/model-editor/PhysicalFramePanel";
import RCFlexurePanel from "@/components/model-editor/RCFlexurePanel";
import RectangularBearingPanel from "@/components/model-editor/RectangularBearingPanel";
import SlabTransferPanel from "@/components/model-editor/SlabTransferPanel";
import SoilContactPanel from "@/components/model-editor/SoilContactPanel";
import SoilProfilePanel from "@/components/model-editor/SoilProfilePanel";
import Studio2DCanvasPane from "@/components/viewport/Studio2DCanvasPane";
import BimCoordinationPanel from "@/components/workspace/BimCoordinationPanel";
import EngineeringDossierDrawer from "@/components/workspace/EngineeringDossierDrawer";
import ProjectPipelineBar from "@/components/workspace/ProjectPipelineBar";
import StudioInspectorDeck from "@/components/workspace/StudioInspectorDeck";
import type { EditableModelEditor } from "@/hooks/useEditableModelEditor";
import {
  COVERAGE_REGISTRY_SUMMARY,
  searchCoverageRegistry,
} from "@/lib/coverage-registry";
import type { Studio2DViewPayload } from "@/lib/site-assistant";
import { STUDIO_REGISTRY } from "@/lib/studio-registry";
import { cn } from "@/lib/utils";
import { useProjectStore } from "@/stores/projectStore";

type AdvancedTabId = "solver" | "dag" | "dossier" | "specialist" | "registry";

const ADVANCED_TABS: Array<{ id: AdvancedTabId; label: string; icon: typeof Sliders }> = [
  { id: "solver", label: "Solver & SI Inputs", icon: Sliders },
  { id: "dag", label: "24-Node DAG", icon: GitBranch },
  { id: "dossier", label: "Audit & Clashes", icon: ShieldCheck },
  { id: "specialist", label: "Specialist FEA", icon: Activity },
  { id: "registry", label: "CAD, Pipeline & Registry", icon: Database },
];

export interface StudioAdvancedDrawerProps {
  projectId: number;
  scenarioId?: number | null;
  editor: EditableModelEditor;
  onRevisionCommitted?: () => void;
}

export default function StudioAdvancedDrawer({
  projectId,
  scenarioId,
  editor,
  onRevisionCommitted,
}: StudioAdvancedDrawerProps) {
  const advancedDrawerOpen = useProjectStore((s) => s.advancedDrawerOpen);
  const setAdvancedDrawerOpen = useProjectStore((s) => s.setAdvancedDrawerOpen);
  const activeStudio = useProjectStore((s) => s.activeStudio);
  const studioManifest = useProjectStore((s) => s.studioManifest);
  const dirtyDagNodes = useProjectStore((s) => s.dirtyDagNodes);
  const cadProjection = useProjectStore((s) => s.cadProjection);
  const setCadProjection = useProjectStore((s) => s.setCadProjection);
  const showGridlines = useProjectStore((s) => s.showGridlines);
  const setShowGridlines = useProjectStore((s) => s.setShowGridlines);
  const showStoreyPlanes = useProjectStore((s) => s.showStoreyPlanes);
  const setShowStoreyPlanes = useProjectStore((s) => s.setShowStoreyPlanes);

  const [tab, setTab] = useState<AdvancedTabId>("solver");
  const [registryQuery, setRegistryQuery] = useState("");
  const [registrySource, setRegistrySource] = useState("");
  const drawerRef = useRef<HTMLDivElement | null>(null);
  const previousFocusRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (!advancedDrawerOpen) return;
    previousFocusRef.current =
      document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const focusTimer = window.setTimeout(() => {
      drawerRef.current
        ?.querySelector<HTMLElement>(
          'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])',
        )
        ?.focus();
    }, 0);
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        setAdvancedDrawerOpen(false);
        return;
      }
      if (e.key === "Tab" && drawerRef.current) {
        const focusables = drawerRef.current.querySelectorAll<HTMLElement>(
          'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
        );
        if (focusables.length > 0) {
          const first = focusables[0];
          const last = focusables[focusables.length - 1];
          if (e.shiftKey && document.activeElement === first) {
            e.preventDefault();
            last.focus();
          } else if (!e.shiftKey && document.activeElement === last) {
            e.preventDefault();
            first.focus();
          }
        }
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.clearTimeout(focusTimer);
      window.removeEventListener("keydown", onKeyDown);
      previousFocusRef.current?.focus();
      previousFocusRef.current = null;
    };
  }, [advancedDrawerOpen, setAdvancedDrawerOpen]);

  const studioDef = STUDIO_REGISTRY[activeStudio];

  const dagView = useMemo<Studio2DViewPayload | null>(() => {
    if (!studioManifest?.dag_nodes?.length) return null;
    const byStudioOrder: Record<string, number> = {
      civil: 0,
      architecture: 1,
      structural: 2,
      mepf: 3,
    };
    const rowCounters: Record<string, number> = {};
    const nodes = studioManifest.dag_nodes.map((n) => {
      const col = byStudioOrder[n.studio] ?? 0;
      const row = rowCounters[n.studio] ?? 0;
      rowCounters[n.studio] = row + 1;
      return {
        id: n.node_id,
        label: n.node_id.replaceAll("_", " "),
        position: { x: col * 240, y: row * 72 },
        data: { studio: n.studio, dirty: dirtyDagNodes.includes(n.node_id) },
      };
    });
    const edges = studioManifest.dag_edges.map(([source, target], idx) => ({
      id: `adv-dag-${idx}-${source}-${target}`,
      source,
      target,
    }));
    return {
      view_id: "advanced-multidiscipline-dag",
      studio_id: activeStudio,
      kind: "dag_graph",
      title: "24-Node Cross-Discipline Dependency DAG",
      units: "graph",
      bounds: [0, 0, 1000, 600],
      graph: { nodes, edges },
    };
  }, [studioManifest, dirtyDagNodes, activeStudio]);

  const registryItems = useMemo(
    () =>
      searchCoverageRegistry({
        query: registryQuery,
        sourceDocument: registrySource || undefined,
      }).slice(0, 40),
    [registryQuery, registrySource],
  );

  if (!advancedDrawerOpen) return null;

  return (
    <div
      ref={drawerRef}
      role="dialog"
      aria-modal="true"
      aria-label="Advanced Engineering & Solver Drawer"
      data-testid="studio-advanced-drawer"
      className="fixed inset-y-0 right-0 z-[190] flex w-full max-w-[680px] flex-col border-l border-border bg-card text-xs text-foreground shadow-2xl"
    >
      {/* Header */}
      <header className="flex shrink-0 items-center justify-between gap-3 border-b border-[#E2E8F0] bg-[#F8FAFC] px-4 py-3 dark:border-[#383C44] dark:bg-[#18191C]">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <Cpu className="size-4 text-[#0F766E] dark:text-white" aria-hidden="true" />
            <h2 className="text-sm font-semibold text-[#0F172A] dark:text-[#F1F2F4]">
              Advanced Engineering: {studioDef.label}
            </h2>
          </div>
          <p className="mt-0.5 truncate text-[11px] text-[#475569] dark:text-[#B8C0CC]">
            {studioDef.technicalSubtitle}
          </p>
        </div>
        <button
          type="button"
          aria-label="Close Advanced Engineering drawer"
          onClick={() => setAdvancedDrawerOpen(false)}
          className="cursor-pointer rounded-lg border border-[#E2E8F0] bg-white p-1.5 text-[#475569] hover:bg-slate-100 hover:text-[#0F172A] dark:bg-[#25272B] dark:hover:bg-[#2E3137] dark:border-[#383C44] dark:text-[#B8C0CC] dark:hover:text-[#F1F2F4]"
        >
          <X className="size-4" />
        </button>
      </header>

      {/* Tabs */}
      <nav
        role="tablist"
        aria-label="Advanced Engineering Sections"
        className="flex shrink-0 flex-wrap gap-1 border-b border-[#E2E8F0] bg-white px-4 py-2 dark:bg-[#25272B] dark:border-[#383C44]"
      >
        {ADVANCED_TABS.map(({ id, label, icon: Icon }) => {
          const active = tab === id;
          return (
            <button
              key={id}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => setTab(id)}
              className={cn(
                "inline-flex cursor-pointer items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-[11px] font-medium transition",
                active
                  ? "border-[#0F766E] bg-[#0F766E] text-white dark:border-white dark:bg-white dark:text-[#18191C]"
                  : "border-[#E2E8F0] bg-[#F8FAFC] text-[#475569] hover:text-[#0F172A] dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#B8C0CC] dark:hover:text-[#F1F2F4]",
              )}
            >
              <Icon className="size-3.5" aria-hidden="true" />
              <span>{label}</span>
            </button>
          );
        })}
      </nav>

      {/* Body */}
      <div className="min-h-0 flex-1 overflow-y-auto p-4">
        {tab === "solver" && (
          <div className="space-y-4">
            <StudioInspectorDeck projectId={projectId} scenarioId={scenarioId} />
          </div>
        )}

        {tab === "dag" && (
          <div className="flex h-[520px] flex-col rounded-xl border border-[#E2E8F0] bg-[#F8FAFC] dark:border-[#383C44] dark:bg-[#18191C]">
            <Studio2DCanvasPane
              view={dagView}
              views={dagView ? [dagView] : []}
              className="flex-1"
            />
          </div>
        )}

        {tab === "dossier" && (
          <div className="space-y-4">
            <EngineeringDossierDrawer projectId={projectId} />
            <BimCoordinationPanel projectId={projectId} editor={editor} />
          </div>
        )}

        {tab === "specialist" && (
          <div className="space-y-3">
            <p className="rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-3 py-2 text-[11px] text-[#475569] dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#B8C0CC]">
              Specialist numerical solvers, benchmark suites, and finite-element verification modules (available across all projects).
            </p>
            <FoundationSystemPanel editor={editor} projectId={projectId} />
            <RCFlexurePanel editor={editor} projectId={projectId} />
            <FootingFlexurePanel editor={editor} projectId={projectId} />
            <RectangularBearingPanel editor={editor} projectId={projectId} />
            <BearingCapacityPanel editor={editor} projectId={projectId} />
            <SoilProfilePanel editor={editor} projectId={projectId} />
            <SoilContactPanel editor={editor} projectId={projectId} />
            <FootingTransportPanel editor={editor} projectId={projectId} />
            <CadSoilPanel editor={editor} projectId={projectId} />
            <FoundationInterfacePanel editor={editor} projectId={projectId} />
            <SlabTransferPanel editor={editor} projectId={projectId} />
            <PhysicalFramePanel editor={editor} projectId={projectId} />
            <ElasticFramePanel editor={editor} projectId={projectId} />
            <PhysicalColumnAnalysisPanel editor={editor} projectId={projectId} />
            <OpenSeesBenchmarkPanel editor={editor} projectId={projectId} />
          </div>
        )}

        {tab === "registry" && (
          <div className="space-y-4">
            {/* Advanced CAD Viewport Toggles */}
            <div className="space-y-2 rounded-xl border border-[#E2E8F0] bg-[#F8FAFC] p-3 dark:border-[#383C44] dark:bg-[#18191C]">
              <p className="inline-flex items-center gap-1.5 font-semibold text-[#0F172A] dark:text-[#F1F2F4]">
                <Layers className="size-3.5 text-[#0F766E] dark:text-white" aria-hidden="true" />
                Advanced CAD &amp; Viewport Settings
              </p>
              <div className="flex flex-wrap gap-3 text-[11px]">
                <label className="inline-flex cursor-pointer items-center gap-1.5">
                  <input
                    type="checkbox"
                    checked={cadProjection === "orthographic"}
                    onChange={(e) =>
                      setCadProjection(e.target.checked ? "orthographic" : "perspective")
                    }
                  />
                  Orthographic CAD Camera
                </label>
                <label className="inline-flex cursor-pointer items-center gap-1.5">
                  <input
                    type="checkbox"
                    checked={showGridlines}
                    onChange={(e) => setShowGridlines(e.target.checked)}
                  />
                  Structural Gridlines
                </label>
                <label className="inline-flex cursor-pointer items-center gap-1.5">
                  <input
                    type="checkbox"
                    checked={showStoreyPlanes}
                    onChange={(e) => setShowStoreyPlanes(e.target.checked)}
                  />
                  Storey Datum Planes
                </label>
              </div>
            </div>

            {/* Staged Pipeline Micro-Controls */}
            <div className="overflow-hidden rounded-xl border border-[#E2E8F0] dark:border-[#383C44]">
              <ProjectPipelineBar
                projectId={projectId}
                onRevisionCommitted={onRevisionCommitted}
              />
            </div>

            {/* Coverage Registry Inspector */}
            <div className="space-y-2.5 rounded-xl border border-[#E2E8F0] bg-white p-3 dark:bg-[#25272B] dark:border-[#383C44]">
              <div className="flex items-center justify-between">
                <p className="font-semibold text-[#0F172A] dark:text-[#F1F2F4]">Coverage Registry Inspector</p>
                <span className="font-mono text-[10px] text-[#475569] dark:text-[#B8C0CC]">
                  {COVERAGE_REGISTRY_SUMMARY.master_structures_count} structures ·{" "}
                  {COVERAGE_REGISTRY_SUMMARY.component_sub_items_count} components
                </span>
              </div>
              <div className="flex gap-2">
                <input
                  type="search"
                  placeholder="Search registry IDs or standards…"
                  value={registryQuery}
                  onChange={(e) => setRegistryQuery(e.target.value)}
                  className="h-8 flex-1 rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 text-xs outline-none focus:border-[#0F766E] focus:bg-white dark:focus:bg-[#1E2024] dark:border-[#383C44] dark:bg-[#18191C] dark:focus:border-white"
                />
                <select
                  aria-label="Registry source"
                  value={registrySource}
                  onChange={(e) => setRegistrySource(e.target.value)}
                  className="h-8 cursor-pointer rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] px-2 text-xs dark:border-[#383C44] dark:bg-[#18191C]"
                >
                  <option value="">All sources</option>
                  <option value="master_structures">Master Structures</option>
                  <option value="component_list">Component Library</option>
                  <option value="asset_catalog">Asset Catalog</option>
                  <option value="universal_compiler_archetypes">Archetypes</option>
                </select>
              </div>
              <div className="max-h-64 space-y-1.5 overflow-y-auto">
                {registryItems.map((entry) => (
                  <div
                    key={entry.registry_id}
                    className="rounded-lg border border-[#E2E8F0] bg-[#F8FAFC] p-2 text-[11px] dark:border-[#383C44] dark:bg-[#18191C]"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-[10px] font-semibold text-[#0F766E] dark:text-white">
                        {entry.registry_id}
                      </span>
                      <span className="rounded bg-white px-1.5 py-0.5 text-[9.5px] text-[#475569] ring-1 ring-[#E2E8F0] dark:bg-[#25272B] dark:text-[#B8C0CC] dark:ring-[#383C44]">
                        {entry.discipline} · {entry.implementation_status}
                      </span>
                    </div>
                    <p className="mt-0.5 font-medium text-[#0F172A] dark:text-[#F1F2F4]">{entry.raw_label}</p>
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
