/** Closed-form engineering mathematics & variant profile disambiguation (1:1 twin of backend universal_component.py). */

export interface UniversalGeometryInputs {
  profile: string;
  diameter_mm?: number | null;
  length_mm?: number | null;
  thickness_mm?: number | null;
  width_mm?: number | null;
  height_mm?: number | null;
  thread_pitch_mm?: number | null;
  thread_length_mm?: number | null;
  head_type?: string | null;
  drive_type?: string | null;
  head_width_mm?: number | null;
  head_height_mm?: number | null;
  outer_diameter_mm?: number | null;
  inner_diameter_mm?: number | null;
  nut_height_mm?: number | null;
  hole_dia_mm?: number | null;
  hole_rows?: number | null;
  hole_cols?: number | null;
  pitch_x_mm?: number | null;
  pitch_y_mm?: number | null;
  centerline_m?: [number, number, number][] | null;
  shape_code?: string | null;
  bar_mark?: string | null;
  cover_m?: number | null;
  bend_radius_mm?: number | null;
  mandrel_factor?: number | null;
  hook_angle_deg?: number | null;
  hook_length_mm?: number | null;
  spacing_mm?: number | null;
  strand_count?: number | null;
  duct_profile?: string | null;
  top_width_mm?: number | null;
  top_height_mm?: number | null;
  stem_thickness_mm?: number | null;
  cut_volume_m3?: number | null;
  fill_volume_m3?: number | null;
  section_shape?: string | null;
  start_pt_m?: [number, number, number] | null;
  end_pt_m?: [number, number, number] | null;
  start_depth_mm?: number | null;
  end_depth_mm?: number | null;
  flange_width_mm?: number | null;
  web_thickness_mm?: number | null;
  flange_thickness_mm?: number | null;
  root_radius_mm?: number | null;
  toe_radius_mm?: number | null;
  leg_width_mm?: number | null;
  lip_mm?: number | null;
  wall_thickness_mm?: number | null;
  stiffener_spacing_mm?: number | null;
  opening_pitch_mm?: number | null;
  web_hole_dia_mm?: number | null;
  elbow_radius_mm?: number | null;
  flange_count?: number | null;
  shell_grid?: [number, number, number][][] | null;
  wall_layers?: Array<Record<string, unknown>> | null;
  hosted_openings?: Array<Record<string, unknown>> | null;
  opening_width_m?: number | null;
  opening_height_m?: number | null;
  net_area_m2?: number | null;
  roof_pitch_deg?: number | null;
  duct_width_mm?: number | null;
  duct_height_mm?: number | null;
  nominal_dia_mm?: number | null;
  chainage_start_m?: number | null;
  chainage_end_m?: number | null;
  tunnel_outer_diameter_m?: number | null;
  lining_thickness_m?: number | null;
  layer_thicknesses_m?: number[] | null;
  crest_width_m?: number | null;
  tank_diameter_m?: number | null;
  shell_thickness_m?: number | null;
  tower_height_m?: number | null;
  top_diameter_m?: number | null;
  base_diameter_m?: number | null;
}

export interface FastenerStressMetrics {
  pitch_mm: number;
  core_diameter_d3_mm: number;
  tensile_stress_area_mm2: number;
  bearing_area_mm2: number;
}

export interface StructuralSectionProperties {
  A_m2: number;
  Iy_m4: number;
  Iz_m4: number;
  J_m4: number;
  Zy_m3: number;
  Zz_m3: number;
  Zpy_m3: number;
  Zpz_m3: number;
  ry_m: number;
  rz_m: number;
  Iu_m4?: number;
  Iv_m4?: number;
  Iyz_m4?: number;
  principal_angle_deg?: number;
  A_net_m2?: number;
  Iy_net_m4?: number;
}

export const ISO_COARSE_PITCH_MM: Record<number, number> = {
  4: 0.7,
  5: 0.8,
  6: 1.0,
  8: 1.25,
  10: 1.5,
  12: 1.75,
  14: 2.0,
  16: 2.0,
  18: 2.5,
  20: 2.5,
  22: 2.5,
  24: 3.0,
  27: 3.0,
  30: 3.5,
  36: 4.0,
};

/** Disambiguate shared parent profiles at the variant level without mutating top-level catalog items. */
export function resolveEffectiveProfile(
  rawProfile?: string | null,
  catalogId?: string | null,
  variantId?: string | null,
): string {
  const prof = (rawProfile || "").trim().toLowerCase();
  const cid = (catalogId || "").trim().toLowerCase();
  const vid = (variantId || "").trim().toUpperCase();

  if (cid === "str_steel_peb_tapered") {
    if (vid.includes("PG") || vid.includes("PLATE")) return "plate_girder";
    if (vid.includes("CELLULAR") || vid.includes("CASTELLATED")) return "castellated_beam";
    return "tapered_peb";
  }
  if (cid === "str_steel_hollow_section") {
    if (vid.startsWith("CHS") || vid.includes("CHS")) return "chs_tube";
    if (vid.startsWith("SHS")) return "shs_tube";
    return "rhs_tube";
  }
  if (cid === "str_steel_open_section") {
    if (vid.startsWith("ISA") || vid.includes("ANGLE")) return "l_angle";
    if (vid.startsWith("ISHT") || vid.startsWith("WT") || vid.includes("TEE")) return "t_section";
    return "c_channel";
  }
  if (cid === "str_steel_purlin_spaceframe") {
    if (vid.startsWith("Z-")) return "z_purlin";
    if (vid.startsWith("MERO") || vid.includes("MERO")) return "mero_node";
    return "c_channel";
  }
  if (cid === "str_rcc_slab") {
    if (vid.includes("WAFFLE")) return "waffle_slab";
    if (vid.includes("PC-HC") || vid.includes("HOLLOW")) return "hollow_core_slab";
  }
  if (cid === "str_longspan_dome_shell" && vid.includes("DOME")) return "dome_shell";
  if (cid === "str_longspan_tensile_roof" && vid.includes("CABLE")) return "cable_stay";
  if (cid === "geo.deep.pile" && vid.includes("HELICAL")) return "helical_pile";
  if (cid === "det.cover.chair_spacer" && vid.startsWith("BLOCK")) return "cover_block";
  if (cid === "det.rebar.bent_l_u") {
    if (vid.startsWith("U")) return "u_bar";
    if (vid.includes("CRANK") || vid.startsWith("CR")) return "cranked_bar";
  }
  if (cid === "det.rebar.u_hairpin" || cid === "det.rebar.crosstie_seismic") return "u_bar";
  if (cid === "det.rebar.cranked_shear") return "cranked_bar";
  if (cid === "det.rebar.double_stirrup") return "stirrup";
  if (cid === "det.rebar.dowels_starter") return "l_bar";
  if (cid === "tw.formwork.mivan_wall_panel") return "formwork_panel";
  if (cid === "tw.scaffold.cuplock_bay") return "scaffolding_bay";
  if (cid === "tw.plant.tower_crane_shoring") {
    if (vid.includes("SHORE")) return "trench_shoring";
    if (vid.includes("BATCH")) return "batching_plant";
    return "tower_crane";
  }
  if (cid === "tr.bridge.cable_stay_pylon") return vid.includes("PYLON") ? "transport_cable_stay" : "cable_stay";
  if (cid === "tr.bridge.expansion_barrier" && vid.includes("EXP")) return "expansion_joint";
  if (cid === "tr.bridge.pier_hammerhead" && vid.includes("POT-BRG")) return "bridge_bearing";
  if (cid === "tr.aviation.apron_helipad") return "aviation_apron_slab";
  if (cid === "tr.rail.station_turnout" && vid === "PLAT-METRO-140M") return "rail_station_platform";
  if (cid === "tr.tunnel.cut_and_cover_box") return "tunnel_cut_cover_box";
  if (cid === "si.hyd.spillway_gate" && vid === "STILL-BASIN-III") return "hyd_stilling_basin";
  if (cid === "emg.shelter.blast_wall") return "blast_shield_wall";
  return prof;
}

