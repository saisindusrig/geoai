"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { api } from "@/lib/api";
import type { AssistantContext } from "@/lib/site-assistant";
import { projectAgentPath, projectAgentPreviewPath, waitForWorkspace, type WorkspaceCommand } from "@/lib/workspace-assistant";

type Evidence = {
  kind?: string; inspected?: number; items?: unknown[];
  components?: { id: string; name: string; category: string }[];
  total?: number;
  counts?: Record<string, number>;
  quantities?: { label: string; value: number; unit: string }[];
  estimateId?: number;
  passed?: boolean;
  note?: string;
  violationCount?: number;
  violations?: { rule: string; message: string; component_id?: string }[];
  methods?: Record<string, { status: string; current_results: { id: number; load_cases: string[] }[] }>;
  resultIdentity?: { id: number };
  savedEvidence?: unknown;
  loadCase?: string;
  actionId?: string;
};
type Run = {
  id: string;
  revisionId: number;
  prompt: string;
  previousId: string | null;
  status: "planning" | "running" | "completed" | "needs_input" | "stopped" | "interrupted" | "failed";
  message: string;
  plan: string[];
  results: { ok: boolean; error?: string; data?: Evidence }[];
};
type ProjectState = { consent: boolean; runs: Run[] };

const active = (run: Run) => run.status === "planning" || run.status === "running";
const retryable = (run: Run) => ["interrupted", "failed", "stopped"].includes(run.status);

function EvidenceView({ data, locate }: { data: Evidence; locate?: (id: string) => void }) {
  const component = (id: string, name: string) => locate
    ? <button className="assistant-link text-left" type="button" onClick={() => locate(id)}>{name}</button>
    : <span>{name}</span>;
  return <div className="space-y-1 break-words">
    {data.kind === "cad_inspection" && <details><summary>CAD and BIM measurements · {data.inspected} parts</summary>
      <pre className="max-h-56 overflow-auto whitespace-pre-wrap break-all text-xs">{JSON.stringify(data,null,2)}</pre>
    </details>}
    {data.counts && <p>{data.total} saved components. {Object.entries(data.counts).map(([name, count]) => `${name}: ${count}`).join(", ")}</p>}
    {!!data.components?.length && <details><summary>Components on this page</summary>
      <ul>{data.components.map(item => <li key={item.id}>{component(item.id, item.name || item.id)} · {item.category}</li>)}</ul>
    </details>}
    {data.passed !== undefined && <>
      <p>{data.passed ? "Layout screening passed." : `${data.violationCount} layout findings.`} {data.note}</p>
      <ul>{data.violations?.map((item, index) => <li key={`${item.rule}-${index}`}>{item.message} {item.component_id && component(item.component_id, "Inspect component")}</li>)}</ul>
    </>}
    {data.quantities && <><p>Saved estimate #{data.estimateId}</p>
      <dl>{data.quantities.map(item => <div className="flex justify-between gap-2" key={item.label}>
        <dt>{item.label}</dt><dd className="tabular-nums">{item.value.toLocaleString(undefined, { maximumSignificantDigits: 16 })} {item.unit}</dd>
      </div>)}</dl>
    </>}
    {data.methods && <ul>{Object.entries(data.methods).map(([method, result]) => <li key={method}>
      {method} · {result.current_results.length ? result.current_results.map(item => `#${item.id} (${item.load_cases.join(", ")})`).join(", ") : result.status}
    </li>)}</ul>}
    {data.savedEvidence != null && <details>
      <summary>Saved result #{data.resultIdentity?.id} · {data.loadCase}</summary>
      <pre className="max-h-56 overflow-auto text-xs">{JSON.stringify(data.savedEvidence, null, 2)}</pre>
    </details>}
  </div>;
}

