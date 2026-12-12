"use client";

import BrandLogo from "@/components/brand/BrandLogo";
import WorkspaceControlHint from "@/components/workspace/WorkspaceControlHint";
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { usePathname, useRouter } from "next/navigation";
import { ArrowDown, ArrowUp, BrainCircuit, ChevronDown, Eye, FileText, Image as ImageIcon, Maximize2, Menu, MessageSquare, Minimize2, Paperclip, Sparkles, X } from "lucide-react";
import { api } from "@/lib/api";
import { AssistantRequestError, sendAssistant, type AssistantAvailability, type AssistantContext, type AssistantEvent, type AssistantTask, type ToolResult } from "@/lib/site-assistant";

import {waitForWorkspace,type WorkspaceCommand,type WorkspaceOutcome} from "@/lib/workspace-assistant";
import AssistantMarkdown from "./AssistantMarkdown";
import {isPrimitive,type PrimitiveStatus} from '@/lib/primitive-status';
import { activityLabel, availabilityReason, availabilityLabel, canSendAssistant, formatToolBadgeLabel } from "@/lib/assistant-presentation";
import "./site-assistant.css";

const DEFAULT_NEBIUS_MODEL = "moonshotai/Kimi-K3.1-Pro";
const DEFAULT_NEBIUS_MODELS = [
  DEFAULT_NEBIUS_MODEL,
  "zai-org/GLM-5.3-Flash",
  "zai-org/GLM-5.4",
  "zai-org/GLM-5.3",
  "deepseek-ai/DeepSeek-V4-Pro-0813",
  "deepseek-ai/DeepSeek-V4.1-Flash-1017",
  "nvidia/Nemotron-3.5-Super-VL",
  "nvidia/Nemotron-3-Ultra-550b-a55b",
];

function formatNebiusModel(id: string): { label: string; tag: string } {
  const short = id.includes("/") ? id.split("/", 2)[1] : id;
  if (id === DEFAULT_NEBIUS_MODEL) return { label: "Kimi K3.1 Pro", tag: "Flagship" };
  if (id === "zai-org/GLM-5.4") return { label: "GLM-5.4", tag: "Flagship" };
  if (id === "zai-org/GLM-5.3-Flash") return { label: "GLM-5.3-Flash", tag: "Fast" };
  if (id === "zai-org/GLM-5.3") return { label: "GLM-5.3", tag: "Pro" };
  if (short.includes("-VL")) return { label: short, tag: "Vision" };
  const lower = short.toLowerCase();
  if (lower.includes("flash") || lower.includes("lightning") || lower.includes("nano") || lower.includes("small")) {
    return { label: short, tag: "Fast" };
  }
  if (lower.includes("pro") || lower.includes("ultra") || lower.includes("405b")) {
    return { label: short, tag: "Pro" };
  }
  return { label: short, tag: "Nebius" };
}

const emptyContext: AssistantContext = { project_id: null, revision_id: null, selected_ids: [], dirty: false };

