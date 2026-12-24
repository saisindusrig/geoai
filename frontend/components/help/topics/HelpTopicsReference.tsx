"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { ChevronDown } from "lucide-react";
import { SLASH_COMMANDS } from "@/components/ai/SlashCommandPalette";

function DocHeader({
  kicker,
  title,
  description,
}: {
  kicker: string;
  title: string;
  description: string;
}) {
  return (
    <header className="space-y-2.5 border-b border-border pb-6">
      <p className="text-xs font-semibold text-primary">{kicker}</p>
      <h1 className="text-3xl font-semibold tracking-tight text-foreground">
        {title}
      </h1>
      <p className="text-[15px] leading-relaxed text-muted-foreground">
        {description}
      </p>
    </header>
  );
}

export function StatusesTopic() {
  const levels = [
    {
      step: "1",
      plain: "Early Idea",
      code: "CONCEPTUAL",
      accent: "text-[#475569] dark:text-[#B8C0CC]",
      what: "Just a rough 3D massing shape, early sketch, or uploaded visual model.",
      okFor: "Checking how a shape fits on the map, sunlight direction, and sharing ideas with family or partners.",
      notOkFor: "Buying materials, hiring contractors, or building.",
    },
    {
      step: "2",
      plain: "First Estimate",
      code: "PRELIMINARY",
      accent: "text-amber-700 dark:text-[#FCD581]",
      what: "Initial sizes and budget calculated using at least one standard guess (such as typical soil strength or local defaults).",
      okFor: "Early budgeting, comparing 2–3 structural options, and planning financing.",
      notOkFor: "Final construction drawings—site assumptions still need confirming.",
    },
    {
      step: "3",
      plain: "Detailed Model",
      code: "DETAILED",
      accent: "text-sky-700 dark:text-[#7DD3FC]",
      what: "Real member sizes, wall thicknesses, connections, foundations, pipes, and layouts are populated inside the 3D model.",
      okFor: "Coordinating rooms vs beams vs AC ducts, detailed quantity checks, and engineering review.",
      notOkFor: "Starting construction without checking pass/fail results and getting an engineer’s stamp.",
    },
    {
      step: "4",
      plain: "Checked by Software",
      code: "COMPUTATIONALLY_VERIFIED",
      accent: "text-teal-700 dark:text-[#75D4C5]",
      what: "Automated math checks, independent verification, and clash/quality checks all passed.",
      okFor: "Handing a complete, clean engineering package to a licensed structural/civil engineer for final review.",
      notOkFor: "Skipping real-world sign-off or ignoring actual soil tests on your plot.",
    },
    {
      step: "5",
      plain: "Engineer Approved",
      code: "PROFESSIONALLY_APPROVED",
      accent: "text-emerald-700 dark:text-[#86EFAC]",
      what: "A real licensed engineer has reviewed the verified package and recorded formal sign-off.",
      okFor: "Permit submissions and construction (subject to local city rules).",
      notOkFor: "Note: software or AI never turns this status on by itself.",
    },
  ];

  return (
    <div className="space-y-9">
      <DocHeader
        kicker="What statuses mean"
        title="How to tell what is a rough idea vs ready to build"
        description="StruvoCivil never hides guesses behind pretty 3D pictures. Every design shows a clear status so you always know how much has been checked and what still needs attention."
      />

      <div className="divide-y divide-border/70">
        {levels.map((lvl) => (
          <section key={lvl.code} className="space-y-2.5 py-6 first:pt-2 last:pb-2">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h2 className="text-lg font-semibold">
                <span className="mr-2 font-mono text-sm text-muted-foreground">{lvl.step}.</span>
                <span className={lvl.accent}>{lvl.plain}</span>
              </h2>
              <span className="font-mono text-[11px] font-medium text-muted-foreground">
                {lvl.code}
              </span>
            </div>
            <p className="text-sm leading-relaxed text-foreground-secondary">{lvl.what}</p>
            <dl className="grid gap-4 pt-1 text-sm sm:grid-cols-2">
              <div>
                <dt className="text-xs font-semibold text-emerald-700 dark:text-[#86EFAC]">Good for</dt>
                <dd className="mt-0.5 leading-relaxed text-muted-foreground">{lvl.okFor}</dd>
              </div>
              <div>
                <dt className="text-xs font-semibold text-amber-700 dark:text-[#FCD581]">Not ready for yet</dt>
                <dd className="mt-0.5 leading-relaxed text-muted-foreground">{lvl.notOkFor}</dd>
              </div>
            </dl>
          </section>
        ))}
      </div>

      <section className="space-y-4 border-t border-border pt-7">
        <h2 className="text-lg font-semibold text-foreground">Confirmed vs Assumed details</h2>
        <p className="text-sm leading-relaxed text-muted-foreground">
          Inside the Plan panel, a short checklist separates facts you supplied from temporary smart guesses:
        </p>
        <div className="grid gap-8 text-sm leading-relaxed sm:grid-cols-2">
          <div>
            <h3 className="font-semibold text-emerald-700 dark:text-[#86EFAC]">Confirmed</h3>
            <p className="mt-1 text-foreground-secondary">
              Came straight from you, your drawn map boundary, or a clean CAD/BIM file (like exact floor count or plot width).
            </p>
          </div>
          <div>
            <h3 className="font-semibold text-amber-700 dark:text-[#FCD581]">Assumed</h3>
            <p className="mt-1 text-foreground-secondary">
              Filled in using safe typical defaults (like soil bearing strength or groundwater depth) until a local survey confirms them.
            </p>
          </div>
        </div>
      </section>
    </div>
  );
}

