"use client";

import { useMemo, useState } from "react";
import { Sparkles, Terminal } from "lucide-react";
import { COMMAND_ALIASES } from "@/lib/arch-cad-kernel";

export interface Arch2DCommandBarProps {
  onExecuteCommand: (commandLine: string) => void;
  onQuickAiPrompt?: (prompt: string) => void;
  lastError?: string | null;
  lastStatus?: string | null;
  disabled?: boolean;
}

const KNOWN_COMMANDS = Object.keys(COMMAND_ALIASES);

const QUICK_AI_CHIPS = [
  { label: "Trace underlay", prompt: "Trace the calibrated underlay walls and openings cleanly." },
  { label: "Dim all", prompt: "Add aligned _ARCHTICK dimensions along exterior walls." },
  { label: "A3 PDF", prompt: "Prepare A3 landscape monochrome PDF sheet." },
];

export default function Arch2DCommandBar({
  onExecuteCommand,
  onQuickAiPrompt,
  lastError,
  lastStatus,
  disabled = false,
}: Arch2DCommandBarProps) {
  const [value, setValue] = useState("");
  const [history, setHistory] = useState<string[]>([]);
  const [histIdx, setHistIdx] = useState(-1);

  const autocompleteHint = useMemo(() => {
    const trimmed = value.trim().toUpperCase();
    if (!trimmed || trimmed.includes(" ")) return null;
    const match = KNOWN_COMMANDS.find((k) => k.startsWith(trimmed) && k !== trimmed);
    return match ?? null;
  }, [value]);

  const submit = () => {
    const trimmed = value.trim();
    if (!trimmed || disabled) return;
    setHistory((prev) => [trimmed, ...prev.slice(0, 29)]);
    setHistIdx(-1);
    onExecuteCommand(trimmed);
    setValue("");
  };

  return (
    <div
      data-testid="arch-2d-command-bar"
      className="flex flex-col gap-1 border-t border-slate-200 bg-slate-50 px-2.5 py-1.5 dark:border-[#383C44] dark:bg-[#18191C]"
    >
      {/* Quick AI chips + feedback */}
      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
        <div className="flex flex-wrap items-center gap-1">
          <span className="inline-flex items-center gap-1 font-medium text-teal-700 dark:text-white">
            <Sparkles className="size-3" />
            <span>Quick AI:</span>
          </span>
          {QUICK_AI_CHIPS.map((chip) => (
            <button
              key={chip.label}
              type="button"
              disabled={disabled}
              onClick={() => onQuickAiPrompt?.(chip.prompt)}
              className="rounded-md border border-slate-200 bg-white px-2 py-0.5 text-[10.5px] font-medium text-slate-700 transition-colors hover:border-teal-300 hover:bg-teal-50 hover:text-teal-800 dark:border-[#383C44] dark:bg-[#25272B] dark:text-[#D1D5DB] dark:hover:bg-white/10 dark:hover:text-white"
            >
              {chip.label}
            </button>
          ))}
        </div>

        {(lastError || lastStatus) && (
          <span
            role={lastError ? "alert" : "status"}
            className={lastError ? "text-[10.5px] font-medium text-rose-600 dark:text-[#F87171]" : "text-[10.5px] text-slate-600 dark:text-[#B8C0CC]"}
          >
            {lastError || lastStatus}
          </span>
        )}
      </div>

      {/* Command Prompt Input */}
      <div className="flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2 py-1 focus-within:border-teal-700 focus-within:ring-1 focus-within:ring-teal-700/15 dark:border-[#383C44] dark:bg-[#25272B] dark:focus-within:border-white dark:focus-within:ring-white/20">
        <Terminal className="size-3.5 shrink-0 text-teal-700 dark:text-white" />
        <span className="font-mono text-[11px] font-semibold text-slate-400 dark:text-[#94A3B8]">&gt;</span>
        <input
          type="text"
          aria-label="CAD Command Line"
          disabled={disabled}
          value={value}
          onChange={(e) => setValue(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              submit();
            } else if (e.key === "Tab" && autocompleteHint) {
              e.preventDefault();
              setValue(`${autocompleteHint} `);
            } else if (e.key === "ArrowUp" && history.length > 0) {
              e.preventDefault();
              const nextIdx = Math.min(history.length - 1, histIdx + 1);
              setHistIdx(nextIdx);
              setValue(history[nextIdx]);
            } else if (e.key === "ArrowDown" && histIdx >= 0) {
              e.preventDefault();
              const nextIdx = histIdx - 1;
              setHistIdx(nextIdx);
              setValue(nextIdx >= 0 ? history[nextIdx] : "");
            }
          }}
          placeholder="W 0,0 6.4,0 | L 0,0 @4<0 | PL 0,0 6,0 6,4 C | DIM 0,0 6,0 | U | REDO"
          className="w-full bg-transparent font-mono text-[11.5px] text-slate-900 placeholder:text-slate-400 focus:outline-none dark:text-[#F1F2F4]"
        />
        {autocompleteHint && (
          <span className="shrink-0 rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-500 dark:bg-[#1E2024] dark:text-[#B8C0CC]">
            Tab → {autocompleteHint}
          </span>
        )}
        <button
          type="button"
          disabled={disabled || !value.trim()}
          onClick={submit}
          className="shrink-0 rounded-md bg-teal-700 px-2.5 py-0.5 text-[11px] font-semibold text-white hover:bg-teal-800 disabled:opacity-40 dark:bg-white dark:text-[#18191C] dark:hover:bg-[#E5E7EB]"
        >
          Run
        </button>
      </div>
    </div>
  );
}
