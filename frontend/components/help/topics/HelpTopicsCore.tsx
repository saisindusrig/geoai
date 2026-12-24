"use client";

import { useState } from "react";
import Link from "next/link";
import { Check, Copy } from "lucide-react";
import { toast } from "@/lib/toast";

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

function Note({
  label,
  tone = "info",
  children,
}: {
  label: string;
  tone?: "info" | "tip" | "warn";
  children: React.ReactNode;
}) {
  const bar =
    tone === "tip"
      ? "border-emerald-500/70 dark:border-[#4ADE80]/60"
      : tone === "warn"
        ? "border-amber-500/70 dark:border-[#F5B94A]/60"
        : "border-primary/70";
  const text =
    tone === "tip"
      ? "text-emerald-700 dark:text-[#86EFAC]"
      : tone === "warn"
        ? "text-amber-700 dark:text-[#FCD581]"
        : "text-primary";

  return (
    <aside className={`border-l-2 py-0.5 pl-4 text-sm leading-relaxed ${bar}`}>
      <p className={`text-xs font-semibold uppercase tracking-wide ${text}`}>{label}</p>
      <div className="mt-1 text-foreground-secondary">{children}</div>
    </aside>
  );
}

export function QuickStartTopic() {
  const steps = [
    {
      num: "1",
      title: "Create your first project",
      how: [
        "Click the + New project button on the Dashboard (or in the top bar of this page).",
        "Give it a simple name you will recognize later, such as “Corner Plot Office” or “North Road Upgrade”.",
        "Optionally choose a starting workspace (Architecture, Structural, MEPF, or Civil). You can switch freely anytime.",
        "Check the small Defaults note inside the popup showing your active units and currency (for example: Metric · INR · 10% buffer). Click Edit if you want to change them first.",
      ],
      tip: "Don’t worry about picking the exact structure type upfront. Once inside, StruvoCivil understands plain-English descriptions automatically.",
    },
    {
      num: "2",
      title: "Place it on the map or draw your outline",
      how: [
        "Open the Site / Map view inside your project and search your city, area, or exact address.",
        "For buildings or warehouses, click Draw Site Boundary and mark the corners of your plot.",
        "For roads, bridges, or pipelines, click Draw Road on Map and trace the centerline from start to finish.",
        "If you don’t have the exact plot ready yet, skip this step—you can start with default dimensions and place it later.",
      ],
      tip: "Drawing your real plot helps align sunlight, setbacks, and site slope properly from the very first draft.",
    },
    {
      num: "3",
      title: "Describe what you want to build",
      how: [
        "Open the AI Assistant panel on the right side of the workspace.",
        "Write what you have in mind in normal words—include rough length, width, number of floors, or needs like parking or truck doors.",
        "If you already have a photo, hand sketch, PDF plan, or CAD drawing, drag it right into the chat or click Upload in the Plan panel.",
        "If any key measurement is missing (like floor count or ceiling height), StruvoCivil asks 2–4 short multiple-choice questions before building.",
      ],
      tip: "Keep refining naturally: “Add a terrace on top”, “Make the ground floor taller”, or “Check if any pipes hit beams”.",
    },
    {
      num: "4",
      title: "Look around in 3D and review the rough cost",
      how: [
        "Drag with your left mouse button to spin around the 3D view, right-drag to slide, and scroll to zoom.",
        "Use Section or X-Ray mode to look inside walls, floors, and ceilings.",
        "Open Estimate (BOQ) to review itemized quantities and edit any quantity or price inline.",
        "Open Cost Analysis to see Low, Medium, and High planning ranges plus your biggest cost drivers.",
      ],
      tip: "Every number in the bottom Engineering dock follows your preferred units (meters vs feet) and currency (₹, $, €, £).",
    },
    {
      num: "5",
      title: "Download and share your files",
      how: [
        "Open Reports & Export Center inside your project.",
        "Download the PDF report for clients or partners, or the CSV spreadsheet to open in Excel or Google Sheets.",
        "Send DXF, IFC4, STEP, or GLB files to your architect, contractor, or licensed structural engineer for detailed review and site sign-off.",
      ],
      tip: "Always check the status label (First Estimate vs Checked by Software) before sharing so everyone knows what still needs site verification.",
    },
  ];

  return (
    <div className="space-y-9">
      <DocHeader
        kicker="Quick start"
        title="Get started in 5 simple steps"
        description="You do not need any engineering background to use StruvoCivil. Follow this walkthrough to go from a blank screen to a 3D model, material list, cost estimate, and shareable report."
      />

      <Note label="Before you begin" tone="tip">
        Even one simple sentence like <strong>“2-storey shop on a 12m × 18m plot”</strong> is enough to begin. You can update sizes, material prices, or site location anytime later.
      </Note>

      <div className="divide-y divide-border/70">
        {steps.map((s) => (
          <section key={s.num} className="space-y-3 py-7 first:pt-2 last:pb-2">
            <h2 className="text-lg font-semibold tracking-tight text-foreground">
              <span className="mr-2 font-mono text-primary">{s.num}.</span>
              {s.title}
            </h2>
            <ul className="list-disc space-y-2 pl-5 text-sm leading-relaxed text-foreground-secondary">
              {s.how.map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
            <p className="pt-1 text-xs text-muted-foreground">
              <strong className="font-semibold text-primary">Tip:</strong> {s.tip}
            </p>
          </section>
        ))}
      </div>

      <section className="space-y-3 border-t border-border pt-7">
        <h2 className="text-base font-semibold text-foreground">Where to go next</h2>
        <ul className="space-y-2 text-sm text-foreground-secondary">
          <li>
            <Link href="/help/examples" className="font-medium text-primary hover:underline">
              Example ideas to try
            </Link>{" "}
            : Copy ready-made requests directly into the Assistant.
          </li>
          <li>
            <Link href="/help/uploading-files" className="font-medium text-primary hover:underline">
              Uploading files
            </Link>{" "}
            : Tips for photographing paper sketches and importing CAD/PDFs.
          </li>
          <li>
            <Link href="/settings?tab=engineering" className="font-medium text-primary hover:underline">
              Units &amp; Currency settings
            </Link>{" "}
            : Choose meters or feet and ₹, $, €, or £.
          </li>
        </ul>
      </section>
    </div>
  );
}

export function WhatYouCanBuildTopic() {
  const workspaces = [
    {
      name: "Architecture",
      plain: "Rooms, layout, windows & look",
      accent: "text-teal-700 dark:text-[#75D4C5]",
      bestFor: "Homes, offices, shops, schools, apartments, clinics, hotels, lobbies.",
      handles: [
        "Arranging rooms, floor counts, ceiling heights, corridors, stairs, and emergency exits.",
        "Placing windows and doors to balance daylight, shade, and street frontage.",
        "Checking plot coverage, setbacks, and usable floor area.",
        "Producing 2D floor plans, building sections, elevations, and 3D massing.",
      ],
      handOff: "Shares walls, floor heights, and room sizes with Structural and MEPF so columns and ducts line up cleanly.",
    },
    {
      name: "Structural",
      plain: "Columns, beams, slabs & safety",
      accent: "text-sky-700 dark:text-[#7DD3FC]",
      bestFor: "Steel warehouses, concrete building frames, mezzanines, canopies, foundations, bridges.",
      handles: [
        "Sizing concrete or steel columns, beams, trusses, slabs, and stairs.",
        "Adding footings, pedestals, pile caps, base plates, bolts, and reinforcement bars.",
        "Checking whether every member safely carries weight, wind, and earthquake loads.",
        "Showing color-coded stress views so you immediately see which parts work hardest.",
      ],
      handOff: "Sends exact beam depths and column positions to Architecture and MEPF so pipes never run through solid steel or concrete.",
    },
    {
      name: "MEPF (Building Systems)",
      plain: "Air conditioning, water, drains & power",
      accent: "text-indigo-700 dark:text-[#A5B4FC]",
      bestFor: "Any building needing AC cooling, plumbing, fire safety, or electrical panels.",
      handles: [
        "Estimating how much cooling, fresh air, water, and electricity the building needs.",
        "Routing AC ducts, water supply pipes, waste pipes, and fire sprinklers above ceilings.",
        "Checking if ducts or pipes collide with beams, walls, or each other.",
        "Sizing main equipment rooms, shafts, panels, and riser spaces.",
      ],
      handOff: "Flags ceiling-space shortages and bumps so Structural or Architecture can adjust before construction starts.",
    },
    {
      name: "Civil & Site",
      plain: "Roads, bridges, land & water",
      accent: "text-amber-700 dark:text-[#FCD581]",
      bestFor: "Roads, flyovers, culverts, water pipelines, retaining walls, drains, plot leveling.",
      handles: [
        "Tracing smooth road curves, slopes, shoulders, lanes, and crash barriers.",
        "Sizing underground drainage pipes, trenches, manholes, and roadside gutters.",
        "Calculating how much soil must be dug out or filled in to level the land.",
        "Generating flat side-view elevation profiles showing heights along a route.",
      ],
      handOff: "Connects real ground elevation and site grading directly beneath buildings and foundations.",
    },
  ];

  return (
    <div className="space-y-9">
      <DocHeader
        kicker="What you can build"
        title="One project, 4 connected workspaces"
        description="Instead of juggling separate apps for layout, structure, pipes, and roads, every project gives you 4 specialized tabs that share the same 3D site and warn each other when something changes."
      />

      <div className="divide-y divide-border/70">
        {workspaces.map((ws) => (
          <section key={ws.name} className="space-y-3 py-7 first:pt-2 last:pb-2">
            <div>
              <h2 className="text-lg font-semibold text-foreground">{ws.name}</h2>
              <p className={`text-xs font-semibold ${ws.accent}`}>{ws.plain}</p>
            </div>
            <p className="text-sm text-muted-foreground">
              <strong className="font-semibold text-foreground">Best for:</strong> {ws.bestFor}
            </p>
            <ul className="list-disc space-y-1.5 pl-5 text-sm leading-relaxed text-foreground-secondary">
              {ws.handles.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
            <p className="text-xs leading-relaxed text-muted-foreground">
              <strong className="font-semibold text-foreground">How it connects:</strong> {ws.handOff}
            </p>
          </section>
        ))}
      </div>

      <section className="space-y-4 border-t border-border pt-7">
        <h2 className="text-lg font-semibold text-foreground">
          How changes flow between tabs
        </h2>
        <div className="divide-y divide-border/70 text-sm">
          <div className="py-3">
            <p className="font-semibold text-foreground">Add a floor in Architecture</p>
            <p className="mt-0.5 text-muted-foreground">
              Structural sees that the total building weight increased and offers to re-size columns and footings.
            </p>
          </div>
          <div className="py-3">
            <p className="font-semibold text-foreground">Make a beam deeper in Structural</p>
            <p className="mt-0.5 text-muted-foreground">
              MEPF checks whether AC ducts or water pipes still fit underneath and flags any new bumps.
            </p>
          </div>
          <div className="py-3">
            <p className="font-semibold text-foreground">Re-grade the land in Civil</p>
            <p className="mt-0.5 text-muted-foreground">
              Foundations and drainage lines re-check ground levels so nothing floats above the ground or floods.
            </p>
          </div>
        </div>
      </section>
    </div>
  );
}

const PROMPT_GROUPS = [
  {
    group: "Homes & Small Buildings",
    accent: "text-teal-700 dark:text-[#75D4C5]",
    prompts: [
      { title: "2-storey house", text: "Design a 2-storey family home on a 12m × 18m plot with 3 bedrooms, ground-floor parking, and a rooftop terrace." },
      { title: "Corner shop & flats", text: "Plan a 3-floor building with open retail shops on the ground floor and 2-bedroom apartments on floors 2 and 3." },
      { title: "From a paper sketch", text: "Look at my attached hand sketch and build the 3D layout. Ask me first if any room size is unclear." },
    ],
  },
  {
    group: "Offices & Commercial Spaces",
    accent: "text-sky-700 dark:text-[#7DD3FC]",
    prompts: [
      { title: "Daylit office", text: "Sketch a 4-floor office building with big glass windows on the shaded side, a central lift core, and two safe exit stairs." },
      { title: "Basement parking", text: "Check how many floors and columns fit efficiently with open parking on the ground level." },
      { title: "Compare options", text: "Compare 3 different building structure options for this plot and tell me which costs less and builds faster." },
    ],
  },
  {
    group: "Warehouses & Industrial Sheds",
    accent: "text-indigo-700 dark:text-[#A5B4FC]",
    prompts: [
      { title: "Steel warehouse", text: "Design a 20m × 40m steel warehouse with 8m clear roof height, wide rolling truck doors, and concrete footings." },
      { title: "Add mezzanine", text: "Add a small office mezzanine along the front wall and re-check the steel columns." },
      { title: "Save steel cost", text: "Resize the beams and columns where possible to reduce total steel weight without lowering roof clearance." },
    ],
  },
  {
    group: "Roads, Bridges & Pipes",
    accent: "text-amber-700 dark:text-[#FCD581]",
    prompts: [
      { title: "2-lane road", text: "Plan a 2-lane road along the line I drew on the map with shoulders and rainwater drains on both sides." },
      { title: "Road bridge / flyover", text: "Design a 4-lane flyover crossing along my alignment with 5.5m clearance underneath." },
      { title: "Drainage pipe", text: "Lay a 600mm underground rainwater pipeline along the road line and estimate digging and refill soil volume." },
    ],
  },
  {
    group: "Pipes, AC & Clash Fixing",
    accent: "text-emerald-700 dark:text-[#86EFAC]",
    prompts: [
      { title: "Spot bumps", text: "Find any places where AC ducts or water pipes bump into beams or columns, and explain how to fix them." },
      { title: "Estimate cooling & power", text: "Estimate rough air conditioning, water, and electricity needs for this building." },
      { title: "Ceiling space check", text: "Check if there is enough room above the false ceiling to run ducts and sprinkler pipes cleanly." },
    ],
  },
  {
    group: "Costs & Simple Explanations",
    accent: "text-rose-700 dark:text-[#FCA5A5]",
    prompts: [
      { title: "Plain-English budget", text: "Explain the total cost estimate and the top 5 items I am paying for in simple everyday language." },
      { title: "What is still assumed?", text: "List every number that is still a guess right now (like soil strength or bylaws) so I know what to verify on site." },
      { title: "Ready for my engineer?", text: "Check what is still missing before I hand these drawings over to a licensed engineer." },
    ],
  },
];

export function ExamplesTopic() {
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  const copyText = async (key: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedKey(key);
      toast("Copied. Paste into the StruvoCivil Assistant!", { variant: "success" });
      window.setTimeout(() => setCopiedKey((cur) => (cur === key ? null : cur)), 1800);
    } catch {
      toast("Could not copy automatically. Select the text manually.", { variant: "error" });
    }
  };

  return (
    <div className="space-y-9">
      <DocHeader
        kicker="Example ideas to try"
        title="Ready-to-copy prompts"
        description="Not sure what to write in the chat? Click Copy next to any example below, paste it into the StruvoCivil Assistant inside a project, and swap in your own sizes or goals."
      />

      <Note label="Simple formula for great results" tone="tip">
        Mention just <strong>3 things</strong>: <strong>what it is</strong> (house, warehouse, road), <strong>rough size</strong> (20m × 40m, 3 floors, 2 lanes), and <strong>one goal</strong> (parking below, lots of daylight, lower steel cost).
      </Note>

      <div className="divide-y divide-border/70">
        {PROMPT_GROUPS.map((grp) => (
          <section key={grp.group} className="space-y-4 py-7 first:pt-2 last:pb-2">
            <h2 className={`text-base font-semibold ${grp.accent}`}>{grp.group}</h2>
            <div className="space-y-5">
              {grp.prompts.map((p) => {
                const key = `${grp.group}:${p.title}`;
                const copied = copiedKey === key;
                return (
                  <div key={key} className="flex flex-wrap items-start justify-between gap-4 border-l-2 border-border pl-4">
                    <div className="min-w-0 flex-1">
                      <p className="text-xs font-semibold text-foreground">{p.title}</p>
                      <p className="mt-1 text-sm leading-relaxed text-foreground-secondary">
                        “{p.text}”
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => void copyText(key, p.text)}
                      className="inline-flex shrink-0 items-center gap-1.5 py-1 text-xs font-semibold text-primary transition hover:underline"
                    >
                      {copied ? (
                        <>
                          <Check className="size-3.5 text-emerald-600 dark:text-[#4ADE80]" aria-hidden="true" />
                          Copied
                        </>
                      ) : (
                        <>
                          <Copy className="size-3.5" aria-hidden="true" />
                          Copy
                        </>
                      )}
                    </button>
                  </div>
                );
              })}
            </div>
          </section>
        ))}
      </div>
    </div>
  );
}

