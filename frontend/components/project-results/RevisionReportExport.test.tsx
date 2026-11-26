import {act,cleanup,fireEvent,render,screen,waitFor} from "@testing-library/react";
import {afterEach,beforeEach,expect,it,vi} from "vitest";
import RevisionReportExport from "./RevisionReportExport";
const mocks=vi.hoisted(()=>({get:vi.fn(),download:vi.fn()}));
vi.mock("@/lib/api",()=>({api:{get:mocks.get}}));
vi.mock("@/lib/download",()=>({downloadFile:mocks.download}));
vi.mock("./ProtectedPdfPreview",()=>({default:({path,identity}:{path:string;identity?:{revisionId:number}})=><div data-testid="pdf-preview">{path} identity {identity?.revisionId}</div>}));
const rows=(p=91001,s=92001)=>({revisions:[{id:93001,project_id:p,scenario_id:s,revision_number:1},{id:93002,project_id:p,scenario_id:s,revision_number:2}]});
beforeEach(()=>{vi.clearAllMocks();mocks.get.mockResolvedValue(rows());mocks.download.mockResolvedValue(undefined);});afterEach(cleanup);
const open=async()=>{const view=render(<RevisionReportExport projectId={91001} scenarioId={92001}/>);await screen.findByRole("option",{name:"v1 · ID 93001"});return view;};
const choose=()=>fireEvent.change(screen.getByLabelText("PDF saved revision"),{target:{value:"93001"}});
it("requires explicit exact revision choice and does not silently choose latest",async()=>{
 await open();expect(screen.getByRole("button",{name:"Download selected PDF"})).toBeDisabled();expect(mocks.download).not.toHaveBeenCalled();
 choose();fireEvent.click(screen.getByRole("button",{name:"Download selected PDF"}));
 await waitFor(()=>expect(mocks.download).toHaveBeenCalledWith("/api/projects/91001/exports/pdf?mode=exact_revision&scenario_id=92001&revision_id=93001",expect.any(String),expect.any(AbortSignal),{projectId:91001,scenarioId:92001,revisionId:93001}));
});
it("latest mode sends no misleading selected-scenario or revision parameters",async()=>{
 await open();fireEvent.change(screen.getByLabelText("PDF report scope"),{target:{value:"latest_saved"}});await waitFor(()=>expect(screen.getByRole("button",{name:"Download selected PDF"})).toBeEnabled());
 fireEvent.click(screen.getByRole("button",{name:"Download selected PDF"}));await waitFor(()=>expect(mocks.download).toHaveBeenCalledWith("/api/projects/91001/exports/pdf?mode=latest_saved",expect.any(String),expect.any(AbortSignal),undefined));
});
it("does not label a latest-state PDF with an earlier exact-revision selection",async()=>{
 await open();choose();fireEvent.change(screen.getByLabelText("PDF report scope"),{target:{value:"latest_saved"}});
 await waitFor(()=>expect(screen.getByRole("button",{name:"Download selected PDF"})).toBeEnabled());fireEvent.click(screen.getByRole("button",{name:"Download selected PDF"}));
 await waitFor(()=>expect(mocks.download).toHaveBeenCalledWith("/api/projects/91001/exports/pdf?mode=latest_saved","project-91001-latest_saved.pdf",expect.any(AbortSignal),undefined));
});
it("cancels a pending download and never displays late success",async()=>{
 let finish!:()=>void;mocks.download.mockReturnValue(new Promise<void>(r=>{finish=r;}));await open();choose();await Promise.resolve();fireEvent.click(screen.getByRole("button",{name:"Download selected PDF"}));
 fireEvent.click(await screen.findByRole("button",{name:"Cancel PDF export / preview"}));expect(mocks.download.mock.calls[0][2].aborted).toBe(true);
 await act(async()=>finish());expect(screen.getByRole("status")).toHaveTextContent("Export cancelled");
});
it("uses the identical exact source for preview",async()=>{
 await open();choose();await Promise.resolve();fireEvent.click(screen.getByRole("button",{name:"Preview selected PDF"}));expect(screen.getByTestId("pdf-preview")).toHaveTextContent("revision_id=93001");expect(screen.getByTestId("pdf-preview")).toHaveTextContent("identity 93001");
});
it("clears revision selection and aborts delivery on project changes",async()=>{
 mocks.download.mockImplementation((_path,_name,signal:AbortSignal)=>new Promise((_r,no)=>signal.addEventListener("abort",()=>no(new DOMException("Abort","AbortError")))));
 const view=await open();choose();await Promise.resolve();fireEvent.click(screen.getByRole("button",{name:"Download selected PDF"}));
 mocks.get.mockResolvedValue(rows(91002,92002));view.rerender(<RevisionReportExport projectId={91002} scenarioId={92002}/>);
 await waitFor(()=>expect(screen.getByRole("button",{name:"Download selected PDF"})).toBeDisabled());expect(mocks.download.mock.calls[0][2].aborted).toBe(true);
});
it("does not accept stale revision-list responses from another project",async()=>{
 let finish!:(v:unknown)=>void;mocks.get.mockReturnValueOnce(new Promise(r=>{finish=r;}));const view=render(<RevisionReportExport projectId={91001} scenarioId={92001}/>);
 mocks.get.mockResolvedValue(rows(91002,92002));view.rerender(<RevisionReportExport projectId={91002} scenarioId={92002}/>);await screen.findByRole("option",{name:"v1 · ID 93001"});
 await act(async()=>finish({revisions:[{id:99999,project_id:91001,scenario_id:92001}]}));expect(screen.queryByText(/99999/)).toBeNull();
});
it("reports inaccessible or mismatched revision history without fallback",async()=>{
 mocks.get.mockResolvedValue(rows(91002));render(<RevisionReportExport projectId={91001} scenarioId={92001}/>);expect(await screen.findByRole("alert")).toHaveTextContent("No latest-revision substitute");expect(mocks.download).not.toHaveBeenCalled();
});
it("keeps export failure visible and permits only an explicit retry",async()=>{
 mocks.download.mockRejectedValue(Error("Source unavailable"));await open();choose();await Promise.resolve();fireEvent.click(screen.getByRole("button",{name:"Download selected PDF"}));await screen.findByText("Source unavailable");expect(mocks.download).toHaveBeenCalledOnce();
});
