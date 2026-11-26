export type ReportIdentity = { projectId:number;scenarioId:number;revisionId:number };
export function reportPath(projectId:number, mode:"latest_saved"|"exact_revision", identity?:ReportIdentity){
  if(!Number.isSafeInteger(projectId)||projectId<=0||projectId>2147483647)throw Error("Invalid project identity.");
  if(mode==="latest_saved")return `/api/projects/${projectId}/exports/pdf?mode=latest_saved`;
  if(!identity||identity.projectId!==projectId||![identity.scenarioId,identity.revisionId].every(v=>Number.isSafeInteger(v)&&v>0&&v<=2147483647))throw Error("Select an exact saved scenario and revision.");
  return `/api/projects/${projectId}/exports/pdf?mode=exact_revision&scenario_id=${identity.scenarioId}&revision_id=${identity.revisionId}`;
}
/** Bind the delivered response as well as the request; never save a fallback PDF. */
export function verifyReportResponse(response:Response, expected:ReportIdentity){
  if(response.headers.get("X-Struvo-Report-Mode")!=="exact_revision"||response.headers.get("X-Struvo-Project-Id")!==String(expected.projectId)||response.headers.get("X-Struvo-Scenario-Id")!==String(expected.scenarioId)||response.headers.get("X-Struvo-Revision-Id")!==String(expected.revisionId)||!/^[a-f0-9]{64}$/.test(response.headers.get("X-Struvo-Document-SHA256")??"")||!response.headers.get("Content-Type")?.toLowerCase().startsWith("application/pdf"))throw Error("Report response did not confirm the requested saved revision. Nothing downloaded.");
}