export function UploadingFilesTopic() {
  const groups = [
    {
      title: "Photos, hand sketches & scanned PDFs",
      exts: ".png · .jpg · .jpeg · .webp · .pdf",
      accent: "text-amber-700 dark:text-[#FCD581]",
      whatWeRead: "Room labels, outer dimensions, floor counts, rough wall shapes, and visible doors/windows.",
      note: "Any blurry, missing, or conflicting numbers are flagged clearly and confirmed with you before building.",
    },
    {
      title: "2D CAD drawings",
      exts: ".dxf · .dwg",
      accent: "text-sky-700 dark:text-[#7DD3FC]",
      whatWeRead: "Exact drawing units (mm, m, ft), layers, grid lines, column spans, walls, and dimension text.",
      note: "If a drawing has no unit scale set (or mixes mm and meters), StruvoCivil warns you instead of guessing the wrong size.",
    },
    {
      title: "BIM & precision 3D CAD files",
      exts: ".ifc · .step · .stp",
      accent: "text-teal-700 dark:text-[#75D4C5]",
      whatWeRead: "Storey levels, real typed walls/beams/columns/pipes, materials, shapes, and exact 3D placement.",
      note: "Best format to upload when you already have an architect’s or engineer’s real model.",
    },
    {
      title: "Visual 3D shapes",
      exts: ".glb · .gltf · .obj · .stl",
      accent: "text-indigo-700 dark:text-[#A5B4FC]",
      whatWeRead: "Outer size, proportions, scale, and visual 3D shape so you can place it on your site and inspect it.",
      note: "Used strictly as a visual reference—never assumed to contain steel grades, concrete strength, or verified safety data.",
    },
    {
      title: "Maps, tables & plain notes",
      exts: ".geojson · .json · .csv · .txt",
      accent: "text-emerald-700 dark:text-[#86EFAC]",
      whatWeRead: "Plot corners, road centerlines, coordinate points, material lists, or written design briefs.",
      note: "Great for importing survey coordinates or client requirements quickly.",
    },
  ];

  return (
    <div className="space-y-9">
      <DocHeader
        kicker="Uploading files"
        title="Bring in your sketches, photos, drawings & 3D files"
        description="StruvoCivil accepts 18 everyday and professional file formats. Drag a file straight into the Assistant chat box or click Upload inside the Plan panel."
      />

      <div className="divide-y divide-border/70">
        {groups.map((g) => (
          <section key={g.title} className="space-y-2 py-6 first:pt-2 last:pb-2">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h2 className="text-base font-semibold text-foreground">{g.title}</h2>
              <span className={`font-mono text-xs font-semibold ${g.accent}`}>{g.exts}</span>
            </div>
            <p className="text-sm leading-relaxed text-foreground-secondary">
              <strong className="font-semibold text-foreground">What gets read:</strong> {g.whatWeRead}
            </p>
            <p className="text-sm leading-relaxed text-muted-foreground">
              <strong className="font-semibold text-foreground">Good to know:</strong> {g.note}
            </p>
          </section>
        ))}
      </div>

      <section className="space-y-5 border-t border-border pt-7">
        <h2 className="text-lg font-semibold text-foreground">
          How to take a great photo of a paper sketch
        </h2>
        <div className="grid gap-8 text-sm leading-relaxed md:grid-cols-2">
          <div className="space-y-2">
            <h3 className="text-sm font-semibold text-emerald-700 dark:text-[#86EFAC]">Do this</h3>
            <ul className="list-disc space-y-1.5 pl-5 text-foreground-secondary">
              <li>Shoot straight down from directly above (not at a tilted angle).</li>
              <li>Use bright, even room light without a shadow over the paper.</li>
              <li>Write outer widths clearly, like “12m” or “40 ft”.</li>
              <li>Label rooms simply (Kitchen, Shop, Parking, Stairs).</li>
            </ul>
          </div>
          <div className="space-y-2">
            <h3 className="text-sm font-semibold text-amber-700 dark:text-[#FCD581]">Avoid this</h3>
            <ul className="list-disc space-y-1.5 pl-5 text-foreground-secondary">
              <li>Cropping off the outer walls or dimension numbers.</li>
              <li>Blurry camera focus or heavy glare on glossy printouts.</li>
              <li>Mixing feet and meters without writing the unit next to each number.</li>
              <li>Uploading password-protected PDFs (export an unlocked copy first).</li>
            </ul>
          </div>
        </div>
      </section>
    </div>
  );
}

