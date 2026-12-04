import React from "react";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import DashboardShell from "./DashboardShell";
import { useProjectStore } from "@/stores/projectStore";

let currentPathname = "/projects/9/workspace";

vi.mock("next/navigation", () => ({
  usePathname: () => currentPathname,
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

vi.mock("@/hooks/useWorkspaceDevice", () => ({
  useWorkspaceDevice: () => "desktop",
}));

vi.mock("@/components/auth/RequireAuth", () => ({
  useRequireAuth: () => undefined,
}));

vi.mock("@/lib/useDemoProjectId", () => ({
  useDemoProjectId: () => null,
}));

vi.mock("@/components/layout/ProjectHeader", () => ({
  ProjectHeaderContent: () => <span>Project header</span>,
}));

vi.mock("@/components/layout/DesktopWorkspaceGate", () => ({
  default: ({ children }: { children: React.ReactNode }) => <>{children}</>,
}));

vi.mock("@/components/motion/PageTransition", () => ({
  default: ({ children }: { children: React.ReactNode }) => <>{children}</>,
}));

vi.mock("@/components/DisclaimerBanner", () => ({
  default: () => null,
}));

describe("DashboardShell header actions", () => {
  beforeEach(() => {
    useProjectStore.setState({
      workspaceFullscreen: false,
      project: { id: 9, name: "Audit Bridge" } as never,
    });
  });

  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it("shows Save site geometry only on workspace/map routes and hides it on report and estimate", () => {
    currentPathname = "/projects/9/workspace";
    const view = render(<DashboardShell><div>Body</div></DashboardShell>);
    expect(screen.getByRole("button", { name: "Save site geometry" })).toBeInTheDocument();

    currentPathname = "/projects/9/report";
    view.rerender(<DashboardShell><div>Body</div></DashboardShell>);
    expect(screen.queryByRole("button", { name: "Save site geometry" })).toBeNull();

    currentPathname = "/projects/9/estimate";
    view.rerender(<DashboardShell><div>Body</div></DashboardShell>);
    expect(screen.queryByRole("button", { name: "Save site geometry" })).toBeNull();
  });
});