export default function SiteAssistant() {
  const path = usePathname(); const router = useRouter();
  const projectId = Number(path?.match(/^\/projects\/(\d+)/)?.[1]) || null;
  const [editorContext, setEditorContext] = useState<AssistantContext>(emptyContext);
  const context = editorContext.project_id === projectId ? editorContext : { ...emptyContext, project_id: projectId };
  const [open, setOpen] = useState(false), [input, setInput] = useState(""), [model, setModel] = useState(DEFAULT_NEBIUS_MODEL);
  const [reasoningMode, setReasoningMode] = useState<"balanced" | "deep">("deep");
  const [dockSlot, setDockSlot] = useState<HTMLElement | null>(null);
  const [triggerSlot, setTriggerSlot] = useState<HTMLElement | null>(null);
  useEffect(() => {
    const readSlots = () => {
      setDockSlot(document.getElementById("workspace-assistant-slot"));
      setTriggerSlot(document.getElementById("workspace-assistant-trigger-slot"));
    };
    readSlots();
    window.addEventListener("geoai:workspace-assistant-slots", readSlots);
    return () => window.removeEventListener("geoai:workspace-assistant-slots", readSlots);
  }, [path]);
  const [includeView, setIncludeView] = useState(true);
  const [toolsMenuOpen, setToolsMenuOpen] = useState(false);
  const [modelMenuOpen, setModelMenuOpen] = useState(false);
  const toolsMenuRef = useRef<HTMLDivElement>(null);
  const modelMenuRef = useRef<HTMLDivElement>(null);
  const [showScrollBottom, setShowScrollBottom] = useState(false);
  const [attachedImage, setAttachedImage] = useState<{ name: string; dataUrl: string } | null>(null);
  const [attachedFile, setAttachedFile] = useState<{ name: string; mime: string; content: string } | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [inspectorView, setInspectorView] = useState<string | null>(null);
  const [tasks, setTasks] = useState<AssistantTask[]>([]), [events, setEvents] = useState<AssistantEvent[]>([]);
  const [error, setError] = useState<string | null>(null), [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<AssistantAvailability | null>(null);
  const [historyLoading, setHistoryLoading] = useState(false);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const launcherRef = useRef<HTMLButtonElement>(null);
  const previousFocus = useRef<Element | null>(null);
  useEffect(() => {
    if (open) {
      previousFocus.current = document.activeElement;
      inputRef.current?.focus({ preventScroll: true });
    } else if (previousFocus.current) {
      const previous = previousFocus.current;
      const target = previous instanceof HTMLElement && previous !== document.body && previous.isConnected
        ? previous : launcherRef.current;
      if (target && document.activeElement === document.body) {
        target.focus({ preventScroll: true });
      }
      previousFocus.current = null;
    }
  }, [open]);
  const [actionStatus, setActionStatus] = useState<string | null>(null);
  const [primitiveStates,setPrimitiveStates]=useState<Record<string,PrimitiveStatus>>({});
  const [currentPrimitive,setCurrentPrimitive]=useState<PrimitiveStatus|null>(null);
  useEffect(()=>{const receive=(event:Event)=>{const value=(event as CustomEvent<PrimitiveStatus>).detail;setPrimitiveStates(old=>({...old,[value.actionId]:value}));setCurrentPrimitive(value);setActionStatus(value.message);setPreviewPending(value.phase==='preview_pending');};window.addEventListener('geoai:primitive-status',receive);return()=>window.removeEventListener('geoai:primitive-status',receive);},[]);
  const [workspaceOutcomes,setWorkspaceOutcomes]=useState<Record<string,WorkspaceOutcome>>({});
  const [workspaceProgress,setWorkspaceProgress]=useState<string|null>(null);
  const dispatched=useRef(new Set<string>()),queuedWorkspace=useRef<WorkspaceCommand|null>(null);
  useEffect(()=>{
    const c=queuedWorkspace.current;
    if(c&&c.projectId===editorContext.project_id&&c.revisionId===editorContext.revision_id&&path===`/projects/${c.projectId}/workspace`){queuedWorkspace.current=null;window.dispatchEvent(new CustomEvent('geoai:workspace-command',{detail:c}));}
  },[path,editorContext]);
  const runWorkspace=async(commands:WorkspaceCommand[],taskId:string)=>{
    for(const prepared of commands.slice(0,3)){
      const command={...prepared,expiresAt:Date.now()+20000};
      const key=`${taskId}:${command.actionId}`;if(dispatched.current.has(key))continue;dispatched.current.add(key);
      setWorkspaceProgress(({open_project:'Finding the project',select_components:'Selecting the component',focus_components:'Focusing the camera',show_saved_result:'Opening the saved result',switch_workspace_view:'Switching the view',prepare_primitive_preview:'Preparing the temporary column',prepare_beam_preview:'Preparing the temporary beam',cancel_primitive_preview:'Cancelling the temporary proposal'})[command.operation]);
      let result:WorkspaceOutcome;
      try{
        if(context.dirty&&command.operation!=='cancel_primitive_preview')throw Error('Resolve the unsaved editor draft before controlling the workspace.');
        const verified=await api.post<WorkspaceCommand>('/api/assistant/workspace/validate',{...context,page:path,name:command.validation.name,arguments:command.validation.arguments,action_id:command.actionId});
        if(verified.actionId!==command.actionId||verified.documentHash!==command.documentHash)throw Error('Workspace source validation did not match.');
        const confirmation=waitForWorkspace(command);
        if(path===`/projects/${command.projectId}/workspace`&&context.revision_id===command.revisionId)window.dispatchEvent(new CustomEvent('geoai:workspace-command',{detail:command}));
        else {queuedWorkspace.current=command;router.push(`/projects/${command.projectId}/workspace`);}
        result=await confirmation;
        if(queuedWorkspace.current?.actionId===command.actionId)queuedWorkspace.current=null;
      }catch(e){result={actionId:command.actionId,ok:false,message:e instanceof Error?e.message:'Workspace action failed validation.'};}
      setWorkspaceOutcomes(old=>({...old,[key]:result}));setActionStatus(result.message);
      if(isPrimitive(command)&&!result.ok){const rejected:PrimitiveStatus={actionId:command.actionId,projectId:command.projectId,phase:'rejected_stale',message:`Rejected or stale · ${result.message}`};setPrimitiveStates(old=>({...old,[command.actionId]:rejected}));setCurrentPrimitive(rejected);setPreviewPending(false);}
      try{await api.post('/api/assistant/workspace/outcome',{task_id:taskId,action_id:command.actionId,ok:result.ok,message:result.message.slice(0,500)});}catch{setActionStatus(result.message+' The confirmation could not be saved to assistant history. No replay was attempted.');}
      if(!result.ok)break;
    }
    setWorkspaceProgress(null);
  };
  const [stopped, setStopped] = useState(false);
  const [retryAvailable, setRetryAvailable] = useState(false);
  const [outgoing, setOutgoing] = useState<string | null>(null);
  const [width, setWidth] = useState(360);
  const [newMessages, setNewMessages] = useState(false);
  const [cancelled, setCancelled] = useState<string[]>([]);
  const [previewPending, setPreviewPending] = useState(false);
  const historyRef = useRef<HTMLDivElement>(null), follow = useRef(true);
  const resizeStart = useRef<{x:number;width:number}|null>(null);
  const awaitingInspector = useRef<{tab:string;label:string}|null>(null);
  const opening = useRef<{href:string;label:string;projectId?:number}|null>(null);
  useEffect(() => {
    if (opening.current?.href === path && (!opening.current.projectId || opening.current.projectId === editorContext.project_id)) {
      setActionStatus(`Opened ${opening.current.label}. No changes were saved.`);
      opening.current = null;
    }
  }, [path, editorContext.project_id]);
  useEffect(() => {
    const pane = historyRef.current;
    if (!pane) return;
    if (follow.current) pane.scrollTop = pane.scrollHeight;
    else setNewMessages(true);
  }, [tasks, events, outgoing,workspaceOutcomes]);
  const newest = () => { follow.current = true; setNewMessages(false); const pane = historyRef.current; if (pane) pane.scrollTop = pane.scrollHeight; };

  const controller = useRef<AbortController | null>(null), sending = useRef(false);
  const frozen = useRef<object | null>(null), activeScope = useRef(projectId);
  const pendingNavigation = useRef<ToolResult | null>(null);
  useEffect(() => {
    activeScope.current = projectId;
    setTasks([]);
    setEvents([]);
    setOutgoing(null);
    setError(null);
  }, [projectId]);
  useEffect(() => {
    const closeTools = (event: MouseEvent) => {
      if (toolsMenuRef.current && !toolsMenuRef.current.contains(event.target as Node)) {
        setToolsMenuOpen(false);
      }
      if (modelMenuRef.current && !modelMenuRef.current.contains(event.target as Node)) {
        setModelMenuOpen(false);
      }
    };
    window.addEventListener("mousedown", closeTools);
    return () => window.removeEventListener("mousedown", closeTools);
  }, []);
  useEffect(() => {
    if (!open) return;
    const escape = (event: KeyboardEvent) => {
      if (event.key === "Escape" && document.activeElement === document.body) setOpen(false);
    };
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, [open]);
  useEffect(() => {
    const acknowledge = (event: Event) => {
      const view = (event as CustomEvent<string | null>).detail;
      if (view === null || typeof view === 'string') setInspectorView(view);
      const pending = awaitingInspector.current;
      if (pending && (event as CustomEvent<string>).detail === pending.tab) {
        setActionStatus(`Opened ${pending.label}. No calculation was started or model saved.`);
        awaitingInspector.current = null;
      }
    };
    window.addEventListener("geoai:inspector-view", acknowledge);
    return () => window.removeEventListener("geoai:inspector-view", acknowledge);
  }, []);
  useEffect(() => {
    const pending = pendingNavigation.current;
    if (!pending || pending.href !== path || pending.projectId !== editorContext.project_id) return;
    pendingNavigation.current = null;
    if (pending.destination === "inspect") window.dispatchEvent(new CustomEvent("geoai:inspect-component", { detail: pending }));
    else if (["analysis", "results", "cad"].includes(pending.destination || "")) window.dispatchEvent(new Event("geoai:show-analysis"));
  }, [path, editorContext]);
  useEffect(() => {
    const update = (e: Event) => setEditorContext((e as CustomEvent<AssistantContext>).detail);
    const show = () => setOpen(true);
    const showInspector = () => { if (window.matchMedia("(max-width: 1599px)").matches) setOpen(false); };
    const action = (e: Event) => { const message = (e as CustomEvent<string>).detail; setActionStatus(message); setPreviewPending(message.startsWith("Visual preview shown")); };
    window.addEventListener("geoai:assistant-context", update);
    window.addEventListener("geoai:open-site-assistant", show);
    window.addEventListener("geoai:open-copilot", show);
    window.addEventListener("geoai:show-inspector-panel", showInspector);
    window.addEventListener("geoai:assistant-preview-status", action);
    return () => { window.removeEventListener("geoai:assistant-context", update); window.removeEventListener("geoai:open-site-assistant", show); window.removeEventListener("geoai:open-copilot", show); window.removeEventListener("geoai:show-inspector-panel", showInspector); window.removeEventListener("geoai:assistant-preview-status", action); controller.current?.abort(); };
  }, []);
  useEffect(() => {
    const closeTools = (event: MouseEvent) => {
      if (toolsMenuRef.current && !toolsMenuRef.current.contains(event.target as Node)) {
        setToolsMenuOpen(false);
      }
      if (modelMenuRef.current && !modelMenuRef.current.contains(event.target as Node)) {
        setModelMenuOpen(false);
      }
    };
    window.addEventListener("mousedown", closeTools);
    return () => window.removeEventListener("mousedown", closeTools);
  }, []);
  useEffect(() => {
    if (!open) return;
    let active = true;
    setHistoryLoading(true);
    const historyUrl = projectId ? `/api/assistant/history?project_id=${projectId}` : "/api/assistant/history";
    void Promise.all([api.get<AssistantAvailability>("/api/assistant/status"), api.get<{ tasks: AssistantTask[] }>(historyUrl)])
      .then(([s, h]) => { if (active) { setStatus(s); if (!sending.current) { setTasks(h.tasks); setError(null); } } })
      .catch(e => { if (active) { setStatus(null); setTasks([]); setError(e instanceof Error ? e.message : "Assistant history unavailable."); } })
      .finally(() => { if (active) setHistoryLoading(false); });
    return () => { active = false; };
  }, [open, projectId]);
  useEffect(()=>{if(!open)return;let active=true;void api.get<{outcomes:(WorkspaceOutcome&{taskId:string})[]}>('/api/assistant/workspace/history').then(data=>{if(active)setWorkspaceOutcomes(old=>({...Object.fromEntries((data.outcomes||[]).map(o=>[`${o.taskId}:${o.actionId}`,o])),...old}));}).catch(()=>{});return()=>{active=false;};},[open]);
  const refreshAvailability = async () => {
    try { setStatus(await api.get<AssistantAvailability>("/api/assistant/status")); }
    catch (e) { setStatus({ enabled: false, state: "DISABLED", message: e instanceof Error ? e.message : "Availability could not be checked. Retry manually." }); }
  };
  const handleAttachment = (file: File) => {
    setError(null);
    if (file.type.startsWith("image/") || /\.(png|jpe?g|webp)$/i.test(file.name)) {
      const reader = new FileReader();
      reader.onload = () => {
        const img = new Image();
        img.onload = () => {
          const maxDim = 768;
          const scale = Math.min(1, maxDim / Math.max(img.width, img.height, 1));
          const canvas = document.createElement("canvas");
          canvas.width = Math.max(1, Math.round(img.width * scale));
          canvas.height = Math.max(1, Math.round(img.height * scale));
          const ctx = canvas.getContext("2d");
          if (ctx) {
            ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
            setAttachedImage({ name: file.name, dataUrl: canvas.toDataURL("image/jpeg", 0.78) });
          } else if (typeof reader.result === "string") {
            setAttachedImage({ name: file.name, dataUrl: reader.result });
          }
        };
        if (typeof reader.result === "string") img.src = reader.result;
      };
      reader.readAsDataURL(file);
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") {
        setAttachedFile({ name: file.name, mime: file.type || "text/plain", content: reader.result.slice(0, 110000) });
      }
    };
    reader.readAsText(file);
  };
  const request = async (retry = false) => {
    if (sending.current || workspaceProgress || !canSendAssistant(status)) return;
    setCurrentPrimitive(null);
    const scope = projectId;
    let capturedView: string | undefined;
    if (!retry && includeView && path?.endsWith("/workspace")) {
      window.dispatchEvent(new CustomEvent("geoai:capture-viewport", { detail: { onCapture: (url: string) => { capturedView = url; } } }));
    }
    const messageText = input.trim() || (attachedImage || attachedFile ? "Analyze this attached drawing/image and generate the appropriate 3D model." : "");
    const body = retry && frozen.current ? frozen.current : { ...context, page: path, request_id: crypto.randomUUID(), message: messageText, model, reasoning_mode: reasoningMode, ...(capturedView ? { viewport_image: capturedView } : {}), ...(attachedImage ? { attached_image: attachedImage.dataUrl } : {}), ...(attachedFile ? { attached_file: attachedFile } : {}) };
    if (!retry && !messageText) return;
    frozen.current = body; setRetryAvailable(true); setOutgoing((body as {message:string}).message); setStopped(false); follow.current = true; setActionStatus(null); setCancelled(old => old.filter(id => !id.startsWith("active:"))); sending.current = true; setBusy(true); setError(null); setEvents([]);
    controller.current = new AbortController();
    let idleTimeout = window.setTimeout(() => controller.current?.abort(), 180000);
    const maxTimeout = window.setTimeout(() => controller.current?.abort(), 600000);
    const resetIdleTimeout = () => {
      window.clearTimeout(idleTimeout);
      idleTimeout = window.setTimeout(() => controller.current?.abort(), 180000);
    };
    try {
      await sendAssistant(body, event => {
        resetIdleTimeout();
        if (activeScope.current !== scope) return;
        if (event.type === "task" && event.task) {
          const task = event.task;
          setTasks(old => [...old.filter(t => t.id !== task.id), task]); setEvents([]); setOutgoing(null); setRetryAvailable(false);
          if (task.status === "SUCCEEDED") {
            setInput(""); setAttachedImage(null); setAttachedFile(null); frozen.current = null;
            for (const tr of task.events) {
              if (tr.type === "tool_result" && tr.ok && tr.result?.kind === "design_generation" && tr.result.jobId) {
                window.dispatchEvent(new CustomEvent("geoai:design-job-started", { detail: { projectId: tr.result.projectId, jobId: tr.result.jobId, scenarioId: tr.result.scenarioId } }));
              }
              if (tr.type === "tool_result" && tr.ok && tr.result?.kind === "auto_verify_report" && tr.result.repairJobId) {
                window.dispatchEvent(new CustomEvent("geoai:design-job-started", { detail: { projectId: tr.result.projectId, jobId: tr.result.repairJobId, scenarioId: tr.result.repairScenarioId } }));
              }
              if (tr.type === "tool_result" && tr.ok && tr.result?.kind === "model_updated" && tr.result.projectId) {
                window.dispatchEvent(new CustomEvent("geoai:model-updated", { detail: tr.result }));
              }
            }
            void runWorkspace(task.events.filter(e=>e.type==="tool_result"&&e.ok&&e.result?.kind==="workspace_action").map(e=>e.result as WorkspaceCommand),task.id);
          }
          else { setError(task.error || "The response did not finish. Check history before trying again."); frozen.current = null; }
        } else {
          if (event.type === "tool_result" && event.ok && event.result?.kind === "position_preview") setPreviewPending(true);
          if (event.type === "error" && event.availability) {
            const hardLock = event.availability === "RATE_LIMITED" || event.code === "ACCOUNTING_REVIEW_REQUIRED";
            setStatus(old => ({
              ...old,
              enabled: hardLock ? false : (old?.enabled ?? true),
              state: hardLock ? event.availability! : "AVAILABLE",
              code: event.code,
              message: event.message || "Inference unavailable. Retry manually.",
            }));
          }
          setEvents(old => [...old, event]);
        }
      }, controller.current.signal);
    } catch (e) { if (activeScope.current === scope) {
      setError(controller.current?.signal.aborted ? "Response stopped or timed out. Usage may be unknown and remains reserved. Refresh history or Retry manually; no automatic request is sent." : e instanceof Error ? e.message : "Inference failed. Retry manually.");
      if (e instanceof AssistantRequestError) setStatus(old => ({ ...old, enabled: false, state: e.availability, code: e.code, message: e.message }));
    } }
    finally { clearTimeout(idleTimeout); clearTimeout(maxTimeout); sending.current = false; setBusy(false); }
  };
  const navigate = async (result: ToolResult) => {
    let projectName = result.projectName;
    const allowed = new Set(["/dashboard", "/diagnostics", "/settings", ...(projectId ? ["workspace", "estimate", "report"].map(s => `/projects/${projectId}/${s}`) : [])]);
    const target = result.href?.match(/^\/projects\/(\d+)\/(workspace|estimate|report)$/);
    if (target && Number(target[1]) === result.projectId) {
      try { const project = await api.get<{ name?: string }>(`/api/projects/${target[1]}`); projectName = project.name; allowed.add(result.href!); }
      catch { setActionStatus("Navigation rejected: project is no longer accessible."); return; }
    }
    if (!result.href || !allowed.has(result.href)) { setActionStatus("Navigation rejected: destination is outside the current allowed context."); return; }
    const label = projectName ? `${projectName} · ${result.destination}` : result.destination || "the tool";
    setActionStatus(`Opening ${label}…`);
    if (result.href === path && ["inspect","analysis","results","cad"].includes(result.destination || "")) {
      const tab = result.destination === "inspect" ? "properties" : "analysis";
      awaitingInspector.current = {tab,label};
      if (document.getElementById(`inspector-tab-${tab}`)?.getAttribute("aria-selected") === "true") {
        setActionStatus(`Opened ${label}. No calculation was started or model saved.`); awaitingInspector.current = null;
      }
      if (tab === "properties") window.dispatchEvent(new CustomEvent("geoai:inspect-component",{detail:result}));
      else window.dispatchEvent(new Event("geoai:show-analysis"));
    } else if (result.href === path) setActionStatus(`Already viewing ${label}. No changes were saved.`);
    else { pendingNavigation.current = result; opening.current={href:result.href,label,projectId:result.projectId}; router.push(result.href); }

  };
  const tool = (event: AssistantEvent, key: number | string) => {
    const result = event.result, identity = `${key}:${result?.projectId}:${result?.revisionId}:${result?.componentId}`;
    const dismissed = cancelled.includes(identity);
    const receipt=result?.kind==='workspace_action'?result as WorkspaceCommand:null;
    const receiptOutcome=receipt?workspaceOutcomes[`${String(key).split(':')[0]}:${receipt.actionId}`]:undefined;
    const primitive=receipt&&isPrimitive(receipt),state=receipt?primitiveStates[receipt.actionId]:undefined;
    const activePreview=state?.phase==='preview_pending'&&currentPrimitive?.actionId===state.actionId&&receipt?.projectId===projectId&&receipt?.revisionId===editorContext.revision_id;
    const math = result?.computedEngineeringMath;
    const audit = result?.engineeringAudit;
    return <div key={key} className="assistant-action">
      <p className="font-medium">{primitive ? (state&&(state.phase!=='preview_pending'||activePreview)?state.message:receiptOutcome?.ok===false?`Rejected or stale · ${receiptOutcome.message}`:'Historical preview record · no active Apply approval. Review current status in the editor.') : receipt ? receiptOutcome?.message || "Workspace action prepared; waiting for frontend confirmation." : !event.ok ? "Action could not be completed" : result?.kind === "design_generation" ? `3D ${result.structureType || "concept"} generation started` : result?.kind === "model_updated" ? `${event.name === "patch_selected_zone" ? "Surgically updated zone" : event.name === "add_local_civil_feature" ? `Added ${(result.featureType || "civil feature").replaceAll("_", " ")}` : event.name === "edit_3d_model" ? "Edited 3D model" : "3D model updated"}${result.revisionNumber ? ` (revision ${result.revisionNumber})` : ""}` : result?.kind === "navigation" ? `Ready to open ${result.projectName || result.destination}` : result?.kind === "position_preview" ? dismissed ? "Preview cancelled" : "Position preview ready · not applied or saved" : formatToolBadgeLabel(event.name)}</p>
      {event.ok && result?.kind === "model_updated" && (typeof result.affectedCount === "number" || typeof result.addedCount === "number") && (
        <div className="assistant-metric-strip">
          {typeof result.affectedCount === "number" && <span className="assistant-metric-pill">{result.affectedCount} component{result.affectedCount === 1 ? "" : "s"} modified</span>}
          {typeof result.addedCount === "number" && <span className="assistant-metric-pill">+{result.addedCount} components added</span>}
          {result.featureType && <span className="assistant-metric-pill">{result.featureType.replaceAll("_", " ")}</span>}
        </div>
      )}
      {event.ok && math && (
        <div className="assistant-metric-strip">
          {result?.archetype && <span className="assistant-metric-pill">{String(result.archetype).replaceAll("_", " ")}</span>}
          {math.spanCount ? <span className="assistant-metric-pill">{String(math.spanCount)} spans · {String(math.spanLengthM ?? "")}m</span> : null}
          {math.floors ? <span className="assistant-metric-pill">{String(math.floors)}F · {String(math.grossFloorAreaSqm ?? "")} m²</span> : null}
          {math.concreteGrade ? <span className="assistant-metric-pill">{String(math.concreteGrade)}</span> : null}
          {math.preliminaryEstimatedConcreteM3 ? <span className="assistant-metric-pill">{String(math.preliminaryEstimatedConcreteM3)} m³ conc.</span> : null}
        </div>
      )}
      {event.ok && event.name === "run_structural_check" && result?.overallStatus && (
        <div className="assistant-metric-strip">
          <span className={`assistant-check-badge assistant-check-${result.overallStatus.toLowerCase()}`}>{result.overallStatus}</span>
          {typeof result.maxUtilization === "number" && <span className="assistant-metric-pill">Max util: {Math.round(result.maxUtilization * 100)}%</span>}
          {result.checks && <span className="assistant-metric-pill">{result.checks.length} checks</span>}
        </div>
      )}
      {event.ok && event.name === "inspect_3d_model" && audit && typeof audit.completenessScore === "number" && (
        <div className="assistant-metric-strip">
          <span className="assistant-metric-pill">Score: {audit.completenessScore}/100</span>
          {typeof audit.bimLayerCount === "number" && <span className="assistant-metric-pill">BIM Layers: {audit.bimLayerCount}/5</span>}
          {Array.isArray(result?.issues) && <span className="assistant-metric-pill">{result.issues.length === 0 ? "0 issues" : `${result.issues.length} issue${result.issues.length > 1 ? "s" : ""}`}</span>}
        </div>
      )}
      {event.ok && result?.kind === "auto_verify_report" && Array.isArray(result.phases) && (
        <div className="assistant-verify-card" aria-label="Autonomous engineering verification checklist">
          <div className="assistant-verify-header">
            <span className={`assistant-verify-badge assistant-verify-${(result.overallVerdict || "NEEDS_REVIEW").toLowerCase()}`}>
              {result.overallVerdict === "VERIFIED_PASS" ? "VERIFIED PASS" : result.overallVerdict === "AUTO_REPAIR_QUEUED" ? "AUTO-REPAIR QUEUED" : result.overallVerdict === "NO_MODEL" ? "NO MODEL" : "NEEDS REVIEW"}
            </span>
            {typeof result.completenessScore === "number" && <span className="assistant-metric-pill">Score: {result.completenessScore}/100</span>}
            {typeof result.maxUtilization === "number" && <span className="assistant-metric-pill">Util: {Math.round(result.maxUtilization * 100)}%</span>}
          </div>
          <ol className="assistant-verify-phases">
            {result.phases.map((phase, idx) => (
              <li key={idx} className={`assistant-verify-phase assistant-phase-${phase.status}`}>
                <span className="assistant-phase-dot" aria-hidden="true" />
                <div className="min-w-0">
                  <strong>{phase.title}</strong>
                  <span>{phase.detail}</span>
                </div>
              </li>
            ))}
          </ol>
          {Array.isArray(result.repairActions) && result.repairActions.length > 0 && (
            <ul className="assistant-verify-repairs">
              {result.repairActions.map((act, idx) => <li key={idx}>{act}</li>)}
            </ul>
          )}
        </div>
      )}
      {event.ok && result?.kind === "tradeoff_studio" && Array.isArray(result.options) && (
        <div className="assistant-tradeoff-studio" aria-label="Multi-Option Site Trade-Off Studio">
          {result.options.map((opt) => (
            <div key={opt.id} className={`assistant-tradeoff-card${opt.recommended ? " is-recommended" : ""}`}>
              <div className="assistant-tradeoff-head">
                <strong>{opt.title}</strong>
                <div className="flex items-center gap-1">
                  {opt.recommended && <span className="assistant-tradeoff-rec">Recommended</span>}
                  <span className="assistant-metric-pill">Fit {opt.siteFitScore}/100</span>
                </div>
              </div>
              <p className="assistant-tradeoff-spec">{opt.keySpec}</p>
              <div className="assistant-tradeoff-grid">
                <div><span>Cost</span><strong>₹{opt.costCrInr} Cr</strong></div>
                <div><span>BOQ</span><strong>{Math.round(opt.concreteM3)} m³ · {opt.steelTonnes} t</strong></div>
                <div><span>Carbon</span><strong>{opt.embodiedCarbonTco2e} tCO₂e</strong></div>
                <div><span>Schedule</span><strong>{opt.durationMonths} mo</strong></div>
              </div>
              <p className="assistant-tradeoff-note">{opt.tradeoffNote}</p>
              <button
                type="button"
                disabled={busy}
                className="assistant-tradeoff-cta"
                onClick={() => {
                  setInput(opt.generatePrompt);
                  inputRef.current?.focus();
                }}
              >
                Generate in 3D
              </button>
            </div>
          ))}
        </div>
      )}
      {result?.kind === "design_generation" && result.projectId && path !== `/projects/${result.projectId}/workspace` && <button className="assistant-secondary" onClick={() => router.push(`/projects/${result.projectId}/workspace`)}>Open 3D workspace</button>}
      {primitive&&<p className="text-xs text-muted-foreground">{activePreview?'Apply is available only in the current editor review after rendering.':'History is evidence of an earlier proposal; it cannot apply or save geometry.'}</p>}
      {event.error && <p>{event.error}</p>}
      {event.ok && result?.kind === "navigation" && <button className="assistant-secondary" onClick={() => void navigate(result)}>Open {result.destination}</button>}
      {event.ok && result?.kind === "position_preview" && !dismissed && <>
        <p>Review the visual preview first. Apply and Save remain separate actions in the editor.</p>
        <div className="flex flex-wrap gap-2"><button className="assistant-secondary" disabled={busy || context.dirty || result.revisionId !== context.revision_id || result.projectId !== projectId} onClick={() => {
          setActionStatus("Opening editor preview; waiting for editor verification.");
          window.dispatchEvent(new CustomEvent("geoai:assistant-position-preview", { detail: result }));
        }}>Preview</button><button className="assistant-secondary" onClick={() => {
          setCancelled(old => [...old, identity]); setPreviewPending(false);
          window.dispatchEvent(new CustomEvent("geoai:assistant-preview-cancel", {detail:result}));
          setActionStatus("Preview cancel requested. Applied or saved geometry is not removed.");
        }}>Cancel preview</button></div>
      </>}
    </div>;
  };
  const response = (items: AssistantEvent[], reply = "", scope = "active") => {
    const rawText = items.filter(e => e.type === "delta").map(e => e.text || "").join("") || reply;
    const text = rawText.replace(/<tool_call>[\s\S]*?(?:<\/tool_call>|$)/g, "").trim();
    const thinkingText = items.filter(e => e.type === "thinking").map(e => e.text || "").join("").trim();
    const planSteps = items.filter(e => e.type === "plan").flatMap(e => e.steps || []);
    const isActivelyThinking = scope === "active" && busy && !text && (thinkingText.length > 0 || planSteps.length > 0);
    return <>
      {(thinkingText || planSteps.length > 0) && (
        <details className="assistant-thinking" open={isActivelyThinking || undefined}>
          <summary>
            <BrainCircuit size={13} aria-hidden="true" className={isActivelyThinking ? "animate-pulse text-primary" : "text-primary"} />
            <span>{isActivelyThinking ? "Engineering reasoning…" : "Engineering reasoning"}</span>
            {planSteps.length > 0 && <span className="assistant-thinking-count">{planSteps.length} step{planSteps.length > 1 ? "s" : ""}</span>}
          </summary>
          <div className="assistant-thinking-body">
            {thinkingText && <p className="whitespace-pre-wrap">{thinkingText}</p>}
            {planSteps.length > 0 && (
              <ul>
                {planSteps.map((step, idx) => <li key={idx}>{step}</li>)}
              </ul>
            )}
          </div>
        </details>
      )}
      {text && <AssistantMarkdown text={text} />}
      {items.filter(e => e.type === "tool_result").map((e,i) => tool(e,`${scope}:${i}`))}
    </>;
  };
  const latest = tasks.at(-1);
  const blocked = !canSendAssistant(status);
  const latestActionFailed=!!latest&&Object.entries(workspaceOutcomes).some(([key,value])=>key.startsWith(latest.id+':')&&!value.ok);
  const latestActionUnconfirmed=latest?.events.some(e=>e.type==='tool_result'&&e.ok&&e.result?.kind==='workspace_action'&&!workspaceOutcomes[`${latest.id}:${(e.result as WorkspaceCommand).actionId}`]);
  const phaseLabel=currentPrimitive?.projectId===projectId?({preview_pending:'Preview pending',canceled:'Canceled',applied_unsaved:'Applied but unsaved',saved:`Saved in revision ${currentPrimitive.revisionId}`,rejected_stale:'Rejected or stale'})[currentPrimitive.phase]:null;
  const label = workspaceProgress || activityLabel(busy, events) || (error ? (stopped ? "Response stopped" : status?.state === "RATE_LIMITED" ? "Usage limit reached" : "Connection error") : phaseLabel || (previewPending ? "Waiting for your approval" : latestActionFailed ? "Action not completed" : latestActionUnconfirmed ? "Awaiting workspace confirmation" : latest?.status === "SUCCEEDED" ? "Completed" : "No task in progress"));
  const detail = status?.state === "RATE_LIMITED" ? availabilityReason(status) : error || (blocked ? availabilityReason(status) : null);
  useEffect(() => {
    const el = inputRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(140, Math.max(40, el.scrollHeight))}px`;
  }, [input]);
  const isWorkspaceRoute = Boolean(path && /^\/projects\/\d+\/workspace(\/|$)/.test(path));
  useEffect(() => {
    if (!isWorkspaceRoute) setOpen(false);
  }, [isWorkspaceRoute]);
  if (!isWorkspaceRoute) return null;
  const docked = !!dockSlot;
  const content = <>
    {triggerSlot ? createPortal(
      <WorkspaceControlHint label="StruvoCivil Assistant" side="left">
        <button ref={launcherRef} type="button" aria-label="StruvoCivil Assistant" aria-expanded={open} aria-controls="site-assistant-panel" title="StruvoCivil Assistant" className="workspace-right-control workspace-assistant-trigger" onClick={() => setOpen(value => !value)}>
          <MessageSquare className="size-[18px]" aria-hidden="true" />
          <span>Ask</span>
        </button>
      </WorkspaceControlHint>, triggerSlot
    ) : !docked && !open && inspectorView !== "copilot" && <button ref={launcherRef} aria-expanded={false} aria-controls="site-assistant-panel" className="assistant-launcher fixed bottom-6 right-6 z-[95] inline-flex items-center gap-2 rounded-full border border-border bg-background/95 py-2 pl-2.5 pr-3.5 text-xs font-medium shadow-lg backdrop-blur-xl transition-colors hover:border-primary/50 hover:bg-muted/60 focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-primary" onClick={() => setOpen(true)}><BrandLogo variant="icon" className="w-6 shrink-0 rounded-full" decorative />StruvoCivil Assistant</button>}
    {open && <aside id="site-assistant-panel" aria-label="StruvoCivil Assistant" className={docked ? "site-assistant site-assistant-docked" : "site-assistant"} data-busy={busy} style={{width}} onKeyDown={event => { if (event.key === "Escape") { event.preventDefault(); setOpen(false); } }}>
      <div role="separator" tabIndex={0} aria-label="Resize assistant" aria-orientation="vertical" aria-valuemin={320} aria-valuemax={680} aria-valuenow={width} className="assistant-resizer"
        onKeyDown={e => { if (["ArrowLeft","ArrowRight"].includes(e.key)) { e.preventDefault(); setWidth(w => Math.max(320,Math.min(680,w+(e.key === "ArrowLeft" ? 24 : -24)))); } }}
        onPointerDown={e => { resizeStart.current={x:e.clientX,width}; e.currentTarget.setPointerCapture(e.pointerId); }}
        onPointerMove={e => { if (resizeStart.current) setWidth(Math.max(320,Math.min(680,resizeStart.current.width+(resizeStart.current.x-e.clientX)))); }}
        onPointerUp={() => { resizeStart.current=null; }} onPointerCancel={() => { resizeStart.current=null; }} />
      <header className="assistant-header"><div className="assistant-brand"><BrandLogo variant="icon" className="w-7 shrink-0 rounded-full" decorative /><div className="min-w-0 flex items-center gap-2"><h2 className="truncate">StruvoCivil Assistant</h2><span className="assistant-status" aria-label="Latest task status" data-state={label} role="status" aria-live="polite"><span className={busy ? "assistant-dot busy" : "assistant-dot"} /><strong aria-label="Task status" className="truncate max-w-[110px]">{label}</strong></span><span className="sr-only" aria-label="AI availability">{availabilityLabel(status)}</span></div></div><div className="flex shrink-0 items-center gap-0.5"><button aria-label={width > 420 ? "Compact assistant" : "Expand assistant"} onClick={() => setWidth(width > 420 ? 360 : 540)}>{width > 420 ? <Minimize2 size={14} /> : <Maximize2 size={14} />}</button><button aria-label="Close site assistant" onClick={() => setOpen(false)}><X size={14} /></button></div></header>
      {detail && <div id="assistant-notice" className="assistant-notice flex items-center justify-between gap-2 !py-1.5 !px-3 text-[11px]" data-tone={error ? "error" : "warning"} role={error ? "alert" : undefined}><p className="truncate">{detail}</p><button className="assistant-link shrink-0" disabled={busy} onClick={() => void refreshAvailability()}>Refresh</button></div>}
      <div ref={historyRef} aria-label="Assistant task history" aria-busy={historyLoading} className="assistant-conversation" onScroll={() => { const p=historyRef.current; if(p) { const dist = p.scrollHeight-p.scrollTop-p.clientHeight; follow.current=dist<64; setShowScrollBottom(dist>80); if(follow.current)setNewMessages(false);} }}>
        {historyLoading && !tasks.length && !outgoing && <div className="assistant-history-loading" role="status"><span className="assistant-loading-icon" aria-hidden="true"/>Loading conversation…<div aria-hidden="true" className="assistant-skeleton"><i/><i/><i/></div></div>}
        {!historyLoading && !tasks.length && !outgoing && <div className="assistant-empty"><span className="assistant-empty-eyebrow">YOUR STRUCTURAL DESIGN PARTNER</span><h3>How can I help?</h3><p>Let&apos;s look at your site, weigh the trade-offs, and build or refine your 3D structure together.</p><div className="assistant-prompts">{["Compare 3 site design options", "Design a cable-stayed bridge on this site", "Verify & auto-fix 3D model", "Analyze terrain & earthworks"].map(prompt => <button key={prompt} type="button" className="assistant-prompt-chip" onClick={() => { setInput(prompt); inputRef.current?.focus(); }}>{prompt}</button>)}</div><p className="assistant-empty-note">Engineering changes and calculations still need your review in the existing tools.</p></div>}
        {tasks.map(task => <article key={task.id} className="assistant-turn"><div className="assistant-user"><p>{task.request.message}</p></div><div className="assistant-answer"><span className="assistant-speaker">StruvoCivil Assistant</span>{response(task.events,task.reply,task.id)}{task.status !== "SUCCEEDED" && <p className="assistant-task-error">{task.error || "Response did not finish. Check the details before trying again."}</p>}
          {(context.dirty || task.request.project_id !== projectId || (task.request.revision_id && context.revision_id && task.request.revision_id !== context.revision_id)) && <p className="assistant-context-note">Earlier or unsaved context. Re-read evidence before acting.</p>}
        </div></article>)}
        {outgoing && <article className="assistant-turn"><div className="assistant-user"><p>{outgoing}</p></div><div className="assistant-answer"><span className="assistant-speaker">StruvoCivil Assistant</span>{response(events)}{busy && !events.some(e => e.type === "delta") && <p className="text-muted-foreground">{label}…</p>}</div></article>}
      </div>
      {(newMessages || showScrollBottom) && <button type="button" aria-label="Scroll to bottom" className="assistant-newest inline-flex items-center gap-1" onClick={() => { newest(); setShowScrollBottom(false); }}><ArrowDown size={12} aria-hidden="true" /><span>{newMessages ? "New message" : "Bottom"}</span></button>}
      {actionStatus && <div className="assistant-action-status" aria-live="polite"><p>{actionStatus}</p>{previewPending && actionStatus.startsWith("Visual preview shown") && <button className="assistant-link" onClick={() => setOpen(false)}>Review in editor</button>}</div>}
      {error && retryAvailable && status?.state !== "RATE_LIMITED" && <button className="assistant-secondary mx-3 mb-2" disabled={busy || !canSendAssistant(status)} onClick={() => void request(true)}>Retry</button>}
      <form className="assistant-composer" onSubmit={e => {e.preventDefault();void request();}} onDragOver={e => e.preventDefault()} onDrop={e => { e.preventDefault(); const f = e.dataTransfer.files?.[0]; if (f) void handleAttachment(f); }}>
        <input ref={fileInputRef} type="file" accept="image/*,.dxf,.geojson,.json,.csv,.txt" className="sr-only" aria-label="Attach CAD file or image" onChange={e => { const f = e.target.files?.[0]; if (f) void handleAttachment(f); e.target.value = ""; }} />
        <div className="assistant-compose-box">
          {context.selected_ids.length > 0 && (
            <div className="assistant-selection-bar" aria-label="Selected 3D components context">
              <span className="assistant-selection-pill">
                <span className="assistant-selection-dot" aria-hidden="true" />
                {context.selected_ids.length} selected in 3D
              </span>
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  disabled={busy}
                  className="assistant-selection-action"
                  onClick={() => {
                    setInput("Surgically edit the selected component(s): ");
                    inputRef.current?.focus();
                  }}
                >
                  Edit zone
                </button>
                <button
                  type="button"
                  disabled={busy}
                  className="assistant-selection-action"
                  onClick={() => {
                    setInput("Add a retaining wall / ramp next to the selected component(s)");
                    inputRef.current?.focus();
                  }}
                >
                  Add feature
                </button>
              </div>
            </div>
          )}
          {(attachedImage || attachedFile) && (
            <div className="mb-1.5 flex flex-wrap items-center gap-1.5 px-1">
              {attachedImage && <span className="inline-flex items-center gap-1.5 rounded-lg border border-primary/30 bg-primary/10 px-2 py-1 text-[11px] text-primary">{attachedImage.dataUrl.startsWith("data:image/") ? <span aria-hidden="true" className="size-4 rounded bg-cover bg-center" style={{ backgroundImage: `url(${attachedImage.dataUrl})` }} /> : <ImageIcon size={12} aria-hidden="true" />}<span className="max-w-[150px] truncate">{attachedImage.name}</span><button type="button" aria-label="Remove attached image" className="!min-h-0 rounded p-0.5 hover:bg-primary/20" onClick={() => setAttachedImage(null)}><X size={11} /></button></span>}
              {attachedFile && <span className="inline-flex items-center gap-1.5 rounded-lg border border-primary/30 bg-primary/10 px-2 py-1 text-[11px] text-primary"><FileText size={12} aria-hidden="true" /><span className="max-w-[150px] truncate">{attachedFile.name}</span><button type="button" aria-label="Remove attached file" className="!min-h-0 rounded p-0.5 hover:bg-primary/20" onClick={() => setAttachedFile(null)}><X size={11} /></button></span>}
            </div>
          )}
          <label className="sr-only" htmlFor="site-assistant-input">Message StruvoCivil Assistant</label>
          <textarea ref={inputRef} id="site-assistant-input" aria-describedby={detail ? "assistant-notice" : undefined} value={input} rows={1} maxLength={6000} disabled={busy} onChange={e => setInput(e.target.value)} onPaste={e => { const imgItem = Array.from(e.clipboardData.items).find(i => i.type.startsWith("image/")); const f = imgItem?.getAsFile(); if (f) { e.preventDefault(); void handleAttachment(f); } }} onKeyDown={e => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); void request(); } }} placeholder="Ask, paste a sketch, or attach CAD/photo…" />
          <div className="assistant-compose-actions">
            <div className="flex min-w-0 items-center gap-1.5">
              <div ref={toolsMenuRef} className="relative">
                <button
                  type="button"
                  aria-label="Assistant tools"
                  aria-expanded={toolsMenuOpen}
                  title="Attach, snap, or toggle viewport sharing"
                  onClick={() => setToolsMenuOpen((o) => !o)}
                  className={`inline-flex !min-h-0 h-7 w-7 items-center justify-center rounded-lg border transition-colors ${toolsMenuOpen ? "border-primary/40 bg-primary/10 text-primary" : "border-border bg-white text-foreground-secondary hover:border-[#cbd5e1] hover:text-foreground"}`}
                >
                  <Menu size={13} aria-hidden="true" />
                </button>
                {toolsMenuOpen && (
                  <div className="absolute bottom-9 left-0 z-30 w-48 rounded-xl border border-border bg-white p-1.5 shadow-lg">
                    <button
                      type="button"
                      onClick={() => {
                        setToolsMenuOpen(false);
                        fileInputRef.current?.click();
                      }}
                      className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-xs font-medium text-foreground transition hover:bg-muted"
                    >
                      <Paperclip size={13} className="text-muted-foreground" />
                      <span>Attach CAD / photo</span>
                    </button>
                    {path?.endsWith("/workspace") && (
                      <>
                        <button
                          type="button"
                          onClick={() => {
                            setToolsMenuOpen(false);
                            window.dispatchEvent(new CustomEvent("geoai:snip-viewport", { detail: { onCapture: (url: string) => setAttachedImage({ name: "viewport-snap.jpg", dataUrl: url }) } }));
                          }}
                          className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-xs font-medium text-foreground transition hover:bg-muted"
                        >
                          <Eye size={13} className="text-muted-foreground" />
                          <span>Snap 3D viewport</span>
                        </button>
                        <button
                          type="button"
                          aria-pressed={includeView}
                          onClick={() => {
                            setIncludeView((v) => !v);
                            setToolsMenuOpen(false);
                          }}
                          className="flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left text-xs font-medium text-foreground transition hover:bg-muted"
                        >
                          <span>Share viewport</span>
                          <span className={`rounded-md px-1.5 py-0.5 text-[10px] font-semibold ${includeView ? "bg-primary/10 text-primary" : "bg-muted text-muted-foreground"}`}>
                            {includeView ? "On" : "Off"}
                          </span>
                        </button>
                      </>
                    )}
                  </div>
                )}
              </div>
              <div ref={modelMenuRef} className="relative min-w-0">
                <select aria-label="Assistant model" disabled={busy} value={model} onChange={e => setModel(e.target.value)} className="sr-only">
                  {(status?.models?.length ? status.models : DEFAULT_NEBIUS_MODELS).map(m => <option key={m} value={m}>{formatNebiusModel(m).label}</option>)}
                </select>
                <button
                  type="button"
                  disabled={busy}
                  aria-haspopup="listbox"
                  aria-expanded={modelMenuOpen}
                  onClick={() => setModelMenuOpen((o) => !o)}
                  title={model}
                  className="inline-flex !min-h-0 h-7 max-w-[140px] items-center gap-1.5 rounded-lg border border-border bg-white px-2.5 text-[11px] font-medium text-foreground transition-colors hover:border-[#cbd5e1] disabled:opacity-50"
                >
                  <span className="truncate">{formatNebiusModel(model).label}</span>
                  <ChevronDown size={11} aria-hidden="true" className="shrink-0 text-muted-foreground" />
                </button>
                {modelMenuOpen && (
                  <div role="listbox" aria-label="Model options" className="absolute bottom-9 left-0 z-30 max-h-72 w-60 overflow-y-auto rounded-xl border border-border bg-white p-1.5 shadow-lg">
                    {(status?.models?.length ? status.models : DEFAULT_NEBIUS_MODELS).map((m) => {
                      const { label, tag } = formatNebiusModel(m);
                      const active = model === m;
                      return (
                        <button
                          key={m}
                          type="button"
                          role="option"
                          aria-selected={active}
                          onClick={() => {
                            setModel(m);
                            setModelMenuOpen(false);
                          }}
                          className={`flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-xs transition ${active ? "bg-primary/10 font-semibold text-primary" : "text-foreground hover:bg-muted"}`}
                        >
                          <span className="truncate">{label}</span>
                          <span className="shrink-0 rounded bg-muted px-1.5 py-0.5 text-[9px] font-semibold uppercase tracking-wide text-muted-foreground">{tag}</span>
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>
              <button
                type="button"
                disabled={busy}
                aria-pressed={reasoningMode === "deep"}
                aria-label="Toggle deep engineering reasoning"
                title={reasoningMode === "deep" ? "Deep Engineering Reasoning (High effort)" : "Standard Reasoning (Balanced)"}
                onClick={() => setReasoningMode((m) => (m === "deep" ? "balanced" : "deep"))}
                className={`inline-flex !min-h-0 h-7 items-center gap-1 rounded-lg border px-2 text-[11px] font-medium transition-colors disabled:opacity-50 ${reasoningMode === "deep" ? "border-primary/40 bg-primary/10 text-primary" : "border-border bg-white text-muted-foreground hover:border-[#cbd5e1] hover:text-foreground"}`}
              >
                <Sparkles size={11} aria-hidden="true" />
                <span>{reasoningMode === "deep" ? "Deep" : "Standard"}</span>
              </button>
            </div>
            {busy ? <button key="stop" type="button" aria-label="Stop response" className="assistant-secondary !py-1 !px-2.5 !min-h-7 text-[11px]" onClick={e => {e.preventDefault(); setStopped(true); controller.current?.abort();}}>Stop</button> : <button key="send" type="submit" className="assistant-send" disabled={(!input.trim() && !attachedImage && !attachedFile) || !!workspaceProgress || !canSendAssistant(status)}><ArrowUp size={13} aria-hidden="true" />Send</button>}
          </div>
        </div>
      </form>
    </aside>}
  </>;
  return dockSlot ? createPortal(content, dockSlot) : content;
}
