import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
const fixture=vi.hoisted(()=>({projectId:999998,scenarioId:1,load:vi.fn(),select:vi.fn()}));
vi.mock("next/navigation", () => ({ useParams: () => ({ id: String(fixture.projectId) }) }));
vi.mock("next/link", () => ({ default: ({ children }: { children: React.ReactNode }) => <span>{children}</span> }));
vi.mock("@/components/project-results/ProjectResultShell", () => ({ default: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));
vi.mock("@/components/project/ProjectValidationPanel", () => ({ default: () => null }));
vi.mock("@/hooks/useWorkspaceDevice", () => ({ useWorkspaceDevice: () => "desktop" }));
vi.mock("@/hooks/useProjectData", () => ({ useProjectData: () => ({ project: { id: fixture.projectId }, design: { summary: "Fixture", risks: [] }, scenario: { id: fixture.scenarioId, assumptions_json: ["Original"] }, scenarioSummaries:[{scenario_id:1,name:"SYNTHETIC A"},{scenario_id:2,name:"SYNTHETIC B"}],selectScenario:fixture.select,summaryStats: {}, load: fixture.load }) }));
vi.mock("@/components/project-results/ProtectedPdfPreview",()=>({default:({path}:{path:string})=><div data-testid="pdf-path">{path}</div>}));
vi.mock("@/components/project-results/RevisionReportExport",()=>({default:({projectId,scenarioId}:{projectId:number;scenarioId:number})=><section aria-label="Revision-bound PDF export">Project {projectId} scenario {scenarioId}</section>}));
vi.mock("@/lib/api", () => ({ api: { getOptional: vi.fn().mockResolvedValue(null), put: vi.fn() }, apiUrl: (path: string) => path, authRequired: () => true, getAuthToken: () => null }));
vi.mock("@/lib/toast", () => ({ toast: vi.fn() }));
import { api } from "@/lib/api";
import { toast } from "@/lib/toast";
import Report from "./page";
afterEach(() => { cleanup(); vi.clearAllMocks(); fixture.projectId=999998;fixture.scenarioId=1; });

it("guards concurrent assumption saves and retains the failed draft for retry", async () => {
  let reject!: (reason: Error) => void;
  vi.mocked(api.put).mockImplementationOnce(() => new Promise((_, no) => { reject = no; }));
  render(<Report />);
  await waitFor(()=>expect(screen.getByRole("button",{name:"Edit"})).toBeEnabled());
  await Promise.resolve();
  fireEvent.click(screen.getByRole("button", { name: "Edit" }));
  fireEvent.change(screen.getByLabelText("Assumption 1"), { target: { value: "Retained draft" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  fireEvent.click(screen.getByRole("button", { name: "Saving…" }));
  expect(api.put).toHaveBeenCalledTimes(1);
  reject(new Error("Offline"));
  await waitFor(() => expect(screen.getByRole("button", { name: "Save" })).toBeEnabled());
  expect(screen.getByLabelText("Assumption 1")).toHaveValue("Retained draft");
  expect(toast).toHaveBeenCalledWith("Offline", { variant: "error" });
  vi.mocked(api.put).mockResolvedValueOnce({});
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(screen.getByRole("button", { name: "Edit" })).toBeEnabled());
  expect(api.put).toHaveBeenCalledTimes(2);
});
it("labels project-latest exports without claiming selected-revision binding or certification",async()=>{
  render(<Report/>);await screen.findByRole("region",{name:"Export scope"});
  expect(screen.getByText(/PDF control below explicitly selects/)).toBeInTheDocument();
  expect(screen.getByText(/does not certify calculations/)).toBeInTheDocument();
});
it("ignores old assumption saves after switching project context",async()=>{
  let finish!:(v:unknown)=>void;vi.mocked(api.put).mockReturnValueOnce(new Promise(r=>{finish=r;}));
  const view=render(<Report/>);await Promise.resolve();fireEvent.click(screen.getByRole("button",{name:"Edit"}));
  fireEvent.change(screen.getByLabelText("Assumption 1"),{target:{value:"SYNTHETIC pending notes"}});fireEvent.click(screen.getByRole("button",{name:"Save"}));
  fixture.projectId=999997;fixture.scenarioId=2;view.rerender(<Report/>);await waitFor(()=>expect(screen.getByRole("button",{name:"Edit"})).toBeEnabled());
  finish({});await waitFor(()=>expect(fixture.load).not.toHaveBeenCalled());expect(toast).not.toHaveBeenCalledWith("Assumptions saved",{variant:"success"});
});
it("passes the correct project and scenario to the revision report selector",async()=>{
  const view=render(<Report/>);expect(screen.getByRole("region",{name:"Revision-bound PDF export"})).toHaveTextContent("Project 999998 scenario 1");
  fixture.projectId=999997;fixture.scenarioId=2;view.rerender(<Report/>);expect(screen.getByRole("region",{name:"Revision-bound PDF export"})).toHaveTextContent("Project 999997 scenario 2");
});
it("distinguishes confirmed assumption saves from a subsequent refresh failure",async()=>{
  vi.mocked(api.put).mockResolvedValueOnce({});fixture.load.mockRejectedValueOnce(Error("Refresh unavailable"));
  render(<Report/>);await Promise.resolve();fireEvent.click(screen.getByRole("button",{name:"Edit"}));fireEvent.click(screen.getByRole("button",{name:"Save"}));
  await waitFor(()=>expect(toast).toHaveBeenCalledWith("Assumptions saved; report refresh failed. Reload to review the saved notes.",{variant:"error"}));
});
it("uses existing scenario selection before choosing a revision source",async()=>{
 fixture.select.mockResolvedValue(undefined);render(<Report/>);fireEvent.change(screen.getByLabelText("Report source scenario"),{target:{value:"2"}});
 expect(fixture.select).toHaveBeenCalledWith({scenario_id:2,name:"SYNTHETIC B"});
});

