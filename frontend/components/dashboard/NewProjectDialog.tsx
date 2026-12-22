"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Activity, Building2, Route, SlidersHorizontal, Wind, X } from "lucide-react";
import { InlineSpinner } from "@/components/ui/loading-feedback";
import { api } from "@/lib/api";
import { assetDefinition, assetSupportsGeneration } from "@/lib/asset-types";
import { CODE_STANDARD_META } from "@/lib/engineering-format";
import type { StudioId } from "@/lib/site-assistant";
import { STUDIO_LIST, STUDIO_REGISTRY } from "@/lib/studio-registry";
import type { Project } from "@/lib/types";
import {
  useUserPreferences,
  writeProjectEngineeringOverrides,
  type CodeStandard,
  type ConcreteGrade,
  type ContingencyPct,
  type CurrencyCode,
  type ProjectEngineeringOverrides,
  type SteelGrade,
  type UnitSystem,
} from "@/lib/user-preferences";
import { cn } from "@/lib/utils";

const STUDIO_ICONS: Record<StudioId, typeof Building2> = {
  architecture: Building2,
  structural: Activity,
  mepf: Wind,
  civil: Route,
};

const QUICK_SELECT_CLASS =
  "h-7 w-full cursor-pointer rounded-md border border-[#e2e8f0] bg-white px-2 text-[11px] text-[#0f172a] outline-none transition focus:border-[#0f766e]/60 dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#F1F2F4] dark:focus:border-white/50";

