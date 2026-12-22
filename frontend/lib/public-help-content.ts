export type PublicHelpCategoryId =
  | "getting-started"
  | "what-you-can-build"
  | "files-and-maps"
  | "workspace-and-inspection"
  | "costs-units-exports"
  | "safety-and-accounts";

export type PublicHelpArticle = {
  id: string;
  categoryId: PublicHelpCategoryId;
  title: string;
  summary: string;
  readTime: string;
  keywords: string[];
  sections: {
    heading: string;
    body?: string;
    bullets?: string[];
  }[];
  note?: {
    title: string;
    text: string;
  };
};

export type PublicHelpCategory = {
  id: PublicHelpCategoryId;
  title: string;
  description: string;
  icon: "compass" | "layers" | "upload" | "cube" | "calculator" | "shield";
};

export type PublicHelpFaq = {
  id: string;
  question: string;
  answer: string;
  keywords: string[];
};

export const QUICK_SEARCH_TAGS: { label: string; query: string }[] = [
  { label: "Getting started", query: "getting started" },
  { label: "Upload a sketch", query: "sketch" },
  { label: "Export formats", query: "export" },
  { label: "Ready to build?", query: "status" },
  { label: "Costs & units", query: "boq" },
  { label: "3D map & terrain", query: "terrain" },
];

export const FEATURED_ARTICLES: {
  articleId: string;
  eyebrow: string;
  title: string;
  description: string;
  cta: string;
  icon: "sparkles" | "shield";
}[] = [
  {
    articleId: "first-project-guide",
    eyebrow: "Beginner's Guide",
    title: "New to StruvoCivil? Start here",
    description:
      "Go from a plain-English idea, sketch, or plot boundary to a 3D concept, quantity estimate, and shareable report.",
    cta: "Read guide",
    icon: "sparkles",
  },
  {
    articleId: "readiness-statuses",
    eyebrow: "Good to know",
    title: "Early ideas vs ready to build",
    description:
      "See how StruvoCivil separates rough concepts, assumed guesses, software-checked models, and licensed engineer approval.",
    cta: "Read guide",
    icon: "shield",
  },
];

export const PUBLIC_HELP_CATEGORIES: PublicHelpCategory[] = [
  {
    id: "getting-started",
    title: "Getting Started",
    description: "What StruvoCivil does, who it is built for, and how your first project comes together.",
    icon: "compass",
  },
  {
    id: "what-you-can-build",
    title: "What You Can Build",
    description: "Explore buildings, structural frames, mechanical/electrical/plumbing systems, roads, bridges, dams, and pipelines.",
    icon: "layers",
  },
  {
    id: "files-and-maps",
    title: "Sketches, Files & Maps",
    description: "Upload hand sketches, PDFs, CAD/BIM files, or 3D models and place projects on real-world terrain.",
    icon: "upload",
  },
  {
    id: "workspace-and-inspection",
    title: "3D Workspace & Inspection",
    description: "Understand 5-layer models, Section cutaway, X-Ray view, revisions, and everyday controls.",
    icon: "cube",
  },
  {
    id: "costs-units-exports",
    title: "Costs, Units & Exports",
    description: "Preliminary BOQ quantities, metric or imperial units, currencies, and CAD/reporting downloads.",
    icon: "calculator",
  },
  {
    id: "safety-and-accounts",
    title: "Safety, Privacy & Accounts",
    description: "Readiness statuses, engineer review rules, how your data is handled, and signing in when ready.",
    icon: "shield",
  },
];

