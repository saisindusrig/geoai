"use client";

import type { SVGProps } from "react";

export type DashboardIconKey =
  | "building"
  | "warehouse"
  | "factory"
  | "bridge"
  | "flyover"
  | "road"
  | "tunnel"
  | "dam"
  | "pipeline"
  | "culvert"
  | "foundation"
  | "retaining_wall"
  | "tower"
  | "tank"
  | "rail"
  | "marine"
  | "airport"
  | "solar"
  | "stadium"
  | "hospital"
  | "school"
  | "residential"
  | "land_survey"
  | "hydraulic"
  | "parking"
  | "mepf"
  | "structural"
  | "architecture"
  | "workspace";

export interface DashboardIconMeta {
  key: DashboardIconKey;
  label: string;
}

const ICON_PROPS: SVGProps<SVGSVGElement> = {
  viewBox: "0 0 24 24",
  width: 18,
  height: 18,
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 1.75,
  strokeLinecap: "round",
  strokeLinejoin: "round",
  "aria-hidden": true,
};

/** Full crisp geometric SVG icon library for StruvoCivil dashboard project cards. */
export const DASHBOARD_ICON_LABELS: Record<DashboardIconKey, string> = {
  building: "Building",
  warehouse: "Warehouse",
  factory: "Industrial Plant",
  bridge: "Bridge",
  flyover: "Flyover",
  road: "Road / Highway",
  tunnel: "Tunnel",
  dam: "Dam / Weir",
  pipeline: "Pipeline",
  culvert: "Culvert",
  foundation: "Foundation",
  retaining_wall: "Retaining Wall",
  tower: "Tower / Mast",
  tank: "Water Tank / Silo",
  rail: "Rail / Metro",
  marine: "Port / Marine",
  airport: "Aerospace / Hub",
  solar: "Energy / Solar",
  stadium: "Stadium / Hall",
  hospital: "Healthcare",
  school: "Civic / Campus",
  residential: "Residential",
  land_survey: "Land / Site Survey",
  hydraulic: "Hydraulic / Canal",
  parking: "Parking Structure",
  mepf: "MEPF Systems",
  structural: "Structural Frame",
  architecture: "Architecture",
  workspace: "Project Workspace",
};

