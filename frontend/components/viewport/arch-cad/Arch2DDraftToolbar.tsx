"use client";

import {
  AirVent,
  AppWindow,
  Box,
  BrickWall,
  Cable,
  Circle,
  CircleDot,
  CloudAlert,
  Columns3,
  Cpu,
  DoorOpen,
  Droplets,
  Footprints,
  GitCommitHorizontal,
  Grid2X2,
  Landmark,
  Layers,
  LayoutGrid,
  Minus,
  MousePointer,
  PenTool,
  Pipette,
  Route,
  Ruler,
  Scissors,
  Search,
  Spline,
  Square,
  Waypoints,
} from "lucide-react";
import type { StudioId } from "@/lib/site-assistant";
import { STUDIO_REGISTRY } from "@/lib/studio-registry";
import { cn } from "@/lib/utils";

export type Common2DToolId =
  | "select"
  | "line"
  | "polyline"
  | "spline"
  | "arc"
  | "circle"
  | "ellipse"
  | "dim"
  | "section"
  | "detail"
  | "revcloud";

export type Architecture2DToolId = "wall" | "door" | "window" | "room" | "stair";
export type Structural2DToolId = "grid" | "column" | "beam" | "slab" | "footing";
export type Mepf2DToolId = "duct" | "pipe" | "tray" | "equipment" | "riser";
export type Civil2DToolId = "alignment" | "corridor" | "drainage" | "retaining_wall" | "borehole";

export type Arch2DToolId =
  | Common2DToolId
  | Architecture2DToolId
  | Structural2DToolId
  | Mepf2DToolId
  | Civil2DToolId;

export type Studio2DToolId = Arch2DToolId;

export interface Studio2DToolSpec {
  id: Arch2DToolId;
  label: string;
  shortcut: string;
  layer: string;
  icon: typeof MousePointer;
}

export interface Arch2DDraftToolbarProps {
  studioId?: StudioId;
  activeTool: Arch2DToolId;
  onSelectTool: (tool: Arch2DToolId) => void;
  disabled?: boolean;
}

const COMMON_NAV_ITEMS: Studio2DToolSpec[] = [
  { id: "select", label: "Select", shortcut: "ESC", layer: "0", icon: MousePointer },
];

const COMMON_DRAW_ITEMS: Studio2DToolSpec[] = [
  { id: "line", label: "Line", shortcut: "L", layer: "0", icon: Minus },
  { id: "polyline", label: "Polyline", shortcut: "PL", layer: "0", icon: PenTool },
  { id: "spline", label: "Spline", shortcut: "SPL", layer: "0", icon: Spline },
  { id: "arc", label: "Arc", shortcut: "A", layer: "0", icon: Route },
  { id: "circle", label: "Circle", shortcut: "C", layer: "0", icon: Circle },
  { id: "ellipse", label: "Ellipse", shortcut: "EL", layer: "0", icon: CircleDot },
];

