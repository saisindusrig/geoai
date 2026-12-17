import React from "react";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import SiteAssistant from "./SiteAssistant";
import { api } from "@/lib/api";
import { AssistantRequestError, sendAssistant, type AssistantEvent, type AssistantTask } from "@/lib/site-assistant";
const push = vi.fn();
vi.mock("next/navigation", () => ({usePathname:()=>"/projects/1/workspace",useRouter:()=>({push})}));
vi.mock("@/lib/api",()=>({api:{get:vi.fn(),post:vi.fn()}}));
vi.mock("@/lib/site-assistant",async original=>({...await original<typeof import("@/lib/site-assistant")>(),sendAssistant:vi.fn()}));
const request={project_id:1,revision_id:8,selected_ids:["beam"],dirty:false,message:"Explain saved results",model:"gemini-2.5-flash",page:"/projects/1/workspace"};
it("announces pending history before showing an empty conversation and restores keyboard focus", async () => {
 let finish!: (value: {tasks: AssistantTask[]}) => void;
 const history = new Promise<{tasks: AssistantTask[]}>(resolve => { finish = resolve; });
 vi.mocked(api.get).mockImplementation(async path => path.startsWith("/api/assistant/history") ? history : path.includes("status") ? {enabled:true,state:"AVAILABLE",message:"Ready"} : {outcomes:[]});
 render(<SiteAssistant/>);
 const launcher = screen.getByRole("button", {name:"StruvoCivil Assistant"});
 launcher.focus(); fireEvent.click(launcher);
 expect(await screen.findByText("Loading conversation…")).toBeVisible();
 expect(screen.queryByRole("heading", {name:"What are you working on?"})).toBeNull();
 expect(screen.getByRole("textbox")).toHaveFocus();
 await act(async () => { finish({tasks:[]}); });
 expect(await screen.findByRole("heading", {name:"What are you working on?"})).toBeVisible();
 fireEvent.keyDown(screen.getByRole("textbox"), {key:"Escape"});
 expect(screen.getByRole("button", {name:"StruvoCivil Assistant"})).toHaveFocus();
 expect(sendAssistant).not.toHaveBeenCalled();
});
it('does not obscure proposal review with the floating launcher; shared open event remains available',async()=>{
 render(<SiteAssistant/>);
 expect(screen.getByRole('button',{name:/^StruvoCivil Assistant$/})).toBeVisible();
 act(()=>window.dispatchEvent(new CustomEvent('geoai:inspector-view',{detail:'copilot'})));
 expect(screen.queryByRole('button',{name:/^StruvoCivil Assistant$/})).toBeNull();
 act(()=>window.dispatchEvent(new Event('geoai:open-site-assistant')));
 expect(await screen.findByRole('textbox')).toBeVisible();
});
const task:AssistantTask={id:"old",request,status:"SUCCEEDED",reply:"Open **Analyze / Results**.\n\n- Read saved evidence.\n- Check [diagnostics](/diagnostics).",events:[],model:request.model};
beforeEach(()=>{vi.mocked(api.get).mockImplementation(async p=>p.includes("status")?{enabled:true,state:"AVAILABLE",message:"Ready",requestAllowance:3}:p.includes("/api/projects/")?{name:"Test project"}:{tasks:[]});});
afterEach(()=>{cleanup();vi.resetAllMocks();});
async function open(){render(<SiteAssistant/>);fireEvent.click(screen.getByRole("button",{name:"StruvoCivil Assistant"}));await waitFor(()=>expect(api.get).toHaveBeenCalled());}
it('never describes historical position cancellation as undoing applied or saved work',async()=>{
 const event:AssistantEvent={type:'tool_result',ok:true,name:'prepare_position_preview',result:{kind:'position_preview',projectId:1,revisionId:8,componentId:'beam',before:[0,0,0],after:[1,0,0]}};
 vi.mocked(api.get).mockImplementation(async p=>p.includes('status')?{enabled:false,state:'DISABLED',message:'Disabled'}:p.includes('/workspace/history')?{outcomes:[]}:{tasks:[{...task,events:[event]}]});await open();fireEvent.click(await screen.findByRole('button',{name:'Cancel preview'}));expect(screen.getByText('Preview cancel requested. Applied or saved geometry is not removed.')).toBeVisible();expect(sendAssistant).not.toHaveBeenCalled();expect(api.post).not.toHaveBeenCalled();
});
function submit(message="Explain this beam"){fireEvent.change(screen.getByRole("textbox"),{target:{value:message}});fireEvent.click(screen.getByRole("button",{name:"Send"}));}
it("keeps configuration collapsed and never fabricates a response or sends on open",async()=>{await open();expect(sendAssistant).not.toHaveBeenCalled();expect(screen.getByLabelText("Assistant task history").querySelectorAll("article")).toHaveLength(0);expect(screen.getByLabelText("Assistant model")).toHaveValue("gemini-3.5-flash-lite");});
it("renders retained history as separate Markdown messages with safe links",async()=>{vi.mocked(api.get).mockImplementation(async p=>p.includes("status")?{enabled:true,state:"AVAILABLE",message:"Ready"}:{tasks:[task]});await open();await screen.findByText("Analyze / Results");expect(screen.getByText("Analyze / Results").tagName).toBe("STRONG");expect(screen.getByRole("link",{name:"diagnostics"})).toHaveAttribute("href","/diagnostics");expect(screen.getAllByText("StruvoCivil Assistant",{exact:true})[1]).toBeVisible();expect(sendAssistant).not.toHaveBeenCalled();});
it("uses frozen context and manual model choice; transport retry never replays silently",async()=>{await open();act(()=>window.dispatchEvent(new CustomEvent("geoai:assistant-context",{detail:request})));fireEvent.change(screen.getByLabelText("Assistant model"),{target:{value:"gemini-2.5-pro"}});vi.mocked(sendAssistant).mockRejectedValue(new Error("Gemini timed out"));submit();await screen.findByRole("alert");expect(sendAssistant).toHaveBeenCalledOnce();expect(vi.mocked(sendAssistant).mock.calls[0][0]).toMatchObject({project_id:1,revision_id:8,selected_ids:["beam"],model:"gemini-2.5-pro"});fireEvent.click(screen.getByRole("button",{name:"Retry"}));await waitFor(()=>expect(sendAssistant).toHaveBeenCalledTimes(2));const first=vi.mocked(sendAssistant).mock.calls[0][0] as unknown as Record<string,unknown>;const second=vi.mocked(sendAssistant).mock.calls[1][0] as unknown as Record<string,unknown>;expect(second.message).toBe("Explain this beam");expect(second.request_id).not.toBe(first.request_id);expect({...second,request_id:null}).toEqual({...first,request_id:null});});
it("derives Thinking, project checks and action preparation from actual stream events",async()=>{await open();let emit!:(e:AssistantEvent)=>void;let finish!:()=>void;vi.mocked(sendAssistant).mockImplementation((_b,e)=>new Promise<void>(r=>{emit=e;finish=r;}));submit();expect(screen.getByLabelText("Task status")).toHaveTextContent("Thinking");act(()=>emit({type:"tool_start",name:"read_context"}));expect(screen.getByLabelText("Task status")).toHaveTextContent("Checking your project");act(()=>emit({type:"plan",steps:["Read evidence"]}));expect(screen.getByLabelText("Task status")).toHaveTextContent("Preparing an action");act(()=>{emit({type:"delta",text:"A **streamed answer**"});emit({type:"task",task:{...task,id:"new",reply:"A **streamed answer**",events:[{type:"delta",text:"A **streamed answer**"}]}});finish();});await screen.findByText("streamed answer");await waitFor(()=>expect(screen.getByLabelText("Task status")).toHaveTextContent("Completed"));expect(screen.queryByText("A **streamed answer**")).toBeNull();});
it("keeps native read operations simple and navigation allowlisted",async()=>{await open();vi.mocked(sendAssistant).mockImplementation(async(_b,emit)=>{emit({type:"tool_result",name:"read_context",ok:true,result:{kind:"context"}});emit({type:"tool_result",name:"navigate",ok:true,result:{kind:"navigation",href:"https://evil.test",destination:"outside"}});});submit();await screen.findByText("Checked saved project evidence");fireEvent.click(screen.getByRole("button",{name:"Open outside"}));expect(push).not.toHaveBeenCalled();expect(screen.getByText(/Navigation rejected/)).toBeVisible();expect(api.post).not.toHaveBeenCalled();});
it("confirms accessible project identity when opening an existing tool",async()=>{await open();vi.mocked(sendAssistant).mockImplementation(async(_b,emit)=>emit({type:"tool_result",name:"navigate",ok:true,result:{kind:"navigation",href:"/projects/1/workspace",destination:"results",projectId:1}}));submit();fireEvent.click(await screen.findByRole("button",{name:"Open results"}));await screen.findByText(/Opening Test project/);act(()=>window.dispatchEvent(new CustomEvent("geoai:inspector-view",{detail:"analysis"})));await screen.findByText(/Opened Test project/);expect(api.get).toHaveBeenCalledWith("/api/projects/1");expect(api.post).not.toHaveBeenCalled();});
it("requires explicit Preview, rejects dirty state, and supports nonmutating Cancel",async()=>{await open();const preview=vi.fn(),cancel=vi.fn();window.addEventListener("geoai:assistant-position-preview",preview);window.addEventListener("geoai:assistant-preview-cancel",cancel);act(()=>window.dispatchEvent(new CustomEvent("geoai:assistant-context",{detail:request})));vi.mocked(sendAssistant).mockImplementation(async(_b,emit)=>emit({type:"tool_result",name:"prepare_position_preview",ok:true,result:{kind:"position_preview",projectId:1,revisionId:8,componentId:"beam",before:[0,0,0],after:[1,0,0]}}));submit();const button=await screen.findByRole("button",{name:"Preview"});await waitFor(()=>expect(button).toBeEnabled());expect(preview).not.toHaveBeenCalled();fireEvent.click(button);expect(preview).toHaveBeenCalledOnce();act(()=>window.dispatchEvent(new CustomEvent("geoai:assistant-context",{detail:{...request,dirty:true}})));await waitFor(()=>expect(button).toBeDisabled());fireEvent.click(screen.getByRole("button",{name:"Cancel preview"}));expect(cancel).toHaveBeenCalledOnce();expect(api.post).not.toHaveBeenCalled();window.removeEventListener("geoai:assistant-position-preview",preview);window.removeEventListener("geoai:assistant-preview-cancel",cancel);});
it("distinguishes approved test-turn quota from tokens or money and does not retry",async()=>{await open();vi.mocked(sendAssistant).mockRejectedValue(new AssistantRequestError("daily request limit", "DAILY_REQUEST_LIMIT","RATE_LIMITED"));submit();await screen.findAllByText(/approved live test has used all 3 turns/);expect(screen.getByLabelText("Task status")).toHaveTextContent("Usage limit reached");expect(sendAssistant).toHaveBeenCalledOnce();expect(screen.queryByRole("button",{name:"Retry"})).toBeNull();});
it("stops a response, retains the draft, and never sends another request automatically",async()=>{await open();vi.mocked(sendAssistant).mockImplementation((_b,_e,signal)=>new Promise((_r,reject)=>signal.addEventListener("abort",()=>reject(new DOMException("Stopped","AbortError")),{once:true})));submit("Explain context");fireEvent.click(await screen.findByRole("button",{name:"Stop response"}));await screen.findByText(/Usage may be unknown/);expect(sendAssistant).toHaveBeenCalledOnce();expect(screen.getByRole("textbox")).toHaveValue("Explain context");});
it("supports keyboard resizing without covering the entire workspace",async()=>{await open();const separator=screen.getByRole("separator",{name:"Resize assistant"});expect(separator).toHaveAttribute("tabindex","0");fireEvent.keyDown(separator,{key:"ArrowLeft"});expect(separator).toHaveAttribute("aria-valuenow","384");fireEvent.click(screen.getByRole("button",{name:"Expand assistant"}));fireEvent.click(screen.getByRole("button",{name:"Compact assistant"}));expect(separator).toHaveAttribute("aria-valuenow","360");});
it("cancelling an older preview does not hide a later proposal for the same component",async()=>{
 const event:AssistantEvent={type:'tool_result',name:'prepare_position_preview',ok:true,result:{kind:'position_preview',projectId:1,revisionId:8,componentId:'beam',before:[0,0,0],after:[1,0,0]}};
 vi.mocked(api.get).mockImplementation(async p=>p.includes('status')?{enabled:true,state:'AVAILABLE',message:'Ready'}:{tasks:[{...task,id:'first',events:[event]},{...task,id:'second',events:[event]}]});
 await open();act(()=>window.dispatchEvent(new CustomEvent('geoai:assistant-context',{detail:request})));
 await waitFor(()=>expect(screen.getAllByRole('button',{name:'Preview'})).toHaveLength(2));
 fireEvent.click(screen.getAllByRole('button',{name:'Cancel preview'})[0]);
 expect(screen.getAllByRole('button',{name:'Preview'})).toHaveLength(1);
});
it("shows completed history separately from disabled new-message availability",async()=>{
 vi.mocked(api.get).mockImplementation(async p=>p.includes('status')?{enabled:false,state:'AWAITING_SPENDING_APPROVAL',message:'Inference is disabled.'}:p.includes('/workspace/history')?{outcomes:[]}:{tasks:[task]});
 await open();await screen.findByText('Analyze / Results');
 expect(screen.getByLabelText('Task status')).toHaveTextContent('Completed');
 expect(screen.getByLabelText('AI availability')).toHaveTextContent('AI unavailable — awaiting activation');
 fireEvent.change(screen.getByRole('textbox'),{target:{value:'No paid request'}});
 expect(screen.getByRole('button',{name:'Send'})).toBeDisabled();expect(sendAssistant).not.toHaveBeenCalled();
});
it("does not mark historical prepared workspace actions completed without a frontend receipt",async()=>{
 const event:AssistantEvent={type:'tool_result',name:'select_components',ok:true,result:{kind:'workspace_action',actionId:'unconfirmed'}};
 vi.mocked(api.get).mockImplementation(async p=>p.includes('status')?{enabled:false,state:'DISABLED',message:'Disabled'}:p.includes('/workspace/history')?{outcomes:[]}:{tasks:[{...task,events:[event]}]});
 await open();await screen.findByText('Awaiting workspace confirmation');
 expect(screen.getByLabelText('Task status')).not.toHaveTextContent('Completed');
 expect(sendAssistant).not.toHaveBeenCalled();expect(api.post).not.toHaveBeenCalled();
});

