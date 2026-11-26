// UNEXECUTED preparation. Declarative flags are not independent authorization.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

export const ORIGIN = "http://127.0.0.1:3001";
export function loadAdmission() {
  // No search, environment-secret loading, browser discovery or default approval.
  const file = fileURLToPath(new URL("./execution-approval.json", import.meta.url));
  const stat = fs.lstatSync(file);
  if (!stat.isFile() || stat.isSymbolicLink() || stat.size > 16384) throw Error("Unqualified admission file");
  const value: unknown = JSON.parse(fs.readFileSync(file, "utf8"));
  if (!value || typeof value !== "object") throw Error("Missing admission");
  const a = value as Record<string, unknown>;
  for (const flag of ["executionAuthorized", "independentIsolationAccepted", "browserArtifactsAccepted",
    "productionBuildAccepted", "syntheticGatewayAccepted", "instrumentationAccepted"])
    if (a[flag] !== true) throw Error("Mandatory independent admission missing");
  for (const field of ["operatorReference", "reviewerReference", "isolationEvidenceReference", "browserManifestReference", "buildManifestReference"])
    if (typeof a[field] !== "string" || !/^[A-Za-z0-9_-]{8,100}$/.test(a[field])
      || /^(NOT_|UNAPPROVED|UNKNOWN|PENDING)/i.test(a[field])) throw Error("Missing review reference");
  if (typeof a.runId !== "string" || !/^[a-f0-9]{32}$/.test(a.runId)) throw Error("Invalid run identity");
  if (typeof a.expiresUtc !== "string" || !(Date.parse(a.expiresUtc) > Date.now()) || Date.parse(a.expiresUtc) - Date.now() > 3600000)
    throw Error("Approval absent or outside one-hour execution window");
  const root = `C:\\StruvoBrowserAcceptance\\${a.runId}`;
  if (a.chromiumExecutable !== `${root}\\tools\\chromium\\chrome.exe`) throw Error("Unapproved browser path");
  if (!Array.isArray(a.staticTargets) || a.staticTargets.length < 2 || a.staticTargets.length > 5000 || !a.staticTargets.includes("/"))
    throw Error("Exact build-derived static targets missing");
  for (const target of a.staticTargets) {
    if (typeof target !== "string" || !/^\/[A-Za-z0-9_./?=&%-]*$/.test(target) || target.startsWith("//")
      || target.includes("..") || target.includes("%") || target.includes("#")) throw Error("Unsafe static target");
    const u = new URL(target, ORIGIN);
    if (u.origin !== ORIGIN || /^\/(?:api|local-api|files|projects|login|dashboard)(?:\/|$)/.test(u.pathname))
      throw Error("Application operation is not a static target");
  }
  return { runId: a.runId, expiresUtc: a.expiresUtc, root,
    chromiumExecutable: a.chromiumExecutable, staticTargets: a.staticTargets as string[] };
}
export function assertGuestOutput(root: string) {
  // Per-component junction/ACL/volume qualification is an independent operator gate.
  // This lexical/no-final-link check does not provide OS containment.
  if (!/^C:\\StruvoBrowserAcceptance\\[a-f0-9]{32}$/.test(root)) throw Error("Invalid guest root");
  const output = path.win32.join(root, "evidence");
  if (fs.existsSync(output)) throw Error("Evidence replay/overwrite refused");
  return output;
}