export default function NewProjectDialog({
  onClose,
  returnFocus,
  initialTemplate = "unclassified",
}: {
  onClose: () => void;
  returnFocus: () => void;
  initialTemplate?: string;
}) {
  const router = useRouter();
  const { preferences } = useUserPreferences();
  const dialog = useRef<HTMLFormElement>(null);
  const nameInput = useRef<HTMLInputElement>(null);
  const submitting = useRef(false);
  const mounted = useRef(false);
  const [name, setName] = useState("");
  const explicitTemplateType = assetSupportsGeneration(initialTemplate) ? initialTemplate : undefined;
  const [selectedStudio, setSelectedStudio] = useState<StudioId | null>(null);
  const [editingDefaults, setEditingDefaults] = useState(false);
  const [projectOverrides, setProjectOverrides] = useState<ProjectEngineeringOverrides>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const closeRef = useRef(onClose);
  const focusRef = useRef(returnFocus);

  const activePrefs = {
    units: projectOverrides.units ?? preferences.units,
    currency: projectOverrides.currency ?? preferences.currency,
    codeStandard: projectOverrides.codeStandard ?? preferences.codeStandard,
    contingencyPct: projectOverrides.contingencyPct ?? preferences.contingencyPct,
    concreteGrade: projectOverrides.concreteGrade ?? preferences.concreteGrade,
    steelGrade: projectOverrides.steelGrade ?? preferences.steelGrade,
  };
  const hasOverrides = Object.keys(projectOverrides).length > 0;

  const setProjectField = <K extends keyof ProjectEngineeringOverrides>(
    key: K,
    value: NonNullable<ProjectEngineeringOverrides[K]>,
  ) => {
    setProjectOverrides((prev) => {
      const next = { ...prev };
      if (value === preferences[key]) {
        delete next[key];
      } else {
        next[key] = value;
      }
      return next;
    });
  };

  useEffect(() => {
    closeRef.current = onClose;
    focusRef.current = returnFocus;
  }, [onClose, returnFocus]);

  useEffect(() => {
    mounted.current = true;
    nameInput.current?.focus();
    const keyboard = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        if (!submitting.current) closeRef.current();
      }
      if (event.key !== "Tab") return;
      const controls = dialog.current?.querySelectorAll<HTMLElement>(
        "input:not([disabled]),select:not([disabled]),button:not([disabled])",
      );
      if (!controls?.length) return;
      const first = controls[0];
      const last = controls[controls.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };
    window.addEventListener("keydown", keyboard);
    return () => {
      mounted.current = false;
      window.removeEventListener("keydown", keyboard);
      focusRef.current();
    };
  }, []);

  const effectiveProjectType =
    explicitTemplateType ??
    (selectedStudio ? STUDIO_REGISTRY[selectedStudio].starterProjectType : undefined);

  const create = async (event: React.FormEvent) => {
    event.preventDefault();
    const trimmed = name.trim();
    if (!trimmed || trimmed.length > 255 || submitting.current) return;
    submitting.current = true;
    setBusy(true);
    setError(null);
    try {
      const payload = effectiveProjectType
        ? { name: trimmed, project_type: effectiveProjectType, units: activePrefs.units }
        : { name: trimmed, units: activePrefs.units };
      const project = await api.post<Project>("/api/projects", payload);
      if (!mounted.current) return;
      if (!Number.isSafeInteger(project.id) || project.id <= 0) {
        throw new Error("Project creation was not confirmed. Check your projects before retrying.");
      }
      if (hasOverrides) {
        writeProjectEngineeringOverrides(project.id, projectOverrides);
      }
      const studioTarget = selectedStudio
        ? `/projects/${project.id}/studios/${encodeURIComponent(selectedStudio)}`
        : `/projects/${project.id}/workspace`;
      router.push(studioTarget);
      closeRef.current();
    } catch (reason) {
      if (mounted.current) {
        setError(reason instanceof Error ? reason.message : "Project could not be created. Please retry.");
      }
    } finally {
      submitting.current = false;
      if (mounted.current) setBusy(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-[120] flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-[2px]"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget && !busy) onClose();
      }}
    >
      <form
        ref={dialog}
        role="dialog"
        aria-modal="true"
        aria-labelledby="new-project-title"
        aria-busy={busy}
        onSubmit={create}
        onMouseDown={(event) => event.stopPropagation()}
        className="w-full max-w-[380px] rounded-xl border border-[#e2e8f0] bg-white p-4 shadow-xl dark:bg-[#25272B] dark:border-[#383C44]"
      >
        <div className="flex items-center justify-between gap-2">
          <h2 id="new-project-title" className="text-sm font-semibold text-[#0f172a] dark:text-[#F1F2F4]">
            New project
          </h2>
          <button
            type="button"
            disabled={busy}
            onClick={onClose}
            aria-label="Close new project dialog"
            className="rounded-md p-1 text-[#64748b] transition hover:bg-[#f8fafc] hover:text-[#0f172a] dark:text-[#B8C0CC] dark:hover:bg-[#2E3137] dark:hover:text-[#F1F2F4]"
          >
            <X className="size-3.5" />
          </button>
        </div>

        <label className="mt-3 block text-[11px] font-medium text-[#475569] dark:text-[#B8C0CC]">
          Project name
          <input
            ref={nameInput}
            required
            maxLength={255}
            disabled={busy}
            placeholder="e.g. Valley Crossing Bridge"
            value={name}
            onChange={(e) => setName(e.target.value)}
            className="mt-1.5 h-[34px] w-full rounded-lg border border-[#e2e8f0] bg-[#f8fafc] px-2.5 text-xs text-[#0f172a] outline-none transition focus:border-[#0f766e] focus:bg-white dark:focus:bg-[#1E2024] dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#F1F2F4] dark:focus:border-white"
          />
        </label>

        <div className="mt-3">
          <p className="text-[11px] font-medium text-[#475569] dark:text-[#B8C0CC]">
            Studio <span className="font-normal text-[#94a3b8] dark:text-[#7A8290]">(optional)</span>
          </p>
          <div
            role="group"
            aria-label="Starter studio selection"
            className="mt-1.5 grid grid-cols-4 gap-1.5"
          >
            {STUDIO_LIST.map((studio) => {
              const Icon = STUDIO_ICONS[studio.id];
              const active = selectedStudio === studio.id;
              return (
                <button
                  key={studio.id}
                  type="button"
                  disabled={busy}
                  aria-label={studio.label}
                  aria-pressed={active}
                  title={`${studio.label}: ${studio.tagline}`}
                  onClick={() =>
                    setSelectedStudio((prev) => (prev === studio.id ? null : studio.id))
                  }
                  className={cn(
                    "flex h-8 cursor-pointer items-center justify-center gap-1 rounded-lg border px-1.5 text-[11px] font-medium transition",
                    active
                      ? "border-[#0f766e] bg-[#f0fdfa] text-[#0f766e] ring-1 ring-[#0f766e]/30 dark:border-white dark:bg-white/12 dark:text-white dark:ring-white/30"
                      : "border-[#e2e8f0] bg-[#f8fafc] text-[#475569] hover:border-[#cbd5e1] hover:bg-white hover:text-[#0f172a] dark:border-[#383C44] dark:bg-[#18191C] dark:text-[#B8C0CC] dark:hover:border-[#4A505A] dark:hover:bg-[#2E3137] dark:hover:text-[#F1F2F4]",
                  )}
                >
                  <Icon
                    className={cn(
                      "size-3.5 shrink-0",
                      active ? "text-[#0f766e] dark:text-white" : "text-[#64748b] dark:text-[#B8C0CC]",
                    )}
                    aria-hidden="true"
                  />
                  <span className="truncate">{studio.shortLabel}</span>
                </button>
              );
            })}
          </div>
          {(explicitTemplateType || selectedStudio) && (
            <p className="mt-1.5 truncate text-[10.5px] text-[#64748b] dark:text-[#B8C0CC]">
              {explicitTemplateType
                ? `${assetDefinition(explicitTemplateType)?.name ?? explicitTemplateType} template selected.`
                : `${STUDIO_REGISTRY[selectedStudio!].label} starter · ${STUDIO_REGISTRY[selectedStudio!].starterProjectType}`}
            </p>
          )}
        </div>

        <div className="mt-3 border-t border-[#e2e8f0] pt-2.5 dark:border-[#383C44]">
          <div className="flex items-center justify-between gap-2 text-[10.5px]">
            <span
              className="truncate text-[#64748b] dark:text-[#B8C0CC]"
              title={`${activePrefs.units === "imperial" ? "Imperial" : "Metric"} · ${activePrefs.currency} · ${activePrefs.contingencyPct}% cont. · ${CODE_STANDARD_META[activePrefs.codeStandard].label} · ${activePrefs.concreteGrade} / ${activePrefs.steelGrade}`}
            >
              <strong className="font-semibold text-[#0f172a] dark:text-[#F1F2F4]">
                {activePrefs.units === "imperial" ? "Imperial" : "Metric"}
              </strong>{" "}
              · {activePrefs.currency} · {CODE_STANDARD_META[activePrefs.codeStandard].label}
              {hasOverrides && (
                <span className="ml-1 rounded bg-[#f0fdfa] px-1 py-0.5 text-[9.5px] font-semibold text-[#0f766e] dark:bg-white/12 dark:text-white">
                  Custom
                </span>
              )}
            </span>
            <button
              type="button"
              disabled={busy}
              aria-expanded={editingDefaults}
              aria-controls="new-project-quick-settings"
              onClick={() => setEditingDefaults((v) => !v)}
              className="inline-flex shrink-0 cursor-pointer items-center gap-1 font-medium text-[#0f766e] hover:underline dark:text-white"
            >
              <SlidersHorizontal className="size-3" aria-hidden="true" />
              {editingDefaults ? "Done" : "Edit"}
            </button>
          </div>

          {editingDefaults && (
            <div
              id="new-project-quick-settings"
              className="mt-2 space-y-2 rounded-lg border border-[#e2e8f0] bg-[#f8fafc] p-2 dark:border-[#383C44] dark:bg-[#1E2024]"
            >
              <div className="flex items-center justify-between text-[10px] text-[#64748b] dark:text-[#B8C0CC]">
                <span>This project only</span>
                {hasOverrides && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => setProjectOverrides({})}
                    className="cursor-pointer font-medium text-[#0f766e] hover:underline dark:text-white"
                  >
                    Reset
                  </button>
                )}
              </div>
              <div className="grid grid-cols-3 gap-1.5">
                <label className="space-y-0.5 text-[10px] text-[#64748b] dark:text-[#B8C0CC]">
                  <span>Units</span>
                  <select
                    aria-label="Project units"
                    disabled={busy}
                    value={activePrefs.units}
                    onChange={(e) => setProjectField("units", e.target.value as UnitSystem)}
                    className={QUICK_SELECT_CLASS}
                  >
                    <option value="metric">Metric</option>
                    <option value="imperial">Imperial</option>
                  </select>
                </label>
                <label className="space-y-0.5 text-[10px] text-[#64748b] dark:text-[#B8C0CC]">
                  <span>Currency</span>
                  <select
                    aria-label="Project currency"
                    disabled={busy}
                    value={activePrefs.currency}
                    onChange={(e) => setProjectField("currency", e.target.value as CurrencyCode)}
                    className={QUICK_SELECT_CLASS}
                  >
                    <option value="INR">INR</option>
                    <option value="USD">USD</option>
                    <option value="EUR">EUR</option>
                    <option value="GBP">GBP</option>
                  </select>
                </label>
                <label className="space-y-0.5 text-[10px] text-[#64748b] dark:text-[#B8C0CC]">
                  <span>Contingency</span>
                  <select
                    aria-label="Project contingency"
                    disabled={busy}
                    value={String(activePrefs.contingencyPct)}
                    onChange={(e) =>
                      setProjectField("contingencyPct", Number(e.target.value) as ContingencyPct)
                    }
                    className={QUICK_SELECT_CLASS}
                  >
                    <option value="5">5%</option>
                    <option value="10">10%</option>
                    <option value="15">15%</option>
                  </select>
                </label>
                <label className="space-y-0.5 text-[10px] text-[#64748b] dark:text-[#B8C0CC]">
                  <span>Code</span>
                  <select
                    aria-label="Project design code"
                    disabled={busy}
                    value={activePrefs.codeStandard}
                    onChange={(e) => setProjectField("codeStandard", e.target.value as CodeStandard)}
                    className={QUICK_SELECT_CLASS}
                  >
                    <option value="IS_456">IS 456</option>
                    <option value="ACI_318">ACI 318</option>
                    <option value="EUROCODE">Eurocode 2</option>
                  </select>
                </label>
                <label className="space-y-0.5 text-[10px] text-[#64748b] dark:text-[#B8C0CC]">
                  <span>Concrete</span>
                  <select
                    aria-label="Project concrete grade"
                    disabled={busy}
                    value={activePrefs.concreteGrade}
                    onChange={(e) => setProjectField("concreteGrade", e.target.value as ConcreteGrade)}
                    className={QUICK_SELECT_CLASS}
                  >
                    <option value="M20">M20</option>
                    <option value="M25">M25</option>
                    <option value="M30">M30</option>
                    <option value="M35">M35</option>
                  </select>
                </label>
                <label className="space-y-0.5 text-[10px] text-[#64748b] dark:text-[#B8C0CC]">
                  <span>Steel</span>
                  <select
                    aria-label="Project steel grade"
                    disabled={busy}
                    value={activePrefs.steelGrade}
                    onChange={(e) => setProjectField("steelGrade", e.target.value as SteelGrade)}
                    className={QUICK_SELECT_CLASS}
                  >
                    <option value="Fe415">Fe415</option>
                    <option value="Fe500">Fe500</option>
                    <option value="Fe550">Fe550</option>
                  </select>
                </label>
              </div>
            </div>
          )}
        </div>

        {error && (
          <p role="alert" className="mt-2.5 text-xs text-destructive">
            {error}
          </p>
        )}

        <div className="mt-3 flex items-center justify-end gap-2">
          <button
            type="button"
            disabled={busy}
            onClick={onClose}
            className="h-8 rounded-lg border border-[#e2e8f0] bg-white px-3 text-xs font-medium text-[#475569] transition hover:bg-[#f8fafc] dark:bg-[#25272B] dark:border-[#383C44] dark:text-[#B8C0CC] dark:hover:bg-[#2E3137]"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={busy || !name.trim()}
            className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-[#0f766e] px-3 text-xs font-semibold text-white transition hover:bg-[#115e59] disabled:opacity-45 dark:bg-white dark:text-[#18191C] dark:hover:bg-[#E5E7EB]"
          >
            {busy && <InlineSpinner />} {busy ? "Creating…" : "Create project"}
          </button>
        </div>
      </form>
    </div>
  );
}
