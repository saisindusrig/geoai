import Link from "next/link";
import {
  ArrowLeft,
  Box,
  Calculator,
  Compass,
  FileDown,
  HelpCircle,
  Keyboard,
  Layers,
  MapPinned,
  Sparkles,
} from "lucide-react";

const WORKFLOW_STEPS = [
  {
    step: "01",
    title: "Select your site",
    description:
      "Create a project and pick real-world coordinates on the 3D terrain canvas. Draw parcel boundaries, corridors, or alignments directly on satellite imagery.",
    icon: MapPinned,
  },
  {
    step: "02",
    title: "Describe your structure",
    description:
      "Use StruvoCivil Assistant to generate preliminary 3D concepts—buildings, bridges, flyovers, roads, culverts, retaining walls, pipelines, or dams.",
    icon: Sparkles,
  },
  {
    step: "03",
    title: "Inspect 3D & BOQ",
    description:
      "Switch to 3D Model mode to check clearances, section cuts, and X-Ray views. Review automated preliminary BOQ quantities and cost ranges in Analysis.",
    icon: Calculator,
  },
  {
    step: "04",
    title: "Export & review",
    description:
      "Download CAD drawings, 3D meshes, and summary reports for downstream engineering verification and licensed sign-off.",
    icon: FileDown,
  },
];

const EXPORT_FORMATS = [
  { format: "DXF", label: "2D CAD Plan & Alignment", detail: "Compatible with AutoCAD, BricsCAD, and Civil 3D." },
  { format: "GLB", label: "3D Geometry Mesh", detail: "Portable glTF binary for Blender, Navisworks, or web viewers." },
  { format: "SVG", label: "Vector Site Plan", detail: "Crisp scalable vector graphics for presentations and docs." },
  { format: "PDF / CSV", label: "BOQ & Cost Report", detail: "Itemized preliminary quantities and low/medium/high estimates." },
];

const SHORTCUTS = [
  { keys: "Left Drag", action: "Orbit 3D camera around site" },
  { keys: "Right Drag", action: "Pan across terrain or corridor" },
  { keys: "Scroll Wheel", action: "Zoom in and out" },
  { keys: "Ctrl / Cmd + K", action: "Focus project search on dashboard" },
  { keys: "Esc", action: "Close open dialogs or active menus" },
];