export function inferDashboardIconKey(
  projectType?: string | null,
  projectName?: string | null,
): DashboardIconKey {
  const match = (raw: string): DashboardIconKey | null => {
    const s = raw.toLowerCase();
    if (!s || s === "unclassified") return null;
    if (/(warehouse|godown|depot|logistics|storage|peb|shed)/.test(s)) return "warehouse";
    if (/(aerospace|airport|hangar|runway|aviation|terminal)/.test(s)) return "airport";
    if (/(factory|industrial|manufactur|plant|foundry|hub)/.test(s)) return "factory";
    if (/(bhumi|abhilekh|cadastral|survey|parcel|plot|land|boundary|dem|terrain|gis|map)/.test(s)) return "land_survey";
    if (/(flyover|overpass|viaduct|interchange|elevated)/.test(s)) return "flyover";
    if (/(bridge|cable.?stay|suspension|girder|arch)/.test(s)) return "bridge";
    if (/(tunnel|underpass|bore|cavern)/.test(s)) return "tunnel";
    if (/(culvert|drain|box.?drain|stormwater)/.test(s)) return "culvert";
    if (/(dam|spillway|barrage|weir|reservoir|embankment)/.test(s)) return "dam";
    if (/(canal|flood|hydraulic|pump|irrigation|channel)/.test(s)) return "hydraulic";
    if (/(pipeline|pipe|sewer|water.?main|conduit|utility)/.test(s)) return "pipeline";
    if (/(tank|silo|overhead|oht|esr)/.test(s)) return "tank";
    if (/(retaining|earth.?ret|gabion|shoring|slope)/.test(s)) return "retaining_wall";
    if (/(foundation|pile|footing|raft|mat|caisson|pier)/.test(s)) return "foundation";
    if (/(rail|metro|track|station|subway|tram)/.test(s)) return "rail";
    if (/(marine|port|jetty|harbor|harbour|dock|seawall|quay|wharf)/.test(s)) return "marine";
    if (/(solar|wind|power|substation|energy|grid|turbine)/.test(s)) return "solar";
    if (/(tower|mast|telecom|transmission|chimney|pylon)/.test(s)) return "tower";
    if (/(stadium|arena|auditorium|convention|hall|canopy)/.test(s)) return "stadium";
    if (/(hospital|clinic|medical|health)/.test(s)) return "hospital";
    if (/(school|college|university|campus|library|civic)/.test(s)) return "school";
    if (/(parking|garage|carpark|mlcp)/.test(s)) return "parking";
    if (/(house|home|villa|apartment|residential|housing)/.test(s)) return "residential";
    if (/(road|highway|expressway|street|pavement|corridor|lane)/.test(s)) return "road";
    if (/(mep|hvac|plumbing|electrical|fire)/.test(s)) return "mepf";
    if (/(truss|portal|frame|steel|structural|beam|column)/.test(s)) return "structural";
    if (/(arch|floorplan|interior|facade|room)/.test(s)) return "architecture";
    if (/(building|tower|office|commercial|massing|complex|multi.?studio)/.test(s)) return "building";
    return null;
  };

  const fromType = match(projectType ?? "");
  const fromName = match(projectName ?? "");
  // When project_type is generic ("unclassified" or "building"), prefer a more specific match from the project name.
  if (fromName && (!fromType || fromType === "building" || fromType === "workspace")) {
    return fromName;
  }
  return fromType ?? fromName ?? "workspace";
}

