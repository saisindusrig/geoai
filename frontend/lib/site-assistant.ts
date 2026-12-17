import { authenticatedFetch } from "./api";
import { assertSession, sessionRevision } from "./firebase-auth";
import { parseApiErrorPayload } from "./api-errors";

export type AssistantContext = { project_id: number | null; revision_id: number | null; selected_ids: string[]; dirty: boolean };
export type EngineeringCheckItem = { check: string; demand: string; capacity: string; utilization: number; status: "PASS" | "WARNING" | "FAIL" };
export type VerifyPhase = { title: string; status: "done" | "repaired" | "warning" | "pending"; detail: string };
export type MasterBuildStage = {
  stage_index: number;
  progress_pct: number;
  tier_key: string;
  title: string;
  lod_range: string;
  engineering_focus: string;
  component_count: number;
  cumulative_components: number;
  sample_components: string[];
};
export type MistakeAuditItem = {
  id: string;
  title: string;
  severity: string;
  status: "PASS" | "WARN" | "RISK";
  finding: string;
  remediation: string;
};
export type ArchitectureMassingOption = {
  massingStyle: string;
  label: string;
  podiumFloors?: number;
  totalFloors: number;
  footprintWidthM: number;
  footprintDepthM: number;
  coveragePct: number;
  far: number;
  facadeBearingDeg: number;
  entranceFrontage: string;
  corePlacementSide?: string;
  shadedFacadeSide?: string;
  solarAlignmentScore?: number;
  frontageFitScore?: number;
  setbackCompliant?: boolean;
  treePreservationOk?: boolean;
  bestFor: string;
  generatePrompt?: string;
};
export type SiteDiagramData = {
  parcelPolygonEnu?: [number, number][];
  buildablePolygonEnu?: [number, number][];
  treeCirclesEnu?: [number, number, number][];
  primaryFrontageSide?: string;
  serviceAccessSide?: string;
  noisyEdges?: string[];
  downslopeBearingDeg?: number;
  winterNoonAzimuthDeg?: number;
  summerNoonAzimuthDeg?: number;
  optimalSolarAxisDeg?: number;
  halfExtentM?: number;
};
export type EvidenceBoundaryItem = {
  field: string;
  status: string;
  rule: string;
};
export type TradeoffOption = {
  id: string;
  title: string;
  archetype: string;
  foundationType: string;
  siteFitScore: number;
  keySpec: string;
  tradeoffNote: string;
  recommended: boolean;
  costCrInr: number;
  costMUsd: number;
  concreteM3: number;
  steelTonnes: number;
  embodiedCarbonTco2e: number;
  durationMonths: number;
  generatePrompt: string;
};
export type StepPlanItem = {
  id?: string;
  title: string;
  status: "pending" | "in_progress" | "done" | "failed" | "skipped";
  detail?: string;
};
export type PlanComponentMapping = {
  role: string;
  catalog_id: string;
  variant_id?: string | null;
  rationale: string;
};
export type PlannedProjectZone = {
  zone_id: string;
  title: string;
  engine: "master_structure" | "universal_blueprint";
  registry_or_assembly_hint?: string;
  dimensions_summary?: string;
  origin_offset_m?: [number, number, number] | number[];
  role_in_project?: string;
};
export type ClarificationQuestionItem = {
  id: string;
  question: string;
  whyItMatters?: string | null;
  options: string[];
  recommendedIndex?: number;
  allowMultiple?: boolean;
};
export type EngineeringClarificationArtifact = {
  kind?: "engineering_clarification";
  clarificationId?: string;
  projectId?: number | null;
  title: string;
  contextSummary: string;
  detectedAmbiguities?: string[];
  questions: ClarificationQuestionItem[];
  nextActionAfterAnswers?: "propose_engineering_plan" | "generate_3d_directly";
  saved?: boolean;
};
export type EngineeringPlanArtifact = {
  kind?: "engineering_plan";
  planId?: string;
  projectId?: number | null;
  title: string;
  projectBrief: string;
  complexityTier?: "standard" | "complex_bespoke" | "extreme_mega_project";
  executionEngine?: "master_structure" | "universal_blueprint" | "federated_mega_project";
  masterRegistryHint?: string | null;
  zones?: PlannedProjectZone[];
  morphologyDecomposition: string[];
  structuralSystem: string;
  loadPath: string[];
  universalComponents: PlanComponentMapping[];
  designCode: string;
  loadCases: string[];
  assumptionsAndUnknowns: string[];
  verificationCriteria: string[];
  approvePrompt: string;
  disclaimer?: string;
  saved?: boolean;
};
export type AutoSizingDiffItem = {
  iteration: number;
  target?: string;
  member_id?: string;
  node_id?: string;
  field?: string;
  from?: string | number | null;
  to?: string | number | null;
  before?: string | number | null;
  after?: string | number | null;
  change?: string | null;
  reason?: string;
  description?: string;
};
export type UniversalBoqItem = {
  catalogId: string;
  variantId: string;
  category: string;
  count: number;
};
export type BimQaViolation = {
  gate?: string;
  code?: string;
  severity?: string;
  message?: string;
  penetration_mm?: number;
  component_a_id?: string;
  component_b_id?: string;
  element_id?: string;
};
export type BimQaGateSummary = {
  passed?: boolean;
  counts?: Record<string, number>;
  summary?: string;
  violations?: BimQaViolation[];
};
export type AgentPhasePlanStep = {
  id?: string;
  phase?: string;
  title?: string;
  status?: "pending" | "in_progress" | "done" | "failed" | "skipped";
  detail?: string;
};
export type UniversalVerificationReport = {
  kind?: string;
  projectId?: number | null;
  verificationDigest?: string;
  passed?: boolean;
  status?: string;
  title?: string;
  structuralSystem?: string;
  designCode?: string;
  summary?: {
    passed?: boolean;
    status?: string;
    singular?: boolean;
    iterations_run?: number;
    equilibrium_verified?: boolean;
    max_force_residual_kn?: number;
    max_moment_residual_knm?: number;
    max_member_dcr?: number;
    max_footing_util?: number;
    max_deflection_mm?: number;
    max_bearing_kpa?: number;
    overturning_fs?: number;
    sliding_fs?: number;
    drift_ratio?: number;
    p_delta_theta?: number;
    soil_bearing_kpa?: number;
    soil_bearing_source?: string;
    component_count?: number;
    universal_component_count?: number;
  };
  equilibriumProof?: {
    verified?: boolean;
    max_force_residual_kn?: number;
    max_moment_residual_knm?: number;
    governing_combo?: string;
  };
  stability?: {
    passed?: boolean;
    overturning_fs?: number;
    sliding_fs?: number;
    drift_ratio?: number;
    drift_limit?: number;
    drift_ok?: boolean;
    p_delta_theta?: number;
  };
  iterations?: Array<{
    iteration?: number;
    passed?: boolean;
    max_member_dcr?: number;
    max_footing_util?: number;
    changes?: Array<string | Record<string, unknown>>;
  }>;
  autoSizingDiff?: AutoSizingDiffItem[];
  memberChecks?: Array<Record<string, unknown>>;
  cableChecks?: Array<Record<string, unknown>>;
  foundationChecks?: Array<Record<string, unknown>>;
  rebarSummary?: {
    cage_count?: number;
    unique_bar_marks?: number;
    total_weight_kg?: number;
    release_status?: string;
    quantity_included_all_false?: boolean;
    validation_summary?: {
      passed_cages?: number;
      blocked_cages?: number;
      blocking_issues?: number;
      warnings?: number;
    } | null;
  } | null;
  drawingFidelityAudit?: Record<string, unknown> | null;
  universalBoq?: UniversalBoqItem[];
  universalComponentCount?: number;
  soilBearingKpa?: number;
  soilBearingSource?: string;
  warnings?: string[];
  issues?: string[];
  qaGate?: BimQaGateSummary | null;
  disclaimer?: string;
  saved?: boolean;
};
export type ToolResult = Partial<Omit<import("./workspace-assistant").WorkspaceCommand,"kind">> & {
  proposalId?: string; taskId?: string; arguments?: Record<string, unknown>; name?: string; selectedIds?: string[]; requestRevisionId?: number | null;
  kind?: string; href?: string; destination?: string; projectId?: number; revisionId?: number; revisionNumber?: number; modelRevisionId?: number; scenarioId?: number; jobId?: string;
  structureType?: string; archetype?: string; foundationType?: string; status?: string; projectName?: string; componentIds?: string[]; componentId?: string;
  before?: number[]; after?: number[]; documentHash?: string; componentHash?: string; candidate?: import("./types").EditableModelComponent; notice?: string;
  overallStatus?: "PASS" | "WARNING" | "FAIL"; maxUtilization?: number; checks?: EngineeringCheckItem[];
  engineeringAudit?: { completenessScore?: number; bimLayerCount?: number; spanLengthM?: number; girderDepthM?: number };
  computedEngineeringMath?: Record<string, string | number | boolean | null | undefined>;
  issues?: string[];
  affectedCount?: number; addedCount?: number; featureType?: string; summary?: string | UniversalVerificationReport["summary"];
  overallVerdict?: "VERIFIED_PASS" | "AUTO_REPAIR_QUEUED" | "NEEDS_REVIEW" | "NO_MODEL";
  phases?: VerifyPhase[];
  repairsTriggered?: boolean;
  repairActions?: string[];
  repairJobId?: string | null;
  repairScenarioId?: number | null;
  completenessScore?: number;
  bimLayerCount?: number;
  priority?: string;
  recommendedOptionId?: string;
  options?: Array<TradeoffOption | ArchitectureMassingOption>;
  coreElements?: {
    locationContext?: Record<string, unknown>;
    topographyWatershed?: Record<string, unknown>;
    solarGeometry?: Record<string, unknown>;
    climateMicroclimate?: Record<string, unknown>;
    ecologyAndGround?: Record<string, unknown>;
    circulationAndAccess?: Record<string, unknown>;
    buildableEnvelope?: Record<string, unknown>;
    sensoryAndStreetscape?: Record<string, unknown>;
  };
  synthesis?: {
    optimalOrientationDeg?: number;
    primaryEntrySide?: string;
    serviceAccessSide?: string;
    serviceCoreSide?: string;
    acousticBufferSide?: string;
    quietDaylightSide?: string;
    stormwaterSwaleSide?: string;
    plinthStrategy?: string;
    solarShadingSides?: string[];
    passiveStrategies?: string[];
    designDirectives?: string[];
  };
  mistakesAudit?: MistakeAuditItem[];
  evidenceBoundaries?: EvidenceBoundaryItem[];
  diagramData?: SiteDiagramData;
  architecturalAnalysis?: Pick<ToolResult, "coreElements" | "synthesis" | "mistakesAudit" | "evidenceBoundaries" | "diagramData">;
  masterStructureId?: string;
  structureLabel?: string;
  categoryNumber?: number;
  categoryTitle?: string;
  jurisdiction?: string;
  componentCount?: number;
  buildStages?: MasterBuildStage[];
  lodSummary?: { specification?: string; total_components?: number; by_lod?: Record<string, number> };
  boqSummary?: { currency?: string; estimatedCostLocal?: number; totalVolumeM3?: number; totalMassTons?: number };
  engineeringReview?: {
    jurisdiction?: string;
    overallStatus?: string;
    missingInputs?: Array<{ field: string; impact: string }>;
    checksCount?: number;
    signoffStatus?: string;
  };
  progressiveReveal?: boolean;
  zoneCount?: number;
  zoneSummaries?: Array<{
    zoneId: string;
    title: string;
    kind: string;
    componentCount?: number;
    masterRegistryId?: string;
    structureLabel?: string;
  }>;
  megaProjectPreview?: {
    projectTitle?: string;
    zoneCount?: number;
    componentCount?: number;
    coordinationAdjustments?: string[];
    zoneSummaries?: Array<{
      zoneId: string;
      title: string;
      kind: string;
      componentCount?: number;
      masterRegistryId?: string;
      structureLabel?: string;
    }>;
  };
  clarificationId?: string;
  // Universal Structural Architect (Engineering Plan + FEA Verification + Synthesis)
  planId?: string;
  title?: string;
  projectBrief?: string;
  morphologyDecomposition?: string[];
  structuralSystem?: string;
  loadPath?: string[];
  universalComponents?: PlanComponentMapping[];
  designCode?: string;
  loadCases?: string[];
  assumptionsAndUnknowns?: string[];
  verificationCriteria?: string[];
  approvePrompt?: string;
  disclaimer?: string;
  verificationDigest?: string;
  verificationReport?: UniversalVerificationReport;
  verificationSummary?: UniversalVerificationReport["summary"];
  passed?: boolean;
  equilibriumProof?: UniversalVerificationReport["equilibriumProof"];
  stability?: UniversalVerificationReport["stability"];
  iterations?: UniversalVerificationReport["iterations"];
  autoSizingDiff?: AutoSizingDiffItem[];
  memberChecks?: Array<Record<string, unknown>>;
  cableChecks?: Array<Record<string, unknown>>;
  foundationChecks?: Array<Record<string, unknown>>;
  rebarSummary?: UniversalVerificationReport["rebarSummary"];
  universalBoq?: UniversalBoqItem[];
  universalComponentCount?: number;
  soilBearingKpa?: number;
  soilBearingSource?: string;
  warnings?: string[];
  qaGate?: BimQaGateSummary | null;
  saveBlocked?: boolean;
  saveBlockedReasons?: string[];
  glbUrl?: string | null;
  capabilityId?: string;
  generationRequestHash?: string;
  engineeringEvaluation?: Record<string, unknown> | null;
  brief?: Record<string, unknown>;
  queriesRun?: string[];
  totalUnique?: number;
  totalMatched?: number;
  batchMode?: boolean;
  items?: Array<Record<string, unknown>>;
  dualAudienceReport?: DualAudienceReport;
  ownerSummary?: OwnerSummary;
  engineerDeliverables?: EngineerDeliverables;
  governance?: GovernanceSummary;
  dstvNc1Url?: string | null;
  dstvNc1Ready?: boolean;
  dstvLockReason?: string | null;
  ifcUrl?: string | null;
  escalation?: Record<string, unknown> | null;
  clarificationRequired?: boolean;
};

