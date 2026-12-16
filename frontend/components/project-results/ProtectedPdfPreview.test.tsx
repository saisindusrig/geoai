import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
vi.mock("@/lib/api", () => ({ fetchBinary: vi.fn() }));
import { fetchBinary } from "@/lib/api";
import Preview from "./ProtectedPdfPreview";
afterEach(() => { cleanup(); vi.restoreAllMocks(); });
it("loads only a protected PDF Blob and releases it on unmount", async () => {
  vi.mocked(fetchBinary).mockResolvedValue(new Response("%PDF-fixture", { headers: { "Content-Type": "application/pdf" } }));
  URL.createObjectURL = vi.fn(() => "blob:protected-preview"); URL.revokeObjectURL = vi.fn();
  const view = render(<Preview path="/api/projects/1/exports/pdf" />);
  expect(await screen.findByText("PDF Document Ready")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: /Open PDF in new tab/i })).toHaveAttribute("href", "blob:protected-preview");
  expect(screen.getByRole("link", { name: /Save file/i })).toHaveAttribute("href", "blob:protected-preview");
  expect(screen.queryByTitle("PDF preview")).toBeNull();
  view.unmount(); expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:protected-preview");
});
it("rejects an HTML/login response instead of embedding it as a PDF", async () => {
  vi.mocked(fetchBinary).mockResolvedValue(new Response("login", { headers: { "Content-Type": "text/html" } }));
  render(<Preview path="/api/projects/1/exports/pdf" />);
  expect(await screen.findByRole("alert")).toHaveTextContent("did not return a PDF");
  expect(screen.queryByTitle("PDF preview")).toBeNull();
});