const DISCIPLINE_TOOLS: Record<StudioId, { group: string; items: Studio2DToolSpec[] }> = {
  architecture: {
    group: "Arch",
    items: [
      { id: "wall", label: "Wall", shortcut: "W", layer: "A-WALL", icon: BrickWall },
      { id: "door", label: "Door", shortcut: "DR", layer: "A-DOOR", icon: DoorOpen },
      { id: "window", label: "Window", shortcut: "WN", layer: "A-GLAZ", icon: AppWindow },
      { id: "room", label: "Room", shortcut: "RM", layer: "A-AREA-IDEN", icon: LayoutGrid },
      { id: "stair", label: "Stair", shortcut: "ST", layer: "A-STRS", icon: Footprints },
    ],
  },
  structural: {
    group: "Struct",
    items: [
      { id: "grid", label: "Grid", shortcut: "GR", layer: "S-GRID", icon: Grid2X2 },
      { id: "column", label: "Column", shortcut: "CL", layer: "S-COLS", icon: Columns3 },
      { id: "beam", label: "Beam", shortcut: "BM", layer: "S-BEAM", icon: Minus },
      { id: "slab", label: "Slab", shortcut: "SL", layer: "S-SLAB", icon: Square },
      { id: "footing", label: "Footing", shortcut: "FT", layer: "S-FNDN", icon: Box },
    ],
  },
  mepf: {
    group: "MEPF",
    items: [
      { id: "duct", label: "Duct", shortcut: "DU", layer: "M-HVAC-DUCT", icon: AirVent },
      { id: "pipe", label: "Pipe", shortcut: "PP", layer: "P-PIPE", icon: Pipette },
      { id: "tray", label: "Tray", shortcut: "TR", layer: "E-CABL-TRAY", icon: Cable },
      { id: "equipment", label: "Equipment", shortcut: "EQ", layer: "M-EQPT", icon: Cpu },
      { id: "riser", label: "Riser", shortcut: "RS", layer: "M-RISR", icon: Layers },
    ],
  },
  civil: {
    group: "Civil",
    items: [
      { id: "alignment", label: "Alignment", shortcut: "AL", layer: "C-ALGN", icon: Waypoints },
      { id: "corridor", label: "Corridor", shortcut: "CR", layer: "C-CORR", icon: Route },
      { id: "drainage", label: "Drainage", shortcut: "DN", layer: "C-STRM", icon: Droplets },
      { id: "retaining_wall", label: "RetainingWall", shortcut: "RW", layer: "C-WALL-RETN", icon: Landmark },
      { id: "borehole", label: "Borehole", shortcut: "BH", layer: "G-BORE", icon: GitCommitHorizontal },
    ],
  },
};

const COMMON_ANNOT_BY_STUDIO: Record<StudioId, Studio2DToolSpec[]> = {
  architecture: [
    { id: "dim", label: "Dim", shortcut: "DIM", layer: "A-DIMS", icon: Ruler },
    { id: "section", label: "Sec A-A", shortcut: "SEC", layer: "A-ANNO-SYMB", icon: Scissors },
    { id: "detail", label: "Detail", shortcut: "1:20", layer: "A-ANNO-SYMB", icon: Search },
    { id: "revcloud", label: "RevCloud", shortcut: "RC", layer: "A-REVCLOUD", icon: CloudAlert },
  ],
  structural: [
    { id: "dim", label: "Dim", shortcut: "DIM", layer: "S-DIMS", icon: Ruler },
    { id: "section", label: "Sec A-A", shortcut: "SEC", layer: "S-ANNO-SYMB", icon: Scissors },
    { id: "detail", label: "Detail", shortcut: "1:20", layer: "S-ANNO-SYMB", icon: Search },
    { id: "revcloud", label: "RevCloud", shortcut: "RC", layer: "S-REVCLOUD", icon: CloudAlert },
  ],
  mepf: [
    { id: "dim", label: "Dim", shortcut: "DIM", layer: "M-DIMS", icon: Ruler },
    { id: "section", label: "Sec A-A", shortcut: "SEC", layer: "M-ANNO-SYMB", icon: Scissors },
    { id: "detail", label: "Detail", shortcut: "1:20", layer: "M-ANNO-SYMB", icon: Search },
    { id: "revcloud", label: "RevCloud", shortcut: "RC", layer: "M-REVCLOUD", icon: CloudAlert },
  ],
  civil: [
    { id: "dim", label: "Dim", shortcut: "DIM", layer: "C-DIMS", icon: Ruler },
    { id: "section", label: "Sec A-A", shortcut: "SEC", layer: "C-ANNO-SYMB", icon: Scissors },
    { id: "detail", label: "Detail", shortcut: "1:20", layer: "C-ANNO-SYMB", icon: Search },
    { id: "revcloud", label: "RevCloud", shortcut: "RC", layer: "C-REVCLOUD", icon: CloudAlert },
  ],
};

