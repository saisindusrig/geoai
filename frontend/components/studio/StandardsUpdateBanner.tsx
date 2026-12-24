"use client";

import { useState } from "react";
import {
  AlertTriangle,
  BookOpenCheck,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  CloudOff,
  Lock,
  ShieldAlert,
  X,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import type { StandardsImpactItemContract } from "@/lib/generated/stage1";
import { cn } from "@/lib/utils";

export interface StandardsUpdateBannerProps {
  impacts: StandardsImpactItemContract[];
  dismissed?: boolean;
  defaultExpanded?: boolean;
  onDismiss?: () => void;
  onStageUpdate?: (impact: StandardsImpactItemContract) => void;
  onReviewImpact?: (impact: StandardsImpactItemContract) => void;
  className?: string;
}

const ADOPTION_LABELS: Record<
  NonNullable<StandardsImpactItemContract["localAdoptionStatus"]>,
  string
> = {
  ADOPTED: "Adopted locally",
  NOT_ADOPTED: "Not locally adopted",
  PENDING: "Adoption pending",
  TRANSITION: "Transition period",
  INAPPLICABLE: "Inapplicable",
  UNKNOWN: "Adoption unknown",
};

const IMPACT_LABELS: Record<
  StandardsImpactItemContract["impactStatus"],
  string
> = {
  UNCHANGED: "Up to date",
  NOT_ADOPTED_OR_INAPPLICABLE: "Advisory only",
  APPLICABLE_SUPPORTED: "Supported update",
  APPLICABLE_UNSUPPORTED: "Unsupported amendment",
  SOURCE_UNAVAILABLE: "Source unavailable",
  ACCESS_EXPIRED: "Access expired",
  SOLVER_SUPERSEDED: "Solver superseded",
  OUT_OF_SCOPE: "Out of scope",
};

export default function StandardsUpdateBanner({
  impacts,
  dismissed = false,
  defaultExpanded,
  onDismiss,
  onStageUpdate,
  onReviewImpact,
  className,
}: StandardsUpdateBannerProps) {
  const [expandedOverride, setExpandedOverride] = useState<boolean | null>(null);

  if (dismissed || impacts.length === 0) {
    return null;
  }

  const expanded = expandedOverride ?? defaultExpanded ?? impacts.length <= 2;

  const hasUrgent = impacts.some(
    (item) =>
      item.impactStatus === "APPLICABLE_UNSUPPORTED" ||
      item.impactStatus === "ACCESS_EXPIRED" ||
      item.impactStatus === "SOLVER_SUPERSEDED" ||
      item.accessRights === "EXPIRED" ||
      item.accessRights === "REVOKED",
  );

  return (
    <section
      role="region"
      aria-label="Standards and code updates"
      data-expanded={expanded ? "true" : "false"}
      className={cn(
        "shrink-0 rounded-xl border bg-card px-3 py-2 text-card-foreground shadow-sm",
        hasUrgent ? "border-warning" : "border-border",
        className,
      )}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2">
          <div
            className={cn(
              "flex h-6 w-6 shrink-0 items-center justify-center rounded-md",
              hasUrgent
                ? "bg-warning-muted text-warning-text"
                : "bg-info-muted text-info-text",
            )}
          >
            {hasUrgent ? (
              <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
            ) : (
              <BookOpenCheck className="h-3.5 w-3.5" aria-hidden="true" />
            )}
          </div>
          <h2 className="text-xs font-semibold text-foreground">
            Standards &amp; Code Reference Status ({impacts.length})
          </h2>
          <span
            role="note"
            className="inline-flex items-center gap-1 rounded-md border border-warning bg-warning-muted px-2 py-0.5 text-[11px] font-medium text-warning-text"
          >
            <ShieldAlert className="h-3 w-3 shrink-0" aria-hidden="true" />
            Existing PE/SE sign-off does not transfer
          </span>
          {!expanded && (
            <span className="hidden truncate text-[11px] text-muted-foreground xl:inline">
              Staged updates require fresh verification and PE/SE review.
            </span>
          )}
        </div>
        <div className="flex shrink-0 items-center gap-1">
          <Button
            type="button"
            variant="outline"
            size="sm"
            aria-expanded={expanded}
            data-testid="standards-banner-toggle"
            className="h-6 gap-1 px-2 text-[11px]"
            onClick={() => setExpandedOverride(!expanded)}
          >
            <span>{expanded ? "Hide details" : `Show details (${impacts.length})`}</span>
            {expanded ? (
              <ChevronUp className="h-3 w-3" aria-hidden="true" />
            ) : (
              <ChevronDown className="h-3 w-3" aria-hidden="true" />
            )}
          </Button>
          {onDismiss && (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              aria-label="Dismiss standards update banner"
              className="h-6 w-6 shrink-0 p-0 text-muted-foreground hover:text-foreground"
              onClick={onDismiss}
            >
              <X className="h-3.5 w-3.5" aria-hidden="true" />
            </Button>
          )}
        </div>
      </div>

      {expanded && (
        <ul className="mt-2 max-h-52 space-y-2 overflow-y-auto pr-1">
        {impacts.map((item) => {
          const isOffline = Boolean(item.offlineFallback);
          const isExpired =
            item.impactStatus === "ACCESS_EXPIRED" ||
            item.accessRights === "EXPIRED" ||
            item.accessRights === "REVOKED";
          const isUnsupported =
            item.impactStatus === "APPLICABLE_UNSUPPORTED";
          const isUnavailable =
            item.impactStatus === "SOURCE_UNAVAILABLE" ||
            item.accessRights === "UNAVAILABLE";
          const canStage =
            item.impactStatus === "APPLICABLE_SUPPORTED" ||
            item.impactStatus === "SOLVER_SUPERSEDED";
          const adoptionStatus = item.localAdoptionStatus ?? "ADOPTED";
          const affectedIds = item.affectedElementIds ?? [];

          return (
            <li
              key={`${item.sourceKey}-${item.jurisdiction}`}
              className="rounded-lg border border-border bg-background-secondary p-2.5"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="text-xs font-semibold text-foreground">
                    {item.standardName}
                  </span>
                  <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] font-medium text-foreground-secondary">
                    {item.jurisdiction}
                  </span>
                  <span className="rounded bg-secondary px-1.5 py-0.5 text-[10px] text-foreground-secondary">
                    {ADOPTION_LABELS[adoptionStatus]}
                  </span>
                  <span
                    className={cn(
                      "inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-medium",
                      isUnsupported || isExpired
                        ? "bg-destructive-muted text-destructive-text"
                        : item.impactStatus === "UNCHANGED"
                          ? "bg-success-muted text-success-text"
                          : "bg-info-muted text-info-text",
                    )}
                  >
                    {item.impactStatus === "UNCHANGED" && (
                      <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
                    )}
                    {IMPACT_LABELS[item.impactStatus]}
                  </span>
                  {isOffline && (
                    <span className="inline-flex items-center gap-1 rounded bg-warning-muted px-1.5 py-0.5 text-[10px] font-medium text-warning-text">
                      <CloudOff className="h-3 w-3" aria-hidden="true" />
                      Offline Cache
                    </span>
                  )}
                  {isExpired && (
                    <span className="inline-flex items-center gap-1 rounded bg-destructive-muted px-1.5 py-0.5 text-[10px] font-medium text-destructive-text">
                      <Lock className="h-3 w-3" aria-hidden="true" />
                      Access Expired
                    </span>
                  )}
                  {isUnsupported && (
                    <span className="inline-flex items-center gap-1 rounded bg-destructive-muted px-1.5 py-0.5 text-[10px] font-medium text-destructive-text">
                      Unsupported
                    </span>
                  )}
                  {isUnavailable && !isExpired && (
                    <span className="inline-flex items-center gap-1 rounded bg-warning-muted px-1.5 py-0.5 text-[10px] font-medium text-warning-text">
                      Unavailable
                    </span>
                  )}
                </div>

                <div className="flex items-center gap-1.5">
                  {onReviewImpact && (
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      className="h-6 px-2 text-[11px]"
                      onClick={() => onReviewImpact(item)}
                    >
                      Inspect
                    </Button>
                  )}
                  {canStage && onStageUpdate && (
                    <Button
                      type="button"
                      variant="default"
                      size="sm"
                      className="h-6 px-2 text-[11px]"
                      onClick={() => onStageUpdate(item)}
                    >
                      Stage Update Draft
                    </Button>
                  )}
                </div>
              </div>

              <div className="mt-1.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-foreground-secondary">
                <span>
                  Pinned:{" "}
                  <strong className="font-mono text-foreground">
                    {item.pinnedEdition ?? "None"}
                  </strong>
                </span>
                <span>
                  Latest:{" "}
                  <strong className="font-mono text-foreground">
                    {item.latestEdition ?? "Unknown"}
                  </strong>
                  {item.amendment ? ` (${item.amendment})` : ""}
                </span>
                <span>
                  Affected elements:{" "}
                  <strong className="text-foreground">
                    {affectedIds.length}
                  </strong>
                  {affectedIds.length > 0
                    ? ` (${affectedIds.slice(0, 4).join(", ")}${affectedIds.length > 4 ? "…" : ""})`
                    : ""}
                </span>
              </div>

              {item.unresolvedQuestion && (
                <p className="mt-1.5 rounded border border-warning bg-warning-muted px-2 py-1 text-[11px] text-warning-text">
                  {item.unresolvedQuestion}
                </p>
              )}
            </li>
          );
        })}
        </ul>
      )}
    </section>
  );
}
