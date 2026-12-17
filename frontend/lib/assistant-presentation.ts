import type { AssistantAvailability, AssistantEvent } from "./site-assistant";
export function availabilityReason(status: AssistantAvailability | null) {
  if (!status) return "Could not check the connection. Refresh availability manually.";
  if (status.code === "DAILY_REQUEST_LIMIT") return status.requestAllowance === 3
    ? "The approved live test has used all 3 turns. No additional inference is approved. This is a test-turn limit, not a token or money limit."
    : "The configured request limit has been reached. No further request was sent.";
  if (status.code === "TOKEN_LIMIT") return "This request exceeds the remaining token allowance. No further inference was requested.";
  if (status.code === "BUDGET_LIMIT") return "This request exceeds the approved application budget, including retained reservations. Estimates are not actual provider charges.";
  return status.message;
}
export function activityLabel(busy: boolean, events: AssistantEvent[]) {
  if (!busy) return null;
  const last = [...events].reverse().find(e => ["delta","thinking","tool_start","step_plan","plan","progress","agent_phase","self_fix_attempt"].includes(e.type));
  if (last?.type === "agent_phase") {
    const phaseLabels: Record<string, string> = {
      plan: "Planning engineering workflow",
      project_setup: "Setting up project workspace",
      execute: "Executing 3D model synthesis",
      validate: "Validating BIM & QA gates",
      self_fix: "Applying autonomous self-fix",
      complete: "Completed autonomous workflow",
    };
    return last.label || phaseLabels[String(last.phase || "").toLowerCase()] || "Running autonomous workflow";
  }
  if (last?.type === "self_fix_attempt") {
    return `Self-fixing (${last.attempt ?? 1}/${last.max_attempts ?? 4})`;
  }
  if (last?.type === "step_plan" && Array.isArray(last.steps)) {
    const active = last.steps.find((s): s is Exclude<typeof s, string> => typeof s !== "string" && s.status === "in_progress");
    if (active?.title) return active.title.slice(0, 44);
  }
  if (last?.type === "tool_start") {
    if (last.name === "build_master_structure") return "Building 0→100% BIM layers";
    if (last.name === "record_drawing_brief") return "Extracting drawing geometry brief";
    if (last.name === "propose_engineering_plan") return "Drafting Engineering Plan";
    if (last.name === "simulate_universal_blueprint") return "Running 3D FEA & auto-sizing";
    if (last.name === "synthesize_universal_structure") return "Preparing verified 3D synthesis";
    return "Checking your project";
  }
  if (last?.type === "plan") return "Preparing an action";
  if (last?.type === "thinking") return "Deep step-by-step reasoning";
  if (last?.type === "progress" && /\[\d+%\]/.test(last.text || "")) return last.text!.slice(0, 42);
  if (last?.type === "progress" && /context|project|saved/i.test(last.text || "")) return "Checking your project";
  return "Thinking";
}
export const toolLabels: Record<string,string> = {
  list_components:"Listed saved components",
  read_component_properties:"Read saved object properties",
  list_saved_results:"Checked available saved results",
  read_saved_result:"Read the exact saved result and load case",
  read_context:"Checked saved project evidence",
  list_projects:"Listed your projects",
  read_quantities:"Checked saved quantities",
  read_capabilities:"Checked available analysis methods",
  read_diagnostics:"Checked diagnostics",
  analyze_site_context:"Analyzed site crossings & terrain",
  plan_earthworks_grading:"Planned earthworks grading",
  prepare_design_brief:"Prepared preliminary engineering brief",
  record_drawing_brief:"Extracted drawing geometry brief",
  propose_engineering_plan:"Prepared Engineering Plan Artifact",
  simulate_universal_blueprint:"Simulated & auto-sized 3D Universal Blueprint",
  synthesize_universal_structure:"Prepared verified 3D synthesis proposal",
  generate_3d_model:"Generated 3D model",
  edit_3d_model:"Edited 3D model",
  patch_selected_zone:"Surgically edited selected zone",
  add_local_civil_feature:"Added local civil feature",
  verify_and_repair_3d_model:"Verified & auto-repaired 3D model",
  generate_site_tradeoffs:"Synthesized 3 site trade-off options",
  build_master_structure:"Built full 0→100% structure across BIM layers",
  inspect_3d_model:"Inspected 3D model",
  audit_reinforcement:"Audited reinforcement & BBS release gate",
  search_universal_library:"Searched Universal Component Library",
  insert_universal_component:"Inserted Universal Library component(s)",
  explode_rebar_cage:"Exploded rebar cage into Universal bars",
  run_structural_check:"Ran preliminary structural check",
  compare_scenarios:"Compared design scenarios & BOQ",
  explore_architecture_options:"Explored site-aware massing options",
  prepare_position_preview:"Prepared position preview",
  prepare_beam_preview:"Prepared conceptual beam preview",
  prepare_primitive_preview:"Prepared conceptual column preview",
  cancel_primitive_preview:"Cancelled primitive preview",
  open_project:"Opened project",
  select_components:"Selected model components",
  focus_components:"Focused camera on components",
  switch_workspace_view:"Switched workspace view",
  show_saved_result:"Displayed saved analysis result",
  navigate:"Prepared workspace navigation",
  create_project:"Created project workspace",
  run_bim_qa_gate:"Ran Pre-Save BIM QA Gate",
  validate_ifc_ids:"Validated IFC against IDS 1.0",
  audit_bim_coordination:"Audited BIM & MEPF coordination",
  evaluate_cde_status:"Evaluated ISO 19650 CDE status",
  set_viewport_resolution:"Updated viewport display resolution",
  apply_autonomous_self_fix:"Applied autonomous engineering self-fix",
};

export function formatToolBadgeLabel(name?: string) {
  if (!name) return "Completed assistant action";
  if (toolLabels[name]) return toolLabels[name];
  const clean = name.replace(/[_-]+/g, " ").trim();
  return clean ? clean.charAt(0).toUpperCase() + clean.slice(1) : "Completed assistant action";
}

/** Availability is independent of completed historical tasks. Fail closed while unknown. */
export function canSendAssistant(status: AssistantAvailability | null) {
  return status?.enabled === true && status.state === "AVAILABLE" && status.canSend !== false;
}
export function availabilityLabel(status: AssistantAvailability | null) {
  if (!status) return "Checking AI availability…";
  if (canSendAssistant(status)) return "New AI messages available";
  if (status.state === "AWAITING_SPENDING_APPROVAL") return "AI unavailable — awaiting activation";
  const reason = availabilityReason(status);
  return reason && !/^ready[.!]?$/i.test(reason.trim()) ? `AI unavailable — ${reason}` : "AI unavailable — awaiting activation";
}