export function DownloadsTopic() {
  const files = [
    {
      ext: "PDF",
      accent: "text-rose-700 dark:text-[#FCA5A5]",
      name: "Summary Report",
      who: "Owners, clients, banks, partners",
      opensIn: "Any web browser, phone, or PDF reader",
      where: "Project → Reports",
      desc: "Clean visual overview tied to the exact design option you picked, with key dimensions, assumptions, cost ranges, and risks.",
    },
    {
      ext: "CSV",
      accent: "text-amber-700 dark:text-[#FCD581]",
      name: "Bill of Quantities & Price List",
      who: "Contractors, buyers, estimators",
      opensIn: "Microsoft Excel, Google Sheets, LibreOffice Calc",
      where: "Estimate / Cost / Rate Library",
      desc: "Spreadsheet rows listing every item, unit, quantity, unit rate, category, and total so you can request vendor quotes or add taxes.",
    },
    {
      ext: "GLB",
      accent: "text-teal-700 dark:text-[#75D4C5]",
      name: "Interactive 3D Model",
      who: "Presentations, clients, 3D artists",
      opensIn: "Blender, Windows 3D Viewer, Navisworks, web viewers",
      where: "Project → Reports",
      desc: "Lightweight portable 3D file you can orbit around, render, or share without needing CAD software.",
    },
    {
      ext: "IFC4",
      accent: "text-sky-700 dark:text-[#7DD3FC]",
      name: "BIM Coordination Model",
      who: "Architects, BIM coordinators, MEPF teams",
      opensIn: "Revit, ArchiCAD, Navisworks, FreeCAD, BIMcollab",
      where: "Project → Reports",
      desc: "Full structured building model keeping floors, columns, beams, walls, and pipes organized as smart objects—not just plain triangles.",
    },
    {
      ext: "DXF",
      accent: "text-indigo-700 dark:text-[#A5B4FC]",
      name: "3D Layered CAD Drawing",
      who: "Draftsmen, steel detailers, civil engineers",
      opensIn: "AutoCAD, Civil 3D, BricsCAD, QCAD",
      where: "Project → Reports",
      desc: "Layered CAD file ready for annotation, dimensioning, printing sheets, and construction detailing.",
    },
    {
      ext: "STEP",
      accent: "text-sky-700 dark:text-[#7DD3FC]",
      name: "Precision Solid Parts",
      who: "Steel fabricators, mechanical engineers",
      opensIn: "SolidWorks, Fusion, Inventor, FreeCAD, Tekla",
      where: "CAD Inspector / Steel deliverables",
      desc: "Exact solid geometry for steel members, base plates, and bolts with zero mesh approximations.",
    },
    {
      ext: "GeoJSON",
      accent: "text-emerald-700 dark:text-[#86EFAC]",
      name: "Site Boundary & Road Map",
      who: "Surveyors, GIS analysts, planners",
      opensIn: "QGIS, ArcGIS, geojson.io",
      where: "Project → Reports",
      desc: "Exact latitude/longitude borders, alignments, and site layers drawn on the map.",
    },
    {
      ext: "SVG",
      accent: "text-teal-700 dark:text-[#75D4C5]",
      name: "2D Side-View Profile",
      who: "Civil engineers, presentations, docs",
      opensIn: "Any browser, Illustrator, Figma, Word",
      where: "Project → Reports",
      desc: "Crisp scalable drawing showing road or bridge spans, slopes, and height labels along your route.",
    },
    {
      ext: "JSON",
      accent: "text-[#475569] dark:text-[#B8C0CC]",
      name: "Project & Settings Backup",
      who: "Power users, developers, archives",
      opensIn: "Any text or code editor",
      where: "Project → Reports / Settings → Data & Privacy",
      desc: "Complete structured record of parameters, estimates, or your saved workspace defaults.",
    },
  ];

  return (
    <div className="space-y-9">
      <DocHeader
        kicker="Downloads explained"
        title="Which file should I download?"
        description="Not sure whether to send a PDF, DXF, IFC4, or GLB? Use this guide to pick the right download for the person you are sharing it with."
      />

      <div className="divide-y divide-border/70">
        {files.map((f) => (
          <section key={f.ext} className="grid gap-3 py-5 first:pt-2 last:pb-2 md:grid-cols-12">
            <div className="md:col-span-3">
              <p className={`font-mono text-sm font-semibold ${f.accent}`}>{f.ext}</p>
              <p className="mt-0.5 text-sm font-semibold text-foreground">{f.name}</p>
              <p className="mt-0.5 text-[11px] text-muted-foreground">{f.where}</p>
            </div>
            <div className="space-y-1.5 text-sm md:col-span-9">
              <p className="leading-relaxed text-foreground-secondary">{f.desc}</p>
              <p className="text-xs text-muted-foreground">
                <strong className="font-semibold text-foreground">Send to:</strong> {f.who}
                <span className="mx-2 opacity-50">·</span>
                <strong className="font-semibold text-foreground">Opens in:</strong> {f.opensIn}
              </p>
            </div>
          </section>
        ))}
      </div>
    </div>
  );
}

