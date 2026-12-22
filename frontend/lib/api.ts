import type { CopilotAction, CopilotStreamResult } from "@/lib/types";
import {
  formatApiErrorMessage as formatApiErrorMessageFromLib,
  isUsageLimitError as isUsageLimitErrorFromLib,
  parseApiErrorPayload,
  type ParsedApiError,
} from "@/lib/api-errors";
import { reportClientError } from "@/lib/observability";
import { assertSession, firebaseIdToken, firebaseMode, firebaseSignOut, freshPreviewMode, invalidateSession, sessionRevision, sessionSignal } from "./firebase-auth";

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8001";
const AUTH_KEY = "geoai_access_token";

export function getAuthToken(): string | null {
  if (firebaseMode()) return null;
  if (typeof window === "undefined") return null;
  return localStorage.getItem(AUTH_KEY);
}

export function setAuthToken(token: string) {
  if (firebaseMode()) throw new Error("Legacy tokens are not accepted in Firebase mode.");
  invalidateSession();
  localStorage.setItem(AUTH_KEY, token);
}

export function clearAuthToken() {
  localStorage.removeItem(AUTH_KEY);
  invalidateSession();
}

export function authRequired(): boolean {
  return firebaseMode() || process.env.NEXT_PUBLIC_AUTH_REQUIRE_JWT === "true";
}

function handleUnauthorized() {
  if (typeof window === "undefined" || !authRequired()) return;
  clearAuthToken();
  if (window.location.pathname !== "/" && !window.location.pathname.startsWith("/login")) {
    const destination = new URL(`/login?next=${encodeURIComponent(window.location.pathname)}`, window.location.origin);
    window.location.assign(destination.href);
  }
}

// Only this exact, same-origin preview route may use the session outside the API.
function isLocalInstaller(url: string) {
  return process.env.NODE_ENV !== "production" && typeof window !== "undefined" &&
    url === window.location.origin + "/download/windows/file";
}

/** One bearer boundary for JSON, protected files, uploads and assistant streams. */
export async function authenticatedFetch(url: string, options: RequestInit = {}): Promise<Response> {
  const origin = typeof window === "undefined" ? "http://localhost" : window.location.origin;
  const base = new URL(API_URL, origin);
  const target = new URL(url, origin);
  const prefix = base.pathname.replace(/\/$/, "");
  if (!isLocalInstaller(url) && (target.origin !== base.origin || !["/api/", "/files/"].some(path => target.pathname.startsWith(prefix + path)))) {
    throw new Error("Request destination is outside the configured API.");
  }
  const publicConfiguration = url.endsWith("/api/auth/config");
  const publicFreshRead = freshPreviewMode() && ["GET", "HEAD"].includes((options.method || "GET").toUpperCase())
    && ["/api/projects", "/api/project-folders", "/api/health"].includes(target.pathname.slice(prefix.length));
  if (freshPreviewMode() && !publicConfiguration && !publicFreshRead) throw new Error("Fresh preview is read-only. Authentication and workspace access are disabled.");
  const expected = sessionRevision();
  const signal = sessionSignal();
  const token = publicConfiguration || publicFreshRead ? null : firebaseMode() ? await firebaseIdToken() : getAuthToken();
  assertSession(expected);
  const headers = new Headers(options.headers);
  headers.delete("Authorization");
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(url, { ...options, headers, redirect: "error", cache: "no-store", credentials: "omit",
    signal: options.signal ? AbortSignal.any([options.signal, signal]) : signal });
  assertSession(expected);
  if (response.status === 401 && firebaseMode()) {
    // Never refresh/replay a rejected request or fall back to a legacy token.
    void firebaseSignOut().catch(() => undefined);
  }
  if (response.status === 401) handleUnauthorized();
  const bodyRevision = sessionRevision();
  // Check again after asynchronous body reads, not only response headers.
  return new Proxy(response, { get(target, property) {
    if (["json", "text", "blob", "arrayBuffer"].includes(String(property))) {
      return async () => {
        const result = await (target[property as "json"] as () => Promise<unknown>).call(target);
        assertSession(bodyRevision); return result;
      };
    }
    const value = Reflect.get(target, property, target);
    return typeof value === "function" ? value.bind(target) : value;
  } });
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public detail?: Record<string, unknown>,
    public requestId?: string,
    public code?: string,
  ) {
    super(message);
  }

  toParsed(): ParsedApiError {
    return {
      status: this.status,
      message: this.message,
      detail: this.detail,
      requestId: this.requestId,
      code: this.code,
    };
  }
}

export function formatApiErrorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  return formatApiErrorMessageFromLib(error as ParsedApiError);
}