export function getStudio2DToolGroups(studioId: StudioId = "architecture"): Array<{
  group: string;
  items: Studio2DToolSpec[];
}> {
  const baseDisc = DISCIPLINE_TOOLS[studioId] ?? DISCIPLINE_TOOLS.architecture;
  // Safe optional lookup for M4's upcoming cad2dTools on StudioDefinition
  const studioDef = STUDIO_REGISTRY[studioId] as
    | (typeof STUDIO_REGISTRY[StudioId] & {
        cad2dTools?: Array<{ id: string; label: string; layer: string; shortcut?: string }>;
      })
    | undefined;
  const registryOverrides = new Map(
    (studioDef?.cad2dTools ?? []).map((t) => [t.id, t]),
  );

  const applyOverrides = (items: Studio2DToolSpec[]): Studio2DToolSpec[] =>
    items.map((item) => {
      const ov = registryOverrides.get(item.id);
      if (!ov) return item;
      return {
        ...item,
        label: ov.label || item.label,
        layer: ov.layer || item.layer,
        shortcut: ov.shortcut || item.shortcut,
      };
    });

  return [
    { group: "Nav", items: COMMON_NAV_ITEMS },
    { group: "Draw", items: COMMON_DRAW_ITEMS },
    { group: baseDisc.group, items: applyOverrides(baseDisc.items) },
    { group: "Annot", items: COMMON_ANNOT_BY_STUDIO[studioId] ?? COMMON_ANNOT_BY_STUDIO.architecture },
  ];
}

export default function Arch2DDraftToolbar({
  studioId = "architecture",
  activeTool,
  onSelectTool,
  disabled = false,
}: Arch2DDraftToolbarProps) {
  const groups = getStudio2DToolGroups(studioId);

  return (
    <aside
      data-testid="arch-2d-toolbar"
      data-studio-id={studioId}
      aria-label={`${STUDIO_REGISTRY[studioId]?.label ?? "CAD"} 2D Drafting Tool Rail`}
      className="flex w-[54px] shrink-0 flex-col items-center gap-0.5 overflow-y-auto border-r border-slate-200 bg-white px-1 py-1 select-none dark:border-[#383C44] dark:bg-[#25272B]"
    >
      {groups.map((grp, gIdx) => (
        <div key={grp.group} className="flex w-full flex-col items-center gap-0.5">
          {gIdx > 0 && <div className="my-0.5 h-px w-8 bg-slate-200 dark:bg-[#2E3137]" />}
          <span className="text-[8px] font-semibold uppercase tracking-wider leading-tight text-slate-400 dark:text-[#94A3B8]">
            {grp.group}
          </span>
          {grp.items.map((item) => {
            const Icon = item.icon;
            const active = activeTool === item.id;
            return (
              <button
                key={item.id}
                type="button"
                disabled={disabled}
                aria-pressed={active}
                aria-label={`${item.label} (${item.shortcut})`}
                title={`${item.label} (${item.shortcut}) · ${item.layer}`}
                onClick={() => onSelectTool(item.id)}
                className={cn(
                  "flex h-7 w-11 cursor-pointer flex-col items-center justify-center rounded-md border text-[8px] font-medium transition-colors duration-150",
                  active
                    ? "border-teal-700 bg-teal-700 text-white shadow-xs dark:border-white dark:bg-white dark:text-[#18191C]"
                    : "border-transparent bg-slate-50 text-slate-700 hover:border-teal-200 hover:bg-teal-50 hover:text-teal-800 dark:bg-[#18191C] dark:text-[#D1D5DB] dark:hover:bg-white/10 dark:hover:text-white",
                  disabled && "cursor-not-allowed opacity-50",
                )}
              >
                <Icon className="size-3" />
                <span className="mt-px leading-none">{item.shortcut}</span>
              </button>
            );
          })}
        </div>
      ))}
    </aside>
  );
}
