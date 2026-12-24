"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { attachmentOf, previewAttachment, validateAttachments } from "@/lib/platform-attachments";
import { api } from "@/lib/api";
import { validateAiEditPreview } from "@/lib/ai-edit-preview";
import { sameSavedDocument } from "@/lib/revision-comparison";
import {verifySpecialistCandidate,specialistRequest,boundedSpecialistRequest,type SpecialistCandidate,type SpecialistRequest,type SpecialistBinding} from '@/lib/specialist-preview';
import {verifyAuthoringReview,type AuthoringReview,type AuthoringRequest,type AuthoringCreated} from '@/lib/specialist-authoring';
import { useUnsavedChanges } from "./useUnsavedChanges";
import {boxComponent,primitiveDocument} from '@/lib/supervised-primitive';
import type {WorkspaceCommand} from '@/lib/workspace-assistant';
import {
  documentFromGeometrySpec,
  estimateDocument,
  expandOccurrencePatterns,
  findExpandedComponentById,
} from "@/lib/editable-model";
import { evaluatedComponent, resolveNativeQuantities, syncHostedOpenings } from "@/lib/native-catalog";
import { syncUniversalComponentEdits } from "@/lib/hardware-catalog";
import { regenerateBoltedPlateAssembliesInDoc } from "@/lib/hardware-assemblies";
import { defaultTransformSettings, type TransformSettings } from "@/lib/editor-transform";
import type { DesignReadinessState, Studio2DViewPayload, StudioId, StudioSchedulePayload } from "@/lib/site-assistant";
import { isComponentDisplayVisible, nextWorkspaceEditOrder, useProjectStore } from "@/stores/projectStore";
import { COMPONENT_SIZES, emptySandboxDocument, readSandboxLayout, sandboxPayload, writeSandboxLayout, type SandboxView, type LocalSandboxDraft } from "@/lib/local-sandbox";
import type {
  DesignScenario,
  EditableModelComponent,
  EditableModelDocument,
  ModelImpact,
  ModelRevision,
  Project,
  StructuralAlternative,
  StructuralLayoutValidation,
  StructuralElementType,
  StructuralAnalysisResult,
} from "@/lib/types";

type Tool = "select" | "translate" | "rotate" | "scale";
export interface JsonPatchOp {
  op: "add" | "replace" | "remove";
  path: string;
  value?: unknown;
}
type HistoryEntry = {
  order: number;
  forwardPatch: JsonPatchOp[];
  inversePatch: JsonPatchOp[];
  byteLength: number;
};
const MAX_UNDO_STEPS = 60;
const MAX_UNDO_BYTES = 50 * 1024 * 1024;
type RevisionList = { revisions: ModelRevision[] };
type SaveResult = ModelRevision & { document: EditableModelDocument; impact: ModelImpact; model_url: string };
type AiPreview = {
  patch: { component_id: string; changes: Partial<EditableModelComponent> }[];
  warnings: string[];
  base_revision_id: number;
  candidate_document: EditableModelDocument;
  validation_errors: string[];
  impact_preview: ModelImpact;
};

const clone = <T,>(value: T): T => JSON.parse(JSON.stringify(value)) as T;

