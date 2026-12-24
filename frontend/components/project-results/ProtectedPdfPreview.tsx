"use client";
import { useEffect, useMemo, useState } from "react";
import { CheckCircle2, Download, ExternalLink, FileText } from "lucide-react";
import { fetchBinary } from "@/lib/api";
import { verifyReportResponse, type ReportIdentity } from "@/lib/report-export";

export default function ProtectedPdfPreview({ path, identity }: { path: string; identity?: ReportIdentity }) {
  const [version, setVersion] = useState(0);
  const [resource, setResource] = useState<{ path: string; url: string; sizeBytes: number } | null>(null);
  const [error, setError] = useState("");
  const identityKey = identity ? `${identity.projectId}:${identity.scenarioId}:${identity.revisionId}` : "";
  const stableIdentity = useMemo(() => identity, [identityKey]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const controller = new AbortController();
    let objectUrl: string | null = null;
    void (async () => {
      try {
        const response = await fetchBinary(path, controller.signal);
        if (stableIdentity) verifyReportResponse(response, stableIdentity);
        if (!response.headers.get("Content-Type")?.toLowerCase().includes("application/pdf")) {
          throw new Error("The server did not return a PDF preview.");
        }
        const blob = await response.blob();
        if (new TextDecoder().decode(await blob.slice(0, 5).arrayBuffer()) !== "%PDF-") {
          throw new Error("The PDF preview has an invalid file signature.");
        }
        if (controller.signal.aborted) return;
        objectUrl = URL.createObjectURL(blob);
        setResource({ path, url: objectUrl, sizeBytes: blob.size });
        setError("");
      } catch (reason) {
        if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : "PDF preview unavailable.");
      }
    })();
    return () => {
      controller.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [path, version, stableIdentity]);

  if (error) {
    return (
      <div role="alert" className="rounded-lg border border-destructive/30 bg-destructive/5 p-4 text-sm">
        {error}
        <button
          type="button"
          className="ml-3 min-h-9 underline"
          onClick={() => { setError(""); setResource(null); setVersion((v) => v + 1); }}
        >
          Retry PDF preview
        </button>
      </div>
    );
  }
  if (!resource || resource.path !== path) {
    return (
      <p role="status" className="flex h-28 items-center justify-center rounded-xl border border-border bg-muted/30 p-4 text-xs text-muted-foreground">
        Preparing PDF preview…
      </p>
    );
  }
  const sizeKb = Math.max(1, Math.round(resource.sizeBytes / 1024));
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border bg-muted/25 p-4">
      <div className="flex items-center gap-3 min-w-0">
        <div className="flex size-10 shrink-0 items-center justify-center rounded-lg border border-primary/20 bg-primary/10 text-primary">
          <FileText className="size-5" />
        </div>
        <div className="min-w-0">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-foreground">
            <span>PDF Document Ready</span>
            <CheckCircle2 className="size-3.5 text-success shrink-0" />
          </div>
          <p className="text-[11px] text-muted-foreground">
            Verified %PDF- stream · {sizeKb.toLocaleString()} KB · {identity ? `Revision #${identity.revisionId}` : "Latest saved planning state"}
          </p>
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <a
          href={resource.url}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-primary bg-primary px-3 text-xs font-medium text-primary-foreground transition-colors hover:bg-primary/90 dark:border-[#75D4C5]"
        >
          <ExternalLink className="size-3.5" />
          Open PDF in new tab
        </a>
        <a
          href={resource.url}
          download={identity ? `report-revision-${identity.revisionId}.pdf` : "project-report.pdf"}
          className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-border bg-card px-3 text-xs font-medium text-foreground transition-colors hover:bg-surface-hover"
        >
          <Download className="size-3.5" />
          Save file
        </a>
      </div>
    </div>
  );
}
