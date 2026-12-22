import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import EngineeringDockPanel from "./EngineeringDockPanel";
import type { EditableModelEditor } from "@/hooks/useEditableModelEditor";
import type { Project } from "@/lib/types";
import { useProjectStore } from "@/stores/projectStore";

const get=vi.fn(),post=vi.fn();
vi.mock("@/lib/api",()=>({api:{get:(...args:unknown[])=>get(...args),post:(...args:unknown[])=>post(...args)},formatApiErrorMessage:(error:Error)=>error.message}));
const project={id:5,alignment_geojson:{type:"LineString",coordinates:[[0,0],[.01,0]]}} as Project;
const editor={document:{components:[{id:"deck",name:"Deck",category:"deck",visible:true,geometry:{kind:"box",size:[10,6,2]},transform:{position:[0,0,5],rotation_deg:[0,0,0],scale:[1,1,1]},material:{color:"#fff",roughness:1,metalness:0}}]},baseRevision:{id:12,revision_number:2},dirty:false,select:vi.fn(),validateDraft:vi.fn().mockResolvedValue({})} as unknown as EditableModelEditor;
beforeEach(()=>{get.mockReset();post.mockReset();get.mockImplementation((url:string)=>Promise.resolve(url.endsWith("evidence")?{readiness:"VISUAL_REFERENCE"}:[]));useProjectStore.setState({undergroundView:false});});
describe("engineering dock",()=>{
  it("shows unsupported quantities as unavailable and real readiness",async()=>{
    render(<EngineeringDockPanel project={project} editor={editor}/>);
    expect(screen.getAllByText("Unavailable").length).toBeGreaterThan(0);
    fireEvent.click(screen.getByRole("tab",{name:"VALIDATION"}));
    await screen.findByText("Readiness: Visual reference");
    expect(screen.getByText(/No engineering clearance/)).toBeVisible();
  });
  it("sections rendered geometry, applies view-only clipping and restores clipping on unmount",()=>{
    const events:unknown[]=[];const listener=(event:Event)=>events.push((event as CustomEvent).detail);window.addEventListener("geoai:analysis-clip",listener);
    const view=render(<EngineeringDockPanel project={project} editor={editor} initialTab="SECTION"/>);
    expect(screen.getByRole("img",{name:"Design cross section"}).querySelectorAll("polyline").length).toBeGreaterThan(0);
    fireEvent.change(screen.getByLabelText("Analysis clipping"),{target:{value:"horizontal"}});
    expect(events.at(-1)).toEqual({mode:"horizontal",value:0,size:50});
    fireEvent.click(screen.getByLabelText("Underground view"));expect(useProjectStore.getState().undergroundView).toBe(true);
    view.unmount();expect(events.at(-1)).toEqual({mode:"off",value:0,size:50});window.removeEventListener("geoai:analysis-clip",listener);
  });
  it("keeps failed terrain profiles explicit instead of adding fabricated stations",async()=>{
    post.mockRejectedValue(new Error("Authoritative terrain required"));
    render(<EngineeringDockPanel project={project} editor={editor} initialTab="PROFILE"/>);
    fireEvent.click(screen.getByRole("button",{name:"Create terrain profile"}));
    await waitFor(()=>expect(screen.getByRole("alert")).toHaveTextContent("Authoritative terrain required"));
    expect(screen.queryByRole("img",{name:"Alignment terrain profile"})).toBeNull();
    expect(post).toHaveBeenCalledWith("/api/projects/5/engineering/analyses/profile",{model_revision_id:12,station_interval_m:20});
  });
  it("counts piles, pile_caps, raft, and footings as foundations and includes STEEL-FE500 rebar in Steel KPI",()=>{
    const rccEditor={
      document:{components:[
        {id:"p1",name:"Pile 1",category:"piles",visible:true,geometry:{kind:"box",size:[1,1,5]},transform:{position:[0,0,-2],rotation_deg:[0,0,0],scale:[1,1,1]},material:{color:"#888",roughness:0.8,metalness:0}},
        {id:"pc1",name:"Pile Cap 1",category:"pile_caps",visible:true,geometry:{kind:"box",size:[3,3,1]},transform:{position:[0,0,0],rotation_deg:[0,0,0],scale:[1,1,1]},material:{color:"#888",roughness:0.8,metalness:0}},
        {id:"c1",name:"Col 1",category:"columns",visible:true,geometry:{kind:"box",size:[1,1,3]},transform:{position:[0,0,2],rotation_deg:[0,0,0],scale:[1,1,1]},material:{color:"#aaa",roughness:0.7,metalness:0}},
      ]},
      baseRevision:{id:14,revision_number:1},
      dirty:false,
      select:vi.fn(),
      validateDraft:vi.fn().mockResolvedValue({}),
    } as unknown as EditableModelEditor;
    render(<EngineeringDockPanel project={project} editor={rccEditor} baselineEstimate={{concrete_m3:420,steel_kg:0,rebar_kg:46200,excavation_m3:90,total_cost_estimate:1200000,currency:"INR"}}/>);
    expect(screen.getByText("46,200 kg")).toBeVisible();
    expect(within(screen.getByText("Foundations", { selector: "dt" }).parentElement!).getByText("2 objects")).toBeVisible();
  });
  it("renders safely when legacy components omit material, color, or universal geometry",()=>{
    const legacyEditor={
      document:{components:[
        {id:"legacy-road",name:"Legacy Road",category:"road",visible:true,geometry:{kind:"box",size:[10,4,0.5]},transform:{position:[0,0,0],rotation_deg:[0,0,0],scale:[1,1,1]},universal:{}},
        {id:"legacy-curb",name:"Legacy Curb",category:"road",visible:true,geometry:{kind:"box",size:[10,0.3,0.2]},transform:{position:[0,2,0.1],rotation_deg:[0,0,0],scale:[1,1,1]},material:{color:""}},
        {id:"civil-pavement-1",name:"Highway Pavement Segment Stn 0m",category:"road",visible:true,geometry:{kind:"box",size:[14,25,0.62]},material:null,transform:{position:[0,0,0.31],rotation_deg:[0,0,0],scale:[1,1,1]},universal:{identity:{component_id:"civil-pavement-1",catalog_id:"tr.road.flexible_pavement",family:"roads",variant:"HWY-4LANE-FLEX",revision:1},quantities:{count:1,length_m:25,area_m2:350,volume_m3:217,mass_kg:503440,unit:"m3",included:true},material:{material_id:"asphalt"}}},
        {id:"legacy-no-geom",name:"Missing Geom",category:"road",visible:true,material:null,transform:{position:[0,0,0],rotation_deg:[0,0,0],scale:[1,1,1]}},
        {id:"legacy-unknown-geom",name:"Unknown Geom",category:"road",visible:true,geometry:{kind:"unsupported_kind"},material:null,transform:{position:[0,0,0],rotation_deg:[0,0,0],scale:[1,1,1]}},
      ]},
      baseRevision:{id:23,revision_number:23},
      dirty:false,
      select:vi.fn(),
      validateDraft:vi.fn().mockResolvedValue({}),
    } as unknown as EditableModelEditor;
    const view=render(<EngineeringDockPanel project={project} editor={legacyEditor} initialTab="SECTION"/>);
    const scope=within(view.container);
    expect(scope.getByRole("img",{name:"Design cross section"}).querySelectorAll("polyline").length).toBeGreaterThan(0);
    fireEvent.click(scope.getByRole("tab",{name:"QUANTITIES"}));
    expect(scope.getByText(/Revision 23/)).toBeVisible();
  });
});