it('marks historical primitive receipts as inactive and follows actual lifecycle status',async()=>{
 const event:AssistantEvent={type:'tool_result',name:'prepare_beam_preview',ok:true,result:{kind:'workspace_action',operation:'prepare_beam_preview',actionId:'beam-history',projectId:1,revisionId:8}};
 vi.mocked(api.get).mockImplementation(async p=>p.includes('status')?{enabled:true,state:'AVAILABLE',message:'Mock'}:p.includes('/workspace/history')?{outcomes:[]}:{tasks:[{...task,events:[event]}]});
 await open();await screen.findByText(/Historical preview record/);expect(screen.queryByRole('button',{name:/Apply beam/})).toBeNull();
 act(()=>window.dispatchEvent(new CustomEvent('geoai:primitive-status',{detail:{actionId:'beam-history',projectId:1,phase:'canceled',message:'Canceled - no active approval.'}})));
 expect(screen.getByLabelText('Task status')).toHaveTextContent('Canceled');
 act(()=>window.dispatchEvent(new CustomEvent('geoai:primitive-status',{detail:{actionId:'beam-history',projectId:1,phase:'saved',revisionId:9,message:'Saved beam in revision 9.'}})));
 expect(screen.getByLabelText('Task status')).toHaveTextContent('Saved in revision 9');expect(screen.queryByText(/Historical preview record/)).toBeNull();
 expect(sendAssistant).not.toHaveBeenCalled();expect(api.post).not.toHaveBeenCalled();
});

