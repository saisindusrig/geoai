"use client";

export type SlashCommandItem = {
  command: string;
  label: string;
  description: string;
  kind: "prompt" | "local";
  template?: string;
};

export const SLASH_COMMANDS: SlashCommandItem[] = [
  {
    command: "/plan",
    label: "Engineering Plan",
    description: "Draft a morphology & load-path plan before 3D synthesis",
    kind: "prompt",
    template: "Create an Engineering Plan Artifact using real Universal Components for: ",
  },
  {
    command: "/simulate",
    label: "Simulate 3D FEA",
    description: "Run multi-load-case 3D FEA verification & auto-sizing",
    kind: "prompt",
    template: "Simulate the 3D UniversalStructureBlueprint and verify equilibrium, DCRs, and deflections.",
  },
  {
    command: "/rebar",
    label: "Audit Rebar & BBS",
    description: "Check cover, spacing, seismic hooks, and Bar Bending Schedule",
    kind: "prompt",
    template: "Audit RCC reinforcement cover, clear bar spacing, seismic ties, and BBS readiness.",
  },
  {
    command: "/site",
    label: "Site Analysis",
    description: "Analyze parcel setbacks, solar axis, slope, and drainage",
    kind: "prompt",
    template: "Analyze the site boundary, solar orientation, terrain slope, setbacks, and constraints.",
  },
  {
    command: "/tradeoffs",
    label: "Design Trade-Offs",
    description: "Compare 3 structural systems by cost, BOQ, carbon & fit",
    kind: "prompt",
    template: "Compare 3 structural and foundation design trade-off options on this site.",
  },
  {
    command: "/heatmap",
    label: "Toggle DCR Heatmap",
    description: "Toggle display-only FEA member DCR heatmap in the 3D viewport",
    kind: "local",
  },
  {
    command: "/export",
    label: "Export Dossier",
    description: "Download current thread plans & FEA checks as Markdown (.md)",
    kind: "local",
  },
  {
    command: "/new",
    label: "New Chat Thread",
    description: "Start a fresh engineering conversation thread",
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