export type DesignReadinessState =
  | "CONCEPTUAL"
  | "PRELIMINARY"
  | "DETAILED"
  | "COMPUTATIONALLY_VERIFIED"
  | "PROFESSIONALLY_APPROVED";

export type OwnerSummary = {
  title: string;
  plain_english_overview: string;
  dimensions_summary: string;
  footprint_width_m: number;
  footprint_depth_m: number;
  clear_height_m: number;
  floors: number;
  steel_tonnage_t: number;
  foundation_summary: string;
  readiness_state: DesignReadinessState | string;
  readiness_label: string;
  safety_status_plain: string;
  assumed_inputs: string[];
  signoff_notice: string;
  next_steps_plain?: string[];
};

export type EngineerDossierRow = {
  check_id: string;
  discipline: string;
  title: string;
  code_clause: string;
  demand: number;
  capacity: number;
  utilization_ratio: number;
  status: string;
  si_units: string;
};

export type PieceMarkBomRow = {
  piece_mark: string;
  section: string;
  steel_grade: string;
  quantity: number;
  total_length_m: number;
  net_mass_kg: number;
  coating_spec: string;
};

export type EngineerDeliverables = {
  design_code: string;
  catalog_edition: string;
  ifc_schema: string;
  ifc_pset_name?: string;
  solver_version: string;
  independent_verifier_passed: boolean;
  global_equilibrium_residual_kn: number;
  max_utilization_ratio: number;
  audit_entries_count: number;
  audit_entries?: EngineerDossierRow[];
  piece_mark_bom?: PieceMarkBomRow[];
  glb_available: boolean;
  ifc_available: boolean;
  ifc4x3_pset?: string;
  dstv_nc1_url?: string | null;
  dstv_nc1_ready: boolean;
  dstv_lock_reason?: string | null;
  gate1_locked?: boolean;
  code_coverage_summary?: Array<Record<string, unknown>>;
  dependency_trace?: Array<Record<string, unknown>>;
};

