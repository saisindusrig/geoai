import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import Studio2DCanvasPane from "./Studio2DCanvasPane";
import type { Studio2DViewPayload } from "@/lib/site-assistant";
import { useProjectStore } from "@/stores/projectStore";

describe("Studio2DCanvasPane", () => {
  beforeAll(() => {
    class ResizeObserverStub {
      observe() {}
      unobserve() {}
      disconnect() {}
    }
    globalThis.ResizeObserver = ResizeObserverStub as unknown as typeof ResizeObserver;
  });

  beforeEach(() => {
    useProjectStore.getState().resetStudioState();
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("renders empty state when no 2D view has been generated", () => {
    render(<Studio2DCanvasPane />);
    expect(screen.getByText("No Architecture 2D sheet generated yet")).toBeInTheDocument();
  });

  it("renders Architecture floor plan layers and notifies on selectable component click", () => {
    const onSelectComponent = vi.fn();
    const archPlan: Studio2DViewPayload = {
      view_id: "arch-plan-l1",
      studio_id: "architecture",
      kind: "plan",
      title: "Level 1 Architectural Floor Plan",
      units: "m",
      bounds: [0, 0, 24, 16],
      layers: [
        {
          id: "walls",
          label: "Exterior Walls",
          color: "#0f766e",
          primitives: [
            { type: "rect", x: 0, y: 0, w: 24, h: 16, component_id: "wall-ext-01" },
          ],
        },
        {
          id: "grid",
          label: "Grid Dimensions",
          color: "#64748b",
          primitives: [
            { type: "dimension", x1: 0, y1: -1.5, x2: 24, y2: -1.5, label: "24.0 m" },
          ],
        },
      ],
    };

    const { container } = render(
      <Studio2DCanvasPane view={archPlan} onSelectComponent={onSelectComponent} />,
    );

    expect(screen.getByRole("img", { name: "Level 1 Architectural Floor Plan" })).toBeInTheDocument();
    expect(screen.getByText("24.0 m")).toBeInTheDocument();

    const clickableRect = container.querySelector("rect.cursor-pointer");
    expect(clickableRect).not.toBeNull();
    fireEvent.click(clickableRect as Element);
    expect(onSelectComponent).toHaveBeenCalledWith("wall-ext-01");

    // Toggle layer visibility checkbox
    const wallsCheckbox = screen.getByRole("checkbox", { name: "Exterior Walls" });
    fireEvent.click(wallsCheckbox);
    expect(container.querySelector("rect.cursor-pointer")).toBeNull();
  });

  it("renders Structural BMD/SFD series and zoom/reset controls", () => {
    useProjectStore.getState().setActiveStudio("structural");
    const bmdView: Studio2DViewPayload = {
      view_id: "struct-bmd-sfd",
      studio_id: "structural",
      kind: "bmd_sfd",
      title: "Continuous Beam BMD / SFD",
      units: "kNm / kN",
      bounds: [0, -120, 30, 150],
      series: [
        {
          id: "m_max",
          label: "M_max (kNm)",
          color: "#2563eb",
          points: [
            [0, 0],
            [15, 140],
            [30, 0],
          ],
        },
        {
          id: "v_max",
          label: "V_max (kN)",
          color: "#dc2626",
          points: [
            [0, 80],
            [15, 0],
            [30, -80],
          ],
        },
      ],
    };

    const { container } = render(<Studio2DCanvasPane view={bmdView} />);
    expect(screen.getByRole("img", { name: "Continuous Beam BMD / SFD" })).toBeInTheDocument();
    expect(screen.getByText("M_max (kNm)")).toBeInTheDocument();
    expect(screen.getByText("V_max (kN)")).toBeInTheDocument();
    expect(container.querySelectorAll("polyline").length).toBeGreaterThanOrEqual(2);

    fireEvent.click(screen.getByRole("button", { name: "Zoom in 2D sheet" }));
    const svg = screen.getByRole("img", { name: "Continuous Beam BMD / SFD" });
    expect(svg.style.transform).toContain("scale(1.25)");
    fireEvent.click(screen.getByRole("button", { name: "Reset 2D sheet view" }));
    expect(svg.style.transform).toContain("scale(1)");
  });

  it("renders MEPF Single-Line Diagram via @xyflow/react", () => {
    useProjectStore.getState().setActiveStudio("mepf");
    const sldView: Studio2DViewPayload = {
      view_id: "mepf-etap-sld",
      studio_id: "mepf",
      kind: "sld",
      title: "11 kV / 415 V Electrical SLD",
      units: "kV / A",
      bounds: [0, 0, 600, 400],
      graph: {
        nodes: [
          {
            id: "bus-hv",
            label: "11 kV Main Incomer",
            type: "input",
            position: { x: 100, y: 40 },
            data: { voltage_kv: 11 },
          },
          {
            id: "bus-lv",
            label: "415 V MDB-01",
            type: "output",
            position: { x: 100, y: 180 },
            data: { voltage_kv: 0.415 },
          },
        ],
        edges: [
          { id: "e-tx1", source: "bus-hv", target: "bus-lv", label: "TX-1600 kVA" },
        ],
      },
    };

    render(<Studio2DCanvasPane view={sldView} />);
    expect(screen.getByTestId("xyflow-canvas")).toBeInTheDocument();
    expect(screen.getByText("11 kV Main Incomer")).toBeInTheDocument();
    expect(screen.getByText("415 V MDB-01")).toBeInTheDocument();
  });

  it("renders Civil alignment profile, corridor cross-section, mass-haul, and PLAXIS geotech mesh", () => {
    useProjectStore.getState().setActiveStudio("civil");
    const civilViews: Studio2DViewPayload[] = [
      {
        view_id: "civil-profile",
        studio_id: "civil",
        kind: "alignment_profile",
        title: "Longitudinal Alignment Profile",
        units: "m",
        bounds: [0, 95, 500, 110],
        series: [
          {
            id: "grade",
            label: "Design Elevation (m)",
            color: "#059669",
            points: [
              [0, 100],
              [250, 106],
              [500, 103],
            ],
          },
        ],
      },
      {
        view_id: "civil-cross",
        studio_id: "civil",
        kind: "cross_section",
        title: "Corridor Cross Section @ Sta 100 m",
        units: "m",
        bounds: [-12, 95, 12, 105],
        layers: [
          {
            id: "section",
            label: "Corridor Surface",
            color: "#2563eb",
            primitives: [
              {
                type: "polyline",
                points: [
                  [-10, 98],
                  [-5, 100],
                  [5, 100],
                  [10, 98],
                ],
              },
            ],
          },
        ],
      },
      {
        view_id: "civil-mass-haul",
        studio_id: "civil",
        kind: "mass_haul",
        title: "Earthwork Mass-Haul Diagram",
        units: "m3",
        bounds: [0, -500, 500, 500],
        series: [
          {
            id: "mh",
            label: "Cumulative Mass (m3)",
            color: "#7c3aed",
            points: [
              [0, 0],
              [250, -350],
              [500, 200],
            ],
          },
        ],
      },
      {
        view_id: "civil-plaxis",
        studio_id: "civil",
        kind: "geotech_mesh",
        title: "PLAXIS 2D Mohr-Coulomb Mesh",
        units: "mm",
        bounds: [0, 0, 24, 16],
        scalar_grid: {
          nx: 3,
          ny: 2,
          x_min: 0,
          x_max: 24,
          y_min: 0,
          y_max: 16,
          values: [1.2, 4.5, 2.1, 0.4, 2.0, 0.8],
          unit: "mm",
        },
      },
    ];

    useProjectStore.getState().setActive2dViewKind("alignment_profile");
    const { container } = render(<Studio2DCanvasPane views={civilViews} />);
    expect(screen.getByRole("img", { name: "Longitudinal Alignment Profile" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: "Corridor Cross-Section" }));
    expect(screen.getByRole("img", { name: "Corridor Cross Section @ Sta 100 m" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: "Mass-Haul Diagram" }));
    expect(screen.getByRole("img", { name: "Earthwork Mass-Haul Diagram" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: "Ground Stability Mesh" }));
    expect(screen.getByRole("img", { name: "PLAXIS 2D Mohr-Coulomb Mesh" })).toBeInTheDocument();
    const gridLayer = container.querySelector('[data-testid="scalar-grid-layer"]');
    expect(gridLayer).not.toBeNull();
    expect(gridLayer?.querySelectorAll("rect")).toHaveLength(6);
  });

  it("parses inline SVG style attributes into React style objects without crashing", () => {
    useProjectStore.getState().setActiveStudio("mepf");
    const riserView: Studio2DViewPayload = {
      view_id: "mepf-riser-svg",
      studio_id: "mepf",
      kind: "riser",
      title: "MEPF Riser Diagram",
      units: "schematic",
      bounds: [0, 0, 200, 100],
      svg: '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100" style="background-color:#0b1120; border-radius:4px"><rect x="10" y="10" width="80" height="40" style="fill:#38bdf8; stroke-width:2px" /></svg>',
    };
    const { container } = render(<Studio2DCanvasPane view={riserView} />);
    const svg = container.querySelector("svg[viewBox='0 0 200 100']") as SVGSVGElement | null;
    expect(svg).not.toBeNull();
    expect(svg?.style.backgroundColor).toBe("rgb(11, 17, 32)");
    expect(svg?.style.borderRadius).toBe("4px");
  });

  it("shows empty state with Generate Sheet when clicking an unpopulated tab instead of hijacking back", () => {
    useProjectStore.getState().setActiveStudio("structural");
    const onGenerateSheet = vi.fn();
    const planOnly: Studio2DViewPayload[] = [
      {
        view_id: "struct-plan-1",
        studio_id: "structural",
        kind: "plan",
        title: "Framing Plan",
        units: "m",
        bounds: [0, 0, 10, 10],
        layers: [{ id: "g", label: "Grid", color: "#000", primitives: [] }],
      },
    ];
    useProjectStore.getState().setActive2dViewKind("plan");
    render(<Studio2DCanvasPane views={planOnly} onGenerateSheet={onGenerateSheet} />);
    expect(screen.getByRole("img", { name: "Framing Plan" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: "BMD / SFD Diagrams" }));
    expect(screen.getByText("No Structural 2D sheet generated yet")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Generate Sheet" }));
    expect(onGenerateSheet).toHaveBeenCalledWith("bmd_sfd");
  });

  it("flips geometry but keeps text and dimension labels upright when coord_system is y_up", () => {
    const yUpView: Studio2DViewPayload = {
      view_id: "arch-yup-plan",
      studio_id: "architecture",
      kind: "plan",
      title: "Y-Up Floor Plan",
      units: "m",
      coord_system: "y_up",
      bounds: [0, 0, 20, 10],
      layers: [
        {
          id: "walls",
          label: "Walls",
          color: "#0f766e",
          primitives: [
            { type: "rect", x: 0, y: 0, w: 20, h: 10 },
            { type: "text", x: 10, y: 5, text: "Living Room", rotation: 15 },
          ],
        },
        {
          id: "dims",
          label: "Dimensions",
          color: "#64748b",
          primitives: [
            {
              type: "dimension",
              x1: 0,
              y1: 8,
              x2: 20,
              y2: 8,
              text_offset_y: 0.5,
              label: "20.0 m",
            },
          ],
        },
      ],
    };

    render(<Studio2DCanvasPane view={yUpView} />);
    const svg = screen.getByRole("img", { name: "Y-Up Floor Plan" });
    expect(svg.getAttribute("viewBox")).toBe("-1.6 -10.8 23.2 11.6");

    const rectEl = svg.querySelector("rect");
    expect(rectEl).not.toBeNull();
    expect(rectEl?.closest('g[transform="scale(1,-1)"]')).not.toBeNull();

    const dimLineEl = svg.querySelector('line[stroke-dasharray="0.4 0.3"]');
    expect(dimLineEl).not.toBeNull();
    expect(dimLineEl?.closest('g[transform="scale(1,-1)"]')).not.toBeNull();

    const roomLabel = screen.getByText("Living Room");
    expect(roomLabel.tagName.toLowerCase()).toBe("text");
    expect(roomLabel.closest('g[transform="scale(1,-1)"]')).toBeNull();
    expect(roomLabel.getAttribute("x")).toBe("10");
    expect(roomLabel.getAttribute("y")).toBe("-5");
    expect(roomLabel.getAttribute("transform")).toBe("rotate(-15 10 -5)");

    const dimLabel = screen.getByText("20.0 m");
    expect(dimLabel.tagName.toLowerCase()).toBe("text");
    expect(dimLabel.closest('g[transform="scale(1,-1)"]')).toBeNull();
    expect(dimLabel.getAttribute("x")).toBe("10");
    expect(dimLabel.getAttribute("y")).toBe("-8.5");
  });
});
