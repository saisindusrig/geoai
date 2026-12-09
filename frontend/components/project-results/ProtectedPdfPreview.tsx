"use client";
import { useEffect, useMemo, useState } from "react";
import { ExternalLink } from "lucide-react";
import { fetchBinary } from "@/lib/api";
import { verifyReportResponse, type ReportIdentity } from "@/lib/report-export";

export default function ProtectedPdfPreview({ path, identity }: { path: string; identity?: ReportIdentity }) {
  const [version, setVersion] = useState(0);
  const [resource, setResource] = useState<{ path: string; url: string } | null>(null);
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
        setResource({ path, url: objectUrl });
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
      <p role="status" className="flex h-[520px] items-center justify-center rounded-xl border border-border bg-muted/30 p-4 text-xs text-muted-foreground">
        Preparing PDF preview…
      </p>
    );
  }
  return (
    <div className="overflow-hidden rounded-xl border border-border bg-white shadow-sm">
      <div className="flex items-center justify-between border-b border-border bg-muted/40 px-3 py-2 text-xs">
        <span className="font-medium text-foreground">PDF Document Preview</span>
        <a
          href={resource.url}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex items-center gap-1 font-medium text-primary hover:underline"
        >
          Open in new tab
          <ExternalLink className="h-3.5 w-3.5" />
        </a>
      </div>
      <iframe title="PDF preview" src={resource.url} className="h-[520px] w-full border-0 bg-white" />
    </div>
  );
}
