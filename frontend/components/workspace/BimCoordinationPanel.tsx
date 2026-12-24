"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  CheckCircle2,
  Crosshair,
  Download,
  Eye,
  EyeOff,
  FileUp,
  Layers,
  MessageSquarePlus,
  Play,
  Plus,
  Trash2,
  XCircle,
} from "lucide-react";
import { api, ApiError, apiUrl, authenticatedFetch, formatApiErrorMessage } from "@/lib/api";
import { parseApiErrorPayload } from "@/lib/api-errors";
import type { EditableModelComponent } from "@/lib/types";
import { useProjectStore } from "@/stores/projectStore";
import { Button } from "@/components/ui/button";
import { DownloadButton } from "@/components/ui/download-button";
import { Input } from "@/components/ui/input";

const DISCIPLINES = ["STR", "ARCH", "MEP", "DET", "GEO"] as const;

interface CoordinationComment {
  author: string;
  text: string;
  createdAt?: string;
}

interface CoordinationIssue {
  id: number;
  clashKey: string;
  title: string;
  description: string;
  disciplineA: string;
  disciplineB: string;
  clashType: string;
  severity: "critical" | "major" | "minor" | string;
  status: "open" | "in_review" | "resolved" | "approved_exception" | string;
  assignedTo: string;
  componentAId: string;
  componentBId: string;
  componentAName: string;
  componentBName: string;
  centroidXyz: [number, number, number];
  penetrationMm: number;
  comments: CoordinationComment[];
  updated_at?: string | null;
}

interface FederatedModelSummary {
  id: number;
  name: string;
  discipline: string;
  sourceFilename: string;
  offsetXyz: [number, number, number];
  rotationZDeg: number;
  componentCount: number;
  visible: boolean;
  components?: EditableModelComponent[];
}

interface CoordinationSummaryResponse {
  projectId: number;
  projectName: string;
  revisionId: number | null;
  revisionNumber: number | null;
  readinessScore: number;
  activeClashCount: number;
  connectivityIssueCount?: number;
  floatingComponentIds?: string[];
  newClashCount?: number;
  autoResolvedCount?: number;
  disciplineCounts: Record<string, number>;
  severityCounts: Record<string, number>;
  statusCounts: Record<string, number>;
  matrix: Record<string, Record<string, number>>;
  federatedModels: FederatedModelSummary[];
  issues: CoordinationIssue[];
}

