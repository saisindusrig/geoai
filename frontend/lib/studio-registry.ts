import type { Studio2DViewKind, StudioId, StudioJurisdiction } from "@/lib/site-assistant";

export type StudioWorkflowStage = "plan" | "design" | "analyze" | "review" | "deliver";

export interface StudioOverlayOption {
  id: string;
  label: string;
}

export interface StudioToolAction {
  id: string;
  label: string;
  description: string;
  slashCommand?: string;
}

export interface StudioWorkflowStageConfig {
  title: string;
  ctaLabel: string;
  toolGroupIds: string[];
}

export interface StudioCad2DToolDef {
  id: string;
  label: string;
  layer: string;
  shortcut?: string;
}

export interface StudioPlainEnglishOption {
  label: string;
  value: string | number;
  solverPatch: Record<string, unknown>;
}

export interface StudioPlainEnglishParameter {
  key: string;
  label: string;
  control: "select" | "number" | "toggle";
  options?: StudioPlainEnglishOption[];
  defaultValue: string | number | boolean;
  min?: number;
  max?: number;
  step?: number;
  unit?: string;
  helpText?: string;
}

export interface StudioDeliverableDef {
  id: string;
  label: string;
  format: string;
  endpointSuffix: string;
  apiVersion?: "v1" | "v2";
  certifiedOnly: boolean;
  description?: string;
}

export interface StudioDefinition {
  id: StudioId;
  label: string;
  shortLabel: string;
  tagline: string;
  description: string;
  ownerDescription: string;
  technicalSubtitle: string;
  accentColor: string;
  starterProjectType: "building" | "road";
  defaultViewportEngine: "cad3d" | "cesium";
  default2DViewKind: Studio2DViewKind;
  supported2DViews: Array<{ kind: Studio2DViewKind; label: string }>;
  inspectorTabs: Array<{ id: string; label: string }>;
  overlayModes: StudioOverlayOption[];
  scheduleTabs: Array<{ id: string; label: string }>;
  toolRailActions: StudioToolAction[];
  slashCommands: string[];
  availableJurisdictions: StudioJurisdiction[];
  triggerDagNode: string;
  defaultParameters: Record<string, string | number | boolean>;
  workflowConfig: Record<StudioWorkflowStage, StudioWorkflowStageConfig>;
  catalogCategories: string[];
  cad2dTools: StudioCad2DToolDef[];
  plainEnglishParameters: StudioPlainEnglishParameter[];
  deliverables: StudioDeliverableDef[];
  cad2d?: {
    enabled: boolean;
    apiPrefix: string;
    defaultTheme: "print-light" | "dark-cad";
    exportFormats: readonly string[];
  };
}

export const STUDIO_IDS: readonly StudioId[] = [
  "architecture",
  "structural",
  "mepf",
  "civil",
] as const;

