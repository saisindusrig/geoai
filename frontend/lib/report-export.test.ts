import {expect,it} from "vitest";
import {reportPath,verifyReportResponse} from "./report-export";
const identity={projectId:91001,scenarioId:92001,revisionId:93001};
const headers=()=>({"Content-Type":"application/pdf","X-Struvo-Report-Mode":"exact_revision","X-Struvo-Project-Id":"91001","X-Struvo-Scenario-Id":"92001","X-Struvo-Revision-Id":"93001","X-Struvo-Document-SHA256":"a".repeat(64)});
it("constructs exact and latest contracts separately",()=>{
 expect(reportPath(91001,"exact_revision",identity)).toContain("scenario_id=92001&revision_id=93001");expect(reportPath(91001,"latest_saved")).not.toContain("revision_id");
});
it.each([0,-1,NaN,1.5,2147483648])("rejects invalid requested identities %s",bad=>{expect(()=>reportPath(bad,"latest_saved")).toThrow();expect(()=>reportPath(91001,"exact_revision",{...identity,revisionId:bad})).toThrow();});
it("requires a same-project exact identity",()=>{expect(()=>reportPath(91001,"exact_revision")).toThrow();expect(()=>reportPath(91001,"exact_revision",{...identity,projectId:91002})).toThrow();});
it("accepts only an exact delivered identity, digest and PDF MIME",()=>{expect(()=>verifyReportResponse(new Response("SYNTHETIC",{headers:headers()}),identity)).not.toThrow();});
it.each(["X-Struvo-Report-Mode","X-Struvo-Project-Id","X-Struvo-Scenario-Id","X-Struvo-Revision-Id","X-Struvo-Document-SHA256","Content-Type"])("rejects mismatched response %s",key=>{
 const h:Record<string,string>=headers();h[key]="wrong";expect(()=>verifyReportResponse(new Response("SYNTHETIC",{headers:h}),identity)).toThrow("did not confirm");
});
