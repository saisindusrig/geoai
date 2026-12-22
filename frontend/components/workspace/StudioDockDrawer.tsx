"use client";

import { useMemo, useState } from "react";
import { flexRender, type SortingState } from "@tanstack/react-table";
import {
  getCoreRowModel,
  getFilteredRowModel,
  getSortedRowModel,
  useLegacyTable,
  type LegacyColumnDef,
} from "@tanstack/react-table/legacy";
import { ArrowUpDown, ChevronDown, ChevronUp, Download, Search, Table2, X } from "lucide-react";
import {
  getCivilLandXmlUrl,
  type StudioSchedulePayload,
} from "@/lib/site-assistant";
import { downloadFile } from "@/lib/download";
import { STUDIO_REGISTRY } from "@/lib/studio-registry";
import { useProjectStore } from "@/stores/projectStore";
import { cn } from "@/lib/utils";

type ScheduleRow = Record<string, string | number | boolean | null> & {
  component_id?: string;
};

export interface StudioDockDrawerProps {
  projectId?: number;
  schedules?: StudioSchedulePayload[];
  onFocusComponent?: (componentId: string) => void;
  className?: string;
}

function downloadBlobText(content: string, filename: string, mime: string) {
  if (typeof document === "undefined") return;
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export default function StudioDockDrawer({
  projectId,
  schedules: propSchedules,
  onFocusComponent,
  className,
}: StudioDockDrawerProps) {
  const activeStudio = useProjectStore((s) => s.activeStudio);
  const studioResults = useProjectStore((s) => s.studioResults);
  const studioDrawerOpen = useProjectStore((s) => s.studioDrawerOpen);
  const setStudioDrawerOpen = useProjectStore((s) => s.setStudioDrawerOpen);
  const activeScheduleId = useProjectStore((s) => s.activeScheduleId);
  const setActiveScheduleId = useProjectStore((s) => s.setActiveScheduleId);

  const [sorting, setSorting] = useState<SortingState>([]);
  const [globalFilter, setGlobalFilter] = useState("");

  const schedules = useMemo(
    () => propSchedules ?? studioResults[activeStudio]?.schedules ?? [],
    [propSchedules, studioResults, activeStudio],
  );

  const activeSchedule = useMemo<StudioSchedulePayload | null>(() => {
    if (!schedules.length) return null;
    return schedules.find((s) => s.schedule_id === activeScheduleId) ?? schedules[0];
  }, [schedules, activeScheduleId]);

  const columns = useMemo<LegacyColumnDef<ScheduleRow, unknown>[]>(() => {
    if (!activeSchedule) return [];
    return activeSchedule.columns.map((col) => ({
      id: col.key,
      accessorFn: (row) => row[col.key] ?? "",
      header: () => (
        <span className="inline-flex items-center gap-1">
          <span>{col.label}</span>
          {col.unit && <span className="text-[10px] font-normal text-slate-400 dark:text-[#94A3B8]">({col.unit})</span>}
        </span>
      ),
      cell: (info) => {
        const val = info.getValue();
        if (val === null || val === undefined || val === "") return "—";
        if (typeof val === "number") {
          return Number.isInteger(val) ? String(val) : val.toFixed(2);
        }
        return String(val);
      },
    }));
  }, [activeSchedule]);

  const rowsData = useMemo(() => activeSchedule?.rows ?? [], [activeSchedule]);

  const table = useLegacyTable({
    data: rowsData,
    columns,
    state: {
      sorting,
      globalFilter,
    },
    onSortingChange: setSorting,
    onGlobalFilterChange: setGlobalFilter,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    getFilteredRowModel: getFilteredRowModel(),
  });

  if (!studioDrawerOpen) return null;

  const studioDef = STUDIO_REGISTRY[activeStudio];

  const exportCsv = () => {
    if (!activeSchedule) return;
    const header = activeSchedule.columns
      .map((c) => `"${(c.unit ? `${c.label} (${c.unit})` : c.label).replaceAll('"', '""')}"`)
      .join(",");
    const body = activeSchedule.rows
      .map((r) =>
        activeSchedule.columns
          .map((c) => `"${String(r[c.key] ?? "").replaceAll('"', '""')}"`)
          .join(","),
      )
      .join("\n");
    downloadBlobText(`${header}\n${body}`, `${activeSchedule.schedule_id}.csv`, "text/csv;charset=utf-8");
  };

  const exportJson = () => {
    if (!activeSchedule) return;
    downloadBlobText(
      JSON.stringify(activeSchedule, null, 2),
      `${activeSchedule.schedule_id}.json`,
      "application/json",
    );
  };

  const handleRowClick = (row: ScheduleRow) => {
    if (!row.component_id) return;
    onFocusComponent?.(row.component_id);
    window.dispatchEvent(new CustomEvent("geoai:locate-component", { detail: row.component_id }));
  };

  return (
    <section
      data-testid="studio-dock-drawer"
      aria-label={`${studioDef.label} Engineering Schedules`}
      className={cn(
        "flex h-64 shrink-0 flex-col border-t border-slate-200 bg-white text-xs text-slate-900 shadow-lg dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#F1F2F4]",
        className,
      )}
    >
      {/* Drawer Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-slate-50 px-3 py-1.5 dark:border-[#383C44] dark:bg-[#18191C]">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="inline-flex items-center gap-1.5 font-semibold text-slate-800 dark:text-[#F1F2F4]">
            <Table2 className="size-3.5 text-teal-700 dark:text-white" aria-hidden="true" />
            <span>{studioDef.label} Schedules</span>
          </span>
          {schedules.map((sched) => {
            const active = activeSchedule?.schedule_id === sched.schedule_id;
            return (
              <button
                key={sched.schedule_id}
                type="button"
                onClick={() => {
                  setActiveScheduleId(sched.schedule_id);
                  setSorting([]);
                }}
                className={cn(
                  "rounded-md px-2 py-1 text-[11px] font-medium transition-colors",
                  active
                    ? "bg-teal-700 text-white dark:bg-white dark:text-[#18191C]"
                    : "bg-white text-slate-600 ring-1 ring-slate-200 hover:bg-teal-50 dark:bg-[#25272B] dark:text-[#B8C0CC] dark:ring-[#383C44] dark:hover:bg-white/10",
                )}
              >
                {sched.title} ({sched.rows.length})
              </button>
            );
          })}
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <div className="flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2 py-1 dark:border-[#383C44] dark:bg-[#25272B]">
            <Search className="size-3 text-slate-400 dark:text-[#94A3B8]" aria-hidden="true" />
            <input
              type="search"
              aria-label="Filter schedule rows"
              placeholder="Filter rows…"
              value={globalFilter}
              onChange={(e) => setGlobalFilter(e.target.value)}
              className="w-32 bg-transparent text-[11px] text-slate-800 outline-none placeholder:text-slate-400 dark:text-[#F1F2F4]"
            />
          </div>

          <button
            type="button"
            disabled={!activeSchedule}
            onClick={exportCsv}
            className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-40 dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#D1D5DB] dark:hover:bg-[#2E3137]"
          >
            <Download className="size-3" />
            <span>CSV</span>
          </button>

          <button
            type="button"
            disabled={!activeSchedule}
            onClick={exportJson}
            className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-40 dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#D1D5DB] dark:hover:bg-[#2E3137]"
          >
            <Download className="size-3" />
            <span>JSON</span>
          </button>

          {activeStudio === "civil" && projectId && (
            <button
              type="button"
              onClick={() =>
                void downloadFile(
                  getCivilLandXmlUrl(projectId),
                  `project-${projectId}-alignment.xml`,
                )
              }
              className="inline-flex items-center gap-1 rounded-md border border-emerald-300 bg-emerald-50 px-2 py-1 text-[11px] font-medium text-emerald-800 hover:bg-emerald-100 dark:border-[#4ADE80]/50 dark:bg-[#182C21] dark:text-[#86EFAC] dark:hover:bg-[#244432]"
            >
              <Download className="size-3" />
              <span>LandXML</span>
            </button>
          )}

          <button
            type="button"
            aria-label="Close schedules drawer"
            onClick={() => setStudioDrawerOpen(false)}
            className="rounded-md p-1 text-slate-500 hover:bg-slate-200 hover:text-slate-900 dark:text-[#B8C0CC] dark:hover:bg-[#383C44] dark:hover:text-[#F1F2F4]"
          >
            <X className="size-3.5" />
          </button>
        </div>
      </div>

      {/* Table Body */}
      <div className="min-h-0 flex-1 overflow-auto">
        {!activeSchedule ? (
          <div className="flex h-full items-center justify-center p-4 text-xs text-slate-500 dark:text-[#B8C0CC]">
            Run {studioDef.label} Studio Solver in the Inspector to populate interactive schedules and BOQ tables.
          </div>
        ) : (
          <table className="w-full border-collapse text-left text-[11.5px]">
            <thead className="sticky top-0 z-10 bg-slate-100 text-slate-700 dark:bg-[#1E2024] dark:text-[#D1D5DB]">
              {table.getHeaderGroups().map((hg) => (
                <tr key={hg.id}>
                  {hg.headers.map((header) => {
                    const sorted = header.column.getIsSorted();
                    return (
                      <th
                        key={header.id}
                        className="border-b border-slate-200 px-3 py-1.5 font-semibold dark:border-[#383C44]"
                      >
                        <button
                          type="button"
                          onClick={header.column.getToggleSortingHandler()}
                          className="inline-flex items-center gap-1 hover:text-teal-800 dark:hover:text-white"
                        >
                          {flexRender(header.column.columnDef.header, header.getContext())}
                          {sorted === "asc" ? (
                            <ChevronUp className="size-3" />
                          ) : sorted === "desc" ? (
                            <ChevronDown className="size-3" />
                          ) : (
                            <ArrowUpDown className="size-3 opacity-40" />
                          )}
                        </button>
                      </th>
                    );
                  })}
                </tr>
              ))}
            </thead>
            <tbody>
              {table.getRowModel().rows.map((row) => {
                const raw = row.original;
                const clickable = Boolean(raw.component_id);
                return (
                  <tr
                    key={row.id}
                    onClick={() => handleRowClick(raw)}
                    className={cn(
                      "border-b border-slate-100 last:border-b-0 dark:border-[#32363E]",
                      clickable && "cursor-pointer hover:bg-teal-50/70 dark:hover:bg-white/10",
                    )}
                  >
                    {row.getVisibleCells().map((cell) => (
                      <td key={cell.id} className="px-3 py-1.5 tabular-nums text-slate-800 dark:text-[#F1F2F4]">
                        {flexRender(cell.column.columnDef.cell, cell.getContext())}
                      </td>
                    ))}
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>
    </section>
  );
}