export const STUDIO_REGISTRY: Record<StudioId, StudioDefinition> = {
  architecture: {
    id: "architecture",
    label: "Architecture",
    shortLabel: "Arch",
    tagline: "Spaces, daylight, building shape & floor plans",
    description:
      "Design floor layouts, room zones, doors, windows, daylighting, safe exits, and clean architectural drawing sheets.",
    ownerDescription:
      "Plan building shape, room sizes, sunlight, and safe exits in plain English, with live 2D plans and 3D views.",
    technicalSubtitle:
      "Parametric spatial layout, freeform B-Rep massing, envelope U-value / SHGC, NBC/IBC egress, daylight factor, and automated floor plans, sections & elevations.",
    accentColor: "#0f766e",
    starterProjectType: "building",
    defaultViewportEngine: "cad3d",
    default2DViewKind: "plan",
    supported2DViews: [
      { kind: "plan", label: "Floor Plan" },
      { kind: "section", label: "Building Section" },
      { kind: "elevation", label: "Cardinal Elevations" },
      { kind: "dag_graph", label: "Dependency DAG" },
    ],
    inspectorTabs: [
      { id: "program", label: "Program & Massing" },
      { id: "physics", label: "Envelope & Daylight" },
      { id: "egress", label: "Egress & Code" },
    ],
    overlayModes: [
      { id: "shaded", label: "Shaded + Edges" },
      { id: "clay", label: "Clay Massing" },
      { id: "hidden_line", label: "Hidden Line" },
      { id: "pbr", label: "PBR Material" },
      { id: "daylight", label: "Daylight Heatmap" },
      { id: "room_zones", label: "Room Zones" },
    ],
    scheduleTabs: [
      { id: "rooms", label: "Room Area Schedule" },
      { id: "openings", label: "Door & Window Schedule" },
      { id: "walls", label: "Wall Assembly Schedule" },
    ],
    toolRailActions: [
      {
        id: "arch-program",
        label: "Spatial Program",
        description: "Generate storey & room-zone architectural layout",
        slashCommand: "/arch",
      },
      {
        id: "arch-storey-slice",
        label: "Storey Slicer",
        description: "Slice viewport at active floor datum",
      },
      {
        id: "arch-sheets",
        label: "2D Arch Sheets",
        description: "Inspect floor plan, section & elevation sheets",
      },
      {
        id: "arch-cad-workbench",
        label: "2D CAD & BIM Workbench",
        description: "Interactive drafting, sheet sets & synchronized 3D modeling",
      },
    ],
    slashCommands: ["/arch", "/propagate"],
    availableJurisdictions: ["IN", "US", "EU", "UK"],
    triggerDagNode: "arch_spatial_program_and_massing",
    workflowConfig: {
      plan: {
        title: "Plan Building Spaces",
        ctaLabel: "Save Architectural Plan",
        toolGroupIds: ["site", "import", "brief"],
      },
      design: {
        title: "Design Floors & Rooms",
        ctaLabel: "Publish Architecture Updates",
        toolGroupIds: ["cad2d", "transform3d", "catalog"],
      },
      analyze: {
        title: "Check Daylight & Safety Exits",
        ctaLabel: "Run Safety & Performance Check",
        toolGroupIds: ["daylight", "egress", "envelope"],
      },
      review: {
        title: "Review Changes & Coordination",
        ctaLabel: "Approve Architecture",
        toolGroupIds: ["clashes", "diff", "signoff"],
      },
      deliver: {
        title: "Architectural Drawings & Models",
        ctaLabel: "Download Architectural Package",
        toolGroupIds: ["sheets", "bim", "reports"],
      },
    },
    catalogCategories: ["arch", "temp_works"],
    cad2dTools: [
      { id: "wall", label: "Wall", layer: "A-WALL", shortcut: "W" },
      { id: "door", label: "Door", layer: "A-DOOR", shortcut: "DR" },
      { id: "window", label: "Window", layer: "A-GLAZ", shortcut: "WN" },
      { id: "room", label: "Room", layer: "A-AREA-IDEN", shortcut: "RM" },
      { id: "stair", label: "Stair", layer: "A-STRS", shortcut: "ST" },
    ],
    plainEnglishParameters: [
      {
        key: "occupancy",
        label: "Building Use",
        control: "select",
        defaultValue: "office",
        options: [
          { label: "Office / Workplace", value: "office", solverPatch: { occupancy: "office" } },
          { label: "Homes / Apartments", value: "residential", solverPatch: { occupancy: "residential" } },
          { label: "School / Learning", value: "educational", solverPatch: { occupancy: "educational" } },
          { label: "Shops / Retail", value: "mercantile", solverPatch: { occupancy: "mercantile" } },
          { label: "Warehouse / Storage", value: "storage", solverPatch: { occupancy: "storage" } },
        ],
      },
      {
        key: "floors",
        label: "Number of Floors",
        control: "number",
        defaultValue: 4,
        min: 1,
        max: 60,
        step: 1,
      },
      {
        key: "floor_height_m",
        label: "Ceiling Height",
        control: "number",
        defaultValue: 3.6,
        min: 2.6,
        max: 12,
        step: 0.2,
        unit: "m",
      },
      {
        key: "daylight_tier",
        label: "Window & Daylight Level",
        control: "select",
        defaultValue: "balanced",
        options: [
          { label: "Compact Windows (Energy Saver)", value: "compact", solverPatch: { wwr: 0.22 } },
          { label: "Balanced Daylight", value: "balanced", solverPatch: { wwr: 0.35 } },
          { label: "Bright Glass Facade", value: "bright", solverPatch: { wwr: 0.55 } },
        ],
      },
    ],
    deliverables: [
      {
        id: "arch-sheets-zip",
        label: "Architectural Drawing Set (DXF/PDF/SVG)",
        format: "ZIP",
        endpointSuffix: "/studios/architecture/cad2d/exports/publish-batch?format=zip",
        apiVersion: "v2",
        certifiedOnly: true,
        description: "Complete multi-sheet floor plans, sections, and elevations.",
      },
      {
        id: "arch-sheets-pdf",
        label: "Printable Architectural Sheets",
        format: "PDF",
        endpointSuffix: "/studios/architecture/cad2d/exports/publish-batch?format=pdf",
        apiVersion: "v2",
        certifiedOnly: true,
        description: "Combined printable drawing set.",
      },
      {
        id: "arch-ifc",
        label: "3D BIM Model (IFC 4.3)",
        format: "IFC",
        endpointSuffix: "/exports/model.ifc",
        certifiedOnly: true,
        description: "Industry-standard federated 3D BIM exchange file.",
      },
      {
        id: "arch-dxf",
        label: "2D CAD Plan Drawing",
        format: "DXF",
        endpointSuffix: "/exports/dxf",
        certifiedOnly: false,
        description: "Clean 2D CAD drafting file.",
      },
    ],
    cad2d: {
      enabled: true,
      apiPrefix: "/api/v2/projects/{project_id}/cad2d",
      defaultTheme: "print-light",
      exportFormats: ["dxf", "pdf", "svg", "zip", "dwg", "fcstd", "png"],
    },
    defaultParameters: {
      floors: 4,
      floor_height_m: 3.6,
      footprint_width_m: 24,
      footprint_depth_m: 16,
      wwr: 0.35,
      occupancy: "office",
    },
  },
  structural: {
    id: "structural",
    label: "Structural",
    shortLabel: "Struct",
    tagline: "Columns, beams, foundations & earthquake safety",
    description:
      "Design safe steel and reinforced concrete frames, slabs, foundations, and steel connection details with automated safety checks.",
    ownerDescription:
      "Size columns, beams, and foundations automatically to keep the structure safe under gravity, wind, and earthquake loads.",
    technicalSubtitle:
      "Mindlin-Reissner shell/mat FEA, CQC/SRSS modal response spectrum, 3D P-M-M RCC design, IS 800 / AISC 360 / EC3 steel sizing, and Tekla-grade connection detailing.",
    accentColor: "#1d4ed8",
    starterProjectType: "building",
    defaultViewportEngine: "cad3d",
    default2DViewKind: "bmd_sfd",
    supported2DViews: [
      { kind: "bmd_sfd", label: "BMD / SFD Diagrams" },
      { kind: "shell_contour", label: "Shell / Mat Contour" },
      { kind: "plan", label: "Framing Plan" },
      { kind: "section", label: "Frame Section" },
      { kind: "dag_graph", label: "Dependency DAG" },
    ],
    inspectorTabs: [
      { id: "frame", label: "Frame & Steel" },
      { id: "shell", label: "Shell / Mat FEA" },
      { id: "modal", label: "Modal & Seismic" },
      { id: "rcc", label: "RCC P-M-M & Rebar" },
    ],
    overlayModes: [
      { id: "none", label: "Model Only" },
      { id: "dcr", label: "Stress Utilization" },
      { id: "bmd", label: "3D Bending Moment" },
      { id: "sfd", label: "3D Shear Force" },
      { id: "axial", label: "Axial Force" },
      { id: "modal", label: "Vibration Mode" },
      { id: "shell_contour", label: "Slab Stress Contour" },
    ],
    scheduleTabs: [
      { id: "members", label: "Member Utilization & Sizing" },
      { id: "bom", label: "Piece-Mark BOM" },
      { id: "rebar", label: "RCC Rebar Schedule" },
    ],
    toolRailActions: [
      {
        id: "struct-shell",
        label: "Slab & Foundation Check",
        description: "Check floor slabs and foundations for deflection and punching safety",
        slashCommand: "/shell",
      },
      {
        id: "struct-modal",
        label: "Earthquake & Sway Check",
        description: "Check building sway and vibration response",
        slashCommand: "/modal",
      },
      {
        id: "struct-bmd",
        label: "Force Diagrams",
        description: "View bending and shear force diagrams along beams and columns",
      },
    ],
    slashCommands: ["/shell", "/modal", "/propagate"],
    availableJurisdictions: ["IN", "US", "EU", "UK"],
    triggerDagNode: "frame_topology_and_2nd_order_analysis",
    workflowConfig: {
      plan: {
        title: "Plan Structural System",
        ctaLabel: "Save Structural Plan",
        toolGroupIds: ["site", "soil", "loads"],
      },
      design: {
        title: "Design Frame & Foundations",
        ctaLabel: "Publish Structural Updates",
        toolGroupIds: ["cad2d", "transform3d", "catalog"],
      },
      analyze: {
        title: "Check Safety & Stability",
        ctaLabel: "Run Safety & Performance Check",
        toolGroupIds: ["strength", "sway", "foundations"],
      },
      review: {
        title: "Review Clashes & Sign-Off",
        ctaLabel: "Approve Structure",
        toolGroupIds: ["clashes", "diff", "signoff"],
      },
      deliver: {
        title: "Structural Drawings & Fabrication",
        ctaLabel: "Download Structural Package",
        toolGroupIds: ["dstv", "ifc", "dossier"],
      },
    },
    catalogCategories: ["structural", "hardware", "detailing", "temp_works"],
    cad2dTools: [
      { id: "grid", label: "Grid", layer: "S-GRID", shortcut: "GR" },
      { id: "column", label: "Column", layer: "S-COLS", shortcut: "CL" },
      { id: "beam", label: "Beam", layer: "S-BEAM", shortcut: "BM" },
      { id: "slab", label: "Slab", layer: "S-SLAB", shortcut: "SL" },
      { id: "footing", label: "Footing", layer: "S-FNDN", shortcut: "FT" },
    ],
    plainEnglishParameters: [
      {
        key: "soil_condition",
        label: "Ground / Soil Condition",
        control: "select",
        defaultValue: "medium",
        options: [
          { label: "Soft Clay / Weak Soil", value: "soft", solverPatch: { soil_bearing_kpa: 100 } },
          { label: "Medium Firm Soil", value: "medium", solverPatch: { soil_bearing_kpa: 200 } },
          { label: "Dense Gravel / Hard Soil", value: "firm", solverPatch: { soil_bearing_kpa: 320 } },
          { label: "Bedrock", value: "rock", solverPatch: { soil_bearing_kpa: 500 } },
        ],
      },
      {
        key: "usage_load",
        label: "Expected Floor Use",
        control: "select",
        defaultValue: "office",
        options: [
          { label: "Light / Residential", value: "light", solverPatch: { live_load_kpa: 2.0 } },
          { label: "Standard Office / Retail", value: "office", solverPatch: { live_load_kpa: 4.0 } },
          { label: "Heavy Storage / Workshop", value: "heavy", solverPatch: { live_load_kpa: 7.5 } },
        ],
      },
      {
        key: "span_m",
        label: "Clear Span Width",
        control: "number",
        defaultValue: 18,
        min: 4,
        max: 120,
        step: 1,
        unit: "m",
      },
      {
        key: "earthquake_risk",
        label: "Earthquake Region Risk",
        control: "select",
        defaultValue: "moderate",
        options: [
          { label: "Low Risk", value: "low", solverPatch: { seismic_zone: "II" } },
          { label: "Moderate Risk", value: "moderate", solverPatch: { seismic_zone: "III" } },
          { label: "High Risk", value: "high", solverPatch: { seismic_zone: "IV" } },
          { label: "Severe Risk", value: "severe", solverPatch: { seismic_zone: "V" } },
        ],
      },
    ],
    deliverables: [
      {
        id: "struct-ifc",
        label: "Structural 3D BIM Model",
        format: "IFC",
        endpointSuffix: "/exports/model.ifc",
        certifiedOnly: true,
        description: "Complete 3D structural BIM model with member properties.",
      },
      {
        id: "struct-nc1",
        label: "Steel Shop Fabrication Files (DSTV)",
        format: "NC1",
        endpointSuffix: "/exports/model.nc1",
        certifiedOnly: true,
        description: "CNC fabrication files for structural steel beams, plates, and bolts.",
      },
      {
        id: "struct-step",
        label: "3D CAD Solid Model",
        format: "STEP",
        endpointSuffix: "/exports/model.step",
        certifiedOnly: true,
        description: "Precision B-Rep 3D CAD geometry for fabrication review.",
      },
      {
        id: "struct-sheets",
        label: "Framing & Foundation Sheets",
        format: "ZIP",
        endpointSuffix: "/studios/structural/cad2d/exports/publish-batch?format=zip",
        apiVersion: "v2",
        certifiedOnly: true,
        description: "2D framing plans, foundation layouts, and section sheets.",
      },
    ],
    cad2d: {
      enabled: true,
      apiPrefix: "/api/v2/projects/{project_id}/studios/structural/cad2d",
      defaultTheme: "print-light",
      exportFormats: ["dxf", "pdf", "svg", "zip"],
    },
    defaultParameters: {
      span_m: 18,
      length_m: 32,
      eave_height_m: 7.5,
      live_load_kpa: 4.0,
      soil_bearing_kpa: 200,
      seismic_zone: "III",
    },
  },
  mepf: {
    id: "mepf",
    label: "MEPF",
    shortLabel: "MEPF",
    tagline: "Cooling, plumbing, power & fire protection",
    description:
      "Plan air conditioning, water supply, drainage, electrical panels, and fire sprinklers without bumping into beams or ceilings.",
    ownerDescription:
      "Size cooling, plumbing, power, and fire sprinkler networks cleanly so pipes and ducts fit above every ceiling.",
    technicalSubtitle:
      "Psychrometric HAP 24-hr cooling/heating loads, indoor CFD airflow & PMV/PPD, Darcy-Weisbach duct & Hardy-Cross pipe/fire networks, and AC load flow + IEC 60909 short-circuit + IEEE 1584 arc-flash.",
    accentColor: "#b45309",
    starterProjectType: "building",
    defaultViewportEngine: "cad3d",
    default2DViewKind: "sld",
    supported2DViews: [
      { kind: "sld", label: "Electrical SLD" },
      { kind: "thermal_profile", label: "24-Hr Thermal Profile" },
      { kind: "riser", label: "MEPF Riser Diagram" },
      { kind: "plan", label: "Duct & Pipe Plan" },
      { kind: "dag_graph", label: "Dependency DAG" },
    ],
    inspectorTabs: [
      { id: "hap", label: "Cooling & Heating Loads" },
      { id: "networks", label: "HVAC / Water / Fire" },
      { id: "etap", label: "Electrical & Safety" },
      { id: "cfd", label: "Indoor Comfort" },
    ],
    overlayModes: [
      { id: "systems", label: "MEPF System Colors" },
      { id: "velocity", label: "Duct / Pipe Flow" },
      { id: "thermal_cfd", label: "Indoor Comfort Heatmap" },
      { id: "clashes", label: "Ceiling Clearances" },
    ],
    scheduleTabs: [
      { id: "equipment", label: "HVAC & Chiller Schedule" },
      { id: "panels", label: "Electrical Panel & Cable SLD" },
      { id: "plumbing", label: "Piping & Fire Pump Schedule" },
    ],
    toolRailActions: [
      {
        id: "mepf-hap",
        label: "Cooling & Power Sizing",
        description: "Size cooling equipment and electrical demand for building occupancy",
        slashCommand: "/hap",
      },
      {
        id: "mepf-etap",
        label: "Power & Protection Check",
        description: "Check electrical panels, cable sizing, and protective breakers",
        slashCommand: "/etap",
      },
      {
        id: "mepf-cfd",
        label: "Airflow & Comfort",
        description: "Check indoor airflow and temperature comfort across rooms",
        slashCommand: "/cfd",
      },
    ],
    slashCommands: ["/hap", "/etap", "/cfd", "/propagate"],
    availableJurisdictions: ["IN", "US", "EU", "UK"],
    triggerDagNode: "mepf_thermal_loads_hap",
    workflowConfig: {
      plan: {
        title: "Plan Building Systems",
        ctaLabel: "Save Systems Plan",
        toolGroupIds: ["climate", "occupancy", "power"],
      },
      design: {
        title: "Route Ducts, Pipes & Panels",
        ctaLabel: "Publish MEPF Updates",
        toolGroupIds: ["cad2d", "transform3d", "catalog"],
      },
      analyze: {
        title: "Check Comfort, Flow & Power",
        ctaLabel: "Run Safety & Performance Check",
        toolGroupIds: ["thermal", "electrical", "clearances"],
      },
      review: {
        title: "Resolve Ceiling Clashes",
        ctaLabel: "Approve Building Systems",
        toolGroupIds: ["clashes", "diff", "signoff"],
      },
      deliver: {
        title: "MEPF Drawings & Schedules",
        ctaLabel: "Download MEPF Package",
        toolGroupIds: ["sheets", "schedules", "bim"],
      },
    },
    catalogCategories: ["mep", "temp_works"],
    cad2dTools: [
      { id: "duct", label: "Duct", layer: "M-HVAC-DUCT", shortcut: "DU" },
      { id: "pipe", label: "Pipe", layer: "P-PIPE", shortcut: "PP" },
      { id: "tray", label: "Tray", layer: "E-CABL-TRAY", shortcut: "TR" },
      { id: "equipment", label: "Equipment", layer: "M-EQPT", shortcut: "EQ" },
      { id: "riser", label: "Riser", layer: "M-RISR", shortcut: "RS" },
    ],
    plainEnglishParameters: [
      {
        key: "climate_type",
        label: "Local Climate",
        control: "select",
        defaultValue: "warm",
        options: [
          { label: "Mild / Temperate", value: "mild", solverPatch: { ambient_db_c: 32, cooling_setpoint_c: 24 } },
          { label: "Warm / Tropical", value: "warm", solverPatch: { ambient_db_c: 40, cooling_setpoint_c: 24 } },
          { label: "Hot / Desert", value: "hot", solverPatch: { ambient_db_c: 46, cooling_setpoint_c: 23 } },
          { label: "Cool / Alpine", value: "cool", solverPatch: { ambient_db_c: 24, cooling_setpoint_c: 22 } },
        ],
      },
      {
        key: "occupants",
        label: "Typical People Inside",
        control: "number",
        defaultValue: 80,
        min: 5,
        max: 5000,
        step: 10,
      },
      {
        key: "fire_safety_level",
        label: "Fire Sprinkler Coverage",
        control: "select",
        defaultValue: "ordinary_1",
        options: [
          { label: "Offices & Homes (Light)", value: "light", solverPatch: { sprinkler_hazard: "light" } },
          { label: "Commercial & Public (Standard)", value: "ordinary_1", solverPatch: { sprinkler_hazard: "ordinary_1" } },
          { label: "Industrial / Storage (High)", value: "ordinary_2", solverPatch: { sprinkler_hazard: "ordinary_2" } },
        ],
      },
    ],
    deliverables: [
      {
        id: "mepf-sheets",
        label: "MEPF Layout & Riser Sheets",
        format: "ZIP",
        endpointSuffix: "/studios/mepf/cad2d/exports/publish-batch?format=zip",
        apiVersion: "v2",
        certifiedOnly: true,
        description: "Coordinated HVAC, plumbing, electrical, and fire plans.",
      },
      {
        id: "mepf-ifc",
        label: "MEPF 3D BIM Model",
        format: "IFC",
        endpointSuffix: "/exports/model.ifc",
        certifiedOnly: true,
        description: "Federated MEPF 3D model for coordination.",
      },
      {
        id: "mepf-bcf",
        label: "Coordination Issues Report",
        format: "BCF",
        endpointSuffix: "/bim-coordination/export.bcfzip",
        certifiedOnly: false,
        description: "Clash tracking package for Revit / Navisworks.",
      },
    ],
    cad2d: {
      enabled: true,
      apiPrefix: "/api/v2/projects/{project_id}/studios/mepf/cad2d",
      defaultTheme: "print-light",
      exportFormats: ["dxf", "pdf", "svg", "zip"],
    },
    defaultParameters: {
      cooling_setpoint_c: 24,
      ambient_db_c: 40,
      occupants: 80,
      lighting_w_m2: 10,
      supply_voltage_kv: 11,
      sprinkler_hazard: "ordinary_1",
    },
  },
  civil: {
    id: "civil",
    label: "Civil & Infra",
    shortLabel: "Civil",
    tagline: "Roads, site grading, drainage & ground stability",
    description:
      "Lay out roads, bridges, earthwork cut/fill balancing, stormwater drains, and retaining walls aligned with your project site.",
    ownerDescription:
      "Design access roads, site levels, stormwater drains, and retaining walls matched to real terrain and soil conditions.",
    technicalSubtitle:
      "Euler clothoid alignments, prismoidal earthwork mass-haul, Rational/SCS-CN stormwater HGL/EGL, IRC/HL-93 moving-load envelopes, PLAXIS 2D Mohr-Coulomb FEM & SSR slope stability, plus LandXML 1.2 export.",
    accentColor: "#047857",
    starterProjectType: "road",
    defaultViewportEngine: "cesium",
    default2DViewKind: "alignment_profile",
    supported2DViews: [
      { kind: "alignment_profile", label: "Vertical Profile" },
      { kind: "cross_section", label: "Corridor Cross-Section" },
      { kind: "mass_haul", label: "Mass-Haul Diagram" },
      { kind: "geotech_mesh", label: "Ground Stability Mesh" },
      { kind: "dag_graph", label: "Dependency DAG" },
    ],
    inspectorTabs: [
      { id: "alignment", label: "Alignment & Corridor" },
      { id: "hydrology", label: "Stormwater & Drainage" },
      { id: "bridge_rail", label: "Bridge & Rail" },
      { id: "geotech", label: "Ground & Slopes" },
    ],
    overlayModes: [
      { id: "terrain", label: "Terrain & Alignment" },
      { id: "cut_fill", label: "Cut / Fill Heatmap" },
      { id: "flood", label: "Stormwater & Flood" },
      { id: "hazards", label: "Watershed Hazards" },
    ],
    scheduleTabs: [
      { id: "stations", label: "Corridor Station & Cut/Fill" },
      { id: "drainage", label: "Stormwater Manhole HGL" },
      { id: "geotech", label: "Ground Strata & Stability" },
    ],
    toolRailActions: [
      {
        id: "civil-corridor",
        label: "Road & Grading Layout",
        description: "Lay out road curves, slopes, and balanced earthwork volumes",
        slashCommand: "/corridor",
      },
      {
        id: "civil-plaxis",
        label: "Slope & Excavation Safety",
        description: "Check soil stability for cuts, embankments, and retaining walls",
        slashCommand: "/plaxis",
      },
      {
        id: "civil-landxml",
        label: "Export LandXML 1.2",
        description: "Download horizontal/vertical alignment in LandXML 1.2 format",
      },
    ],
    slashCommands: ["/corridor", "/plaxis", "/propagate"],
    availableJurisdictions: ["IN", "US", "EU", "UK"],
    triggerDagNode: "civil_alignment_and_corridor",
    workflowConfig: {
      plan: {
        title: "Plan Site & Corridor",
        ctaLabel: "Save Civil Plan",
        toolGroupIds: ["site", "terrain", "soil"],
      },
      design: {
        title: "Design Roads, Grading & Drains",
        ctaLabel: "Publish Civil Updates",
        toolGroupIds: ["cad2d", "transform3d", "catalog"],
      },
      analyze: {
        title: "Check Drainage & Ground Safety",
        ctaLabel: "Run Safety & Performance Check",
        toolGroupIds: ["earthwork", "drainage", "stability"],
      },
      review: {
        title: "Review Interface & Sign-Off",
        ctaLabel: "Approve Civil Design",
        toolGroupIds: ["clashes", "diff", "signoff"],
      },
      deliver: {
        title: "Civil Drawings & Survey Files",
        ctaLabel: "Download Civil Package",
        toolGroupIds: ["landxml", "ifc43", "sheets"],
      },
    },
    catalogCategories: ["geotech", "transport", "special_infra", "temp_works"],
    cad2dTools: [
      { id: "alignment", label: "Alignment", layer: "C-ALGN", shortcut: "AL" },
      { id: "corridor", label: "Corridor", layer: "C-CORR", shortcut: "CR" },
      { id: "drainage", label: "Drainage", layer: "C-STRM", shortcut: "DN" },
      { id: "retaining_wall", label: "RetainingWall", layer: "C-WALL-RETN", shortcut: "RW" },
      { id: "borehole", label: "Borehole", layer: "G-BORE", shortcut: "BH" },
    ],
    plainEnglishParameters: [
      {
        key: "road_class",
        label: "Road / Access Type",
        control: "select",
        defaultValue: "arterial",
        options: [
          { label: "Local Site Street", value: "local", solverPatch: { design_speed_kmh: 40, corridor_width_m: 9 } },
          { label: "Main Access / Arterial", value: "arterial", solverPatch: { design_speed_kmh: 80, corridor_width_m: 14 } },
          { label: "Express Highway", value: "highway", solverPatch: { design_speed_kmh: 110, corridor_width_m: 22 } },
        ],
      },
      {
        key: "rainfall_zone",
        label: "Monsoon / Rain Intensity",
        control: "select",
        defaultValue: "moderate",
        options: [
          { label: "Light Rainfall", value: "light", solverPatch: { rainfall_intensity_mm_hr: 45 } },
          { label: "Moderate Monsoon", value: "moderate", solverPatch: { rainfall_intensity_mm_hr: 75 } },
          { label: "Heavy Coastal Storm", value: "heavy", solverPatch: { rainfall_intensity_mm_hr: 120 } },
        ],
      },
      {
        key: "excavation_depth_m",
        label: "Cut / Excavation Depth",
        control: "number",
        defaultValue: 6,
        min: 1,
        max: 40,
        step: 0.5,
        unit: "m",
      },
      {
        key: "soil_strength",
        label: "Site Ground Type",
        control: "select",
        defaultValue: "medium",
        options: [
          { label: "Soft Clay / Loose Fill", value: "soft", solverPatch: { soil_friction_deg: 22, soil_cohesion_kpa: 10 } },
          { label: "Medium Compact Soil", value: "medium", solverPatch: { soil_friction_deg: 30, soil_cohesion_kpa: 15 } },
          { label: "Dense Gravel / Rock", value: "dense", solverPatch: { soil_friction_deg: 38, soil_cohesion_kpa: 25 } },
        ],
      },
    ],
    deliverables: [
      {
        id: "civil-landxml",
        label: "Road & Terrain Alignment (LandXML 1.2)",
        format: "XML",
        endpointSuffix: "/studios/civil/exports/landxml",
        certifiedOnly: true,
        description: "Civil 3D / OpenRoads compatible horizontal & vertical alignment.",
      },
      {
        id: "civil-alignment-ifc",
        label: "Infrastructure BIM (IFC 4.3 Alignment)",
        format: "IFC",
        endpointSuffix: "/studios/civil/exports/alignment.ifc",
        certifiedOnly: true,
        description: "IFC 4x3 road, bridge, and earthwork alignment file.",
      },
      {
        id: "civil-sheets",
        label: "Civil Corridor & Drainage Sheets",
        format: "ZIP",
        endpointSuffix: "/studios/civil/cad2d/exports/publish-batch?format=zip",
        apiVersion: "v2",
        certifiedOnly: true,
        description: "Plan, profile, cross-section, and drainage sheets.",
      },
      {
        id: "civil-geojson",
        label: "GIS Corridor Geometry",
        format: "GeoJSON",
        endpointSuffix: "/exports/geojson",
        certifiedOnly: false,
        description: "Georeferenced site and corridor boundaries.",
      },
    ],
    cad2d: {
      enabled: true,
      apiPrefix: "/api/v2/projects/{project_id}/studios/civil/cad2d",
      defaultTheme: "print-light",
      exportFormats: ["dxf", "pdf", "svg", "zip"],
    },
    defaultParameters: {
      design_speed_kmh: 80,
      corridor_width_m: 14,
      rainfall_intensity_mm_hr: 75,
      excavation_depth_m: 6,
      soil_friction_deg: 30,
      soil_cohesion_kpa: 15,
    },
  },
};

export const STUDIO_LIST: StudioDefinition[] = STUDIO_IDS.map((id) => STUDIO_REGISTRY[id]);

export function isValidStudioId(value: unknown): value is StudioId {
  return typeof value === "string" && (STUDIO_IDS as readonly string[]).includes(value);
}

export function defaultStudioForProjectType(projectType?: string | null): StudioId {
  const normalized = (projectType || "").trim().toLowerCase();
  if (!normalized) return "architecture";
  if (
    [
      "road",
      "highway",
      "railway",
      "bridge",
      "flyover",
      "interchange",
      "tunnel",
      "dam",
      "culvert",
      "retaining_wall",
      "solar_farm",
    ].includes(normalized)
  ) {
    return "civil";
  }
  if (["substation", "pipeline", "wastewater", "mepf", "hvac", "electrical"].includes(normalized)) {
    return "mepf";
  }
  if (["steel_shed", "warehouse", "truss", "structural", "tower_frame"].includes(normalized)) {
    return "structural";
  }
  return "architecture";
}
