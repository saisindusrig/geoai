import { afterEach, expect, it, vi } from "vitest";
import { AssistantRequestError, parseAutonomousEvents, sendAssistant } from "./site-assistant";
vi.mock("./api", () => ({ authenticatedFetch: (url: string, options: RequestInit) => fetch(url, { ...options, headers: { ...options.headers, Authorization: "Bearer test-token" } }) }));
afterEach(() => vi.unstubAllGlobals());

it("parses genuine SSE chunks without simulating a completed response", async () => {
  const emit = vi.fn();
  const fetchMock = vi.fn().mockResolvedValue(new Response('data: {"type":"delta","text":"hello"}\n\ndata: {"type":"task","task":{"status":"SUCCEEDED"}}\n\n'));
  vi.stubGlobal("fetch", fetchMock);
  await sendAssistant({ message: "hi" }, emit, new AbortController().signal);
  expect(emit.mock.calls[0][0]).toEqual({ type: "delta", text: "hello" }); expect(emit).toHaveBeenCalledTimes(2);
  expect(fetchMock.mock.calls[0][1].headers.Authorization).toBe("Bearer test-token"); expect(fetchMock.mock.calls[0][1].redirect).toBe("error");
});

it("does not fabricate success or automatically retry a truncated stream", async () => {
  const fetchMock = vi.fn().mockResolvedValue(new Response('data: {"type":"delta","text":"partial"}\n\n'));
  vi.stubGlobal("fetch", fetchMock);
  await expect(sendAssistant({}, vi.fn(), new AbortController().signal)).rejects.toThrow("interrupted"); expect(fetchMock).toHaveBeenCalledOnce();
});

it("surfaces provider quota errors without a fallback", async () => {
  const fetchMock = vi.fn().mockResolvedValue(new Response('{"detail":"Budget reached"}', { status: 429 })); vi.stubGlobal("fetch", fetchMock);
  await expect(sendAssistant({}, vi.fn(), new AbortController().signal)).rejects.toThrow("Budget reached"); expect(fetchMock).toHaveBeenCalledOnce();
});

it("reads the real application's structured error envelope", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response('{"detail":{"message":"Explicit spending approval required","code":"unavailable"}}', { status: 503 })));
  await expect(sendAssistant({}, vi.fn(), new AbortController().signal)).rejects.toThrow("Explicit spending approval required");
});

it("handles UTF-8 and CRLF frames split across network chunks", async () => {
  const bytes = new TextEncoder().encode('data: {"type":"delta","text":"地理"}\r\n\r\ndata: {"type":"task","task":{"status":"SUCCEEDED"}}\r\n\r\n');
  const stream = new ReadableStream({ start(controller) { for (let i = 0; i < bytes.length; i++) controller.enqueue(bytes.slice(i, i + 1)); controller.close(); } });
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(stream)));
  const emit = vi.fn(); await sendAssistant({}, emit, new AbortController().signal);
  expect(emit.mock.calls[0][0]).toMatchObject({ text: "地理" }); expect(emit).toHaveBeenCalledTimes(2);
});

it("preserves the backend quota code and availability state", async () => {
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response('{"detail":{"code":"TOKEN_LIMIT","availability":"RATE_LIMITED","message":"Allowance reached"}}', { status: 429 })));
  const error = await sendAssistant({}, vi.fn(), new AbortController().signal).catch(e => e);
  expect(error).toBeInstanceOf(AssistantRequestError); expect(error.code).toBe("TOKEN_LIMIT"); expect(error.availability).toBe("RATE_LIMITED");
});

it("parses autonomous backend SSE payloads including array failure counts, resolved status, and project_setup phase", () => {
  const trace = parseAutonomousEvents([
    { type: "agent_phase", phase: "plan", message: "Planning 2-span RC bridge" },
    { type: "agent_phase", phase: "project_setup", message: "Creating georeferenced project" },
    { type: "project_created", project_id: 42, name: "Kaveri Bridge", crs: "EPSG:32643", code_profile: "IRC_112_2020", cde_state: "WIP" },
    { type: "agent_phase", phase: "execute", message: "Synthesizing geometry" },
    { type: "agent_phase", phase: "validate", message: "Running QA gates" },
    { type: "validation_finding", gate: "Gate 3", severity: "major", code: "MIN_COVER", message: "Cover below 50mm", repairable: true },
    { type: "agent_phase", phase: "self_fix", message: "Applying parameter patch" },
    {
      type: "self_fix_attempt",
      attempt: 1,
      max_attempts: 4,
      root_cause: "Cover below 50mm",
      target_action: "verify_and_repair_3d_model",
      before_failures: ["MIN_COVER", "REBAR_SPACING"],
      after_failures: [],
      resolved: true,
      changes: [{ action: "Increase cover to 55mm" }],
    },
    { type: "agent_phase", phase: "complete", message: "All gates passed" },
  ]);

  expect(trace.hasAutonomousData).toBe(true);
  expect(trace.phases.every((p) => p.status === "done")).toBe(true);
  expect(trace.phases[0].detail).toBe("Planning 2-span RC bridge");
  expect(trace.createdProject).toMatchObject({
    project_id: 42,
    name: "Kaveri Bridge",
    crs: "EPSG:32643",
    code_profile: "IRC_112_2020",
    cde_state: "WIP",
    href: "/projects/42/workspace",
  });
  expect(trace.findings).toHaveLength(1);
  expect(trace.selfFixAttempts[0]).toMatchObject({
    attempt: 1,
    max_attempts: 4,
    before_failures: 2,
    after_failures: 0,
    applied_fix: "Increase cover to 55mm",
    status: "resolved",
  });
});