export type GovernanceSummary = {
  readiness_state: DesignReadinessState | string;
  compliance_claim_allowed: boolean;
  assumed_inputs: string[];
  readiness_blockers?: string[];
  independent_verifier_passed?: boolean;
  solver_version?: string;
};

export type DualAudienceReport = {
  discipline: string;
  project_id?: number | null;
  revision_id?: number | null;
  owner_summary: OwnerSummary;
  engineer_deliverables: EngineerDeliverables;
  governance_summary?: GovernanceSummary | Record<string, unknown>;
  escalation?: Record<string, unknown> | null;
};
export type AssistantThreadSummary = {
  thread_id: string;
  project_id: number;
  title: string;
  last_updated: number;
  turn_count: number;
  last_status: string;
  total_tokens: number;
  has_plan: boolean;
  has_verification: boolean;
};
export type AgentPhaseKey = "plan" | "project_setup" | "execute" | "validate" | "self_fix" | "complete";
export type ProjectCreatedPayload = {
  project_id: number;
  name?: string;
  crs?: string;
  vertical_datum?: string;
  code_profile?: string;
  cde_state?: string;
  container_id?: string;
  href?: string;
};
export type ValidationFindingItem = {
  gate: string;
  severity: "INFO" | "WARNING" | "ERROR" | "BLOCKER" | "FAIL" | string;
  code: string;
  message: string;
  element_ids?: string[];
  repairable?: boolean;
  repair_hint?: string;
};
export type SelfFixAttemptItem = {
  attempt: number;
  max_attempts: number;
  root_cause: string;
  target_action?: string;
  applied_fix?: string;
  before_failures: number;
  after_failures?: number;
  status?: string;
};
export type ParsedAutonomousTrace = {
  hasAutonomousData: boolean;
  phases: Array<{ key: AgentPhaseKey; label: string; status: "pending" | "active" | "done" | "error"; detail?: string }>;
  createdProject: ProjectCreatedPayload | null;
  findings: ValidationFindingItem[];
  selfFixAttempts: SelfFixAttemptItem[];
  escalated?: boolean;
};
export type AssistantAvailability = { enabled: boolean; message: string; state?: "AVAILABLE" | "DISABLED" | "RATE_LIMITED" | "AWAITING_SPENDING_APPROVAL"; code?: string; requestAllowance?: number; canSend?: boolean; defaultModel?: string; models?: string[]; usage?: { daily_requests?: number; accounted_daily_tokens: number; accounted_usd: number }; dailyTokenAllowance?: number; maxToolCalls?: number; maxProviderRequests?: number };
export type AssistantEvent = {
  type: string;
  text?: string;
  steps?: Array<string | StepPlanItem>;
  round?: number;
  maxRounds?: number;
  plan?: EngineeringPlanArtifact | AgentPhasePlanStep[];
  clarification?: EngineeringClarificationArtifact;
  escalated?: boolean;
  report?: UniversalVerificationReport;
  dualAudienceReport?: DualAudienceReport;
  brief?: Record<string, unknown>;
  name?: string;
  ok?: boolean;
  message?: string;
  error?: string;
  routing_error?: import("@/components/workspace/GenerationFeedback").RoutingIssue;
  code?: string;
  availability?: AssistantAvailability["state"];
  result?: ToolResult;
  task?: AssistantTask;
  phase?: AgentPhaseKey | string;
  label?: string;
  detail?: string;
  status?: string;
  step_index?: number;
  total_steps?: number;
  project_id?: number;
  project?: ProjectCreatedPayload;
  crs?: string;
  vertical_datum?: string;
  code_profile?: string;
  cde_state?: string;
  container_id?: string;
  href?: string;
  finding?: ValidationFindingItem;
  findings?: ValidationFindingItem[];
  gate?: string;
  severity?: string;
  element_ids?: string[];
  repairable?: boolean;
  repair_hint?: string;
  attempt?: number;
  max_attempts?: number;
  root_cause?: string;
  target_action?: string;
  applied_fix?: string;
  before_failures?: number | string[];
  after_failures?: number | string[];
  resolved?: boolean;
  changes?: Array<{ action?: string; [key: string]: unknown }>;
};
export type ConfidenceLevel = "MEASURED_HIGH_CONF" | "ESTIMATED_LOW_CONF" | "MISSING_ASSUMED";
export type IngestedAttachmentSummary = {
  attachment_id: string;
  filename: string;
  sha256: string;
  byte_size: number;
  detected_format: string;
  quarantined: boolean;
  quarantine_reason?: string | null;
  preflight_quality: Record<string, unknown>;
  extracted_facts: Record<string, unknown>;
  confidence_summary: Record<string, ConfidenceLevel>;
  provenance_tag: "IMAGE_ESTIMATED" | "CAD_PARSED" | "IFC_PARSED" | "GEOMETRY_REFERENCE_ONLY" | "USER";
  readiness_cap?: "CONCEPTUAL" | "PRELIMINARY" | "DETAILED" | "COMPUTATIONALLY_VERIFIED" | "PROFESSIONALLY_APPROVED" | null;
  requires_clarification: boolean;
  clarification_reasons: string[];
};

