export type {
  FastenerStressMetrics,
  StructuralSectionProperties,
  UniversalGeometryInputs,
} from "./universal-math";
export {
  ISO_COARSE_PITCH_MM,
  computeBarCutLengthM,
  computeFastenerStressMetrics,
  computeHardwareVolumeAndMass,
  computeStructuralSectionProperties,
  polylineElbowArcLengthM,
  polylineLengthM,
  resolveEffectiveProfile,
  resolveThreadPitchMm,
} from "./universal-math";

export type DimensionSource = "standard_catalog" | "manufacturer" | "custom";

export type FreeformOpLiteral =
  | "freeform_loft"
  | "freeform_revolve"
  | "freeform_sweep"
  | "freeform_shell"
  | "freeform_boolean";

export interface FreeformBooleanShapeSpec {
  kind: "box" | "cylinder" | "twisted_tower" | "mesh";
  center_m?: [number, number, number];
  size_m?: [number, number, number] | null;
  radius_m?: number | null;
  height_m?: number | null;
  width_m?: number | null;
  depth_m?: number | null;
  total_twist_deg?: number | null;
  taper_ratio?: number | null;
  storeys?: number | null;
  vertices_m?: [number, number, number][] | null;
  faces?: [number, number, number][] | null;
}

export interface FreeformRecipeSpec {
  operation: FreeformOpLiteral;
  // Loft
  profiles_xy_or_xyz_m?: number[][][] | null;
  heights_m?: number[] | null;
  ruled?: boolean;
  closed?: boolean;
  // Revolve
  profile_rz_m?: number[][] | null;
  angle_deg?: number;
  axis?: "x" | "y" | "z";
  segments?: number;
  // Sweep
  section_xy_m?: number[][] | null;
  spine_points_m?: [number, number, number][] | null;
  twist_deg?: number;
  // Shell
  shell_grid_m?: [number, number, number][][] | null;
  shell_thickness_mm?: number | null;
  // Boolean
  boolean_op?: "union" | "difference" | "intersection" | null;
  shape_a?: FreeformBooleanShapeSpec | null;
  shape_b?: FreeformBooleanShapeSpec | null;
}

export type UniversalMaterialFamily =
  | "steel"
  | "concrete"
  | "timber"
  | "polymer"
  | "elastomer"
  | "masonry"
  | "composite"
  | "rebar"
  | "asphalt"
  | "earthwork"
  | "glazing"
  | "envelope";

export interface UniversalSnapPoint {
  id: string;
  label: string;
  role: string;
  local_m: [number, number, number];
  normal_local: [number, number, number];
  interface_type: string;
}

export interface UniversalConnectionConstraint {
  constraint_type: "mate_plane" | "bolt_hole" | "host_face" | "array_member";
  target_component_id: string;
  target_snap_id?: string | null;
  local_snap_id?: string | null;
  offset_m: [number, number, number];
}