export function DashboardProjectIcon({
  iconKey,
  className,
}: {
  iconKey: DashboardIconKey;
  className?: string;
}) {
  const props = { ...ICON_PROPS, className };

  switch (iconKey) {
    case "warehouse":
      return (
        <svg {...props}>
          <path d="M3 9.5 12 4l9 5.5V20H3V9.5Z" />
          <path d="M7.5 20v-7.5h9V20" />
          <path d="M7.5 15.5h9" />
          <path d="M7.5 18h9" />
        </svg>
      );
    case "factory":
      return (
        <svg {...props}>
          <path d="M3 20V10l5 3V10l5 3V8l8 3v9H3Z" />
          <path d="M17 4h3v7" />
          <path d="M7 20v-3" />
          <path d="M11.5 20v-3" />
          <path d="M16 20v-3" />
        </svg>
      );
    case "airport":
      return (
        <svg {...props}>
          <path d="M3 15.5h18" />
          <path d="M5 15.5c1.5-5 12.5-5 14 0" />
          <path d="M12 6.5V4" />
          <path d="M9.5 8.5 12 6.5l2.5 2" />
          <path d="M5 19.5h14" />
          <path d="M8 15.5v4" />
          <path d="M16 15.5v4" />
        </svg>
      );
    case "bridge":
      return (
        <svg {...props}>
          <path d="M2 15h20" />
          <path d="M6 19V6" />
          <path d="M18 19V6" />
          <path d="M6 7c2.5 4.5 9.5 4.5 12 0" />
          <path d="M6 8 2 15" />
          <path d="M18 8l4 7" />
          <path d="M12 10.5V15" />
        </svg>
      );
    case "flyover":
      return (
        <svg {...props}>
          <path d="M2 11c5-2.5 15-2.5 20 0" />
          <path d="M2 14c5-2.5 15-2.5 20 0" />
          <path d="M6 13v7" />
          <path d="M12 12v8" />
          <path d="M18 13v7" />
          <path d="M4 20h16" />
        </svg>
      );
    case "road":
      return (
        <svg {...props}>
          <path d="M7 4 3.5 20" />
          <path d="M17 4l3.5 16" />
          <path d="M12 5v2.5" />
          <path d="M12 10.75v2.5" />
          <path d="M12 16.5V19" />
        </svg>
      );
    case "tunnel":
      return (
        <svg {...props}>
          <path d="M3 20v-8a9 9 0 0 1 18 0v8" />
          <path d="M7.5 20v-7a4.5 4.5 0 0 1 9 0v7" />
          <path d="M2 20h20" />
        </svg>
      );
    case "dam":
      return (
        <svg {...props}>
          <path d="M4 5h5l3.5 15H4V5Z" />
          <path d="M9 10h11" />
          <path d="M10.5 14h9.5" />
          <path d="M12 18h8" />
          <path d="M3 20h18" />
        </svg>
      );
    case "pipeline":
      return (
        <svg {...props}>
          <path d="M3 9h10a3 3 0 0 1 3 3v3h5" />
          <path d="M3 13h9.5v2.5A3.5 3.5 0 0 0 16 19h5" />
          <path d="M3 7.5v7" />
          <path d="M21 13.5v7" />
          <path d="M9 6.5v9" />
        </svg>
      );
    case "culvert":
      return (
        <svg {...props}>
          <rect x="3" y="5" width="18" height="14" rx="1.5" />
          <path d="M3 9.5h18" />
          <path d="M12 9.5V19" />
          <path d="M6.5 15.5c1-1 2-1 3 0" />
          <path d="M14.5 15.5c1-1 2-1 3 0" />
        </svg>
      );
    case "foundation":
      return (
        <svg {...props}>
          <path d="M9.5 4h5v7h-5V4Z" />
          <path d="M5 11h14l1.5 3.5h-17L5 11Z" />
          <path d="M3 18h18" />
          <path d="M6 14.5V18" />
          <path d="M12 14.5V18" />
          <path d="M18 14.5V18" />
        </svg>
      );
    case "retaining_wall":
      return (
        <svg {...props}>
          <path d="M5 4h3.5v13.5H19V20H5V4Z" />
          <path d="M8.5 8.5h10" />
          <path d="M8.5 12h7.5" />
          <path d="M8.5 15.5h5" />
        </svg>
      );
    case "tower":
      return (
        <svg {...props}>
          <path d="M12 3 6.5 21" />
          <path d="M12 3l5.5 18" />
          <path d="M8.5 14h7" />
          <path d="M9.5 10h5" />
          <path d="M7.5 18h9" />
          <path d="M5 7h14" />
        </svg>
      );
    case "tank":
      return (
        <svg {...props}>
          <rect x="6" y="4" width="12" height="7" rx="1.5" />
          <path d="M8.5 11v9" />
          <path d="M15.5 11v9" />
          <path d="M8.5 15.5h7" />
          <path d="M6 20h12" />
        </svg>
      );
    case "rail":
      return (
        <svg {...props}>
          <rect x="6" y="4" width="12" height="11" rx="2.5" />
          <path d="M6 10h12" />
          <path d="M9 12.5h.01" />
          <path d="M15 12.5h.01" />
          <path d="M8 15l-2.5 5" />
          <path d="M16 15l2.5 5" />
          <path d="M7 18h10" />
        </svg>
      );
    case "marine":
      return (
        <svg {...props}>
          <path d="M3 16c2 1.2 4 1.2 6 0s4-1.2 6 0 4 1.2 6 0" />
          <path d="M3 19.5c2 1.2 4 1.2 6 0s4-1.2 6 0 4 1.2 6 0" />
          <path d="M5 13V6h4v7" />
          <path d="M9 10h10v3" />
          <path d="M14 10V6.5h3.5V10" />
        </svg>
      );
    case "solar":
      return (
        <svg {...props}>
          <path d="M4 15.5 6.8 8h10.4l2.8 7.5H4Z" />
          <path d="M12 8v7.5" />
          <path d="M5.4 11.75h13.2" />
          <path d="M12 15.5v4.5" />
          <path d="M8.5 20h7" />
        </svg>
      );
    case "stadium":
      return (
        <svg {...props}>
          <ellipse cx="12" cy="9" rx="9" ry="4" />
          <path d="M3 9v6c0 2.2 4 4 9 4s9-1.8 9-4V9" />
          <ellipse cx="12" cy="9" rx="4.5" ry="1.6" />
        </svg>
      );
    case "hospital":
      return (
        <svg {...props}>
          <rect x="4" y="5" width="16" height="15" rx="1.5" />
          <path d="M12 8.5v6" />
          <path d="M9 11.5h6" />
          <path d="M9.5 20v-3h5v3" />
        </svg>
      );
    case "school":
      return (
        <svg {...props}>
          <path d="M12 4 3 8.5 12 13l9-4.5L12 4Z" />
          <path d="M6.5 10.5V16c0 1.7 2.5 3 5.5 3s5.5-1.3 5.5-3v-5.5" />
          <path d="M21 9v5" />
        </svg>
      );
    case "residential":
      return (
        <svg {...props}>
          <path d="M3 10.5 12 4l9 6.5" />
          <path d="M5.5 9.5V20h13V9.5" />
          <path d="M10 20v-5h4v5" />
        </svg>
      );
    case "land_survey":
      return (
        <svg {...props}>
          <path d="M4 6.5 9.5 4l5 2.5L20 4v13.5L14.5 20l-5-2.5L4 20V6.5Z" />
          <path d="M9.5 4v13.5" />
          <path d="M14.5 6.5V20" />
        </svg>
      );
    case "hydraulic":
      return (
        <svg {...props}>
          <path d="M12 3.5c3.5 4.2 6 7.4 6 10.3a6 6 0 1 1-12 0c0-2.9 2.5-6.1 6-10.3Z" />
          <path d="M9.5 15.5a3 3 0 0 0 3 2" />
        </svg>
      );
    case "parking":
      return (
        <svg {...props}>
          <rect x="4" y="4" width="16" height="16" rx="2.5" />
          <path d="M9.5 17V7h4a2.8 2.8 0 0 1 0 5.6h-4" />
        </svg>
      );
    case "mepf":
      return (
        <svg {...props}>
          <path d="M4 8h9a3 3 0 1 0-3-3" />
          <path d="M4 12.5h13a2.5 2.5 0 1 1-2.5 2.5" />
          <path d="M4 17h6a2.5 2.5 0 1 1-2.5 2.5" />
        </svg>
      );
    case "structural":
      return (
        <svg {...props}>
          <path d="M4 20V6l8-2.5L20 6v14" />
          <path d="M4 10h16" />
          <path d="M4 15h16" />
          <path d="m4 10 8 5 8-5" />
        </svg>
      );
    case "architecture":
      return (
        <svg {...props}>
          <rect x="3" y="4" width="18" height="16" rx="1.5" />
          <path d="M3 10h9" />
          <path d="M12 4v10" />
          <path d="M15.5 20v-4.5" />
          <path d="M12 14h9" />
        </svg>
      );
    case "building":
      return (
        <svg {...props}>
          <rect x="5" y="3.5" width="14" height="17" rx="1.5" />
          <path d="M9 7.5h1.5" />
          <path d="M13.5 7.5H15" />
          <path d="M9 11.5h1.5" />
          <path d="M13.5 11.5H15" />
          <path d="M9 15.5h1.5" />
          <path d="M13.5 15.5H15" />
          <path d="M10.5 20.5V18h3v2.5" />
        </svg>
      );
    case "workspace":
    default:
      return (
        <svg {...props}>
          <path d="M12 3 4 7.5v9L12 21l8-4.5v-9L12 3Z" />
          <path d="m4 7.5 8 4.5 8-4.5" />
          <path d="M12 12v9" />
        </svg>
      );
  }
}
