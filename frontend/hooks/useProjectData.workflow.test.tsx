import { act, cleanup, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useProjectData } from "./useProjectData";
import { useProjectStore } from "@/stores/projectStore";
import type { ScenarioSummary } from "@/lib/types";
const mocks=vi.hoisted(()=>({get:vi.fn(),optional:vi.fn()}));
vi.mock("@/lib/api",()=>({api:{get:mocks.get,getOptional:mocks.optional},ApiError:class extends Error{status=404;}}));
vi.mock("@/lib/firebase-auth",()=>({sessionRevision:()=>0,assertSession:vi.fn()}));
const summary=(id:number)=>({scenario_id:id,name:`SYNTHETIC ${id}`,status:"completed"} as ScenarioSummary);
function deferred<T>() {let resolve!:(v:T)=>void;const promise=new Promise<T>(r=>{resolve=r;});return {promise,resolve};}
beforeEach(()=>{vi.clearAllMocks();localStorage.clear();mocks.get.mockImplementation((path:string)=>Promise.resolve(/\/projects\/\d+$/.test(path)?{id:Number(path.split("/").at(-1)),project_type:"building"}:[]));mocks.optional.mockResolvedValue(null);});
afterEach(()=>{cleanup();useProjectStore.setState(useProjectStore.getInitialState(),true);});
it("rejects late aggregate data after rapid project switching",async()=>{
  const old=deferred<unknown>();mocks.get.mockImplementation((path:string)=>path==="/api/projects/91001"?old.promise:Promise.resolve(path==="/api/projects/91002"?{id:91002,project_type:"building"}:[]));
  const h=renderHook(({id})=>useProjectData(id),{initialProps:{id:91001}});
  await waitFor(()=>expect(mocks.get).toHaveBeenCalled());h.rerender({id:91002});
  await waitFor(()=>expect(h.result.current.project?.id).toBe(91002));
  await act(async()=>{old.resolve({id:91001,project_type:"building"});});
  expect(h.result.current.project?.id).toBe(91002);expect(useProjectStore.getState().project?.id).toBe(91002);
});
it.each([Number.NaN,0,-1,1.5,2147483648])('rejects invalid project identity %s without an endless loading state or API request',async id=>{
 const h=renderHook(()=>useProjectData(id));await waitFor(()=>expect(h.result.current.loading).toBe(false));expect(h.result.current.error).toMatch(/Invalid project identity/);expect(h.result.current.project).toBeNull();expect(mocks.get).not.toHaveBeenCalled();expect(mocks.optional).not.toHaveBeenCalled();
});
it('recovers from an invalid project route when a valid project is opened',async()=>{
 const h=renderHook(({id})=>useProjectData(id),{initialProps:{id:Number.NaN}});await waitFor(()=>expect(h.result.current.error).toMatch(/Invalid project identity/));h.rerender({id:91001});await waitFor(()=>expect(h.result.current.project?.id).toBe(91001));await waitFor(()=>expect(h.result.current.loading).toBe(false));expect(h.result.current.error).toBe('');
});
it('opens saved project data when browser scenario preferences cannot be read',async()=>{
 const read=vi.spyOn(Storage.prototype,'getItem').mockImplementation(()=>{throw new DOMException('Synthetic storage denied','SecurityError');});
 try {const h=renderHook(()=>useProjectData(91001));await waitFor(()=>expect(h.result.current.loading).toBe(false));expect(h.result.current.project?.id).toBe(91001);expect(h.result.current.error).toBe('');} finally {read.mockRestore();}
});
it('keeps the confirmed selected scenario when its optional browser preference cannot be written',async()=>{
 const h=renderHook(()=>useProjectData(91001));await waitFor(()=>expect(h.result.current.loading).toBe(false));mocks.optional.mockResolvedValue({scenario_id:2,name:'SYNTHETIC saved',status:'completed'});
 const write=vi.spyOn(Storage.prototype,'setItem').mockImplementation(()=>{throw new DOMException('Synthetic storage full','QuotaExceededError');});
 try {await act(async()=>{await expect(h.result.current.selectScenario(summary(2))).resolves.toBe(true);});expect(h.result.current.scenario?.id).toBe(2);} finally {write.mockRestore();}
});
it("keeps the newest selected scenario when detail requests finish backwards",async()=>{
  const h=renderHook(()=>useProjectData(91001));await waitFor(()=>expect(h.result.current.loading).toBe(false));
  const a=deferred<unknown>(),b=deferred<unknown>();mocks.optional.mockImplementation((path:string)=>path.endsWith("/scenarios/1")?a.promise:b.promise);
  let first!:Promise<boolean>,second!:Promise<boolean>;
  act(()=>{first=h.result.current.selectScenario(summary(1));second=h.result.current.selectScenario(summary(2));});
  await act(async()=>{b.resolve({scenario_id:2,name:"SYNTHETIC B",status:"completed"});await second;});
  await act(async()=>{a.resolve({scenario_id:1,name:"SYNTHETIC A",status:"completed"});await expect(first).rejects.toThrow("superseded");});
  expect(h.result.current.scenario?.id).toBe(2);expect(localStorage.getItem("project-91001-scenario-id")).toBe("2");
});
it("rejects scenario identity mismatch before applying it",async()=>{
  const h=renderHook(()=>useProjectData(91001));await waitFor(()=>expect(h.result.current.loading).toBe(false));
  mocks.optional.mockResolvedValue({scenario_id:999,name:"SYNTHETIC wrong scope"});
  await act(async()=>{await expect(h.result.current.selectScenario(summary(2))).rejects.toThrow("identity mismatch");});
  expect(h.result.current.scenario).toBeNull();
});
it("does not let a stale refresh replace a newer refresh",async()=>{
  const h=renderHook(()=>useProjectData(91001));await waitFor(()=>expect(h.result.current.loading).toBe(false));
  const old=deferred<unknown>();mocks.get.mockImplementationOnce(()=>old.promise);
  let first!:Promise<void>;act(()=>{first=h.result.current.load();});
  await act(async()=>{await h.result.current.load();});
  await act(async()=>{old.resolve({id:91001,name:"STALE",project_type:"building"});await first;});
  expect(h.result.current.project?.name).not.toBe("STALE");expect(h.result.current.loading).toBe(false);
});
it("does not apply delayed estimates after leaving a project",async()=>{
  const late=deferred<unknown>();mocks.optional.mockImplementation((path:string)=>path==="/api/projects/91001/estimates"?late.promise:Promise.resolve(null));
  const h=renderHook(({id})=>useProjectData(id),{initialProps:{id:91001}});
  await waitFor(()=>expect(mocks.optional).toHaveBeenCalledWith("/api/projects/91001/estimates"));
  h.rerender({id:91002});await waitFor(()=>expect(h.result.current.loading).toBe(false));
  await act(async()=>{late.resolve({total_cost_estimate:123});});expect(h.result.current.estimate).toBeNull();
});
it("does not fetch or discard state when scenario navigation is cancelled",async()=>{
  const h=renderHook(()=>useProjectData(91001));await waitFor(()=>expect(h.result.current.loading).toBe(false));
  const deny=(e:Event)=>e.preventDefault();window.addEventListener("geoai:before-scenario-change",deny);
  const before=mocks.optional.mock.calls.length;
  try {await act(async()=>{await expect(h.result.current.selectScenario(summary(2))).resolves.toBe(false);});expect(mocks.optional).toHaveBeenCalledTimes(before);}
  finally {window.removeEventListener("geoai:before-scenario-change",deny);}
});
it("clears the previous scenario's mesh catalogue when refreshed history becomes empty",async()=>{
 let scenarios:unknown[]=[{id:1,name:'SYNTHETIC saved',status:'completed',design_output_json:{geometry_spec:{objects:[{kind:'box',name:'Synthetic column',layer:'column',size:[.3,.4,3],center:[0,0,1.5]}]}}}];
 mocks.get.mockImplementation((path:string)=>Promise.resolve(path.endsWith('/scenarios')?scenarios:/\/projects\/\d+$/.test(path)?{id:91001,project_type:'building'}:[]));
 const h=renderHook(()=>useProjectData(91001));await waitFor(()=>expect(h.result.current.scenario?.id).toBe(1));expect(useProjectStore.getState().designMeshCatalog.length).toBeGreaterThan(0);
 scenarios=[];await act(async()=>{await h.result.current.load();});expect(h.result.current.scenario).toBeNull();expect(useProjectStore.getState().designMeshCatalog).toEqual([]);
});
it("does not display another scenario's quantities or cost as the selected design's estimate",async()=>{
 mocks.get.mockImplementation((path:string)=>Promise.resolve(path.endsWith('/scenarios')?[{scenario_id:2,name:'SYNTHETIC selected',status:'completed',cost_total:200}]:/\/projects\/\d+$/.test(path)?{id:91001,project_type:'building'}:[]));
 mocks.optional.mockImplementation((path:string)=>Promise.resolve(path.endsWith('/scenarios/2')?{scenario_id:2,name:'SYNTHETIC selected',status:'completed'}:path.endsWith('/estimates')?{id:3,design_scenario_id:1,total_cost_estimate:999,cement_bags:90}:null));
 const h=renderHook(()=>useProjectData(91001));await waitFor(()=>expect(h.result.current.loading).toBe(false));expect(h.result.current.scenario?.id).toBe(2);expect(h.result.current.estimate).toBeNull();expect(h.result.current.summaryStats.totalCost).toBe(200);expect(h.result.current.summaryStats.cementBags).toBeUndefined();
 mocks.optional.mockResolvedValue({scenario_id:1,name:'SYNTHETIC estimate owner',status:'completed'});await act(async()=>{await h.result.current.selectScenario(summary(1));});expect(h.result.current.estimate?.design_scenario_id).toBe(1);expect(h.result.current.summaryStats.totalCost).toBe(999);
});

it("prefers draft scenarios over orphaned failed scenarios when no completed scenario exists", async () => {
  mocks.get.mockImplementation((path: string) =>
    Promise.resolve(
      path.endsWith("/scenarios")
        ? [
            { scenario_id: 107, name: "Failed synthesis", status: "failed" },
            { scenario_id: 105, name: "Manual concept", status: "draft" },
          ]
        : /\/projects\/\d+$/.test(path)
          ? { id: 91001, project_type: "building" }
          : [],
    ),
  );
  mocks.optional.mockImplementation((path: string) =>
    Promise.resolve(
      path.endsWith("/scenarios/105")
        ? { scenario_id: 105, name: "Manual concept", status: "draft" }
        : path.endsWith("/scenarios/107")
          ? { scenario_id: 107, name: "Failed synthesis", status: "failed" }
          : null,
    ),
  );
  const h = renderHook(() => useProjectData(91001));
  await waitFor(() => expect(h.result.current.loading).toBe(false));
  expect(h.result.current.scenario?.id).toBe(105);
});