export function isUsageLimitError(error: unknown): boolean {
  if (error instanceof ApiError) {
    return isUsageLimitErrorFromLib({
      status: error.status,
      code: error.code,
      detail: error.detail,
    });
  }
  return false;
}

async function parseErrorResponse(res: Response): Promise<ApiError> {
  const headerRequestId = res.headers.get("X-Request-ID");
  let body: unknown = null;
  try {
    body = await res.json();
  } catch {
    body = null;
  }
  const parsed = parseApiErrorPayload(res.status, body, headerRequestId);
  if(API_URL==="/local-api" && res.status>=500 && body===null){
    parsed.message="The local API connection was interrupted. Check that the offline backend is running, then Retry. Your draft and saved conversation are retained.";
  }
  const apiError = new ApiError(parsed.status, parsed.message, parsed.detail, parsed.requestId, parsed.code);
  reportClientError(apiError, { path: res.url, status: res.status, requestId: parsed.requestId });
  return apiError;
}

export async function streamChat(
  projectId: number,
  message: string,
  onChunk: (chunk: string) => void,
): Promise<CopilotStreamResult> {
  const token = getAuthToken();
  const expectedSession = sessionRevision();
  const res = await authenticatedFetch(`${API_URL}/api/projects/${projectId}/ai/chat/stream`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify({ message }),
  });
  if (!res.ok || !res.body) {
    throw await parseErrorResponse(res);
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let result: CopilotStreamResult = { actions: [], warnings: [] };
  while (true) {
    const { done, value } = await reader.read();
    assertSession(expectedSession);
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const lines = buffer.split("\n");
    buffer = lines.pop() ?? "";
    for (const line of lines) {
      if (!line.startsWith("data: ")) continue;
      const data = JSON.parse(line.slice(6)) as {
        chunk?: string;
        done?: boolean;
        message?: string;
        actions?: CopilotAction[];
        warnings?: string[];
        provider?: string;
        action?: CopilotAction | null;
        disclaimer?: string;
      };
      if (data.chunk) onChunk(data.chunk);
      if (data.done) {
        result = {
          message: data.message,
          actions: data.actions ?? [],
          warnings: data.warnings ?? [],
          provider: data.provider,
          action: data.action ?? null,
          disclaimer: data.disclaimer,
        };
      }
    }
  }
  return result;
}

/** Surface transport failures once; the caller owns explicit recovery. */
async function fetchRead(url: string, options: RequestInit): Promise<Response> {
  try { return await authenticatedFetch(url, options); }
  catch(error) {
    if(!(error instanceof TypeError) || options.signal?.aborted)throw error;
    reportClientError(error,{path:url,phase:"transport",method:options.method ?? "GET"});
    throw new Error("Cannot reach the local API. Check that the backend is running, then Retry. Your draft has been kept; no request was automatically repeated.");
  }
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getAuthToken();
  const res = await fetchRead(`${API_URL}${path}`, {
    ...options,
    headers: {
      ...(options.body ? {"Content-Type": "application/json"} : {}),
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...options.headers,
    },
  });
  if (!res.ok) {
    throw await parseErrorResponse(res);
  }
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  if (!text) return undefined as T;
  const data = JSON.parse(text) as T | null;
  return data as T;
}