export function UnitsMoneyPricesTopic() {
  return (
    <div className="space-y-9">
      <DocHeader
        kicker="Units, money & prices"
        title="Control meters vs feet, currency & your own material prices"
        description="Your choices apply automatically across Estimate, Cost Analysis, Reports, the bottom dock, and new projects—and save safely to your account."
      />

      <section className="space-y-3">
        <h2 className="text-lg font-semibold text-foreground">1. Switch between Metric and Imperial</h2>
        <p className="text-sm leading-relaxed text-foreground-secondary">
          Open{" "}
          <Link href="/settings?tab=engineering" className="font-semibold text-primary hover:underline">
            Settings → Engineering Defaults
          </Link>{" "}
          and choose <strong>Metric</strong> (m, m², m³, kg) or <strong>Imperial</strong> (ft, ft², yd³, lb).
        </p>
        <div className="divide-y divide-border/70 border-y border-border text-sm">
          {[
            { k: "Length", m: "10.00 m", i: "32.81 ft" },
            { k: "Area", m: "100.0 m²", i: "1,076.4 ft²" },
            { k: "Concrete volume", m: "12.50 m³", i: "16.35 yd³" },
            { k: "Steel weight", m: "100.0 kg", i: "220.5 lb" },
          ].map((row) => (
            <div key={row.k} className="flex items-center justify-between py-2.5">
              <span className="text-foreground-secondary">{row.k}</span>
              <span className="font-mono text-xs text-foreground">
                {row.m} <span className="text-muted-foreground">↔</span> {row.i}
              </span>
            </div>
          ))}
        </div>
        <p className="text-xs text-muted-foreground">
          Behind the scenes, calculations stay in exact Metric units so rounding errors never pile up—Imperial converts cleanly whenever numbers are shown to you.
        </p>
      </section>

      <section className="space-y-4 border-t border-border pt-7">
        <h2 className="text-lg font-semibold text-foreground">2. Choose your currency &amp; budget buffer</h2>
        <p className="text-sm leading-relaxed text-foreground-secondary">
          In the same Settings tab, pick <strong>INR (₹)</strong>, <strong>USD ($)</strong>, <strong>EUR (€)</strong>, or <strong>GBP (£)</strong>, plus an extra cushion for unexpected site costs:
        </p>
        <ul className="list-disc space-y-1.5 pl-5 text-sm leading-relaxed text-foreground-secondary">
          <li><strong className="text-foreground">5% (Tight):</strong> Clear scope with confirmed local quotes.</li>
          <li><strong className="text-foreground">10% (Standard):</strong> Sensible everyday choice for planning budgets.</li>
          <li><strong className="text-foreground">15% (Buffer):</strong> Extra safety margin for early ideas or changing market prices.</li>
        </ul>
        <Note label="Why do I sometimes see a conversion note?" tone="info">
          Older saved estimates store their original prices (usually in INR). When you view them in USD, EUR, or GBP, StruvoCivil converts the display using a fixed reference rate (<strong>1 USD = ₹83 · €0.92 · £0.79</strong>) and labels it clearly so original records are never overwritten.
        </Note>
      </section>

      <section className="space-y-3 border-t border-border pt-7">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="text-lg font-semibold text-foreground">3. Customize your material &amp; labor prices</h2>
          <Link href="/admin/rates" className="text-xs font-semibold text-primary hover:underline">
            Open Rate Library →
          </Link>
        </div>
        <ol className="list-decimal space-y-2 pl-5 text-sm leading-relaxed text-foreground-secondary">
          <li>Open <strong>Rate Library</strong> from Settings (available to every user, not just admins).</li>
          <li>Use Search or category tabs (Concrete, Steel, Earthwork &amp; Road, Pipes &amp; Drainage, Formwork &amp; Safety) to find an item.</li>
          <li>Click any rate box, type your local price, and press <strong>Enter</strong> (or click the checkmark) to save. Press <strong>Esc</strong> to cancel.</li>
          <li>Use the <strong>pencil icon</strong> on a row to edit its description, unit, or currency.</li>
          <li>Click <strong>+ Add rate</strong> at the top right to add a custom item such as tiles or paint.</li>
          <li>Your edits display <strong className="text-primary">Custom</strong> and stay <strong>private to your account</strong>—click Reset anytime to return to the standard default price.</li>
        </ol>
      </section>

      <section className="space-y-2 border-t border-border pt-7">
        <h2 className="text-lg font-semibold text-foreground">4. Editing a single project&apos;s bill of quantities (BOQ)</h2>
        <p className="text-sm leading-relaxed text-foreground-secondary">
          Inside any project, open <strong>Estimate</strong> to tweak quantities or unit rates for just that project without changing your Rate Library. Totals update immediately, and clicking <strong>Save BOQ</strong> saves your override clearly marked as a manual edit.
        </p>
      </section>
    </div>
  );
}