export default function HelpPage() {
  return (
    <div className="min-h-screen bg-[#f8fafc] text-[#0f172a]">
      <header className="sticky top-0 z-20 border-b border-[#e2e8f0] bg-white/90 backdrop-blur-md">
        <div className="mx-auto flex max-w-5xl items-center justify-between gap-4 px-6 py-4">
          <div className="flex items-center gap-3">
            <Link
              href="/dashboard"
              className="inline-flex items-center gap-2 rounded-xl border border-[#e2e8f0] bg-white px-3 py-1.5 text-xs font-semibold text-[#334155] transition hover:border-[#cbd5e1] hover:bg-[#f8fafc]"
            >
              <ArrowLeft className="size-3.5" />
              Dashboard
            </Link>
            <span className="text-xs text-[#94a3b8]">/</span>
            <span className="inline-flex items-center gap-1.5 text-sm font-semibold text-[#0f172a]">
              <HelpCircle className="size-4 text-[#0f766e]" />
              Help &amp; Guide
            </span>
          </div>
          <nav className="flex items-center gap-3 text-xs font-medium text-[#475569]">
            <Link href="/settings" className="rounded-lg px-2.5 py-1.5 transition hover:bg-[#f1f5f9] hover:text-[#0f172a]">
              Settings
            </Link>
          </nav>
        </div>
      </header>

      <main className="mx-auto max-w-5xl space-y-10 px-6 py-10 pb-24">
        <section className="rounded-2xl border border-[#e2e8f0] bg-white p-7 shadow-xs">
          <span className="inline-flex items-center gap-1.5 rounded-full border border-[#99f6e4] bg-[#f0fdfa] px-3 py-1 text-[11px] font-semibold text-[#0f766e]">
            <Compass className="size-3.5" />
            StruvoCivil Documentation
          </span>
          <h1 className="mt-3 text-3xl font-semibold tracking-tight text-[#0f172a]">
            From real terrain to 3D concept &amp; BOQ
          </h1>
          <p className="mt-2 max-w-2xl text-sm leading-relaxed text-[#475569]">
            StruvoCivil combines 3D geospatial terrain, AI-assisted concept modeling, and preliminary quantity estimation in one workspace. Structure types are detected automatically from your prompts—no manual setup required.
          </p>
        </section>

        <section aria-labelledby="workflow-heading" className="space-y-4">
          <div className="flex items-center justify-between">
            <h2 id="workflow-heading" className="flex items-center gap-2 text-base font-semibold text-[#0f172a]">
              <Layers className="size-4 text-[#0f766e]" />
              Core workflow
            </h2>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            {WORKFLOW_STEPS.map(({ step, title, description, icon: Icon }) => (
              <div
                key={step}
                className="rounded-2xl border border-[#e2e8f0] bg-white p-5 shadow-xs transition hover:border-[#99f6e4]"
              >
                <div className="flex items-center justify-between">
                  <div className="flex size-9 items-center justify-center rounded-xl bg-[#f0fdfa] text-[#0f766e]">
                    <Icon className="size-4" />
                  </div>
                  <span className="font-mono text-xs font-semibold text-[#94a3b8]">STEP {step}</span>
                </div>
                <h3 className="mt-3.5 text-sm font-semibold text-[#0f172a]">{title}</h3>
                <p className="mt-1.5 text-xs leading-relaxed text-[#475569]">{description}</p>
              </div>
            ))}
          </div>
        </section>

        <div className="grid gap-6 lg:grid-cols-2">
          <section aria-labelledby="exports-heading" className="rounded-2xl border border-[#e2e8f0] bg-white p-6 shadow-xs">
            <h2 id="exports-heading" className="flex items-center gap-2 text-base font-semibold text-[#0f172a]">
              <Box className="size-4 text-[#0f766e]" />
              Supported exports
            </h2>
            <p className="mt-1 text-xs text-[#64748b]">
              Export directly from the workspace toolbar or project card menu.
            </p>
            <div className="mt-4 divide-y divide-[#f1f5f9]">
              {EXPORT_FORMATS.map((item) => (
                <div key={item.format} className="flex items-start gap-3 py-3 first:pt-0 last:pb-0">
                  <span className="mt-0.5 inline-flex min-w-[68px] justify-center rounded-lg border border-[#e2e8f0] bg-[#f8fafc] px-2 py-1 font-mono text-[11px] font-semibold text-[#0f766e]">
                    {item.format}
                  </span>
                  <div>
                    <p className="text-xs font-semibold text-[#0f172a]">{item.label}</p>
                    <p className="mt-0.5 text-xs text-[#64748b]">{item.detail}</p>
                  </div>
                </div>
              ))}
            </div>
          </section>

          <section aria-labelledby="shortcuts-heading" className="rounded-2xl border border-[#e2e8f0] bg-white p-6 shadow-xs">
            <h2 id="shortcuts-heading" className="flex items-center gap-2 text-base font-semibold text-[#0f172a]">
              <Keyboard className="size-4 text-[#0f766e]" />
              Navigation &amp; shortcuts
            </h2>
            <p className="mt-1 text-xs text-[#64748b]">
              Quick controls for the 3D viewport and project dashboard.
            </p>
            <div className="mt-4 divide-y divide-[#f1f5f9]">
              {SHORTCUTS.map((item) => (
                <div key={item.keys} className="flex items-center justify-between gap-4 py-3 first:pt-0 last:pb-0">
                  <span className="text-xs text-[#334155]">{item.action}</span>
                  <kbd className="shrink-0 rounded-lg border border-[#e2e8f0] bg-[#f8fafc] px-2.5 py-1 font-mono text-[11px] font-medium text-[#0f172a]">
                    {item.keys}
                  </kbd>
                </div>
              ))}
            </div>
          </section>
        </div>
      </main>
    </div>
  );
}