export const ASSISTANT_ACCEPTED_EXTENSIONS =
  ".png,.jpg,.jpeg,.webp,.pdf,.dxf,.dwg,.ifc,.step,.stp,.glb,.gltf,.obj,.stl,.geojson,.json,.csv,.txt";

export type AssistantTask = { id: string; thread_id?: string; archived?: boolean; request: AssistantContext & { message: string; model: string; page: string; reasoning_mode?: "balanced" | "deep"; autonomous_mode?: boolean; thread_id?: string | null; attached_image?: string | null; attached_image_name?: string | null; attached_image_thumb?: string | null; attachment_ids?: string[] }; context?: unknown; status: string; reply: string; error?: string; error_code?: string; events: AssistantEvent[]; model: string };

const CANONICAL_PHASES: Array<{ key: AgentPhaseKey; label: string }> = [
  { key: "plan", label: "Plan" },
  { key: "project_setup", label: "Project" },
  { key: "execute", label: "Execute" },
  { key: "validate", label: "Validate" },
  { key: "self_fix", label: "Self-Fix" },
  { key: "complete", label: "Complete" },
];

function normalizePhaseKey(raw?: string): AgentPhaseKey | null {
  if (!raw) return null;
  const k = raw.toLowerCase().replace(/[\s-]+/g, "_");
  if (k === "plan" || k === "planning") return "plan";
  if (k === "project" || k === "project_setup" || k === "setup") return "project_setup";
  if (k === "execute" || k === "execution" || k === "build") return "execute";
  if (k === "validate" || k === "validation" || k === "verify") return "validate";
  if (k === "self_fix" || k === "selffix" || k === "fix" || k === "repair") return "self_fix";
  if (k === "complete" || k === "completed" || k === "done") return "complete";
  return null;
}

