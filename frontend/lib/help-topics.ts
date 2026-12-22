export type HelpTopicSlug =
  | "quick-start"
  | "what-you-can-build"
  | "examples"
  | "uploading-files"
  | "units-money-prices"
  | "statuses"
  | "downloads"
  | "controls"
  | "faq"
  | "engineers";

export type HelpTopicMeta = {
  slug: HelpTopicSlug;
  href: string;
  label: string;
  summary: string;
  keywords: string[];
};

export const HELP_TOPICS: HelpTopicMeta[] = [
  {
    slug: "quick-start",
    href: "/help",
    label: "Quick start",
    summary: "Step-by-step guide to go from blank project to your first 3D model, cost estimate, and report.",
    keywords: ["start", "begin", "first project", "map", "address", "create", "tutorial", "guide", "new", "save", "share"],
  },
  {
    slug: "what-you-can-build",
    href: "/help/what-you-can-build",
    label: "What you can build",
    summary: "Detailed tour of all 4 workspaces—Buildings, Strength & Frame, Air/Water/Power, and Roads & Land.",
    keywords: ["architecture", "structural", "mepf", "civil", "house", "office", "warehouse", "bridge", "road", "pipe", "duct", "drain", "room", "studio", "workspace"],
  },
  {
    slug: "examples",
    href: "/help/examples",
    label: "Example ideas to try",
    summary: "Ready-to-copy plain-English prompts for homes, offices, warehouses, roads, fixes, and cost summaries.",
    keywords: ["prompt", "copy", "example", "idea", "what to type", "chat", "assistant", "ask", "warehouse", "home", "office", "road", "bridge", "fix", "clash"],
  },
  {
    slug: "uploading-files",
    href: "/help/uploading-files",
    label: "Uploading files",
    summary: "How to upload photos, paper sketches, PDFs, CAD drawings, 3D files, and map borders—with photo tips.",
    keywords: ["upload", "photo", "sketch", "paper", "pdf", "png", "jpg", "webp", "dxf", "dwg", "ifc", "step", "stp", "glb", "gltf", "obj", "stl", "geojson", "csv", "txt", "import", "blurry", "scale"],
  },
  {
    slug: "units-money-prices",
    href: "/help/units-money-prices",
    label: "Units, money & prices",
    summary: "Switch meters vs feet, change currency, set budget buffers, edit material rates privately, and update BOQs.",
    keywords: ["units", "metric", "imperial", "feet", "meters", "currency", "inr", "usd", "eur", "gbp", "rupee", "dollar", "euro", "pound", "fx", "convert", "rate", "price", "library", "custom", "contingency", "buffer", "boq", "cost", "budget", "estimate"],
  },
  {
    slug: "statuses",
    href: "/help/statuses",
    label: "What statuses mean",
    summary: "Plain-English guide to every readiness label, Confirmed vs Assumed inputs, and when an engineer must review.",
    keywords: ["status", "conceptual", "preliminary", "detailed", "verified", "approved", "assumed", "confirmed", "early idea", "first estimate", "sign off", "engineer", "safe", "safety", "ready", "lock"],
  },
  {
    slug: "downloads",
    href: "/help/downloads",
    label: "Downloads explained",
    summary: "What each file format does, who to send it to, and which software opens PDF, CSV, GLB, IFC, STEP, DXF, GeoJSON, and SVG.",
    keywords: ["download", "export", "pdf", "csv", "excel", "sheets", "glb", "blender", "ifc", "revit", "step", "dxf", "autocad", "geojson", "gis", "svg", "profile", "json", "report", "share", "print"],
  },
  {
    slug: "controls",
    href: "/help/controls",
    label: "Mouse & keys",
    summary: "Master the 3D camera, Site Map vs Model View, Section Cuts, X-Ray, and every keyboard shortcut.",
    keywords: ["mouse", "keyboard", "shortcut", "orbit", "pan", "zoom", "drag", "scroll", "section", "cut", "xray", "x-ray", "grid", "terrain", "viewcube", "ctrl", "cmd", "esc", "enter", "slash"],
  },
  {
    slug: "faq",
    href: "/help/faq",
    label: "Common questions",
    summary: "Straightforward answers to everyday questions about safety, accuracy, prices, sketches, maps, and privacy.",
    keywords: ["faq", "question", "help", "troubleshoot", "error", "problem", "flat", "map", "missing", "privacy", "sync", "delete", "save", "offline", "slow", "engineer"],
  },
  {
    slug: "engineers",
    href: "/help/engineers",
    label: "For engineers",
    summary: "Complete technical reference: all 20 chat commands, regional design codes, grade equivalents, SI units, and QA gates.",
    keywords: ["engineer", "command", "slash", "is 456", "aci 318", "eurocode", "m20", "m25", "m30", "m35", "fe415", "fe500", "fe550", "fea", "dcr", "bbs", "rebar", "bim", "qa", "gate", "dstv", "si", "code", "cpwd", "rsmeans"],
  },
];

export function getHelpTopic(slug: string): HelpTopicMeta | undefined {
  return HELP_TOPICS.find((t) => t.slug === slug);
}

export function getAdjacentTopics(slug: HelpTopicSlug): {
  prev: HelpTopicMeta | null;
  next: HelpTopicMeta | null;
} {
  const idx = HELP_TOPICS.findIndex((t) => t.slug === slug);
  if (idx < 0) return { prev: null, next: null };
  return {
    prev: idx > 0 ? HELP_TOPICS[idx - 1] : null,
    next: idx < HELP_TOPICS.length - 1 ? HELP_TOPICS[idx + 1] : null,
  };
}