export function resolveThreadPitchMm(diameterMm: number, pitchMm?: number | null): number {
  if (pitchMm != null && pitchMm > 0) return pitchMm;
  const keys = Object.keys(ISO_COARSE_PITCH_MM).map(Number);
  let nearestD = keys[0];
  let bestDiff = Math.abs(nearestD - diameterMm);
  for (const d of keys) {
    const diff = Math.abs(d - diameterMm);
    if (diff < bestDiff) {
      bestDiff = diff;
      nearestD = d;
    }
  }
  if (bestDiff <= 1.2) return ISO_COARSE_PITCH_MM[nearestD];
  return Math.max(0.5, Number((0.125 * diameterMm).toFixed(2)));
}

export function computeFastenerStressMetrics(geom: Pick<UniversalGeometryInputs, "diameter_mm" | "thread_pitch_mm" | "head_width_mm">): FastenerStressMetrics {
  const dMm = geom.diameter_mm ?? 16.0;
  const pMm = resolveThreadPitchMm(dMm, geom.thread_pitch_mm);
  const d3Mm = Math.max(1.0, dMm - 1.22687 * pMm);
  const asMm2 = Math.PI * 0.25 * Math.max(1.0, dMm - 0.9382 * pMm) ** 2;
  const sMm = geom.head_width_mm ?? dMm * 1.55;
  const abMm2 = Math.max(1.0, Math.PI * 0.25 * (sMm ** 2 - (dMm * 1.08) ** 2));
  return {
    pitch_mm: Number(pMm.toFixed(3)),
    core_diameter_d3_mm: Number(d3Mm.toFixed(3)),
    tensile_stress_area_mm2: Number(asMm2.toFixed(3)),
    bearing_area_mm2: Number(abMm2.toFixed(2)),
  };
}

export function polylineLengthM(pts?: [number, number, number][] | null): number {
  if (!pts || pts.length < 2) return 0;
  let total = 0;
  for (let i = 0; i < pts.length - 1; i++) {
    const [ax, ay, az] = pts[i];
    const [bx, by, bz] = pts[i + 1];
    total += Math.hypot(bx - ax, by - ay, bz - az);
  }
  return total;
}

export function polylineElbowArcLengthM(pts: [number, number, number][] | null | undefined, bendRadiusM: number): number {
  if (!pts || pts.length < 2) return 0;
  const raw = polylineLengthM(pts);
  if (bendRadiusM <= 1e-4 || pts.length < 3) return raw;
  let delta = 0;
  for (let i = 1; i < pts.length - 1; i++) {
    const v1 = [pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1], pts[i][2] - pts[i - 1][2]];
    const v2 = [pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1], pts[i + 1][2] - pts[i][2]];
    const n1 = Math.hypot(v1[0], v1[1], v1[2]);
    const n2 = Math.hypot(v2[0], v2[1], v2[2]);
    if (n1 > 1e-6 && n2 > 1e-6) {
      const cosT = Math.max(-0.9999, Math.min(0.9999, (v1[0] * v2[0] + v1[1] * v2[1] + v1[2] * v2[2]) / (n1 * n2)));
      const theta = Math.acos(cosT);
      if (theta > 0.02) {
        const rEff = Math.min(bendRadiusM, (0.45 * Math.min(n1, n2)) / Math.max(1e-4, Math.tan(theta * 0.5)));
        delta += rEff * theta - 2 * rEff * Math.tan(theta * 0.5);
      }
    }
  }
  return Math.max(0.01, raw + delta);
}

export function computeBarCutLengthM(geom: UniversalGeometryInputs): number {
  const dM = (geom.diameter_mm ?? 16.0) / 1000.0;
  const pts = geom.centerline_m;
  const profile = (geom.profile || "").toLowerCase();
  if (profile === "spiral" && (!pts || pts.length < 2)) {
    const dcM = Math.max(0.05, ((geom.outer_diameter_mm ?? geom.width_mm ?? 450.0) / 1000.0) - dM);
    const pitchM = Math.max(0.02, (geom.pitch_y_mm ?? geom.spacing_mm ?? 150.0) / 1000.0);
    const hM = Math.max(0.1, (geom.length_mm ?? geom.height_mm ?? 3000.0) / 1000.0);
    const nTurns = hM / pitchM;
    return Number((nTurns * Math.hypot(Math.PI * dcM, pitchM) + 2 * Math.PI * dcM).toFixed(4));
  }
  if (!pts || pts.length < 2) {
    const baseLen = (geom.length_mm ?? 1000.0) / 1000.0;
    const hookExt = (geom.hook_length_mm ?? 0.0) / 1000.0;
    return Math.max(0.05, Number((baseLen + hookExt).toFixed(4)));
  }
  const legSum = polylineLengthM(pts);
  if (profile === "spiral") return Math.max(0.05, Number(legSum.toFixed(4)));

  if (geom.mandrel_factor != null) {
    const rMandrel = geom.mandrel_factor * dM;
    let adjM = 0;
    for (let i = 1; i < pts.length - 1; i++) {
      const v1 = [pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1], pts[i][2] - pts[i - 1][2]];
      const v2 = [pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1], pts[i + 1][2] - pts[i][2]];
      const n1 = Math.hypot(v1[0], v1[1], v1[2]);
      const n2 = Math.hypot(v2[0], v2[1], v2[2]);
      if (n1 > 1e-6 && n2 > 1e-6) {
        const cosTurn = Math.max(-0.9999, Math.min(0.9999, (v1[0] * v2[0] + v1[1] * v2[1] + v1[2] * v2[2]) / (n1 * n2)));
        const theta = Math.acos(cosTurn);
        if (theta > 0.02) {
          const rc = rMandrel + 0.5 * dM;
          adjM += rc * theta - 2 * rc * Math.tan(theta * 0.5);
        }
      }
    }
    const hookAddM = (geom.hook_length_mm ?? 0.0) / 1000.0;
    return Math.max(0.05, Number((legSum + adjM + hookAddM).toFixed(4)));
  }

  let deductionM = 0;
  for (let i = 1; i < pts.length - 1; i++) {
    const v1 = [pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1], pts[i][2] - pts[i - 1][2]];
    const v2 = [pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1], pts[i + 1][2] - pts[i][2]];
    const n1 = Math.hypot(v1[0], v1[1], v1[2]);
    const n2 = Math.hypot(v2[0], v2[1], v2[2]);
    if (n1 > 1e-6 && n2 > 1e-6) {
      const cosTurn = Math.max(-1, Math.min(1, (v1[0] * v2[0] + v1[1] * v2[1] + v1[2] * v2[2]) / (n1 * n2)));
      const turnDeg = (Math.acos(cosTurn) * 180) / Math.PI;
      if (turnDeg >= 115) deductionM += (turnDeg / 135) * 2 * dM;
      else if (turnDeg >= 65) deductionM += (turnDeg / 90) * dM;
      else if (turnDeg >= 20) deductionM += (turnDeg / 45) * 0.5 * dM;
    }
  }
  const hookAddM = (geom.hook_length_mm ?? 0.0) / 1000.0;
  return Math.max(0.05, Number((legSum - deductionM + hookAddM).toFixed(4)));
}

