"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { X } from "lucide-react";
import { InlineSpinner } from "@/components/ui/loading-feedback";
import { api } from "@/lib/api";
import type { Project } from "@/lib/types";

const ALLOWED_TEMPLATES = new Set([
  "bridge",
  "flyover",
  "building",
  "culvert",
  "retaining_wall",
  "wastewater",
  "road",
  "pipeline",
  "dam",
]);

const PROJECT_TYPE_OPTIONS: Array<{ value: string; label: string }> = [
  { value: "auto", label: "Auto · Detect from assistant prompt" },
  { value: "bridge", label: "Bridge / River Crossing" },
  { value: "flyover", label: "Flyover / Viaduct" },
  { value: "building", label: "Multi-Story Building / Industrial Shed" },
  { value: "culvert", label: "Box Culvert" },
  { value: "retaining_wall", label: "Retaining Wall" },
  { value: "wastewater", label: "Water Tank / Wastewater" },
  { value: "road", label: "Road Corridor" },
  { value: "pipeline", label: "Pipeline / Utility Corridor" },
  { value: "dam", label: "Dam / Impoundment" },
];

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
  const dialog = useRef<HTMLFormElement>(null);
  const nameInput = useRef<HTMLInputElement>(null);
  const submitting = useRef(false);
  const mounted = useRef(false);
  const [name, setName] = useState("");
  const [projectType, setProjectType] = useState<string>(
    ALLOWED_TEMPLATES.has(initialTemplate) ? initialTemplate : "auto",
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const closeRef = useRef(onClose);
  const focusRef = useRef(returnFocus);
  useEffect(() => { closeRef.current = onClose; focusRef.current = returnFocus; }, [onClose, returnFocus]);
  useEffect(() => {
    mounted.current = true;
    nameInput.current?.focus();
    const keyboard = (event: KeyboardEvent) => {
      if (event.key === "Escape") { event.preventDefault(); if (!submitting.current) closeRef.current(); }
      if (event.key !== "Tab") return;
      const controls = dialog.current?.querySelectorAll<HTMLElement>("input:not([disabled]),select:not([disabled]),button:not([disabled])");
      if (!controls?.length) return;
      const first = controls[0], last = controls[controls.length - 1];
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
    };
    window.addEventListener("keydown", keyboard);
    return () => { mounted.current = false; window.removeEventListener("keydown", keyboard); focusRef.current(); };
  }, []);
  const create = async (event: React.FormEvent) => {
    event.preventDefault();
    const trimmed = name.trim();
    if (!trimmed || trimmed.length > 255 || submitting.current) return;
    submitting.current = true; setBusy(true); setError(null);
    try {
      const payload = ALLOWED_TEMPLATES.has(projectType)
        ? { name: trimmed, project_type: projectType }
        : { name: trimmed };
      const project = await api.post<Project>("/api/projects", payload);
      if (!mounted.current) return;
      if (!Number.isSafeInteger(project.id) || project.id <= 0) throw new Error("Project creation was not confirmed. Check your projects before retrying.");
      router.push(`/projects/${project.id}/workspace`);
      closeRef.current();
    } catch (reason) { if (mounted.current) setError(reason instanceof Error ? reason.message : "Project could not be created. Please retry."); }
    finally { submitting.current = false; if (mounted.current) setBusy(false); }
  };
  return <div className="fixed inset-0 z-[120] flex items-center justify-center bg-slate-900/40 backdrop-blur-[2px] p-4" onMouseDown={event => { if (event.target === event.currentTarget && !busy) onClose(); }}>
    <form ref={dialog} role="dialog" aria-modal="true" aria-labelledby="new-project-title" aria-busy={busy} onSubmit={create} onMouseDown={event => event.stopPropagation()} className="w-full max-w-md rounded-2xl border border-[#e2e8f0] bg-white p-6 shadow-xl">
      <div className="flex items-center justify-between gap-4">
        <h2 id="new-project-title" className="text-base font-semibold text-[#0f172a]">New project</h2>
        <button type="button" disabled={busy} onClick={onClose} aria-label="Close new project dialog" className="rounded-lg p-1.5 text-[#64748b] transition hover:bg-[#f8fafc] hover:text-[#0f172a]">
          <X className="size-4" />
        </button>
      </div>
      <label className="mt-4 block text-sm font-medium text-[#475569]">Project name
        <input ref={nameInput} required maxLength={255} disabled={busy} placeholder="e.g. Valley Crossing Bridge" value={name} onChange={e => setName(e.target.value)} className="mt-2 h-10 w-full rounded-xl border border-[#e2e8f0] bg-[#f8fafc] px-3 text-sm text-[#0f172a] outline-none transition focus:border-[#0f766e] focus:bg-white focus:ring-2 focus:ring-[#0f766e]/15 focus-visible:outline-none" />
      </label>
      <label className="mt-4 block text-sm font-medium text-[#475569]">Structure / Project type
        <select
          aria-label="Structure / Project type"
          disabled={busy}
          value={projectType}
          onChange={e => setProjectType(e.target.value)}
          className="mt-2 h-10 w-full rounded-xl border border-[#e2e8f0] bg-[#f8fafc] px-3 text-sm text-[#0f172a] outline-none transition focus:border-[#0f766e] focus:bg-white focus:ring-2 focus:ring-[#0f766e]/15 focus-visible:outline-none"
        >
          {PROJECT_TYPE_OPTIONS.map((opt) => (
            <option key={opt.value} value={opt.value}>{opt.label}</option>
          ))}
        </select>
      </label>
      {error && <p role="alert" className="mt-3 text-sm text-destructive">{error}</p>}
      <div className="mt-6 flex justify-end gap-3">
        <button type="button" disabled={busy} onClick={onClose} className="rounded-xl border border-[#e2e8f0] bg-white px-4 py-2 text-sm font-medium text-[#475569] transition hover:bg-[#f8fafc]">Cancel</button>
        <button type="submit" disabled={busy || !name.trim()} className="inline-flex items-center gap-2 rounded-xl bg-[#0f766e] px-4 py-2 text-sm font-semibold text-white transition hover:bg-[#115e59] disabled:opacity-45">{busy && <InlineSpinner />} {busy ? "Creating…" : "Create project"}</button>
      </div>
    </form>
  </div>;
}
