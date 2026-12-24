"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowRight,
  Calculator,
  Check,
  ExternalLink,
  FileDown,
  Folder,
  MoreHorizontal,
  Pencil,
  SearchX,
  Search,
  Plus,
  Trash2,
  X,
} from "lucide-react";
import { ContentSkeleton, InlineSpinner } from "@/components/ui/loading-feedback";
import { toast } from "@/lib/toast";
import ProjectReturnLink from "./ProjectReturnLink";
import DashboardSidebar from "./DashboardSidebar";
import NewProjectDialog from "./NewProjectDialog";
import ProjectCardPreview, { type ProjectPreviewGeometry } from "./ProjectCardPreview";
import {
  DASHBOARD_ICON_LABELS,
  DashboardProjectIcon,
  inferDashboardIconKey,
} from "./DashboardIconLibrary";
import "./dashboard-hub.css";
import { api } from "@/lib/api";
import {
  CONSTRUCTION_LABELS,
  type ConstructionType,
} from "@/lib/construction";
import { assetDefinition } from "@/lib/asset-types";
import type { StudioOverviewCard, StudioOverviewResponse } from "@/lib/studio-collab-api";
import { STUDIO_LIST } from "@/lib/studio-registry";
import type { Project, ProjectFolder } from "@/lib/types";

type FolderFilter = "all" | "unfiled" | number;

function projectLocation(project: Project) {
  if (project.location_name) return project.location_name;
  return project.center_lat != null && project.center_lng != null
    ? `${project.center_lat.toFixed(4)}, ${project.center_lng.toFixed(4)}`
    : "Location not saved";
}

function relativeUpdate(value: string) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Recently updated";
  return new Intl.RelativeTimeFormat("en", { numeric: "auto" }).format(
    Math.round((date.getTime() - Date.now()) / 86_400_000),
    "day",
  );
}

function typeLabel(type: ConstructionType, projectName?: string) {
  const inferred = inferDashboardIconKey(type, projectName);
  if (!type || type === ("unclassified" as ConstructionType)) {
    return inferred !== "workspace" ? DASHBOARD_ICON_LABELS[inferred] : "Project";
  }
  if (type === "building" && inferred !== "building" && inferred !== "workspace") {
    return DASHBOARD_ICON_LABELS[inferred];
  }
  return assetDefinition(type)?.name ?? CONSTRUCTION_LABELS[type] ?? type;
}