export interface UniversalComponentData {
  cad?: {
    version: string;
    hash: string;
    profile: string;
    bounds_m: number[];
    centroid_m: [number, number, number];
    volume_m3: number;
    surface_area_m2: number;
    length_m: number | null;
    section: { area_m2: number; iy_m4: number; iz_m4: number; iyz_m4: number } | null;
    method: string;
    source: string;
    assumptions: string[];
    anchors: Record<string, [number, number, number]>;
  } | null;
  identity: {
    component_id: string;
    catalog_id: string;
    family: string;
    variant: string;
    revision: number;
  };
  geometry: {
    profile: string;
    diameter_mm?: number | null;
    length_mm?: number | null;
    thickness_mm?: number | null;
    width_mm?: number | null;
    height_mm?: number | null;
    thread_pitch_mm?: number | null;
    head_type?: string | null;
    drive_type?: string | null;
    head_width_mm?: number | null;
    head_height_mm?: number | null;
    thread_length_mm?: number | null;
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
    shape_standard?: string | null;
    schedule_dimensions_mm?: Record<string, number> | null;
    bend_events?: Record<string, unknown>[] | null;
    bar_mark?: string | null;
    cover_m?: number | null;
    cover_by_face_mm?: Record<string, number> | null;
    cover_reference_surface?: string | null;
    bend_radius_mm?: number | null;
    mandrel_factor?: number | null;
    hook_angle_deg?: number | null;
    hook_length_mm?: number | null;
    spacing_mm?: number | null;
    bundle_count?: number | null;
    bundle_group_id?: string | null;
    zone_tag?: string | null;
    lap_length_mm?: number | null;
    development_length_mm?: number | null;
    splice_type?: string | null;
    coupler_class?: string | null;
    assembly_order?: number | null;
    fabrication_tolerance_mm?: number | null;
    placement_tolerance_mm?: number | null;
    code_profile_id?: string | null;
    strand_count?: number | null;
    duct_profile?: string | null;
    override_approved?: boolean;
    crs?: string | null;
    vertical_datum?: string | null;
    elevation_grid?: number[][] | null;
    grid_spacing_m?: number | null;
    groundwater_elev_m?: number | null;
    stratum_soil_type?: string | null;
    embedment_m?: number | null;
    cut_volume_m3?: number | null;
    fill_volume_m3?: number | null;
    top_width_mm?: number | null;
    top_height_mm?: number | null;
    stem_thickness_mm?: number | null;
    terrain_anchored?: boolean;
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
    bolt_count?: number | null;
    weld_leg_mm?: number | null;
    end_release_i?: "fixed" | "pinned" | "moment_released" | null;
    end_release_j?: "fixed" | "pinned" | "moment_released" | null;
    support_restraint?: "none" | "fixed" | "pinned" | "roller" | null;
    analytical_node_i?: number | null;
    analytical_node_j?: number | null;
    load_udl_kn_m?: number | null;
    shell_grid?: [number, number, number][][] | null;
    mesh_indices?: [number, number, number][] | null;
    wall_layers?: Array<Record<string, unknown>> | null;
    hosted_openings?: Array<Record<string, unknown>> | null;
    sill_height_m?: number | null;
    opening_width_m?: number | null;
    opening_height_m?: number | null;
    wall_offset_m?: number | null;
    net_area_m2?: number | null;
    room_name?: string | null;
    room_zone?: string | null;
    floor_index?: number | null;
    mullion_spacing_m?: number | null;
    transom_spacing_m?: number | null;
    clearance_envelope_m?: [number, number, number] | null;
    pit_depth_m?: number | null;
    headroom_m?: number | null;
    roof_pitch_deg?: number | null;
    system_id?: string | null;
    service_discipline?: "HVAC" | "Electrical" | "Plumbing" | "Fire" | "Smart" | null;
    ports?: Array<Record<string, unknown>> | null;
    route_slope_pct?: number | null;
    duct_width_mm?: number | null;
    duct_height_mm?: number | null;
    nominal_dia_mm?: number | null;
    insulation_mm?: number | null;
    flow_rate?: number | null;
    flow_rate_unit?: string | null;
    velocity_ms?: number | null;
    pressure_drop_pa_m?: number | null;
    voltage_v?: number | null;
    current_a?: number | null;
    voltage_drop_pct?: number | null;
    maintenance_clearance_m?: [number, number, number] | null;
    chainage_start_m?: number | null;
    chainage_end_m?: number | null;
    station_m?: number | null;
    superelevation_pct?: number | null;
    grade_pct?: number | null;
    curve_radius_m?: number | null;
    tunnel_outer_diameter_m?: number | null;
    lining_thickness_m?: number | null;
    track_gauge_m?: number | null;
    vertical_clearance_m?: number | null;
    layer_thicknesses_m?: number[] | null;
    crest_elevation_m?: number | null;
    water_level_m?: number | null;
    hydraulic_head_m?: number | null;
    discharge_m3_s?: number | null;
    crest_width_m?: number | null;
    upstream_slope_hv?: number | null;
    downstream_slope_hv?: number | null;
    armor_unit_type?: string | null;
    tank_diameter_m?: number | null;
    shell_thickness_m?: number | null;
    tower_height_m?: number | null;
    top_diameter_m?: number | null;
    base_diameter_m?: number | null;
    crane_capacity_kn?: number | null;
    rated_mw?: number | null;
    freeform_recipe?: FreeformRecipeSpec | null;
    dimension_source: DimensionSource;
    modified_from_variant?: string | null;
    custom_note?: string | null;
  };
  material: {
    material_id: string;
    family: UniversalMaterialFamily;
    grade: string;
    standard: string;
    density_kg_m3: number;
    finish: string;
  };
  placement: {
    position_m: [number, number, number];
    rotation_deg: [number, number, number];
    scale: [number, number, number];
    local_axes: Record<string, [number, number, number]>;
    snap_points: UniversalSnapPoint[];
  };
  connections: {
    attachment_points: string[];
    host_component_id?: string | null;
    compatible_interfaces: string[];
    constraints: UniversalConnectionConstraint[];
  };
  engineering: {
    yield_strength_mpa?: number | null;
    tensile_strength_mpa?: number | null;
    proof_load_kn?: number | null;
    shear_capacity_kn?: number | null;
    standards: string[];
    source_type: DimensionSource;
    evidence: string;
    engineering_status: string;
    override_approved?: boolean;
    conflict_reason?: string | null;
    missing_evidence?: string[];
  };
  quantities: {
    count: number;
    length_m: number;
    area_m2: number;
    volume_m3: number;
    surface_area_m2?: number;
    mass_kg: number;
    unit: string;
    included: boolean;
  };
  bim: {
    ifc_entity: string;
    ifc_predefined_type?: string | null;
    properties: Record<string, unknown>;
    requested_lod: number;
    achieved_lod: number;
    uniformat_code?: string | null;
    uniclass_code?: string | null;
    render_resolution?: "simplified" | "standard" | "detailed";
    lod_tbd_requirement?: string | null;
    lod_tbd_source?: string | null;
    verified_accuracy_mm?: number | null;
    measurement_source?: string | null;
  };
  visualization: {
    appearance: {
      color: string;
      roughness: number;
      metalness: number;
      finish?: string;
    };
    simplified_proxy: Record<string, unknown>;
    xray_layer: {
      structural_tier: string;
      layer_group: string;
    };
    detail_zoom_threshold_m: number;
  };
  construction: {
    installation_stage: string;
    assembly_id?: string | null;
    assembly_role?: string | null;
    parent_id?: string | null;
    is_temporary?: boolean;
    install_day?: number | null;
    duration_days?: number | null;
    removal_day?: number | null;
    predecessor_ids?: string[];
  };
}
