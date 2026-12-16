"use client";

import { useState } from "react";
import { api, formatApiErrorMessage } from "@/lib/api";
import { useProjectStore, type ComponentUtilizationEntry } from "@/stores/projectStore";

interface CodeCheckItem {
  id: string;
  check: string;
  codeClause: string;
  governingCombo: string;
  formula: string;
  substitution: string;
  demand: string;
  capacity: string;
  utilization: number;
  status: "PASS" | "WARNING" | "FAIL";
  provenance: string;
}

interface EngineeringAuditResponse {
  projectId: number;
  revisionId: number;
  revisionNumber: number;
  documentSha256: string;
  archetype: string;
  overallStatus: "PASS" | "WARNING" | "FAIL";
  maxUtilization: number;
  designBasis: {
    designCode: string;
    codeSuite: string;
    concreteGrade: string;
    rebarGrade: string;
    steelGrade: string;
    seismicZone: string;
    basicWindSpeedMs: number;
    designWindPressureKpa: number;
    soilSbcKpa: number;
    soilSbcProvenance: string;
    liveLoadKpa: number;
  };
  solverSummary?: {
    solver: string;
    nodeCount: number;
    memberCount: number;
    equilibriumProof: {
      verified: boolean;
      maxResidualKn: number;
      totalVerticalLoadKn: number;
      totalVerticalReactionKn: number;
    };
    driftSummary: {
      maxLateralDispMm: number;
      maxInterStoryDriftRatio: number;
      allowableDriftRatio: number;
      governingCombo: string;
      status: string;
    };
  } | null;
  checks: CodeCheckItem[];
  geotechSummary?: {
    soilType: string;
    strataDescription: string;
    sptN: number;
    waterTableDepthM: number;
    pileDiameterM: number;
    pileLengthM: number;
    pilesPerGroup: number;
    singlePileSkinKn: number;
    singlePileTipKn: number;
    groupAllowableKn: number;
    serviceDemandKn: number;
    estimatedSettlementMm: number;
    allowableSettlementMm: number;
    governingUtilization: number;
  } | null;
  connectionDesignSummary?: {
    boltSpec: string;
    boltShearDemandKn: number;
    boltShearCapacityKn: number;
    boltTensionPryingKn: number;
    boltTensionCapacityKn: number;
    boltCombinedInteraction: number;
    filletWeldSizeMm: number;
    filletWeldThroatMm: number;
    weldStressMpa: number;
    weldAllowableMpa: number;
    weldUtilization: number;
    groutBearingMpa: number;
    groutAllowableMpa: number;
    status: "PASS" | "WARNING" | "FAIL";
  } | null;
  rebarClearanceAudit?: {
    pt_rebar_clashes?: number;
    cover_violations?: string[];
    release_status?: string;
    blocking_reasons?: string[];
    validation_summary?: {
      passed?: number;
      fail?: number;
      not_checked?: number;
      review_required?: number;
      blocker_or_critical_failures?: number;
    };
    constructability?: {
      narrowest_clear_passage_mm?: number | null;
      vibrator_access_ok?: boolean;
      aggregate_passage_ok?: boolean;
    };
  } | null;
  barBendingSchedule?: {
    total_weight_kg?: number;
    total_bar_segments?: number;
    code_profile_id?: string;
    total_steel_kg?: number;
    total_bar_count?: number;
  } | null;
  steelFabricationSchedule?: {
    totalSteelMassT?: number;
    fastenerHardwareMassKg?: number;
    estimatedWeldLengthM?: number;
    totalFastenerPieces?: number;
    connectionPlateCount?: number;
    baseplateCount?: number;
    eaveHaunchCount?: number;
    fasteners?: {
      hsfgBoltsGr109?: number;
      anchorBolts?: number;
      compositeShearStuds19mm?: number;
      clampAndCapScrews?: number;
      mechanicalBarCouplers?: number;
      stayCableWedgeHeads?: number;
      totalFastenerPieces?: number;
    };
    itemizedFasteners?: Array<{
      spec: string;
      application: string;
      grade: string;
      diameterMm: number;
      assemblyLocations: number;
      quantity: number;
      nutsAndWashers: number;
      pretensionKn?: number | null;
      unitMassKg: number;
      totalMassKg: number;
    }>;
    sections?: Array<{
      section: string;
      profile: string;
      memberCount: number;
      totalLengthM: number;
      totalMassKg: number;
      totalMassT: number;
    }>;
  } | null;
  steelConnectionAudit?: {
    passed?: boolean;
    status?: string;
    maxBaseplateGapMm?: number;
    checkedGroundColumns?: number;
    checkedPierColumns?: number;
    maxPierCapGapMm?: number;
    checkedBearings?: number;
    bearingSolePlatesCount?: number;
    checkedPylonLegs?: number;
    pylonFoundationVerified?: boolean;
    checkedStayCables?: number;
    crossingStayCablePairs?: number;
    stayCableAnchorageVerified?: boolean;
    boltGroupCount?: number;
    connectionPlateCount?: number;
    issues?: Array<{ severity: string; code: string; detail: string }>;
  } | null;
  componentUtilizations: Record<string, ComponentUtilizationEntry>;
  disclaimer: string;
}