export default function CreativeDashboard() {
  const searchRef = useRef<HTMLInputElement>(null);
  const newProjectButton = useRef<HTMLButtonElement>(null);
  const [newProjectOpen, setNewProjectOpen] = useState(false);
  const [initialTemplate, setInitialTemplate] = useState("unclassified");

  const [recentOnly,setRecentOnly] = useState(true);

  const [projects, setProjects] = useState<Project[] | null>(null);
  const [folders, setFolders] = useState<ProjectFolder[]>([]);
  const [previewGeometries, setPreviewGeometries] = useState<Record<string, ProjectPreviewGeometry>>({});
  const [query, setQuery] = useState("");
  const [folderFilter, setFolderFilter] = useState<FolderFilter>("all");
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const loadingRef = useRef(false);
  const mutations = useRef(new Set<number>());
  const [pendingProjects, setPendingProjects] = useState<Set<number>>(new Set());
  const [activeMenu, setActiveMenu] = useState<number | null>(null);
  const [studioOverviews, setStudioOverviews] = useState<Record<number, StudioOverviewResponse>>({});
  const fetchedOverviewsRef = useRef(new Set<number>());
  const [renameDialog, setRenameDialog] = useState<Project | null>(null);
  const [renameValue, setRenameValue] = useState("");
  const [renameError, setRenameError] = useState<string | null>(null);
  const [savingRename, setSavingRename] = useState(false);
  const [deleteDialog, setDeleteDialog] = useState<Project | null>(null);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [deletingProject, setDeletingProject] = useState(false);

  const [folderDialog, setFolderDialog] = useState<
    { kind: "create" } | { kind: "rename"; folder: ProjectFolder } | null
  >(null);
  const [folderName, setFolderName] = useState("");
  const [folderError, setFolderError] = useState<string | null>(null);
  const [savingFolder, setSavingFolder] = useState(false);
  const folderSubmitting = useRef(false);
  const folderReturnFocus = useRef<HTMLElement | null>(null);

  useEffect(() => {
    const onPointerDown = (event: MouseEvent) => {
      const target = event.target as HTMLElement | null;
      if (target && !target.closest("[data-card-menu]") && !target.closest("[data-card-menu-btn]")) {
        setActiveMenu(null);
      }
    };
    window.addEventListener("mousedown", onPointerDown);
    return () => window.removeEventListener("mousedown", onPointerDown);
  }, []);
  useEffect(() => {
    const key = (event: KeyboardEvent) => {
      if (event.defaultPrevented) return;
      const dialog = (event.target instanceof HTMLElement ? event.target.closest('[role="dialog"]') : null) ?? document.querySelector('[role="dialog"]');
      if (dialog) {
        if (event.key === "Escape" && dialog.getAttribute("aria-labelledby") === "folder-dialog-title" && !folderSubmitting.current) {
          event.preventDefault(); setFolderDialog(null);
        }
        if (event.key === "Escape" && dialog.getAttribute("aria-labelledby") === "rename-dialog-title" && !savingRename) {
          event.preventDefault(); setRenameDialog(null);
        }
        return;
      }
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") { event.preventDefault(); searchRef.current?.focus(); }
      if (event.key === "Escape") {
        setActiveMenu(null);
        setFolderDialog(null);
        setRenameDialog(null);
        if (!deletingProject) setDeleteDialog(null);
      }
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [savingRename, deletingProject]);
  useEffect(() => {
    if (!folderDialog) return;
    const previous = folderReturnFocus.current;
    const trapFocus = (event: KeyboardEvent) => {
      if (event.key !== "Tab") return;
      const dialog = document.querySelector<HTMLElement>('[role="dialog"]');
      const controls = dialog?.querySelectorAll<HTMLElement>('a[href], button:not([disabled]), input, select');
      if (!controls?.length) return;
      const first = controls[0];
      const last = controls[controls.length - 1];
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
    };
    window.addEventListener("keydown", trapFocus);
    return () => { window.removeEventListener("keydown", trapFocus); previous?.focus(); };
  }, [folderDialog]);

  const load = useCallback(async () => {
    if (loadingRef.current || mutations.current.size) return;
    loadingRef.current = true;
    setRefreshing(true);
    try {
      const [savedProjects, savedFolders, savedPreviews] = await Promise.all([
        api.get<Project[]>("/api/projects"),
        api.get<ProjectFolder[]>("/api/project-folders"),
        api.get<Record<string, ProjectPreviewGeometry>>("/api/projects/preview-geometries").catch(() => ({})),
      ]);
      setProjects(savedProjects);
      setFolders(savedFolders);
      setPreviewGeometries(savedPreviews ?? {});
      setError(null);
    } catch {
      // Preserve previously loaded data during a recoverable refresh failure.
      setError(
        "Saved projects are unavailable. You can retry or create a new project when the backend is available.",
      );
    } finally {
      loadingRef.current = false;
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load]);

  // The desktop product bar owns global search; the dashboard owns the result set.
  useEffect(() => {
    const onSearch = (event: Event) => {
      setQuery((event as CustomEvent<string>).detail ?? "");
    };
    window.addEventListener("geoai:project-search", onSearch);
    return () =>
      window.removeEventListener("geoai:project-search", onSearch);
  }, []);

  const constructionProjects = useMemo(
    () =>
      (projects ?? []),
    [projects],
  );

  const visibleProjects = useMemo(() => {
    const search = query.trim().toLowerCase();
    return constructionProjects
      .filter((project) => {
        if (folderFilter === "all") return true;
        if (folderFilter === "unfiled") return project.folder_id == null;
        return project.folder_id === folderFilter;
      })
      .filter((project) =>
        search
          ? `${project.name} ${projectLocation(project)} ${project.project_type}`
              .toLowerCase()
              .includes(search)
          : true,
      )
      .sort(
        (a, b) =>
          new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime(),
      );
  }, [constructionProjects, folderFilter, query]);

  const displayedProjects = useMemo(
    () => (recentOnly ? visibleProjects.slice(0, 6) : visibleProjects),
    [recentOnly, visibleProjects],
  );

  const hasActiveFilter =
    Boolean(query.trim()) || folderFilter !== "all";

  const pending = (id: number, busy: boolean) => {
    if (busy) mutations.current.add(id); else mutations.current.delete(id);
    setPendingProjects(new Set(mutations.current));
  };

  const moveProject = async (project: Project, folderId: number | null) => {
    if (loadingRef.current || mutations.current.has(project.id)) return;
    pending(project.id, true);
    setActiveMenu(null);
    const previousFolder = project.folder_id;
    setProjects(current => current?.map(item => item.id === project.id ? { ...item, folder_id: folderId } : item) ?? current);
    try {
      const updated = await api.put<Project>(`/api/projects/${project.id}`, { folder_id: folderId });
      setProjects(current => current?.map(item => item.id === project.id ? updated : item) ?? current);
      toast("Project folder updated", { variant: "success" });
    } catch (err) {
      setProjects(current => current?.map(item => item.id === project.id ? { ...item, folder_id: previousFolder } : item) ?? current);
      const detail = err instanceof Error && err.message ? `${err.message} — ` : "";
      const message = `${detail}The project folder could not be updated; the previous folder was restored.`;
      setError(message);
      toast(message, { variant: "error" });
    } finally { pending(project.id, false); }
  };

  const openDeleteDialog = (project: Project) => {
    setActiveMenu(null);
    setDeleteError(null);
    setDeleteDialog(project);
  };

  const confirmDeleteProject = async () => {
    if (!deleteDialog || deletingProject || mutations.current.has(deleteDialog.id)) return;
    const project = deleteDialog;
    setDeletingProject(true);
    setDeleteError(null);
    pending(project.id, true);
    try {
      await api.delete(`/api/projects/${project.id}?force=true`);
      setProjects(current => current?.filter(item => item.id !== project.id) ?? current);
      setDeleteDialog(null);
      toast(`Deleted “${project.name}”`, { variant: "success" });
    } catch (err) {
      const message =
        err instanceof Error && err.message
          ? err.message
          : "The project could not be deleted. Please try again.";
      setDeleteError(message);
      toast(message, { variant: "error" });
    } finally {
      pending(project.id, false);
      setDeletingProject(false);
    }
  };

  const openRenameDialog = (project: Project) => {
    setActiveMenu(null);
    setRenameError(null);
    setRenameValue(project.name);
    setRenameDialog(project);
  };

  const saveRenameProject = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!renameDialog || savingRename) return;
    const trimmed = renameValue.trim();
    if (!trimmed || trimmed.length > 255) return;
    setSavingRename(true);
    setRenameError(null);
    pending(renameDialog.id, true);
    try {
      const updated = await api.put<Project>(`/api/projects/${renameDialog.id}`, { name: trimmed });
      setProjects(current => current?.map(item => item.id === renameDialog.id ? updated : item) ?? current);
      setRenameDialog(null);
      toast("Project renamed", { variant: "success" });
    } catch (err) {
      setRenameError(err instanceof Error ? err.message : "Could not rename project.");
    } finally {
      pending(renameDialog.id, false);
      setSavingRename(false);
    }
  };

  const openFolderDialog = (folder?: ProjectFolder) => {
    folderReturnFocus.current = document.activeElement as HTMLElement | null;
    setFolderError(null);
    setFolderName(folder?.name ?? "");
    setFolderDialog(folder ? { kind: "rename", folder } : { kind: "create" });
  };

  const saveFolder = async (event: React.FormEvent) => {
    event.preventDefault();
    const trimmedName = folderName.trim();
    if (!folderDialog || !trimmedName || trimmedName.length > 80 || folderSubmitting.current) return;
    folderSubmitting.current = true;
    setFolderError(null);
    setSavingFolder(true);
    try {
      if (folderDialog.kind === "create") {
        const folder = await api.post<ProjectFolder>("/api/project-folders", {
          name: trimmedName,
        });
        setFolders((current) =>
          [...current, folder].sort((a, b) => a.name.localeCompare(b.name)),
        );
      } else {
        const folder = await api.put<ProjectFolder>(
          `/api/project-folders/${folderDialog.folder.id}`,
          { name: trimmedName },
        );
        setFolders((current) =>
          current
            .map((item) => (item.id === folder.id ? folder : item))
            .sort((a, b) => a.name.localeCompare(b.name)),
        );
      }
      setFolderDialog(null);
    } catch {
      setFolderError("That folder name is unavailable. Try another name.");
    } finally {
      folderSubmitting.current = false;
      setSavingFolder(false);
    }
  };

  const deleteFolder = async (folder: ProjectFolder) => {
    if (
      !window.confirm(
        `Delete “${folder.name}”? Its projects will stay available as Unfiled.`,
      )
    )
      return;
    try {
      await api.delete(`/api/project-folders/${folder.id}`);
      setFolders((current) => current.filter((item) => item.id !== folder.id));
      setProjects(
        (current) =>
          current?.map((project) =>
            project.folder_id === folder.id
              ? { ...project, folder_id: null }
              : project,
          ) ?? current,
      );
      if (folderFilter === folder.id) setFolderFilter("all");
    } catch {
      setError("The folder could not be deleted. Please try again.");
    }
  };

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    if (!params.has("newProject") && !params.has("template")) return;
    const tpl = params.get("template")?.trim();
    if (tpl) {
      queueMicrotask(() => {
        setInitialTemplate(tpl);
        setNewProjectOpen(true);
      });
    } else if (params.get("newProject") === "1") {
      queueMicrotask(() => setNewProjectOpen(true));
    }
    const url = new URL(window.location.href);
    url.searchParams.delete("newProject");
    url.searchParams.delete("template");
    window.history.replaceState(window.history.state, "", url.pathname + url.search + url.hash);
  }, []);

  useEffect(() => {
    if (!displayedProjects.length) return;
    let active = true;
    const missing = displayedProjects.filter((p) => !fetchedOverviewsRef.current.has(p.id));
    if (!missing.length) return;
    for (const p of missing) {
      fetchedOverviewsRef.current.add(p.id);
      void api
        .get<StudioOverviewResponse>(`/api/v2/projects/${p.id}/studios/overview`)
        .then((res) => {
          if (!active || !res || typeof res !== "object" || !("studios" in res) || !res.studios) {
            return;
          }
          setStudioOverviews((prev) => ({ ...prev, [p.id]: res }));
        })
        .catch(() => {
          // Non-fatal when studio overview endpoint is unavailable
        });
    }
    return () => {
      active = false;
    };
  }, [displayedProjects]);
  return (
    <div className="geo-dashboard-hub">
      <DashboardSidebar folders={folders} selected={folderFilter} onFolder={id=>{setFolderFilter(id);setRecentOnly(false);}} onManage={openFolderDialog}/>
      <div className="hub-main">
        <header className="hub-toolbar"><label className="hub-search"><Search size={16}/><input ref={searchRef} type="search" aria-label="Search projects" placeholder="Search projects..." value={query} onChange={event=>{setQuery(event.target.value); if(event.target.value) setRecentOnly(false);}}/></label><div className="hub-toolbar-actions"><button ref={newProjectButton} className="hub-primary" onClick={() => setNewProjectOpen(true)}><Plus size={16}/>New project</button></div></header>
        <div className="hub-content hub-command-center">
          <ProjectReturnLink projects={projects} />
          <section id="hub-concepts" className="hub-all-concepts" aria-label="Saved projects"><div className="hub-collection-heading"><h2>{recentOnly ? "Recent projects" : folderFilter === "unfiled" ? "Unfiled projects" : "Saved projects"}</h2></div>
          <div className="hub-filters"><span className="hub-collection-count">{projects===null?"—":`${displayedProjects.length} ${displayedProjects.length===1?"project":"projects"}`}</span><div className="hub-filter-tabs"><button type="button" aria-pressed={recentOnly} onClick={()=>{setRecentOnly(true);setFolderFilter("all");}}>Recent</button><button type="button" aria-pressed={folderFilter==="all"&&!recentOnly} onClick={()=>{setFolderFilter("all");setRecentOnly(false);}}>All</button><button type="button" aria-pressed={folderFilter==="unfiled"} onClick={()=>{setFolderFilter("unfiled");setRecentOnly(false);}}>Unfiled</button></div>{typeof folderFilter==="number"&&<button type="button" className="hub-folder-chip" onClick={()=>setFolderFilter("all")}>{folders.find(f=>f.id===folderFilter)?.name}<X size={12}/></button>}</div>
          {error && (
            <div role="alert" className="mt-5 flex items-center justify-between gap-3 rounded-xl border border-warning/25 bg-warning/10 px-4 py-3 text-sm text-warning-text">
              <span>{error}</span>
              <button
                type="button"
                onClick={() => void load()}
                disabled={refreshing}
                aria-busy={refreshing}
                className="font-semibold underline underline-offset-2"
              >
                {refreshing && <InlineSpinner />} {refreshing ? "Retrying…" : "Retry"}
              </button>
            </div>
          )}

          {projects === null && !error && <ContentSkeleton label="Loading saved projects…" />}

          {projects !== null && visibleProjects.length === 0 && !error && (
            <div className="mt-5 rounded-2xl border border-dashed border-border bg-card px-7 py-14 text-center">
              {hasActiveFilter ? (
                <SearchX className="mx-auto size-6 text-primary" />
              ) : (
                <Folder className="mx-auto size-6 text-primary" />
              )}
              <h3 className="mt-3 font-semibold text-foreground">
                {hasActiveFilter
                  ? "No matching projects"
                  : "No projects yet"}
              </h3>
              <p className="mx-auto mt-2 max-w-md text-sm leading-6 text-muted-foreground">
                {hasActiveFilter
                  ? "Adjust the search or folder filters to see other saved projects."
                  : "Create a project with a name. Select a site and discuss your ideas inside the workspace."}
              </p>
              {hasActiveFilter ? (
                <button
                  type="button"
                  onClick={() => {
                    setQuery("");
                    setFolderFilter("all");
                  }}
                  className="mt-5 inline-flex rounded-xl border border-border bg-background px-4 py-2.5 text-sm font-semibold text-foreground transition hover:border-primary/45"
                >
                  Clear filters
                </button>
              ) : (
                <button onClick={() => setNewProjectOpen(true)} className="mt-5 inline-flex rounded-xl bg-primary px-4 py-2.5 text-sm font-semibold text-primary-foreground">New Project</button>
              )}
            </div>
          )}

          {displayedProjects.length > 0 && (
            <div className="hub-concept-grid">
              {displayedProjects.map((project) => {
                const type = project.project_type as ConstructionType;
                const folder = folders.find(
                  (item) => item.id === project.folder_id,
                );
                const previewGeometry = previewGeometries[String(project.id)] ?? null;
                const iconKey = inferDashboardIconKey(type, project.name);
                return (
                  <article
                    key={project.id}
                    aria-busy={pendingProjects.has(project.id)}
                    className={`hub-concept-card group cursor-pointer ${activeMenu === project.id ? "is-menu-open" : ""}`}
                  >
                    <div className="hub-card-bg" aria-hidden="true">
                      <ProjectCardPreview
                        geometry={previewGeometry}
                        boundary={project.boundary_geojson}
                        alignment={project.alignment_geojson}
                      />
                      <div className="hub-card-bg-scrim" />
                    </div>
                    <div className="hub-card-top">
                      <span
                        className="hub-card-badge"
                        title={typeLabel(type, project.name)}
                        aria-label={typeLabel(type, project.name)}
                      >
                        <DashboardProjectIcon iconKey={iconKey} className="size-5 text-[#0F766E] dark:text-white" />
                      </span>
                      <button
                        type="button"
                        data-card-menu-btn
                        onClick={(e) => {
                          e.stopPropagation();
                          setActiveMenu((current) =>
                            current === project.id ? null : project.id,
                          );
                        }}
                        disabled={refreshing || pendingProjects.has(project.id)}
                        aria-label={`Project options for ${project.name}`}
                        title={`Project options for ${project.name}`}
                        aria-expanded={activeMenu === project.id}
                        className="hub-card-menu-btn relative z-20"
                      >
                        {pendingProjects.has(project.id) ? <InlineSpinner /> : <MoreHorizontal className="size-4" />}
                      </button>
                    </div>
                    <Link
                      href={`/projects/${project.id}/workspace`}
                      aria-label={`Open ${project.name} workspace`}
                      className="hub-concept-link after:absolute after:inset-0 after:z-[1] after:content-[''] focus-visible:outline-none focus-visible:after:rounded-[16px] focus-visible:after:ring-1 focus-visible:after:ring-white/50"
                    >
                      <h3 className="line-clamp-2 font-semibold leading-snug text-foreground">
                        {project.name}
                      </h3>
                      <div className="hub-card-foot">
                        <span className="hub-card-meta">
                          {project.status && (
                            <span
                              data-status={project.status.toLowerCase()}
                              className="hub-card-status"
                            >
                              {project.status.replaceAll("_", " ")}
                            </span>
                          )}
                          {project.status && <span aria-hidden="true">·</span>}
                          <span>{relativeUpdate(project.updated_at)}</span>
                          {folder?.name && <span>· {folder.name}</span>}
                        </span>
                      </div>
                    </Link>
                    <div
                      aria-label={`Studios for ${project.name}`}
                      className="relative z-20 -mx-[20px] -mb-[18px] mt-4 grid grid-cols-4 divide-x divide-slate-200 overflow-hidden rounded-b-[15px] border-t border-slate-200 bg-slate-50/92 backdrop-blur-sm dark:divide-[#383C44] dark:border-[#383C44] dark:bg-[#1E2024]/92"
                    >
                      {STUDIO_LIST.map((studio) => {
                        const card: StudioOverviewCard | undefined =
                          studioOverviews[project.id]?.studios?.[studio.id];
                        const clashes = card?.open_clashes_count ?? 0;
                        const statusText = clashes > 0
                          ? `${clashes} clash${clashes === 1 ? "" : "es"}`
                          : card?.has_upstream_updates
                            ? "Updates"
                            : card?.status === "approved"
                              ? "Approved"
                              : card?.status === "published"
                                ? "Synced"
                                : "Draft";
                        const dotColor = clashes > 0
                          ? "bg-rose-500"
                          : card?.has_upstream_updates
                            ? "bg-sky-500"
                            : card?.status === "approved"
                              ? "bg-emerald-600"
                              : card?.status === "published"
                                ? "bg-teal-600 dark:bg-white"
                                : "bg-slate-400";
                        return (
                          <Link
                            key={studio.id}
                            href={`/projects/${project.id}/studios/${studio.id}`}
                            title={`Open ${studio.label} Studio (${statusText})`}
                            className="inline-flex h-9 cursor-pointer items-center justify-center gap-1.5 px-2 text-[11px] font-semibold tracking-wide text-[#334155] transition hover:bg-[#F0FDFA] hover:text-[#0F766E] focus-visible:z-10 focus-visible:outline-1 focus-visible:outline-offset-[-2px] focus-visible:outline-[#0F766E]/55 dark:text-[#D1D5DB] dark:hover:bg-white/10 dark:hover:text-white dark:focus-visible:outline-white/50"
                          >
                            <span className={`size-1.5 rounded-full ${dotColor}`} aria-hidden="true" />
                            <span>{studio.shortLabel}</span>
                            {clashes > 0 && (
                              <span className="font-semibold text-rose-700 dark:text-[#FCA5A5]">{clashes}</span>
                            )}
                          </Link>
                        );
                      })}
                    </div>
                    {activeMenu === project.id && (
                      <div
                        data-card-menu
                        onClick={(e) => e.stopPropagation()}
                        className="hub-card-menu absolute top-12 right-3 z-40 w-56 rounded-xl border border-border bg-card p-1.5 shadow-[var(--shadow-lg)]"
                      >
                        <Link
                          href={`/projects/${project.id}/workspace`}
                          onClick={() => setActiveMenu(null)}
                          className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-xs font-medium text-foreground transition hover:bg-surface-hover"
                        >
                          <ExternalLink className="size-3.5 text-muted-foreground" />
                          Open workspace
                        </Link>
                        <div className="grid grid-cols-2 gap-1 px-1.5 pb-1">
                          {STUDIO_LIST.map((st) => (
                            <Link
                              key={st.id}
                              href={`/projects/${project.id}/studios/${st.id}`}
                              onClick={() => setActiveMenu(null)}
                              className="cursor-pointer rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-2 py-1 text-center text-[10.5px] font-medium text-[#0F172A] hover:border-[#0F766E] hover:text-[#0F766E] dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#F1F2F4] dark:hover:border-white dark:hover:text-white"
                            >
                              {st.shortLabel}
                            </Link>
                          ))}
                        </div>
                        <button
                          type="button"
                          onClick={() => openRenameDialog(project)}
                          className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-xs font-medium text-foreground transition hover:bg-surface-hover"
                        >
                          <Pencil className="size-3.5 text-muted-foreground" />
                          Rename project
                        </button>
                        <Link
                          href={`/projects/${project.id}/estimate`}
                          onClick={() => setActiveMenu(null)}
                          className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-xs font-medium text-foreground transition hover:bg-surface-hover"
                        >
                          <Calculator className="size-3.5 text-muted-foreground" />
                          View BOQ &amp; Estimate
                        </Link>
                        <Link
                          href={`/projects/${project.id}/report`}
                          onClick={() => setActiveMenu(null)}
                          className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-xs font-medium text-foreground transition hover:bg-surface-hover"
                        >
                          <FileDown className="size-3.5 text-muted-foreground" />
                          Export Report
                        </Link>
                        <div className="my-1 border-t border-border" />
                        <p className="px-2.5 py-1 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
                          Move to folder
                        </p>
                        <div className={folders.length > 5 ? "max-h-40 overflow-y-auto" : undefined}>
                        <button
                          type="button"
                          onClick={() => void moveProject(project, null)}
                          className="flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-left text-xs text-foreground transition hover:bg-surface-hover"
                        >
                          <span>Unfiled</span>
                          {project.folder_id == null && <Check className="size-3.5 text-[#0f766e] dark:text-white" />}
                        </button>
                        {folders.map((item) => (
                          <button
                            key={item.id}
                            type="button"
                            onClick={() => void moveProject(project, item.id)}
                            className="flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-left text-xs text-foreground transition hover:bg-surface-hover"
                          >
                            <span className="truncate">{item.name}</span>
                            {project.folder_id === item.id && <Check className="size-3.5 shrink-0 text-[#0f766e] dark:text-white" />}
                          </button>
                        ))}
                        </div>
                        <div className="my-1 border-t border-border" />
                        <button
                          type="button"
                          onClick={() => openDeleteDialog(project)}
                          className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-xs font-medium text-destructive transition hover:bg-destructive/10"
                        >
                          <Trash2 className="size-3.5" />
                          Delete project
                        </button>
                      </div>
                    )}
                  </article>
                );
              })}
            </div>
          )}

          {displayedProjects.length > 0 && recentOnly && visibleProjects.length > 6 && (
            <div className="mt-4 flex justify-end">
              <button
                type="button"
                onClick={() => {
                  setRecentOnly(false);
                  setFolderFilter("all");
                }}
                className="inline-flex items-center gap-1.5 rounded-lg text-sm font-medium text-[#0f766e] hover:underline dark:text-white"
              >
                View all {visibleProjects.length} projects <ArrowRight size={14} />
              </button>
            </div>
          )}

          </section>
        </div>
      </div>
      {newProjectOpen && (
        <NewProjectDialog
          initialTemplate={initialTemplate}
          onClose={() => {
            setNewProjectOpen(false);
            setInitialTemplate("unclassified");
          }}
          returnFocus={() => newProjectButton.current?.focus()}
        />
      )}
      {renameDialog && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-8"
          role="dialog"
          aria-modal="true"
          aria-labelledby="rename-dialog-title"
        >
          <form
            onSubmit={saveRenameProject}
            className="w-[420px] rounded-2xl border border-border bg-card p-6 shadow-[var(--shadow-lg)]"
          >
            <div className="flex items-center justify-between gap-4">
              <div>
                <h2 id="rename-dialog-title" className="font-semibold text-foreground">
                  Rename project
                </h2>
                <p className="mt-1 text-xs text-muted-foreground">
                  Update the display name for this engineering workspace.
                </p>
              </div>
              <button
                type="button"
                disabled={savingRename}
                onClick={() => setRenameDialog(null)}
                aria-label="Close rename dialog"
                className="rounded-lg p-1.5 text-muted-foreground hover:bg-surface-hover hover:text-foreground"
              >
                <X className="size-4" />
              </button>
            </div>
            <label className="mt-5 block text-xs font-semibold text-foreground-secondary">
              Project name
              <input
                autoFocus
                required
                disabled={savingRename}
                value={renameValue}
                onChange={(event) => setRenameValue(event.target.value)}
                maxLength={255}
                className="mt-2 h-10 w-full rounded-xl border border-border bg-background px-3 text-sm text-foreground outline-none focus:border-primary"
              />
            </label>
            {renameError && <p role="alert" className="mt-3 text-xs text-destructive">{renameError}</p>}
            <div className="mt-6 flex items-center justify-end gap-2">
              <button
                type="button"
                disabled={savingRename}
                onClick={() => setRenameDialog(null)}
                className="rounded-xl border border-border px-4 py-2 text-sm font-medium text-foreground hover:bg-surface-hover"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={savingRename || !renameValue.trim()}
                className="inline-flex items-center gap-2 rounded-xl bg-primary px-4 py-2 text-sm font-semibold text-primary-foreground disabled:cursor-not-allowed disabled:opacity-50"
              >
                {savingRename && <InlineSpinner />}
                {savingRename ? "Saving…" : "Save name"}
              </button>
            </div>
          </form>
        </div>
      )}
      {deleteDialog && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-8"
          role="dialog"
          aria-modal="true"
          aria-labelledby="delete-project-title"
          onClick={() => !deletingProject && setDeleteDialog(null)}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="w-[440px] max-w-full rounded-2xl border border-border bg-card p-6 shadow-[var(--shadow-lg)]"
          >
            <div className="flex items-start justify-between gap-4">
              <div className="flex items-start gap-3">
                <span className="mt-0.5 grid size-9 shrink-0 place-items-center rounded-xl bg-destructive/15 text-destructive">
                  <Trash2 className="size-4" />
                </span>
                <div>
                  <h2 id="delete-project-title" className="text-base font-semibold text-foreground">
                    Delete project?
                  </h2>
                  <p className="mt-1 text-xs leading-relaxed text-muted-foreground">
                    This permanently deletes <strong className="text-foreground">“{deleteDialog.name}”</strong> and all of its saved scenarios, 3D models, analyses, and estimates. This action cannot be undone.
                  </p>
                </div>
              </div>
              <button
                type="button"
                aria-label="Close delete dialog"
                disabled={deletingProject}
                onClick={() => setDeleteDialog(null)}
                className="rounded-lg p-1.5 text-muted-foreground hover:bg-surface-hover hover:text-foreground"
              >
                <X className="size-4" />
              </button>
            </div>
            {deleteError && (
              <p role="alert" className="mt-4 rounded-lg border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive">
                {deleteError}
              </p>
            )}
            <div className="mt-6 flex items-center justify-end gap-2">
              <button
                type="button"
                disabled={deletingProject}
                onClick={() => setDeleteDialog(null)}
                className="rounded-xl border border-border px-4 py-2 text-sm font-medium text-foreground hover:bg-surface-hover"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={deletingProject}
                onClick={() => void confirmDeleteProject()}
                className="inline-flex items-center gap-2 rounded-xl bg-destructive px-4 py-2 text-sm font-semibold text-white transition hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {deletingProject && <InlineSpinner />}
                {deletingProject ? "Deleting…" : "Delete project"}
              </button>
            </div>
          </div>
        </div>
      )}
      {folderDialog && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-8"
          role="dialog"
          aria-modal="true"
          aria-labelledby="folder-dialog-title"
        >
          <form
            onSubmit={saveFolder}
            className="w-[420px] rounded-2xl border border-border bg-card p-6 shadow-[var(--shadow-lg)]"
          >
            <div className="flex items-center justify-between gap-4">
              <div>
                <h2
                  id="folder-dialog-title"
                  className="font-semibold text-foreground"
                >
                  {folderDialog.kind === "create"
                    ? "Create folder"
                    : "Rename folder"}
                </h2>
                <p className="mt-1 text-xs text-muted-foreground">
                  Folders are private to your account.
                </p>
              </div>
              <button
                type="button"
                disabled={savingFolder}
                onClick={() => setFolderDialog(null)}
                aria-label="Close folder dialog"
                className="rounded-lg p-1.5 text-muted-foreground hover:bg-surface-hover hover:text-foreground"
              >
                <X className="size-4" />
              </button>
            </div>
            <label className="mt-5 block text-xs font-semibold text-foreground-secondary">
              Folder name
              <input
                autoFocus
                required
                disabled={savingFolder}
                value={folderName}
                onChange={(event) => setFolderName(event.target.value)}
                maxLength={80}
                className="mt-2 h-10 w-full rounded-xl border border-border bg-background px-3 text-sm text-foreground outline-none focus:border-primary"
              />
            </label>
            {folderError && (
              <p role="alert" className="mt-3 text-xs text-destructive">{folderError}</p>
            )}
            <div className="mt-6 flex items-center justify-between">
              {folderDialog.kind === "rename" ? (
                <button
                  type="button"
                  disabled={savingFolder}
                  onClick={() => void deleteFolder(folderDialog.folder)}
                  className="inline-flex items-center gap-1.5 text-xs font-semibold text-destructive hover:underline"
                >
                  <Trash2 className="size-3.5" />
                  Delete folder
                </button>
              ) : (
                <span />
              )}
              <button
                disabled={savingFolder || !folderName.trim()}
                className="rounded-xl bg-primary px-4 py-2.5 text-sm font-semibold text-primary-foreground disabled:cursor-not-allowed disabled:opacity-50"
              >
                {savingFolder && <InlineSpinner />}
                {savingFolder
                  ? "Saving…"
                  : folderDialog.kind === "create"
                    ? "Create folder"
                    : "Save name"}
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