export function computeStructuralSectionProperties(geom: UniversalGeometryInputs): StructuralSectionProperties {
  const profile = (geom.profile || "").toLowerCase();
  const shape = (geom.section_shape || profile).toLowerCase();

  let dM = 0.4;
  if (geom.start_depth_mm && geom.end_depth_mm) dM = ((geom.start_depth_mm + geom.end_depth_mm) * 0.5) / 1000.0;
  else if (geom.height_mm) dM = geom.height_mm / 1000.0;
  else if (geom.diameter_mm) dM = geom.diameter_mm / 1000.0;

  const bfM = (geom.flange_width_mm ?? geom.width_mm ?? 200.0) / 1000.0;
  let twM = (geom.web_thickness_mm ?? geom.wall_thickness_mm ?? geom.thickness_mm ?? Math.max(6.0, dM * 30.0)) / 1000.0;
  let tfM = (geom.flange_thickness_mm ?? geom.thickness_mm ?? Math.max(10.0, dM * 45.0)) / 1000.0;
  twM = Math.min(twM, bfM * 0.45);
  tfM = Math.min(tfM, dM * 0.4);

  const extra: Partial<StructuralSectionProperties> = {};
  let A = 0.01;
  let Iy = 1e-4;
  let Iz = 1e-4;
  let J = 1e-6;
  let zpy = 0;
  let zpz = 0;

  if (["i_section", "h_section", "tapered_peb", "plate_girder", "castellated"].some((k) => shape.includes(k))) {
    const hw = Math.max(0.02, dM - 2 * tfM);
    const r1 = geom.root_radius_mm != null ? geom.root_radius_mm / 1000.0 : 0.0;
    const aFillet = r1 > 0 ? 4 * (1 - Math.PI * 0.25) * r1 * r1 : 0;
    const k = (5 / 6 - Math.PI / 4) / (1 - Math.PI / 4);
    const iRoots = 4 * r1 ** 4 * (1 - 5 * Math.PI / 16 - (1 - Math.PI / 4) * k ** 2);
    const yFillet = 0.5 * hw - k * r1;
    const xFillet = 0.5 * twM + k * r1;
    A = 2 * bfM * tfM + hw * twM + aFillet;
    Iy = Math.max(1e-7, (bfM * dM ** 3 - (bfM - twM) * hw ** 3) / 12 + iRoots + aFillet * yFillet * yFillet);
    Iz = Math.max(1e-7, (2 * tfM * bfM ** 3 + hw * twM ** 3) / 12 + iRoots + aFillet * xFillet * xFillet);
    const alphaJ = r1 > 0 ? 1 + 0.3 * (r1 / Math.max(0.005, tfM)) : 1.0;
    J = Math.max(1e-8, ((2 * bfM * tfM ** 3 + hw * twM ** 3) / 3) * alphaJ);
    zpy = bfM * tfM * (dM - tfM) + 0.25 * twM * hw * hw;
    zpz = 0.5 * tfM * bfM * bfM + 0.25 * hw * twM * twM;
    if (shape.includes("castellated")) {
      const holeD = Math.min(hw * 0.85, (geom.web_hole_dia_mm ?? dM * 600.0) / 1000.0);
      extra.A_net_m2 = Number(Math.max(1e-4, A - holeD * twM).toFixed(7));
      extra.Iy_net_m4 = Number(Math.max(1e-7, Iy - (twM * holeD ** 3) / 12).toFixed(9));
    }
  } else if (shape.includes("z_purlin")) {
    const t = twM;
    const lip = Math.max(0.01, (geom.lip_mm ?? 20.0) / 1000.0);
    const hw = Math.max(0.02, dM - 2 * t);
    const fl = Math.max(0.02, bfM - t);
    A = (hw + 2 * fl + 2 * lip) * t;
    Iy = Math.max(
      1e-7,
      (t * hw ** 3) / 12 + 2 * fl * t * ((dM - t) * 0.5) ** 2 + 2 * ((t * lip ** 3) / 12 + lip * t * ((dM - lip) * 0.5) ** 2),
    );
    Iz = Math.max(1e-8, 2 * ((t * fl ** 3) / 12 + fl * t * ((fl + t) * 0.5) ** 2) + 2 * lip * t * (fl + t * 0.5) ** 2);
    const Iyz = 2 * (fl * t * ((fl + t) * 0.5) * ((dM - t) * 0.5) + lip * t * (fl + t * 0.5) * ((dM - lip) * 0.5));
    J = Math.max(1e-8, (A * t * t) / 3);
    extra.Iyz_m4 = Number(Iyz.toFixed(9));
    extra.principal_angle_deg = Number(((0.5 * Math.atan2(2 * Iyz, Iz - Iy) * 180) / Math.PI).toFixed(3));
    zpy = A * dM * 0.34;
    zpz = A * bfM * 0.25;
  } else if (shape.includes("c_channel") || shape.includes("purlin")) {
    const t = twM;
    const r1 = geom.root_radius_mm != null ? geom.root_radius_mm / 1000.0 : 0.0;
    const aFillet = r1 > 0 ? 2 * (1 - Math.PI * 0.25) * r1 * r1 : 0;
    const hw = Math.max(0.02, dM - 2 * t);
    A = 2 * bfM * t + hw * t + aFillet;
    Iy = Math.max(1e-7, (bfM * dM ** 3 - (bfM - t) * hw ** 3) / 12);
    const xBar = (hw * t * (t * 0.5) + 2 * bfM * t * (bfM * 0.5)) / Math.max(1e-7, A);
    Iz = Math.max(
      1e-8,
      2 * ((t * bfM ** 3) / 12 + bfM * t * (bfM * 0.5 - xBar) ** 2) + ((hw * t ** 3) / 12 + hw * t * (xBar - t * 0.5) ** 2),
    );
    J = Math.max(1e-8, ((2 * bfM + hw) * t ** 3) / 3);
    zpy = bfM * t * (dM - t) + 0.25 * t * hw * hw;
    zpz = t * bfM * bfM * 0.45;
  } else if (shape.includes("l_angle")) {
    const legB = (geom.leg_width_mm ?? geom.width_mm ?? 100.0) / 1000.0;
    const legA = (geom.height_mm ?? geom.width_mm ?? 100.0) / 1000.0;
    const t = Math.min(twM, legA * 0.45, legB * 0.45);
    const r1 = geom.root_radius_mm != null ? geom.root_radius_mm / 1000.0 : 0.0;
    const aFillet = r1 > 0 ? (1 - Math.PI * 0.25) * r1 * r1 : 0;
    A = (legA + legB - t) * t + aFillet;
    const yC = (t * legA * 0.5 * legA + (legB - t) * t * (t * 0.5)) / Math.max(1e-7, (legA + legB - t) * t);
    const xC = (t * legA * (t * 0.5) + (legB - t) * t * (t + 0.5 * (legB - t))) / Math.max(1e-7, (legA + legB - t) * t);
    Iy = Math.max(
      1e-8,
      (t * legA ** 3) / 12 + t * legA * (0.5 * legA - yC) ** 2 + ((legB - t) * t ** 3) / 12 + (legB - t) * t * (yC - 0.5 * t) ** 2,
    );
    Iz = Math.max(
      1e-8,
      (legA * t ** 3) / 12 + t * legA * (xC - 0.5 * t) ** 2 + (t * (legB - t) ** 3) / 12 + (legB - t) * t * (t + 0.5 * (legB - t) - xC) ** 2,
    );
    const Iyz = t * legA * (0.5 * t - xC) * (0.5 * legA - yC) + (legB - t) * t * (t + 0.5 * (legB - t) - xC) * (0.5 * t - yC);
    const alphaRad = 0.5 * Math.atan2(-2 * Iyz, Iy - Iz);
    const iu = 0.5 * (Iy + Iz) + Math.hypot((Iy - Iz) * 0.5, Iyz);
    const iv = Math.max(1e-9, 0.5 * (Iy + Iz) - Math.hypot((Iy - Iz) * 0.5, Iyz));
    J = Math.max(1e-9, ((legA + legB - t) * t ** 3) / 3);
    zpy = (Iy / Math.max(0.01, Math.max(yC, legA - yC))) * 1.15;
    zpz = (Iz / Math.max(0.01, Math.max(xC, legB - xC))) * 1.15;
    extra.Iu_m4 = Number(iu.toFixed(9));
    extra.Iv_m4 = Number(iv.toFixed(9));
    extra.Iyz_m4 = Number(Iyz.toFixed(9));
    extra.principal_angle_deg = Number(((alphaRad * 180) / Math.PI).toFixed(3));
  } else if (shape.includes("t_section")) {
    const hw = Math.max(0.02, dM - tfM);
    const aF = bfM * tfM;
    const aW = hw * twM;
    A = aF + aW;
    const yC = (aF * (dM - 0.5 * tfM) + aW * (0.5 * hw)) / Math.max(1e-7, A);
    Iy = Math.max(1e-7, (bfM * tfM ** 3) / 12 + aF * (dM - 0.5 * tfM - yC) ** 2 + (twM * hw ** 3) / 12 + aW * (yC - 0.5 * hw) ** 2);
    Iz = Math.max(1e-7, (tfM * bfM ** 3 + hw * twM ** 3) / 12);
    J = Math.max(1e-8, (bfM * tfM ** 3 + hw * twM ** 3) / 3);
    zpy = (Iy / Math.max(0.01, Math.max(yC, dM - yC))) * 1.18;
    zpz = 0.25 * tfM * bfM * bfM + 0.25 * hw * twM * twM;
  } else if (shape.includes("shs") || shape.includes("rhs")) {
    const b = (geom.width_mm ?? 150.0) / 1000.0;
    const h = (geom.height_mm ?? geom.width_mm ?? 150.0) / 1000.0;
    const t = Math.min((geom.wall_thickness_mm ?? geom.thickness_mm ?? 6.0) / 1000.0, b * 0.4, h * 0.4);
    const roC = geom.root_radius_mm == null ? Math.min(2 * t, b * 0.25, h * 0.25) : geom.root_radius_mm / 1000;
    const riC = Math.max(0, roC - t);
    const cornerDed = 4 * (1 - Math.PI * 0.25) * (roC ** 2 - riC ** 2);
    const bi = Math.max(0.01, b - 2 * t);
    const hi = Math.max(0.01, h - 2 * t);
    A = Math.max(1e-5, b * h - bi * hi - cornerDed);
    const corners = (depth: number, r: number) => 4 * ((depth / 2) ** 2 * (1 - Math.PI / 4) * r ** 2
      - depth * (5 / 6 - Math.PI / 4) * r ** 3 + (1 - 5 * Math.PI / 16) * r ** 4);
    Iy = (b * h ** 3 - bi * hi ** 3) / 12 - corners(h, roC) + corners(hi, riC);
    Iz = (h * b ** 3 - hi * bi ** 3) / 12 - corners(b, roC) + corners(bi, riC);
    const rcM = 0.5 * (roC + riC);
    const Am = (b - t) * (h - t) - (4 - Math.PI) * rcM * rcM;
    const pm = 2 * (b - t + (h - t)) - (8 - 2 * Math.PI) * rcM;
    J = Math.max(1e-7, (4 * Am * Am * t) / Math.max(0.04, pm));
    zpy = 0.25 * (b * h ** 2 - bi * hi ** 2) * 0.96;
    zpz = 0.25 * (h * b ** 2 - hi * bi ** 2) * 0.96;
  } else if (shape.includes("chs") || shape.includes("circular") || shape.includes("cable")) {
    const od = (geom.outer_diameter_mm ?? geom.diameter_mm ?? 168.3) / 1000.0;
    const ro = od * 0.5;
    const ri = shape.includes("chs")
      ? Math.max(0, ro - Math.min((geom.wall_thickness_mm ?? geom.thickness_mm ?? 6.0) / 1000.0, ro * 0.8))
      : geom.inner_diameter_mm
        ? (geom.inner_diameter_mm / 1000.0) * 0.5
        : 0;
    A = Math.max(1e-5, Math.PI * (ro ** 2 - ri ** 2));
    Iy = Math.max(1e-8, 0.25 * Math.PI * (ro ** 4 - ri ** 4));
    Iz = Iy;
    J = 2 * Iy;
    zpy = (4 / 3) * (ro ** 3 - ri ** 3);
    zpz = zpy;
  } else {
    const b = (geom.width_mm ?? 300.0) / 1000.0;
    const h = (geom.height_mm ?? geom.thickness_mm ?? 450.0) / 1000.0;
    A = Math.max(1e-4, b * h);
    Iy = Math.max(1e-7, (b * h ** 3) / 12);
    Iz = Math.max(1e-7, (h * b ** 3) / 12);
    const aL = Math.max(b, h);
    const bS = Math.min(b, h);
    J = Math.max(1e-7, aL * bS ** 3 * (1 / 3 - 0.21 * (bS / aL) * (1 - (bS / aL) ** 4 / 12)));
    zpy = 0.25 * b * h * h;
    zpz = 0.25 * h * b * b;
  }

  const halfD = Math.max(0.02, dM * 0.5);
  const halfB = Math.max(0.02, bfM * 0.5);
  const ry = Math.sqrt(Math.max(1e-9, Iy / Math.max(1e-7, A)));
  const rz = Math.sqrt(Math.max(1e-9, Iz / Math.max(1e-7, A)));

  return {
    A_m2: Number(A.toFixed(7)),
    Iy_m4: Number(Iy.toFixed(9)),
    Iz_m4: Number(Iz.toFixed(9)),
    J_m4: Number(J.toFixed(9)),
    Zy_m3: Number((Iy / halfD).toFixed(7)),
    Zz_m3: Number((Iz / halfB).toFixed(7)),
    Zpy_m3: Number(zpy.toFixed(7)),
    Zpz_m3: Number(zpz.toFixed(7)),
    ry_m: Number(ry.toFixed(5)),
    rz_m: Number(rz.toFixed(5)),
    ...extra,
  };
}

