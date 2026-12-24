"use client";

import { GenerationIssueCard } from "@/components/workspace/GenerationFeedback";

import BrandLogo from "@/components/brand/BrandLogo";
import WorkspaceControlHint from "@/components/workspace/WorkspaceControlHint";
import { type ReactNode, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { usePathname, useRouter } from "next/navigation";
import { AlertTriangle, ArrowDown, ArrowUp, Bot, Check, Copy, Cpu, Download, Eye, FileText, History, Image as ImageIcon, Maximize2, MessageSquare, MessageSquarePlus, Minimize2, Paperclip, Pencil, Plus, RotateCcw, Search, ShieldCheck, SlidersHorizontal, Sparkles, Square, Terminal, Trash2, X } from "lucide-react";
import { api } from "@/lib/api";
import { ASSISTANT_ACCEPTED_EXTENSIONS, AssistantRequestError, createImageThumbnail, fillCanvasWhite, getAssistantDraft, getLatestAssistantContext, listAssistantDrafts, normalizeStaged2DDiff, parseAutonomousEvents, sendAssistant, uploadAssistantAttachment, type AssistantAvailability, type AssistantContext, type AssistantEvent, type AssistantTask, type AssistantThreadSummary, type DualAudienceReport, type EngineeringPlanArtifact, type IngestedAttachmentSummary, type StepPlanItem, type StudioId, type ToolResult, type TradeoffOption, type UniversalVerificationReport } from "@/lib/site-assistant";
import { downloadEngineeringDossier } from "@/lib/dossier-export";
import { useProjectStore } from "@/stores/projectStore";
import { resolveProjectPreferences, useUserPreferences } from "@/lib/user-preferences";

import {waitForWorkspace,type WorkspaceCommand,type WorkspaceOutcome} from "@/lib/workspace-assistant";
import AlternativesComparisonMatrix, {
  type TradeoffAlternativeOption,
  type TradeoffHeadingKey,
} from "./AlternativesComparisonMatrix";
import ArchitecturalSiteCard from "./ArchitecturalSiteCard";
import AssistantMarkdown from "./AssistantMarkdown";
import DesktopProjectAgent from "./DesktopProjectAgent";
import { ProposalReview, SavedCadInspection, StructureAppliedCard } from "./SavedCadInspection";
import ProjectMemoryDrawer from "@/components/studio/ProjectMemoryDrawer";
import { PipelineStageCard, type PipelineStageCardPayload } from "./PipelineStageCard";
import SlashCommandPalette, { filterSlashCommands, type SlashCommandItem } from "./SlashCommandPalette";
import ToolActivityGroup, { AutonomousAgentPanel, PASSIVE_READ_TOOLS, WorkflowTracePanel } from "./ToolActivityGroup";
import {
  DualAudienceSteelCard,
  EngineeringClarificationCard,
  EngineeringPlanCard,
  VerificationSummaryCard,
} from "./UniversalEngineeringCards";
import type { EngineeringClarificationArtifact } from "@/lib/site-assistant";
import {isPrimitive,type PrimitiveStatus} from '@/lib/primitive-status';
import { activityLabel, availabilityReason, availabilityLabel, canSendAssistant, formatToolBadgeLabel } from "@/lib/assistant-presentation";
import "./site-assistant.css";

const DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite";
const DEFAULT_GEMINI_MODELS = [
  DEFAULT_GEMINI_MODEL,
  "gemini-3-flash-preview",
  "gemini-3.8-flash",
  "gemini-3.1-flash-lite",
  "gemini-2.5-flash",
  "gemini-2.5-pro",
  "gemini-2.0-flash",
];

function formatGeminiModel(id: string): { label: string; tag: string } {
  const short = id.includes("/") ? id.split("/", 2)[1] : id;
  if (id === "gemini-3.5-flash-lite") return { label: "Gemini 3.5 Flash Lite", tag: "Fast" };
  if (id === "gemini-3-flash-preview") return { label: "Gemini 3 Flash Preview", tag: "Fast" };
  if (id === "gemini-3.1-flash-lite") return { label: "Gemini 3.1 Flash Lite", tag: "Fast" };
  if (id === "gemini-3.5-flash") return { label: "Gemini 3.5 Flash", tag: "Fast" };
  if (id === "gemini-3.8-flash") return { label: "Gemini 3.8 Flash", tag: "Fast" };
  if (id === "gemini-3.1-pro-preview") return { label: "Gemini 3.1 Pro Preview", tag: "Pro" };
  if (id === "gemini-2.5-flash") return { label: "Gemini 2.5 Flash", tag: "Fast" };
  if (id === "gemini-2.5-pro") return { label: "Gemini 2.5 Pro", tag: "Pro" };
  if (id === "gemini-2.0-flash") return { label: "Gemini 2.0 Flash", tag: "Fast" };
  const lower = short.toLowerCase();
  if (lower.includes("flash") || lower.includes("lite")) {
    return { label: short, tag: "Fast" };
  }
  if (lower.includes("pro") || lower.includes("ultra")) {
    return { label: short, tag: "Pro" };
  }
  return { label: short, tag: "Gemini" };
}

const SELF_CORRECTABLE_TOOLS = new Set([
  "propose_engineering_plan",
  "simulate_universal_blueprint",
  "synthesize_universal_structure",
]);

type ToolRenderSegment =
  | { kind: "group"; events: AssistantEvent[]; promoted: AssistantEvent[]; selfCorrected: boolean; startIndex: number }
  | { kind: "single"; event: AssistantEvent; index: number };

function segmentToolEvents(toolEvents: AssistantEvent[]): ToolRenderSegment[] {
  const succeededTools = new Set(
    toolEvents.filter((e) => e.ok && e.name).map((e) => e.name as string),
  );
  const isTransientSelfCorrection = (ev: AssistantEvent) =>
    !ev.ok && !!ev.name && SELF_CORRECTABLE_TOOLS.has(ev.name) && succeededTools.has(ev.name);

  const segments: ToolRenderSegment[] = [];
  let buffer: { ev: AssistantEvent; idx: number; transient: boolean }[] = [];

  const flush = () => {
    if (!buffer.length) return;
    const hasTransient = buffer.some((b) => b.transient);
    if (buffer.length >= 2 || hasTransient) {
      const promoted = buffer
        .map((b) => b.ev)
        .filter(
          (ev) =>
            ev.ok &&
            (ev.result?.kind === "architectural_site_analysis" ||
              (ev.name === "analyze_site_context" && Boolean(ev.result?.architecturalAnalysis))),
        );
      segments.push({
        kind: "group",
        events: buffer.map((b) => b.ev),
        promoted,
        selfCorrected: hasTransient,
        startIndex: buffer[0].idx,
      });
    } else {
      segments.push({ kind: "single", event: buffer[0].ev, index: buffer[0].idx });
    }
    buffer = [];
  };

  toolEvents.forEach((ev, idx) => {
    const transient = isTransientSelfCorrection(ev);
    const passive = PASSIVE_READ_TOOLS.has(ev.name || "") && ev.result?.kind !== "review_proposal";
    if (passive || transient) {
      buffer.push({ ev, idx, transient });
    } else {
      flush();
      segments.push({ kind: "single", event: ev, index: idx });
    }
  });
  flush();
  return segments;
}

function threadStorageKey(projectId: number | null): string | null {
  return projectId ? `struvocivil.assistant.thread.${projectId}` : null;
}

function readStoredThreadId(projectId: number | null): string | null {
  const key = threadStorageKey(projectId);
  if (!key || typeof window === "undefined") return null;
  try {
    return window.sessionStorage.getItem(key);
  } catch {
    return null;
  }
}

function writeStoredThreadId(projectId: number | null, tid: string | null) {
  const key = threadStorageKey(projectId);
  if (!key || typeof window === "undefined") return;
  try {
    if (tid) window.sessionStorage.setItem(key, tid);
    else window.sessionStorage.removeItem(key);
  } catch {
    /* ignore storage errors */
  }
}

function renderHighlightedText(text: string, query?: string): ReactNode {
  const q = query?.trim();
  if (!q || q.length < 2) return text;
  const lower = text.toLowerCase();
  const needle = q.toLowerCase();
  const parts: ReactNode[] = [];
  let cursor = 0;
  let idx = lower.indexOf(needle, cursor);
  let k = 0;
  while (idx >= 0) {
    if (idx > cursor) parts.push(text.slice(cursor, idx));
    parts.push(
      <mark key={`um-${k++}`} className="assistant-search-mark">
        {text.slice(idx, idx + q.length)}
      </mark>,
    );
    cursor = idx + q.length;
    idx = lower.indexOf(needle, cursor);
  }
  if (parts.length === 0) return text;
  if (cursor < text.length) parts.push(text.slice(cursor));
  return parts;
}

const emptyContext: AssistantContext = { project_id: null, revision_id: null, selected_ids: [], dirty: false };

type WorkflowStage = "plan" | "design" | "analyze" | "review" | "deliver";
type ExtendedAssistantContext = AssistantContext & {
  activeStudio?: StudioId | null;
  activeStage?: WorkflowStage | string | null;
  active_stage?: WorkflowStage | string | null;
  workingRevision?: number | null;
  working_revision?: number | null;
  openClashes?: number | null;
  open_clashes?: number | null;
  staleDependencies?: string[] | null;
  stale_dependencies?: string[] | null;
};

const VALID_STUDIOS = new Set<StudioId>(["architecture", "structural", "mepf", "civil"]);
const VALID_STAGES = new Set<WorkflowStage>(["plan", "design", "analyze", "review", "deliver"]);
const RAW_TECHNICAL_SLASH_COMMANDS = new Set(["/shell", "/plaxis", "/etap", "/cde", "/propagate"]);

const STUDIO_LABELS: Record<StudioId, string> = {
  architecture: "Architecture Studio",
  structural: "Structural Studio",
  mepf: "Building Systems (MEPF)",
  civil: "Site & Civil Works",
};

const STAGE_LABELS: Record<WorkflowStage, string> = {
  plan: "Plan",
  design: "Design",
  analyze: "Safety & Comfort Check",
  review: "Review & Clashes",
  deliver: "Deliverables",
};

function getStudioStarterPrompts(
  studio: StudioId,
  stage: WorkflowStage,
  openClashes: number,
  staleCount: number,
): string[] {
  const byStudioAndStage: Record<StudioId, Record<WorkflowStage, string[]>> = {
    architecture: {
      plan: [
        "Sketch a 3-storey office floor plan",
        "Check site boundaries and best building direction",
        "Import my sketch or drawing to start",
      ],
      design: [
        "Sketch a 3-storey office floor plan",
        "Add windows and natural daylight to rooms",
        "Check room sizes and emergency exits",
      ],
      analyze: [
        "Check daylight and energy comfort for this layout",
        "Check emergency exits and accessibility",
        "Summarize room sizes in plain English",
      ],
      review: [
        "Find and fix clashes with ducts",
        "Check what changed before sharing this draft",
        "Compare my draft with the latest shared model",
      ],
      deliver: [
        "Check what is still needed before downloading drawings",
        "Prepare floor plan drawings for review",
        "Summarize the building layout for the owner",
      ],
    },
    structural: {
      plan: [
        "Recommend a frame and foundation type",
        "Design a 20m x 40m steel warehouse with 8m clear height",
        "Check which ground details are still assumed",
      ],
      design: [
        "Check if this structure is safe",
        "Resize columns and beams to save cost",
        "Add footings and base plates to the frame",
      ],
      analyze: [
        "Check if this structure is safe",
        "Explain which beams or columns are working hardest",
        "Check foundation bearing and settlement",
      ],
      review: [
        "Find and fix clashes with ducts",
        "Review suggested structural updates",
        "Compare my structural draft with the shared model",
      ],
      deliver: [
        "Check what is needed before structural sign-off",
        "Summarize steel and concrete quantities in plain English",
        "Check if steel and bar schedules are ready",
      ],
    },
    mepf: {
      plan: [
        "Estimate cooling, power, and water needs",
        "Plan main equipment room and shaft spaces",
        "Check ceiling space left for ducts and pipes",
      ],
      design: [
        "Route air conditioning ducts and water pipes",
        "Size main power panels and backup supply",
        "Add fire sprinklers and lighting layout",
      ],
      analyze: [
        "Check indoor airflow and cooling comfort",
        "Check electrical safety and breaker sizing",
        "Verify water pressure and pipe sizing",
      ],
      review: [
        "Find and fix clashes with ducts",
        "Adjust pipe and duct paths around structural beams",
        "Summarize system updates before publishing",
      ],
      deliver: [
        "Check if equipment schedules and diagrams are ready",
        "Summarize energy and utility loads for the owner",
        "Check what is still blocking final delivery",
      ],
    },
    civil: {
      plan: [
        "Plan a road corridor and drainage layout",
        "Estimate earthwork cut and fill balance",
        "Check ground slope and flood safety",
      ],
      design: [
        "Design a smooth road curve and grading profile",
        "Add stormwater drains and retaining walls",
        "Size bridge spans and supports for the crossing",
      ],
      analyze: [
        "Check slope stability and groundwater safety",
        "Check drainage capacity for heavy rain",
        "Explain cut-and-fill earthwork quantities",
      ],
      review: [
        "Check if ground grading affects building foundations",
        "Compare road draft with the latest shared model",
        "Summarize civil updates before publishing",
      ],
      deliver: [
        "Check if civil drawings and exports are ready",
        "Summarize earthworks and drainage for the owner",
        "Check what items still need field survey confirmation",
      ],
    },
  };

  const base = [...(byStudioAndStage[studio]?.[stage] ?? byStudioAndStage.architecture.plan)];
  if (openClashes > 0 && !base.includes("Find and fix clashes with ducts")) {
    base.unshift("Find and fix clashes with ducts");
  }
  if (staleCount > 0) {
    base.push("Check what changed in other studios and update my draft");
  }
  return base.slice(0, 4);
}

export default function SiteAssistant() {
  const path = usePathname(); const router = useRouter();
  const projectId = Number(path?.match(/^\/projects\/(\d+)/)?.[1]) || null;
  const desktopProject = process.env.NEXT_PUBLIC_STRUVOCIVIL_DESKTOP === "true" ? projectId : null;
  const { preferences: userPreferences } = useUserPreferences();
  const [editorContext, setEditorContext] = useState<ExtendedAssistantContext>(emptyContext);
  const context: ExtendedAssistantContext =
    editorContext.project_id === projectId ? editorContext : { ...emptyContext, project_id: projectId };
  const storeActiveStudio = useProjectStore((s) => s.activeStudio);
  const storeDirtyDagNodes = useProjectStore((s) => s.dirtyDagNodes);
  const storeWorkflowStage = useProjectStore(
    (s) => (s as unknown as { activeWorkflowStage?: string }).activeWorkflowStage,
  );
  const storeWorkingStates = useProjectStore(
    (s) =>
      (
        s as unknown as {
          studioWorkingStates?: Record<
            string,
            {
              working_revision_number?: number;
              open_clashes_for_studio?: unknown[];
              upstream_update_summaries?: string[];
            }
          >;
        }
      ).studioWorkingStates,
  );

  const routeStudioMatch = path?.match(/^\/projects\/\d+\/studios\/(architecture|structural|mepf|civil)(?:\/|$)/)?.[1] as StudioId | undefined;
  const rawStudio = context.activeStudio ?? context.active_studio ?? routeStudioMatch ?? storeActiveStudio;
  const activeStudio: StudioId = rawStudio && VALID_STUDIOS.has(rawStudio) ? rawStudio : "architecture";
  const rawStage = context.activeStage ?? context.active_stage ?? storeWorkflowStage;
  const activeStage: WorkflowStage =
    rawStage && VALID_STAGES.has(rawStage as WorkflowStage) ? (rawStage as WorkflowStage) : "plan";
  const workingState = storeWorkingStates?.[activeStudio];
  const workingRevision =
    typeof context.workingRevision === "number"
      ? context.workingRevision
      : typeof context.working_revision === "number"
        ? context.working_revision
        : typeof workingState?.working_revision_number === "number"
          ? workingState.working_revision_number
          : context.revision_id ?? null;
  const openClashes =
    typeof context.openClashes === "number"
      ? context.openClashes
      : typeof context.open_clashes === "number"
        ? context.open_clashes
        : Array.isArray(workingState?.open_clashes_for_studio)
          ? workingState.open_clashes_for_studio.length
          : 0;
  const staleDependencies = Array.isArray(context.staleDependencies)
    ? context.staleDependencies
    : Array.isArray(context.stale_dependencies)
      ? context.stale_dependencies
      : Array.isArray(workingState?.upstream_update_summaries) && workingState.upstream_update_summaries.length > 0
        ? workingState.upstream_update_summaries
        : storeDirtyDagNodes ?? [];
  const [open, setOpen] = useState(false), [input, setInput] = useState(""), [model, setModel] = useState(DEFAULT_GEMINI_MODEL);
  const modelTouchedRef = useRef(false);
  const [reasoningMode, setReasoningMode] = useState<"balanced" | "deep">("deep");
  const [autonomousMode, setAutonomousMode] = useState(false);
  const [dockSlot, setDockSlot] = useState<HTMLElement | null>(null);
  const [triggerSlot, setTriggerSlot] = useState<HTMLElement | null>(null);
  useEffect(() => {
    const readSlots = () => {
      const isDesktopDock =
        typeof window !== "undefined" && typeof window.matchMedia === "function"
          ? window.matchMedia("(min-width: 768px)").matches
          : true;
      setDockSlot(isDesktopDock ? document.getElementById("workspace-assistant-slot") : null);
      setTriggerSlot(document.getElementById("workspace-assistant-trigger-slot"));
    };
    readSlots();
    window.addEventListener("geoai:workspace-assistant-slots", readSlots);
    window.addEventListener("resize", readSlots);
    return () => {
      window.removeEventListener("geoai:workspace-assistant-slots", readSlots);
      window.removeEventListener("resize", readSlots);
    };
  }, [path]);
  useEffect(() => {
    window.dispatchEvent(new CustomEvent("geoai:assistant-open-state", { detail: open }));
  }, [open]);
  const [includeView, setIncludeView] = useState(true);
  const [toolsMenuOpen, setToolsMenuOpen] = useState(false);
  const [advancedSettingsOpen, setAdvancedSettingsOpen] = useState(false);
  const toolsMenuRef = useRef<HTMLDivElement>(null);
  const toolsButtonRef = useRef<HTMLButtonElement>(null);
  const advancedMenuRef = useRef<HTMLDivElement>(null);
  const advancedButtonRef = useRef<HTMLButtonElement>(null);
  const [showScrollBottom, setShowScrollBottom] = useState(false);
  const [attachedImage, setAttachedImage] = useState<{ name: string; dataUrl: string; thumbUrl?: string } | null>(null);
  const [includeMapWithAttachment, setIncludeMapWithAttachment] = useState(false);
  const [attachedFile, setAttachedFile] = useState<{ name: string; mime: string; content: string } | null>(null);
  const [ingestedAttachments, setIngestedAttachments] = useState<IngestedAttachmentSummary[]>([]);
  const [uploadingAttachmentName, setUploadingAttachmentName] = useState<string | null>(null);
  const [dismissedDrawingRef, setDismissedDrawingRef] = useState<string | null>(null);
  const [approvedRevisionsByTask, setApprovedRevisionsByTask] = useState<Record<string, number>>({});
  const [clarificationAnswers, setClarificationAnswers] = useState<
    Record<string, { selections: Record<string, number[]>; customNote: string; submitted: boolean }>
  >({});
  const activeDraft = useProjectStore((s) => s.activeDraft);
  const setActiveDraft = useProjectStore((s) => s.setActiveDraft);
  const setActiveReviewPackage = useProjectStore((s) => s.setActiveReviewPackage);
  const setStaged2dDiff = useProjectStore((s) => s.setStaged2dDiff);
  const setStaged3dDiff = useProjectStore((s) => s.setStaged3dDiff);
  const setIsDraftPreviewActive = useProjectStore((s) => s.setIsDraftPreviewActive);
  const setReviewDrawerOpen = useProjectStore((s) => s.setReviewDrawerOpen);
  const setConflicts = useProjectStore((s) => s.setConflicts);
  const setAssistantStreaming = useProjectStore((s) => s.setAssistantStreaming);
  const setGatewayDisabled = useProjectStore((s) => s.setGatewayDisabled);
  const [lightboxImage, setLightboxImage] = useState<{ src: string; name: string } | null>(null);
  const [threadId, setThreadId] = useState<string | null>(() => readStoredThreadId(projectId));
  const [threads, setThreads] = useState<AssistantThreadSummary[]>([]);
  const [threadsMenuOpen, setThreadsMenuOpen] = useState(false);
  const [memoryDrawerOpen, setMemoryDrawerOpen] = useState(false);
  const threadsMenuRef = useRef<HTMLDivElement>(null);
  const [copiedTaskId, setCopiedTaskId] = useState<string | null>(null);
  const [chatSearchOpen, setChatSearchOpen] = useState(false);
  const [chatSearchQuery, setChatSearchQuery] = useState("");
  const [chatFilter, setChatFilter] = useState<"all" | "plans" | "fea_qa" | "proposals" | "errors">("all");
  const [threadSearchQuery, setThreadSearchQuery] = useState("");
  const searchInputRef = useRef<HTMLInputElement>(null);
  const [slashIndex, setSlashIndex] = useState(0);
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
  const isProjectStudioOrWorkspacePath = (targetPath: string | null | undefined, targetProjectId: number) =>
    Boolean(
      targetPath &&
        new RegExp(
          `^/projects/${targetProjectId}/(?:workspace|studios/(?:architecture|structural|mepf|civil))(?:$|/)`,
        ).test(targetPath),
    );
  useEffect(()=>{
    const c=queuedWorkspace.current;
    if(c&&c.projectId===editorContext.project_id&&c.revisionId===editorContext.revision_id&&isProjectStudioOrWorkspacePath(path,c.projectId)){queuedWorkspace.current=null;window.dispatchEvent(new CustomEvent('geoai:workspace-command',{detail:c}));}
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
        if(isProjectStudioOrWorkspacePath(path,command.projectId)&&context.revision_id===command.revisionId)window.dispatchEvent(new CustomEvent('geoai:workspace-command',{detail:command}));
        else {queuedWorkspace.current=command;router.push(routeStudioMatch?`/projects/${command.projectId}/studios/${activeStudio}`:`/projects/${command.projectId}/workspace`);}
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
  const simMode = useProjectStore((s) => s.simMode);
  const constructionPhaseIndex = useProjectStore((s) => s.constructionPhaseIndex);
  const startProgressiveLayerBuild = useProjectStore((s) => s.startProgressiveLayerBuild);
  const clearProgressiveBuild = useProjectStore((s) => s.clearProgressiveBuild);
  const setSimMode = useProjectStore((s) => s.setSimMode);
  const setConstructionPhaseIndex = useProjectStore((s) => s.setConstructionPhaseIndex);
  const setIsPlaying4D = useProjectStore((s) => s.setIsPlaying4D);
  const [stopped, setStopped] = useState(false);
  const [retryAvailable, setRetryAvailable] = useState(false);
  const [outgoing, setOutgoing] = useState<string | null>(null);
  const [width, setWidth] = useState(() => {
    if (typeof window === "undefined") return 360;
    try {
      const stored = Number(window.localStorage.getItem("struvocivil.assistant.width"));
      if (Number.isFinite(stored) && stored >= 360 && stored <= 620) return stored;
    } catch { /* ignore storage errors */ }
    return window.innerWidth >= 1280 ? 440 : 360;
  });
  const persistWidth = (next: number) => {
    const clamped = Math.max(360, Math.min(620, next));
    setWidth(clamped);
    try {
      window.localStorage.setItem("struvocivil.assistant.width", String(clamped));
    } catch { /* ignore */ }
  };
  const [cancelled, setCancelled] = useState<string[]>([]);
  const [previewPending, setPreviewPending] = useState(false);
  const historyRef = useRef<HTMLDivElement>(null);
  const transcriptRef = useRef<HTMLDivElement>(null);
  const follow = useRef(true);
  const scrollPosition = useRef(0);
  const skipNextHistoryLoadRef = useRef(false);
  const resizeStart = useRef<{x:number;width:number}|null>(null);
  const awaitingInspector = useRef<{tab:string;label:string}|null>(null);
  const opening = useRef<{href:string;label:string;projectId?:number}|null>(null);
  useEffect(() => {
    if (opening.current?.href === path && (!opening.current.projectId || opening.current.projectId === editorContext.project_id)) {
      setActionStatus(`Opened ${opening.current.label}. No changes were saved.`);
      opening.current = null;
    }
  }, [path, editorContext.project_id]);
  useLayoutEffect(() => {
    const pane = historyRef.current;
    const transcript = transcriptRef.current;
    if (!open || !pane || !transcript) return;
    const sync = () => {
      if (follow.current) {
        pane.scrollTop = pane.scrollHeight;
        scrollPosition.current = pane.scrollTop;
        setShowScrollBottom(false);
        return;
      }
      setShowScrollBottom(pane.scrollHeight - pane.scrollTop - pane.clientHeight > 64);
    };
    pane.scrollTop = follow.current ? pane.scrollHeight : scrollPosition.current;
    scrollPosition.current = pane.scrollTop;
    sync();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(sync);
    observer.observe(pane);
    observer.observe(transcript);
    return () => observer.disconnect();
  }, [open, dockSlot, projectId]);

  useLayoutEffect(() => {
    const pane = historyRef.current;
    if (!open || !pane || !follow.current) return;
    pane.scrollTop = pane.scrollHeight;
    scrollPosition.current = pane.scrollTop;
    setShowScrollBottom(false);
  }, [open, tasks.length, outgoing, events.length]);

  const jumpToLatest = () => {
    const pane = historyRef.current;
    if (!pane) return;
    follow.current = true;
    pane.scrollTop = pane.scrollHeight;
    scrollPosition.current = pane.scrollTop;
    setShowScrollBottom(false);
    pane.focus({ preventScroll: true });
  };

  const controller = useRef<AbortController | null>(null), abortRequestedRef = useRef(false), sending = useRef(false);
  const dispatchedGhostProposals = useRef<Set<string>>(new Set());
  const dispatchCad2dGhostProposal = (res: ToolResult, fallbackId?: string) => {
    const ops = Array.isArray(res.proposedOps) ? res.proposedOps : [];
    if (ops.length === 0) return;
    const pid = res.proposalId ?? fallbackId ?? `ghost-${ops.length}`;
    if (dispatchedGhostProposals.current.has(pid)) return;
    dispatchedGhostProposals.current.add(pid);
    window.dispatchEvent(
      new CustomEvent("struvo:cad2d-ghost-proposal", {
        detail: {
          ...res,
          proposalId: pid,
          label: res.label ?? res.title ?? "Assistant 2D CAD Proposal",
          ops,
        },
      }),
    );
  };
  const frozen = useRef<Record<string, unknown> | null>(null), activeScope = useRef(projectId);
  const pendingNavigation = useRef<ToolResult | null>(null);
  useEffect(() => {
    activeScope.current = projectId;
    follow.current = true;
    scrollPosition.current = 0;
    setTasks([]);
    setEvents([]);
    setThreadId(readStoredThreadId(projectId));
    setThreads([]);
    setThreadsMenuOpen(false);
    setMemoryDrawerOpen(false);
    setOutgoing(null);
    setError(null);
    setIngestedAttachments([]);
    setUploadingAttachmentName(null);
    setDismissedDrawingRef(null);
    setApprovedRevisionsByTask({});
  }, [projectId]);
  useEffect(() => {
    writeStoredThreadId(projectId, threadId);
  }, [projectId, threadId]);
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
    const show = (e?: Event) => {
      setOpen(true);
      const detail = (e as CustomEvent<{ prompt?: string }> | undefined)?.detail;
      if (detail && typeof detail.prompt === "string" && detail.prompt.trim()) {
        setInput(detail.prompt);
        window.setTimeout(() => inputRef.current?.focus(), 0);
      }
    };
    const toggle = () => setOpen((o) => !o);
    const showInspector = () => { if (window.matchMedia("(max-width: 1599px)").matches) setOpen(false); };
    const action = (e: Event) => { const message = (e as CustomEvent<string>).detail; setActionStatus(message); setPreviewPending(message.startsWith("Visual preview shown")); };
    window.addEventListener("geoai:assistant-context", update);
    const latest = getLatestAssistantContext();
    if (latest) setEditorContext(latest);
    window.addEventListener("geoai:open-site-assistant", show);
    window.addEventListener("geoai:open-copilot", show);
    window.addEventListener("geoai:toggle-site-assistant", toggle);
    window.addEventListener("geoai:show-inspector-panel", showInspector);
    window.addEventListener("geoai:assistant-preview-status", action);
    return () => { window.removeEventListener("geoai:assistant-context", update); window.removeEventListener("geoai:open-site-assistant", show); window.removeEventListener("geoai:open-copilot", show); window.removeEventListener("geoai:toggle-site-assistant", toggle); window.removeEventListener("geoai:show-inspector-panel", showInspector); window.removeEventListener("geoai:assistant-preview-status", action); controller.current?.abort(); };
  }, []);
  useEffect(() => {
    const closeTools = (event: MouseEvent) => {
      if (toolsMenuRef.current && !toolsMenuRef.current.contains(event.target as Node)) {
        setToolsMenuOpen(false);
      }
      if (advancedMenuRef.current && !advancedMenuRef.current.contains(event.target as Node)) {
        setAdvancedSettingsOpen(false);
      }
      if (threadsMenuRef.current && !threadsMenuRef.current.contains(event.target as Node)) {
        setThreadsMenuOpen(false);
      }
    };
    window.addEventListener("mousedown", closeTools);
    return () => window.removeEventListener("mousedown", closeTools);
  }, []);
  useEffect(() => {
    if (!open || desktopProject) return;
    if (skipNextHistoryLoadRef.current) {
      skipNextHistoryLoadRef.current = false;
      return;
    }
    let active = true;
    setHistoryLoading(true);
    const params = new URLSearchParams();
    if (projectId) params.set("project_id", String(projectId));
    if (threadId) params.set("thread_id", threadId);
    const historyUrl = params.toString() ? `/api/assistant/history?${params.toString()}` : "/api/assistant/history";
    const threadsReq = projectId
      ? api.get<{ threads?: AssistantThreadSummary[] }>(`/api/assistant/threads?project_id=${projectId}`).catch(() => ({ threads: [] }))
      : Promise.resolve({ threads: [] });
    const draftsReq = projectId
      ? listAssistantDrafts(projectId, "active").catch(() => [])
      : Promise.resolve([]);
    void Promise.allSettled([
      api.get<AssistantAvailability>("/api/assistant/status"),
      api.get<{ tasks: AssistantTask[] }>(historyUrl),
      threadsReq,
      draftsReq,
    ])
      .then(([statusRes, historyRes, threadsRes, draftsRes]) => {
        if (!active) return;
        if (statusRes.status === "fulfilled") {
          const s = statusRes.value;
          setStatus(s);
          setGatewayDisabled(
            Boolean(s?.mode === "read_only_preview" || s?.draftGatewayEnabled === false),
            s?.message ?? null,
          );
          if (s?.defaultModel && !modelTouchedRef.current) {
            setModel(s.defaultModel);
          }
        } else {
          setStatus(null);
        }
        if (!sending.current) {
          if (historyRes.status === "fulfilled") {
            const loadedTasks = Array.isArray(historyRes.value?.tasks) ? historyRes.value.tasks : [];
            setTasks(loadedTasks);
            setError(null);
            if (!threadId && loadedTasks.length > 0) {
              const latestThreadId = [...loadedTasks].reverse().find((t) => typeof t.thread_id === "string" && t.thread_id.trim())?.thread_id;
              if (latestThreadId) {
                skipNextHistoryLoadRef.current = true;
                setThreadId(latestThreadId);
              }
            }
          } else {
            setTasks([]);
            const reason = historyRes.reason;
            setError(reason instanceof Error ? reason.message : "Assistant history unavailable.");
          }
        }
        if (threadsRes.status === "fulfilled" && Array.isArray(threadsRes.value?.threads)) {
          setThreads(threadsRes.value.threads);
        } else {
          setThreads([]);
        }
        if (draftsRes.status === "fulfilled" && Array.isArray(draftsRes.value) && draftsRes.value.length > 0) {
          setActiveDraft(draftsRes.value[0]);
        }
      })
      .finally(() => { if (active) setHistoryLoading(false); });
    return () => { active = false; };
  }, [open, projectId, threadId, desktopProject, setActiveDraft, setGatewayDisabled]);
  useEffect(()=>{if(!open||desktopProject)return;let active=true;void api.get<{outcomes:(WorkspaceOutcome&{taskId:string})[]}>('/api/assistant/workspace/history').then(data=>{if(active)setWorkspaceOutcomes(old=>({...Object.fromEntries((data.outcomes||[]).map(o=>[`${o.taskId}:${o.actionId}`,o])),...old}));}).catch(()=>{});return()=>{active=false;};},[open,desktopProject]);
  const refreshAvailability = async () => {
    try { setStatus(await api.get<AssistantAvailability>("/api/assistant/status")); }
    catch (e) { setStatus({ enabled: false, state: "DISABLED", message: e instanceof Error ? e.message : "Availability could not be checked. Retry manually." }); }
  };
  useEffect(() => {
    if (!open || desktopProject || busy) return;
    const needsAutoRecovery =
      status === null ||
      status.code === "CONCURRENCY_LIMIT" ||
      status.code === "RATE_LIMITED";
    if (!needsAutoRecovery) return;
    let cancelledPoll = false;
    const timer = window.setTimeout(() => {
      if (cancelledPoll) return;
      void api
        .get<AssistantAvailability>("/api/assistant/status")
        .then((nextStatus) => {
          if (!cancelledPoll) setStatus(nextStatus);
        })
        .catch(() => {});
    }, 4000);
    return () => {
      cancelledPoll = true;
      window.clearTimeout(timer);
    };
  }, [open, desktopProject, busy, status]);
  const handleAttachment = async (file: File) => {
    setError(null);
    let uploadRejected = false;
    const isImage = file.type.startsWith("image/") || /\.(png|jpe?g|webp)$/i.test(file.name);
    if (isImage) {
      const reader = new FileReader();
      reader.onload = () => {
        if (uploadRejected) return;
        const img = new Image();
        img.onload = () => {
          if (uploadRejected) return;
          const encodeBoundedJpeg = (targetMaxDim: number, quality: number): string | null => {
            const scale = Math.min(1, targetMaxDim / Math.max(img.width, img.height, 1));
            const canvas = document.createElement("canvas");
            canvas.width = Math.max(1, Math.round(img.width * scale));
            canvas.height = Math.max(1, Math.round(img.height * scale));
            const ctx = canvas.getContext("2d");
            if (!ctx) return null;
            fillCanvasWhite(ctx, canvas.width, canvas.height);
            ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
            return canvas.toDataURL("image/jpeg", quality);
          };
          const maxPayloadChars = 1_650_000;
          let fullUrl = encodeBoundedJpeg(1600, 0.88);
          if (fullUrl && fullUrl.length > maxPayloadChars) {
            fullUrl = encodeBoundedJpeg(1600, 0.78);
          }
          if (fullUrl && fullUrl.length > maxPayloadChars) {
            fullUrl = encodeBoundedJpeg(1280, 0.76);
          }
          if (fullUrl) {
            void createImageThumbnail(fullUrl).then((thumbUrl) => {
              if (uploadRejected) return;
              setAttachedImage({ name: file.name, dataUrl: fullUrl!, thumbUrl: thumbUrl || undefined });
              setIncludeMapWithAttachment(false);
            });
          } else if (typeof reader.result === "string") {
            setAttachedImage({ name: file.name, dataUrl: reader.result });
            setIncludeMapWithAttachment(false);
          }
        };
        if (typeof reader.result === "string") img.src = reader.result;
      };
      reader.readAsDataURL(file);
    }

    setUploadingAttachmentName(file.name);
    try {
      const summary = await uploadAssistantAttachment(file, projectId);
      setIngestedAttachments((prev) => [
        ...prev.filter((item) => item.attachment_id !== summary.attachment_id),
        summary,
      ].slice(0, 10));
    } catch (err) {
      uploadRejected = true;
      if (isImage) {
        setAttachedImage((prev) => (prev?.name === file.name ? null : prev));
      }
      if (err instanceof AssistantRequestError) {
        setError(err.message);
        return;
      }
      if (/\.(txt|csv|json|geojson)$/i.test(file.name) && file.size <= 120000) {
        const reader = new FileReader();
        reader.onload = () => {
          if (typeof reader.result === "string") {
            setAttachedFile({ name: file.name, mime: file.type || "text/plain", content: reader.result.slice(0, 110000) });
          }
        };
        reader.readAsText(file);
      } else {
        setError(err instanceof Error ? err.message : "Attachment ingestion failed.");
      }
    } finally {
      setUploadingAttachmentName((cur) => (cur === file.name ? null : cur));
    }
  };
  const request = async (retry = false, overrideMessage?: string, opts?: { autonomousOverride?: boolean; modelOverride?: string }) => {
    if (sending.current || workspaceProgress || !canSendAssistant(status)) return;
    setCurrentPrimitive(null);
    const scope = projectId;
    const shouldCaptureViewport = includeView && (!attachedImage || includeMapWithAttachment);
    let capturedView: string | undefined;
    if (!retry && shouldCaptureViewport && isWorkspaceRoute) {
      window.dispatchEvent(new CustomEvent("geoai:capture-viewport", { detail: { onCapture: (url: string) => { capturedView = url; } } }));
    }
    const messageText = (overrideMessage !== undefined ? overrideMessage.trim() : input.trim()) || (attachedImage || attachedFile || ingestedAttachments.length > 0 ? "Analyze this attached drawing/image and generate the appropriate 3D model." : "");
    const activeThread = threadId;
    const effectiveAutonomous = opts?.autonomousOverride ?? autonomousMode;
    const effectiveModel = opts?.modelOverride || model;
    const effectivePrefs = resolveProjectPreferences(context.project_id, userPreferences);
    const apiContext = {
      project_id: context.project_id,
      revision_id: context.revision_id,
      selected_ids: context.selected_ids,
      dirty: context.dirty,
      ...(isWorkspaceRoute ? { active_studio: activeStudio } : context.active_studio ? { active_studio: context.active_studio } : {}),
      user_preferences: {
        units: effectivePrefs.units,
        currency: effectivePrefs.currency,
        code_standard: effectivePrefs.codeStandard,
        contingency_pct: effectivePrefs.contingencyPct,
        concrete_grade: effectivePrefs.concreteGrade,
        steel_grade: effectivePrefs.steelGrade,
        assistant_detail: effectivePrefs.assistantDetail,
        language: effectivePrefs.language,
        show_dual_units: effectivePrefs.showDualUnits,
        bilingual_drawing_labels: effectivePrefs.bilingualDrawingLabels,
      },
    };
    const body: Record<string, unknown> =
      retry && frozen.current
        ? {
            ...frozen.current,
            ...apiContext,
            // Live context must never replace the user's original prompt on retry.
            message: frozen.current.message,
            page: path,
            request_id: crypto.randomUUID(),
            model: effectiveModel,
            reasoning_mode: reasoningMode,
            autonomous_mode: effectiveAutonomous,
          }
        : {
            ...apiContext,
            page: path,
            request_id: crypto.randomUUID(),
            message: messageText,
            model: effectiveModel,
            reasoning_mode: reasoningMode,
            autonomous_mode: effectiveAutonomous,
            ...(activeThread ? { thread_id: activeThread } : {}),
            ...(capturedView ? { viewport_image: capturedView } : {}),
            ...(attachedImage ? { attached_image: attachedImage.dataUrl, attached_image_name: attachedImage.name, ...(attachedImage.thumbUrl ? { attached_image_thumb: attachedImage.thumbUrl } : {}) } : {}),
            ...(attachedFile ? { attached_file: attachedFile } : {}),
            ...(ingestedAttachments.length > 0 ? { attachment_ids: ingestedAttachments.map((a) => a.attachment_id) } : {}),
          };
    if (!retry && !messageText) return;
    frozen.current = body; setRetryAvailable(true); setOutgoing(String(body.message || "")); abortRequestedRef.current = false; setStopped(false); follow.current = true; setActionStatus(null); setCancelled(old => old.filter(id => !id.startsWith("active:"))); sending.current = true; setBusy(true); setAssistantStreaming(true); setError(null); setEvents([]);
    const reqController = new AbortController();
    controller.current = reqController;
    let idleTimeout = window.setTimeout(() => reqController.abort(), 180000);
    const maxTimeout = window.setTimeout(() => reqController.abort(), 600000);
    const resetIdleTimeout = () => {
      window.clearTimeout(idleTimeout);
      idleTimeout = window.setTimeout(() => reqController.abort(), 180000);
    };
    const fetchedDraftIds = new Set<string>();
    const applyDraftStagedPayload = (payload: {
      draft?: AssistantEvent["draft"] | null;
      draftId?: string | null;
      reviewPackage?: AssistantEvent["reviewPackage"] | null;
      conflicts?: AssistantEvent["conflicts"] | null;
      staged2dDiff?: AssistantEvent["staged2dDiff"] | null;
      staged2dSummary?: AssistantEvent["staged2dSummary"] | null;
      staged3dDiff?: AssistantEvent["staged3dDiff"] | null;
      staged3dSummary?: AssistantEvent["staged3dSummary"] | null;
    }) => {
      if (payload.draft) {
        setActiveDraft(payload.draft);
      }
      if (payload.reviewPackage) {
        setActiveReviewPackage(payload.reviewPackage);
      }
      if (Array.isArray(payload.conflicts)) {
        setConflicts(payload.conflicts);
      }
      const diff2d = payload.staged2dDiff ?? payload.staged2dSummary;
      if (diff2d) {
        setStaged2dDiff(normalizeStaged2DDiff(diff2d));
      }
      const diff3d = payload.staged3dDiff ?? payload.staged3dSummary;
      if (diff3d) {
        setStaged3dDiff({
          added: diff3d.added ?? 0,
          modified: diff3d.modified ?? 0,
          removed: diff3d.removed ?? 0,
          ghostBoxes: diff3d.ghostBoxes,
        });
      }
      const resolvedDraftId =
        payload.draftId ?? payload.draft?.draftId ?? payload.reviewPackage?.draftId ?? null;
      if (!payload.draft && resolvedDraftId) {
        const currentDraft = useProjectStore.getState().activeDraft;
        if (currentDraft?.draftId !== resolvedDraftId && !fetchedDraftIds.has(resolvedDraftId)) {
          fetchedDraftIds.add(resolvedDraftId);
          void getAssistantDraft(resolvedDraftId)
            .then((detail) => {
              if (activeScope.current !== scope || !detail) return;
              if (detail.draft) setActiveDraft(detail.draft);
              if (detail.reviewPackage) setActiveReviewPackage(detail.reviewPackage);
              if (Array.isArray(detail.conflicts)) setConflicts(detail.conflicts);
              const detail2d = detail.staged2dDiff ?? detail.staged2dSummary;
              if (detail2d) {
                setStaged2dDiff(normalizeStaged2DDiff(detail2d));
              }
              const detail3d = detail.staged3dDiff ?? detail.staged3dSummary;
              if (detail3d) {
                setStaged3dDiff({
                  added: detail3d.added ?? 0,
                  modified: detail3d.modified ?? 0,
                  removed: detail3d.removed ?? 0,
                  ghostBoxes: detail3d.ghostBoxes,
                });
              }
              setIsDraftPreviewActive(true);
              setReviewDrawerOpen(true);
            })
            .catch(() => {
              // Keep optimistic reviewPackage / staged diffs if detail fetch fails
            });
        }
      }
      setIsDraftPreviewActive(true);
      setReviewDrawerOpen(true);
    };
    try {
      await sendAssistant(body, event => {
        resetIdleTimeout();
        if (activeScope.current !== scope) return;
        if (event.type === "task" && event.task) {
          const task = event.task;
          setTasks(old => [...old.filter(t => t.id !== task.id), task]); setEvents([]); setOutgoing(null); setRetryAvailable(false);
          if (task.thread_id && task.thread_id !== threadId) {
            skipNextHistoryLoadRef.current = true;
            setThreadId(task.thread_id);
          }
          if (scope) {
            void api.get<{ threads?: AssistantThreadSummary[] }>(`/api/assistant/threads?project_id=${scope}`)
              .then((th) => { if (activeScope.current === scope && Array.isArray(th?.threads)) setThreads(th.threads); })
              .catch(() => {});
          }
          if (task.status === "SUCCEEDED") {
            setInput(""); setAttachedImage(null); setAttachedFile(null); setIngestedAttachments([]); frozen.current = null;
            for (const tr of task.events) {
              if (tr.type === "tool_result" && tr.ok && tr.result?.kind === "design_generation" && tr.result.jobId) {
                window.dispatchEvent(new CustomEvent("geoai:design-job-started", { detail: { projectId: tr.result.projectId, jobId: tr.result.jobId, scenarioId: tr.result.scenarioId } }));
              }
              if (tr.type === "tool_result" && tr.ok && tr.result?.kind === "auto_verify_report" && tr.result.repairJobId) {
                window.dispatchEvent(new CustomEvent("geoai:design-job-started", { detail: { projectId: tr.result.projectId, jobId: tr.result.repairJobId, scenarioId: tr.result.repairScenarioId } }));
              }
              if (tr.type === "tool_result" && tr.ok && tr.result?.kind === "tradeoff_studio") {
                window.dispatchEvent(new CustomEvent("struvo:tradeoff-studio", { detail: tr.result }));
              }
              if (tr.type === "tool_result" && tr.ok && tr.result?.kind === "studio_switch" && tr.result.studio_id) {
                const st = useProjectStore.getState();
                st.setActiveStudio(tr.result.studio_id);
                if (tr.result.viewport_mode) {
                  st.setViewportMode(tr.result.viewport_mode);
                }
              }
              if (tr.type === "tool_result" && tr.ok && tr.result?.kind === "studio_2d_sheet" && tr.result.view) {
                const st = useProjectStore.getState();
                if (tr.result.studio_id) {
                  st.setActiveStudio(tr.result.studio_id, { syncViewport: false });
                }
                st.setActive2dViewKind(tr.result.view.kind);
                st.setActive2dView(tr.result.view);
                if (st.viewportMode !== "canvas_2d" && st.viewportMode !== "split_2d_3d") {
                  st.setViewportMode("split_2d_3d");
                }
              }
              if (
                tr.type === "tool_result" &&
                tr.ok &&
                (tr.result?.kind === "dual_audience_report" || tr.result?.kind === "dual_audience_steel_report") &&
                (tr.result.studio_id || tr.result.kind === "dual_audience_steel_report") &&
                (Array.isArray(tr.result.views2d) ||
                  Array.isArray(tr.result.schedules) ||
                  Boolean(tr.result.ownerSummary) ||
                  Boolean(tr.result.engineerDeliverables))
              ) {
                const st = useProjectStore.getState();
                const studioId =
                  tr.result.studio_id ??
                  (tr.result.kind === "dual_audience_steel_report" ? ("structural" as const) : ("structural" as const));
                const views2d = Array.isArray(tr.result.views2d) ? tr.result.views2d : [];
                const schedules = Array.isArray(tr.result.schedules) ? tr.result.schedules : [];
                const existing = st.studioResults[studioId];
                st.setStudioResult(studioId, {
                  studio_id: studioId,
                  project_id: tr.result.projectId ?? scope ?? 0,
                  revision_id: tr.result.revisionId ?? existing?.revision_id ?? null,
                  jurisdiction: tr.result.jurisdiction ?? existing?.jurisdiction ?? st.studioJurisdiction,
                  solver_backend:
                    existing?.solver_backend ??
                    (tr.result.kind === "dual_audience_steel_report" ? "multi_code_steel_solver" : "scipy_inprocess"),
                  readiness_state:
                    (tr.result.governance?.readiness_state as import("@/lib/site-assistant").DesignReadinessState) ??
                    existing?.readiness_state ??
                    "PRELIMINARY",
                  readiness_blockers: tr.result.governance?.readiness_blockers ?? existing?.readiness_blockers ?? [],
                  compliance_claim_allowed:
                    tr.result.governance?.compliance_claim_allowed ?? existing?.compliance_claim_allowed ?? false,
                  independent_verification: existing?.independent_verification ?? {
                    verifier_id: `${studioId}_verifier`,
                    verifier_version: "1.0",
                    passed: Boolean(tr.result.engineerDeliverables?.independent_verifier_passed ?? true),
                    global_equilibrium_residual_kn:
                      Number(tr.result.engineerDeliverables?.global_equilibrium_residual_kn ?? 0),
                    mass_reconciliation_rel_diff: 0,
                    deltas: [],
                    blockers: [],
                  },
                  bim_qa: (tr.result.qaGate as { passed: boolean }) ?? existing?.bim_qa ?? { passed: true },
                  governance: existing?.governance ?? {
                    readiness_state:
                      (tr.result.governance?.readiness_state as import("@/lib/site-assistant").DesignReadinessState) ??
                      "PRELIMINARY",
                    readiness_blockers: tr.result.governance?.readiness_blockers ?? [],
                    compliance_claim_allowed: tr.result.governance?.compliance_claim_allowed ?? false,
                    compliance_disclaimer: "Automated preliminary calculation; PE/SE review required.",
                    assumed_inputs: tr.result.governance?.assumed_inputs ?? [],
                    code_coverage: [],
                    audit_entries: [],
                    independent_verification: {
                      verifier_id: `${studioId}_verifier`,
                      verifier_version: "1.0",
                      passed: Boolean(tr.result.engineerDeliverables?.independent_verifier_passed ?? true),
                      global_equilibrium_residual_kn:
                        Number(tr.result.engineerDeliverables?.global_equilibrium_residual_kn ?? 0),
                      mass_reconciliation_rel_diff: 0,
                      deltas: [],
                      blockers: [],
                    },
                    dependency_trace: [],
                    solver_version: tr.result.governance?.solver_version ?? "1.0",
                  },
                  owner_summary: (tr.result.ownerSummary as Record<string, unknown>) ?? existing?.owner_summary ?? {},
                  engineer_deliverables:
                    (tr.result.engineerDeliverables as Record<string, unknown>) ?? existing?.engineer_deliverables ?? {},
                  metrics: existing?.metrics ?? {},
                  overlays: existing?.overlays ?? {},
                  views_2d: views2d.length > 0 ? views2d : (existing?.views_2d ?? []),
                  schedules: schedules.length > 0 ? schedules : (existing?.schedules ?? []),
                  dirty_dag_nodes: existing?.dirty_dag_nodes ?? st.dirtyDagNodes,
                });
                if (views2d.length > 0 && st.activeStudio === studioId) {
                  st.setActive2dViewKind(views2d[0].kind);
                  st.setActive2dView(views2d[0]);
                }
              }
              if (tr.type === "tool_result" && tr.ok && tr.result?.kind === "cross_discipline_propagation" && Array.isArray(tr.result.dirty_nodes)) {
                useProjectStore.getState().setDirtyDagNodes(tr.result.dirty_nodes);
              }
              if (tr.type === "tool_result" && tr.ok && tr.result?.kind === "pipeline_stage_update") {
                const pipeRes = tr.result as unknown as {
                  ghost_preview?: Array<{ label: string; center_m: [number, number, number]; size_m: [number, number, number]; color: string }>;
                  saved?: boolean;
                  project_id?: number;
                  projectId?: number;
                };
                if (Array.isArray(pipeRes.ghost_preview)) {
                  useProjectStore.getState().setPipelineGhostBoxes(pipeRes.ghost_preview);
                }
                if (pipeRes.saved) {
                  window.dispatchEvent(new CustomEvent("geoai:pipeline-refresh"));
                  window.dispatchEvent(new CustomEvent("geoai:model-updated", { detail: { ...pipeRes, projectId: pipeRes.project_id ?? pipeRes.projectId, forceRefresh: true } }));
                }
              }
              if (tr.type === "tool_result" && tr.ok && (tr.result?.kind === "model_updated" || tr.result?.kind === "universal_structure_synthesized" || tr.result?.kind === "mega_project_composed" || tr.result?.kind === "dual_audience_steel_report" || tr.result?.kind === "dual_audience_report") && tr.result.projectId) {
                window.dispatchEvent(new CustomEvent("geoai:model-updated", { detail: { ...tr.result, forceRefresh: true } }));
                if (tr.result.kind === "universal_structure_synthesized" || tr.result.kind === "mega_project_composed" || tr.result.kind === "dual_audience_steel_report" || tr.result.kind === "dual_audience_report") {
                  window.dispatchEvent(new CustomEvent("geoai:concept-built", { detail: { ...tr.result, forceRefresh: true } }));
                  if (tr.result.kind === "mega_project_composed" && tr.result.progressiveReveal !== false && Array.isArray(tr.result.buildStages)) {
                    useProjectStore.getState().startProgressiveLayerBuild(tr.result.buildStages, tr.result.title || "Mega-Project");
                  }
                }
              }
              if (tr.type === "tool_result" && tr.ok && tr.result?.kind === "master_build_0_to_100" && tr.result.projectId) {
                window.dispatchEvent(new CustomEvent("geoai:concept-built", { detail: { projectId: tr.result.projectId, scenarioId: tr.result.scenarioId, forceRefresh: true } }));
                window.dispatchEvent(new CustomEvent("geoai:model-updated", { detail: { ...tr.result, forceRefresh: true } }));
                if (tr.result.progressiveReveal !== false) {
                  useProjectStore.getState().startProgressiveLayerBuild(tr.result.buildStages, tr.result.structureLabel);
                }
              }
              if (tr.type === "tool_result" && tr.ok && tr.result?.kind === "cad2d_ghost_proposal") {
                dispatchCad2dGhostProposal(tr.result, task.id);
              }
              if (tr.type === "tool_result" && tr.ok && tr.result && (tr.result.draft || tr.result.draftId)) {
                applyDraftStagedPayload(tr.result);
              }
              if (tr.type === "draft_staged" && (tr.draft || tr.draftId || tr.reviewPackage)) {
                applyDraftStagedPayload(tr);
              }
              if (tr.type === "draft_conflicts" && Array.isArray(tr.conflicts)) {
                setConflicts(tr.conflicts);
                setReviewDrawerOpen(true);
              }
              if (tr.type === "review_package_ready" && tr.reviewPackage) {
                setActiveReviewPackage(tr.reviewPackage);
                setReviewDrawerOpen(true);
              }
            }
            void runWorkspace(task.events.filter(e=>e.type==="tool_result"&&e.ok&&e.result?.kind==="workspace_action").map(e=>e.result as WorkspaceCommand),task.id);
          }
          else { setError(task.error || "The response did not finish. Check history before trying again."); setRetryAvailable(true); }
        } else {
          if (event.type === "tool_result" && event.ok && event.result?.kind === "position_preview") setPreviewPending(true);
          if (event.type === "tool_result" && event.ok && event.result?.kind === "cad2d_ghost_proposal") {
            dispatchCad2dGhostProposal(event.result);
          }
          if (event.type === "tool_result" && event.ok && event.result && (event.result.draft || event.result.draftId)) {
            applyDraftStagedPayload(event.result);
          }
          if (event.type === "draft_staged" && (event.draft || event.draftId || event.reviewPackage)) {
            applyDraftStagedPayload(event);
          }
          if (event.type === "draft_conflicts" && Array.isArray(event.conflicts)) {
            setConflicts(event.conflicts);
            setReviewDrawerOpen(true);
          }
          if (event.type === "review_package_ready" && event.reviewPackage) {
            setActiveReviewPackage(event.reviewPackage);
            setReviewDrawerOpen(true);
          }
          if (event.type === "turn_status_update" && event.message) {
            setActionStatus(event.message);
          }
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
      }, reqController.signal);
    } catch (e) { if (activeScope.current === scope) {
      const isAbortError =
        (e instanceof DOMException && e.name === "AbortError") ||
        (e instanceof Error && (e.name === "AbortError" || /\baborted\b/i.test(e.message)));
      const wasAborted =
        abortRequestedRef.current ||
        reqController.signal.aborted ||
        Boolean(controller.current?.signal.aborted) ||
        isAbortError;
      if (wasAborted) {
        setStopped(true);
      }
      setError(
        wasAborted
          ? "Response stopped or timed out. Usage may be unknown and remains reserved. Refresh history or Retry manually; no automatic request is sent."
          : e instanceof Error
            ? e.message
            : "Inference failed. Retry manually.",
      );
      if (e instanceof AssistantRequestError && e.availability) {
        const hardLock =
          e.availability === "RATE_LIMITED" ||
          e.availability === "AWAITING_SPENDING_APPROVAL" ||
          e.code === "ACCOUNTING_REVIEW_REQUIRED" ||
          e.code === "CONFIGURATION_REQUIRED";
        if (hardLock) {
          setStatus(old => ({ ...old, enabled: false, state: e.availability, code: e.code, message: e.message }));
        }
      }
    } }
    finally { clearTimeout(idleTimeout); clearTimeout(maxTimeout); sending.current = false; setBusy(false); setAssistantStreaming(false); }
  };
  const triggerAutonomousFix = (fixPrompt: string) => {
    setAutonomousMode(true);
    if (!busy && !sending.current && !workspaceProgress && canSendAssistant(status)) {
      void request(false, fixPrompt, { autonomousOverride: true });
    } else {
      setInput(fixPrompt);
      inputRef.current?.focus();
    }
  };
  const navigate = async (result: ToolResult) => {
    let projectName = result.projectName;
    const allowed = new Set([
      "/dashboard",
      "/diagnostics",
      "/settings",
      ...(projectId
        ? [
            ...["workspace", "estimate", "report", "cost", "scenarios", "timeline"].map(
              (s) => `/projects/${projectId}/${s}`,
            ),
            ...["architecture", "structural", "mepf", "civil"].map(
              (studio) => `/projects/${projectId}/studios/${studio}`,
            ),
          ]
        : []),
    ]);
    const target = result.href?.match(
      /^\/projects\/(\d+)\/(?:workspace|estimate|report|cost|scenarios|timeline|studios\/(?:architecture|structural|mepf|civil))$/,
    );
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
  const tool = (
    event: AssistantEvent,
    key: number | string,
    opts?: { superseded?: boolean; hideVerificationCard?: boolean; taskId?: string; taskFailed?: boolean },
  ) => {
    const result = event.result, identity = `${key}:${result?.projectId}:${result?.revisionId}:${result?.componentId}`;
    if (result?.kind === "review_proposal" && !result.clarificationRequired) {
      return (
        <ProposalReview
          key={result.proposalId || String(key)}
          result={result}
          context={context}
          busy={busy}
          superseded={opts?.superseded}
          hideVerificationCard={opts?.hideVerificationCard}
          taskFailed={opts?.taskFailed}
          onExportDossier={() => downloadEngineeringDossier({ projectId, tasks })}
          onRequestFix={triggerAutonomousFix}
          onApproved={(accepted) => {
            const rev = accepted.revisionId ?? accepted.modelRevisionId;
            if (opts?.taskId && typeof rev === "number") {
              setApprovedRevisionsByTask((prev) => ({ ...prev, [opts.taskId!]: rev }));
            }
          }}
        />
      );
    }
    if (event.ok && (result?.kind === "universal_structure_synthesized" || result?.kind === "mega_project_composed")) {
      return <StructureAppliedCard key={key} outcome={result} />;
    }
    const dismissed = cancelled.includes(identity);
    const receipt=result?.kind==='workspace_action'?result as WorkspaceCommand:null;
    const receiptOutcome=receipt?workspaceOutcomes[`${String(key).split(':')[0]}:${receipt.actionId}`]:undefined;
    const primitive=receipt&&isPrimitive(receipt),state=receipt?primitiveStates[receipt.actionId]:undefined;
    const activePreview=state?.phase==='preview_pending'&&currentPrimitive?.actionId===state.actionId&&receipt?.projectId===projectId&&receipt?.revisionId===editorContext.revision_id;
    const math = result?.computedEngineeringMath;
    const audit = result?.engineeringAudit;
    return <div key={key} className="assistant-action">
      <p className="font-medium">{primitive ? (state&&(state.phase!=='preview_pending'||activePreview)?state.message:receiptOutcome?.ok===false?`Rejected or stale · ${receiptOutcome.message}`:'Historical preview record · no active Apply approval. Review current status in the editor.') : receipt ? receiptOutcome?.message || "Workspace action prepared; waiting for frontend confirmation." : !event.ok ? "Action could not be completed" : result?.kind === "cad2d_ghost_proposal" ? `2D CAD ghost proposal ready (${Array.isArray(result.proposedOps) ? result.proposedOps.length : 0} ops · unsaved canvas preserved)` : result?.kind === "studio_switch" ? `Switched active studio to ${result.studio_id || "selected"}` : result?.kind === "studio_2d_sheet" ? `Generated 2D ${result.view?.title || result.studio_id || "studio"} sheet` : result?.kind === "cross_discipline_propagation" ? `Propagated DAG mutation (${result.dirty_nodes?.length ?? 0} affected nodes)` : (result?.kind === "dual_audience_steel_report" || result?.kind === "dual_audience_report") ? `${result.title || "Studio design"} verified & saved` : result?.kind === "design_generation" ? `3D ${result.structureType || "concept"} generation started` : result?.kind === "model_updated" ? `${event.name === "patch_selected_zone" ? "Surgically updated zone" : event.name === "add_local_civil_feature" ? `Added ${(result.featureType || "civil feature").replaceAll("_", " ")}` : event.name === "edit_3d_model" ? "Edited 3D model" : "3D model updated"}${result.revisionNumber ? ` (revision ${result.revisionNumber})` : ""}` : result?.kind === "navigation" ? `Ready to open ${result.projectName || result.destination}` : result?.kind === "position_preview" ? dismissed ? "Preview cancelled" : "Position preview ready · not applied or saved" : formatToolBadgeLabel(event.name)}</p>
      {event.ok && result?.kind === "cad2d_ghost_proposal" && (
        <div className="assistant-metric-strip">
          <span className="assistant-metric-pill">2D Ghost Overlay</span>
          {result.dirtyWorkspaceDetected && <span className="assistant-metric-pill">Unsaved 2D preserved</span>}
          <button
            type="button"
            className="assistant-secondary"
            onClick={() => {
              window.dispatchEvent(
                new CustomEvent("struvo:cad2d-ghost-proposal", {
                  detail: {
                    ...result,
                    proposalId: result.proposalId ?? `ghost-${String(key)}`,
                    label: result.label ?? result.title ?? "Assistant 2D CAD Proposal",
                    ops: Array.isArray(result.proposedOps) ? result.proposedOps : [],
                  },
                }),
              );
            }}
          >
            Preview on 2D Canvas
          </button>
        </div>
      )}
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
      {event.ok && result?.kind === "pipeline_stage_update" && (
        <PipelineStageCard
          payload={result as PipelineStageCardPayload}
          onSendPrompt={(promptText) => {
            setInput(promptText);
            inputRef.current?.focus();
          }}
        />
      )}
      {event.ok && (result?.kind === "architectural_site_analysis" || (event.name === "analyze_site_context" && result?.architecturalAnalysis)) && (
        <ArchitecturalSiteCard
          result={result.kind === "architectural_site_analysis" ? result : { ...result, ...result.architecturalAnalysis }}
          busy={busy}
          onSelectPrompt={(promptText) => {
            setInput(promptText);
            inputRef.current?.focus();
          }}
        />
      )}
      {event.ok && result?.kind === "tradeoff_studio" && Array.isArray(result.options) && (() => {
        const toMatrixOpt = (opt: TradeoffOption): TradeoffAlternativeOption => ({
          id: opt.id,
          title: opt.title,
          archetype: opt.archetype,
          foundationType: opt.foundationType,
          siteFitScore: opt.siteFitScore,
          keySpec: opt.keySpec,
          tradeoffNote: opt.tradeoffNote,
          recommended: opt.recommended,
          costCrInr: opt.costCrInr ?? null,
          costMUsd: opt.costMUsd ?? null,
          costStatus:
            opt.costStatus === "COMPLETE"
              ? "PRICED"
              : opt.costStatus,
          unpricedItemCodes: opt.unpricedItemCodes,
          concreteM3: opt.concreteM3 ?? null,
          steelTonnes: opt.steelTonnes ?? null,
          embodiedCarbonTco2e: opt.embodiedCarbonTco2e ?? null,
          durationMonths: opt.durationMonths ?? null,
          headingCategory: opt.headingCategory,
          evidencedMeasures: opt.evidencedMeasures,
          generatePrompt: opt.generatePrompt,
        });
        const matrixOptions = (result.options as TradeoffOption[]).map(toMatrixOpt);
        const mappedGroups: Partial<Record<TradeoffHeadingKey, TradeoffAlternativeOption[]>> | undefined =
          result.multiHeadingGroups
            ? (Object.fromEntries(
                (["lowest_cost", "greater_capacity", "easier_construction"] as const)
                  .map((k) => {
                    const g = result.multiHeadingGroups?.[k];
                    if (!g) return [k, undefined];
                    const arr = Array.isArray(g) ? g : g.options;
                    return [k, arr.map(toMatrixOpt)];
                  })
                  .filter(([, v]) => Array.isArray(v)),
              ) as Partial<Record<TradeoffHeadingKey, TradeoffAlternativeOption[]>>)
            : undefined;
        return (
          <AlternativesComparisonMatrix
            options={matrixOptions}
            rejectedOptions={result.rejectedOptions}
            noOptionImprovesBaseline={Boolean(result.noOptionImprovesBaseline)}
            multiHeadingGroups={mappedGroups}
            onSelectOption={(opt) => {
              if (opt.generatePrompt) {
                setInput(opt.generatePrompt);
                inputRef.current?.focus();
              }
            }}
          />
        );
      })()}
      {event.ok &&
        (result?.kind === "engineering_clarification" ||
          (Boolean((result as Record<string, unknown> | undefined)?.clarificationRequired) &&
            Array.isArray((result as Record<string, unknown> | undefined)?.questions))) && (() => {
          const clar = result as unknown as EngineeringClarificationArtifact;
          const clarKey = clar.clarificationId || `${String(key)}:clar`;
          const savedClar = clarificationAnswers[clarKey];
          return (
            <EngineeringClarificationCard
              clarification={clar}
              disabled={busy}
              initialSelections={savedClar?.selections}
              initialNote={savedClar?.customNote}
              initialSubmitted={savedClar?.submitted}
              turnFailed={Boolean(opts?.taskFailed || (opts?.taskId === undefined && error))}
              onAnswersChange={(st) => {
                setClarificationAnswers((prev) => ({ ...prev, [clarKey]: st }));
              }}
              onSubmitAnswers={(replyPrompt) => {
                if (!busy && !sending.current && canSendAssistant(status)) {
                  void request(false, replyPrompt);
                } else {
                  setInput(replyPrompt);
                  inputRef.current?.focus();
                }
              }}
            />
          );
        })()}
      {event.ok && result?.kind === "engineering_plan" && (
        <EngineeringPlanCard
          plan={result as unknown as EngineeringPlanArtifact}
          disabled={busy}
          onApprove={(approvePrompt) => {
            if (!busy && !sending.current && canSendAssistant(status)) {
              void request(false, approvePrompt);
            } else {
              setInput(approvePrompt);
              inputRef.current?.focus();
            }
          }}
          onRefine={(refinePrompt) => {
            if (!busy && !sending.current && canSendAssistant(status)) {
              void request(false, refinePrompt);
            } else {
              setInput(refinePrompt);
              inputRef.current?.focus();
            }
          }}
        />
      )}
      {event.ok && result?.kind === "master_build_0_to_100" && Array.isArray(result.buildStages) && (
        <div className="mt-2 space-y-2 rounded-xl border border-primary/25 bg-primary/[0.03] p-2.5 text-xs" aria-label="0 to 100 percent progressive BIM build">
          <div className="flex flex-wrap items-center justify-between gap-1.5">
            <div className="min-w-0">
              <div className="font-semibold text-foreground truncate">{result.structureLabel || "Master Structure"}</div>
              <div className="text-[10px] text-muted-foreground">{result.masterStructureId} · {result.categoryTitle} · {result.componentCount} components</div>
            </div>
            <div className="flex items-center gap-1">
              <button
                type="button"
                className="rounded-md border border-primary/30 bg-primary/10 px-2 py-1 text-[10px] font-semibold text-primary hover:bg-primary/20"
                onClick={() => startProgressiveLayerBuild(result.buildStages, result.structureLabel)}
              >
                Replay 0→100%
              </button>
              <button
                type="button"
                className="rounded-md border border-border bg-white px-2 py-1 text-[10px] font-medium text-foreground hover:bg-muted dark:bg-[#25272B]"
                onClick={() => clearProgressiveBuild()}
              >
                Full 100%
              </button>
            </div>
          </div>
          <ol className="space-y-1">
            {result.buildStages.map((stage) => {
              const isSelected = simMode === "4d" && constructionPhaseIndex === stage.stage_index;
              const isDone = simMode !== "4d" || constructionPhaseIndex >= stage.stage_index;
              return (
                <li key={stage.stage_index}>
                  <button
                    type="button"
                    onClick={() => {
                      setSimMode("4d");
                      setIsPlaying4D(false);
                      setConstructionPhaseIndex(stage.stage_index);
                    }}
                    className={`flex w-full items-start justify-between gap-2 rounded-lg border px-2 py-1.5 text-left transition ${isSelected ? "border-primary bg-primary/10" : isDone ? "border-border bg-white/90 hover:border-primary/40 dark:bg-[#25272B]/90" : "border-border/60 bg-muted/40 opacity-75 hover:opacity-100"}`}
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5">
                        <span className="inline-block rounded bg-primary/15 px-1.5 py-0.5 font-mono text-[10px] font-bold text-primary">{stage.progress_pct}%</span>
                        <span className="truncate font-semibold text-foreground">{stage.title}</span>
                      </div>
                      <p className="mt-0.5 line-clamp-1 text-[10px] text-muted-foreground">{stage.engineering_focus}</p>
                    </div>
                    <div className="shrink-0 text-right">
                      <div className="font-mono text-[10px] font-semibold text-foreground">{stage.lod_range}</div>
                      <div className="text-[10px] text-muted-foreground">{stage.component_count} parts</div>
                    </div>
                  </button>
                </li>
              );
            })}
          </ol>
          {result.boqSummary && (
            <div className="assistant-metric-strip">
              <span className="assistant-metric-pill">{result.jurisdiction || "IN"} Codes</span>
              <span className="assistant-metric-pill">{result.boqSummary.totalVolumeM3 ?? 0} m³</span>
              <span className="assistant-metric-pill">{result.boqSummary.totalMassTons ?? 0} t</span>
              <span className="assistant-metric-pill">{result.boqSummary.currency} {Math.round(result.boqSummary.estimatedCostLocal ?? 0).toLocaleString()}</span>
            </div>
          )}
          {Array.isArray(result.engineeringReview?.missingInputs) && result.engineeringReview!.missingInputs.length > 0 && (
            <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 px-2 py-1.5 text-[10px] text-amber-900 dark:text-[#FDE68A]">
              <strong>Provisional brief inputs needed:</strong> {result.engineeringReview!.missingInputs.map((m) => m.field).join(", ")}
            </div>
          )}
        </div>
      )}
      {result?.kind === "design_generation" && result.projectId && !isProjectStudioOrWorkspacePath(path, result.projectId) && (
        <button
          className="assistant-secondary"
          onClick={() =>
            router.push(
              result.studio_id || routeStudioMatch
                ? `/projects/${result.projectId}/studios/${result.studio_id ?? activeStudio}`
                : `/projects/${result.projectId}/workspace`,
            )
          }
        >
          {result.studio_id || routeStudioMatch ? "Open Studio" : "Open Workspace"}
        </button>
      )}
      {primitive&&<p className="text-xs text-muted-foreground">{activePreview?'Apply is available only in the current editor review after rendering.':'History is evidence of an earlier proposal; it cannot apply or save geometry.'}</p>}
      {event.routing_error ? (
        <GenerationIssueCard
          issue={event.routing_error}
          onSelect={(id) => {
            setInput(`Generate structure ${id}`);
            inputRef.current?.focus();
          }}
        />
      ) : event.error && <p>{event.error}</p>}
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
  const latestProposalScope = useMemo(() => {
    if (events.some((e) => e.type === "tool_result" && e.result?.kind === "review_proposal")) {
      return "active";
    }
    for (let i = tasks.length - 1; i >= 0; i -= 1) {
      if (tasks[i].events.some((e) => e.type === "tool_result" && e.result?.kind === "review_proposal")) {
        return tasks[i].id;
      }
    }
    return null;
  }, [tasks, events]);

  const activeDrawingRef = useMemo(() => {
    const extractFromEvents = (evList: AssistantEvent[]): string | null => {
      for (let i = evList.length - 1; i >= 0; i -= 1) {
        const ev = evList[i];
        if (ev.type === "drawing_brief" && ev.brief && typeof ev.brief === "object") {
          const b = ev.brief as Record<string, unknown>;
          const label = String(b.source_filename || b.title || "").trim();
          if (label) return label;
        }
        if (ev.type === "tool_result" && ev.ok && ev.name === "record_drawing_brief" && ev.result) {
          const b = (ev.result.brief && typeof ev.result.brief === "object" ? ev.result.brief : ev.result) as Record<string, unknown>;
          const label = String(b.source_filename || b.title || "").trim();
          if (label) return label;
        }
      }
      return null;
    };
    const fromActive = extractFromEvents(events);
    if (fromActive) return fromActive;
    for (let i = tasks.length - 1; i >= 0; i -= 1) {
      const fromTaskEvents = extractFromEvents(tasks[i].events);
      if (fromTaskEvents) return fromTaskEvents;
      const imgName = tasks[i].request.attached_image_name?.trim();
      if (imgName) return imgName;
    }
    return null;
  }, [tasks, events]);

  const response = (items: AssistantEvent[], reply = "", scope = "active", taskFailed = false) => {
    const rawText = items.filter(e => e.type === "delta").map(e => e.text || "").join("") || reply;
    const text = rawText.replace(/<tool_call>[\s\S]*?(?:<\/tool_call>|$)/g, "").trim();
    const thinkingText = items.filter(e => e.type === "thinking").map(e => e.text || "").join("").trim();
    const roundNotes = items
      .filter(e => e.type === "round_note" && typeof e.text === "string" && e.text.trim().length > 0)
      .map(e => ({ text: e.text!.trim(), round: e.round }));
    const progressSteps = items.filter(e => e.type === "progress" && /\[\d+%\]/.test(e.text || "")).map(e => e.text || "");
    const planSteps = [
      ...items
        .filter(e => e.type === "plan")
        .flatMap(e => (e.steps || []).map(s => (typeof s === "string" ? s : s.title))),
      ...progressSteps,
    ];
    const latestStepPlan = [...items].reverse().find(e => e.type === "step_plan" && Array.isArray(e.steps) && e.steps.length > 0);
    const structuredStepPlan: StepPlanItem[] = latestStepPlan?.steps
      ? latestStepPlan.steps.filter((s): s is StepPlanItem => typeof s !== "string" && typeof s.title === "string")
      : [];
    const mergedSteps: StepPlanItem[] = structuredStepPlan.length > 0
      ? structuredStepPlan
      : planSteps.map((title, idx) => ({ id: `plan-${idx}`, title, status: scope === "active" && busy ? "in_progress" : "done" }));

    const toolResults = items.filter(e => e.type === "tool_result");

    // Resolve ONE canonical VerificationSummaryCard per turn:
    // Prefer the latest review_proposal.verificationReport, else the latest ok simulate_universal_blueprint / verification_report.
    let canonicalReport: UniversalVerificationReport | null = null;
    for (let i = toolResults.length - 1; i >= 0; i -= 1) {
      const r = toolResults[i].result;
      if (toolResults[i].ok && r?.kind === "review_proposal" && r.verificationReport) {
        canonicalReport = r.verificationReport;
        break;
      }
    }
    if (!canonicalReport) {
      for (let i = toolResults.length - 1; i >= 0; i -= 1) {
        const r = toolResults[i].result;
        if (toolResults[i].ok && r?.kind === "universal_blueprint_simulation") {
          canonicalReport = r as unknown as UniversalVerificationReport;
          break;
        }
      }
    }
    if (!canonicalReport) {
      const vrEvent = [...items].reverse().find(e => e.type === "verification_report" && e.report);
      if (vrEvent?.report) canonicalReport = vrEvent.report;
    }

    let canonicalDualReport: DualAudienceReport | null = null;
    for (let i = toolResults.length - 1; i >= 0; i -= 1) {
      const r = toolResults[i].result as Record<string, unknown> | undefined;
      if (toolResults[i].ok && r) {
        if (r.dualAudienceReport && typeof r.dualAudienceReport === "object") {
          canonicalDualReport = r.dualAudienceReport as DualAudienceReport;
          break;
        }
        if (
          (r.kind === "dual_audience_report" ||
            r.kind === "dual_audience_steel_report" ||
            r.ownerSummary ||
            r.owner_summary) &&
          (r.ownerSummary || r.owner_summary)
        ) {
          canonicalDualReport = r as unknown as DualAudienceReport;
          break;
        }
      }
    }
    if (!canonicalDualReport) {
      const dualEv = [...items].reverse().find(
        (e) => e.type === "dual_audience_report" && (e.dualAudienceReport || e.report),
      );
      if (dualEv) {
        canonicalDualReport =
          dualEv.dualAudienceReport || (dualEv.report as unknown as DualAudienceReport | undefined) || null;
      }
    }

    const lastProposalIdxInTurn = (() => {
      for (let i = toolResults.length - 1; i >= 0; i -= 1) {
        if (toolResults[i].result?.kind === "review_proposal") return i;
      }
      return -1;
    })();
    const directClarifications = items.filter(
      (e) => e.type === "engineering_clarification" && e.clarification,
    );
    const hasToolClarification = toolResults.some(
      (e) => e.ok && (e.result?.kind === "engineering_clarification" || Boolean((e.result as Record<string, unknown> | undefined)?.clarificationRequired)),
    );
    const renderDirectClarifications = () =>
      !hasToolClarification
        ? directClarifications.map((ev, cIdx) => {
            const clar = ev.clarification!;
            const clarKey = ev.clarification_id || clar.clarificationId || `${scope}:direct-clar:${cIdx}`;
            const savedClar = clarificationAnswers[clarKey];
            return (
              <EngineeringClarificationCard
                key={clarKey}
                clarification={clar}
                disabled={busy}
                initialSelections={savedClar?.selections}
                initialNote={savedClar?.customNote}
                initialSubmitted={savedClar?.submitted}
                turnFailed={Boolean(taskFailed || (scope === "active" && error))}
                onAnswersChange={(st) => {
                  setClarificationAnswers((prev) => ({ ...prev, [clarKey]: st }));
                }}
                onSubmitAnswers={(replyPrompt) => {
                  if (!busy && !sending.current && canSendAssistant(status)) {
                    void request(false, replyPrompt);
                  } else {
                    setInput(replyPrompt);
                    inputRef.current?.focus();
                  }
                }}
              />
            );
          })
        : null;

    const succeededTools = new Set(toolResults.filter(e => e.ok && e.name).map(e => e.name as string));
    const isTransientSelfCorrection = (ev: AssistantEvent) =>
      !ev.ok && !!ev.name && SELF_CORRECTABLE_TOOLS.has(ev.name) && succeededTools.has(ev.name);
    const simEventsCount = toolResults.filter(e => e.name === "simulate_universal_blueprint").length;
    const autonomousTrace = parseAutonomousEvents(items, scope === "active" && busy);

    const useUnifiedWorkflowTrace =
      mergedSteps.length > 0 ||
      roundNotes.length > 0 ||
      thinkingText.length > 0 ||
      simEventsCount > 0;

    if (useUnifiedWorkflowTrace) {
      const traceToolEvents: AssistantEvent[] = [];
      const promotedSiteCards: AssistantEvent[] = [];
      const visibleActionEvents: Array<{ ev: AssistantEvent; idx: number }> = [];

      toolResults.forEach((ev, idx) => {
        const isPassive = PASSIVE_READ_TOOLS.has(ev.name || "") && ev.result?.kind !== "review_proposal";
        const isSim = ev.name === "simulate_universal_blueprint";
        const isTransient = isTransientSelfCorrection(ev);
        if (isPassive || isSim || isTransient) {
          traceToolEvents.push(ev);
          if (
            ev.ok &&
            (ev.result?.kind === "architectural_site_analysis" ||
              (ev.name === "analyze_site_context" && Boolean(ev.result?.architecturalAnalysis)))
          ) {
            promotedSiteCards.push(ev);
          }
        } else {
          visibleActionEvents.push({ ev, idx });
        }
      });

      const nonProposalActions = visibleActionEvents.filter(({ ev }) => ev.result?.kind !== "review_proposal");
      const proposalActions = visibleActionEvents.filter(({ ev }) => ev.result?.kind === "review_proposal");

      return (
        <>
          <AutonomousAgentPanel
            trace={autonomousTrace}
            onOpenProject={(pid, href) => router.push(href || `/projects/${pid}/workspace`)}
            onFixFindings={triggerAutonomousFix}
          />
          <WorkflowTracePanel
            steps={mergedSteps}
            toolEvents={traceToolEvents}
            roundNotes={roundNotes}
            thinkingText={thinkingText}
            round={latestStepPlan?.round}
            maxRounds={latestStepPlan?.maxRounds}
            active={scope === "active" && busy}
          />
          {text && <AssistantMarkdown text={text} highlightQuery={normalizedChatQuery} />}
          {promotedSiteCards.map((ev, pIdx) => (
            <ArchitecturalSiteCard
              key={`${scope}:prom:${pIdx}`}
              result={ev.result?.kind === "architectural_site_analysis" ? ev.result : { ...ev.result, ...ev.result?.architecturalAnalysis }}
              busy={busy}
              onSelectPrompt={(promptText) => {
                setInput(promptText);
                inputRef.current?.focus();
              }}
            />
          ))}
          {nonProposalActions.map(({ ev, idx }) =>
            tool(ev, `${scope}:${idx}`, { taskId: scope === "active" ? undefined : scope, taskFailed }),
          )}
          {renderDirectClarifications()}
          {canonicalReport && (
            <VerificationSummaryCard
              report={canonicalReport}
              onExportDossier={() => downloadEngineeringDossier({ projectId, tasks })}
              onRequestFix={triggerAutonomousFix}
            />
          )}
          {canonicalDualReport && (
            <DualAudienceSteelCard
              report={canonicalDualReport}
              onExportDossier={() => downloadEngineeringDossier({ projectId, tasks })}
            />
          )}
          {proposalActions.map(({ ev, idx }) => {
            const r = ev.result;
            const supersededByNewerProposal =
              (latestProposalScope !== null && scope !== latestProposalScope) ||
              idx !== lastProposalIdxInTurn;
            const supersededBySavedRevision =
              r?.requestRevisionId != null &&
              context.revision_id != null &&
              r.requestRevisionId < context.revision_id;
            return tool(ev, `${scope}:${idx}`, {
              superseded: supersededByNewerProposal || supersededBySavedRevision,
              hideVerificationCard: Boolean(canonicalReport),
              taskId: scope === "active" ? undefined : scope,
              taskFailed,
            });
          })}
        </>
      );
    }

    return <>
      <AutonomousAgentPanel
        trace={autonomousTrace}
        onOpenProject={(pid, href) => router.push(href || `/projects/${pid}/workspace`)}
        onFixFindings={triggerAutonomousFix}
      />
      {text && <AssistantMarkdown text={text} highlightQuery={normalizedChatQuery} />}
      {segmentToolEvents(toolResults).map((seg) =>
        seg.kind === "group" ? (
          <div key={`${scope}:grp:${seg.startIndex}`}>
            <ToolActivityGroup events={seg.events} selfCorrected={seg.selfCorrected} />
            {seg.promoted.map((ev, pIdx) => (
              <ArchitecturalSiteCard
                key={`${scope}:prom:${seg.startIndex}:${pIdx}`}
                result={ev.result?.kind === "architectural_site_analysis" ? ev.result : { ...ev.result, ...ev.result?.architecturalAnalysis }}
                busy={busy}
                onSelectPrompt={(promptText) => {
                  setInput(promptText);
                  inputRef.current?.focus();
                }}
              />
            ))}
          </div>
        ) : (
          tool(seg.event, `${scope}:${seg.index}`, {
            superseded:
              seg.event.result?.kind === "review_proposal" &&
              ((latestProposalScope !== null && scope !== latestProposalScope) ||
                seg.index !== lastProposalIdxInTurn ||
                (seg.event.result.requestRevisionId != null &&
                  context.revision_id != null &&
                  seg.event.result.requestRevisionId < context.revision_id)),
            hideVerificationCard: false,
            taskId: scope === "active" ? undefined : scope,
            taskFailed,
          })
        ),
      )}
      {canonicalDualReport && (
        <DualAudienceSteelCard
          report={canonicalDualReport}
          onExportDossier={() => downloadEngineeringDossier({ projectId, tasks })}
        />
      )}
      {renderDirectClarifications()}
    </>;
  };
  const latestStepPlanActive = [...events].reverse().find(e => e.type === "step_plan");
  const activeRoundTag = busy && typeof latestStepPlanActive?.round === "number"
    ? `R${latestStepPlanActive.round}/${latestStepPlanActive.maxRounds ?? 12}`
    : null;
  const slashMatches = useMemo(() => {
    if (busy) return [];
    const matches = filterSlashCommands(input);
    return advancedSettingsOpen
      ? matches
      : matches.filter((cmd) => !RAW_TECHNICAL_SLASH_COMMANDS.has(cmd.command));
  }, [busy, input, advancedSettingsOpen]);
  const starterPrompts = useMemo(
    () => getStudioStarterPrompts(activeStudio, activeStage, openClashes, staleDependencies.length),
    [activeStudio, activeStage, openClashes, staleDependencies.length],
  );
  const advancedShortcutCommands = useMemo(
    () => filterSlashCommands("/").filter((cmd) => RAW_TECHNICAL_SLASH_COMMANDS.has(cmd.command)),
    [],
  );
  const startNewThread = () => {
    setThreadId(`thread-${crypto.randomUUID().slice(0, 12)}`);
    setTasks([]);
    setEvents([]);
    setOutgoing(null);
    setError(null);
    setAttachedImage(null);
    setAttachedFile(null);
    setIngestedAttachments([]);
    setDismissedDrawingRef(null);
    setApprovedRevisionsByTask({});
    setThreadsMenuOpen(false);
    setActionStatus("Started a new conversation thread. Previous threads remain saved.");
    inputRef.current?.focus();
  };
  const archiveThreadItem = async (targetTid: string) => {
    if (!projectId) return;
    try {
      await api.post(`/api/assistant/threads/${encodeURIComponent(targetTid)}/archive?project_id=${projectId}`, {});
      const updated = threads.filter((t) => t.thread_id !== targetTid);
      setThreads(updated);
      if (threadId === targetTid || (!threadId && updated.length === 0)) {
        startNewThread();
      }
    } catch {
      setError("Could not archive thread.");
    }
  };
  const executeSlashCommand = (cmd: SlashCommandItem) => {
    setInput("");
    setSlashIndex(0);
    if (cmd.command === "/heatmap") {
      const st = useProjectStore.getState();
      st.setUtilizationHeatmapEnabled(!st.utilizationHeatmapEnabled);
      setActionStatus(!st.utilizationHeatmapEnabled ? "Enabled 3D FEA DCR Heatmap (display only)." : "Disabled 3D FEA DCR Heatmap.");
    } else if (cmd.command === "/autonomous") {
      setAutonomousMode((prev) => {
        const next = !prev;
        setActionStatus(next ? "Enabled Autonomous multi-step & self-fix mode." : "Switched to standard assisted mode.");
        return next;
      });
    } else if (cmd.command === "/export") {
      downloadEngineeringDossier({ projectId, tasks });
      setActionStatus("Downloaded Engineering Dossier (.md).");
    } else if (cmd.command === "/new") {
      startNewThread();
    } else if (cmd.template) {
      setInput(cmd.template);
    }
    inputRef.current?.focus();
  };
  const normalizedChatQuery = chatSearchQuery.trim().toLowerCase();
  const filteredTasks = useMemo(() => {
    return tasks.filter((task) => {
      if (chatFilter === "plans") {
        const hasPlan = task.events.some(
          (e) =>
            e.type === "engineering_plan" ||
            e.result?.kind === "engineering_plan" ||
            e.type === "engineering_clarification" ||
            e.result?.kind === "engineering_clarification",
        );
        if (!hasPlan && !/plan/i.test(task.request.message)) return false;
      } else if (chatFilter === "fea_qa") {
        const hasFea = task.events.some(
          (e) =>
            e.type === "verification_report" ||
            e.type === "validation_finding" ||
            ["simulate_universal_blueprint", "run_bim_qa_gate", "audit_bim_coordination", "evaluate_cde_status", "validate_ifc_ids"].includes(
              e.name || "",
            ),
        );
        if (!hasFea) return false;
      } else if (chatFilter === "proposals") {
        const hasProp = task.events.some(
          (e) =>
            e.result?.kind === "review_proposal" ||
            e.result?.kind === "universal_structure_synthesized" ||
            e.result?.kind === "mega_project_composed",
        );
        if (!hasProp) return false;
      } else if (chatFilter === "errors") {
        const hasErr = task.status !== "SUCCEEDED" || task.events.some((e) => e.type === "tool_result" && e.ok === false);
        if (!hasErr) return false;
      }

      if (!normalizedChatQuery) return true;
      const haystackParts: string[] = [
        task.request.message || "",
        task.reply || "",
        task.error || "",
        task.model || "",
      ];
      for (const ev of task.events) {
        if (ev.name) haystackParts.push(ev.name);
        if (ev.text) haystackParts.push(ev.text);
        if (ev.error) haystackParts.push(ev.error);
        if (ev.message) haystackParts.push(ev.message);
        if (ev.result?.title) haystackParts.push(ev.result.title);
        if (ev.result?.structureLabel) haystackParts.push(ev.result.structureLabel);
      }
      return haystackParts.join(" ").toLowerCase().includes(normalizedChatQuery);
    });
  }, [tasks, chatFilter, normalizedChatQuery]);
  const isSearchFiltering = Boolean(normalizedChatQuery || chatFilter !== "all");
  const filteredThreads = useMemo(() => {
    const q = threadSearchQuery.trim().toLowerCase();
    if (!q) return threads;
    return threads.filter((t) => (t.title || "").toLowerCase().includes(q));
  }, [threads, threadSearchQuery]);
  const modelGroups = useMemo(() => {
    const all = status?.models?.length ? status.models : DEFAULT_GEMINI_MODELS;
    const recommended = all.filter((m) => m.startsWith("gemini-3"));
    const legacy = all.filter((m) => !m.startsWith("gemini-3"));
    return { all, recommended, legacy };
  }, [status?.models]);

  const latest = tasks.at(-1);
  const blocked = !canSendAssistant(status);
  const latestActionFailed=!!latest&&Object.entries(workspaceOutcomes).some(([key,value])=>key.startsWith(latest.id+':')&&!value.ok);
  const latestActionUnconfirmed=latest?.events.some(e=>e.type==='tool_result'&&e.ok&&e.result?.kind==='workspace_action'&&!workspaceOutcomes[`${latest.id}:${(e.result as WorkspaceCommand).actionId}`]);
  const phaseLabel=currentPrimitive?.projectId===projectId?({preview_pending:'Preview pending',canceled:'Canceled',applied_unsaved:'Applied but unsaved',saved:`Saved in revision ${currentPrimitive.revisionId}`,rejected_stale:'Rejected or stale'})[currentPrimitive.phase]:null;
  const errorStatusLabel = error
    ? stopped
      ? "Response stopped"
      : status?.state === "RATE_LIMITED"
        ? "Usage limit reached"
        : status?.state === "DISABLED" || /network|timed out|failed to fetch|connection|econnrefused|unavailable \(5\d\d\)/i.test(error)
          ? "Connection error"
          : "Turn failed"
    : null;
  const label = desktopProject ? "Project agent" : workspaceProgress || activityLabel(busy, events) || errorStatusLabel || phaseLabel || (previewPending ? "Waiting for your approval" : latestActionFailed ? "Action not completed" : latestActionUnconfirmed ? "Awaiting workspace confirmation" : latest?.status === "SUCCEEDED" ? "Completed" : "No task in progress");
  const statusTone = errorStatusLabel
    ? status?.state === "RATE_LIMITED" || stopped
      ? "warning"
      : "error"
    : previewPending || latestActionFailed || latestActionUnconfirmed
      ? "warning"
      : latest?.status === "SUCCEEDED"
        ? "success"
        : "idle";
  const showVisibleStatus = Boolean(
    desktopProject || busy || workspaceProgress || errorStatusLabel || previewPending || latestActionFailed || latestActionUnconfirmed,
  );
  const activeThreadTitle = useMemo(() => {
    if (desktopProject || !threadId) return "StruvoCivil Assistant";
    const match = threads.find((t) => t.thread_id === threadId);
    return match?.title?.trim() || "StruvoCivil Assistant";
  }, [desktopProject, threadId, threads]);
  const detail = status?.state === "RATE_LIMITED" ? availabilityReason(status) : error || (blocked ? availabilityReason(status) : null);
  useLayoutEffect(() => {
    const el = inputRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${el.scrollHeight}px`;
  }, [input, open, width, dockSlot]);
  const isWorkspaceRoute = Boolean(
    path && /^\/projects\/\d+\/(?:workspace|studios\/(?:architecture|structural|mepf|civil))(\/|$)/.test(path),
  );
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
    ) : !docked && !open && inspectorView !== "copilot" && <button ref={launcherRef} aria-expanded={false} aria-controls="site-assistant-panel" className="assistant-launcher fixed bottom-6 right-6 z-[95] inline-flex items-center gap-2 rounded-full border border-border bg-background/95 py-2 pl-2.5 pr-3.5 text-xs font-medium shadow-lg backdrop-blur-xl transition-colors hover:border-primary/50 hover:bg-muted/60 focus-visible:outline-1 focus-visible:outline-offset-4 focus-visible:outline-primary" onClick={() => setOpen(true)}><BrandLogo variant="icon" className="w-6 shrink-0" decorative />StruvoCivil Assistant</button>}
    {open && <aside id="site-assistant-panel" aria-label="StruvoCivil Assistant" className={`site-assistant${docked ? " site-assistant-docked" : ""}${desktopProject ? "" : " assistant-chat"}`} data-busy={busy} style={{width}} onKeyDown={event => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "f" && !desktopProject) {
        event.preventDefault();
        setChatSearchOpen(true);
        window.setTimeout(() => searchInputRef.current?.focus(), 0);
        return;
      }
      if (event.key !== "Escape" || event.defaultPrevented) return;
      event.preventDefault();
      if (lightboxImage) {
        setLightboxImage(null);
      } else if (threadsMenuOpen) {
        setThreadsMenuOpen(false);
      } else if (toolsMenuOpen) {
        setToolsMenuOpen(false);
        toolsButtonRef.current?.focus();
      } else if (advancedSettingsOpen) {
        setAdvancedSettingsOpen(false);
        advancedButtonRef.current?.focus();
      } else if (chatSearchOpen) {
        setChatSearchOpen(false);
        setChatSearchQuery("");
        setChatFilter("all");
        inputRef.current?.focus();
      } else {
        setOpen(false);
      }
    }}>
      <div role="separator" tabIndex={0} aria-label="Resize assistant" aria-orientation="vertical" aria-valuemin={360} aria-valuemax={620} aria-valuenow={width} className="assistant-resizer"
        onKeyDown={e => { if (["ArrowLeft","ArrowRight"].includes(e.key)) { e.preventDefault(); const next = Math.max(360,Math.min(620,width+(e.key === "ArrowLeft" ? 24 : -24))); persistWidth(next); } }}
        onPointerDown={e => { resizeStart.current={x:e.clientX,width}; e.currentTarget.setPointerCapture(e.pointerId); }}
        onPointerMove={e => { if (resizeStart.current) setWidth(Math.max(360,Math.min(620,resizeStart.current.width+(resizeStart.current.x-e.clientX)))); }}
        onPointerUp={() => { if (resizeStart.current) persistWidth(width); resizeStart.current=null; }} onPointerCancel={() => { resizeStart.current=null; }} />
      <header className="assistant-header">
        <div className="assistant-brand">
          <BrandLogo variant="icon" animate={busy ? "loading" : "hover"} className="w-6 shrink-0" decorative />
          <div className="min-w-0 flex items-center gap-1.5">
            <h2 className="truncate" title={activeThreadTitle}>{activeThreadTitle}</h2>
            <span className="assistant-status" aria-label="Latest task status" data-state={label} data-tone={statusTone} role="status" title={label}>
              <span aria-hidden="true" className={busy ? "assistant-dot busy" : "assistant-dot"} />
              <strong aria-label="Task status" className={showVisibleStatus ? "truncate" : "sr-only"}>{label}</strong>
            </span>
            {activeRoundTag && (
              <span className="rounded bg-primary/10 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-primary tabular-nums">
                {activeRoundTag}
              </span>
            )}
            <span className="sr-only" aria-label="AI availability">{availabilityLabel(status)}</span>
          </div>
        </div>
        <div className="assistant-header-actions">
          {activeDraft && (activeDraft.status === "ACTIVE" || activeDraft.status === "STALE" || activeDraft.status === "CONFLICT") && (
            <button
              type="button"
              data-testid="assistant-open-review-drawer"
              onClick={() => {
                setIsDraftPreviewActive(true);
                setReviewDrawerOpen(true);
              }}
              className="!w-auto !px-2 text-[11px] font-semibold text-primary"
              title="Open Draft Review Drawer"
            >
              Review Draft
            </button>
          )}
          {projectId && !desktopProject && <SavedCadInspection key={JSON.stringify(context)} context={context} inHeader />}
          {!desktopProject && (
            <>
              {projectId && (
                <button
                  type="button"
                  aria-label="Project Memory"
                  aria-expanded={memoryDrawerOpen}
                  title="View & confirm project memory"
                  className={memoryDrawerOpen ? "bg-primary/10 text-primary" : undefined}
                  onClick={() => setMemoryDrawerOpen((o) => !o)}
                >
                  <ShieldCheck size={14} />
                </button>
              )}
              <button type="button" aria-label="New chat thread" title="New chat thread (/new)" disabled={busy} onClick={startNewThread}>
                <MessageSquarePlus size={14} />
              </button>
              {projectId && (
                <div ref={threadsMenuRef} className="relative">
                  <button type="button" aria-label="Conversation threads" aria-expanded={threadsMenuOpen} title="History & export" onClick={() => setThreadsMenuOpen((o) => !o)}>
                    <History size={14} />
                  </button>
                  {threadsMenuOpen && (
                    <div className="assistant-threads-menu" role="menu" aria-label="Project conversation threads">
                      <div className="mb-1.5 flex items-center justify-between gap-2 px-2 py-1 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
                        <span>Threads ({threads.length})</span>
                        <div className="flex items-center gap-2">
                          <button
                            type="button"
                            aria-label="Export engineering dossier"
                            title="Export engineering dossier (.md)"
                            disabled={!tasks.length}
                            className="!w-auto !h-auto !min-h-0 inline-flex items-center gap-1 text-[10px] text-foreground hover:text-primary disabled:opacity-40"
                            onClick={() => {
                              downloadEngineeringDossier({ projectId, tasks });
                              setThreadsMenuOpen(false);
                            }}
                          >
                            <Download size={11} />
                            <span>Export</span>
                          </button>
                          <button type="button" className="!w-auto !h-auto !min-h-0 text-primary hover:underline" onClick={startNewThread}>+ New</button>
                        </div>
                      </div>
                      {threads.length > 0 && (
                        <div className="mb-1.5 px-1">
                          <div className="flex items-center gap-1.5 rounded-lg border border-border bg-muted/40 px-2 py-1">
                            <Search size={11} className="shrink-0 text-muted-foreground" aria-hidden="true" />
                            <input
                              type="search"
                              aria-label="Search conversation threads"
                              placeholder="Filter threads…"
                              value={threadSearchQuery}
                              onChange={(e) => setThreadSearchQuery(e.target.value)}
                              className="w-full bg-transparent text-[11px] text-foreground placeholder:text-muted-foreground focus:outline-none"
                            />
                          </div>
                        </div>
                      )}
                      {threads.length === 0 ? (
                        <p className="px-2 py-2 text-[11px] text-muted-foreground">No saved threads yet on this project.</p>
                      ) : filteredThreads.length === 0 ? (
                        <p className="px-2 py-2 text-[11px] text-muted-foreground">No threads match &ldquo;{threadSearchQuery}&rdquo;.</p>
                      ) : (
                        <div className="space-y-1">
                          {filteredThreads.map((th) => {
                            const isCurrent = (threadId && th.thread_id === threadId) || (!threadId && threads[0]?.thread_id === th.thread_id);
                            return (
                              <div key={th.thread_id} className={`flex items-center justify-between gap-1 rounded-lg px-2 py-1.5 text-[11px] ${isCurrent ? "bg-primary/10 text-primary" : "hover:bg-muted"}`}>
                                <button
                                  type="button"
                                  className="!w-full !h-auto !min-h-0 !justify-start !text-left flex-1 truncate font-medium"
                                  onClick={() => {
                                    setThreadId(th.thread_id);
                                    setThreadsMenuOpen(false);
                                    setThreadSearchQuery("");
                                  }}
                                >
                                  <span className="block truncate">{th.title}</span>
                                  <span className="block text-[9.5px] font-normal text-muted-foreground">
                                    {th.turn_count} turn{th.turn_count === 1 ? "" : "s"}{th.has_plan ? " · Plan" : ""}{th.has_verification ? " · FEA" : ""}
                                  </span>
                                </button>
                                <button
                                  type="button"
                                  aria-label={`Archive thread ${th.title}`}
                                  title="Hide thread (keeps accounting history)"
                                  className="!w-6 !h-6 !min-h-0 shrink-0 text-muted-foreground hover:text-destructive"
                                  onClick={() => void archiveThreadItem(th.thread_id)}
                                >
                                  <Trash2 size={12} />
                                </button>
                              </div>
                            );
                          })}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )}
              <button
                type="button"
                aria-label="Search conversation"
                aria-expanded={chatSearchOpen}
                title="Search & filter chat (Ctrl+F)"
                className={chatSearchOpen ? "bg-primary/10 text-primary" : undefined}
                onClick={() => {
                  setChatSearchOpen((prev) => {
                    const next = !prev;
                    if (next) window.setTimeout(() => searchInputRef.current?.focus(), 0);
                    return next;
                  });
                }}
              >
                <Search size={14} />
              </button>
            </>
          )}
          <button type="button" aria-label={width > 420 ? "Compact assistant" : "Expand assistant"} title={width > 420 ? "Compact width" : "Expand width"} onClick={() => persistWidth(width > 420 ? 360 : 540)}>{width > 420 ? <Minimize2 size={14} /> : <Maximize2 size={14} />}</button>
          <span className="assistant-header-divider" aria-hidden="true" />
          <button type="button" aria-label="Close site assistant" title="Close assistant" onClick={() => setOpen(false)}><X size={15} /></button>
        </div>
      </header>
      {desktopProject && <SavedCadInspection key={JSON.stringify(context)} context={context} />}
      {desktopProject ? (
        <DesktopProjectAgent key={desktopProject} projectId={desktopProject} context={context}
          workspace={isWorkspaceRoute} onPreviewOpened={() => setOpen(false)} />
      ) : <>
      {detail && <div id="assistant-notice" className="assistant-notice flex items-center justify-between gap-2" data-tone={error ? "error" : "warning"} role={error ? "alert" : undefined}><p>{detail}</p><button type="button" className="assistant-link shrink-0" disabled={busy} onClick={() => void refreshAvailability()}>Refresh</button></div>}
      {projectId && memoryDrawerOpen && (
        <div className="px-3 pt-2">
          <ProjectMemoryDrawer
            projectId={projectId}
            open={memoryDrawerOpen}
            onClose={() => setMemoryDrawerOpen(false)}
          />
        </div>
      )}
      {chatSearchOpen && (
        <div role="search" aria-label="Search and filter chat" className="assistant-search-bar">
          <div className="assistant-search-input-wrap">
            <Search size={13} className="shrink-0 text-muted-foreground" aria-hidden="true" />
            <input
              ref={searchInputRef}
              type="search"
              aria-label="Search chat messages"
              value={chatSearchQuery}
              onChange={(e) => setChatSearchQuery(e.target.value)}
              placeholder="Search messages, tools, plans, or revisions…"
              className="assistant-search-input"
            />
            {isSearchFiltering && (
              <span className="font-mono text-[10px] tabular-nums text-muted-foreground">
                {filteredTasks.length}/{tasks.length}
              </span>
            )}
            {(chatSearchQuery || chatFilter !== "all") && (
              <button
                type="button"
                aria-label="Clear chat search"
                onClick={() => {
                  setChatSearchQuery("");
                  setChatFilter("all");
                  searchInputRef.current?.focus();
                }}
                className="!min-h-0 rounded p-0.5 text-muted-foreground hover:bg-muted hover:text-foreground"
              >
                <X size={12} />
              </button>
            )}
          </div>
          <div className="assistant-filter-chips" role="group" aria-label="Filter conversation turns">
            {([
              ["all", "All"],
              ["plans", "Plans"],
              ["fea_qa", "FEA & QA"],
              ["proposals", "Proposals"],
              ["errors", "Errors"],
            ] as const).map(([key, chipLabel]) => (
              <button
                key={key}
                type="button"
                aria-pressed={chatFilter === key}
                onClick={() => setChatFilter(key)}
                className={`assistant-filter-chip${chatFilter === key ? " is-active" : ""}`}
              >
                {chipLabel}
              </button>
            ))}
          </div>
        </div>
      )}
      <div className="assistant-transcript">
        <div ref={historyRef} role="region" tabIndex={0} aria-label="Assistant task history" aria-busy={historyLoading} className="assistant-conversation" onScroll={event => {
          const pane = event.currentTarget;
          const atBottom = pane.scrollHeight - pane.scrollTop - pane.clientHeight <= 64;
          const scrolledUp = pane.scrollTop < scrollPosition.current - 2;
          scrollPosition.current = pane.scrollTop;
          if (atBottom) {
            follow.current = true;
            setShowScrollBottom(false);
          } else if (scrolledUp || !follow.current) {
            follow.current = false;
            setShowScrollBottom(true);
          } else {
            pane.scrollTop = pane.scrollHeight;
            scrollPosition.current = pane.scrollTop;
            setShowScrollBottom(false);
          }
        }}>
          <div ref={transcriptRef} className="assistant-thread">
            {historyLoading && !tasks.length && !outgoing && <div className="assistant-history-loading" role="status"><span className="assistant-loading-icon" aria-hidden="true"/>Loading conversation…<div aria-hidden="true" className="assistant-skeleton"><i/><i/><i/></div></div>}
            {!historyLoading && !tasks.length && !outgoing && <div className="assistant-empty">
              <BrandLogo variant="icon" animate="enter" className="assistant-empty-logo" decorative />
              <h3>What are you working on?</h3>
              <p className="mt-1 text-[11.5px] text-muted-foreground">
                {STUDIO_LABELS[activeStudio]} · {STAGE_LABELS[activeStage]}
                {workingRevision != null ? ` · Draft v${workingRevision}` : ""}
              </p>
              {(openClashes > 0 || staleDependencies.length > 0) && (
                <div className="mt-2 flex flex-wrap justify-center gap-1.5 text-[10.5px]">
                  {openClashes > 0 && (
                    <span className="rounded-full border border-amber-500/30 bg-amber-500/10 px-2 py-0.5 font-medium text-amber-800 dark:text-[#FCD581]">
                      {openClashes} open clash{openClashes === 1 ? "" : "es"}
                    </span>
                  )}
                  {staleDependencies.length > 0 && (
                    <span className="rounded-full border border-primary/30 bg-primary/10 px-2 py-0.5 font-medium text-primary">
                      {staleDependencies.length} upstream update{staleDependencies.length === 1 ? "" : "s"}
                    </span>
                  )}
                </div>
              )}
              <div className="assistant-prompts">
                {starterPrompts.map((prompt) => (
                  <button
                    key={prompt}
                    type="button"
                    className="assistant-prompt-chip"
                    onClick={() => {
                      setInput(prompt);
                      inputRef.current?.focus();
                    }}
                  >
                    {prompt}
                  </button>
                ))}
              </div>
              <p className="assistant-empty-note">Ask in plain English, drop a sketch or CAD file, or press <code className="rounded bg-muted px-1 py-0.5 font-mono text-[10.5px]">Ctrl+F</code> to search.</p>
            </div>}
            {!historyLoading && tasks.length > 0 && isSearchFiltering && filteredTasks.length === 0 && (
              <div className="my-4 rounded-xl border border-border bg-muted/40 p-4 text-center text-xs text-muted-foreground">
                <p className="font-medium text-foreground">No matching messages or tool cards</p>
                <p className="mt-1">Try another keyword or clear the active filter.</p>
                <button
                  type="button"
                  onClick={() => {
                    setChatSearchQuery("");
                    setChatFilter("all");
                  }}
                  className="mt-2.5 inline-flex cursor-pointer items-center gap-1 rounded-lg border border-border bg-card px-2.5 py-1 text-[11px] font-medium text-primary hover:border-primary"
                >
                  Reset search
                </button>
              </div>
            )}
            {filteredTasks.map(task => {
              const userThumb = task.request.attached_image_thumb || task.request.attached_image;
              const userImgName = task.request.attached_image_name || "Attached drawing";
              const taskCreatedActiveRevision = Boolean(
                context.revision_id != null &&
                  (approvedRevisionsByTask[task.id] === context.revision_id ||
                    task.events.some(
                      (ev) =>
                        ev.type === "tool_result" &&
                        ev.ok &&
                        (ev.result?.revisionId === context.revision_id ||
                          ev.result?.modelRevisionId === context.revision_id) &&
                        ["universal_structure_synthesized", "mega_project_composed", "model_updated", "master_build_0_to_100", "dual_audience_steel_report", "dual_audience_report"].includes(
                          ev.result?.kind || "",
                        ),
                    )),
              );
              const isStaleNotice = Boolean(
                !taskCreatedActiveRevision &&
                  (context.dirty ||
                    task.request.project_id !== projectId ||
                    (task.request.revision_id != null &&
                      context.revision_id != null &&
                      task.request.revision_id !== context.revision_id)),
              );
              const isDegeneration = task.error_code === "PROVIDER_DEGENERATION" || /corrupted output tokens/i.test(task.error || "");
              const canOfferModelFailover =
                isDegeneration ||
                ["PROVIDER_UNAVAILABLE", "PROVIDER_RATE_LIMITED", "TIMEOUT", "INVALID_RESPONSE"].includes(task.error_code || "");
              return <article key={task.id} className="assistant-turn">
              <div className="assistant-user">
                <span className="sr-only">You</span>
                {userThumb && userThumb.startsWith("data:image/") && (
                  <button
                    type="button"
                    aria-label={`Preview ${userImgName}`}
                    className="assistant-user-thumb"
                    onClick={() => setLightboxImage({ src: userThumb, name: userImgName })}
                  >
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img src={userThumb} alt={userImgName} />
                    <span className="max-w-[140px] truncate text-[10.5px] font-medium text-foreground">{userImgName}</span>
                  </button>
                )}
                <p>{renderHighlightedText(task.request.message, normalizedChatQuery)}</p>
              </div>
              <div className="assistant-answer">
                <span className="assistant-speaker">StruvoCivil Assistant</span>
                {response(task.events, task.reply, task.id, task.status !== "SUCCEEDED")}
                {task.status !== "SUCCEEDED" && (
                  <div className="assistant-task-error" role="note">
                    <AlertTriangle size={14} aria-hidden="true" className="assistant-task-error-icon" />
                    <div className="min-w-0">
                      <p className="assistant-task-error-title">This turn didn&apos;t complete</p>
                      <p className="assistant-task-error-text">{task.error || "Response did not finish. Check the details before trying again."}</p>
                    </div>
                  </div>
                )}
                {isStaleNotice && <p className="assistant-context-note">Earlier or unsaved context. Re-read evidence before acting.</p>}
                {!busy && (
                  <div className={`assistant-turn-actions${task.status !== "SUCCEEDED" || copiedTaskId === task.id ? " assistant-turn-actions--visible" : ""}`}>
                    {task.reply && (
                      <button
                        type="button"
                        className="assistant-turn-btn"
                        onClick={() => {
                          void navigator.clipboard?.writeText(task.reply).catch(() => {});
                          setCopiedTaskId(task.id);
                          window.setTimeout(() => setCopiedTaskId((c) => (c === task.id ? null : c)), 1800);
                        }}
                      >
                        {copiedTaskId === task.id ? <Check size={11} aria-hidden="true" /> : <Copy size={11} aria-hidden="true" />}
                        <span>{copiedTaskId === task.id ? "Copied" : "Copy"}</span>
                      </button>
                    )}
                    <button
                      type="button"
                      className="assistant-turn-btn"
                      onClick={() => {
                        setInput(task.request.message);
                        inputRef.current?.focus();
                      }}
                    >
                      <Pencil size={11} aria-hidden="true" />
                      <span>Edit</span>
                    </button>
                    {canSendAssistant(status) && (
                      <button
                        type="button"
                        className="assistant-turn-btn"
                        onClick={() => void request(false, task.request.message)}
                      >
                        <RotateCcw size={11} aria-hidden="true" />
                        <span>{task.status !== "SUCCEEDED" ? "Retry turn" : "Retry"}</span>
                      </button>
                    )}
                    {task.status !== "SUCCEEDED" && canSendAssistant(status) && canOfferModelFailover && (() => {
                      const preferredOrder = ["gemini-3-flash-preview", "gemini-3.8-flash", "gemini-3.1-flash-lite", "gemini-3.5-flash-lite"];
                      const pool = status?.models?.length ? status.models : DEFAULT_GEMINI_MODELS;
                      const alternateModel =
                        preferredOrder.find((m) => m !== model && pool.includes(m)) ||
                        pool.find((m) => m !== model && !m.includes("lite")) ||
                        status?.defaultModel;
                      if (!alternateModel || alternateModel === model) return null;
                      return (
                        <button
                          type="button"
                          className="assistant-turn-btn !border-primary/40 !text-primary"
                          onClick={() => {
                            modelTouchedRef.current = true;
                            setModel(alternateModel);
                            void request(false, task.request.message, { modelOverride: alternateModel });
                          }}
                        >
                          <span>Retry with {formatGeminiModel(alternateModel).label}</span>
                        </button>
                      );
                    })()}
                  </div>
                )}
              </div>
            </article>;
            })}
            {outgoing && <article className="assistant-turn">
              <div className="assistant-user">
                <span className="sr-only">You</span>
                {attachedImage?.dataUrl?.startsWith("data:image/") && (
                  <span className="assistant-user-thumb">
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img src={attachedImage.thumbUrl || attachedImage.dataUrl} alt={attachedImage.name} />
                    <span className="max-w-[140px] truncate text-[10.5px] font-medium text-foreground">{attachedImage.name}</span>
                  </span>
                )}
                <p>{outgoing}</p>
              </div>
              <div className="assistant-answer">
                <span className="assistant-speaker">StruvoCivil Assistant</span>
                {response(events)}
                {busy && !events.some(event => event.type === "delta") && <p className="assistant-waiting" aria-hidden="true"><span className="assistant-loading-icon" />{label}…</p>}
              </div>
            </article>}
          </div>
        </div>
        {showScrollBottom && <button type="button" className="assistant-newest" onClick={jumpToLatest}><ArrowDown size={15} aria-hidden="true" />Jump to latest</button>}
      </div>
      {actionStatus && <div className="assistant-action-status" aria-live="polite"><p>{actionStatus}</p>{previewPending && actionStatus.startsWith("Visual preview shown") && <button className="assistant-link" onClick={() => setOpen(false)}>Review in editor</button>}</div>}
      {error && retryAvailable && status?.state !== "RATE_LIMITED" && <button className="assistant-secondary mx-3 mb-2" disabled={busy || !canSendAssistant(status)} onClick={() => void request(true)}>Retry</button>}
      <form className="assistant-composer" onSubmit={e => {e.preventDefault();void request();}} onDragOver={e => e.preventDefault()} onDrop={e => { e.preventDefault(); Array.from(e.dataTransfer.files || []).slice(0, 10).forEach((f) => { void handleAttachment(f); }); }}>
        <input ref={fileInputRef} type="file" accept={ASSISTANT_ACCEPTED_EXTENSIONS} multiple className="sr-only" aria-label="Attach CAD file, BIM model, PDF, or image" onChange={e => { Array.from(e.target.files || []).slice(0, 10).forEach((f) => { void handleAttachment(f); }); e.target.value = ""; }} />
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
          {!attachedImage && activeDrawingRef && activeDrawingRef !== dismissedDrawingRef && (
            <div className="assistant-attach-strip">
              <span className="assistant-attach-pill assistant-drawing-ref" title={`Active drawing reference: ${activeDrawingRef}`}>
                <ImageIcon size={12} className="shrink-0" aria-hidden="true" />
                <span className="truncate">Active drawing ref: {activeDrawingRef}</span>
                <button
                  type="button"
                  aria-label="Clear active drawing reference"
                  className="cursor-pointer"
                  onClick={() => setDismissedDrawingRef(activeDrawingRef)}
                >
                  <X size={10} aria-hidden="true" />
                </button>
              </span>
            </div>
          )}
          {(attachedImage || attachedFile || ingestedAttachments.length > 0 || uploadingAttachmentName) && (
            <div className="assistant-attach-strip flex-wrap">
              {uploadingAttachmentName && (
                <span className="assistant-attach-pill">
                  <FileText size={11} className="shrink-0" aria-hidden="true" />
                  <span className="truncate">Ingesting {uploadingAttachmentName}…</span>
                </span>
              )}
              {attachedImage && (
                <span className="assistant-attach-pill">
                  {attachedImage.dataUrl.startsWith("data:image/") ? (
                    <span aria-hidden="true" className="size-3.5 shrink-0 rounded bg-cover bg-center" style={{ backgroundImage: `url(${attachedImage.dataUrl})` }} />
                  ) : (
                    <ImageIcon size={11} className="shrink-0" aria-hidden="true" />
                  )}
                  <span className="truncate">{attachedImage.name}</span>
                  <button
                    type="button"
                    aria-label="Remove attached image"
                    onClick={() => {
                      const imgName = attachedImage.name;
                      setAttachedImage(null);
                      setIngestedAttachments((prev) => prev.filter((item) => item.filename !== imgName));
                    }}
                  >
                    <X size={10} />
                  </button>
                </span>
              )}
              {attachedImage && includeView && isWorkspaceRoute && (
                <button
                  type="button"
                  aria-pressed={includeMapWithAttachment}
                  title={includeMapWithAttachment ? "Map snap included with drawing (click to pause)" : "Drawing attached · Map snap paused (click to include map)"}
                  className="assistant-map-toggle"
                  onClick={() => setIncludeMapWithAttachment((v) => !v)}
                >
                  <span>{includeMapWithAttachment ? "Map: On" : "Map: Off"}</span>
                </button>
              )}
              {attachedFile && (
                <span className="assistant-attach-pill">
                  <FileText size={11} className="shrink-0" aria-hidden="true" />
                  <span className="truncate">{attachedFile.name}</span>
                  <button type="button" aria-label="Remove attached file" onClick={() => setAttachedFile(null)}>
                    <X size={10} />
                  </button>
                </span>
              )}
              {ingestedAttachments.map((att) => {
                const confValues = Object.values(att.confidence_summary || {});
                const allHighConf = confValues.length > 0 && confValues.every((v) => v === "MEASURED_HIGH_CONF");
                const badgeLabel = att.quarantined
                  ? "Quarantined"
                  : att.provenance_tag === "GEOMETRY_REFERENCE_ONLY"
                    ? "GEOMETRY_REFERENCE_ONLY"
                    : att.requires_clarification
                      ? "Needs clarification"
                      : allHighConf
                        ? "High conf"
                        : "Est. conf";
                const badgeClass = att.quarantined
                  ? "bg-destructive/15 text-destructive"
                  : att.provenance_tag === "GEOMETRY_REFERENCE_ONLY" || att.requires_clarification
                    ? "bg-amber-500/15 text-amber-700 dark:text-amber-300"
                    : "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300";
                const isImgMatch = attachedImage && attachedImage.name === att.filename && ["png", "jpeg", "webp"].includes(att.detected_format);
                return (
                  <span
                    key={att.attachment_id}
                    className="assistant-attach-pill !max-w-full"
                    title={att.quarantine_reason || att.clarification_reasons?.[0] || `${att.detected_format.toUpperCase()} · ${att.provenance_tag}`}
                  >
                    {!isImgMatch && <FileText size={11} className="shrink-0" aria-hidden="true" />}
                    {!isImgMatch && <span className="max-w-[130px] truncate">{att.filename}</span>}
                    <span className={`rounded px-1.5 py-0.5 text-[9.5px] font-semibold uppercase tracking-wide ${badgeClass}`}>
                      {badgeLabel}
                    </span>
                    {!isImgMatch && (
                      <button
                        type="button"
                        aria-label={`Remove ${att.filename}`}
                        onClick={() => setIngestedAttachments((prev) => prev.filter((item) => item.attachment_id !== att.attachment_id))}
                      >
                        <X size={10} />
                      </button>
                    )}
                  </span>
                );
              })}
            </div>
          )}
          {ingestedAttachments.some((att) => att.quarantined && att.quarantine_reason) && (
            <div className="mb-1.5 rounded-lg border border-amber-500/30 bg-amber-500/10 px-2.5 py-1.5 text-[11px] text-amber-900 dark:text-amber-200">
              {ingestedAttachments
                .filter((att) => att.quarantined && att.quarantine_reason)
                .map((att) => (
                  <p key={att.attachment_id} className="truncate" title={att.quarantine_reason || undefined}>
                    <strong>{att.filename}:</strong> {att.quarantine_reason}
                  </p>
                ))}
            </div>
          )}
          {(attachedImage || ingestedAttachments.length > 0) && !input.trim() && !busy && (
            <div className="assistant-quick-strip" aria-label="Quick drawing actions">
              {["Analyze Drawing & Plan", "Generate 3D Concept", "Verify FEA & Rebar"].map((chip) => (
                <button
                  key={chip}
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    setInput(chip);
                    inputRef.current?.focus();
                  }}
                  className="assistant-quick-chip"
                >
                  {chip}
                </button>
              ))}
            </div>
          )}
          <SlashCommandPalette
            commands={slashMatches}
            activeIndex={slashIndex}
            onSelect={executeSlashCommand}
          />
          <label className="sr-only" htmlFor="site-assistant-input">Message StruvoCivil Assistant</label>
          <textarea ref={inputRef} id="site-assistant-input" aria-describedby={detail ? "assistant-notice" : undefined} value={input} rows={1} maxLength={6000} readOnly={busy} onChange={e => { setInput(e.target.value); setSlashIndex(0); if (error) setError(null); }} onPaste={e => { const imgItem = Array.from(e.clipboardData.items).find(i => i.type.startsWith("image/")); const f = imgItem?.getAsFile(); if (f) { e.preventDefault(); void handleAttachment(f); } }} onKeyDown={e => {
            if (slashMatches.length > 0) {
              if (e.key === "ArrowDown") { e.preventDefault(); setSlashIndex((i) => (i + 1) % slashMatches.length); return; }
              if (e.key === "ArrowUp") { e.preventDefault(); setSlashIndex((i) => (i - 1 + slashMatches.length) % slashMatches.length); return; }
              if ((e.key === "Enter" || e.key === "Tab") && !e.shiftKey) { e.preventDefault(); executeSlashCommand(slashMatches[slashIndex] ?? slashMatches[0]); return; }
              if (e.key === "Escape") { e.preventDefault(); setInput(""); return; }
            }
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); void request(); }
          }} placeholder="Ask about this project or type / for commands…" />
          <div className="assistant-compose-actions">
            <div className="assistant-compose-tools">
              <div ref={toolsMenuRef} className="relative">
                <button
                  ref={toolsButtonRef}
                  type="button"
                  aria-label="Assistant tools"
                  aria-expanded={toolsMenuOpen}
                  aria-controls={toolsMenuOpen ? "assistant-tools-panel" : undefined}
                  title="Attach, snap, or toggle viewport sharing"
                  onClick={() => setToolsMenuOpen((o) => !o)}
                  className="assistant-compose-control assistant-tools-trigger"
                >
                  <Plus size={19} aria-hidden="true" />
                </button>
                {toolsMenuOpen && (
                  <div id="assistant-tools-panel" className="assistant-compose-menu assistant-tools-menu">
                    <button
                      type="button"
                      onClick={() => {
                        setToolsMenuOpen(false);
                        fileInputRef.current?.click();
                        toolsButtonRef.current?.focus();
                      }}
                      className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-xs font-medium text-foreground transition hover:bg-muted"
                    >
                      <Paperclip size={13} className="text-muted-foreground" />
                      <span>Attach CAD / photo</span>
                    </button>
                    {isWorkspaceRoute && (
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
                            toolsButtonRef.current?.focus();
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
              <div ref={advancedMenuRef} className="relative min-w-0">
                <select aria-label="Assistant model" disabled={busy} value={model} onChange={e => { modelTouchedRef.current = true; setModel(e.target.value); }} className="sr-only" tabIndex={-1}>
                  {(status?.models?.length ? status.models : DEFAULT_GEMINI_MODELS).map(m => <option key={m} value={m}>{formatGeminiModel(m).label}</option>)}
                </select>
                <button
                  ref={advancedButtonRef}
                  type="button"
                  disabled={busy}
                  aria-haspopup="dialog"
                  aria-expanded={advancedSettingsOpen}
                  aria-controls="assistant-advanced-settings"
                  onClick={() => setAdvancedSettingsOpen((o) => !o)}
                  title="Advanced AI Settings"
                  aria-label="Advanced AI Settings"
                  className="assistant-compose-control"
                >
                  <SlidersHorizontal size={12} aria-hidden="true" className="shrink-0 text-muted-foreground" />
                  <span>Advanced</span>
                </button>
                <div
                  id="assistant-advanced-settings"
                  role="dialog"
                  aria-label="Advanced AI Settings"
                  className={advancedSettingsOpen ? "assistant-compose-menu assistant-model-menu w-[272px] space-y-2.5 p-2.5" : "sr-only"}
                >
                  <div className="space-y-1">
                    <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                      <Cpu size={11} aria-hidden="true" />
                      <span>Model</span>
                    </div>
                    <div role="listbox" aria-label="Model options" className="max-h-36 space-y-0.5 overflow-y-auto">
                      {modelGroups.recommended.length > 0 && (
                        <div className="px-1.5 pb-0.5 pt-1 text-[9.5px] font-semibold uppercase tracking-wider text-muted-foreground">
                          Recommended · Gemini 3.x
                        </div>
                      )}
                      {modelGroups.recommended.map((m) => {
                        const { label: modelLabel, tag } = formatGeminiModel(m);
                        const active = model === m;
                        return (
                          <button
                            key={m}
                            type="button"
                            role="option"
                            aria-selected={active}
                            tabIndex={advancedSettingsOpen ? 0 : -1}
                            onClick={() => {
                              modelTouchedRef.current = true;
                              setModel(m);
                            }}
                            className={`flex w-full cursor-pointer items-center justify-between gap-2 rounded-lg px-2 py-1 text-left text-xs transition ${active ? "bg-primary/10 font-semibold text-primary" : "text-foreground hover:bg-muted"}`}
                          >
                            <span className="truncate">{modelLabel}</span>
                            <span className="shrink-0 rounded bg-muted px-1.5 py-0.5 text-[9px] font-semibold uppercase tracking-wide text-muted-foreground">{tag}</span>
                          </button>
                        );
                      })}
                      {modelGroups.legacy.length > 0 && (
                        <div className="mt-1 border-t border-border px-1.5 pb-0.5 pt-1 text-[9.5px] font-semibold uppercase tracking-wider text-muted-foreground">
                          Legacy / Compatibility
                        </div>
                      )}
                      {modelGroups.legacy.map((m) => {
                        const { label: modelLabel, tag } = formatGeminiModel(m);
                        const active = model === m;
                        return (
                          <button
                            key={m}
                            type="button"
                            role="option"
                            aria-selected={active}
                            tabIndex={advancedSettingsOpen ? 0 : -1}
                            onClick={() => {
                              modelTouchedRef.current = true;
                              setModel(m);
                            }}
                            className={`flex w-full cursor-pointer items-center justify-between gap-2 rounded-lg px-2 py-1 text-left text-xs transition ${active ? "bg-primary/10 font-semibold text-primary" : "text-foreground hover:bg-muted"}`}
                          >
                            <span className="truncate">{modelLabel}</span>
                            <span className="shrink-0 rounded bg-muted px-1.5 py-0.5 text-[9px] font-semibold uppercase tracking-wide text-muted-foreground">{tag}</span>
                          </button>
                        );
                      })}
                    </div>
                  </div>

                  <div className="space-y-1 border-t border-border pt-2">
                    <div className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                      Execution Mode
                    </div>
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        disabled={busy}
                        tabIndex={advancedSettingsOpen ? 0 : -1}
                        aria-pressed={reasoningMode === "deep"}
                        aria-label="Toggle deep engineering reasoning"
                        title={reasoningMode === "deep" ? "Deep Engineering Reasoning (High effort)" : "Standard Reasoning (Balanced)"}
                        onClick={() => setReasoningMode((m) => (m === "deep" ? "balanced" : "deep"))}
                        className="assistant-compose-control assistant-reasoning-trigger flex-1 justify-center"
                      >
                        <Sparkles size={11} aria-hidden="true" />
                        <span>{reasoningMode === "deep" ? "Deep" : "Std"}</span>
                      </button>
                      <button
                        type="button"
                        disabled={busy}
                        tabIndex={advancedSettingsOpen ? 0 : -1}
                        aria-pressed={autonomousMode}
                        aria-label="Toggle autonomous mode"
                        title={autonomousMode ? "Autonomous Mode ON: plan, create project, build, validate, and self-fix" : "Enable Autonomous Multi-Step & Self-Fix Mode"}
                        onClick={() => setAutonomousMode((a) => !a)}
                        className="assistant-compose-control assistant-reasoning-trigger flex-1 justify-center"
                      >
                        <Bot size={11} aria-hidden="true" />
                        <span>Auto</span>
                      </button>
                    </div>
                  </div>

                  {advancedShortcutCommands.length > 0 && (
                    <div className="space-y-1 border-t border-border pt-2">
                      <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                        <Terminal size={11} aria-hidden="true" />
                        <span>Specialist Commands</span>
                      </div>
                      <div className="flex flex-wrap gap-1">
                        {advancedShortcutCommands.map((cmd) => (
                          <button
                            key={cmd.command}
                            type="button"
                            disabled={busy}
                            tabIndex={advancedSettingsOpen ? 0 : -1}
                            title={cmd.description}
                            onClick={() => {
                              executeSlashCommand(cmd);
                              setAdvancedSettingsOpen(false);
                            }}
                            className="cursor-pointer rounded-md border border-border bg-background-secondary px-2 py-1 font-mono text-[10.5px] font-medium text-foreground hover:border-primary hover:text-primary"
                          >
                            {cmd.command}
                          </button>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              </div>
            </div>
            <button
              type={busy ? "button" : "submit"}
              aria-label={busy ? "Stop response" : "Send"}
              title={busy ? "Stop response" : "Send message"}
              className="assistant-send"
              disabled={!busy && ((!input.trim() && !attachedImage && !attachedFile && ingestedAttachments.length === 0) || !!uploadingAttachmentName || !!workspaceProgress || !canSendAssistant(status))}
              onClick={busy ? (e) => { e.preventDefault(); e.stopPropagation(); abortRequestedRef.current = true; setStopped(true); controller.current?.abort(); inputRef.current?.focus(); } : undefined}
            >
              {busy ? <Square size={11} fill="currentColor" aria-hidden="true" /> : <ArrowUp size={16} strokeWidth={2.4} aria-hidden="true" />}
            </button>
          </div>
        </div>
      </form>
      {lightboxImage && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={`Preview of ${lightboxImage.name}`}
          className="assistant-lightbox"
          onClick={() => setLightboxImage(null)}
        >
          <div className="relative max-h-[85vh] max-w-[90vw] rounded-2xl border border-border bg-card p-3 shadow-2xl" onClick={(e) => e.stopPropagation()}>
            <div className="mb-2 flex items-center justify-between gap-4">
              <span className="truncate text-xs font-semibold text-foreground">{lightboxImage.name}</span>
              <button type="button" aria-label="Close image preview" className="rounded-md p-1 text-muted-foreground hover:bg-muted hover:text-foreground" onClick={() => setLightboxImage(null)}>
                <X size={16} />
              </button>
            </div>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={lightboxImage.src} alt={lightboxImage.name} className="max-h-[75vh] max-w-full rounded-lg object-contain" />
          </div>
        </div>
      )}
      </>}
    </aside>}
  </>;
  return dockSlot ? createPortal(content, dockSlot) : content;
}