export const PUBLIC_HELP_ARTICLES: PublicHelpArticle[] = [
  {
    id: "first-project-guide",
    categoryId: "getting-started",
    title: "Your first project in 4 simple steps",
    summary: "How to turn a plain-English idea or site outline into a 3D concept, cost summary, and shareable report.",
    readTime: "3 min read",
    keywords: ["getting started", "start", "begin", "first project", "tutorial", "beginner", "new"],
    sections: [
      {
        heading: "1. Describe what you want in everyday language",
        body: "You do not need engineering terminology to begin. Describe the building, road, bridge, or utility idea in plain English—for example, floor count, rough plot size, or how you plan to use the space.",
      },
      {
        heading: "2. Place it on real terrain or draw an outline",
        body: "Search your location on the map to outline a building plot or trace a road, bridge, or pipeline route. If you do not have exact coordinates yet, you can start with default dimensions and place the site later.",
      },
      {
        heading: "3. Inspect the 3D model and adjust live",
        bullets: [
          "Switch between layers such as foundations, internal reinforcement, primary structure, outer envelope, and slabs.",
          "Use Section cutaway and X-Ray tools to look inside without altering your saved model.",
          "Tweak spans, grades, heights, and key parameters and watch 3D geometry and preliminary quantities update together.",
        ],
      },
      {
        heading: "4. Review quantities and export a package",
        body: "Once the layout feels right, review the synchronized Bill of Quantities (BOQ), check which inputs are still assumed, and export PDF reports, CSV schedules, GLB 3D models, GeoJSON alignments, or STEP and IFC4 files.",
      },
    ],
    note: {
      title: "Remember before construction",
      text: "Early concepts and software checks help you plan, budget, and compare options quickly. Always have a licensed civil or structural engineer review and sign off final drawings before building.",
    },
  },
  {
    id: "who-it-is-for",
    categoryId: "getting-started",
    title: "Who StruvoCivil is built for",
    summary: "How project owners, EPC bid teams, consultants, and quantity surveyors use the platform.",
    readTime: "2 min read",
    keywords: ["who", "owner", "engineer", "epc", "contractor", "surveyor", "consultant", "team", "getting started"],
    sections: [
      {
        heading: "Designed to be clear for non-engineers and useful for professionals",
        bullets: [
          "Project owners and developers evaluating plot feasibility, layout options, and early budgets in plain English.",
          "EPC bid and tender teams comparing alignments, structures, and preliminary quantities quickly.",
          "Civil and structural consultants reviewing layered 3D models, revisions, and coordinated STEP or IFC4 exports.",
          "Quantity surveyors checking concrete, steel, rebar, and earthwork cut/fill schedules against live geometry.",
        ],
      },
      {
        heading: "Do I need an engineering degree to try it?",
        body: "No. StruvoCivil Assistant asks short, plain-English questions with sensible starting defaults whenever an important detail is missing, while keeping full engineering documentation ready for your licensed reviewer.",
      },
    ],
  },
  {
    id: "all-four-disciplines",
    categoryId: "what-you-can-build",
    title: "Buildings, frames, systems & infrastructure",
    summary: "An overview of the four connected workspaces inside StruvoCivil.",
    readTime: "3 min read",
    keywords: ["build", "architecture", "structural", "mepf", "civil", "infra", "building", "house", "office", "warehouse", "bridge", "road", "pipeline", "dam"],
    sections: [
      {
        heading: "One connected workspace across four disciplines",
        bullets: [
          "Architecture & Buildings — Houses, offices, warehouses, podiums, rooms, slabs, and outer envelopes.",
          "Structural — Moment frames, shear-wall cores, columns, beams, foundations, rebar cages, and connections.",
          "MEPF (Air, Water & Power) — Ducts, pipes, drains, and routing corridors coordinated with structure.",
          "Civil & Infrastructure — Roads, cable-stayed and box-girder bridges, arch-viaducts, transmission pipelines, and arch-gravity dams.",
        ],
      },
      {
        heading: "Plan → Design → Analyze → Review → Deliver",
        body: "Changes stay connected across disciplines so updating a structural frame or site alignment carries through to quantities, inspections, and exports.",
      },
    ],
  },
  {
    id: "infrastructure-systems",
    categoryId: "what-you-can-build",
    title: "Previewed 3D infrastructure systems",
    summary: "Details on the five hero systems shown on the StruvoCivil homepage.",
    readTime: "2 min read",
    keywords: ["bridge", "road", "pipeline", "dam", "building", "homepage", "box girder", "truss", "podium"],
    sections: [
      {
        heading: "What you can explore directly on the landing page",
        bullets: [
          "Bridge — Twin-cell PT box-girder, A/H concrete pylons, and 6-pile cofferdams.",
          "Road — Twin parabolic RC box-arch ribs, precast I-girders, and MSE retaining walls.",
          "Pipeline — Twin DN-1800 steel mains, 3D Warren truss, and A-frame portals.",
          "Dam — Double-curvature arch-gravity monoliths, inspection galleries, and steel penstock.",
          "Building — Coupled RC shear-wall core, moment girders, PT slabs, and caissons.",
        ],
      },
    ],
  },
  {
    id: "uploading-sketches-and-files",
    categoryId: "files-and-maps",
    title: "Uploading sketches, photos, PDFs & CAD/BIM files",
    summary: "Which files you can bring into StruvoCivil and how unclear details are handled.",
    readTime: "3 min read",
    keywords: ["upload", "sketch", "photo", "image", "pdf", "png", "jpg", "webp", "dxf", "dwg", "ifc", "step", "stp", "glb", "gltf", "obj", "stl", "geojson"],
    sections: [
      {
        heading: "Supported input formats",
        bullets: [
          "Hand sketches, photos & scanned PDFs (.png, .jpg, .webp, .pdf) — Checked for orientation and clarity; uncertain dimensions are flagged for confirmation.",
          "2D CAD drawings (.dxf, vector .pdf, and converted .dwg) — Reads real CAD units, layers, grids, spans, and dimensions.",
          "Semantic 3D BIM & CAD (.ifc, .step, .stp) — Extracts storeys, structural and MEPF elements, materials, and placement.",
          "Raw 3D meshes (.glb, .gltf, .obj, .stl) — Imported as visual geometry reference only; material grades and safety compliance are never guessed from raw triangles.",
          "Map & survey files (.geojson, .csv) — Plot boundaries, alignments, and site reference coordinates.",
        ],
      },
      {
        heading: "Tips for clear sketch uploads",
        bullets: [
          "Take photos straight-on in good lighting with minimal shadows.",
          "Write overall lengths and heights clearly (for example, 12 m × 18 m or 40 ft × 60 ft).",
          "If a number is missing or blurry, StruvoCivil asks a few quick multiple-choice questions instead of guessing silently.",
        ],
      },
    ],
  },
  {
    id: "terrain-and-survey-data",
    categoryId: "files-and-maps",
    title: "Real-world terrain & survey data",
    summary: "How elevation sources, custom coordinate systems, and flat-globe fallback work.",
    readTime: "2 min read",
    keywords: ["terrain", "map", "elevation", "survey", "crs", "datum", "flat", "globe", "geojson", "site"],
    sections: [
      {
        heading: "Start with built-in elevation or bring your own survey",
        body: "Use configured elevation sources for early feasibility work, or import your own survey data along with its coordinate reference system (CRS) and vertical datum.",
      },
      {
        heading: "Why does a 3D map sometimes appear flat?",
        body: "Real 3D elevation tiles require online terrain access. When terrain data is unavailable in your environment, the map falls back safely to a flat globe so you can keep planning.",
      },
    ],
  },
  {
    id: "layers-section-and-xray",
    categoryId: "workspace-and-inspection",
    title: "Using 5-layer models, Section cutaway & X-Ray",
    summary: "Inspect subsurface foundations, internal rebar, and outer envelopes without changing your saved model.",
    readTime: "2 min read",
    keywords: ["layer", "section", "cutaway", "xray", "x-ray", "inspect", "rebar", "foundation", "envelope", "non-destructive"],
    sections: [
      {
        heading: "Five structured tiers in every model",
        bullets: [
          "Subsurface & Foundations — Cofferdams, pile caps, helical cages, starter dowels, and cut/fill.",
          "Internal Rebar & PT Ducts — Hollow diaphragms, 3D rebar cages, galleries, and draped PT tendons.",
          "Primary Structural Core — Pylons, arch ribs, pot bearings, moment girders, and monoliths.",
          "Outer Envelope — Stay cables, trusses, gates, louvers, and canopies.",
          "Decks & Slabs — Box-girders, I-girders, PT slabs, and wearing courses.",
        ],
      },
      {
        heading: "Completely non-destructive inspection",
        body: "Section cutaway planes, X-Ray concrete transparency, exploded views, and layer toggles only change what you see on screen. Your saved geometry and BOQ quantities stay untouched.",
      },
    ],
  },
  {
    id: "revisions-and-editing",
    categoryId: "workspace-and-inspection",
    title: "Editing parameters & tracking revisions",
    summary: "How corridors, spans, dimensions, and terrain sources stay recorded across versions.",
    readTime: "2 min read",
    keywords: ["revision", "history", "edit", "parameter", "alignment", "grade", "span", "save", "undo"],
    sections: [
      {
        heading: "Live adjustments after generation",
        body: "Generated models are starting points, not locked pictures. Corridors, grades, spans, and structural parameters can be edited directly inside the workspace with live 3D and quantity updates.",
      },
      {
        heading: "Clear revision records",
        body: "Saved model revisions keep track of geometry and parameter changes alongside the terrain and survey source attached to the project, so teams can compare options and trace what changed.",
      },
    ],
  },
  {
    id: "boq-units-and-currencies",
    categoryId: "costs-units-exports",
    title: "Preliminary BOQ, units & currencies",
    summary: "How concrete, steel, rebar, and earthwork quantities stay linked to your 3D model.",
    readTime: "3 min read",
    keywords: ["boq", "cost", "price", "estimate", "budget", "unit", "metric", "imperial", "feet", "meters", "currency", "inr", "usd", "eur", "gbp", "rate"],
    sections: [
      {
        heading: "Synchronized preliminary quantities",
        body: "Concrete, steel, rebar, and earthwork cut/fill quantities stay linked to your 3D model. As geometry changes, the Estimate view updates automatically.",
      },
      {
        heading: "Adjustable unit rates, buffers & currencies",
        bullets: [
          "Adjust material unit rates live inside the Estimate view or keep private custom rate overrides inside your account.",
          "Switch between metric (meters) and imperial (feet) display units and preferred currencies.",
          "When displaying a saved BOQ in a different currency, StruvoCivil shows converted values clearly without silently altering your saved rows.",
        ],
      },
    ],
    note: {
      title: "Planning estimate notice",
      text: "Preliminary BOQs are built for early budgeting and option comparisons. Always confirm final market quotes and local contractor rates before procurement.",
    },
  },
  {
    id: "export-formats-explained",
    categoryId: "costs-units-exports",
    title: "Export formats for CAD, BIM & reporting",
    summary: "What each export format is best for and who typically opens it.",
    readTime: "2 min read",
    keywords: ["export", "download", "glb", "pdf", "csv", "geojson", "step", "ifc", "ifc4", "cad", "bim", "excel", "report"],
    sections: [
      {
        heading: "Choose the file that fits your next step",
        bullets: [
          "PDF Report — Clean engineering summary and assumptions ready to share with stakeholders or reviewers.",
          "CSV BOQ — Quantity schedule ready for Excel, Google Sheets, or cost estimators.",
          "GLB (3D Model) — Lightweight 3D model for web previews, presentations, or Blender.",
          "GeoJSON — Site boundaries and alignments ready for GIS mapping tools.",
          "STEP & IFC4 — Coordination models for downstream CAD and BIM engineering software.",
        ],
      },
    ],
  },
  {
    id: "readiness-statuses",
    categoryId: "safety-and-accounts",
    title: "What readiness statuses mean (Early Idea to Approved)",
    summary: "How StruvoCivil clearly labels what is assumed, software-checked, or signed off by an engineer.",
    readTime: "3 min read",
    keywords: ["status", "conceptual", "preliminary", "detailed", "verified", "approved", "assumed", "confirmed", "safe", "safety", "engineer", "ready to build"],
    sections: [
      {
        heading: "Five clear stages — nothing hidden",
        bullets: [
          "Early Idea (CONCEPTUAL) — Rough 3D massing, sketch, or visual reference. Good for exploring fit and ideas; not for buying materials or building.",
          "First Estimate (PRELIMINARY) — Initial sizes and budget using at least one assumed input (like typical soil strength). Good for early budgeting and comparing options.",
          "Detailed Model (DETAILED) — Member sizes, wall thicknesses, connections, foundations, and layouts populated for coordination and review.",
          "Checked by Software (COMPUTATIONALLY_VERIFIED) — Deterministic math, independent verification, and quality checks passed. Ready to hand to a licensed engineer for review.",
          "Engineer Approved (PROFESSIONALLY_APPROVED) — Formal sign-off recorded by a real licensed engineer. Software and AI never set this status automatically.",
        ],
      },
      {
        heading: "Confirmed vs Assumed inputs",
        body: "Inputs you did not verify on site—such as soil bearing capacity, groundwater depth, buried utilities, or local bylaws—are always flagged as Assumed so nothing is overlooked.",
      },
    ],
  },
  {
    id: "privacy-and-signing-in",
    categoryId: "safety-and-accounts",
    title: "Privacy, data handling & accessing the workspace",
    summary: "What you can browse without an account, how data is used, and when sign-in is needed.",
    readTime: "2 min read",
    keywords: ["privacy", "data", "account", "login", "sign in", "password", "workspace", "windows", "download", "no login"],
    sections: [
      {
        heading: "No login needed to browse help",
        body: "This public Help Center, the About page, and the Privacy page are open to every website visitor. You only need to sign in when saving projects, opening your personal workspace, or running cloud features.",
      },
      {
        heading: "How StruvoCivil handles project and map data",
        body: "StruvoCivil processes the project details, site context, and planning inputs needed to run the features you use. Third-party map and AI services may receive requests required to render maps or generate concepts.",
      },
      {
        heading: "Looking for in-app keyboard shortcuts or rate settings?",
        body: "Once signed in to StruvoCivil, open the workspace Help guide from the dashboard sidebar for detailed slash commands, camera controls, unit preferences, and custom rate library steps.",
      },
    ],
  },
];