/** GET optional resource — returns null when missing (404 or JSON null). */
async function getOptional<T>(path: string): Promise<T | null> {
  const token = getAuthToken();
  const res = await fetchRead(`${API_URL}${path}`, {
    headers: {
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
  });
  if (res.status === 404) return null;
  if (!res.ok) {
    throw await parseErrorResponse(res);
  }
  const text = await res.text();
  if (!text || text === "null") return null;
  return JSON.parse(text) as T;
}

export const api = {
  get: <T>(path: string, signal?: AbortSignal) => request<T>(path, {signal}),
  getOptional: <T>(path: string) => getOptional<T>(path),
  post: <T>(path: string, body?: unknown, headers?: Record<string, string>) =>
    request<T>(path, { method: "POST", body: body ? JSON.stringify(body) : undefined, ...(headers ? { headers } : {}) }),
  put: <T>(path: string, body: unknown) =>
    request<T>(path, { method: "PUT", body: JSON.stringify(body) }),
  patch: <T>(path: string, body: unknown) =>
    request<T>(path, { method: "PATCH", body: JSON.stringify(body) }),
  delete: <T>(path: string) => request<T>(path, { method: "DELETE" }),
};

export async function uploadSurveyFile<T>(
  projectId: number,
  file: File,
  fields: Record<string, string>,
): Promise<T> {
  const form = new FormData();
  form.append("file", file);
  for (const [k, v] of Object.entries(fields)) form.append(k, v);
  return uploadForm<T>(`/api/projects/${projectId}/survey/import`, form);
}

export const apiUrl = (path: string) => `${API_URL}${path}`;

/** Binary reads use the same bearer/session/error contract as JSON reads. */
export function isApiFileUrl(path: string): boolean {
  const base = new URL(API_URL, window.location.origin);
  const target = new URL(path.startsWith("/api/") || path.startsWith("/files/") ? apiUrl(path) : path, window.location.origin);
  const prefix = base.pathname.replace(/\/$/, "");
  return target.origin === base.origin && (target.pathname.startsWith(`${prefix}/api/`) || target.pathname.startsWith(`${prefix}/files/`));
}

export async function postBinary(path: string, body: unknown): Promise<Blob> {
  const response = await fetchRead(apiUrl(path), {
    method: "POST",
    redirect: "error",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) throw await parseErrorResponse(response);
  return response.blob();
}

export async function fetchBinary(path: string, signal?: AbortSignal): Promise<Response> {
  const target = new URL(path.startsWith("/api/") || path.startsWith("/files/") ? apiUrl(path) : path, window.location.origin);
  if (!isApiFileUrl(path) && !isLocalInstaller(target.href)) {
    throw new Error("Download destination is outside the configured API.");
  }
  const token = getAuthToken();
  const response = await fetchRead(target.href, {
    signal,
    redirect: "error",
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!response.ok) {
    throw await parseErrorResponse(response);
  }
  return response;
}

export async function uploadDrawingReference<T>(projectId:number,file:File,fields:Record<string,string>):Promise<T>{
  const form=new FormData();form.append('file',file);
  for(const [key,value] of Object.entries(fields))form.append(key,value);
  return uploadForm<T>(`/api/projects/${projectId}/engineering/study/drawings/import`, form);
}

export interface SurveyDemData {
  filename: string;
  source_format: string;
  uploaded_at: string;
  bounds: { south: number; west: number; north: number; east: number };
  rows: number;
  cols: number;
  min_elevation_m: number;
  max_elevation_m: number;
  grid: Array<Array<number | null>>;
}

export async function uploadSurveyDem(projectId: number, file: File): Promise<SurveyDemData> {
  const form = new FormData();
  form.append("file", file);
  return uploadForm<SurveyDemData>(`/api/projects/${projectId}/survey-dem`, form);
}

export async function getSurveyDem(projectId: number): Promise<{ available: boolean; dem: SurveyDemData | null }> {
  return api.get<{ available: boolean; dem: SurveyDemData | null }>(`/api/projects/${projectId}/survey-dem`);
}

export async function deleteSurveyDem(projectId: number): Promise<{ deleted: boolean }> {
  return api.delete<{ deleted: boolean }>(`/api/projects/${projectId}/survey-dem`);
}

export interface IfcElementMeta {
  id: number;
  nodeName: string;
  ifcType: string;
  name: string;
  globalId: string;
  properties: Record<string, string | number | boolean>;
}

export interface IfcImportResult {
  filename: string;
  element_count: number;
  elements: IfcElementMeta[];
  glb_data_url: string;
}

export async function importProjectIfc(projectId: number, file: File): Promise<IfcImportResult> {
  const form = new FormData();
  form.append("file", file);
  return uploadForm<IfcImportResult>(`/api/projects/${projectId}/import-ifc`, form);
}

export interface SpatialHazardProperties {
  hazard_type: "waterway_catchment" | "steep_slope" | "corridor_clash" | "building_setback";
  severity: "critical" | "warning" | "info";
  title: string;
  station_or_area: string;
  rule_or_threshold: string;
  mitigation: string;
}

export interface SpatialHazardsCollection {
  type: "FeatureCollection";
  features: Array<{
    type: "Feature";
    geometry: Record<string, unknown>;
    properties: SpatialHazardProperties;
  }>;
  summary: Record<string, number>;
}

export async function fetchSpatialHazards(
  projectId: number,
  waterwayBufferM = 30,
): Promise<SpatialHazardsCollection> {
  return api.get<SpatialHazardsCollection>(
    `/api/projects/${projectId}/spatial-hazards?waterway_buffer_m=${waterwayBufferM}`,
  );
}

/** Shared multipart transport keeps authentication and error recovery consistent. */
async function uploadForm<T>(path: string, form: FormData): Promise<T> {
  const token = getAuthToken();
  const res = await fetchRead(`${API_URL}${path}`, {
    method: "POST",
    headers: token ? { Authorization: `Bearer ${token}` } : {},
    body: form,
  });
  if (!res.ok) {
    throw await parseErrorResponse(res);
  }
  return res.json();
}

export type { ParsedApiError };