export function computeHardwareVolumeAndMass(
  geom: UniversalGeometryInputs,
  densityKgM3: number,
  count = 1,
): { length_m: number; area_m2: number; volume_m3: number; mass_kg: number } {
  const profile = (geom.profile || "").toLowerCase();
  const dMm = geom.diameter_mm ?? 16.0;
  const dM = dMm / 1000.0;
  const lM = (geom.length_mm ?? 50.0) / 1000.0;
  const tM = (geom.thickness_mm ?? 10.0) / 1000.0;
  const wM = (geom.width_mm ?? 100.0) / 1000.0;
  const hM = (geom.height_mm ?? 100.0) / 1000.0;

  let vol = 0;
  let area = 0;
  let length = lM;

  if (["hex_bolt", "tc_bolt", "anchor_bolt", "shear_stud", "screw", "machine_screw", "socket_screw", "anchor", "nail", "rivet"].includes(profile)) {
    const pMm = resolveThreadPitchMm(dMm, geom.thread_pitch_mm);
    const dRootM = Math.max(0.001, dMm - 0.9382 * pMm) / 1000.0;
    const lThreadM = Math.min(lM, geom.thread_length_mm ? geom.thread_length_mm / 1000.0 : lM * 0.65);
    const lGripM = Math.max(0, lM - lThreadM);
    const shankVol = Math.PI * ((dM * 0.5) ** 2 * lGripM + (dRootM * 0.5) ** 2 * lThreadM);
    const hwM = (geom.head_width_mm ?? dMm * 1.55) / 1000.0;
    const hhM = (geom.head_height_mm ?? dMm * 0.65) / 1000.0;
    let headVol: number;
    if (["socket_screw", "shear_stud", "rivet"].includes(profile)) {
      headVol = Math.PI * (hwM * 0.5) ** 2 * hhM * (profile === "socket_screw" ? 0.86 : 1.0);
    } else if (profile === "screw" && ["countersunk", "bugle"].includes((geom.head_type || "").toLowerCase())) {
      const rTop = hwM * 0.5;
      const rBot = dM * 0.5;
      headVol = ((Math.PI * hhM) / 3) * (rTop ** 2 + rTop * rBot + rBot ** 2);
    } else {
      headVol = (Math.sqrt(3) / 2) * hwM * hwM * hhM * 0.955;
    }
    vol = shankVol + headVol;
    area = Math.PI * dM * lM + 2 * (Math.sqrt(3) / 2) * hwM * hwM;
  } else if (profile === "threaded_rod") {
    const pMm = resolveThreadPitchMm(dMm, geom.thread_pitch_mm);
    const dEffM = Math.max(0.001, dMm - 0.9382 * pMm) / 1000.0;
    vol = Math.PI * (dEffM * 0.5) ** 2 * lM;
    area = Math.PI * dM * lM;
  } else if (["hex_nut", "lock_nut", "channel_nut", "nut"].includes(profile)) {
    const hwM = (geom.head_width_mm ?? dMm * 1.55) / 1000.0;
    const mhM = (geom.nut_height_mm ?? dMm * 0.85) / 1000.0;
    const rBore = dM * 0.5;
    const hexArea = (Math.sqrt(3) / 2) * hwM * hwM;
    const boreArea = Math.PI * rBore * rBore;
    vol = Math.max(1e-8, (hexArea * 0.945 - boreArea) * mhM);
    area = 2 * Math.max(1e-6, hexArea - boreArea);
    length = mhM;
  } else if (["washer", "flat_washer", "lock_washer", "sealing_washer", "gasket", "seal"].includes(profile)) {
    const odM = (geom.outer_diameter_mm ?? dMm * 1.95) / 1000.0;
    const idM = (geom.inner_diameter_mm != null ? geom.inner_diameter_mm : dMm * 1.05) / 1000.0;
    const thkM = (geom.thickness_mm ?? 3.0) / 1000.0;
    const ringArea = Math.max(1e-7, Math.PI * ((odM * 0.5) ** 2 - (idM * 0.5) ** 2));
    if (profile === "lock_washer") {
      const dMean = 0.5 * (odM + idM);
      const coilFac = Math.hypot(Math.PI * dMean, thkM) / Math.max(1e-5, Math.PI * dMean);
      vol = ringArea * thkM * 0.94 * coilFac;
    } else {
      vol = ringArea * thkM;
    }
    area = 2 * ringArea;
    length = thkM;
  } else if (["steel_plate", "plate", "gusset_plate", "shim_pack"].includes(profile)) {
    const plateArea = wM * hM;
    let holeArea = 0;
    if (geom.hole_dia_mm && geom.hole_rows && geom.hole_cols) {
      const hdM = geom.hole_dia_mm / 1000.0;
      holeArea = geom.hole_rows * geom.hole_cols * Math.PI * (hdM * 0.5) ** 2;
    }
    const netArea = Math.max(plateArea * 0.2, plateArea - holeArea);
    vol = netArea * tM;
    area = 2 * netArea;
    length = Math.max(wM, hM);
  } else if (["unistrut_channel", "channel", "clamp"].includes(profile)) {
    const thkM = (geom.thickness_mm ?? 2.5) / 1000.0;
    const lipM = profile === "unistrut_channel" ? 0.008 : 0.0;
    const perim = Math.max(0.02, wM + 2 * hM + 2 * lipM);
    const slotFactor = profile === "unistrut_channel" ? 0.88 : 1.0;
    vol = perim * thkM * lM * slotFactor;
    area = perim * lM;
    length = lM;
  } else if (["rebar_bar", "l_bar", "u_bar", "cranked_bar", "stirrup", "spiral", "dowel"].includes(profile)) {
    const cutLenM = computeBarCutLengthM(geom);
    const rBar = dM * 0.5;
    vol = Math.PI * rBar * rBar * cutLenM;
    area = Math.PI * dM * cutLenM;
    length = cutLenM;
  } else if (profile === "wwf_mesh") {
    const pitchX = Math.max(0.05, (geom.pitch_x_mm ?? geom.spacing_mm ?? 150.0) / 1000.0);
    const pitchY = Math.max(0.05, (geom.pitch_y_mm ?? geom.spacing_mm ?? 150.0) / 1000.0);
    const nx = Math.max(2, Math.round(wM / pitchX) + 1);
    const ny = Math.max(2, Math.round(hM / pitchY) + 1);
    const totalWireLen = nx * hM + ny * wM;
    const rBar = dM * 0.5;
    vol = Math.PI * rBar * rBar * totalWireLen;
    area = wM * hM;
    length = totalWireLen;
  } else if (profile === "pt_tendon") {
    const tendonLen = geom.centerline_m && geom.centerline_m.length >= 2 ? polylineLengthM(geom.centerline_m) : lM;
    const nStrands = geom.strand_count ?? 12;
    const strandArea = 0.785 * Math.PI * (dM * 0.5) ** 2;
    vol = strandArea * nStrands * tendonLen;
    area = Math.PI * dM * tendonLen * nStrands;
    length = tendonLen;
  } else if (profile === "pt_duct" || profile === "sleeve_blockout") {
    const ductLen = geom.centerline_m && geom.centerline_m.length >= 2 ? polylineLengthM(geom.centerline_m) : lM;
    const wallM = Math.max(0.0015, (geom.thickness_mm ?? 2.0) / 1000.0);
    const perim =
      geom.width_mm && geom.height_mm
        ? 2 * (geom.width_mm / 1000.0 + geom.height_mm / 1000.0)
        : Math.PI * ((geom.outer_diameter_mm ?? geom.diameter_mm ?? 75.0) / 1000.0);
    vol = perim * wallM * ductLen;
    area = perim * ductLen;
    length = ductLen;
  } else if (["coupler", "pt_anchorage", "waterstop", "joint_filler", "precast_embed", "bar_chair", "cover_block"].includes(profile)) {
    if (profile === "coupler") {
      const odM = (geom.outer_diameter_mm ?? dMm * 1.45) / 1000.0;
      vol = Math.max(1e-7, Math.PI * ((odM * 0.5) ** 2 - (dM * 0.5) ** 2) * lM);
      area = Math.PI * odM * lM;
      length = lM;
    } else if (profile === "waterstop" || profile === "joint_filler") {
      const extLen = geom.centerline_m && geom.centerline_m.length >= 2 ? polylineLengthM(geom.centerline_m) : Math.max(wM, lM);
      vol = Math.max(1e-6, wM * tM * extLen);
      area = extLen * wM;
      length = extLen;
    } else {
      vol = Math.max(1e-6, wM * hM * tM);
      area = 2 * (wM * hM + wM * tM + hM * tM);
      length = Math.max(wM, hM, lM);
    }
  } else if (profile === "sloped_footing") {
    const a1 = wM * hM;
    const twM = geom.top_width_mm ? geom.top_width_mm / 1000.0 : wM * 0.45;
    const thM = geom.top_height_mm ? geom.top_height_mm / 1000.0 : hM * 0.45;
    const a2 = twM * thM;
    vol = Math.max(1e-5, (tM / 3) * (a1 + a2 + Math.sqrt(a1 * a2)));
    area = a1;
    length = Math.max(wM, hM);
  } else if (profile === "ring_foundation") {
    const odM = (geom.outer_diameter_mm ?? 6000.0) / 1000.0;
    const idM = (geom.inner_diameter_mm ?? 3600.0) / 1000.0;
    const ringA = Math.max(0.05, Math.PI * ((odM * 0.5) ** 2 - (idM * 0.5) ** 2));
    vol = ringA * tM;
    area = ringA;
    length = odM;
  } else if (["pile", "helical_pile", "micropile", "caisson", "borehole"].includes(profile)) {
    const shaftVol = Math.max(1e-4, Math.PI * (dM * 0.5) ** 2 * lM);
    if (profile === "helical_pile") {
      const bladeD = dM * 2.4;
      vol = shaftVol + 2 * Math.PI * ((bladeD * 0.5) ** 2 - (dM * 0.5) ** 2) * 0.016;
    } else if (profile === "caisson" && geom.inner_diameter_mm != null && geom.outer_diameter_mm != null) {
      const roC = geom.outer_diameter_mm / 2000.0;
      const riC = Math.min(roC * 0.9, geom.inner_diameter_mm / 2000.0);
      vol = Math.max(1e-4, Math.PI * (roC ** 2 - riC ** 2) * lM);
    } else {
      vol = shaftVol;
    }
    area = Math.PI * dM * lM;
    length = lM;
  } else if (profile === "sheet_pile_wall") {
    const wallT = (geom.wall_thickness_mm ?? 12.5) / 1000.0;
    const runLen = Math.max(0.5, lM);
    const wallH = Math.max(0.5, hM);
    vol = Math.max(1e-4, 1.38 * wallT * runLen * wallH);
    area = 1.38 * runLen * wallH;
    length = runLen;
  } else if (["terrain_surface", "soil_stratum", "excavation_cut", "water_table"].includes(profile)) {
    vol =
      geom.cut_volume_m3 && geom.cut_volume_m3 > 0
        ? geom.cut_volume_m3
        : geom.fill_volume_m3 && geom.fill_volume_m3 > 0
          ? geom.fill_volume_m3
          : Math.max(1e-4, wM * hM * tM);
    area = Math.max(0.01, wM * hM);
    length = Math.max(wM, hM);
  } else if (
    [
      "i_section",
      "h_section",
      "c_channel",
      "l_angle",
      "t_section",
      "z_purlin",
      "shs_tube",
      "rhs_tube",
      "chs_tube",
      "tapered_peb",
      "plate_girder",
      "castellated_beam",
      "rcc_column",
      "rcc_beam",
      "glulam_member",
      "cable_stay",
    ].includes(profile)
  ) {
    const memLen =
      geom.start_pt_m && geom.end_pt_m
        ? Math.hypot(geom.end_pt_m[0] - geom.start_pt_m[0], geom.end_pt_m[1] - geom.start_pt_m[1], geom.end_pt_m[2] - geom.start_pt_m[2])
        : lM;
    const props = computeStructuralSectionProperties(geom);
    if (profile === "castellated_beam") {
      const twM = (geom.web_thickness_mm ?? geom.thickness_mm ?? 8.0) / 1000.0;
      const hdM = (geom.web_hole_dia_mm ?? (geom.height_mm ?? 400.0) * 0.58) / 1000.0;
      const pitchM = Math.max(hdM * 1.25, (geom.opening_pitch_mm ?? hdM * 1350.0) / 1000.0);
      const nHoles = Math.max(1, Math.floor(memLen / pitchM));
      const holeVol = nHoles * (Math.sqrt(3) * 0.5 * (hdM * 0.577) ** 2 * 3) * twM;
      vol = Math.max(1e-5, props.A_m2 * memLen - holeVol);
    } else {
      vol = Math.max(1e-5, props.A_m2 * memLen);
    }
    area = props.A_m2;
    length = memLen;
  } else if (["rcc_slab", "waffle_slab", "hollow_core_slab", "clt_panel", "dome_shell", "hypar_shell", "tensile_membrane"].includes(profile)) {
    if (geom.shell_grid && geom.shell_grid.length >= 2 && geom.shell_grid[0].length >= 2) {
      let surfA = 0;
      const g = geom.shell_grid;
      for (let ri = 0; ri < g.length - 1; ri++) {
        for (let ci = 0; ci < g[ri].length - 1; ci++) {
          const p00 = g[ri][ci];
          const p10 = g[ri + 1][ci];
          const p01 = g[ri][ci + 1];
          const u = [p10[0] - p00[0], p10[1] - p00[1], p10[2] - p00[2]];
          const v = [p01[0] - p00[0], p01[1] - p00[1], p01[2] - p00[2]];
          surfA += Math.hypot(u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]);
        }
      }
      area = Math.max(0.1, surfA);
    } else {
      area = Math.max(0.05, wM * hM);
    }
    if (profile === "hollow_core_slab") {
      const nVoids = Math.max(2, Math.floor(wM / Math.max(0.18, tM * 0.85)));
      const voidD = Math.min(tM * 0.68, wM / (nVoids * 1.4));
      const voidVol = nVoids * Math.PI * (voidD * 0.5) ** 2 * Math.max(hM, lM);
      vol = Math.max(1e-5, area * tM - voidVol);
    } else if (profile === "waffle_slab") {
      const topT = Math.min(tM * 0.45, 0.1);
      const ribH = Math.max(0.05, tM - topT);
      const pitchW = Math.max(0.4, (geom.pitch_x_mm ?? 900.0) / 1000.0);
      const ribW = Math.min(pitchW * 0.28, 0.15);
      const cofferAreaFrac = ((pitchW - ribW) / pitchW) ** 2;
      vol = Math.max(1e-5, area * (topT + ribH * (1 - cofferAreaFrac)));
    } else {
      vol = Math.max(1e-5, area * tM);
    }
    length = Math.max(wM, hM);
  } else if (profile === "mero_node") {
    const rM = ((geom.outer_diameter_mm ?? geom.diameter_mm ?? 180.0) / 1000.0) * 0.5;
    vol = Math.max(1e-5, (4 / 3) * Math.PI * rM ** 3);
    area = 4 * Math.PI * rM ** 2;
    length = rM * 2;
  } else if (["masonry_wall", "drywall_partition", "curtain_wall", "cladding_panel", "louver_screen"].includes(profile)) {
    const wallLenM = geom.length_mm ? lM : wM;
    const grossA = Math.max(0.05, wallLenM * hM);
    const deductA = (geom.hosted_openings ?? []).reduce((s, op) => s + Math.max(0, Number(op.width_m ?? 0) * Number(op.height_m ?? 0)), 0);
    const netA = geom.net_area_m2 ?? Math.max(0.05, grossA - deductA);
    let effThk = tM;
    if (geom.wall_layers?.length) {
      const lySum = geom.wall_layers.reduce((s, ly) => s + Number(ly.thickness_mm ?? 0), 0) / 1000.0;
      if (lySum > 0.005) effThk = lySum;
    }
    const fill = profile === "curtain_wall" ? 0.28 : profile === "louver_screen" ? 0.35 : 1.0;
    vol = Math.max(1e-4, netA * effThk * fill);
    area = netA;
    length = wallLenM;
  } else if (profile === "door_assembly" || profile === "window_assembly") {
    const opW = geom.opening_width_m ?? wM;
    const opH = geom.opening_height_m ?? hM;
    area = Math.max(0.05, opW * opH);
    vol = Math.max(1e-4, area * tM * 0.35);
    length = opW;
  } else if (["roof_assembly", "floor_finish", "ceiling_grid", "ada_ramp"].includes(profile)) {
    const pitchRad = ((geom.roof_pitch_deg ?? 0) * Math.PI) / 180;
    const slopeFac = pitchRad > 0 ? 1 / Math.max(0.5, Math.cos(pitchRad)) : 1;
    area = Math.max(0.05, wM * (geom.length_mm ? lM : hM) * slopeFac);
    const fillFac = profile === "ceiling_grid" ? 0.25 : 1.0;
    vol = Math.max(1e-4, area * tM * fillFac);
    length = Math.max(wM, lM);
  } else if (["railing_guard", "elevator_system", "escalator_system", "fitout_module", "bmu_maintenance"].includes(profile)) {
    const spanLen = Math.max(wM, lM);
    if (profile === "railing_guard") {
      area = spanLen * hM;
      vol = Math.max(1e-4, spanLen * hM * tM * 0.22);
    } else {
      area = Math.max(0.1, wM * (geom.height_mm ? hM : lM));
      vol = Math.max(1e-3, wM * hM * tM * 0.45);
    }
    length = spanLen;
  } else if (profile === "mep_duct_rect") {
    const dwM = (geom.duct_width_mm ?? geom.width_mm ?? 500.0) / 1000.0;
    const dhM = (geom.duct_height_mm ?? geom.height_mm ?? 300.0) / 1000.0;
    const bendR = geom.elbow_radius_mm ? geom.elbow_radius_mm / 1000.0 : Math.max(0.15, dwM * 0.75);
    const runLen = geom.centerline_m && geom.centerline_m.length >= 2 ? polylineElbowArcLengthM(geom.centerline_m, bendR) : lM;
    const gaugeM = (geom.wall_thickness_mm ?? geom.thickness_mm ?? 1.0) / 1000.0;
    const perim = 2 * (dwM + dhM);
    area = perim * runLen;
    vol = Math.max(1e-5, perim * gaugeM * runLen);
    length = runLen;
  } else if (profile === "mep_duct_round" || profile === "mep_pipe") {
    const odM = (geom.nominal_dia_mm ?? geom.outer_diameter_mm ?? geom.diameter_mm ?? 100.0) / 1000.0;
    const bendR = geom.elbow_radius_mm ? geom.elbow_radius_mm / 1000.0 : Math.max(0.08, odM * 1.5);
    const runLen = geom.centerline_m && geom.centerline_m.length >= 2 ? polylineElbowArcLengthM(geom.centerline_m, bendR) : lM;
    const wtM = Math.min(odM * 0.4, (geom.wall_thickness_mm ?? geom.thickness_mm ?? 3.5) / 1000.0);
    const ro = odM * 0.5;
    const ri = Math.max(0, ro - wtM);
    const nFlanges = geom.flange_count ?? 0;
    const flangeVol = nFlanges * Math.PI * ((ro * 1.65) ** 2 - ro ** 2) * Math.max(0.014, wtM * 3);
    vol = Math.max(1e-5, Math.PI * (ro ** 2 - ri ** 2) * runLen + flangeVol);
    area = Math.PI * odM * runLen;
    length = runLen;
  } else if (profile === "mep_cable_tray") {
    const runLen = geom.centerline_m && geom.centerline_m.length >= 2 ? polylineLengthM(geom.centerline_m) : lM;
    const twM = (geom.width_mm ?? 300.0) / 1000.0;
    const thM = (geom.height_mm ?? 75.0) / 1000.0;
    const gtM = (geom.wall_thickness_mm ?? geom.thickness_mm ?? 2.0) / 1000.0;
    area = twM * runLen;
    vol = Math.max(1e-5, (twM + 2 * thM) * gtM * runLen);
    length = runLen;
  } else if (profile === "mep_equipment" || profile === "mep_terminal") {
    const fillF = profile === "mep_equipment" ? 0.45 : 0.35;
    vol = Math.max(1e-5, wM * hM * tM * fillF);
    area = 2 * (wM * hM + wM * tM + hM * tM);
    length = Math.max(wM, lM);
  } else if (profile === "transport_deck_span" || profile === "transport_pavement_segment") {
    const spanLen =
      geom.chainage_end_m != null && geom.chainage_start_m != null
        ? Math.abs(geom.chainage_end_m - geom.chainage_start_m)
        : geom.centerline_m && geom.centerline_m.length >= 2
          ? polylineLengthM(geom.centerline_m)
          : Math.max(wM, lM);
    const deckW = (geom.width_mm ?? 12000.0) / 1000.0;
    const effD = geom.layer_thicknesses_m?.length
      ? geom.layer_thicknesses_m.reduce((acc, v) => acc + Math.max(0, Number(v)), 0)
      : (geom.height_mm ?? geom.thickness_mm ?? 350.0) / 1000.0;
    const fillF = profile === "transport_deck_span" ? 0.48 : 1.0;
    area = Math.max(0.1, deckW * Math.max(0.5, spanLen));
    vol = Math.max(1e-4, area * Math.max(0.02, effD) * fillF);
    length = spanLen;
  } else if (profile === "transport_tunnel_ring") {
    const odM = geom.tunnel_outer_diameter_m ?? (geom.outer_diameter_mm ?? 6400.0) / 1000.0;
    const ltM = geom.lining_thickness_m ?? (geom.wall_thickness_mm ?? 350.0) / 1000.0;
    const ringLen = (geom.length_mm ?? 1500.0) / 1000.0;
    const ro = odM * 0.5;
    const ri = Math.max(0.2, ro - ltM);
    const ringA = Math.max(0.05, Math.PI * (ro ** 2 - ri ** 2));
    vol = Math.max(1e-4, ringA * ringLen);
    area = Math.PI * odM * ringLen;
    length = ringLen;
  } else if (profile === "transport_rail_segment" || profile === "transport_barrier") {
    const runLen =
      geom.chainage_end_m != null && geom.chainage_start_m != null
        ? Math.abs(geom.chainage_end_m - geom.chainage_start_m)
        : geom.centerline_m && geom.centerline_m.length >= 2
          ? polylineLengthM(geom.centerline_m)
          : lM;
    const secA = profile === "transport_rail_segment" ? 0.00768 * 2 : Math.max(0.02, wM * hM * 0.68);
    vol = Math.max(1e-4, secA * Math.max(0.5, runLen));
    area = Math.max(0.05, wM * Math.max(0.5, runLen));
    length = runLen;
  } else if (profile === "transport_mast" || profile === "transport_cable_stay") {
    const memLen =
      geom.start_pt_m && geom.end_pt_m
        ? Math.hypot(geom.end_pt_m[0] - geom.start_pt_m[0], geom.end_pt_m[1] - geom.start_pt_m[1], geom.end_pt_m[2] - geom.start_pt_m[2])
        : Math.max(hM, lM);
    const secA =
      profile === "transport_cable_stay" ? Math.PI * (((geom.diameter_mm ?? 120.0) / 1000.0) * 0.5) ** 2 * 0.72 : Math.max(0.004, wM * tM * 0.38);
    vol = Math.max(1e-4, secA * Math.max(0.5, memLen));
    area = Math.max(0.05, memLen * wM);
    length = memLen;
  } else if (profile === "hyd_dam_monolith") {
    const bTop = geom.crest_width_m ?? Math.min(wM, 4.0);
    const bBot = Math.max(bTop, tM, wM);
    const damH = Math.max(1.0, hM);
    const damLen = Math.max(1.0, lM);
    vol = Math.max(1e-3, 0.5 * (bTop + bBot) * damH * damLen);
    area = damLen * bBot;
    length = damLen;
  } else if (profile === "hyd_canal_lining" || profile === "mar_breakwater_armor") {
    const bAvg = Math.max(0.5, wM);
    const damH = Math.max(0.3, hM);
    const runLen = Math.max(0.5, lM);
    const fillF = profile === "mar_breakwater_armor" ? 0.62 : 1.0;
    vol = Math.max(1e-4, bAvg * damH * runLen * fillF);
    area = bAvg * runLen;
    length = runLen;
  } else if (profile === "hyd_penstock") {
    const odM = (geom.outer_diameter_mm ?? geom.diameter_mm ?? 2400.0) / 1000.0;
    const wtM = geom.shell_thickness_m ?? (geom.wall_thickness_mm ?? 24.0) / 1000.0;
    const ro = odM * 0.5;
    const ri = Math.max(0.1, ro - wtM);
    vol = Math.max(1e-4, Math.PI * (ro ** 2 - ri ** 2) * lM);
    area = Math.PI * odM * lM;
    length = lM;
  } else if (["wat_tank_shell", "ind_silo_cooling_tower", "eng_wind_tower"].includes(profile)) {
    const dBot = geom.base_diameter_m ?? geom.tank_diameter_m ?? (geom.outer_diameter_mm ?? 12000.0) / 1000.0;
    const dTop = geom.top_diameter_m ?? dBot;
    const stM = geom.shell_thickness_m ?? (geom.wall_thickness_mm ?? 250.0) / 1000.0;
    const twrH = geom.tower_height_m ?? hM;
    if (profile === "ind_silo_cooling_tower" && dBot > dTop * 1.15) {
      const rT = dTop * 0.5;
      const rB = dBot * 0.5;
      const zT = twrH * 0.72;
      const bParam = zT / Math.sqrt(Math.max(0.08, (rB / Math.max(0.5, rT)) ** 2 - 1));
      const nSeg = 12;
      const dz = twrH / nSeg;
      vol = 0;
      area = 0;
      for (let si = 0; si < nSeg; si++) {
        const zm = (si + 0.5) * dz;
        const u = (zm - zT) / Math.max(0.1, bParam);
        const rm = rT * Math.sqrt(1 + u * u);
        const drdz = (rT * u) / Math.max(0.1, bParam * Math.sqrt(1 + u * u));
        const ds = Math.sqrt(1 + drdz * drdz) * dz;
        vol += Math.PI * Math.max(0.05, 2 * rm * stM - stM * stM) * ds;
        area += 2 * Math.PI * rm * ds;
      }
    } else {
      const rb = dBot * 0.5;
      const rt = dTop * 0.5;
      const riB = Math.max(0.1, rb - stM);
      const riT = Math.max(0.1, rt - stM);
      vol = Math.max(1e-3, ((Math.PI * twrH) / 3) * (rb ** 2 + rb * rt + rt ** 2 - (riB ** 2 + riB * riT + riT ** 2)));
      area = Math.PI * (rb + rt) * Math.hypot(twrH, rb - rt);
    }
    length = twrH;
  } else if (profile === "eng_lattice_pylon" || profile === "eng_solar_array") {
    const twrH = geom.tower_height_m ?? hM;
    const fillF = profile === "eng_lattice_pylon" ? 0.08 : 0.12;
    vol = Math.max(1e-4, wM * tM * Math.max(twrH, lM) * fillF);
    area = Math.max(0.1, wM * lM);
    length = Math.max(twrH, lM);
  } else {
    vol = Math.max(1e-7, wM * hM * tM);
    area = 2 * (wM * hM + wM * tM + hM * tM);
  }

  const totalVol = Number((vol * count).toFixed(8));
  const totalMass = Number((totalVol * densityKgM3).toFixed(6));
  return {
    length_m: Number(length.toFixed(4)),
    area_m2: Number((area * count).toFixed(6)),
    volume_m3: totalVol,
    mass_kg: totalMass,
  };
}