export function parseAutonomousEvents(events: AssistantEvent[], isTaskActive = false): ParsedAutonomousTrace {
  const seenPhaseOrder: AgentPhaseKey[] = [];
  const phaseDetails = new Map<AgentPhaseKey, string>();
  const phaseErrors = new Set<AgentPhaseKey>();
  const planStatusByPhase = new Map<AgentPhaseKey, "pending" | "active" | "done" | "error">();
  let latestPhase: AgentPhaseKey | null = null;
  let createdProject: ProjectCreatedPayload | null = null;
  const findings: ValidationFindingItem[] = [];
  const attemptMap = new Map<number, SelfFixAttemptItem>();
  let hasAutonomousData = false;
  let escalated = false;

  const mapStepStatus = (raw?: string): "pending" | "active" | "done" | "error" => {
    if (raw === "done") return "done";
    if (raw === "in_progress" || raw === "active") return "active";
    if (raw === "failed" || raw === "error") return "error";
    return "pending";
  };

  for (const ev of events) {
    if (ev.type === "agent_phase") {
      hasAutonomousData = true;
      if (ev.escalated) escalated = true;
      if (Array.isArray(ev.plan)) {
        for (const step of ev.plan) {
          const pKey = normalizePhaseKey(step?.phase);
          if (!pKey) continue;
          if (!seenPhaseOrder.includes(pKey)) seenPhaseOrder.push(pKey);
          const mapped = mapStepStatus(step.status);
          planStatusByPhase.set(pKey, mapped);
          if (mapped === "error") phaseErrors.add(pKey);
          else phaseErrors.delete(pKey);
          if (step.detail) phaseDetails.set(pKey, step.detail);
        }
      }
      const key = normalizePhaseKey(ev.phase);
      if (key) {
        latestPhase = key;
        if (!seenPhaseOrder.includes(key)) seenPhaseOrder.push(key);
        const detail = ev.detail || ev.message || ev.text || ev.label;
        if (detail) phaseDetails.set(key, detail);
        if (ev.status === "error" || ev.status === "failed") phaseErrors.add(key);
      }
    } else if (ev.type === "project_created") {
      hasAutonomousData = true;
      const p = ev.project;
      const pid = p?.project_id ?? ev.project_id ?? ev.result?.projectId;
      if (typeof pid === "number") {
        createdProject = {
          project_id: pid,
          name: p?.name ?? ev.name ?? ev.result?.projectName,
          crs: p?.crs ?? ev.crs,
          vertical_datum: p?.vertical_datum ?? ev.vertical_datum,
          code_profile: p?.code_profile ?? ev.code_profile,
          cde_state: p?.cde_state ?? ev.cde_state,
          container_id: p?.container_id ?? ev.container_id,
          href: p?.href ?? ev.href ?? `/projects/${pid}/workspace`,
        };
      }
    } else if (ev.type === "validation_finding") {
      hasAutonomousData = true;
      if (Array.isArray(ev.findings)) {
        for (const f of ev.findings) {
          if (f && f.message) findings.push(f);
        }
      } else {
        const f = ev.finding ?? (ev.message ? {
          gate: ev.gate || "QA Gate",
          severity: ev.severity || "WARNING",
          code: ev.code || "FINDING",
          message: ev.message,
          element_ids: ev.element_ids,
          repairable: ev.repairable,
          repair_hint: ev.repair_hint,
        } : null);
        if (f) findings.push(f);
      }
    } else if (ev.type === "self_fix_attempt") {
      hasAutonomousData = true;
      const num = typeof ev.attempt === "number" ? ev.attempt : attemptMap.size + 1;
      const prev = attemptMap.get(num);
      const beforeCount = Array.isArray(ev.before_failures)
        ? ev.before_failures.length
        : typeof ev.before_failures === "number"
          ? ev.before_failures
          : (prev?.before_failures ?? 0);
      const afterCount = Array.isArray(ev.after_failures)
        ? ev.after_failures.length
        : typeof ev.after_failures === "number"
          ? ev.after_failures
          : prev?.after_failures;
      const changesSummary = Array.isArray(ev.changes) && ev.changes.length > 0
        ? ev.changes
            .map((c) => (typeof c?.action === "string" ? c.action : JSON.stringify(c)))
            .filter(Boolean)
            .join("; ")
        : undefined;
      attemptMap.set(num, {
        attempt: num,
        max_attempts: typeof ev.max_attempts === "number" ? ev.max_attempts : (prev?.max_attempts ?? 4),
        root_cause: ev.root_cause || prev?.root_cause || "Detected engineering/BIM issue",
        target_action: ev.target_action || prev?.target_action,
        applied_fix: ev.applied_fix || changesSummary || ev.detail || prev?.applied_fix,
        before_failures: beforeCount,
        after_failures: afterCount,
        status: ev.status ?? (typeof ev.resolved === "boolean" ? (ev.resolved ? "resolved" : "unresolved") : prev?.status),
      });
    }
  }

  const latestIdx = latestPhase ? CANONICAL_PHASES.findIndex((p) => p.key === latestPhase) : -1;
  const phases = CANONICAL_PHASES.map((p, idx) => {
    const explicit = planStatusByPhase.get(p.key);
    let status: "pending" | "active" | "done" | "error" = "pending";
    if (explicit) {
      status = explicit === "active" && !isTaskActive && latestPhase === "complete" ? (escalated ? "error" : "pending") : explicit;
    } else if (phaseErrors.has(p.key)) {
      status = "error";
    } else if (latestPhase === "complete") {
      if (p.key === "complete" && escalated) {
        status = "error";
      } else if (seenPhaseOrder.includes(p.key) || (p.key !== "self_fix" && p.key !== "project_setup" && p.key !== "execute")) {
        status = "done";
      } else if (p.key === "execute") {
        status = escalated ? "error" : "done";
      } else if (p.key === "project_setup" && createdProject) {
        status = "done";
      } else if (p.key === "self_fix" && attemptMap.size > 0) {
        status = "done";
      }
    } else if (latestIdx >= 0) {
      if (idx < latestIdx) {
        if (seenPhaseOrder.includes(p.key) || (p.key !== "self_fix" && p.key !== "project_setup")) {
          status = "done";
        }
      } else if (idx === latestIdx) {
        status = isTaskActive ? "active" : "done";
      }
    }
    return {
      key: p.key,
      label: p.label,
      status,
      detail: phaseDetails.get(p.key),
    };
  });

  return {
    hasAutonomousData,
    phases,
    createdProject,
    findings,
    selfFixAttempts: [...attemptMap.values()].sort((a, b) => a.attempt - b.attempt),
    escalated,
  };
}

