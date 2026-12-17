"use client";

export type SlashCommandItem = {
  command: string;
  label: string;
  description: string;
  category?: "Design" | "Verify" | "BIM" | "View" | "Export";
  kind: "prompt" | "local";
  template?: string;
};

export const SLASH_COMMANDS: SlashCommandItem[] = [
  {
    command: "/plan",
    label: "Engineering Plan",
    description: "Draft a morphology & load-path plan before 3D synthesis",
    category: "Design",
    kind: "prompt",
    template: "Create an Engineering Plan Artifact using real Universal Components for: ",
  },
  {
    command: "/simulate",
    label: "Simulate 3D FEA",
    description: "Run multi-load-case 3D FEA verification & auto-sizing",
    category: "Verify",
    kind: "prompt",
    template: "Simulate the 3D UniversalStructureBlueprint and verify equilibrium, DCRs, and deflections.",
  },
  {
    command: "/rebar",
    label: "Audit Rebar & BBS",
    description: "Check cover, spacing, seismic hooks, and Bar Bending Schedule",
    category: "Verify",
    kind: "prompt",
    template: "Audit RCC reinforcement cover, clear bar spacing, seismic ties, and BBS readiness.",
  },
  {
    command: "/qa",
    label: "BIM QA Gate & Clashes",
    description: "Run Pre-Save Gates 1-6, MEPF node-port & clash audit, and self-fix blockers",
    category: "BIM",
    kind: "prompt",
    template: "Run the Pre-Save BIM QA Gate and coordination clash audit on this project and self-fix any blockers.",
  },
  {
    command: "/cde",
    label: "ISO 19650 CDE & IDS",
    description: "Evaluate ISO 19650 CDE state, suitability, and IFC4/IFC4X3 IDS 1.0 rules",
    category: "BIM",
    kind: "prompt",
    template: "Check the ISO 19650 CDE container suitability status and validate IFC against buildingSMART IDS 1.0.",
  },
  {
    command: "/site",
    label: "Site Analysis",
    description: "Analyze parcel setbacks, solar axis, slope, and drainage",
    category: "Design",
    kind: "prompt",
    template: "Analyze the site boundary, solar orientation, terrain slope, setbacks, and constraints.",
  },
  {
    command: "/tradeoffs",
    label: "Design Trade-Offs",
    description: "Compare 3 structural systems by cost, BOQ, carbon & fit",
    category: "Design",
    kind: "prompt",
    template: "Compare 3 structural and foundation design trade-off options on this site.",
  },
  {
    command: "/autonomous",
    label: "Toggle Autonomous Loop",
    description: "Switch Autonomous 6-phase planning, building, validation & self-fix mode",
    category: "Verify",
    kind: "local",
  },
  {
    command: "/heatmap",
    label: "Toggle DCR Heatmap",
    description: "Toggle display-only FEA member DCR heatmap in the 3D viewport",
    category: "View",
    kind: "local",
  },
  {
    command: "/export",
    label: "Export Dossier",
    description: "Download current thread plans & FEA checks as Markdown (.md)",
    category: "Export",
    kind: "local",
  },
  {
    command: "/new",
    label: "New Chat Thread",
    description: "Start a fresh engineering conversation thread",
    category: "View",
    kind: "local",
  },
];

export function filterSlashCommands(input: string): SlashCommandItem[] {
  if (!input.startsWith("/") || input.includes("\n")) return [];
  const token = input.trim().toLowerCase();
  if (!token || token === "/") return SLASH_COMMANDS;
  const firstWord = token.split(/\s+/)[0];
  if (token.includes(" ")) return [];
  return SLASH_COMMANDS.filter(
    (c) =>
      c.command.startsWith(firstWord) ||
      c.label.toLowerCase().includes(firstWord.slice(1)),
  );
}

export default function SlashCommandPalette({
  commands,
  activeIndex,
  onSelect,
}: {
  commands: SlashCommandItem[];
  activeIndex: number;
  onSelect: (cmd: SlashCommandItem) => void;
}) {
  if (!commands.length) return null;
  return (
    <div
      role="listbox"
      aria-label="Assistant slash commands"
      className="mb-1.5 max-h-56 overflow-y-auto rounded-xl border border-border bg-card p-1 shadow-md"
    >
      {commands.map((cmd, idx) => {
        const selected = idx === activeIndex;
        return (
          <button
            key={cmd.command}
            type="button"
            role="option"
            aria-selected={selected}
            onMouseDown={(e) => {
              e.preventDefault();
              onSelect(cmd);
            }}
            className={`flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs transition ${
              selected
                ? "bg-primary/10 text-primary"
                : "text-foreground hover:bg-muted"
            }`}
          >
            <div className="min-w-0">
              <div className="flex items-center gap-1.5">
                <span className="font-mono font-semibold text-primary">{cmd.command}</span>
                <span className="font-medium">{cmd.label}</span>
                {cmd.category && (
                  <span className="ml-auto rounded bg-muted px-1.5 py-0.5 text-[9px] font-semibold uppercase tracking-wide text-muted-foreground">
                    {cmd.category}
                  </span>
                )}
              </div>
              <p className="truncate text-[10.5px] text-muted-foreground">{cmd.description}</p>
            </div>
            <span className="shrink-0 rounded bg-muted px-1.5 py-0.5 text-[9.5px] font-medium uppercase text-muted-foreground">
              {cmd.kind === "local" ? "Instant" : "Prompt"}
            </span>
          </button>
        );
      })}
    </div>
  );
}