export default function DesktopProjectAgent({ projectId, context, workspace, onPreviewOpened }: {
  projectId: number; context: AssistantContext; workspace: boolean; onPreviewOpened: () => void;
}) {
  const endpoint = projectAgentPath(projectId);
  const [state, setState] = useState<ProjectState>();
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const [input, setInput] = useState("");
  const [previous, setPrevious] = useState<Run>();
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const canRun = Boolean(workspace && context.revision_id && !context.dirty);
  const busy = Boolean(state?.runs.some(active));

  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function poll() {
      try {
        const project = await api.get<ProjectState>(endpoint, controller.signal);
        if (!controller.signal.aborted) setState(project);
      } catch (err) {
        if (!controller.signal.aborted) setError(err instanceof Error ? err.message : "Could not read project tasks.");
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(poll, 1200);
      }
    }
    void poll();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [endpoint]);

  async function change(action: () => Promise<void>) {
    setPending(true);
    setError("");
    try {
      await action();
      setState(await api.get<ProjectState>(endpoint));
    } catch (err) {
      setError(err instanceof Error ? err.message : "The project agent request failed.");
    } finally {
      setPending(false);
    }
  }

  async function preview(run: Run) {
    await change(async () => {
      const source = await api.get<WorkspaceCommand>(projectAgentPreviewPath(projectId, run.id));
      const command = { ...source, expiresAt: Date.now() + 20_000 };
      const outcome = waitForWorkspace(command);
      window.dispatchEvent(new CustomEvent("geoai:workspace-command", { detail: command }));
      const result = await outcome;
      if (!result.ok) throw new Error(result.message);
      onPreviewOpened();
    });
  }

  function inspect(run: Run, id: string) {
    window.dispatchEvent(new CustomEvent("geoai:inspect-component", {
      detail: { projectId, revisionId: run.revisionId, componentIds: [id] },
    }));
    window.dispatchEvent(new CustomEvent("geoai:locate-component", { detail: id }));
  }

  return <>
    <div className="shrink-0 border-b border-border px-3 py-2 text-xs">
      {state ? <>
        <p className="font-medium">Cloud planning {state.consent ? "allowed" : "off"} for this project</p>
        {!state.consent && <p className="py-1 text-muted-foreground">Allow StruvoCivil’s managed AI service and Google AI Studio (Gemini) to receive your task text and component counts by type. Follow-ups can share an excerpt of your earlier task, the planner’s question, and which tools found evidence. Project files, model geometry, and engineering results stay on this PC.</p>}
        <button type="button" className="assistant-link" disabled={pending} onClick={() => void change(async () => {
          if (state.consent) await api.delete(`${endpoint}/consent`);
          else await api.put(`${endpoint}/consent`, {});
        })}>{state.consent ? "Revoke cloud permission" : "Allow cloud planning"}</button>
        {" · "}<Link className="assistant-link" href="/settings/api-keys">Managed AI settings</Link>
      </> : <p>Loading project tasks…</p>}
    </div>
    <div className="assistant-conversation min-h-0 flex-1 overflow-y-auto" aria-label="Project task history">
      {state?.runs.map(run => {
        const current = canRun && context.revision_id === run.revisionId;
        return <article className="assistant-turn" key={run.id}>
          <div className="assistant-user"><p>{run.prompt}</p></div>
          <div className="space-y-2 text-xs">
            <p className="text-muted-foreground">Saved revision #{run.revisionId}{run.previousId ? " · follow-up" : ""}</p>
            <p role={active(run) ? "status" : undefined}>{run.message}</p>
            {!!run.plan.length && <ol className="list-decimal space-y-2 pl-4">
              {run.plan.map((label, index) => {
                const result = run.results[index];
                const status = result ? (result.ok ? "complete" : "needs attention")
                  : active(run) ? (index === run.results.length ? "running" : "queued") : "not run";
                return <li key={index}>
                  <span className="font-medium">{label}</span><span className="text-muted-foreground"> · {status}</span>
                  {result?.error && <p>{result.error}</p>}
                  {result?.data && <EvidenceView data={result.data} locate={current ? id => inspect(run, id) : undefined} />}
                  {result?.data?.actionId && <button type="button" className="assistant-link" disabled={!current || pending} onClick={() => void preview(run)}>Review 3D preview</button>}
                </li>;
              })}
            </ol>}
            {active(run) ? <button type="button" className="assistant-link" disabled={pending}
              onClick={() => void change(async () => { await api.post(`${endpoint}/runs/${run.id}/stop`); })}>Stop task</button>
              : <button type="button" className="assistant-link" onClick={() => {
                setPrevious(run);
                if (retryable(run)) setInput(run.prompt);
                inputRef.current?.focus();
              }}>{retryable(run) ? "Retry task" : "Ask a follow-up"}</button>}
          </div>
        </article>;
      })}
      {state?.runs.length === 0 && <p className="text-sm text-muted-foreground">Ask the assistant to inspect a saved model, check its layout, or find saved quantities.</p>}
    </div>
    {error && <p role="alert" className="assistant-notice">{error}</p>}
    {!canRun && <p className="px-3 py-1 text-xs text-muted-foreground">{workspace ? "Open a clean saved model revision to start a task." : <Link href={`/projects/${projectId}/workspace`}>Open the project workspace to start a task.</Link>}</p>}
    <form className="assistant-composer" onSubmit={event => {
      event.preventDefault();
      if (!input.trim() || !canRun || !state?.consent || busy || pending) return;
      void change(async () => {
        await api.post(`${endpoint}/runs`, { prompt: input.trim(), revision_id: context.revision_id, previous_id: previous?.id });
        setInput("");
        setPrevious(undefined);
      });
    }}>
      {previous && <p className="text-xs">Following up on “{previous.prompt.slice(0, 85)}”{" "}
        <button className="assistant-link" type="button" onClick={() => setPrevious(undefined)}>Clear</button></p>}
      <label className="sr-only" htmlFor="desktop-project-agent-task">Project task</label>
      <textarea id="desktop-project-agent-task" ref={inputRef} className="min-h-16 w-full rounded border border-border p-2 text-sm"
        value={input} onChange={event => setInput(event.target.value)} maxLength={4000} placeholder="Inspect the saved model and summarize quantities…" />
      <button className="assistant-secondary" type="submit" disabled={!canRun || !state?.consent || !input.trim() || busy || pending}>Run task</button>
    </form>
  </>;
}