export class AssistantRequestError extends Error {
  constructor(message: string, public code?: string, public availability?: AssistantAvailability["state"]) { super(message); }
}

export async function uploadAssistantAttachment(
  file: File,
  projectId?: number | null,
): Promise<IngestedAttachmentSummary> {
  const expectedSession = sessionRevision();
  const form = new FormData();
  form.append("file", file);
  if (typeof projectId === "number" && projectId > 0) {
    form.append("project_id", String(projectId));
  }
  const response = await authenticatedFetch(
    `${process.env.NEXT_PUBLIC_API_URL || "http://localhost:8001"}/api/assistant/attachments/ingest`,
    {
      method: "POST",
      body: form,
      redirect: "error",
    },
  );
  assertSession(expectedSession);
  if (!response.ok) {
    let message = `Attachment upload failed (${response.status}).`;
    let code: string | undefined;
    try {
      const parsed = parseApiErrorPayload(response.status, await response.json(), response.headers.get("X-Request-ID"));
      if (parsed.message !== "Request failed") message = parsed.message;
      code = parsed.code;
    } catch {
      /* Retain status without exposing raw bodies. */
    }
    throw new AssistantRequestError(message, code);
  }
  return (await response.json()) as IngestedAttachmentSummary;
}

export async function sendAssistant(body: object, onEvent: (event: AssistantEvent) => void, signal: AbortSignal) {
  const expectedSession = sessionRevision();
  const response = await authenticatedFetch(`${process.env.NEXT_PUBLIC_API_URL || "http://localhost:8001"}/api/assistant/turn`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body), signal, redirect: "error",
  });
  if (!response.ok || !response.body) {
    let message = `Assistant unavailable (${response.status}). Retry manually.`;
    let code: string | undefined, availability: AssistantAvailability["state"];
    try { const parsed = parseApiErrorPayload(response.status, await response.json(), response.headers.get("X-Request-ID")); if (parsed.message !== "Request failed") message = parsed.message; code = parsed.code; availability = parsed.detail?.availability as AssistantAvailability["state"]; } catch { /* Retain status without exposing response bodies. */ }
    const inferredAvailability =
      availability ||
      (response.status === 429 ? "RATE_LIMITED" : response.status === 503 ? "DISABLED" : undefined);
    throw new AssistantRequestError(message, code, inferredAvailability);
  }
  const reader = response.body.getReader(); const decoder = new TextDecoder(); let buffer = "", completed = false, finished = false, received = 0;
  try {
    while (true) {
      const { value, done } = await reader.read();
      assertSession(expectedSession);
      received += value?.byteLength || 0;
      if (received > 4000000) throw new Error("Assistant response limit exceeded.");
      buffer += decoder.decode(value, { stream: !done });
      buffer = buffer.replaceAll("\r\n", "\n");
      let end: number;
      while ((end = buffer.indexOf("\n\n")) >= 0) {
        const frame = buffer.slice(0, end); buffer = buffer.slice(end + 2);
        if (frame.startsWith("data: ")) { const event = JSON.parse(frame.slice(6)) as AssistantEvent; onEvent(event); if (event.type === "task") completed = true; }
      }
      if (buffer.length > 2000000) throw new Error("Assistant response limit exceeded.");
      if (done) { finished = true; break; }
    }
  } finally { if (!finished) await reader.cancel().catch(() => {}); reader.releaseLock(); }
  if (!completed) throw new Error("Assistant stream interrupted. Review saved history, then Retry manually.");
}