it("shows no Ready status when inference is disabled without task history",async()=>{
 vi.mocked(api.get).mockImplementation(async p=>p.includes('status')?{enabled:false,state:'AWAITING_SPENDING_APPROVAL',message:'Inference is disabled.'}:p.includes('/workspace/history')?{outcomes:[]}:{tasks:[]});
 await open();await screen.findByText('AI unavailable — awaiting activation');
 expect(screen.getByLabelText('Task status')).toHaveTextContent('No task in progress');
 expect(screen.queryByText('Ready',{exact:true})).toBeNull();
 submit('Do not send');expect(sendAssistant).not.toHaveBeenCalled();
});
it("fails closed for contradictory availability and retains the backend reason",async()=>{
 vi.mocked(api.get).mockImplementation(async p=>p.includes('status')?{enabled:false,state:'AVAILABLE',message:'Provider disabled by administrator.'}:p.includes('/workspace/history')?{outcomes:[]}:{tasks:[]});
 await open();await screen.findByText('AI unavailable — Provider disabled by administrator.');
 submit('Do not send');expect(screen.getByRole('button',{name:'Send'})).toBeDisabled();expect(sendAssistant).not.toHaveBeenCalled();
});

it("renders specific tool action badges instead of generic fallback labels", async () => {
  const toolEvents: AssistantEvent[] = [
    { type: "tool_result", name: "analyze_site_context", ok: true, result: { projectId: 1 } },
    { type: "tool_result", name: "plan_earthworks_grading", ok: true, result: { projectId: 1 } },
    { type: "tool_result", name: "generate_3d_model", ok: true, result: { projectId: 1 } },
    { type: "tool_result", name: "edit_3d_model", ok: true, result: { kind: "model_updated", revisionNumber: 4 } },
    { type: "tool_result", name: "inspect_3d_model", ok: true, result: { projectId: 1 } },
  ];
  vi.mocked(api.get).mockImplementation(async (p) =>
    p.includes("status")
      ? { enabled: true, state: "AVAILABLE", message: "Ready" }
      : p.includes("/workspace/history")
        ? { outcomes: [] }
        : { tasks: [{ ...task, events: toolEvents }] },
  );
  await open();
  await screen.findByText("Analyzed site crossings & terrain");
  expect(screen.getByText("Planned earthworks grading")).toBeVisible();
  expect(screen.getByText("Generated 3D model")).toBeVisible();
  expect(screen.getByText("Edited 3D model (revision 4)")).toBeVisible();
  expect(screen.getByText("Inspected 3D model")).toBeVisible();
  expect(screen.queryByText("Checked requested information")).toBeNull();
});