export function ControlsTopic() {
  const mouseControls = [
    { key: "Left Drag", title: "Spin (Orbit)", desc: "Rotate smoothly around your building, bridge, or site." },
    { key: "Right Drag", title: "Slide (Pan)", desc: "Move left, right, forward, or back across the scene or map." },
    { key: "Scroll Wheel", title: "Zoom", desc: "Zoom in closely on joints and rooms, or pull back to see the whole neighborhood." },
    { key: "Click Object", title: "Inspect", desc: "Select a beam, column, pipe, or wall to inspect its size, material, and details." },
  ];

  const keyboard = [
    { key: "Ctrl / Cmd + K", where: "Dashboard", action: "Jump straight to the project search bar" },
    { key: "Ctrl / Cmd + F", where: "AI Assistant", action: "Search past messages inside the active chat" },
    { key: "/", where: "AI Assistant", action: "Show quick slash commands inside the message box" },
    { key: "Arrow Keys", where: "Settings", action: "Move between unit, currency, code, and grade choices" },
    { key: "Enter", where: "Rate Library / BOQ", action: "Save an edited rate or quantity inline" },
    { key: "Esc", where: "Everywhere", action: "Close any popup dialog, cancel edits, or dismiss menus" },
  ];

  return (
    <div className="space-y-9">
      <DocHeader
        kicker="Mouse & keys"
        title="Moving around 3D views & keyboard shortcuts"
        description="Everything you need to orbit around your design, look inside walls, switch views, and save time with shortcuts."
      />

      <section className="space-y-4">
        <h2 className="text-lg font-semibold text-foreground">Mouse controls in 3D</h2>
        <div className="divide-y divide-border/70 border-y border-border text-sm">
          {mouseControls.map((m) => (
            <div key={m.key} className="grid gap-2 py-3.5 sm:grid-cols-12 sm:items-baseline">
              <div className="sm:col-span-3">
                <kbd className="rounded-md border border-border bg-[#f8fafc] px-2 py-0.5 font-mono text-xs font-medium text-primary dark:bg-[#1E2024]">
                  {m.key}
                </kbd>
              </div>
              <div className="sm:col-span-9">
                <span className="font-semibold text-foreground">{m.title}</span>
                <span className="mx-2 text-muted-foreground">—</span>
                <span className="text-foreground-secondary">{m.desc}</span>
              </div>
            </div>
          ))}
        </div>
      </section>

      <section className="space-y-3 border-t border-border pt-7">
        <h2 className="text-lg font-semibold text-foreground">Useful view toggles inside the workspace</h2>
        <ul className="list-disc space-y-2 pl-5 text-sm leading-relaxed text-foreground-secondary">
          <li>
            <strong className="text-foreground">Site View vs 3D Model View:</strong> Use <strong>Site</strong> to see real satellite imagery and surroundings. Switch to <strong>3D</strong> to view your building clearly on a clean drafting grid.
          </li>
          <li>
            <strong className="text-foreground">Section Cut &amp; X-Ray:</strong> Slice cleanly through roofs or floors to check room layout, columns, footings, AC ducts, and pipes hidden inside.
          </li>
          <li>
            <strong className="text-foreground">Grid &amp; Speed Settings:</strong> If your laptop feels slow, open{" "}
            <Link href="/settings?tab=viewport" className="font-semibold text-primary hover:underline">
              Settings → 3D Viewport &amp; AI
            </Link>{" "}
            and switch Graphics Quality to <strong>Performance</strong>.
          </li>
        </ul>
      </section>

      <section className="space-y-4 border-t border-border pt-7">
        <h2 className="text-lg font-semibold text-foreground">Keyboard shortcuts</h2>
        <div className="divide-y divide-border/70 border-y border-border text-sm">
          {keyboard.map((k) => (
            <div
              key={`${k.key}-${k.where}`}
              className="flex flex-wrap items-center justify-between gap-3 py-3"
            >
              <div>
                <p className="font-medium text-foreground">{k.action}</p>
                <p className="text-xs text-muted-foreground">Works in: {k.where}</p>
              </div>
              <kbd className="shrink-0 rounded-md border border-border bg-[#f8fafc] px-2.5 py-0.5 font-mono text-xs font-medium text-foreground dark:bg-[#1E2024]">
                {k.key}
              </kbd>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}

const FAQ_GROUPS = [
  {
    title: "Getting started & safety",
    items: [
      {
        q: "Do I need to be a civil or structural engineer to use StruvoCivil?",
        a: "No. Type what you want in plain English or upload a sketch. StruvoCivil picks sensible starting choices and explains results clearly—just remember a licensed engineer must review and sign off final drawings before building.",
      },
      {
        q: "Can I build straight from StruvoCivil files without an engineer?",
        a: "No. Software cannot inspect real soil on your land, underground water, nearby foundations, or local city permits. Always share the verified package with a licensed PE/SE first.",
      },
      {
        q: "What if I accidentally delete a project?",
        a: "StruvoCivil always shows a confirmation popup before deleting a project or rate. Confirmed project deletions permanently remove that project and its records.",
      },
    ],
  },
  {
    title: "Money, rates & units",
    items: [
      {
        q: "Will changing my material prices in Rate Library affect other users?",
        a: "Never. Non-admin edits save as your own private Custom override. Click Reset on any edited row anytime to restore the standard default price.",
      },
      {
        q: "Why does my USD/EUR/GBP total say it was converted from INR?",
        a: "Existing saved BOQs store their original currency (usually INR). Switching display currency converts amounts using fixed reference rates (1 USD = ₹83 · €0.92 · £0.79) without silently changing your saved rows.",
      },
      {
        q: "Do my units and currency sync across browsers and devices?",
        a: "Yes. Settings → Engineering Defaults saves to your account and updates across open tabs automatically. Look for the green “Synced to your account” status.",
      },
    ],
  },
  {
    title: "Files, maps & troubleshooting",
    items: [
      {
        q: "What if my sketch is blurry or missing a measurement?",
        a: "StruvoCivil flags unclear parts and asks 2–4 short questions with smart defaults before building, instead of guessing silently.",
      },
      {
        q: "Why is my 3D map flat instead of showing hills?",
        a: "Real 3D elevation terrain needs an online terrain token and internet access. When unavailable, the map switches safely to a flat globe so you can keep working.",
      },
      {
        q: "The 3D viewport feels slow on my laptop. What can I do?",
        a: "Open Settings → 3D Viewport & AI and change Graphics Quality from Auto/High to Balanced or Performance.",
      },
      {
        q: "Why is a steel CNC download button locked?",
        a: "Safety Gate 1 locks manufacturing files whenever any member is overstressed or the model is still only an Early Idea or First Estimate. Fix the warnings first to unlock fabrication files.",
      },
    ],
  },
];

export function FaqTopic() {
  return (
    <div className="space-y-9">
      <DocHeader
        kicker="Common questions"
        title="Plain-English answers & troubleshooting"
        description="Quick fixes and honest answers to the questions people ask most often."
      />

      <div className="space-y-8">
        {FAQ_GROUPS.map((grp) => (
          <section key={grp.title} className="space-y-2">
            <h2 className="text-lg font-semibold text-foreground">{grp.title}</h2>
            <div className="divide-y divide-border/70 border-y border-border">
              {grp.items.map((item) => (
                <details key={item.q} className="group py-4">
                  <summary className="flex cursor-pointer list-none items-center justify-between gap-4 text-sm font-semibold text-foreground transition hover:text-primary">
                    <span>{item.q}</span>
                    <ChevronDown
                      className="size-4 shrink-0 text-muted-foreground transition-transform group-open:rotate-180"
                      aria-hidden="true"
                    />
                  </summary>
                  <p className="mt-2.5 text-sm leading-relaxed text-muted-foreground">
                    {item.a}
                  </p>
                </details>
              ))}
            </div>
          </section>
        ))}
      </div>
    </div>
  );
}

export function EngineersTopic() {
  const [cat, setCat] = useState("All");
  const categories = ["All", "Design", "Verify", "BIM", "View", "Export"];

  const filtered = useMemo(
    () => (cat === "All" ? SLASH_COMMANDS : SLASH_COMMANDS.filter((c) => c.category === cat)),
    [cat],
  );

  return (
    <div className="space-y-9">
      <DocHeader
        kicker="For engineers"
        title="Technical reference"
        description="Optional deep-dive reference covering all 20 Assistant slash commands, supported design code editions, concrete/steel SI equivalents, canonical unit governance, and QA gates."
      />

      <aside className="border-l-2 border-primary/70 py-0.5 pl-4 text-sm leading-relaxed text-foreground-secondary">
        <p className="text-xs font-semibold uppercase tracking-wide text-primary">
          Deterministic solver guarantee
        </p>
        <p className="mt-1">
          The AI interprets intent and orchestrates workflows; validated deterministic mathematical solvers perform all engineering calculations. Geometry, quantities, and ModelRevisions are persisted in canonical SI units (<span className="font-mono">m, m², m³, kg, MPa</span>) with explicit input provenance (<span className="font-mono">USER | SITE_DATA | CODE_TABLE | CAD_PARSED | IFC_PARSED | IMAGE_ESTIMATED | ASSUMED</span>).
        </p>
      </aside>

      <section className="space-y-3">
        <h2 className="text-lg font-semibold text-foreground">Regional design codes</h2>
        <div className="divide-y divide-border/70 border-y border-border text-sm">
          {[
            { code: "IS 456 / CPWD", region: "India (IN)", std: "IS 456:2000 · IS 1786 / SP 34 · IS 800:2007" },
            { code: "ACI 318 / RSMeans", region: "United States (US)", std: "ACI 318-19 · ASTM A615" },
            { code: "Eurocode 2", region: "European Union (EU)", std: "EN 1992-1-1 · EN 10080" },
          ].map((row) => (
            <div key={row.code} className="flex flex-wrap items-baseline justify-between gap-2 py-3">
              <div>
                <span className="font-semibold text-foreground">{row.code}</span>
                <p className="mt-0.5 font-mono text-xs text-muted-foreground">{row.std}</p>
              </div>
              <span className="text-xs font-medium text-primary">{row.region}</span>
            </div>
          ))}
        </div>
      </section>

      <section className="space-y-3 border-t border-border pt-7">
        <h2 className="text-lg font-semibold text-foreground">Material grade SI equivalents</h2>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-border text-xs uppercase tracking-wider text-muted-foreground">
              <tr>
                <th className="py-2 pr-4">Grade</th>
                <th className="py-2 pr-4">Strength</th>
                <th className="py-2 pr-4">Eurocode</th>
                <th className="py-2">US / ASTM</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/70 font-mono text-xs">
              <tr><td className="py-2.5 pr-4 font-semibold text-foreground">M20</td><td className="py-2.5 pr-4">fck 20 MPa</td><td className="py-2.5 pr-4">C16/20</td><td className="py-2.5">2,900 psi</td></tr>
              <tr><td className="py-2.5 pr-4 font-semibold text-foreground">M25</td><td className="py-2.5 pr-4">fck 25 MPa</td><td className="py-2.5 pr-4">C20/25</td><td className="py-2.5">3,625 psi</td></tr>
              <tr><td className="py-2.5 pr-4 font-semibold text-foreground">M30</td><td className="py-2.5 pr-4">fck 30 MPa</td><td className="py-2.5 pr-4">C25/30</td><td className="py-2.5">4,350 psi</td></tr>
              <tr><td className="py-2.5 pr-4 font-semibold text-foreground">M35</td><td className="py-2.5 pr-4">fck 35 MPa</td><td className="py-2.5 pr-4">C28/35</td><td className="py-2.5">5,075 psi</td></tr>
              <tr><td className="py-2.5 pr-4 font-semibold text-foreground">Fe415</td><td className="py-2.5 pr-4">fy 415 MPa</td><td className="py-2.5 pr-4">B400</td><td className="py-2.5">Grade 60</td></tr>
              <tr><td className="py-2.5 pr-4 font-semibold text-foreground">Fe500</td><td className="py-2.5 pr-4">fy 500 MPa</td><td className="py-2.5 pr-4">B500B</td><td className="py-2.5">Grade 72</td></tr>
              <tr><td className="py-2.5 pr-4 font-semibold text-foreground">Fe550</td><td className="py-2.5 pr-4">fy 550 MPa</td><td className="py-2.5 pr-4">B550</td><td className="py-2.5">Grade 80</td></tr>
            </tbody>
          </table>
        </div>
      </section>

      <section className="space-y-4 border-t border-border pt-7">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-lg font-semibold text-foreground">
            All Assistant slash commands ({filtered.length})
          </h2>
          <div className="flex flex-wrap items-center gap-4 text-xs" role="tablist" aria-label="Filter slash commands">
            {categories.map((c) => {
              const active = cat === c;
              return (
                <button
                  key={c}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  onClick={() => setCat(c)}
                  className={`pb-0.5 font-medium transition ${
                    active
                      ? "border-b-2 border-primary font-semibold text-primary"
                      : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  {c}
                </button>
              );
            })}
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full min-w-[640px] border-collapse text-sm">
            <thead className="border-y border-border text-left text-xs font-semibold uppercase tracking-wider text-muted-foreground">
              <tr>
                <th className="py-2.5 pr-4">Command</th>
                <th className="py-2.5 pr-4">Label</th>
                <th className="py-2.5 pr-4">Category</th>
                <th className="py-2.5 pr-4">Type</th>
                <th className="py-2.5">Description</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/70">
              {filtered.map((cmd) => (
                <tr key={cmd.command}>
                  <td className="py-2.5 pr-4 font-mono text-xs font-semibold text-primary">{cmd.command}</td>
                  <td className="py-2.5 pr-4 font-medium text-foreground">{cmd.label}</td>
                  <td className="py-2.5 pr-4 text-xs text-muted-foreground">{cmd.category ?? "General"}</td>
                  <td
                    className={`py-2.5 pr-4 text-xs font-semibold ${
                      cmd.kind === "local"
                        ? "text-emerald-700 dark:text-[#86EFAC]"
                        : "text-sky-700 dark:text-[#7DD3FC]"
                    }`}
                  >
                    {cmd.kind === "local" ? "Instant" : "Prompt"}
                  </td>
                  <td className="py-2.5 text-xs text-muted-foreground">{cmd.description}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section className="space-y-3 border-t border-border pt-7">
        <h2 className="text-lg font-semibold text-foreground">NIST conversion factors &amp; FX benchmarks</h2>
        <div className="grid gap-6 font-mono text-xs text-muted-foreground sm:grid-cols-2">
          <ul className="space-y-1.5">
            <li><strong className="text-foreground">Length:</strong> 1 m = 3.280839895 ft · 1 mm = 0.039370079 in</li>
            <li><strong className="text-foreground">Area:</strong> 1 m² = 10.763910417 ft²</li>
            <li><strong className="text-foreground">Volume:</strong> 1 m³ = 1.307950619 yd³</li>
            <li><strong className="text-foreground">Mass:</strong> 1 kg = 2.204622622 lb</li>
          </ul>
          <ul className="space-y-1.5">
            <li><strong className="text-foreground">FX (per 1 USD):</strong> INR 83.0 · EUR 0.92 · GBP 0.79</li>
            <li><strong className="text-foreground">Preferences API:</strong> GET / PUT /api/auth/preferences</li>
            <li><strong className="text-foreground">Rate Library API:</strong> GET / POST / PUT / DELETE /api/admin/rates</li>
          </ul>
        </div>
      </section>
    </div>
  );
}