let latestAssistantContext: AssistantContext | null = null;

export function getLatestAssistantContext() {
  return latestAssistantContext;
}

export function publishAssistantContext(context: AssistantContext) {
  latestAssistantContext = context;
  window.dispatchEvent(new CustomEvent("geoai:assistant-context", { detail: context }));
}

let pendingCatalogSelection: { catalogId: string; variantId?: string } | null = null;

export function openUniversalCatalogItem(catalogId: string, variantId?: string) {
  pendingCatalogSelection = { catalogId, ...(variantId ? { variantId } : {}) };
  window.dispatchEvent(
    new CustomEvent("geoai:open-catalog", {
      detail: { catalogId, ...(variantId ? { variantId } : {}) },
    }),
  );
}

export function consumePendingCatalogSelection(): { catalogId: string; variantId?: string } | null {
  const val = pendingCatalogSelection;
  pendingCatalogSelection = null;
  return val;
}

export async function listAssistantThreads(projectId: number): Promise<AssistantThreadSummary[]> {
  const payload = await authenticatedFetch(
    `${process.env.NEXT_PUBLIC_API_URL || "http://localhost:8001"}/api/assistant/threads?project_id=${projectId}`,
  ).then((r) => (r.ok ? (r.json() as Promise<{ threads?: AssistantThreadSummary[] }>) : { threads: [] }));
  return Array.isArray(payload.threads) ? payload.threads : [];
}