it("renders 0 to 100 percent progressive BIM layer card and drives layer-by-layer 3D reveal", async () => {
  const { useProjectStore } = await import("@/stores/projectStore");
  useProjectStore.getState().resetSimulation();
  const buildEvent: AssistantEvent = {
    type: "tool_result",
    name: "build_master_structure",
    ok: true,
    result: {
      kind: "master_build_0_to_100",
      projectId: 1,
      scenarioId: 42,
      revisionId: 15,
      masterStructureId: "STRUC-06-009",
      structureLabel: "Cable-stayed bridge",
      categoryTitle: "Bridges & Crossings",
      jurisdiction: "IN",
      componentCount: 18,
      progressiveReveal: true,
      buildStages: [
        { stage_index: 0, progress_pct: 0, tier_key: "cleared_site", title: "Stage 0 · Site Setup & Design Brief", lod_range: "LOD 100", engineering_focus: "Brief synthesis", component_count: 0, cumulative_components: 0, sample_components: [] },
        { stage_index: 1, progress_pct: 22, tier_key: "subsurface_foundation", title: "Layer 1 · Subsurface & Foundations", lod_range: "LOD 100 → 200", engineering_focus: "Piles & caps", component_count: 4, cumulative_components: 4, sample_components: ["Pile Group"] },
        { stage_index: 2, progress_pct: 48, tier_key: "primary_structural_core", title: "Layer 2 · Primary Structural Core", lod_range: "LOD 300", engineering_focus: "Pylons & stay cables", component_count: 6, cumulative_components: 10, sample_components: ["Pylon"] },
        { stage_index: 3, progress_pct: 68, tier_key: "internal_structural_detail", title: "Layer 3 · Internal Reinforcement & Hardware", lod_range: "LOD 350", engineering_focus: "Anchorages & cages", component_count: 3, cumulative_components: 13, sample_components: ["Rebar Cage"] },
        { stage_index: 4, progress_pct: 86, tier_key: "decks_slabs", title: "Layer 4 · Decks, Slabs & Circulation", lod_range: "LOD 350", engineering_focus: "Deck segments", component_count: 3, cumulative_components: 16, sample_components: ["Bridge Deck"] },
        { stage_index: 5, progress_pct: 100, tier_key: "outer_envelope_finishes", title: "Layer 5 · Outer Envelope, MEPF & Finishes", lod_range: "LOD 350 → 400", engineering_focus: "Barriers & lighting", component_count: 2, cumulative_components: 18, sample_components: ["Crash Barrier"] },
      ],
      boqSummary: { currency: "INR", estimatedCostLocal: 12500000, totalVolumeM3: 940, totalMassTons: 2250 },
      engineeringReview: { jurisdiction: "IN", overallStatus: "PROVISIONAL", missingInputs: [{ field: "soil_bearing_kpa", impact: "Provisional SBC" }], checksCount: 2, signoffStatus: "PENDING" },
    },
  };
  vi.mocked(api.get).mockImplementation(async (p) =>
    p.includes("status")
      ? { enabled: true, state: "AVAILABLE", message: "Ready" }
      : p.includes("/workspace/history")
        ? { outcomes: [] }
        : { tasks: [{ ...task, events: [buildEvent] }] },
  );
  await open();
  await screen.findByText("Cable-stayed bridge");
  expect(screen.getByText("0%")).toBeVisible();
  expect(screen.getByText("100%")).toBeVisible();
  expect(screen.getByText(/Layer 2 · Primary Structural Core/)).toBeVisible();
  fireEvent.click(screen.getByText(/Layer 2 · Primary Structural Core/).closest("button")!);
  expect(useProjectStore.getState().simMode).toBe("4d");
  expect(useProjectStore.getState().constructionPhaseIndex).toBe(2);
  fireEvent.click(screen.getByRole("button", { name: "Replay 0→100%" }));
  expect(useProjectStore.getState().isPlaying4D).toBe(true);
  expect(useProjectStore.getState().constructionPhaseIndex).toBe(0);
});

