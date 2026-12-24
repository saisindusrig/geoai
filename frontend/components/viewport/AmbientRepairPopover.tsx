"use client";

import { useState } from "react";
import {
  AlertTriangle,
  Check,
  Eye,
  PauseCircle,
  Sparkles,
  X,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import type { AmbientFindingContract } from "@/lib/generated/stage1";
import type { RepairPreview } from "@/lib/generated/cad2d-commands";
import { cn } from "@/lib/utils";

export interface AmbientRepairPopoverProps {
  findings: AmbientFindingContract[];
  previewsById?: Record<string, RepairPreview>;
  paused?: boolean;
  pauseReason?: string | null;
  busyFindingId?: string | null;
  onCompare?: (
    finding: AmbientFindingContract,
    preview: RepairPreview | null,
  ) => void;
  onApply?: (finding: AmbientFindingContract, preview: RepairPreview) => void;
  onDismiss?: (finding: AmbientFindingContract) => void;
  className?: string;
}

export default function AmbientRepairPopover({
  findings,
  previewsById = {},
  paused = false,
  pauseReason = null,
  busyFindingId = null,
  onCompare,
  onApply,
  onDismiss,
  className,
}: AmbientRepairPopoverProps) {
  const [expandedPreviewFindingId, setExpandedPreviewFindingId] = useState<
    string | null
  >(null);

  const activeFindings = findings.filter((f) => !f.dismissed);
  if (activeFindings.length === 0 && !paused) {
    return null;
  }

  return (
    <aside
      role="region"
      aria-label="Ambient CAD check suggestions"
      className={cn(
        "pointer-events-auto w-80 max-w-full rounded-xl border border-border bg-card p-3 text-card-foreground shadow-lg",
        className,
      )}
    >
      <div className="flex items-center justify-between gap-2 border-b border-border pb-2">
        <div className="flex items-center gap-1.5">
          <Sparkles className="h-3.5 w-3.5 text-info-text" aria-hidden="true" />
          <h2 className="text-xs font-semibold text-foreground">
            Ambient CAD Suggestions
          </h2>
        </div>
        <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] font-medium text-muted-foreground">
          {paused ? "Paused" : `${activeFindings.length} open`}
        </span>
      </div>

      {paused && (
        <div
          role="status"
          className="mt-2 flex items-start gap-2 rounded-lg border border-warning bg-warning-muted p-2 text-[11px] text-warning-text"
        >
          <PauseCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          <div>
            <p className="font-semibold">Proactive checks paused</p>
            <p className="mt-0.5">
              {pauseReason ??
                "Drawing exceeded background check budget; manual verification remains available."}
            </p>
          </div>
        </div>
      )}

      {activeFindings.length > 0 && (
        <ul className="mt-2.5 max-h-72 space-y-2 overflow-y-auto pr-0.5">
          {activeFindings.map((finding) => {
            const preview = finding.repairPreviewId
              ? previewsById[finding.repairPreviewId] ?? null
              : null;
            const isExpanded = expandedPreviewFindingId === finding.findingId;
            const isBusy = busyFindingId === finding.findingId;
            const affected = finding.affectedEntityIds ?? [];

            return (
              <li
                key={finding.findingId}
                className="rounded-lg border border-border bg-background-secondary p-2.5"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="space-y-0.5">
                    <div className="flex items-center gap-1.5">
                      <span
                        className={cn(
                          "inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-semibold",
                          finding.severity === "BLOCKER"
                            ? "bg-destructive-muted text-destructive-text"
                            : finding.severity === "WARNING"
                              ? "bg-warning-muted text-warning-text"
                              : "bg-info-muted text-info-text",
                        )}
                      >
                        <AlertTriangle className="h-2.5 w-2.5" aria-hidden="true" />
                        {finding.severity}
                      </span>
                      <span className="text-[11px] font-semibold text-foreground">
                        {finding.title}
                      </span>
                    </div>
                    <p className="text-[11px] text-foreground-secondary">
                      {finding.plainEnglishReason}
                    </p>
                    {affected.length > 0 && (
                      <p className="text-[10px] text-muted-foreground">
                        Entities: {affected.join(", ")}
                      </p>
                    )}
                  </div>
                </div>

                {preview && isExpanded && (
                  <div
                    role="region"
                    aria-label={`Repair preview for ${finding.title}`}
                    className="mt-2 space-y-1.5 rounded-md border border-border bg-card p-2 text-[11px]"
                  >
                    <p className="font-medium text-foreground">
                      {preview.reason}
                    </p>
                    {(preview.effects ?? []).length > 0 && (
                      <ul className="list-disc space-y-0.5 pl-4 text-foreground-secondary">
                        {(preview.effects ?? []).map((eff, idx) => (
                          <li key={idx}>{eff}</li>
                        ))}
                      </ul>
                    )}
                    <div className="grid grid-cols-2 gap-1.5 pt-1 text-[10px]">
                      <div className="rounded border border-border bg-background-secondary p-1.5">
                        <p className="font-semibold text-muted-foreground">
                          Before
                        </p>
                        <p className="mt-0.5 font-mono text-foreground-secondary">
                          {JSON.stringify(preview.before_ops?.[0] ?? {})}
                        </p>
                      </div>
                      <div className="rounded border border-border bg-success-muted p-1.5">
                        <p className="font-semibold text-success-text">
                          After
                        </p>
                        <p className="mt-0.5 font-mono text-foreground">
                          {JSON.stringify(preview.after_ops?.[0] ?? {})}
                        </p>
                      </div>
                    </div>
                  </div>
                )}

                <div className="mt-2 flex flex-wrap items-center justify-end gap-1.5">
                  {preview && (
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      disabled={isBusy}
                      aria-expanded={isExpanded}
                      className="h-6 px-2 text-[11px]"
                      onClick={() => {
                        setExpandedPreviewFindingId(
                          isExpanded ? null : finding.findingId,
                        );
                        onCompare?.(finding, preview);
                      }}
                    >
                      <Eye className="mr-1 h-3 w-3" aria-hidden="true" />
                      Compare
                    </Button>
                  )}
                  {preview && onApply && (
                    <Button
                      type="button"
                      variant="default"
                      size="sm"
                      disabled={isBusy}
                      className="h-6 px-2 text-[11px]"
                      onClick={() => onApply(finding, preview)}
                    >
                      <Check className="mr-1 h-3 w-3" aria-hidden="true" />
                      Apply
                    </Button>
                  )}
                  {onDismiss && (
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      disabled={isBusy}
                      className="h-6 px-2 text-[11px] text-muted-foreground hover:text-foreground"
                      onClick={() => onDismiss(finding)}
                    >
                      <X className="mr-1 h-3 w-3" aria-hidden="true" />
                      Dismiss
                    </Button>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </aside>
  );
}
