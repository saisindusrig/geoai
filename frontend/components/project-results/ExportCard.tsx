"use client";

import Link from "next/link";
import type { LucideIcon } from "lucide-react";
import { ArrowUpRight, Download } from "lucide-react";
import { GlassCard } from "@/components/ui/glass-card";
import { StatusPill } from "@/components/project-results/StatusPill";
import { DownloadButton } from "@/components/ui/download-button";
import { cn } from "@/lib/utils";

export default function ExportCard({
  title,
  description,
  preview,
  fileType,
  icon: Icon,
  href,
  hrefPage,
  actionLabel = "Open",
  available = true,
  unavailableReason,
  onPreview,
}: {
  title: string;
  description: string;
  preview?: string;
  fileType: string;
  icon: LucideIcon;
  href?: string;
  hrefPage?: string;
  actionLabel?: string;
  available?: boolean;
  unavailableReason?: string;
  onPreview?: () => void;
}) {
  const inner = (
    <GlassCard
      hover={available}
      className={cn(
        "flex h-full flex-col p-4 transition-all duration-200 group",
        !available && "cursor-not-allowed",
        available && "hover:border-primary/30",
      )}
    >
      <div className="flex flex-1 items-start gap-3">
        <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border border-primary/20 bg-primary/10">
          <Icon className="h-5 w-5 text-primary" strokeWidth={1.75} />
        </div>
        <div className="flex min-w-0 flex-1 flex-col h-full">
          <div className="flex items-start justify-between gap-2">
            <h3 className="text-sm font-semibold text-foreground">{title}</h3>
            <div className="flex shrink-0 items-center gap-1.5">
              <StatusPill label={fileType} variant="muted" />
              {available ? (
                <StatusPill label="Available" variant="success" />
              ) : (
                <StatusPill label="Unavailable" variant="muted" />
              )}
            </div>
          </div>
          <p className="mt-1 text-xs leading-relaxed text-muted-foreground">{description}</p>
          {preview && (
            <p className="mt-2 inline-block self-start rounded-md border border-border bg-background-secondary px-2 py-1 text-[10px] text-muted-foreground">
              {preview}
            </p>
          )}
          {!available && unavailableReason && (
            <p className="mt-2 text-[10px] text-muted-foreground">{unavailableReason}</p>
          )}
          {available && (href || hrefPage || onPreview) && (
            <div className="mt-auto flex items-center gap-3 pt-3">
              {href && <DownloadButton path={href} filename={`project-export.${fileType.toLowerCase()}`} variant="ghost" aria-label={`${title} (${fileType})`} className="inline-flex min-h-9 items-center gap-1.5 px-2 text-xs font-medium text-primary hover:underline focus-visible:outline-2 focus-visible:outline-primary">
                <Download className="h-3.5 w-3.5" />
                Download
              </DownloadButton>}
              {hrefPage && (
                <Link
                  href={hrefPage}
                  className="inline-flex min-h-9 items-center gap-1.5 px-2 text-xs font-medium text-primary hover:underline focus-visible:outline-2 focus-visible:outline-primary"
                >
                  {actionLabel}
                  <ArrowUpRight className="h-3.5 w-3.5" />
                </Link>
              )}
              {onPreview && (
                <button
                  type="button"
                  onClick={(e) => {
                    e.preventDefault();
                    e.stopPropagation();
                    onPreview();
                  }}
                  className="min-h-9 px-3 text-xs text-muted-foreground hover:text-foreground focus-visible:outline-2 focus-visible:outline-primary"
                >
                  Preview
                </button>
              )}
            </div>
          )}
        </div>
      </div>
    </GlassCard>
  );

  return inner;
}