it("renders architectural site analysis compass card, mistakes audit, and populates prompt on build click", async () => {
  const archEvent: AssistantEvent = {
    type: "tool_result",
    name: "explore_architecture_options",
    ok: true,
    result: {
      kind: "architectural_site_analysis",
      projectId: 1,
      coreElements: {
        locationContext: { treesInsideParcel: 1 },
        topographyWatershed: { effectiveSlopePct: 6.4, downslopeDirection: "S" },
        solarGeometry: { winterSolstice: { noonAltitudeDeg: 53.6 } },
        climateMicroclimate: { climateRegime: "SUBTROPICAL_OR_HIGHLAND" },
        buildableEnvelope: { netBuildableAreaSqm: 720, setbackLossPct: 28 },
      },
      synthesis: {
        optimalOrientationDeg: 0,
        primaryEntrySide: "S",
        serviceCoreSide: "W",
        designDirectives: ["Orient long facade E-W and buffer West core."],
      },
      mistakesAudit: [
        {
          id: "M3_TOPOGRAPHY_AND_DRAINAGE",
          title: "Flat-Slab Assumption on Slope & Runoff Swale",
          severity: "HIGH",
          status: "WARN",
          finding: "6.4% downslope S",
          remediation: "Use stepped split-level plinth",
        },
      ],
      evidenceBoundaries: [{ field: "SOIL_BEARING_CAPACITY", status: "UNKNOWN", rule: "[PREVIEW_ASSUMPTION]" }],
      diagramData: {
        parcelPolygonEnu: [[-18, -14], [18, -14], [18, 14], [-18, 14]],
        buildablePolygonEnu: [[-15, -8], [15, -8], [15, 11], [-15, 11]],
        treeCirclesEnu: [[0, 0, 4]],
        primaryFrontageSide: "S",
        downslopeBearingDeg: 180,
        winterNoonAzimuthDeg: 180,
        optimalSolarAxisDeg: 0,
        halfExtentM: 22,
      },
      options: [
        {
          massingStyle: "courtyard",
          label: "Passive Solar & Tree-Court Block",
          totalFloors: 5,
          footprintWidthM: 28,
          footprintDepthM: 18,
          coveragePct: 36,
          far: 1.8,
          facadeBearingDeg: 0,
          entranceFrontage: "S",
          solarAlignmentScore: 95,
          frontageFitScore: 90,
          bestFor: "Preserves on-site tree TPZ",
          generatePrompt: "Generate building (Courtyard): massing_style=courtyard, site_bearing_deg=0",
        },
      ],
    },
  };
  vi.mocked(api.get).mockImplementation(async (p) =>
    p.includes("status")
      ? { enabled: true, state: "AVAILABLE", message: "Ready" }
      : p.includes("/workspace/history")
        ? { outcomes: [] }
        : { tasks: [{ ...task, events: [archEvent] }] },
  );
  await open();
  await screen.findByText("Architectural Site Analysis & Synthesis");
  expect(screen.getByRole("img", { name: /Site parcel solar, slope, setback, and frontage compass/ })).toBeVisible();
  expect(screen.getByText(/Buildable 720 m²/)).toBeVisible();
  expect(screen.getByText(/Flat-Slab Assumption/)).toBeVisible();
  const boundarySummary = screen.getByText(/Field Evidence Boundaries \(1 unverified\)/);
  expect(boundarySummary).toBeVisible();
  fireEvent.click(boundarySummary);
  expect(screen.getByText("Soil Bearing Capacity")).toBeVisible();
  expect(screen.getByText("UNKNOWN")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Build Option in 3D" }));
  expect(screen.getByRole("textbox")).toHaveValue("Generate building (Courtyard): massing_style=courtyard, site_bearing_deg=0");
});

it("also renders the architectural site compass card for analyze_site_context results", async () => {
  const siteEvent: AssistantEvent = {
    type: "tool_result",
    name: "analyze_site_context",
    ok: true,
    result: {
      projectId: 38,
      architecturalAnalysis: {
        coreElements: {
          locationContext: { treesInsideParcel: 2 },
          topographyWatershed: { effectiveSlopePct: 0.0, downslopeDirection: "flat" },
          solarGeometry: { winterSolstice: { noonAltitudeDeg: 53.6 } },
          climateMicroclimate: { climateRegime: "TROPICAL_COOLING" },
          buildableEnvelope: { netBuildableAreaSqm: 1037.7, setbackLossPct: 29 },
        },
        synthesis: {
          optimalOrientationDeg: 0,
          primaryEntrySide: "W",
          serviceCoreSide: "N",
          designDirectives: ["Orient entrance west toward main street."],
        },
        mistakesAudit: [],
        evidenceBoundaries: [],
        diagramData: {
          parcelPolygonEnu: [[-20, -18], [20, -18], [20, 18], [-20, 18]],
          buildablePolygonEnu: [[-17, -15], [17, -15], [17, 15], [-17, 15]],
          primaryFrontageSide: "W",
          downslopeBearingDeg: 0,
          winterNoonAzimuthDeg: 180,
          optimalSolarAxisDeg: 0,
          halfExtentM: 25,
        },
      },
    },
  };
  vi.mocked(api.get).mockImplementation(async (p) =>
    p.includes("status")
      ? { enabled: true, state: "AVAILABLE", message: "Ready" }
      : p.includes("/workspace/history")
        ? { outcomes: [] }
        : { tasks: [{ ...task, events: [siteEvent] }] },
  );
  await open();
  await screen.findByText("Architectural Site Analysis & Synthesis");
  expect(screen.getByRole("img", { name: /Site parcel solar, slope, setback, and frontage compass/ })).toBeVisible();
  expect(screen.getByText(/Buildable 1037.7 m²/)).toBeVisible();
});

it("defaults dock width to 440px on wide viewports, suppresses stale notice for unsaved revision_id=null, and toggles paused map snap when drawing attached", async () => {
  const prevWidth = window.innerWidth;
  Object.defineProperty(window, "innerWidth", { configurable: true, value: 1440 });
  window.localStorage.removeItem("struvocivil.assistant.width");

  const unsavedTask: AssistantTask = {
    id: "unsaved-1",
    request: { project_id: 1, revision_id: null, selected_ids: [], dirty: false, message: "Draft pavilion", model: request.model, page: "/projects/1/workspace" },
    status: "SUCCEEDED",
    reply: "Draft ready.",
    events: [
      { type: "tool_result", name: "search_universal_library", ok: true, result: { queriesRun: ["arch"], totalUnique: 3 } },
      { type: "tool_result", name: "analyze_site_context", ok: true, result: { projectId: 1 } },
    ],
    model: request.model,
  };
  vi.mocked(api.get).mockImplementation(async (p) =>
    p.includes("status")
      ? { enabled: true, state: "AVAILABLE", message: "Ready" }
      : p.includes("/workspace/history")
        ? { outcomes: [] }
        : { tasks: [unsavedTask] },
  );

  try {
    render(<SiteAssistant />);
    fireEvent.click(screen.getByRole("button", { name: "StruvoCivil Assistant" }));
    await screen.findByText("Draft ready.");
    act(() => window.dispatchEvent(new CustomEvent("geoai:assistant-context", { detail: { project_id: 1, revision_id: null, selected_ids: [], dirty: false } })));

    expect(screen.getByRole("separator", { name: "Resize assistant" })).toHaveAttribute("aria-valuenow", "440");
    expect(screen.queryByText(/Earlier or unsaved context/)).toBeNull();
    expect(screen.getByText("Researched site & Universal Library")).toBeVisible();

    const fileInput = screen.getByLabelText("Attach CAD file or image") as HTMLInputElement;
    const sampleFile = new File([new Uint8Array([1, 2, 3, 4])], "cat.png", { type: "image/png" });
    const origFileReader = globalThis.FileReader;
    const origImage = globalThis.Image;
    class MockReader {
      result: string | null = null;
      onload: (() => void) | null = null;
      readAsDataURL() {
        this.result = "data:image/png;base64,AAAA";
        this.onload?.();
      }
    }
    class MockImage {
      width = 400;
      height = 300;
      onload: (() => void) | null = null;
      set src(_v: string) {
        this.onload?.();
      }
    }
    vi.stubGlobal("FileReader", MockReader);
    vi.stubGlobal("Image", MockImage);
    fireEvent.change(fileInput, { target: { files: [sampleFile] } });
    vi.stubGlobal("FileReader", origFileReader);
    vi.stubGlobal("Image", origImage);

    await screen.findByText("Map: Off");
    // Quick chips render on one strip when input is empty and hide once the user types
    expect(screen.getByRole("button", { name: "Analyze Drawing & Plan" })).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: /Map: Off/i }));
    expect(screen.getByText("Map: On")).toBeVisible();
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "Generate 3D" } });
    expect(screen.queryByRole("button", { name: "Analyze Drawing & Plan" })).toBeNull();
  } finally {
    window.localStorage.removeItem("struvocivil.assistant.width");
    Object.defineProperty(window, "innerWidth", { configurable: true, value: prevWidth });
  }
});

