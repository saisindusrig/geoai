import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import WindowsDownloadPage from "./page";

const { router, signedIn, token } = vi.hoisted(() => ({
  router: { replace: vi.fn() },
  signedIn: vi.fn(),
  token: vi.fn(),
}));
vi.mock("next/navigation", () => ({ useRouter: () => router }));
vi.mock("@/lib/firebase-auth", async importOriginal => ({
  ...await importOriginal<typeof import("@/lib/firebase-auth")>(),
  firebaseMode: () => true,
  firebaseSignedIn: signedIn,
  firebaseIdToken: token,
}));
vi.mock("@/lib/toast", () => ({
  toast: vi.fn(),
  useToastStore: { getState: () => ({ dismiss: vi.fn() }) },
}));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  vi.clearAllMocks();
});

it("redirects visitors without a session before requesting any installer bytes", () => {
  signedIn.mockReturnValue(false);
  const fetch = vi.fn();
  vi.stubGlobal("fetch", fetch);
  render(<WindowsDownloadPage />);
  expect(router.replace).toHaveBeenCalledWith("/login?next=%2Fdownload%2Fwindows");
  expect(token).not.toHaveBeenCalled();
  expect(fetch).not.toHaveBeenCalled();
});

it("uses the signed-in session and starts one browser download after verification", async () => {
  signedIn.mockReturnValue(true);
  token.mockResolvedValue("test-session");
  const fetch = vi.fn().mockResolvedValue(new Response("test installer", {
    headers: { "Content-Disposition": 'attachment; filename="StruvoCivil-Setup.exe"' },
  }));
  vi.stubGlobal("fetch", fetch);
  class TestURL extends URL {
    static createObjectURL() { return "blob:test"; }
    static revokeObjectURL() {}
  }
  vi.stubGlobal("URL", TestURL);
  const downloads: string[] = [];
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    downloads.push(this.download);
  });
  render(<WindowsDownloadPage />);
  await screen.findByText(/Your download has started/);
  expect(fetch).toHaveBeenCalledOnce();
  expect(new Headers(fetch.mock.calls[0][1].headers).get("Authorization")).toBe("Bearer test-session");
  expect(downloads).toEqual(["StruvoCivil-Setup.exe"]);
});