export async function archiveAssistantThread(projectId: number, threadId: string): Promise<void> {
  await authenticatedFetch(
    `${process.env.NEXT_PUBLIC_API_URL || "http://localhost:8001"}/api/assistant/threads/${encodeURIComponent(threadId)}/archive?project_id=${projectId}`,
    { method: "POST" },
  );
}

export function fillCanvasWhite(ctx: CanvasRenderingContext2D, width: number, height: number): void {
  ctx.fillStyle = "#ffffff";
  ctx.fillRect(0, 0, Math.max(1, width), Math.max(1, height));
}

export function isCanvasBlankOrUniformlyDark(
  ctx: CanvasRenderingContext2D,
  width: number,
  height: number,
): boolean {
  const w = Math.max(1, Math.floor(width));
  const h = Math.max(1, Math.floor(height));
  let data: Uint8ClampedArray;
  try {
    data = ctx.getImageData(0, 0, w, h).data;
  } catch {
    return false;
  }
  if (!data || data.length < 4) return true;
  const cols = Math.min(12, w);
  const rows = Math.min(8, h);
  let maxChannel = 0;
  let maxLuma = 0;
  let minLuma = 255;
  let visiblePixels = 0;
  for (let r = 0; r < rows; r++) {
    const y = Math.min(h - 1, Math.floor(((r + 0.5) * h) / rows));
    for (let c = 0; c < cols; c++) {
      const x = Math.min(w - 1, Math.floor(((c + 0.5) * w) / cols));
      const idx = (y * w + x) * 4;
      const red = data[idx] ?? 0;
      const green = data[idx + 1] ?? 0;
      const blue = data[idx + 2] ?? 0;
      const alpha = data[idx + 3] ?? 0;
      if (alpha > 4) visiblePixels++;
      const hi = Math.max(red, green, blue);
      if (hi > maxChannel) maxChannel = hi;
      const luma = 0.2126 * red + 0.7152 * green + 0.0722 * blue;
      if (luma > maxLuma) maxLuma = luma;
      if (luma < minLuma) minLuma = luma;
    }
  }
  if (visiblePixels === 0 || maxChannel <= 12) return true;
  const lumaSpread = maxLuma - minLuma;
  return maxLuma <= 46 && lumaSpread <= 18;
}

export async function createImageThumbnail(dataUrl: string, maxDim = 320, quality = 0.72): Promise<string> {
  if (typeof document === "undefined" || !dataUrl.startsWith("data:image/")) {
    return "";
  }
  return new Promise((resolve) => {
    const img = new Image();
    img.onload = () => {
      try {
        const scale = Math.min(1, maxDim / Math.max(img.width, img.height, 1));
        const canvas = document.createElement("canvas");
        canvas.width = Math.max(1, Math.round(img.width * scale));
        canvas.height = Math.max(1, Math.round(img.height * scale));
        const ctx = canvas.getContext("2d");
        if (!ctx) {
          resolve("");
          return;
        }
        fillCanvasWhite(ctx, canvas.width, canvas.height);
        ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
        const out = canvas.toDataURL("image/jpeg", quality);
        resolve(out.length <= 60000 ? out : "");
      } catch {
        resolve("");
      }
    };
    img.onerror = () => resolve("");
    img.src = dataUrl;
  });
}

export function getDstvNc1DownloadUrl(projectId: number, revisionId?: number | null): string {
  const qs = revisionId ? `?revision_id=${encodeURIComponent(String(revisionId))}` : "";
  return `/api/projects/${encodeURIComponent(String(projectId))}/exports/model.nc1${qs}`;
}

export function getIfc4x3DownloadUrl(projectId: number, revisionId?: number | null): string {
  const qs = revisionId ? `?revision_id=${encodeURIComponent(String(revisionId))}` : "";
  return `/api/projects/${encodeURIComponent(String(projectId))}/exports/model.ifc${qs}`;
}