export default function BimCoordinationPanel({
  projectId,
  editor,
}: {
  projectId: number;
  editor?: { baseRevision?: { id: number } | null };
}) {
  const activeClashFocus = useProjectStore((s) => s.activeClashFocus);
  const setActiveClashFocus = useProjectStore((s) => s.setActiveClashFocus);
  const setFederatedComponents = useProjectStore((s) => s.setFederatedComponents);

  const [data, setData] = useState<CoordinationSummaryResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [running, setRunning] = useState(false);
  const [uploadingIfc, setUploadingIfc] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [banner, setBanner] = useState<string | null>(null);

  const [hardTolMm, setHardTolMm] = useState<number>(10);
  const [clearanceMm, setClearanceMm] = useState<number>(45);
  const [statusFilter, setStatusFilter] = useState<string>("active");
  const [disciplineFilter, setDisciplineFilter] = useState<string>("ALL");

  // External IFC federation controls
  const [ifcDiscipline, setIfcDiscipline] = useState<string>("MEP");
  const [ifcOffsetZ, setIfcOffsetZ] = useState<number>(0);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  // Issue comment / manual RFI controls
  const [expandedIssueId, setExpandedIssueId] = useState<number | null>(null);
  const [commentDrafts, setCommentDrafts] = useState<Record<number, string>>({});
  const [assigneeDrafts, setAssigneeDrafts] = useState<Record<number, string>>({});
  const [showManualForm, setShowManualForm] = useState(false);
  const [manualTitle, setManualTitle] = useState("");
  const [manualDesc, setManualDesc] = useState("");
  const [manualDiscA, setManualDiscA] = useState("STR");
  const [manualDiscB, setManualDiscB] = useState("MEP");
  const [manualSeverity, setManualSeverity] = useState("major");

  const syncFederatedScene = useCallback(
    async (pid: number) => {
      try {
        const res = await api.get<{ federatedModels: FederatedModelSummary[] }>(
          `/api/projects/${pid}/bim-coordination/federated?include_components=true`,
        );
        const visibleComps: EditableModelComponent[] = [];
        for (const fm of res.federatedModels || []) {
          if (fm.visible && Array.isArray(fm.components)) {
            visibleComps.push(...fm.components);
          }
        }
        setFederatedComponents(visibleComps);
      } catch {
        // Non-fatal during initial load
      }
    },
    [setFederatedComponents],
  );

  const loadSummary = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.get<CoordinationSummaryResponse>(
        `/api/projects/${projectId}/bim-coordination/summary`,
      );
      setData(res);
      await syncFederatedScene(projectId);
    } catch (err) {
      setError(formatApiErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [projectId, syncFederatedScene]);

  useEffect(() => {
    // Fetch coordination data on mount and whenever the saved revision changes.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void loadSummary();
  }, [loadSummary, editor?.baseRevision?.id]);

  const handleRunClashDetection = async () => {
    setRunning(true);
    setError(null);
    setBanner(null);
    try {
      const res = await api.post<CoordinationSummaryResponse>(
        `/api/projects/${projectId}/bim-coordination/run`,
        {
          hard_tolerance_mm: hardTolMm,
          clearance_mm: clearanceMm,
        },
      );
      setData(res);
      const autoRes = res.autoResolvedCount ?? 0;
      const newCnt = res.newClashCount ?? 0;
      setBanner(
        `Checked ${res.activeClashCount} active clashes (${newCnt} new${autoRes > 0 ? `, ${autoRes} auto-resolved` : ""}).`,
      );
      // Clear stale isolation if that issue was auto-resolved
      if (activeClashFocus) {
        const stillOpen = res.issues.find(
          (i) => i.id === activeClashFocus.issueId && i.status !== "resolved",
        );
        if (!stillOpen) setActiveClashFocus(null);
      }
    } catch (err) {
      setError(formatApiErrorMessage(err));
    } finally {
      setRunning(false);
    }
  };

  const handleIfcUpload = async (file: File) => {
    setUploadingIfc(true);
    setError(null);
    setBanner(null);
    try {
      const formData = new FormData();
      formData.append("file", file);
      formData.append("discipline", ifcDiscipline);
      formData.append("name", file.name);
      formData.append("offset_x", "0");
      formData.append("offset_y", "0");
      formData.append("offset_z", String(Number.isFinite(ifcOffsetZ) ? ifcOffsetZ : 0));
      formData.append("rotation_z_deg", "0");

      const res = await authenticatedFetch(
        apiUrl(`/api/projects/${projectId}/bim-coordination/federate-ifc`),
        {
          method: "POST",
          body: formData,
        },
      );
      if (!res.ok) {
        let body: unknown = null;
        try {
          body = await res.json();
        } catch {
          body = null;
        }
        const parsed = parseApiErrorPayload(res.status, body, res.headers.get("X-Request-ID"));
        throw new ApiError(parsed.status, parsed.message, parsed.detail, parsed.requestId, parsed.code);
      }
      const created = (await res.json()) as FederatedModelSummary;
      setBanner(
        `Federated ${created.discipline} model '${file.name}' (${created.componentCount} 3D elements). Run clash check to audit intersections.`,
      );
      await loadSummary();
    } catch (err) {
      setError(formatApiErrorMessage(err));
    } finally {
      setUploadingIfc(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  };

  const handleToggleFederated = async (fm: FederatedModelSummary) => {
    try {
      await api.patch(`/api/projects/${projectId}/bim-coordination/federated/${fm.id}`, {
        visible: !fm.visible,
      });
      await loadSummary();
    } catch (err) {
      setError(formatApiErrorMessage(err));
    }
  };

  const handleDeleteFederated = async (fm: FederatedModelSummary) => {
    try {
      await api.delete(`/api/projects/${projectId}/bim-coordination/federated/${fm.id}`);
      await loadSummary();
    } catch (err) {
      setError(formatApiErrorMessage(err));
    }
  };

  const handlePatchIssue = async (
    issueId: number,
    patch: { status?: string; assigned_to?: string; comment?: string },
  ) => {
    setError(null);
    try {
      const res = await api.patch<{
        issue: CoordinationIssue;
        readinessScore: number;
        activeClashCount: number;
        statusCounts: Record<string, number>;
      }>(`/api/projects/${projectId}/bim-coordination/issues/${issueId}`, patch);
      setData((prev) =>
        prev
          ? {
              ...prev,
              readinessScore: res.readinessScore,
              activeClashCount: res.activeClashCount,
              statusCounts: res.statusCounts,
              issues: prev.issues.map((it) => (it.id === issueId ? res.issue : it)),
            }
          : prev,
      );
      if (patch.comment) {
        setCommentDrafts((d) => ({ ...d, [issueId]: "" }));
      }
    } catch (err) {
      setError(formatApiErrorMessage(err));
    }
  };

  const handleCreateManualIssue = async () => {
    if (manualTitle.trim().length < 3) return;
    setError(null);
    try {
      await api.post(`/api/projects/${projectId}/bim-coordination/issues`, {
        title: manualTitle.trim(),
        description: manualDesc.trim(),
        discipline_a: manualDiscA,
        discipline_b: manualDiscB,
        severity: manualSeverity,
      });
      setManualTitle("");
      setManualDesc("");
      setShowManualForm(false);
      await loadSummary();
    } catch (err) {
      setError(formatApiErrorMessage(err));
    }
  };

  const toggleIsolateIssue = (iss: CoordinationIssue) => {
    if (activeClashFocus?.issueId === iss.id) {
      setActiveClashFocus(null);
      return;
    }
    setActiveClashFocus({
      issueId: iss.id,
      componentAId: iss.componentAId,
      componentBId: iss.componentBId,
      centroid: iss.centroidXyz,
      penetrationMm: iss.penetrationMm,
      label: `CLASH #${iss.id} (${iss.disciplineA}×${iss.disciplineB})`,
    });
  };

  const filteredIssues = useMemo(() => {
    const list = data?.issues ?? [];
    return list.filter((iss) => {
      if (statusFilter === "active" && !["open", "in_review"].includes(iss.status)) return false;
      if (
        statusFilter !== "active" &&
        statusFilter !== "all" &&
        iss.status !== statusFilter
      ) {
        return false;
      }
      if (
        disciplineFilter !== "ALL" &&
        iss.disciplineA !== disciplineFilter &&
        iss.disciplineB !== disciplineFilter
      ) {
        return false;
      }
      return true;
    });
  }, [data?.issues, statusFilter, disciplineFilter]);

  const score = data?.readinessScore ?? 100;
  const scoreColor =
    score >= 85
      ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400"
      : score >= 60
        ? "border-amber-500/40 bg-amber-500/10 text-amber-600 dark:text-amber-400"
        : "border-rose-500/40 bg-rose-500/10 text-rose-600 dark:text-rose-400";

  return (
    <section
      aria-label="BIM Coordination and Clash Detection"
      className="mx-3 my-3 space-y-3 rounded-lg border border-border bg-background p-3 text-xs"
    >
      {/* Header & Readiness Score */}
      <div className="flex items-start justify-between gap-2">
        <div>
          <div className="flex items-center gap-1.5 font-semibold text-foreground">
            <Layers className="size-3.5 text-primary" />
            <span>BIM Coordination &amp; Clash Matrix</span>
          </div>
          <p className="mt-0.5 text-[11px] text-muted-foreground">
            ISO 19650 multi-discipline 3D clash audit, IFC federation &amp; BCF 2.1 issue tracking
          </p>
        </div>
        <div className={`shrink-0 rounded-md border px-2 py-1 text-right ${scoreColor}`}>
          <div className="text-[10px] uppercase tracking-wider opacity-80">Readiness</div>
          <div className="text-sm font-bold leading-tight">{score}/100</div>
        </div>
      </div>

      {/* Active 3D Isolation Banner */}
      {(data?.connectivityIssueCount ?? 0) > 0 && (
        <div
          role="alert"
          data-testid="bim-connectivity-warning"
          className="rounded-md border border-amber-500/40 bg-amber-500/10 px-2.5 py-1.5 text-[11px] text-amber-800 dark:text-amber-200"
        >
          <strong>
            {data?.connectivityIssueCount} floating/disconnected member
            {(data?.connectivityIssueCount ?? 0) === 1 ? "" : "s"} detected
          </strong>
          {data?.floatingComponentIds?.length
            ? `: ${data.floatingComponentIds.slice(0, 4).join(", ")}${data.floatingComponentIds.length > 4 ? "…" : ""}`
            : ""}
          . Readiness score penalized until members connect to a grounded load path.
        </div>
      )}
      {activeClashFocus && (
        <div className="flex items-center justify-between gap-2 rounded-md border border-rose-500/40 bg-rose-500/10 px-2.5 py-1.5 text-[11px]">
          <div className="min-w-0">
            <span className="font-semibold text-rose-600 dark:text-rose-400">
              3D Isolation Active:
            </span>{" "}
            <span className="text-foreground">
              {activeClashFocus.label} — <span className="font-medium text-rose-500">A (Red)</span>{" "}
              vs <span className="font-medium text-amber-500">B (Amber)</span>
            </span>
          </div>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="h-6 shrink-0 px-2 text-[11px]"
            onClick={() => setActiveClashFocus(null)}
          >
            <XCircle className="mr-1 size-3" />
            Clear 3D
          </Button>
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="rounded-md border border-destructive/40 bg-destructive/10 px-2.5 py-1.5 text-[11px] text-destructive"
        >
          {error}
        </div>
      )}

      {banner && (
        <div className="rounded-md border border-primary/30 bg-primary/10 px-2.5 py-1.5 text-[11px] text-foreground">
          {banner}
        </div>
      )}

      {/* Tolerance Settings & Run / BCF Export Toolbar */}
      <div className="space-y-2 rounded-md border border-border bg-background-secondary/50 p-2.5">
        <div className="grid grid-cols-2 gap-2">
          <label className="space-y-1">
            <span className="text-[10px] font-medium text-muted-foreground">
              Hard Clash Tolerance (mm)
            </span>
            <Input
              type="number"
              min={0}
              max={250}
              step={1}
              value={hardTolMm}
              onChange={(e) => setHardTolMm(Math.max(0, Number(e.target.value) || 0))}
              className="h-7 text-xs"
            />
          </label>
          <label className="space-y-1">
            <span className="text-[10px] font-medium text-muted-foreground">
              MEP Clearance Envelope (mm)
            </span>
            <Input
              type="number"
              min={0}
              max={500}
              step={5}
              value={clearanceMm}
              onChange={(e) => setClearanceMm(Math.max(0, Number(e.target.value) || 0))}
              className="h-7 text-xs"
            />
          </label>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <Button
            type="button"
            size="sm"
            className="min-h-7 h-auto min-w-[10.5rem] flex-1 whitespace-nowrap px-2.5 py-1 text-xs"
            disabled={running || loading}
            onClick={handleRunClashDetection}
          >
            <Play className="mr-1 size-3" />
            {running ? "Scanning 3D Geometry…" : "Run 3D Clash Detection"}
          </Button>
          <DownloadButton
            variant="secondary"
            size="sm"
            className="h-7 px-2 text-[11px]"
            path={`/api/projects/${projectId}/bim-coordination/export.bcfzip`}
            filename={`project_${projectId}_coordination.bcfzip`}
            title="Export buildingSMART BCF 2.1 (.bcfzip) for Revit, Navisworks, Tekla & BIMcollab"
          >
            <Download className="mr-1 size-3" />
            BCF 2.1
          </DownloadButton>
          <DownloadButton
            variant="secondary"
            size="sm"
            className="h-7 px-2 text-[11px]"
            path={`/api/projects/${projectId}/bim-coordination/export.csv`}
            filename={`project_${projectId}_clash_schedule.csv`}
            title="Export coordination clash schedule as CSV"
          >
            <Download className="mr-1 size-3" />
            CSV
          </DownloadButton>
        </div>
      </div>

      {/* 5x5 Discipline Clash Matrix */}
      <div className="space-y-1.5">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-semibold text-foreground">
            5×5 Discipline Clash Matrix
          </span>
          {disciplineFilter !== "ALL" && (
            <button
              type="button"
              onClick={() => setDisciplineFilter("ALL")}
              className="text-[10px] font-medium text-primary hover:underline"
            >
              Reset filter ({disciplineFilter})
            </button>
          )}
        </div>
        <div className="overflow-x-auto rounded-md border border-border">
          <table className="w-full border-collapse text-center text-[10px]">
            <thead>
              <tr className="border-b border-border bg-muted/40">
                <th className="px-1.5 py-1 text-left font-medium text-muted-foreground">Disc.</th>
                {DISCIPLINES.map((d) => (
                  <th key={d} className="px-1 py-1 font-semibold text-foreground">
                    <div>{d}</div>
                    <div className="font-normal text-muted-foreground">
                      ({data?.disciplineCounts?.[d] ?? 0})
                    </div>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {DISCIPLINES.map((rowD) => (
                <tr key={rowD} className="border-b border-border/60 last:border-b-0">
                  <td className="px-1.5 py-1 text-left font-semibold text-foreground">{rowD}</td>
                  {DISCIPLINES.map((colD) => {
                    const count = data?.matrix?.[rowD]?.[colD] ?? 0;
                    const hot = count > 0;
                    return (
                      <td key={colD} className="p-1">
                        <button
                          type="button"
                          onClick={() =>
                            setDisciplineFilter((cur) => (cur === rowD ? "ALL" : rowD))
                          }
                          className={`inline-flex min-w-[26px] items-center justify-center rounded px-1 py-0.5 font-semibold transition ${
                            hot
                              ? "bg-rose-500/15 text-rose-600 hover:bg-rose-500/25 dark:text-rose-400"
                              : "text-muted-foreground/60 hover:bg-muted"
                          }`}
                          title={`${rowD} × ${colD}: ${count} active clashes`}
                        >
                          {count}
                        </button>
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* External IFC Discipline Federation */}
      <details className="rounded-md border border-border bg-background-secondary/30 p-2">
        <summary className="cursor-pointer select-none text-[11px] font-semibold text-foreground">
          Federate External IFC Models ({data?.federatedModels?.length ?? 0} linked)
        </summary>
        <div className="mt-2 space-y-2">
          <p className="text-[11px] text-muted-foreground">
            Link external Revit / ArchiCAD / Tekla IFC4 files (MEP pipes, HVAC ducts, architectural
            walls) to run cross-discipline 3D clash detection.
          </p>
          <div className="flex flex-wrap items-end gap-1.5">
            <label className="space-y-0.5">
              <span className="text-[10px] text-muted-foreground">Discipline</span>
              <select
                aria-label="Federated IFC discipline"
                value={ifcDiscipline}
                onChange={(e) => setIfcDiscipline(e.target.value)}
                className="block h-7 rounded-md border border-border bg-background px-2 text-xs"
              >
                <option value="MEP">MEP (Pipes / Ducts)</option>
                <option value="ARCH">ARCH (Envelope / Walls)</option>
                <option value="STR">STR (Secondary Structure)</option>
                <option value="GEO">GEO (Subsurface / Utilities)</option>
              </select>
            </label>
            <label className="w-20 space-y-0.5">
              <span className="text-[10px] text-muted-foreground">Z Offset (m)</span>
              <Input
                type="number"
                step={0.1}
                value={ifcOffsetZ}
                onChange={(e) => setIfcOffsetZ(Number(e.target.value) || 0)}
                className="h-7 text-xs"
              />
            </label>
            <input
              ref={fileInputRef}
              type="file"
              accept=".ifc"
              className="hidden"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) void handleIfcUpload(f);
              }}
            />
            <Button
              type="button"
              variant="secondary"
              size="sm"
              className="h-7 text-xs"
              disabled={uploadingIfc}
              onClick={() => fileInputRef.current?.click()}
            >
              <FileUp className="mr-1 size-3" />
              {uploadingIfc ? "Importing IFC…" : "Link .IFC File"}
            </Button>
          </div>

          {(data?.federatedModels?.length ?? 0) > 0 && (
            <ul className="space-y-1 pt-1">
              {data!.federatedModels.map((fm) => (
                <li
                  key={fm.id}
                  className="flex items-center justify-between gap-2 rounded border border-border bg-background px-2 py-1"
                >
                  <div className="min-w-0">
                    <div className="truncate font-medium text-foreground">
                      <span className="mr-1.5 rounded bg-primary/15 px-1 py-0.5 text-[10px] font-bold text-primary">
                        {fm.discipline}
                      </span>
                      {fm.name}
                    </div>
                    <div className="text-[10px] text-muted-foreground">
                      {fm.componentCount} elements · ΔZ {fm.offsetXyz[2].toFixed(2)} m
                    </div>
                  </div>
                  <div className="flex shrink-0 items-center gap-1">
                    <button
                      type="button"
                      onClick={() => void handleToggleFederated(fm)}
                      className="rounded p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
                      title={fm.visible ? "Hide federated overlay" : "Show federated overlay"}
                    >
                      {fm.visible ? <Eye className="size-3.5" /> : <EyeOff className="size-3.5" />}
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleDeleteFederated(fm)}
                      className="rounded p-1 text-muted-foreground hover:bg-destructive/10 hover:text-destructive"
                      title="Remove federated IFC model"
                    >
                      <Trash2 className="size-3.5" />
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>
      </details>

      {/* Tracked BCF Issues Header & Status Filters */}
      <div className="space-y-2">
        <div className="flex items-center justify-between">
          <span className="text-[11px] font-semibold text-foreground">
            Coordination Issues ({filteredIssues.length})
          </span>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="h-6 px-2 text-[11px]"
            onClick={() => setShowManualForm((v) => !v)}
          >
            <Plus className="mr-1 size-3" />
            Log RFI
          </Button>
        </div>

        {showManualForm && (
          <div className="space-y-2 rounded-md border border-border bg-muted/30 p-2">
            <Input
              placeholder="Coordination RFI title (e.g., Sleeve required at Grid B3)"
              value={manualTitle}
              onChange={(e) => setManualTitle(e.target.value)}
              className="h-7 text-xs"
            />
            <Input
              placeholder="Description / proposed resolution"
              value={manualDesc}
              onChange={(e) => setManualDesc(e.target.value)}
              className="h-7 text-xs"
            />
            <div className="flex items-center gap-1.5">
              <select
                value={manualDiscA}
                onChange={(e) => setManualDiscA(e.target.value)}
                className="h-7 rounded border border-border bg-background px-1.5 text-[11px]"
              >
                {DISCIPLINES.map((d) => (
                  <option key={d} value={d}>
                    {d}
                  </option>
                ))}
              </select>
              <span>×</span>
              <select
                value={manualDiscB}
                onChange={(e) => setManualDiscB(e.target.value)}
                className="h-7 rounded border border-border bg-background px-1.5 text-[11px]"
              >
                {DISCIPLINES.map((d) => (
                  <option key={d} value={d}>
                    {d}
                  </option>
                ))}
              </select>
              <select
                value={manualSeverity}
                onChange={(e) => setManualSeverity(e.target.value)}
                className="h-7 rounded border border-border bg-background px-1.5 text-[11px]"
              >
                <option value="critical">Critical</option>
                <option value="major">Major</option>
                <option value="minor">Minor</option>
              </select>
              <Button
                type="button"
                size="sm"
                className="ml-auto h-7 text-xs"
                onClick={() => void handleCreateManualIssue()}
              >
                Create
              </Button>
            </div>
          </div>
        )}

        <div className="flex flex-wrap gap-1">
          {[
            { id: "active", label: `Active (${data?.activeClashCount ?? 0})` },
            { id: "open", label: `Open (${data?.statusCounts?.open ?? 0})` },
            { id: "in_review", label: `In Review (${data?.statusCounts?.in_review ?? 0})` },
            { id: "resolved", label: `Resolved (${data?.statusCounts?.resolved ?? 0})` },
            {
              id: "approved_exception",
              label: `Exceptions (${data?.statusCounts?.approved_exception ?? 0})`,
            },
            { id: "all", label: "All" },
          ].map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setStatusFilter(tab.id)}
              className={`rounded-full border px-2 py-0.5 text-[10px] font-medium transition ${
                statusFilter === tab.id
                  ? "border-primary bg-primary/15 text-primary"
                  : "border-border text-muted-foreground hover:text-foreground"
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        {/* Issue Cards */}
        {filteredIssues.length === 0 ? (
          <div className="flex items-center gap-2 rounded-md border border-dashed border-border px-3 py-4 text-[11px] text-muted-foreground">
            <CheckCircle2 className="size-4 shrink-0 text-emerald-500" />
            <span>
              {(data?.issues?.length ?? 0) === 0
                ? "No clashes logged yet. Click 'Run 3D Clash Detection' to audit multi-discipline clearances."
                : "No coordination issues match the current filter."}
            </span>
          </div>
        ) : (
          <div className="max-h-[420px] space-y-2 overflow-y-auto pr-0.5">
            {filteredIssues.map((iss) => {
              const isIsolated = activeClashFocus?.issueId === iss.id;
              const isExpanded = expandedIssueId === iss.id;
              const sevBadge =
                iss.severity === "critical"
                  ? "bg-rose-500/15 text-rose-600 dark:text-rose-400"
                  : iss.severity === "major"
                    ? "bg-amber-500/15 text-amber-600 dark:text-amber-400"
                    : "bg-sky-500/15 text-sky-600 dark:text-sky-400";

              return (
                <div
                  key={iss.id}
                  className={`space-y-1.5 rounded-md border p-2 transition ${
                    isIsolated
                      ? "border-rose-500 bg-rose-500/5"
                      : "border-border bg-background-secondary/40"
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-1">
                      <span
                        className={`rounded px-1.5 py-0.5 text-[10px] font-bold uppercase ${sevBadge}`}
                      >
                        {iss.severity}
                      </span>
                      <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] font-semibold">
                        {iss.disciplineA}×{iss.disciplineB}
                      </span>
                      <span className="text-[10px] uppercase text-muted-foreground">
                        {iss.clashType}
                        {iss.penetrationMm > 0 ? ` · ${iss.penetrationMm.toFixed(1)} mm` : ""}
                      </span>
                    </div>
                    {iss.componentAId && (
                      <Button
                        type="button"
                        variant={isIsolated ? "accent" : "secondary"}
                        size="sm"
                        className="h-6 shrink-0 px-2 text-[10px]"
                        onClick={() => toggleIsolateIssue(iss)}
                      >
                        <Crosshair className="mr-1 size-3" />
                        {isIsolated ? "Isolated" : "Isolate 3D"}
                      </Button>
                    )}
                  </div>

                  <div className="font-medium leading-snug text-foreground">{iss.title}</div>

                  {(iss.componentAName || iss.componentBName) && (
                    <div className="flex flex-wrap items-center gap-x-3 gap-y-0.5 text-[10px] text-muted-foreground">
                      {iss.componentAName && (
                        <span className="inline-flex items-center gap-1">
                          <span className="inline-block size-2 rounded-full bg-rose-500" />
                          A: {iss.componentAName}
                        </span>
                      )}
                      {iss.componentBName && (
                        <span className="inline-flex items-center gap-1">
                          <span className="inline-block size-2 rounded-full bg-amber-500" />
                          B: {iss.componentBName}
                        </span>
                      )}
                      <span>
                        XYZ ({iss.centroidXyz[0].toFixed(1)}, {iss.centroidXyz[1].toFixed(1)},{" "}
                        {iss.centroidXyz[2].toFixed(1)}) m
                      </span>
                    </div>
                  )}

                  <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                    <select
                      aria-label={`Status for issue ${iss.id}`}
                      value={iss.status}
                      onChange={(e) =>
                        void handlePatchIssue(iss.id, { status: e.target.value })
                      }
                      className="h-6 rounded border border-border bg-background px-1.5 text-[10px]"
                    >
                      <option value="open">Open</option>
                      <option value="in_review">In Review</option>
                      <option value="resolved">Resolved</option>
                      <option value="approved_exception">Approved Exception</option>
                    </select>

                    <input
                      type="text"
                      placeholder="Assignee…"
                      value={assigneeDrafts[iss.id] ?? iss.assignedTo}
                      onChange={(e) =>
                        setAssigneeDrafts((d) => ({ ...d, [iss.id]: e.target.value }))
                      }
                      onBlur={() => {
                        const nextVal = assigneeDrafts[iss.id];
                        if (nextVal !== undefined && nextVal !== iss.assignedTo) {
                          void handlePatchIssue(iss.id, { assigned_to: nextVal });
                        }
                      }}
                      className="h-6 min-w-0 flex-1 rounded border border-border bg-background px-1.5 text-[10px]"
                    />

                    <button
                      type="button"
                      onClick={() => setExpandedIssueId(isExpanded ? null : iss.id)}
                      className="inline-flex items-center gap-1 rounded border border-border px-1.5 py-0.5 text-[10px] text-muted-foreground hover:text-foreground"
                    >
                      <MessageSquarePlus className="size-3" />
                      {iss.comments.length}
                    </button>
                  </div>

                  {isExpanded && (
                    <div className="space-y-1.5 border-t border-border/60 pt-1.5 text-[11px]">
                      {iss.description && (
                        <p className="text-[10px] leading-relaxed text-muted-foreground">
                          {iss.description}
                        </p>
                      )}
                      {iss.comments.length > 0 && (
                        <ul className="space-y-1">
                          {iss.comments.map((c, idx) => (
                            <li
                              key={idx}
                              className="rounded bg-muted/50 px-2 py-1 text-[10px]"
                            >
                              <span className="font-semibold text-foreground">{c.author}:</span>{" "}
                              <span className="text-muted-foreground">{c.text}</span>
                            </li>
                          ))}
                        </ul>
                      )}
                      <div className="flex items-center gap-1">
                        <Input
                          placeholder="Add BCF coordination note…"
                          value={commentDrafts[iss.id] ?? ""}
                          onChange={(e) =>
                            setCommentDrafts((d) => ({ ...d, [iss.id]: e.target.value }))
                          }
                          className="h-6 text-[11px]"
                        />
                        <Button
                          type="button"
                          size="sm"
                          className="h-6 px-2 text-[10px]"
                          onClick={() => {
                            const txt = (commentDrafts[iss.id] ?? "").trim();
                            if (txt) void handlePatchIssue(iss.id, { comment: txt });
                          }}
                        >
                          Post
                        </Button>
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </section>
  );
}