interface SignOffReceipt {
  revisionId: number;
  documentSha256: string;
  reviewerName: string;
  licenseId: string;
  signedAt: string;
  status: string;
}

export default function EngineeringDossierDrawer({ projectId }: { projectId: number }) {
  const [designCode, setDesignCode] = useState<"IS" | "US" | "EUROCODE">("IS");
  const [concreteGrade, setConcreteGrade] = useState("M35");
  const [steelGrade, setSteelGrade] = useState("E350");
  const [seismicZone, setSeismicZone] = useState<"II" | "III" | "IV" | "V">("III");
  const [windSpeed, setWindSpeed] = useState(44);
  const [soilSbc, setSoilSbc] = useState(220);
  const [soilProv, setSoilProv] = useState<"ASSUMED" | "MEASURED_GEOTECH">("ASSUMED");
  const [soilType, setSoilType] = useState<"soft_clay" | "medium_sand" | "dense_sand" | "weathered_rock" | "hard_rock">("medium_sand");
  const [sptN, setSptN] = useState(28);
  const [waterTableDepthM, setWaterTableDepthM] = useState(4.5);
  const [liveLoad, setLiveLoad] = useState(4.0);

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [audit, setAudit] = useState<EngineeringAuditResponse | null>(null);

  const [reviewerName, setReviewerName] = useState("");
  const [licenseId, setLicenseId] = useState("");
  const [signOffNotes, setSignOffNotes] = useState("");
  const [confirmedGeotech, setConfirmedGeotech] = useState(false);
  const [signOffBusy, setSignOffBusy] = useState(false);
  const [signOffReceipt, setSignOffReceipt] = useState<SignOffReceipt | null>(null);

  const heatmapMode = useProjectStore((s) => s.heatmapMode);
  const setHeatmapMode = useProjectStore((s) => s.setHeatmapMode);
  const setComponentUtilizations = useProjectStore((s) => s.setComponentUtilizations);

  const runAudit = async () => {
    setBusy(true);
    setError(null);
    try {
      const res = await api.post<EngineeringAuditResponse>(
        `/api/projects/${projectId}/engineering-audit`,
        {
          design_code: designCode,
          concrete_grade: concreteGrade,
          steel_grade: steelGrade,
          seismic_zone: seismicZone,
          basic_wind_speed_ms: windSpeed,
          soil_sbc_kpa: soilSbc,
          soil_sbc_provenance: soilProv,
          soil_type: soilType,
          spt_n_value: sptN,
          water_table_depth_m: waterTableDepthM,
          live_load_kpa: liveLoad,
        },
      );
      setAudit(res);
      setComponentUtilizations(res.componentUtilizations || {});
    } catch (err) {
      setError(formatApiErrorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const submitSignOff = async () => {
    if (!reviewerName.trim() || !licenseId.trim()) return;
    setSignOffBusy(true);
    setError(null);
    try {
      const res = await api.post<SignOffReceipt>(
        `/api/projects/${projectId}/engineering-signoff`,
        {
          reviewer_name: reviewerName.trim(),
          license_id: licenseId.trim(),
          design_code: designCode,
          notes: signOffNotes.trim(),
          confirmed_site_geotech: confirmedGeotech,
        },
      );
      setSignOffReceipt(res);
    } catch (err) {
      setError(formatApiErrorMessage(err));
    } finally {
      setSignOffBusy(false);
    }
  };

  return (
    <section
      aria-label="Engineering Code Audit & Calculation Dossier"
      className="space-y-3 rounded-lg border border-border bg-card/60 p-3 text-xs"
    >
      <div className="flex items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold">Code-Based Engineering Dossier</h3>
          <p className="text-[11px] text-muted-foreground">
            3D Direct Stiffness Solver · Clause-by-Clause Formulas · Provenance
          </p>
        </div>
        {audit && (
          <span
            className={`rounded px-2 py-0.5 text-[10px] font-semibold ${
              audit.overallStatus === "PASS"
                ? "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400"
                : audit.overallStatus === "WARNING"
                  ? "bg-amber-500/15 text-amber-600 dark:text-amber-400"
                  : "bg-red-500/15 text-red-600 dark:text-red-400"
            }`}
          >
            {audit.overallStatus} ({Math.round(audit.maxUtilization * 100)}%)
          </span>
        )}
      </div>

      {/* Design Basis Override Grid */}
      <div className="grid grid-cols-2 gap-2">
        <label className="space-y-0.5">
          <span className="text-[10px] text-muted-foreground">Design Code</span>
          <select
            className="w-full rounded border border-border bg-background px-2 py-1 text-xs"
            value={designCode}
            onChange={(e) => setDesignCode(e.target.value as "IS" | "US" | "EUROCODE")}
          >
            <option value="IS">IS (456 / 800 / 1893 / IRC)</option>
            <option value="US">US (ACI 318 / AISC 360 / ASCE 7)</option>
            <option value="EUROCODE">Eurocode (EN 1992 / 1993 / 1998)</option>
          </select>
        </label>
        <label className="space-y-0.5">
          <span className="text-[10px] text-muted-foreground">Seismic Zone</span>
          <select
            className="w-full rounded border border-border bg-background px-2 py-1 text-xs"
            value={seismicZone}
            onChange={(e) => setSeismicZone(e.target.value as "II" | "III" | "IV" | "V")}
          >
            <option value="II">Zone II (Z=0.10)</option>
            <option value="III">Zone III (Z=0.16)</option>
            <option value="IV">Zone IV (Z=0.24)</option>
            <option value="V">Zone V (Z=0.36)</option>
          </select>
        </label>
        <label className="space-y-0.5">
          <span className="text-[10px] text-muted-foreground">Concrete / Steel Grade</span>
          <div className="flex gap-1">
            <select
              className="w-1/2 rounded border border-border bg-background px-1.5 py-1 text-xs"
              value={concreteGrade}
              onChange={(e) => setConcreteGrade(e.target.value)}
            >
              {["M25", "M30", "M35", "M40", "M45", "M50", "M60"].map((g) => (
                <option key={g} value={g}>{g}</option>
              ))}
            </select>
            <select
              className="w-1/2 rounded border border-border bg-background px-1.5 py-1 text-xs"
              value={steelGrade}
              onChange={(e) => setSteelGrade(e.target.value)}
            >
              {["E250", "E350", "E410", "A992", "S355"].map((g) => (
                <option key={g} value={g}>{g}</option>
              ))}
            </select>
          </div>
        </label>
        <label className="space-y-0.5">
          <span className="text-[10px] text-muted-foreground">Soil SBC (kPa) & Source</span>
          <div className="flex gap-1">
            <input
              type="number"
              className="w-1/2 rounded border border-border bg-background px-1.5 py-1 text-xs"
              value={soilSbc}
              min={50}
              max={1200}
              onChange={(e) => setSoilSbc(Number(e.target.value) || 220)}
            />
            <select
              className="w-1/2 rounded border border-border bg-background px-1 py-1 text-[10px]"
              value={soilProv}
              onChange={(e) => setSoilProv(e.target.value as "ASSUMED" | "MEASURED_GEOTECH")}
            >
              <option value="ASSUMED">Assumed</option>
              <option value="MEASURED_GEOTECH">Geotech</option>
            </select>
          </div>
        </label>
        <label className="space-y-0.5">
          <span className="text-[10px] text-muted-foreground">Basic Wind Speed (m/s)</span>
          <input
            type="number"
            className="w-full rounded border border-border bg-background px-2 py-1 text-xs"
            value={windSpeed}
            min={25}
            max={70}
            onChange={(e) => setWindSpeed(Number(e.target.value) || 44)}
          />
        </label>
        <label className="space-y-0.5">
          <span className="text-[10px] text-muted-foreground">Live Load (kPa)</span>
          <input
            type="number"
            step="0.5"
            className="w-full rounded border border-border bg-background px-2 py-1 text-xs"
            value={liveLoad}
            min={0.5}
            max={40}
            onChange={(e) => setLiveLoad(Number(e.target.value) || 4.0)}
          />
        </label>
        <label className="space-y-0.5">
          <span className="text-[10px] text-muted-foreground">Borehole Soil Strata</span>
          <select
            className="w-full rounded border border-border bg-background px-2 py-1 text-xs"
            value={soilType}
            onChange={(e) =>
              setSoilType(
                e.target.value as "soft_clay" | "medium_sand" | "dense_sand" | "weathered_rock" | "hard_rock",
              )
            }
          >
            <option value="soft_clay">Soft-to-Firm Clay</option>
            <option value="medium_sand">Medium Alluvial Sand</option>
            <option value="dense_sand">Dense Sand / Gravel</option>
            <option value="weathered_rock">Weathered Rock Socket</option>
            <option value="hard_rock">Sound Hard Rock</option>
          </select>
        </label>
        <label className="space-y-0.5">
          <span className="text-[10px] text-muted-foreground">SPT-N & Water Table (m)</span>
          <div className="flex gap-1">
            <input
              type="number"
              aria-label="Borehole SPT N-value"
              title="Standard Penetration Test N-value"
              className="w-1/2 rounded border border-border bg-background px-1.5 py-1 text-xs"
              value={sptN}
              min={2}
              max={100}
              onChange={(e) => setSptN(Math.max(2, Math.min(100, Number(e.target.value) || 28)))}
            />
            <input
              type="number"
              step="0.5"
              aria-label="Water table depth (m)"
              title="Groundwater table depth below GL (m)"
              className="w-1/2 rounded border border-border bg-background px-1.5 py-1 text-xs"
              value={waterTableDepthM}
              min={0}
              max={50}
              onChange={(e) => setWaterTableDepthM(Math.max(0, Math.min(50, Number(e.target.value) || 4.5)))}
            />
          </div>
        </label>
      </div>

      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          className="copilot-primary-action flex-1"
          disabled={busy}
          onClick={() => void runAudit()}
        >
          {busy ? "Solving [K]{u}={F} & Code Checks…" : "Run 3D Solver & Code Audit"}
        </button>
        {audit && (
          <button
            type="button"
            aria-pressed={heatmapMode}
            className={`rounded border px-2.5 py-1.5 text-[11px] font-medium transition ${
              heatmapMode
                ? "border-emerald-500 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                : "border-border bg-background text-foreground hover:bg-muted"
            }`}
            onClick={() => setHeatmapMode(!heatmapMode)}
          >
            {heatmapMode ? "Heatmap: ON" : "3D Heatmap"}
          </button>
        )}
      </div>

      {heatmapMode && (
        <div className="flex items-center justify-between rounded bg-muted/60 px-2 py-1 text-[10px]">
          <span className="font-medium">Utilization:</span>
          <span className="text-emerald-600 dark:text-emerald-400">● &lt;60%</span>
          <span className="text-amber-600 dark:text-amber-400">● 60–85%</span>
          <span className="text-orange-600 dark:text-orange-400">● 85–100%</span>
          <span className="text-red-600 dark:text-red-400">● &gt;100%</span>
        </div>
      )}

      {error && (
        <p role="alert" className="rounded border border-destructive/40 bg-destructive/10 p-2 text-destructive">
          {error}
        </p>
      )}

      {audit && (
        <div className="space-y-3 pt-1">
          {/* Global Equilibrium Proof */}
          {audit.solverSummary && (
            <div className="rounded border border-border bg-background/80 p-2 space-y-1">
              <div className="flex items-center justify-between">
                <span className="font-semibold">3D Direct Stiffness Solver</span>
                <span className="rounded bg-emerald-500/15 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-700 dark:text-emerald-400">
                  {audit.solverSummary.equilibriumProof.verified ? "ΣF = 0 VERIFIED" : "CHECK RESIDUAL"}
                </span>
              </div>
              <p className="text-[10px] text-muted-foreground">
                {audit.solverSummary.nodeCount} nodes · {audit.solverSummary.memberCount} frame elements · Residual:{" "}
                {audit.solverSummary.equilibriumProof.maxResidualKn} kN · Vertical Load{" "}
                {audit.solverSummary.equilibriumProof.totalVerticalLoadKn} kN = Reaction{" "}
                {audit.solverSummary.equilibriumProof.totalVerticalReactionKn} kN
              </p>
            </div>
          )}

          {/* Clause-by-Clause Checks */}
          <div className="space-y-1.5">
            <p className="font-semibold text-[11px]">Auditable Calculation Sheet ({audit.designBasis.codeSuite})</p>
            {audit.checks.map((ck) => (
              <details key={ck.id} className="rounded border border-border bg-background/70 p-2">
                <summary className="flex cursor-pointer items-center justify-between gap-2">
                  <span className="font-medium">{ck.check}</span>
                  <span className="flex items-center gap-1.5 shrink-0">
                    <span className="text-[10px] text-muted-foreground">
                      {Math.round(ck.utilization * 100)}%
                    </span>
                    <span
                      className={`rounded px-1.5 py-0.5 text-[9px] font-semibold ${
                        ck.status === "PASS"
                          ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-400"
                          : ck.status === "WARNING"
                            ? "bg-amber-500/15 text-amber-700 dark:text-amber-400"
                            : "bg-red-500/15 text-red-700 dark:text-red-400"
                      }`}
                    >
                      {ck.status}
                    </span>
                  </span>
                </summary>
                <div className="mt-2 space-y-1 border-t border-border/60 pt-1.5 text-[10px]">
                  <p><strong>Clause:</strong> {ck.codeClause} · <strong>Combo:</strong> {ck.governingCombo}</p>
                  <p className="font-mono text-[10px] text-muted-foreground">{ck.formula}</p>
                  <p className="text-muted-foreground">{ck.substitution}</p>
                  <p>
                    <strong>Demand:</strong> {ck.demand} · <strong>Capacity:</strong> {ck.capacity} ·{" "}
                    <span className="rounded bg-muted px-1 py-0.5 text-[9px]">{ck.provenance}</span>
                  </p>
                </div>
              </details>
            ))}
          </div>

          {/* 3D Quality, BBS & End-to-End Load-Path Continuity Certificate */}
          <div className="rounded border border-border bg-background/80 p-2 space-y-1 text-[10px]">
            <div className="flex items-center justify-between">
              <p className="font-semibold text-[11px]">3D End-to-End Load-Path &amp; Fastener Certificate</p>
              {audit.steelConnectionAudit && (
                <span
                  className={`rounded px-1.5 py-0.5 text-[9px] font-semibold ${
                    audit.steelConnectionAudit.passed !== false
                      ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-400"
                      : "bg-red-500/15 text-red-700 dark:text-red-400"
                  }`}
                >
                  {audit.steelConnectionAudit.passed !== false ? "0mm LOAD-PATH VERIFIED" : "GAP / DISCONTINUITY"}
                </span>
              )}
            </div>
            <p>
              Rebar-vs-PT Clashes: <strong>{audit.rebarClearanceAudit?.pt_rebar_clashes ?? 0}</strong> · Cover Violations:{" "}
              <strong>{audit.rebarClearanceAudit?.cover_violations?.length ?? 0}</strong>
              {audit.rebarClearanceAudit?.release_status && (
                <> · Rebar Gate: <strong>{audit.rebarClearanceAudit.release_status}</strong></>
              )}
            </p>
            {audit.rebarClearanceAudit?.constructability?.narrowest_clear_passage_mm != null && (
              <p>
                Min Clear Bar Passage:{" "}
                <strong>{audit.rebarClearanceAudit.constructability.narrowest_clear_passage_mm} mm</strong> · Vibrator Access:{" "}
                <strong>{audit.rebarClearanceAudit.constructability.vibrator_access_ok ? "OK" : "BLOCKED"}</strong>
              </p>
            )}
            {audit.barBendingSchedule && (
              <p>
                BBS Rebar Mass:{" "}
                <strong>
                  {(audit.barBendingSchedule.total_weight_kg ?? audit.barBendingSchedule.total_steel_kg ?? 0).toLocaleString()} kg
                </strong>{" "}
                ({audit.barBendingSchedule.total_bar_segments ?? audit.barBendingSchedule.total_bar_count ?? 0} bars)
              </p>
            )}
            {audit.steelFabricationSchedule && (
              <p>
                Steel &amp; Cables: <strong>{audit.steelFabricationSchedule.totalSteelMassT} t</strong> · Shop/Field Welds:{" "}
                <strong>{(audit.steelFabricationSchedule.estimatedWeldLengthM ?? 0).toLocaleString()} m</strong> · Total Hardware Pieces:{" "}
                <strong>{(audit.steelFabricationSchedule.totalFastenerPieces ?? 0).toLocaleString()}</strong>
              </p>
            )}
            {audit.steelFabricationSchedule?.fasteners && (
              <p className="text-muted-foreground">
                {audit.steelFabricationSchedule.fasteners.hsfgBoltsGr109 ?? 0} HSFG Bolts ·{" "}
                {audit.steelFabricationSchedule.fasteners.anchorBolts ?? 0} Anchor Bolts ·{" "}
                {audit.steelFabricationSchedule.fasteners.clampAndCapScrews ?? 0} Clamp/Cap Screws ·{" "}
                {audit.steelFabricationSchedule.fasteners.mechanicalBarCouplers ?? 0} Bar Couplers ·{" "}
                {audit.steelFabricationSchedule.fasteners.compositeShearStuds19mm ?? 0} Shear Studs
                {(audit.steelFabricationSchedule.fasteners.stayCableWedgeHeads ?? 0) > 0
                  ? ` · ${audit.steelFabricationSchedule.fasteners.stayCableWedgeHeads} Multi-Strand Wedge Sockets`
                  : ""}
              </p>
            )}
            {audit.steelConnectionAudit && (
              <div className="space-y-0.5 pt-0.5">
                {(audit.steelConnectionAudit.checkedGroundColumns ?? 0) > 0 && (
                  <p>
                    Column-to-Baseplate Max Gap: <strong>{audit.steelConnectionAudit.maxBaseplateGapMm ?? 0} mm</strong> (
                    {audit.steelConnectionAudit.checkedGroundColumns} ground columns)
                  </p>
                )}
                {(audit.steelConnectionAudit.checkedPierColumns ?? 0) > 0 && (
                  <p>
                    Pier-Column-to-Cap Soffit Max Gap: <strong>{audit.steelConnectionAudit.maxPierCapGapMm ?? 0} mm</strong> (
                    {audit.steelConnectionAudit.checkedPierColumns} pier columns · {audit.steelConnectionAudit.checkedBearings ?? 0} girder-aligned bearings)
                  </p>
                )}
                {(audit.steelConnectionAudit.checkedPylonLegs ?? 0) > 0 && (
                  <p>
                    Pylon Pile-Cap Foundations:{" "}
                    <strong>{audit.steelConnectionAudit.pylonFoundationVerified ? "VERIFIED (0mm gap)" : "MISSING"}</strong> · Stay Cables:{" "}
                    <strong>
                      {audit.steelConnectionAudit.checkedStayCables ?? 0} cables ({audit.steelConnectionAudit.crossingStayCablePairs ?? 0} crossings ·{" "}
                      {audit.steelConnectionAudit.stayCableAnchorageVerified ? "Dual-Socket Anchored" : "Unanchored"})
                    </strong>
                  </p>
                )}
              </div>
            )}
          </div>

          {/* Itemized Fastener, Bolt, Screw, Stud & Wedge-Socket Schedule */}
          {audit.steelFabricationSchedule?.itemizedFasteners && audit.steelFabricationSchedule.itemizedFasteners.length > 0 && (
            <details open className="rounded border border-border bg-background/80 p-2 text-[10px]">
              <summary className="cursor-pointer font-semibold text-[11px]">
                Itemized Fastener, Bolt, Screw &amp; Anchorage Schedule ({audit.steelFabricationSchedule.itemizedFasteners.length} SKUs ·{" "}
                {(audit.steelFabricationSchedule.totalFastenerPieces ?? 0).toLocaleString()} pieces)
              </summary>
              <div className="mt-2 max-h-56 overflow-y-auto space-y-1.5">
                {audit.steelFabricationSchedule.itemizedFasteners.map((f, idx) => (
                  <div key={`${f.spec}-${idx}`} className="rounded border border-border/70 bg-muted/30 p-1.5 space-y-0.5">
                    <div className="flex items-start justify-between gap-2">
                      <span className="font-semibold text-[10px] leading-tight">{f.spec}</span>
                      <span className="shrink-0 rounded bg-primary/10 px-1.5 py-0.5 font-mono text-[9px] font-semibold">
                        {f.quantity.toLocaleString()} pcs
                      </span>
                    </div>
                    <p className="text-[9px] text-muted-foreground">{f.application}</p>
                    <p className="font-mono text-[9px] text-muted-foreground">
                      Grade: {f.grade} · +{f.nutsAndWashers.toLocaleString()} nuts/washers · {f.assemblyLocations} joints
                      {f.pretensionKn ? ` · Preload ${f.pretensionKn} kN` : ""} · {f.totalMassKg.toLocaleString()} kg
                    </p>
                  </div>
                ))}
              </div>
            </details>
          )}

          {/* Geotechnical Pile & Settlement Summary + Connection Design Summary */}
          {audit.geotechSummary && (
            <div className="rounded border border-border bg-background/80 p-2 space-y-1 text-[10px]">
              <p className="font-semibold text-[11px]">Borehole Geotechnical & Pile Summary</p>
              <p className="text-muted-foreground">{audit.geotechSummary.strataDescription}</p>
              <p>
                Group: <strong>{audit.geotechSummary.pilesPerGroup}×Ø{audit.geotechSummary.pileDiameterM}m × {audit.geotechSummary.pileLengthM}m</strong> ·{" "}
                Q<sub>skin</sub>={audit.geotechSummary.singlePileSkinKn} kN + Q<sub>tip</sub>={audit.geotechSummary.singlePileTipKn} kN
              </p>
              <p>
                Allowable Group: <strong>{audit.geotechSummary.groupAllowableKn} kN</strong> vs Demand{" "}
                <strong>{audit.geotechSummary.serviceDemandKn} kN</strong> · Settlement:{" "}
                <strong>{audit.geotechSummary.estimatedSettlementMm} mm</strong> / {audit.geotechSummary.allowableSettlementMm} mm
              </p>
            </div>
          )}

          {audit.connectionDesignSummary && (
            <div className="rounded border border-border bg-background/80 p-2 space-y-1 text-[10px]">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-[11px]">Connection & Weld Design Summary</span>
                <span className="rounded bg-emerald-500/15 px-1.5 py-0.5 text-[9px] font-semibold text-emerald-700 dark:text-emerald-400">
                  {audit.connectionDesignSummary.status}
                </span>
              </div>
              <p>
                <strong>{audit.connectionDesignSummary.boltSpec}:</strong> V={audit.connectionDesignSummary.boltShearDemandKn}/
                {audit.connectionDesignSummary.boltShearCapacityKn} kN · T<sub>pry</sub>={audit.connectionDesignSummary.boltTensionPryingKn}/
                {audit.connectionDesignSummary.boltTensionCapacityKn} kN · Interaction:{" "}
                <strong>{Math.round(audit.connectionDesignSummary.boltCombinedInteraction * 100)}%</strong>
              </p>
              <p>
                <strong>{audit.connectionDesignSummary.filletWeldSizeMm}mm Fillet Weld</strong> (throat{" "}
                {audit.connectionDesignSummary.filletWeldThroatMm}mm): τ={audit.connectionDesignSummary.weldStressMpa}/
                {audit.connectionDesignSummary.weldAllowableMpa} MPa · Grout Bearing:{" "}
                {audit.connectionDesignSummary.groutBearingMpa}/{audit.connectionDesignSummary.groutAllowableMpa} MPa
              </p>
            </div>
          )}

          {/* Engineer Review Sign-Off */}
          <details className="rounded border border-border bg-background/70 p-2">
            <summary className="cursor-pointer font-semibold text-[11px]">
              Engineer Review Sign-Off (SHA-256 Revision Trail)
            </summary>
            <div className="mt-2 space-y-2">
              <div className="grid grid-cols-2 gap-1.5">
                <input
                  placeholder="Engineer Name (PE / CEng)"
                  className="rounded border border-border bg-background px-2 py-1 text-xs"
                  value={reviewerName}
                  onChange={(e) => setReviewerName(e.target.value)}
                />
                <input
                  placeholder="License / Reg. ID"
                  className="rounded border border-border bg-background px-2 py-1 text-xs"
                  value={licenseId}
                  onChange={(e) => setLicenseId(e.target.value)}
                />
              </div>
              <textarea
                placeholder="Review notes / conditions of approval…"
                className="w-full rounded border border-border bg-background px-2 py-1 text-xs"
                rows={2}
                value={signOffNotes}
                onChange={(e) => setSignOffNotes(e.target.value)}
              />
              <label className="flex items-center gap-1.5 text-[10px]">
                <input
                  type="checkbox"
                  checked={confirmedGeotech}
                  onChange={(e) => setConfirmedGeotech(e.target.checked)}
                />
                Site geotechnical SBC &amp; soil parameters verified against site investigation report
              </label>
              <button
                type="button"
                disabled={signOffBusy || !reviewerName.trim() || !licenseId.trim()}
                className="copilot-primary-action w-full"
                onClick={() => void submitSignOff()}
              >
                {signOffBusy ? "Recording Sign-Off…" : "Record Auditable Engineer Sign-Off"}
              </button>
              {signOffReceipt && (
                <p className="rounded bg-emerald-500/15 p-1.5 text-[10px] text-emerald-700 dark:text-emerald-300">
                  Signed by {signOffReceipt.reviewerName} ({signOffReceipt.licenseId}) on Rev #{signOffReceipt.revisionId} · SHA-256{" "}
                  {signOffReceipt.documentSha256.slice(0, 12)}…
                </p>
              )}
            </div>
          </details>

          <p className="text-[10px] text-muted-foreground">{audit.disclaimer}</p>
        </div>
      )}
    </section>
  );
}