export const PUBLIC_HELP_FAQS: PublicHelpFaq[] = [
  {
    id: "faq-no-login",
    question: "Do I need an account to read this Help Center?",
    answer:
      "No. Everything on this page is open to website visitors without signing in. You only need an account when launching the workspace to create and save projects.",
    keywords: ["account", "login", "sign in", "free", "public"],
  },
  {
    id: "faq-non-engineer",
    question: "Do I need to be a civil or structural engineer to use StruvoCivil?",
    answer:
      "No. You can describe what you want in plain English or upload a sketch, and StruvoCivil suggests starting defaults and asks short questions whenever something is unclear. A licensed engineer must still review and approve final drawings before construction.",
    keywords: ["engineer", "beginner", "plain english", "jargon", "getting started"],
  },
  {
    id: "faq-build-without-engineer",
    question: "Can I construct directly from StruvoCivil outputs without an engineer?",
    answer:
      "No. Conceptual and software-checked outputs cannot inspect real soil on your plot, groundwater, nearby foundations, or local bylaws. Always share the verified package with a licensed PE/SE before building.",
    keywords: ["safety", "build", "construct", "stamp", "approve", "status"],
  },
  {
    id: "faq-terrain-and-surveys",
    question: "What terrain and survey data can I use?",
    answer:
      "Start with configured elevation sources for early feasibility work, or import your own survey data along with its coordinate reference system (CRS) and vertical datum.",
    keywords: ["terrain", "map", "elevation", "survey", "crs", "datum"],
  },
  {
    id: "faq-non-destructive",
    question: "Does Section cutaway or X-Ray change my saved 3D model?",
    answer:
      "No. Section cutaway planes, X-Ray concrete transparency, and the 5-tier layer toggles are non-destructive inspection tools that leave your saved geometry and BOQ quantities unchanged.",
    keywords: ["section", "xray", "x-ray", "layer", "boq", "modify"],
  },
  {
    id: "faq-exports",
    question: "Which export formats are supported?",
    answer:
      "Export 3D models as GLB, engineering summaries as PDF reports, quantity schedules as CSV BOQ files, site alignments as GeoJSON, and coordination models as STEP and IFC4.",
    keywords: ["export", "download", "glb", "pdf", "csv", "geojson", "step", "ifc"],
  },
  {
    id: "faq-boq-updates",
    question: "How are preliminary BOQ quantities calculated?",
    answer:
      "Concrete, steel, rebar, and earthwork cut/fill quantities stay synchronized with your 3D geometry. Unit rates can be adjusted live in the Estimate view.",
    keywords: ["boq", "cost", "quantity", "rate", "estimate", "units"],
  },
  {
    id: "faq-privacy-requests",
    question: "Who do I contact for account or project-data requests?",
    answer:
      "For account or project-data requests, contact your StruvoCivil administrator or the support contact provided with your deployment. See the Privacy page for full data-use details.",
    keywords: ["privacy", "contact", "support", "data", "delete", "administrator"],
  },
];

