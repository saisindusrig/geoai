// @vitest-environment node
import { open } from "node:fs/promises";
import { Readable } from "node:stream";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { GET } from "./route";

vi.mock("node:fs/promises", () => ({ open: vi.fn() }));

function request(host = "127.0.0.1:3500", site = "same-origin", authorization = "Bearer test-session") {
  return new Request(`http://${host}/download/windows/file`, {
    headers: { host, "sec-fetch-site": site, authorization },
  });
}

const verify = vi.fn();
beforeEach(() => {
  vi.stubEnv("NODE_ENV", "development");
  vi.stubEnv("NEXT_PUBLIC_API_URL", "http://127.0.0.1:18001");
  vi.stubGlobal("fetch", verify);
  verify.mockResolvedValue(Response.json({ id: 12, auth_mode: "firebase" }));
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  vi.resetAllMocks();
});

describe("Windows installer preview", () => {
  it("never opens local files in production or for other hosts or sites", async () => {
    vi.stubEnv("NODE_ENV", "production");
    expect((await GET(request())).status).toBe(404);
    vi.stubEnv("NODE_ENV", "development");
    expect((await GET(request("localhost.example.com"))).status).toBe(404);
    expect((await GET(request("127.0.0.1", "cross-site"))).status).toBe(404);
    expect(verify).not.toHaveBeenCalled();
    expect(open).not.toHaveBeenCalled();
  });

  it("rejects anonymous access even when local development allows guest workspaces", async () => {
    for (const header of ["", "Basic example", "Bearer", "Bearer invalid, other"]) {
      expect((await GET(request(undefined, undefined, header))).status).toBe(401);
    }
    expect(verify).not.toHaveBeenCalled();
    expect(open).not.toHaveBeenCalled();
  });

  it("never opens the file if verification fails, expires or lacks an identity", async () => {
    verify.mockResolvedValueOnce(new Response(null, { status: 401 }))
      .mockResolvedValueOnce(Response.json({}))
      .mockRejectedValueOnce(new Error("Offline"));
    for (const status of [401, 401, 503]) {
      const response = await GET(request());
      expect(response.status).toBe(status);
      expect(response.headers.has("content-disposition")).toBe(false);
    }
    expect(open).not.toHaveBeenCalled();
  });

  it("does not forward sessions to a remote API", async () => {
    vi.stubEnv("NEXT_PUBLIC_API_URL", "https://outside.invalid");
    expect((await GET(request())).status).toBe(503);
    expect(verify).not.toHaveBeenCalled();
    expect(open).not.toHaveBeenCalled();
  });

  it("checks the bearer with the local API before streaming the installer", async () => {
    vi.mocked(open).mockResolvedValueOnce({
      stat: async () => ({ size: 4 }),
      createReadStream: () => Readable.from([Buffer.from("test")]),
    } as unknown as Awaited<ReturnType<typeof open>>);
    const response = await GET(request());
    expect(verify).toHaveBeenCalledWith(new URL("http://127.0.0.1:18001/api/auth/me"), expect.objectContaining({
      headers: { Authorization: "Bearer test-session" }, redirect: "error", cache: "no-store",
    }));
    expect(verify).toHaveBeenCalledBefore(vi.mocked(open));
    expect(response.headers.get("content-disposition")).toContain("StruvoCivil-Setup-0.1.1-x64.exe");
    expect(await response.text()).toBe("test");
  });

  it("explains a missing installer without exposing the local path or offering a broken file", async () => {
    vi.stubEnv("NODE_ENV", "development");
    vi.mocked(open).mockRejectedValueOnce(new Error("missing file"));
    const response = await GET(request());
    expect(response.status).toBe(404);
    expect(response.headers.has("content-disposition")).toBe(false);
    expect(await response.text()).toMatch(/Windows installer is unavailable/);
  });
});