it("deduplicates VerificationSummaryCard to 1 per turn, collapses superseded proposals, suppresses false stale banner on created revision, and shows active drawing ref chip", async () => {
  const report1 = {
    kind: "universal_blueprint_simulation",
    passed: false,
    status: "NEEDS_REVIEW",
    title: "Feline Pavilion",
    summary: { max_member_dcr: 1.45, max_bearing_kpa: 210, soil_bearing_kpa: 200 },
  };
  const report2 = {
    kind: "universal_blueprint_simulation",
    passed: true,
    status: "PASSED",
    title: "Feline Pavilion",
    verificationDigest: "digest-final-1",
    summary: {
      passed: true,
      equilibrium_verified: true,
      max_member_dcr: 0.68,
      max_deflection_mm: 7.4,
      max_bearing_kpa: 112.5,
      soil_bearing_kpa: 200,
      universal_component_count: 68,
    },
    autoSizingDiff: [{ iteration: 1, member_id: "arch_rib_1", change: "SHS-100X100X5 -> SHS-150X150X6", reason: "DCR" }],
  };

  const olderTask: AssistantTask = {
    id: "turn-1",
    status: "SUCCEEDED",
    model: request.model,
    reply: "Initial proposal.",
    request: { ...request, revision_id: 7, attached_image_name: "feline-pavilion-sheet.png", message: "Analyze drawing" },
    events: [
      { type: "drawing_brief", brief: { title: "Feline Pavilion", source_filename: "feline-pavilion-sheet.png" } },
      {
        type: "tool_result",
        name: "synthesize_universal_structure",
        ok: true,
        result: {
          kind: "review_proposal",
          name: "synthesize_universal_structure",
          projectId: 1,
          requestRevisionId: 7,
          taskId: "turn-1",
          proposalId: "prop-old",
          selectedIds: [],
          title: "Feline Pavilion",
          verificationReport: report2,
        },
      },
    ],
  };

  const latestTask: AssistantTask = {
    id: "turn-2",
    status: "SUCCEEDED",
    model: request.model,
    reply: "Generated and verified Feline Pavilion.",
    request: { ...request, revision_id: 7, message: "generate 3d" },
    events: [
      {
        type: "step_plan",
        round: 4,
        maxRounds: 12,
        steps: [
          { id: "1", title: "Analyze drawing", status: "done" },
          { id: "2", title: "Run 3D FEA", status: "done" },
        ],
      },
      { type: "round_note", round: 2, text: "Resized arch ribs on pass 2." },
      { type: "tool_result", name: "simulate_universal_blueprint", ok: false, error: "Auto-retrying", result: report1 },
      { type: "tool_result", name: "simulate_universal_blueprint", ok: true, result: report2 },
      {
        type: "tool_result",
        name: "synthesize_universal_structure",
        ok: true,
        result: {
          kind: "review_proposal",
          name: "synthesize_universal_structure",
          projectId: 1,
          requestRevisionId: 8,
          taskId: "turn-2",
          proposalId: "prop-new",
          selectedIds: ["beam"],
          title: "Feline Pavilion",
          verificationReport: report2,
        },
      },
      {
        type: "tool_result",
        name: "approve_proposal",
        ok: true,
        result: {
          kind: "universal_structure_synthesized",
          title: "Feline Pavilion",
          revisionId: 8,
          revisionNumber: 8,
          universalComponentCount: 68,
          glbUrl: "/storage/rev8.glb",
        },
      },
    ],
  };

  vi.mocked(api.get).mockImplementation(async (p) =>
    p.includes("status")
      ? { enabled: true, state: "AVAILABLE", message: "Ready" }
      : p.includes("/workspace/history")
        ? { outcomes: [] }
        : { tasks: [olderTask, latestTask] },
  );

  await open();
  act(() => window.dispatchEvent(new CustomEvent("geoai:assistant-context", { detail: request })));
  await screen.findByText("Generated and verified Feline Pavilion.");

  // Turn-1's superseded proposal collapses to a 1-line strip; Turn-2 renders EXACTLY ONE VerificationSummaryCard
  // despite 2 simulate calls + review_proposal
  const reportCards = screen.getAllByLabelText("FEA Verification Report: Feline Pavilion");
  expect(reportCards).toHaveLength(1);

  // Turn-2's WorkflowTracePanel is auto-collapsed with summary pill
  expect(screen.getByText("2/2 steps · 4 rounds · 1 auto-repair")).toBeInTheDocument();

  // Turn-1's proposal is auto-collapsed into 1-line superseded strip
  expect(screen.getByText("Superseded proposal · Rev 7")).toBeInTheDocument();

  // Turn-2 created revision 8 so only turn-1 shows stale context (turn-2 suppresses false stale banner!)
  expect(screen.getAllByText(/Earlier or unsaved context/)).toHaveLength(1);

  // Active drawing reference chip is displayed and dismissible
  expect(screen.getByText("Active drawing ref: feline-pavilion-sheet.png")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Clear active drawing reference" }));
  expect(screen.queryByText("Active drawing ref: feline-pavilion-sheet.png")).toBeNull();
});

it("sends autonomous_mode when toggled and renders phase stepper, Project Created card, validation findings, and self-fix trace", async () => {
  await open();
  const autoBtn = screen.getByRole("button", { name: "Toggle autonomous mode" });
  expect(autoBtn).toHaveAttribute("aria-pressed", "false");
  fireEvent.click(autoBtn);
  expect(autoBtn).toHaveAttribute("aria-pressed", "true");

  const autonomousEvents: AssistantEvent[] = [
    { type: "agent_phase", phase: "plan", label: "Plan" },
    { type: "agent_phase", phase: "project_setup", label: "Project" },
    {
      type: "project_created",
      project: {
        project_id: 912,
        name: "Ganga Bridge Sector",
        crs: "EPSG:32643",
        code_profile: "IN_IS456_2000_IS13920_2016",
        cde_state: "WIP",
      },
    },
    { type: "agent_phase", phase: "execute", label: "Execute" },
    { type: "agent_phase", phase: "validate", label: "Validate" },
    {
      type: "validation_finding",
      finding: {
        gate: "Gate 3",
        severity: "ERROR",
        code: "COVER_TOO_SMALL",
        message: "Footing outer cover 35 mm < 50 mm minimum.",
        repairable: true,
      },
    },
    { type: "agent_phase", phase: "self_fix", label: "Self-Fix" },
    {
      type: "self_fix_attempt",
      attempt: 1,
      max_attempts: 4,
      root_cause: "Footing outer cover 35 mm < 50 mm minimum.",
      applied_fix: "Increased footing bottom cover to 55 mm",
      before_failures: 1,
      after_failures: 0,
      status: "resolved",
    },
    { type: "agent_phase", phase: "complete", label: "Complete" },
  ];

  vi.mocked(sendAssistant).mockImplementation(async (_body, emit) => {
    for (const ev of autonomousEvents) emit(ev);
    emit({
      type: "task",
      task: {
        ...task,
        id: "auto-1",
        status: "SUCCEEDED",
        reply: "Autonomous engineering workflow verified.",
        events: autonomousEvents,
      },
    });
  });

  submit("Create and verify RC bridge pier");
  await screen.findByText("Autonomous engineering workflow verified.");

  expect(vi.mocked(sendAssistant).mock.calls[0][0]).toMatchObject({
    autonomous_mode: true,
  });

  const phaseList = screen.getByLabelText("Autonomous agent workflow phases");
  expect(phaseList).toBeVisible();
  expect(phaseList).toHaveTextContent("6/6 phases");

  const projectCard = screen.getByLabelText("Project Created");
  expect(projectCard).toHaveTextContent("#912");
  expect(projectCard).toHaveTextContent("EPSG:32643");
  expect(projectCard).toHaveTextContent("IN_IS456_2000_IS13920_2016");
  expect(projectCard).toHaveTextContent("WIP");
  fireEvent.click(screen.getByRole("button", { name: "Open project" }));
  expect(push).toHaveBeenCalledWith("/projects/912/workspace");

  const findingsCard = screen.getByLabelText("Validation Findings");
  expect(findingsCard).toHaveTextContent("Gate 3");
  expect(findingsCard).toHaveTextContent("COVER_TOO_SMALL");
  expect(findingsCard).toHaveTextContent("auto-fixable");

  const selfFixSection = screen.getByLabelText("Self-Fix Iterations");
  expect(selfFixSection).toHaveTextContent("Self-Fix Attempt 1/4");
  expect(selfFixSection).toHaveTextContent("1 → 0 failures");
  expect(selfFixSection).toHaveTextContent("Increased footing bottom cover to 55 mm");
});

it("supports in-chat search, turn filtering, and reset from header search control", async () => {
  const planTask: AssistantTask = {
    id: "t-plan",
    request: { ...request, message: "Draft a structural plan for the pavilion" },
    status: "SUCCEEDED",
    model: request.model,
    reply: "Drafted Engineering Plan Artifact.",
    events: [{ type: "engineering_plan", plan: { kind: "engineering_plan", title: "Pavilion Plan", projectBrief: "Span 14m", morphologyDecomposition: [], structuralSystem: "Arch", loadPath: [], universalComponents: [], designCode: "IS 456", loadCases: [], assumptionsAndUnknowns: [], verificationCriteria: [], approvePrompt: "Generate 3D" } }],
  };
  const errTask: AssistantTask = {
    id: "t-err",
    request: { ...request, message: "Check footings bearing" },
    status: "FAILED",
    model: request.model,
    error: "Inference unavailable",
    reply: "",
    events: [],
  };

  vi.mocked(api.get).mockImplementation(async (p) =>
    p.includes("status")
      ? { enabled: true, state: "AVAILABLE", message: "Ready" }
      : p.includes("/workspace/history")
        ? { outcomes: [] }
        : { tasks: [planTask, errTask] },
  );

  await open();
  await screen.findByText("Drafted Engineering Plan Artifact.");
  expect(screen.getByText("Check footings bearing")).toBeVisible();

  fireEvent.click(screen.getByRole("button", { name: "Search conversation" }));
  const searchInput = await screen.findByLabelText("Search chat messages");
  fireEvent.change(searchInput, { target: { value: "footings" } });

  expect(screen.queryByText("Draft a structural plan for the pavilion")).toBeNull();
  expect(
    screen.getByText((_, el) => el?.tagName === "P" && el.textContent === "Check footings bearing"),
  ).toBeVisible();
  expect(document.querySelector("mark.assistant-search-mark")).toHaveTextContent("footings");

  fireEvent.click(screen.getByRole("button", { name: "Clear chat search" }));
  expect(await screen.findByText("Draft a structural plan for the pavilion")).toBeVisible();

  fireEvent.click(screen.getByRole("button", { name: "Plans" }));
  expect(screen.getByText("Draft a structural plan for the pavilion")).toBeVisible();
  expect(screen.queryByText("Check footings bearing")).toBeNull();

  fireEvent.change(screen.getByLabelText("Search chat messages"), { target: { value: "nonexistentxyz" } });
  expect(await screen.findByText("No matching messages or tool cards")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Reset search" }));
  expect(await screen.findByText("Check footings bearing")).toBeVisible();
});

it("keeps composer unlocked on 422 errors and when /history fails while /status succeeds", async () => {
  vi.mocked(api.get).mockImplementation(async (p) => {
    if (p.includes("status")) return { enabled: true, state: "AVAILABLE", message: "Ready" };
    if (p.includes("/history")) throw new Error("Temporary history timeout");
    return { outcomes: [] };
  });
  await open();
  expect(await screen.findByText(/Temporary history timeout/)).toBeVisible();
  fireEvent.change(screen.getByRole("textbox"), { target: { value: "Retry after history error" } });
  expect(screen.getByRole("button", { name: "Send" })).toBeEnabled();

  vi.mocked(sendAssistant).mockRejectedValueOnce(new AssistantRequestError("Validation rejected (422)", "INVALID_INPUT"));
  fireEvent.click(screen.getByRole("button", { name: "Send" }));
  expect(await screen.findByText(/Validation rejected \(422\)/)).toBeVisible();
  expect(screen.getByLabelText("Task status")).toHaveTextContent("Turn failed");
  fireEvent.change(screen.getByRole("textbox"), { target: { value: "Follow-up prompt" } });
  expect(screen.getByRole("button", { name: "Send" })).toBeEnabled();
});

it("hides stale proposal Approve buttons on FAILED turns and avoids Connection error for validation failures", async () => {
  const failedTurnWithProposal: AssistantTask = {
    id: "t-failed-prop",
    request: { ...request, message: "Generate 3D" },
    status: "FAILED",
    error: "Gemini or tool response failed validation or is unavailable. No fallback response was generated.",
    error_code: "INVALID_RESPONSE",
    reply: "",
    model: request.model,
    events: [
      {
        type: "tool_result",
        name: "synthesize_universal_structure",
        ok: true,
        result: {
          kind: "review_proposal",
          name: "synthesize_universal_structure",
          projectId: 1,
          requestRevisionId: 8,
          taskId: "t-failed-prop",
          proposalId: "dead-prop",
          selectedIds: ["beam"],
          title: "Pavilion",
        },
      },
    ],
  };
  vi.mocked(api.get).mockImplementation(async (p) =>
    p.includes("status")
      ? { enabled: true, state: "AVAILABLE", message: "Ready" }
      : p.includes("/workspace/history")
        ? { outcomes: [] }
        : { tasks: [failedTurnWithProposal] },
  );
  await open();
  expect(await screen.findByText(/This turn did not finish/i)).toBeVisible();
  expect(screen.queryByRole("button", { name: /Approve & Save 3D Model/i })).toBeNull();
});

it("highlights search matches, toggles via geoai:toggle-site-assistant, and stays floating below 768px", async () => {
  const originalMatchMedia = window.matchMedia;
  window.matchMedia = vi.fn().mockImplementation((q: string) => ({
    matches: false,
    media: q,
    onchange: null,
    addListener: vi.fn(),
    removeListener: vi.fn(),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    dispatchEvent: vi.fn(),
  }));
  const dock = document.createElement("div");
  dock.id = "workspace-assistant-slot";
  document.body.appendChild(dock);

  try {
    vi.mocked(api.get).mockImplementation(async (p) =>
      p.includes("status")
        ? { enabled: true, state: "AVAILABLE", message: "Ready" }
        : p.includes("/workspace/history")
          ? { outcomes: [] }
          : { tasks: [{ ...task, reply: "Review **archbeam** shear capacity." }] },
    );
    render(<SiteAssistant />);
    act(() => window.dispatchEvent(new Event("geoai:toggle-site-assistant")));
    expect(await screen.findByLabelText("StruvoCivil Assistant")).toBeVisible();
    // Below 768px it must NOT portal into the hidden md:flex workspace slot
    expect(dock.querySelector("#site-assistant-panel")).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Search conversation" }));
    fireEvent.change(await screen.findByLabelText("Search chat messages"), { target: { value: "archbeam" } });
    expect(document.querySelectorAll("mark.assistant-search-mark").length).toBeGreaterThan(0);

    act(() => window.dispatchEvent(new Event("geoai:toggle-site-assistant")));
    await waitFor(() => expect(screen.queryByLabelText("StruvoCivil Assistant")).toBeNull());
  } finally {
    dock.remove();
    window.matchMedia = originalMatchMedia;
  }
});