export function getPublicHelpCategory(id: PublicHelpCategoryId): PublicHelpCategory | undefined {
  return PUBLIC_HELP_CATEGORIES.find((c) => c.id === id);
}

export function getArticlesByCategory(id: PublicHelpCategoryId): PublicHelpArticle[] {
  return PUBLIC_HELP_ARTICLES.filter((a) => a.categoryId === id);
}

export function getPublicHelpArticle(id: string): PublicHelpArticle | undefined {
  return PUBLIC_HELP_ARTICLES.find((a) => a.id === id);
}

export function searchPublicHelp(rawQuery: string): {
  articles: PublicHelpArticle[];
  faqs: PublicHelpFaq[];
} {
  const tokens = rawQuery
    .trim()
    .toLowerCase()
    .split(/\s+/)
    .filter(Boolean);
  if (tokens.length === 0) {
    return { articles: [], faqs: [] };
  }

  const articles = PUBLIC_HELP_ARTICLES.filter((article) => {
    const category = getPublicHelpCategory(article.categoryId);
    const haystack = [
      article.title,
      article.summary,
      category?.title ?? "",
      ...article.keywords,
      ...article.sections.flatMap((s) => [s.heading, s.body ?? "", ...(s.bullets ?? [])]),
      article.note?.text ?? "",
    ]
      .join(" ")
      .toLowerCase();
    return tokens.every((token) => haystack.includes(token));
  });

  const faqs = PUBLIC_HELP_FAQS.filter((faq) => {
    const haystack = [faq.question, faq.answer, ...faq.keywords].join(" ").toLowerCase();
    return tokens.every((token) => haystack.includes(token));
  });

  return { articles, faqs };
}