function escapePointerToken(token: string): string {
  return token.replace(/~/g, "~0").replace(/\//g, "~1");
}

function unescapePointerToken(token: string): string {
  return token.replace(/~1/g, "/").replace(/~0/g, "~");
}

function isPlainObject(v: unknown): v is Record<string, unknown> {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}

function diffJsonPatch(
  prev: unknown,
  next: unknown,
  basePath = "",
  forward: JsonPatchOp[] = [],
  inverse: JsonPatchOp[] = [],
): { forward: JsonPatchOp[]; inverse: JsonPatchOp[] } {
  if (Object.is(prev, next)) return { forward, inverse };

  if (Array.isArray(prev) && Array.isArray(next)) {
    const minLen = Math.min(prev.length, next.length);
    for (let i = 0; i < minLen; i += 1) {
      diffJsonPatch(prev[i], next[i], `${basePath}/${i}`, forward, inverse);
    }
    if (next.length > prev.length) {
      for (let i = prev.length; i < next.length; i += 1) {
        forward.push({ op: "add", path: `${basePath}/${i}`, value: clone(next[i]) });
      }
      for (let i = next.length - 1; i >= prev.length; i -= 1) {
        inverse.push({ op: "remove", path: `${basePath}/${i}` });
      }
    } else if (prev.length > next.length) {
      for (let i = prev.length - 1; i >= next.length; i -= 1) {
        forward.push({ op: "remove", path: `${basePath}/${i}` });
      }
      for (let i = next.length; i < prev.length; i += 1) {
        inverse.push({ op: "add", path: `${basePath}/${i}`, value: clone(prev[i]) });
      }
    }
    return { forward, inverse };
  }

  if (isPlainObject(prev) && isPlainObject(next)) {
    const prevKeys = Object.keys(prev);
    const nextKeys = Object.keys(next);
    const prevSet = new Set(prevKeys);
    const nextSet = new Set(nextKeys);

    for (const k of prevKeys) {
      const p = `${basePath}/${escapePointerToken(k)}`;
      if (!nextSet.has(k)) {
        forward.push({ op: "remove", path: p });
        inverse.push({ op: "add", path: p, value: clone(prev[k]) });
      } else {
        diffJsonPatch(prev[k], next[k], p, forward, inverse);
      }
    }
    for (const k of nextKeys) {
      if (!prevSet.has(k)) {
        const p = `${basePath}/${escapePointerToken(k)}`;
        forward.push({ op: "add", path: p, value: clone(next[k]) });
        inverse.push({ op: "remove", path: p });
      }
    }
    return { forward, inverse };
  }

  forward.push({ op: "replace", path: basePath || "/", value: clone(next) });
  inverse.push({ op: "replace", path: basePath || "/", value: clone(prev) });
  return { forward, inverse };
}

function applyJsonPatch<T>(doc: T, ops: JsonPatchOp[]): T {
  let root: unknown = clone(doc);
  for (const op of ops) {
    if (op.path === "" || op.path === "/") {
      if (op.op === "replace" || op.op === "add") {
        root = clone(op.value);
      }
      continue;
    }
    const parts = op.path.split("/").slice(1).map(unescapePointerToken);
    let cursor: unknown = root;
    for (let i = 0; i < parts.length - 1; i += 1) {
      const key = parts[i];
      if (Array.isArray(cursor)) {
        cursor = cursor[Number(key)];
      } else if (isPlainObject(cursor)) {
        cursor = cursor[key];
      } else {
        cursor = undefined;
      }
      if (cursor === undefined) break;
    }
    const leaf = parts[parts.length - 1];
    if (Array.isArray(cursor)) {
      const idx = leaf === "-" ? cursor.length : Number(leaf);
      if (op.op === "add") {
        cursor.splice(idx, 0, clone(op.value));
      } else if (op.op === "replace") {
        cursor[idx] = clone(op.value);
      } else if (op.op === "remove") {
        cursor.splice(idx, 1);
      }
    } else if (isPlainObject(cursor)) {
      if (op.op === "remove") {
        delete cursor[leaf];
      } else {
        cursor[leaf] = clone(op.value);
      }
    }
  }
  return root as T;
}

function trimHistoryStack(stack: HistoryEntry[]): { stack: HistoryEntry[]; totalBytes: number } {
  while (stack.length > MAX_UNDO_STEPS) {
    stack.shift();
  }
  let totalBytes = stack.reduce((acc, entry) => acc + entry.byteLength, 0);
  while (stack.length > 0 && totalBytes > MAX_UNDO_BYTES) {
    const dropped = stack.shift();
    totalBytes -= dropped?.byteLength ?? 0;
  }
  return { stack, totalBytes };
}

export function useEditableModelEditor({
  project,
  scenario,
  localSandbox,
  onSaved,
}: {
  project: Project | null;
  scenario: DesignScenario | null;
  localSandbox: boolean;
  onSaved: () => void | Promise<void>;
}) {
  const [document, setDocument] = useState<EditableModelDocument | null>(null);
  const [baseRevision, setBaseRevision] = useState<ModelRevision | null>(null);
  const [revisions, setRevisions] = useState<ModelRevision[]>([]);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [tool, setTool] = useState<Tool>("select");
  const [snapMeters, setSnapMeters] = useState(0.5);
  const [coordinateMode, setCoordinateMode] = useState<TransformSettings["coordinates"]>("local");
  const [pivotMode, setPivotMode] = useState<TransformSettings["pivot"]>("active");
  const [rotationSnap, setRotationSnap] = useState(defaultTransformSettings.rotationSnap);
  const [scaleSnap, setScaleSnap] = useState(defaultTransformSettings.scaleSnap);
  const [editError, setEditError] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [comparison, setComparison] = useState<{ previous: EditableModelDocument; current: EditableModelDocument; mode: "previous" | "current" | "overlay" } | null>(null);
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saveConflict, setSaveConflict] = useState(false);
  const [saveUnconfirmed,setSaveUnconfirmed]=useState(false);
  const unconfirmedSave=useRef(false);
  const [savedRevisionId, setSavedRevisionId] = useState<number | null>(null);
  const [refreshWarning, setRefreshWarning] = useState<string | null>(null);
  const [inspectorPending, setInspectorPendingState] = useState(false);
  const inspectorPendingRef = useRef(false);
  const setInspectorPending = useCallback((pending: boolean) => { inspectorPendingRef.current = pending; setInspectorPendingState(pending); }, []);
  const [loading, setLoading] = useState(false);
  const [loadError,setLoadError]=useState<string|null>(null);
  const [modelReadVersion,setModelReadVersion]=useState(0);
  const [aiPreview, setAiPreview] = useState<AiPreview | null>(null);
  const [aiStatus,setAiStatus]=useState<string|null>(null);
  const [lastImpact, setLastImpact] = useState<ModelImpact | null>(null);
  const [layoutValidation, setLayoutValidation] = useState<StructuralLayoutValidation | null>(null);
  const [alternatives, setAlternatives] = useState<StructuralAlternative[]>([]);
  const [analysisResults, setAnalysisResults] = useState<StructuralAnalysisResult[]>([]);
  const validationSequence = useRef(0);
  const aiSequence = useRef(0);
  const aiApproval = useRef<{sequence:number; source:EditableModelDocument; preview:AiPreview} | null>(null);
  const consumedPrimitiveActions = useRef(new Set<string>());
  const [historyState, setHistoryState] = useState<{
    canUndo: boolean; canRedo: boolean; undoOrder?: number; redoOrder?: number; redoSiteOrder?: number; undoBufferBytes: number;
  }>({ canUndo: false, canRedo: false, undoBufferBytes: 0 });
  const undoRef = useRef<HistoryEntry[]>([]);
  const redoRef = useRef<HistoryEntry[]>([]);
  const siteEditOrder = useProjectStore(state => state.siteEditOrder);
  const redoSiteEditOrder = useRef(siteEditOrder);
  const refreshHistory = useCallback(() => {
    const undoBufferBytes =
      undoRef.current.reduce((acc, item) => acc + item.byteLength, 0) +
      redoRef.current.reduce((acc, item) => acc + item.byteLength, 0);
    setHistoryState({
      canUndo: undoRef.current.length > 0, canRedo: redoRef.current.length > 0,
      undoOrder: undoRef.current.at(-1)?.order, redoOrder: redoRef.current.at(-1)?.order,
      redoSiteOrder: redoSiteEditOrder.current,
      undoBufferBytes,
    });
  }, []);
  const localInitialized = useRef(false);
  const saveBlocked = useRef(false);
  const [sandboxView, setSandboxViewState] = useState<SandboxView>("grid");
  const [localDraft, setLocalDraft] = useState<LocalSandboxDraft | undefined>();
  const [localSaveStatus, setLocalSaveStatus] = useState<"saved" | "saving" | "failed">("saved");
  const [localSaveError, setLocalSaveError] = useState<string | null>(null);
  const [restoreError, setRestoreError] = useState<string | null>(null);
  const setSandboxView = useCallback((view: SandboxView) => {
    if (view === sandboxView) return;
    setSandboxViewState(view);
    if (!saveBlocked.current) setLocalSaveStatus("saving");
  }, [sandboxView]);

  const [platformPreviewState, setPlatformPreviewState] = useState<{source: EditableModelDocument; document: EditableModelDocument; label?: string; proposal?:WorkspaceCommand;specialist?:SpecialistCandidate;authoring?:AuthoringReview} | null>(null);
  const specialistPending=useRef<object|null>(null),specialistApplied=useRef(new Set<string>()),specialistDraft=useRef<{binding:SpecialistBinding;document:EditableModelDocument;addedIds:string[]}|null>(null);
  const authoringCancel=useRef<{id:string;token:object}|null>(null);
  const platformLive=useRef(platformPreviewState);
  const specialistRendered=useRef<string|null>(null);
  const [specialistRenderedId,setSpecialistRenderedId]=useState<string|null>(null);
  const setPlatformPreview=useCallback((p:typeof platformPreviewState)=>{const previous=platformLive.current;platformLive.current=p;specialistRendered.current=null;setSpecialistRenderedId(null);setPlatformPreviewState(p);if(!p){specialistPending.current=null;if(previous?.specialist)setAiStatus('Specialist preview canceled · no specialist changes applied');}},[]);
  const platformPreview = platformPreviewState?.source === document ? platformPreviewState : null;
  const scenarioId = scenario?.id ?? null;
  const projectId = project?.id ?? null;
  const editorScope = useMemo(() => ({projectId, scenarioId, localSandbox}), [projectId, scenarioId, localSandbox]);
  const activeScope = useRef(editorScope);
  useEffect(() => { activeScope.current = editorScope; }, [editorScope]);
  const inputs = useRef({project, scenario});
  useEffect(() => { inputs.current = {project, scenario}; }, [project, scenario]);
  const scopeEpoch = useRef(0);
  const draftVersion = useRef(0);
  const draftSource = useRef<"manual_edit" | "ai_edit">("manual_edit");
  const savingRequest = useRef<object | null>(null);
  const invalidateRequests = useCallback(() => { scopeEpoch.current++; aiSequence.current++; validationSequence.current++;specialistPending.current=null; }, []);
  useEffect(()=>{const p=platformPreview?.specialist;if(!p)return;const timer=setTimeout(()=>{if(platformLive.current?.specialist?.candidate_id===p.candidate_id){setPlatformPreview(null);setAiStatus('Specialist preview expired · request a fresh preview. Nothing applied or saved.');}},120000);return()=>clearTimeout(timer);},[platformPreview,setPlatformPreview]);
  useEffect(()=>{const receive=(event:Event)=>{const value=(event as CustomEvent<{candidateId:string;projectId:number;scenarioId:number;revisionId:number;ok:boolean}>).detail,p=platformLive.current?.specialist;if(!value||!p||p.project_id!==editorScope.projectId||p.scenario_id!==editorScope.scenarioId||platformLive.current?.source!==document||value.candidateId!==p.candidate_id||value.projectId!==p.project_id||value.scenarioId!==p.scenario_id||value.revisionId!==baseRevision?.id)return;specialistRendered.current=value.ok===true?p.candidate_id:null;setSpecialistRenderedId(specialistRendered.current);};window.addEventListener('geoai:specialist-preview-rendered',receive);return()=>window.removeEventListener('geoai:specialist-preview-rendered',receive);},[document,baseRevision?.id,editorScope]);
  useUnsavedChanges(!localSandbox && (dirty || inspectorPending || !!platformPreview || !!aiPreview));

  useEffect(() => {
    if (localSandbox) return;
    scopeEpoch.current++;
    const {project, scenario} = inputs.current;
    let cancelled = false;
    aiSequence.current++;
    validationSequence.current++;
    savingRequest.current = null;
    specialistDraft.current=null;specialistPending.current=null;
    unconfirmedSave.current=false;
    inspectorPendingRef.current = false;
    draftSource.current = "manual_edit";
    undoRef.current = [];
    redoRef.current = [];
    queueMicrotask(() => {
      if (cancelled) return;
      setSelectedIds([]);
      setDocument(null); setBaseRevision(null); setRevisions([]); setDirty(false);
      setPlatformPreview(null); setSaveError(null); setSaveConflict(false);
      setSaveUnconfirmed(false);
      setSavedRevisionId(null); setRefreshWarning(null); setSaving(false); setLoadError(null);
      setInspectorPendingState(false);
      setAiPreview(null);
      setAiStatus(null);
      setComparison(null);
      setLayoutValidation(null);
      setAlternatives([]);
      setAnalysisResults([]);
      setLastImpact(null);
      setHistoryState({ canUndo: false, canRedo: false, undoBufferBytes: 0 });
    });
    if (!project || !scenarioId || localSandbox) {
      queueMicrotask(() => {
        if (cancelled) return;
        setDocument(null);
        setBaseRevision(null);
        setRevisions([]);
        setDirty(false);
      });
      return () => { cancelled = true; invalidateRequests(); };
    }
    queueMicrotask(() => {
      if (!cancelled) {setLoading(true);setLoadError(null);}
    });
    void Promise.all([
      api.getOptional<ModelRevision>(`/api/projects/${project.id}/scenarios/${scenarioId}/model-revisions/latest`),
      api.get<RevisionList>(`/api/projects/${project.id}/scenarios/${scenarioId}/model-revisions`),
    ])
      .then(([latest, list]) => {
        if (cancelled) return;
        if (!Array.isArray(list.revisions) || list.revisions.some((r) => r.project_id !== project.id || r.scenario_id !== scenarioId)) {
          throw Error("Revision history identity does not match the active project. Nothing loaded.");
        }
        if (
          latest &&
          (
            !Number.isSafeInteger(latest.id) ||
            latest.project_id !== project.id ||
            latest.scenario_id !== scenarioId ||
            !latest.document ||
            latest.document.project_id !== project.id ||
            latest.document.scenario_id !== scenarioId
          )
        ) {
          throw Error("Saved revision identity does not match the active project. Nothing loaded.");
        }
        if (!latest && scenario?.design_output_json?.editable_model_revision_id) {
          throw Error("Saved revision is unavailable. No generated geometry substitute was loaded.");
        }
        const fallback = scenario?.design_output_json?.geometry_spec
          ? documentFromGeometrySpec(project, scenarioId, scenario.design_output_json.geometry_spec)
          : null;
        setBaseRevision(latest);
        setDocument(latest?.document ?? fallback);
        setRevisions(list.revisions);
        setDirty(Boolean(!latest && fallback && fallback.components.length > 0));
        const loadedDoc = latest?.document ?? fallback;
        const savedStudios = (loadedDoc?.metadata as { studios?: Record<string, Record<string, unknown>> } | undefined)?.studios;
        if (savedStudios && typeof savedStudios === "object") {
          const store = useProjectStore.getState();
          const revId = latest?.id ?? null;
          (["architecture", "structural", "mepf", "civil"] as StudioId[]).forEach((studioId) => {
            const snap = savedStudios[studioId];
            if (!snap || typeof snap !== "object") return;
            const snapViews = Array.isArray(snap.views_2d) ? (snap.views_2d as Studio2DViewPayload[]) : [];
            const snapSchedules = Array.isArray(snap.schedules) ? (snap.schedules as StudioSchedulePayload[]) : [];
            const snapMetrics =
              snap.metrics && typeof snap.metrics === "object" ? (snap.metrics as Record<string, unknown>) : {};
            const snapOwner =
              snap.owner_summary && typeof snap.owner_summary === "object"
                ? (snap.owner_summary as Record<string, unknown>)
                : {};
            const snapEng =
              snap.engineer_deliverables && typeof snap.engineer_deliverables === "object"
                ? (snap.engineer_deliverables as Record<string, unknown>)
                : {};
            const hasContent =
              snapViews.length > 0 ||
              snapSchedules.length > 0 ||
              Object.keys(snapMetrics).length > 0 ||
              Object.keys(snapOwner).length > 0;
            if (!hasContent) return;
            const existing = store.studioResults[studioId];
            if (
              existing &&
              existing.project_id === project.id &&
              existing.revision_id === revId &&
              existing.views_2d.length >= snapViews.length
            ) {
              return;
            }
            const readinessState =
              (typeof snap.readiness_state === "string"
                ? snap.readiness_state
                : existing?.readiness_state ?? "PRELIMINARY") as DesignReadinessState;
            const blockers = Array.isArray(snap.readiness_blockers)
              ? snap.readiness_blockers.map((v) => String(v))
              : existing?.readiness_blockers ?? [];
            const assumed = Array.isArray(snap.assumed_inputs)
              ? snap.assumed_inputs.map((v) => String(v))
              : existing?.governance?.assumed_inputs ?? [];
            const indep =
              snap.independent_verification && typeof snap.independent_verification === "object"
                ? (snap.independent_verification as {
                    verifier_id: string;
                    verifier_version: string;
                    passed: boolean;
                    global_equilibrium_residual_kn: number;
                    mass_reconciliation_rel_diff: number;
                    deltas: Array<Record<string, unknown>>;
                    blockers: string[];
                  })
                : existing?.independent_verification ?? {
                    verifier_id: `${studioId}_verifier`,
                    verifier_version: "1.0",
                    passed: Boolean(snapEng.independent_verifier_passed),
                    global_equilibrium_residual_kn: Number(snapEng.global_equilibrium_residual_kn ?? 0),
                    mass_reconciliation_rel_diff: 0,
                    deltas: [],
                    blockers: snapEng.independent_verifier_passed
                      ? []
                      : ["Verification pending: independent verifier result missing."],
                  };
            store.setStudioResult(studioId, {
              studio_id: studioId,
              project_id: project.id,
              revision_id: revId,
              jurisdiction:
                typeof snap.jurisdiction === "string"
                  ? snap.jurisdiction
                  : existing?.jurisdiction ?? store.studioJurisdiction,
              solver_backend:
                typeof snap.solver_backend === "string"
                  ? snap.solver_backend
                  : existing?.solver_backend ?? "deterministic_studio_engine",
              readiness_state: readinessState,
              readiness_blockers: blockers,
              compliance_claim_allowed:
                typeof snap.compliance_claim_allowed === "boolean"
                  ? snap.compliance_claim_allowed
                  : existing?.compliance_claim_allowed ?? false,
              independent_verification: indep,
              bim_qa:
                snap.bim_qa && typeof snap.bim_qa === "object"
                  ? (snap.bim_qa as { passed: boolean })
                  : existing?.bim_qa ?? { passed: false },
              governance: existing?.governance ?? {
                readiness_state: readinessState,
                readiness_blockers: blockers,
                compliance_claim_allowed:
                  typeof snap.compliance_claim_allowed === "boolean" ? snap.compliance_claim_allowed : false,
                compliance_disclaimer: "Automated preliminary calculation; PE/SE review required.",
                assumed_inputs: assumed,
                code_coverage: [],
                audit_entries: [],
                independent_verification: indep,
                dependency_trace: [],
                solver_version: typeof snap.solver_version === "string" ? snap.solver_version : "1.0",
              },
              owner_summary: Object.keys(snapOwner).length > 0 ? snapOwner : existing?.owner_summary ?? {},
              engineer_deliverables:
                Object.keys(snapEng).length > 0 ? snapEng : existing?.engineer_deliverables ?? {},
              metrics: Object.keys(snapMetrics).length > 0 ? snapMetrics : existing?.metrics ?? {},
              overlays:
                snap.overlays && typeof snap.overlays === "object"
                  ? (snap.overlays as Record<string, unknown>)
                  : existing?.overlays ?? {},
              views_2d: snapViews.length > 0 ? snapViews : existing?.views_2d ?? [],
              schedules: snapSchedules.length > 0 ? snapSchedules : existing?.schedules ?? [],
              dirty_dag_nodes: Array.isArray(snap.dirty_dag_nodes)
                ? snap.dirty_dag_nodes.map((v) => String(v))
                : existing?.dirty_dag_nodes ?? store.dirtyDagNodes,
            });
          });
        }
        setLoading(false);
      })
      .catch((failure) => {
        if (cancelled) return;
        setBaseRevision(null);
        setLoadError(failure instanceof Error ? failure.message : "Saved revision request failed.");
        setDocument(null);
        setDirty(false);
        setLoading(false);
      });
    return () => { cancelled = true; invalidateRequests(); };
  }, [projectId, scenarioId, localSandbox,modelReadVersion,invalidateRequests,setPlatformPreview]);

  useEffect(() => {
    if (!localSandbox || !project || localInitialized.current) return;
    let cancelled = false;
    queueMicrotask(() => {
      if (cancelled || localInitialized.current) return;
      localInitialized.current = true;
      const restored = readSandboxLayout();
      saveBlocked.current = Boolean(restored.error);
      setDocument(restored.payload?.document ?? emptySandboxDocument(project));
      setSandboxViewState(restored.payload?.view ?? "grid");
      setLocalDraft(restored.payload?.draft);
      setRestoreError(restored.error);
      if (restored.error) {
        setLocalSaveStatus("failed");
        setLocalSaveError("Saved data could not be restored. Download the saved data before replacing it.");
      }
    });
    return () => { cancelled = true; };
  }, [localSandbox, project]);

  const saveLocal = useCallback(() => {
    if (!document) return;
    if (saveBlocked.current) throw new Error("Recover or explicitly replace the unreadable saved layout first.");
    setLocalSaveStatus("saving");
    try {
      writeSandboxLayout(sandboxPayload(document, sandboxView, localDraft));
      setDirty(false);
      setLocalSaveStatus("saved");
      setLocalSaveError(null);
    } catch (error) {
      setLocalSaveStatus("failed");
      setLocalSaveError(error instanceof Error ? error.message : "Local storage is unavailable.");
      throw error;
    }
  }, [document, sandboxView, localDraft]);

  const previousView = useRef<SandboxView>("grid");
  const localSnapshot = useRef<ReturnType<typeof sandboxPayload> | null>(null);
  useEffect(() => {
    if (localSandbox && document) localSnapshot.current = sandboxPayload(document, sandboxView, localDraft);
  }, [localSandbox, document, sandboxView, localDraft]);

  useEffect(() => {
    if (!localSandbox) return;
    return () => {
      // Client-side navigation does not fire pagehide. Flush the latest committed layout.
      if (!saveBlocked.current && localSnapshot.current) {
        try { writeSandboxLayout(localSnapshot.current); } catch { /* Existing save failures remain visible until navigation. */ }
      }
    };
  }, [localSandbox]);

  useEffect(() => {
    if (!localSandbox || !document || saveBlocked.current) return;
    const viewChanged = previousView.current !== sandboxView;
    previousView.current = sandboxView;
    if (!dirty && !viewChanged) return;
    const timer = window.setTimeout(() => { try { saveLocal(); } catch { /* Error is shown in the workspace. */ } }, 750);
    return () => window.clearTimeout(timer);
  }, [localSandbox, document, dirty, sandboxView, saveLocal]);

  useEffect(() => {
    if (!localSandbox || !document) return;
    const flush = () => { try { saveLocal(); } catch { /* Keep the in-memory layout available for export. */ } };
    const hidden = () => { if (window.document.visibilityState === "hidden") flush(); };
    window.addEventListener("geoai:save-project", flush);
    window.addEventListener("pagehide", flush);
    window.document.addEventListener("visibilitychange", hidden);
    return () => {
      window.removeEventListener("geoai:save-project", flush);
      window.removeEventListener("pagehide", flush);
      window.document.removeEventListener("visibilitychange", hidden);
    };
  }, [localSandbox, document, saveLocal]);

  useUnsavedChanges(localSandbox && (dirty || inspectorPending));

  const commit = useCallback((next: EditableModelDocument) => {
    if (activeScope.current !== editorScope) return false;
    if (loading || (!localSandbox && (loadError || next.project_id !== projectId || next.scenario_id !== scenarioId))) {
      setEditError("Open the current project revision before editing. Nothing applied."); return false;
    }
    const errors = validateAttachments(next);
    if (errors.length) { setEditError(errors.join(" ")); return false; }
    setEditError(null);
    setAiStatus(null);
    draftVersion.current++;
    draftSource.current = "manual_edit";
    setSavedRevisionId(null);
    setPlatformPreview(null);
    aiSequence.current += 1;
    validationSequence.current += 1;
    setLayoutValidation(null);
    setLastImpact(null);
    if (next.structural_layout?.approval) {
      next = clone(next);
      delete next.structural_layout!.approval;
    }
    if (document) {
      const { forward, inverse } = diffJsonPatch(document, next);
      const byteLength = JSON.stringify(forward).length + JSON.stringify(inverse).length;
      undoRef.current.push({
        order: nextWorkspaceEditOrder(),
        forwardPatch: forward,
        inversePatch: inverse,
        byteLength,
      });
      trimHistoryStack(undoRef.current);
      if (useProjectStore.getState().siteHistoryRedo.length) useProjectStore.setState({ siteHistoryRedo: [] });
    }
    setDocument(next);
    const storeState = useProjectStore.getState();
    const expandedNext = expandOccurrencePatterns(next);
    setSelectedIds(ids => ids.filter(id => expandedNext.some(component => component.id === id && isComponentDisplayVisible(component, storeState.componentVisibilityOverrides, storeState.hiddenComponentIds))));
    redoRef.current = [];
    setDirty(true);
    if (localSandbox && !saveBlocked.current) setLocalSaveStatus("saving");
    refreshHistory();
    setAiPreview(null);
    return true;
  }, [refreshHistory, document, localSandbox, loading, loadError, projectId, scenarioId, editorScope,setPlatformPreview]);

  const stagedActions=useRef(new Set<string>());
  const stagePrimitivePreview=useCallback((command:WorkspaceCommand)=>{
    if(activeScope.current!==editorScope||savingRequest.current||unconfirmedSave.current)throw Error('Workspace changed or save is in progress or unconfirmed. Nothing staged.');
    if(inspectorPendingRef.current)throw Error('Apply or cancel pending component fields before preparing another preview.');
    if(!document||!baseRevision||localSandbox||loading||loadError||saving||dirty||aiPreview||comparison||platformPreview||JSON.stringify(document)!==JSON.stringify(baseRevision.document))throw Error('Open a clean saved primitive model and resolve other previews first.');
    const next=primitiveDocument(command,document,baseRevision.id);
    const key=`geoai:primitive:${command.actionId}`;
    if(stagedActions.current.has(key)||sessionStorage.getItem(key))throw Error('Duplicate proposal replay rejected. Request a new proposal.');
    const errors=validateAttachments(next);if(errors.length)throw Error(errors.join(' '));
    sessionStorage.setItem(key,'reviewed');stagedActions.current.add(key);
    setPlatformPreview({source:document,document:next,label:`Proposed ${command.candidate?.category} · temporary · not applied or saved`,proposal:command});
  },[document,baseRevision,localSandbox,loading,loadError,saving,dirty,aiPreview,comparison,platformPreview,editorScope,setPlatformPreview]);
  const applyPrimitivePreview=useCallback((actionId:string)=>{
    const p=platformPreview;
    if(activeScope.current!==editorScope||unconfirmedSave.current||consumedPrimitiveActions.current.has(actionId)||inspectorPendingRef.current||savingRequest.current||!p?.proposal||p.proposal.actionId!==actionId||p.source!==document||dirty||saving||loading||loadError||aiPreview||comparison||!baseRevision)throw Error('Preview is no longer current. Nothing applied.');
    const next=primitiveDocument(p.proposal,document,baseRevision.id);
    if(!commit(next))throw Error('The existing editor rejected this addition.');
    consumedPrimitiveActions.current.add(actionId);
    draftSource.current = "ai_edit";
    setSelectedIds([p.proposal.candidate!.id]);
  },[platformPreview,document,dirty,saving,loading,loadError,aiPreview,comparison,baseRevision,commit,editorScope]);

  const updateComponent = useCallback((id: string, changes: Partial<EditableModelComponent>, source:"manual_edit"|"ai_edit"="manual_edit") => {
    if (!document) return false;
    const next = clone(document);
    const component = next.components.find((item) => item.id === id);
    if (!component) return false;
    if (component.geometry.kind === "cad_mesh" && (changes.geometry || changes.metadata || changes.material || (changes.transform && changes.transform.scale.some(v => v !== 1)))) { setEditError("CAD supports rigid transforms only. Parameter/material edits require reviewed regeneration."); return false; }
    if (component.locked && Object.keys(changes).some(key => key !== "locked" && key !== "visible")) { setEditError("OBJECT LOCKED · Unlock to edit."); return false; }
    if (changes.transform && (!changes.transform.position.every(Number.isFinite) || !changes.transform.rotation_deg.every(Number.isFinite) || !changes.transform.scale.every(value => Number.isFinite(value) && value > 0))) { setEditError("Transform values must be finite; scale must be greater than zero."); return false; }
    setEditError(null);
    Object.assign(component, changes);
    if (component.universal) {
      const edited = syncUniversalComponentEdits(component);
      Object.assign(component, evaluatedComponent(edited, "detailed"));
    }
    if (component.universal) syncHostedOpenings(next.components);
    const accepted=commit(next);
    if(accepted)draftSource.current=source;
    return accepted;
  }, [commit, document]);

  const commitTransforms = useCallback((changes: { id: string; transform: EditableModelComponent["transform"] }[]) => {
    if (!document) return;
    const next = clone(document);
    let changed = false;
    for (const patch of changes) {
      const component = next.components.find((c) => c.id === patch.id);
      const storeState = useProjectStore.getState();
      if (!component || component.locked || !isComponentDisplayVisible(component, storeState.componentVisibilityOverrides, storeState.hiddenComponentIds) || component.geometry.kind === "asset_instance") continue;
      if (component.geometry.kind === "cad_mesh" && patch.transform.scale.some(v => v !== 1)) { setEditError("CAD scaling requires reviewed parametric regeneration."); return; }
      if (!patch.transform.position.every(Number.isFinite) || !patch.transform.rotation_deg.every(Number.isFinite) || !patch.transform.scale.every((n) => Number.isFinite(n) && n > 0)) continue;
      if (JSON.stringify(component.transform) !== JSON.stringify(patch.transform)) { component.transform = clone(patch.transform); changed = true; }
    }
    if (changed) {
      syncHostedOpenings(next.components);
      commit(next);
    }
  }, [commit, document]);

  const replaceDocument = useCallback((next: EditableModelDocument, view: SandboxView = "grid", draft?: LocalSandboxDraft) => {
    saveBlocked.current = false;
    setRestoreError(null);
    setLocalSaveError(null);
    setSandboxViewState(view);
    if (draft) setLocalDraft(draft);
    setSelectedIds([]);
    commit(clone(next));
  }, [commit]);

  const nudgeSelected = useCallback((axis: 0 | 1 | 2, amount: number) => {
    if (!document || !selectedIds.length) return;
    const next = clone(document);
    const storeState = useProjectStore.getState();
    for (const component of next.components) {
      if (!selectedIds.includes(component.id) || component.locked || !isComponentDisplayVisible(component, storeState.componentVisibilityOverrides, storeState.hiddenComponentIds) || component.geometry.kind === "asset_instance") continue;
      const position = component.transform.position[axis] + amount;
      const snapped = snapMeters > 0 ? Math.round(position / snapMeters) * snapMeters : position;
      component.transform.position[axis] = Number(snapped.toFixed(3));
    }
    syncHostedOpenings(next.components);
    commit(next);
  }, [commit, document, selectedIds, snapMeters]);

  const transformSelected = useCallback((kind: "rotate" | "scale", amount: number) => {
    if (!document || !selectedIds.length) return;
    if (kind === "scale" && document.components.some(c => selectedIds.includes(c.id) && c.geometry.kind === "cad_mesh")) { setEditError("CAD scaling requires reviewed parametric regeneration."); return; }
    const next = clone(document);
    const storeState = useProjectStore.getState();
    for (const component of next.components) {
      if (!selectedIds.includes(component.id) || component.locked || !isComponentDisplayVisible(component, storeState.componentVisibilityOverrides, storeState.hiddenComponentIds) || component.geometry.kind === "asset_instance") continue;
      if (kind === "rotate") component.transform.rotation_deg[2] += amount;
      else component.transform.scale = component.transform.scale.map((v) => Math.max(0.05, Number((v * amount).toFixed(3)))) as [number, number, number];
    }
    commit(next);
  }, [commit, document, selectedIds]);

  const undo = useCallback(() => {
    setAiStatus(null);
    aiSequence.current += 1;
    const entry = undoRef.current.pop();
    if (!entry || !document) return;
    const previousDoc = applyJsonPatch(document, entry.inversePatch);
    draftVersion.current++; setSavedRevisionId(null); setPlatformPreview(null);
    validationSequence.current += 1;
    setLayoutValidation(null);
    setLastImpact(null);
    setAiPreview(null);
    const currentSiteOrder = useProjectStore.getState().siteEditOrder;
    if (redoSiteEditOrder.current !== currentSiteOrder) {
      redoRef.current = [];
      redoSiteEditOrder.current = currentSiteOrder;
    }
    redoRef.current.push(entry);
    trimHistoryStack(redoRef.current);
    setDocument(previousDoc);
    const storeState = useProjectStore.getState();
    const expandedPrev = expandOccurrencePatterns(previousDoc);
    setSelectedIds((ids) => ids.filter((id) => expandedPrev.some((c) => c.id === id && isComponentDisplayVisible(c, storeState.componentVisibilityOverrides, storeState.hiddenComponentIds))));
    setDirty(!baseRevision?.document || JSON.stringify(previousDoc) !== JSON.stringify(baseRevision.document));
    if (localSandbox && !saveBlocked.current) setLocalSaveStatus("saving");
    refreshHistory();
  }, [refreshHistory, document, localSandbox, baseRevision, setPlatformPreview]);

  const redo = useCallback(() => {
    if (redoSiteEditOrder.current !== useProjectStore.getState().siteEditOrder) return;
    setAiStatus(null);
    aiSequence.current += 1;
    const entry = redoRef.current.pop();
    if (!entry || !document) return;
    const nextDoc = applyJsonPatch(document, entry.forwardPatch);
    draftVersion.current++; setSavedRevisionId(null); setPlatformPreview(null);
    validationSequence.current += 1;
    setLayoutValidation(null);
    setLastImpact(null);
    setAiPreview(null);
    undoRef.current.push(entry);
    trimHistoryStack(undoRef.current);
    setDocument(nextDoc);
    const storeState = useProjectStore.getState();
    const expandedNext = expandOccurrencePatterns(nextDoc);
    setSelectedIds((ids) => ids.filter((id) => expandedNext.some((c) => c.id === id && isComponentDisplayVisible(c, storeState.componentVisibilityOverrides, storeState.hiddenComponentIds))));
    setDirty(!baseRevision?.document || JSON.stringify(nextDoc) !== JSON.stringify(baseRevision.document));
    if (localSandbox && !saveBlocked.current) setLocalSaveStatus("saving");
    refreshHistory();
  }, [refreshHistory, document, localSandbox, baseRevision, setPlatformPreview]);

  const undoServerPartEdit = useCallback(
    async (draftId: string) => {
      if (!projectId || localSandbox) {
        throw new Error("Server part-edit undo requires a persisted project.");
      }
      return api.post<{
        undone_occurrence_ids?: string[];
        remaining_undo_steps?: number;
        undo_stack_bytes?: number;
      }>(`/api/projects/${projectId}/part-edits/undo`, { draft_id: draftId });
    },
    [projectId, localSandbox],
  );

  const duplicateSelected = useCallback(() => {
    if (!document || !selectedIds.length) return;
    if (document.components.some(c => selectedIds.includes(c.id) && attachmentOf(c))) { setEditError("Add attached assemblies using the attachment controls so their references remain valid."); return; }
    if (document.components.some(c => selectedIds.includes(c.id) && c.geometry.kind === "cad_mesh")) { setEditError("CAD duplication requires a reviewed BIM assembly proposal."); return; }
    const next = clone(document);
    const copies = next.components.filter((c) => selectedIds.includes(c.id) && !c.locked).map((component) => ({
      ...clone(component),
      id: crypto.randomUUID(),
      name: `${component.name} copy`,
      transform: { ...component.transform, position: [component.transform.position[0] + snapMeters, component.transform.position[1] + snapMeters, component.transform.position[2]] as [number, number, number] },
    }));
    if (!copies.length) return;
    next.components.push(...copies);
    if (commit(next)) setSelectedIds(copies.map((item) => item.id));
  }, [commit, document, selectedIds, snapMeters]);

  const deleteSelected = useCallback(() => {
    if (!document || !selectedIds.length) return;
    const managed = document.components.filter(c => selectedIds.includes(c.id) && attachmentOf(c));
    if (managed.length) {
      if (managed.length !== selectedIds.length) { setEditError("Select attached assemblies separately from other objects for a deletion preview."); return; }
      try {
        let candidate=document;
        for(const id of new Set(managed.map(c=>attachmentOf(c)!))) candidate=previewAttachment(candidate,null,id);
        setComparison(null);setPlatformPreview({source:document,document:candidate,label:"Delete attached assembly"});setEditError(null);
        window.dispatchEvent(new Event("geoai:inspect-component"));
      } catch(e) { setEditError((e as Error).message); }
      return;
    }
    if (document.components.some(c => selectedIds.includes(c.id) && c.geometry.kind === "cad_mesh")) { setEditError("CAD deletion requires a reviewed BIM assembly proposal; hide components instead."); return; }
    const next = clone(document);
    next.components = next.components.filter((item) => !selectedIds.includes(item.id) || item.locked);
    if (next.components.length === document.components.length) return;
    syncHostedOpenings(next.components, selectedIds);
    if (commit(next)) setSelectedIds([]);
  }, [commit, document, selectedIds,setPlatformPreview]);

  const save = useCallback(async () => {
    if (activeScope.current !== editorScope) throw new Error("Editor scope changed. No save requested.");
    if (platformPreview || aiPreview || inspectorPendingRef.current) throw new Error("Apply or cancel pending component changes and previews before saving.");
    if (document) { const errors=validateAttachments(document); if(errors.length) throw new Error(errors.join(" ")); }
    if (localSandbox) { saveLocal(); return null; }
    if (!project || !document || !scenarioId || loading || loadError) throw new Error("Open a current project revision before saving.");
    if (!document.components.length) throw new Error("Add at least one 3D component or generate a 3D model before saving a model revision.");
    if (savingRequest.current) throw new Error("A save is already in progress.");
    if (saveConflict) throw new Error("Revision conflict. Draft retained. Review or copy your edits, then explicitly reload the latest revision before retrying.");
    if(unconfirmedSave.current)throw new Error("Previous Save is unconfirmed. Draft retained. Review server state and explicitly reload before another Save; no automatic retry.");
    if (!dirty) return baseRevision;
    if (document.project_id !== project.id || document.scenario_id !== scenarioId) throw new Error("Draft identity does not match the active project.");
    const reviewedDraft=specialistDraft.current;
    const specialist=reviewedDraft&&document.components.some(c=>reviewedDraft.addedIds.includes(c.id))?reviewedDraft:null;
    if(specialist&&!sameSavedDocument(specialist.document,document))throw Error('Specialist candidate changed after Apply. Undo those edits or request a new reviewed candidate before saving.');
    const request = {};
    savingRequest.current = request;
    const epoch = scopeEpoch.current, version = draftVersion.current;
    const snapshot = clone(document);
    const current = () => scopeEpoch.current === epoch && savingRequest.current === request;
    setSaving(true);
    setSaveError(null);
    setSaveConflict(false); setRefreshWarning(null); setSavedRevisionId(null);
    try {
      if (!specialist && snapshot.components.some(c => c.universal)) {
        await resolveNativeQuantities(snapshot.components);
        if (!current() || version !== draftVersion.current) throw new Error("Draft changed during geometry calculation. Save the current draft again.");
      }
      const result = await api.post<SaveResult>(
        `/api/projects/${project.id}/scenarios/${scenarioId}/model-revisions`,
        {
          base_revision_id: baseRevision?.id ?? null,
          document: snapshot,
          source: draftSource.current,
          ...(specialist?{specialist_preview:specialist.binding}:{}),
        },
      );
      if (!current()) throw new Error("The active project changed while saving. Reopen that project to confirm the saved revision.");
      if (!result || !Number.isSafeInteger(result.id) || result.id <= 0 || result.id === baseRevision?.id || !Number.isSafeInteger(result.revision_number) || result.revision_number <= (baseRevision?.revision_number ?? 0) || result.project_id !== project.id || result.scenario_id !== scenarioId || !sameSavedDocument(snapshot,result.document)) {
        unconfirmedSave.current=true;setSaveUnconfirmed(true);
        throw new Error("Save response did not confirm the submitted model, project and revision. Draft retained. A server write may have occurred; review server state before reloading or retrying.");
      }
      setBaseRevision(result);
      specialistDraft.current=null;
      setRevisions((items) => [result, ...items.filter(item=>item.id!==result.id)]);
      const unchanged = draftVersion.current === version;
      if (unchanged) setDocument(result.document);
      setLastImpact(result.impact);
      setDirty(!unchanged);
      if (unchanged) setSavedRevisionId(result.id);
      if(unchanged&&draftSource.current==="ai_edit")setAiStatus(`AI changes saved in revision ${result.id} · no engineering approval granted`);
      setAiPreview(null);
      if (unchanged) { undoRef.current = []; redoRef.current = []; setHistoryState({ canUndo: false, canRedo: false, undoBufferBytes: 0 }); }
      aiSequence.current++; validationSequence.current++;
      try { await onSaved(); } catch { if (current()) setRefreshWarning("Revision saved, but project details could not refresh. Your saved revision is confirmed."); }
      return result;
    } catch (error) {
      if (current()) { setSaveError(error instanceof Error ? error.message : "Save failed"); setSaveConflict(typeof error === "object" && error !== null && "status" in error && error.status === 409); }
      throw error;
    } finally {
      if (current()) { savingRequest.current = null; setSaving(false); }
    }
  }, [aiPreview, baseRevision, document, localSandbox, onSaved, project, scenarioId, saveLocal, platformPreview, loading, loadError, dirty, saveConflict, editorScope]);
  useEffect(()=>{
    if(localSandbox)return;
    const flush=()=>{void save().catch(()=>undefined);};
    window.addEventListener("geoai:save-model-revision",flush);
    return()=>window.removeEventListener("geoai:save-model-revision",flush);
  },[save,localSandbox]);

  const previewAiEdit = useCallback(async (prompt: string) => {
    if (activeScope.current !== editorScope) throw new Error("Editor scope changed. No proposal requested.");
    if (!project || !document || !baseRevision || !scenarioId || loading || loadError || savingRequest.current || unconfirmedSave.current || platformPreview || comparison || inspectorPendingRef.current) throw new Error("Open a clean current revision and resolve other operations first.");
    if(dirty) throw new Error("Save the current draft before preparing a proposal.");
    const sequence=++aiSequence.current;
    specialistPending.current=null;aiApproval.current=null; setAiPreview(null);setAiStatus("Requesting proposal · no draft changes");
    try {
    const preview = await api.post<AiPreview>(
      `/api/projects/${project.id}/scenarios/${scenarioId}/model-revisions/${baseRevision.id}/ai-edit`,
      { prompt },
    );
    if(sequence!==aiSequence.current || activeScope.current!==editorScope || inspectorPendingRef.current || savingRequest.current)throw new Error("The model changed or the proposal identity is invalid. Request a new proposal.");
    const candidate = validateAiEditPreview(preview,document,baseRevision.id);
    preview.candidate_document=candidate;
    aiApproval.current={sequence,source:document,preview:clone(preview)};
    setAiPreview(preview);
    setAiStatus(preview.validation_errors.length?"Proposal rejected by validation · nothing applied":"Proposal validated for preview · explicit Apply required");
    return preview;
    } catch(e) { if(sequence===aiSequence.current)setAiStatus(e instanceof Error?e.message:"Proposal failed. Draft retained."); throw e; }
  }, [baseRevision, project, scenarioId, dirty, loading, loadError, platformPreview, comparison, editorScope,document]);

  const acceptAiPreview = useCallback(() => {
    const approval=aiApproval.current;
    if (!aiPreview || !approval || approval.sequence!==aiSequence.current || approval.source!==document || activeScope.current!==editorScope || unconfirmedSave.current || inspectorPendingRef.current || savingRequest.current || loading || loadError || comparison || platformPreview || aiPreview.validation_errors.length || dirty || aiPreview.base_revision_id!==baseRevision?.id) { setEditError("Proposal is invalid, stale or conflicts with pending work. Nothing applied."); return false; }
    try {
      const candidate=validateAiEditPreview(approval.preview,document!,baseRevision!.id);
      if (JSON.stringify(aiPreview)!==JSON.stringify(approval.preview)) throw Error("Proposal changed after review. Nothing applied.");
      if (!commit(candidate)) return false;
      aiApproval.current=null;
      setAiStatus("Proposal applied to draft · explicit Save required");
      draftSource.current = "ai_edit";
      // Provider estimates are not verified engineering-result provenance.
      setLastImpact(null);
      return true;
    } catch(e) { setEditError(e instanceof Error?e.message:"Proposal rejected."); return false; }
  }, [aiPreview, commit, dirty, baseRevision,document,editorScope,loading,loadError,comparison,platformPreview]);

  const previewSpecialist=useCallback(async(version:string,hashes:Omit<SpecialistRequest,'scenario_id'|'source_revision_id'>)=>{
    if(!/^[A-Za-z0-9_.:-]{1,128}$/.test(version)||activeScope.current!==editorScope||!project||!scenarioId||!document||document.project_id!==project.id||document.scenario_id!==scenarioId||!baseRevision||dirty||loading||loadError||savingRequest.current||unconfirmedSave.current||inspectorPendingRef.current||platformLive.current||aiPreview||comparison)throw Error('Open a clean saved revision and resolve pending work before specialist preview.');
    const request={...hashes,scenario_id:scenarioId,source_revision_id:baseRevision.id,require_approved:false},epoch=scopeEpoch.current,versionAtRequest=draftVersion.current,token={};
    aiSequence.current++;specialistPending.current=token;setAiStatus('Generating specialist candidate · no revision is being saved');
    try{
      const raw=await boundedSpecialistRequest(api.post<SpecialistCandidate>(`/api/projects/${project.id}/proposals/versions/${encodeURIComponent(version)}/draft-preview`,request));
      if(specialistPending.current!==token||scopeEpoch.current!==epoch||draftVersion.current!==versionAtRequest||activeScope.current!==editorScope||savingRequest.current||inspectorPendingRef.current||platformLive.current)throw Error('Workspace changed or request canceled. Candidate discarded.');
      const candidate=verifySpecialistCandidate(raw,document,baseRevision.id,version,request);
      if(specialistApplied.current.has(candidate.candidate_id))throw Error('Candidate already applied. Request a new proposal version.');
      setPlatformPreview({source:document,document:candidate.candidate_document,label:'Specialist candidate · preview only · not applied or saved',specialist:candidate});
      setAiStatus('Specialist candidate ready · review differences and approve before Apply');
      return candidate;
    }catch(e){if(specialistPending.current===token)setAiStatus(e instanceof Error?e.message:'Candidate generation failed. Draft unchanged.');throw e;}
    finally{if(specialistPending.current===token)specialistPending.current=null;}
  },[project,scenarioId,document,baseRevision,dirty,loading,loadError,editorScope,aiPreview,comparison,setPlatformPreview]);
  const applySpecialist=useCallback(async()=>{
    const preview=platformLive.current,c=preview?.specialist;
    if(!c||c.project_id!==editorScope.projectId||c.scenario_id!==editorScope.scenarioId||c.source_revision_id!==baseRevision?.id||specialistRendered.current!==c.candidate_id||preview!==platformPreview||preview.source!==document||activeScope.current!==editorScope||dirty||inspectorPendingRef.current||savingRequest.current||unconfirmedSave.current||specialistPending.current||specialistApplied.current.has(c.candidate_id))throw Error('Specialist preview is stale, not rendered or busy. Nothing applied.');
    const token={},epoch=scopeEpoch.current,version=draftVersion.current;specialistPending.current=token;setAiStatus('Recording concept review and rechecking saved source · not applied');
    const current=()=>specialistPending.current===token&&platformLive.current===preview&&scopeEpoch.current===epoch&&draftVersion.current===version&&!inspectorPendingRef.current&&!savingRequest.current;
    try{
      await boundedSpecialistRequest(api.post(`/api/projects/${c.project_id}/proposals/approve`,c.approval));
      if(!current())throw Error('Review canceled or workspace changed. No draft change applied.');
      const verified=await boundedSpecialistRequest(api.post<SpecialistCandidate>(`/api/projects/${c.project_id}/proposals/versions/${encodeURIComponent(c.proposal_version_id)}/draft-preview`,specialistRequest(c.binding,true)));
      if(!current())throw Error('Workspace changed during review. Nothing applied.');
      const v=verifySpecialistCandidate(verified,document!,c.source_revision_id,c.proposal_version_id,c.binding);
      if(v.candidate_id!==c.candidate_id||v.candidate_hash!==c.candidate_hash||v.source_hash!==c.source_hash||!sameSavedDocument(v.candidate_document,c.candidate_document))throw Error('Candidate changed during review. Request a fresh preview.');
      if(!commit(v.candidate_document))throw Error('Existing editor rejected the candidate.');
      specialistApplied.current.add(c.candidate_id);specialistDraft.current={binding:c.binding,document:structuredClone(v.candidate_document),addedIds:[...c.added_component_ids]};draftSource.current='ai_edit';setAiStatus('Specialist candidate applied to draft · explicit Save required');return true;
    }catch(e){if(current())setAiStatus(e instanceof Error?e.message:'Specialist Apply failed. Existing draft unchanged.');throw e;}
    finally{if(specialistPending.current===token)specialistPending.current=null;}
  },[platformPreview,document,editorScope,dirty,commit,baseRevision?.id]);
  const rejectSpecialist=useCallback(()=>{specialistPending.current=null;setPlatformPreview(null);setAiStatus('Specialist preview rejected or canceled · existing model unchanged');},[setPlatformPreview]);
  const clearOwnedPreview=useCallback((expected:NonNullable<typeof platformPreviewState>)=>{if(platformLive.current===expected)setPlatformPreview(null);},[setPlatformPreview]);
  const previewAuthoredProposal=useCallback(async(request:AuthoringRequest,instruction?:string)=>{
    if(activeScope.current!==editorScope||!projectId||!document||!baseRevision||request.scenario_id!==scenarioId||request.source_revision_id!==baseRevision.id||dirty||loading||loadError||savingRequest.current||unconfirmedSave.current||inspectorPendingRef.current||platformLive.current||aiPreview||comparison)throw Error('Open a clean saved revision and resolve other previews before authoring.');
    const epoch=scopeEpoch.current,version=draftVersion.current,token={};specialistPending.current=token;authoringCancel.current={id:request.client_request_id,token};aiSequence.current++;
    try{
      let raw:AuthoringReview,confirmed=request;
      if(instruction!==undefined){
        const reply=await boundedSpecialistRequest(api.post<{request:AuthoringRequest;review:AuthoringReview;provider:string;model:string;persisted:boolean}>(`/api/projects/${projectId}/specialist-proposals/suggest`,{request,instruction}),55000,'AI review timed out. Inputs retained; no model applied or saved. Inspect the request before retrying.');
        if(reply.provider!=='gemini'||reply.model!=='gemini-2.5-flash'||reply.persisted!==false||!reply.request)throw Error('AI review identity was not confirmed. Nothing applied.');
        const stable=(r:AuthoringRequest)=>[r.client_request_id,r.scenario_id,r.source_revision_id,r.site_selection_version_id,r.site_profile_version_id,r.units,r.boxes.map(b=>[b.id,b.dimensions,b.center,b.heading_deg])];
        if(JSON.stringify(stable(request))!==JSON.stringify(stable(reply.request)))throw Error('AI changed explicit geometry or source identity. Nothing applied.');
        confirmed=reply.request;raw=reply.review;
      }else raw=await boundedSpecialistRequest(api.post<AuthoringReview>(`/api/projects/${projectId}/specialist-proposals/validate`,request));
      if(specialistPending.current!==token||scopeEpoch.current!==epoch||draftVersion.current!==version||activeScope.current!==editorScope||inspectorPendingRef.current||savingRequest.current||platformLive.current)throw Error('Authoring inputs or workspace changed. Review discarded.');
      const review=verifyAuthoringReview(raw,document,confirmed),preview={source:document,document:review.candidate_document,label:instruction!==undefined?'AI-assisted explicit geometry review · no proposal or model saved':'Human-authored input review · no proposal version or model revision saved',authoring:review};setPlatformPreview(preview);return {review,preview,request:confirmed};
    }finally{if(specialistPending.current===token)specialistPending.current=null;if(authoringCancel.current?.token===token)authoringCancel.current=null;}
  },[editorScope,projectId,document,baseRevision,scenarioId,dirty,loading,loadError,aiPreview,comparison,setPlatformPreview]);
  const createAuthoredProposal=useCallback(async(request:AuthoringRequest,reviewHash:string)=>{
    const preview=platformLive.current,review=preview?.authoring;
    if(activeScope.current!==editorScope||!projectId||!review||preview.source!==document||review.review_hash!==reviewHash||review.client_request_id!==request.client_request_id||request.scenario_id!==scenarioId||request.source_revision_id!==baseRevision?.id||dirty||inspectorPendingRef.current||savingRequest.current||specialistPending.current||unconfirmedSave.current)throw Error('Review the exact current authoring inputs before creating a proposal.');
    const epoch=scopeEpoch.current,version=draftVersion.current,token={};specialistPending.current=token;authoringCancel.current={id:request.client_request_id,token};
    try{
      const result=await boundedSpecialistRequest(api.post<AuthoringCreated>(`/api/projects/${projectId}/specialist-proposals`,{...request,review_hash:reviewHash}),15000,'Proposal creation timed out. Proposal metadata may exist; retry this same creation key. No model Apply or Save was requested.');
      if(specialistPending.current!==token||scopeEpoch.current!==epoch||draftVersion.current!==version||activeScope.current!==editorScope||platformLive.current!==preview)throw Error('Workspace changed or creation canceled. A proposal may exist in the original project; no model was applied.');
      const view=result?.proposal;
      if(result.project_id!==projectId||result.scenario_id!==scenarioId||result.source_revision_id!==baseRevision?.id||result.client_request_id!==request.client_request_id||result.model_persisted!==false||!view||view.id!==review.reserved_proposal_version_id||view.content?.context?.modelRevisionId!==String(baseRevision.id)||view.content?.context?.scenarioId!==String(scenarioId)||!['READY_FOR_REVIEW','APPROVED'].includes(view.status)||!view.current)throw Error('Proposal creation was not confirmed for the reviewed context. Keep this request key for recovery; no model was applied.');
      setPlatformPreview(null);return result;
    }finally{if(specialistPending.current===token)specialistPending.current=null;if(authoringCancel.current?.token===token)authoringCancel.current=null;}
  },[editorScope,projectId,document,scenarioId,baseRevision,dirty,setPlatformPreview]);

  const select = useCallback((id: string | null, additive = false) => {
    if ((!id && !selectedIds.length) || (!additive && id === selectedIds[0] && selectedIds.length === 1)) return;
    // Additive clicking the active object removes it, changing the inspector's
    // primary object just as selecting another object does.
    if ((id !== selectedIds[0] || additive && id === selectedIds[0]) && inspectorPendingRef.current && !window.confirm("Discard pending component fields and change selection?")) return;
    if (!id) return setSelectedIds([]);
    const storeState = useProjectStore.getState();
    const targetComp = findExpandedComponentById(document, id);
    if (!targetComp || !isComponentDisplayVisible(targetComp, storeState.componentVisibilityOverrides, storeState.hiddenComponentIds)) return;
    setSelectedIds((current) => additive
      ? current.includes(id) ? current.filter((item) => item !== id) : [...current, id]
      : [id]);
  }, [document, selectedIds]);

  const loadLayoutIntelligence = useCallback(async () => {
    if (!project || !scenarioId || !baseRevision) return null;
    const base = `/api/projects/${project.id}/scenarios/${scenarioId}/structural-layout/${baseRevision.id}`;
    const sequence = ++validationSequence.current;
    const [validation, options, imported] = await Promise.all([
      api.get<StructuralLayoutValidation>(`${base}/validation`),
      api.get<{ alternatives: StructuralAlternative[] }>(`${base}/alternatives`),
      api.get<{ results: StructuralAnalysisResult[] }>(`${base}/analysis-results`),
    ]);
    if (sequence !== validationSequence.current) return null;
    if (!dirty) setLayoutValidation(validation);
    setAlternatives(options.alternatives);
    setAnalysisResults(imported.results);
    return validation;
  }, [baseRevision, dirty, project, scenarioId]);

  const validateDraft = useCallback(async () => {
    if (!project || !scenarioId || !document) throw new Error("Generate or open a layout first.");
    const sequence = ++validationSequence.current;
    const result = await api.post<StructuralLayoutValidation>(`/api/projects/${project.id}/scenarios/${scenarioId}/structural-layout/validate`, { document });
    if (sequence !== validationSequence.current) throw new Error("Draft changed while validation was pending. Run checks again.");
    setLayoutValidation(result);
    return result;
  }, [document, project, scenarioId]);

  const updateRulePreset = useCallback((key: string, value: number) => {
    if (!document || !Number.isFinite(value) || value < 0) return;
    const next = clone(document);
    next.structural_layout = { ...next.structural_layout, rule_preset: { ...next.structural_layout?.rule_preset, [key]: value } };
    commit(next);
  }, [commit, document]);

  const importAnalysisResults = useCallback(async (file: File) => {
    if (!project || !scenarioId || !baseRevision || dirty) throw new Error("Open a saved revision before importing results.");
    if (file.size > 5 * 1024 * 1024) throw new Error("Analysis result must be smaller than 5 MB.");
    const epoch = scopeEpoch.current, version = draftVersion.current;
    const payload: unknown = JSON.parse(await file.text());
    if (scopeEpoch.current !== epoch || draftVersion.current !== version || activeScope.current !== editorScope) throw new Error("Model changed before import. Nothing submitted.");
    const result = await api.post<StructuralAnalysisResult>(`/api/projects/${project.id}/scenarios/${scenarioId}/structural-layout/${baseRevision.id}/analysis-results`, payload);
    if (scopeEpoch.current !== epoch || draftVersion.current !== version) throw new Error("Model changed during import. Reopen the saved revision to inspect the result.");
    setAnalysisResults((current) => [result, ...current]);
  }, [baseRevision, dirty, project, scenarioId, editorScope]);

  const approveLayout = useCallback(async () => {
    if (!project || !scenarioId || !baseRevision || dirty) throw new Error("Save the current layout before approving it.");
    const epoch = scopeEpoch.current, version = draftVersion.current;
    const result = await api.post<{ validation: StructuralLayoutValidation }>(`/api/projects/${project.id}/scenarios/${scenarioId}/structural-layout/${baseRevision.id}/approve`);
    if (scopeEpoch.current !== epoch || draftVersion.current !== version) throw new Error("Model changed during the request. No current draft approval is displayed.");
    setLayoutValidation(result.validation);
    return result;
  }, [baseRevision, dirty, project, scenarioId]);

  const exportAnalysisPackage = useCallback(async () => {
    if (!project || !scenarioId || !baseRevision || dirty) throw new Error("Save and approve the current revision before export.");
    const epoch = scopeEpoch.current, version = draftVersion.current;
    const result = await api.get(`/api/projects/${project.id}/scenarios/${scenarioId}/structural-layout/${baseRevision.id}/analysis-package`);
    if (scopeEpoch.current !== epoch || draftVersion.current !== version) throw new Error("Model changed while preparing export. Nothing downloaded.");
    const url = URL.createObjectURL(new Blob([JSON.stringify(result, null, 2)], { type: "application/json" }));
    const link = window.document.createElement("a");
    link.href = url;
    link.download = `structural-analysis-revision-${baseRevision.id}.json`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }, [baseRevision, dirty, project, scenarioId]);

  const addStructuralComponent = useCallback((category: StructuralElementType, position?: [number, number, number]) => {
    if (!document) return;
    const next = clone(document);
    const size = COMPONENT_SIZES[category] ?? [1, 1, 1];
    const id = crypto.randomUUID();
    next.components.push({...boxComponent(category,id,size,position??[0,0,size[2]/2]),name:`${category.replaceAll('_',' ')} ${next.components.length+1}`});
    commit(next);
    setSelectedIds([id]);
  }, [commit, document]);

  const insertUniversalComponents = useCallback(
    (componentsToInsert: EditableModelComponent[], opts?: { selectAll?: boolean }) => {
      if (!document || componentsToInsert.length === 0) return false;
      const next = clone(document);
      const existingIds = new Set(next.components.map((c) => c.id));
      const appendedIds: string[] = [];
      for (const raw of componentsToInsert) {
        const comp = clone(raw);
        if (existingIds.has(comp.id)) {
          const idx = next.components.findIndex((c) => c.id === comp.id);
          if (idx >= 0) next.components[idx] = comp;
        } else {
          next.components.push(comp);
          existingIds.add(comp.id);
        }
        appendedIds.push(comp.id);
      }
      const accepted = commit(next);
      if (accepted && appendedIds.length > 0) {
        setSelectedIds(opts?.selectAll ? appendedIds : [appendedIds[0]]);
      }
      return accepted;
    },
    [commit, document],
  );

  const replaceHardwareComponent = useCallback(
    (id: string, replacement: EditableModelComponent) => {
      if (!document) return false;
      const next = clone(document);
      const idx = next.components.findIndex((c) => c.id === id);
      if (idx < 0) return false;
      next.components[idx] = clone(replacement);
      const accepted = commit(next);
      if (accepted) setSelectedIds([replacement.id]);
      return accepted;
    },
    [commit, document],
  );

  const regenerateHardwareAssembly = useCallback(
    (assemblyId?: string) => {
      if (!document) return false;
      const rebuilt = regenerateBoltedPlateAssembliesInDoc(document, assemblyId);
      return commit(rebuilt);
    },
    [commit, document],
  );

  const syncDetailingHost = useCallback(
    async (hostComponentId?: string) => {
      if (!document) return { synced_count: 0, preserved_overrides: [] as string[], override_conflicts: [] as { component_id: string; reason: string }[] };
      const res = await api.post<{
        document: EditableModelDocument;
        synced_count: number;
        preserved_overrides: string[];
        override_conflicts: { component_id: string; reason: string }[];
      }>("/api/catalog/detailing/sync-host", {
        document,
        host_component_id: hostComponentId ?? null,
      });
      if (res?.document) {
        commit(res.document);
      }
      return {
        synced_count: res?.synced_count ?? 0,
        preserved_overrides: res?.preserved_overrides ?? [],
        override_conflicts: res?.override_conflicts ?? [],
      };
    },
    [commit, document],
  );

  const recalculateTerrainFoundations = useCallback(
    async (opts?: { groundDeltaM?: number }) => {
      if (!document) return { recalculated_assemblies: 0 };
      const res = await api.post<{
        document: EditableModelDocument;
        recalculated_assemblies: number;
      }>("/api/catalog/geotech/recalculate", {
        document,
        ground_delta_m: opts?.groundDeltaM ?? null,
      });
      if (res?.document) {
        commit(res.document);
      }
      return { recalculated_assemblies: res?.recalculated_assemblies ?? 0 };
    },
    [commit, document],
  );

  const analyzeUniversalStructure = useCallback(
    async (opts?: { lateralWindKn?: number }) => {
      if (!document) return null;
      const res = await api.post<{
        status: string;
        connectivity: { passed: boolean; connected_islands: number; warnings: string[] };
        equilibriumProof?: { verified: boolean; maxResidualKn: number; totalVerticalReactionKn: number };
        maxLateralDispMm?: number;
        maxVerticalDispMm?: number;
        summary?: { maxUtilizationRatio: number; governingComponentId: string; supportReactionTotalFzKn: number };
        codeChecks?: Record<string, { governing_utilization: number; code_standard: string; passed: boolean }>;
      }>("/api/catalog/structural/analyze", {
        components: document.components,
        lateral_wind_kn: opts?.lateralWindKn ?? 0,
        annotate_components: true,
      });
      if (res?.codeChecks) {
        const nextComponents = document.components.map((comp) => {
          const chk = res.codeChecks?.[comp.id];
          if (!chk || !comp.universal) return comp;
          return {
            ...comp,
            universal: {
              ...comp.universal,
              engineering: {
                ...comp.universal.engineering,
                engineering_status: "analytically_verified",
                evidence: `${chk.code_standard} util=${(chk.governing_utilization * 100).toFixed(1)}%`,
              },
              bim: {
                ...comp.universal.bim,
                properties: {
                  ...comp.universal.bim.properties,
                  CodeUtilizationRatio: chk.governing_utilization,
                },
              },
            },
          };
        });
        commit({ ...document, components: nextComponents });
      }
      return res;
    },
    [commit, document],
  );

  const updateArchFloorHeight = useCallback(
    async (newFloorHeightM: number) => {
      if (!document) return null;
      const res = await api.post<{
        document: EditableModelDocument;
        updated_components: number;
        updated_walls: number;
      }>("/api/catalog/arch/update-floor-height", {
        document,
        new_floor_height_m: newFloorHeightM,
      });
      if (res?.document) {
        commit(res.document);
      }
      return res;
    },
    [commit, document],
  );

  const rerouteMepSegment = useCallback(
    async (componentId: string, opts?: { dzOffsetM?: number; dyOffsetM?: number }) => {
      if (!document) return null;
      const res = await api.post<{
        document: EditableModelDocument;
        rerouted_component_id: string;
        new_length_m: number;
        coordination_audit?: { passed: boolean; hard_clash_count: number; clearance_breaches: unknown[]; clash_count: number };
      }>("/api/catalog/mep/reroute", {
        document,
        component_id: componentId,
        dz_offset_m: opts?.dzOffsetM ?? 0,
        dy_offset_m: opts?.dyOffsetM ?? 0,
      });
      if (res?.document) {
        commit(res.document);
      }
      return res;
    },
    [commit, document],
  );

  const impact = useMemo(() => {
    if (document?.components.length && document.components.every(component => component.quantity?.included === false)) return null;
    return lastImpact ?? estimateDocument(document);
  }, [document, lastImpact]);
  const selected = useMemo(() => {
    if (!document || !selectedIds[0]) return null;
    return findExpandedComponentById(document, selectedIds[0]);
  }, [document, selectedIds]);
  const revisionDocument = useCallback(async (id: number) => {
    if (!project || !scenarioId) throw new Error("Open a saved project revision first.");
    const epoch = scopeEpoch.current;
    const result = await api.get<ModelRevision>(`/api/projects/${project.id}/scenarios/${scenarioId}/model-revisions/${id}`);
    if (scopeEpoch.current !== epoch || activeScope.current !== editorScope) throw new Error("Project changed while reading the revision. Nothing restored.");
    if (result.id !== id || result.project_id !== project.id || result.scenario_id !== scenarioId || !result.document || result.document.project_id !== project.id || result.document.scenario_id !== scenarioId) throw new Error("Revision document identity is unavailable or invalid.");
    const {placement} = await api.get<{placement:{longitude:number;latitude:number;elevation:number|null;offset:number;heading:number}|null}>(`/api/projects/${project.id}/engineering/placements/${id}`);
    if (scopeEpoch.current !== epoch || activeScope.current !== editorScope) throw new Error("Project changed while reading placement. Nothing restored.");
    return placement && placement.elevation !== null ? { ...result.document, origin:{lng:placement.longitude,lat:placement.latitude,elevation_m:placement.elevation+placement.offset,heading_deg:placement.heading} } : result.document;
  },[project,scenarioId,editorScope]);

  const restoreToSaved = useCallback(() => {
    if (!baseRevision?.document) return;
    draftVersion.current++;
    setSavedRevisionId(null);
    setPlatformPreview(null);
    aiSequence.current += 1;
    aiApproval.current = null;
    setAiPreview(null);
    setAiStatus(null);
    setEditError(null);
    setSaveConflict(false);
    setSaveUnconfirmed(false);
    setInspectorPending(false);
    setLastImpact(null);
    validationSequence.current += 1;
    undoRef.current = [];
    redoRef.current = [];
    setHistoryState({ canUndo: false, canRedo: false, undoBufferBytes: 0 });
    const restored = clone(baseRevision.document);
    setDocument(restored);
    setSelectedIds((ids) => ids.filter((id) => restored.components.some((c) => c.id === id)));
    setDirty(false);
  }, [baseRevision, setInspectorPending, setPlatformPreview]);

  useEffect(() => {
    window.addEventListener("geoai:guided-restore-model", restoreToSaved);
    return () => window.removeEventListener("geoai:guided-restore-model", restoreToSaved);
  }, [restoreToSaved]);

  useEffect(() => {
    const refreshRevision = (event: Event) => {
      const detail = (event as CustomEvent<{
        projectId?: number;
        scenarioId?: number;
        kind?: string;
        forceRefresh?: boolean;
      }>).detail;
      if (detail?.projectId && detail.projectId !== projectId) return;
      if (localSandbox || savingRequest.current) return;
      const forceRefresh = Boolean(
        detail?.forceRefresh ||
          detail?.kind === "universal_structure_synthesized" ||
          detail?.kind === "master_build_0_to_100",
      );
      if (!forceRefresh && (inspectorPendingRef.current || dirty)) return;
      if (forceRefresh) {
        setInspectorPending(false);
        setDirty(false);
      }
      setSaveError(null);
      setModelReadVersion((version) => version + 1);
    };
    window.addEventListener("geoai:model-revision-refresh", refreshRevision);
    window.addEventListener("geoai:model-updated", refreshRevision);
    return () => {
      window.removeEventListener("geoai:model-revision-refresh", refreshRevision);
      window.removeEventListener("geoai:model-updated", refreshRevision);
    };
  }, [projectId, localSandbox, dirty, setInspectorPending]);

  return {
    document, baseRevision, revisions, selected, selectedIds, select, selectMany: (ids: string[]) => { if(ids[0]!==selectedIds[0]&&inspectorPendingRef.current&&!window.confirm("Discard pending component fields and change selection?"))return; setSelectedIds([...new Set(ids)].filter(id => Boolean(findExpandedComponentById(document, id)))); }, tool, setTool,
    comparison, setComparison, revisionDocument, platformPreview, setPlatformPreview,
    coordinateMode, setCoordinateMode, pivotMode, setPivotMode, rotationSnap, setRotationSnap, scaleSnap, setScaleSnap, editError, setEditError, saveError,
    snapMeters, setSnapMeters, dirty, saving, loading, loadError, saveConflict, saveUnconfirmed, savedRevisionId, refreshWarning, inspectorPending, setInspectorPending,
    retryModelLoad:()=>{if(saving)return; if((dirty||inspectorPending||platformPreview||aiPreview)&&!window.confirm("Discard the current draft and previews and load the latest saved revision?"))return; setModelReadVersion(v=>v+1);}, aiPreview, aiStatus, impact,
    updateComponent, nudgeSelected, transformSelected, duplicateSelected, deleteSelected,
    commitTransforms, replaceDocument, commit, sandboxView, setSandboxView, localSaveStatus, localSaveError, restoreError, localDraft,
    undo, redo, undoServerPartEdit, canUndo: historyState.canUndo, canRedo: historyState.canRedo && historyState.redoSiteOrder === siteEditOrder,
    undoOrder: historyState.undoOrder,
    redoOrder: historyState.redoSiteOrder === siteEditOrder ? historyState.redoOrder : undefined,
    undoBufferBytes: historyState.undoBufferBytes,
    save, previewAiEdit, acceptAiPreview, rejectAiPreview: () => { aiSequence.current++; aiApproval.current=null; setAiPreview(null);setAiStatus("Proposal canceled · existing draft unchanged"); },
    layoutValidation, alternatives, loadLayoutIntelligence, approveLayout,
    addStructuralComponent,
    insertUniversalComponents, replaceHardwareComponent, regenerateHardwareAssembly, syncDetailingHost, recalculateTerrainFoundations, analyzeUniversalStructure, updateArchFloorHeight, rerouteMepSegment,
    stagePrimitivePreview,applyPrimitivePreview,
    previewSpecialist,applySpecialist,rejectSpecialist,
    previewAuthoredProposal,createAuthoredProposal,clearOwnedPreview,cancelAuthoringRequest:(id:string)=>{const current=authoringCancel.current;if(current?.id===id&&specialistPending.current===current.token)specialistPending.current=null;},
    specialistPreviewReady:!!platformPreview?.specialist&&specialistRenderedId===platformPreview.specialist.candidate_id,
    exportAnalysisPackage,
    validateDraft, updateRulePreset, importAnalysisResults, analysisResults,
    canPersist: Boolean(scenarioId && !localSandbox),
  };
}

export type EditableModelEditor = ReturnType<typeof useEditableModelEditor>;
