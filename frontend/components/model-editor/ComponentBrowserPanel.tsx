"use client";

import { useEffect, useMemo, useState } from "react";
import { Boxes, Building2, CalendarClock, CheckCircle2, Copy, Database, DoorOpen, Eye, Layers, Mountain, Package, RefreshCw, Route, Scissors, Search, ShieldAlert, Waves, Wrench, Zap } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api, ApiError } from "@/lib/api";
import { GenerationEvaluationSummary, GenerationIssueCard, readGenerationEvaluation, routingIssue, type GenerationEvaluation, type RoutingIssue } from "@/components/workspace/GenerationFeedback";
import type { EditableModelEditor } from "@/hooks/useEditableModelEditor";
import type { EditableModelComponent } from "@/lib/types";
import { useProjectStore } from "@/stores/projectStore";
import { ComponentPreview3D } from "./ComponentPreview3D";
import { RebarDetailingWorkspacePanel, type CodeProfileId } from "./RebarDetailingWorkspacePanel";
import {
  buildHardwareComponent,
  getHardwareCatalogItem,
  HARDWARE_FAMILIES,
  searchHardwareCatalog,
} from "@/lib/hardware-catalog";
import {
  generateBoltedPlateAssembly,
  generateHardwareArray,
  replaceHardwareVariant,
} from "@/lib/hardware-assemblies";
import {
  buildDetailingComponent,
  DETAILING_FAMILIES,
  getDetailingCatalogItem,
  searchDetailingCatalog,
} from "@/lib/detailing-catalog";
import {
  buildGeotechComponent,
  GEOTECH_FAMILIES,
  getGeotechCatalogItem,
  searchGeotechCatalog,
} from "@/lib/geotech-catalog";
import {
  buildStructuralComponent,
  getStructuralCatalogItem,
  STRUCTURAL_CATALOG_ITEMS,
  STRUCTURAL_FAMILIES,
} from "@/lib/structural-catalog";
import {
  ARCH_CATALOG_ITEMS,
  ARCH_FAMILIES,
  buildArchComponent,
  getArchCatalogItem,
} from "@/lib/arch-catalog";
import {
  buildMepComponent,
  getMepCatalogItem,
  MEP_CATALOG_ITEMS,
  MEP_FAMILIES,
} from "@/lib/mep-catalog";
import {
  buildTransportComponent,
  getTransportCatalogItem,
  TRANSPORT_CATALOG_ITEMS,
  TRANSPORT_FAMILIES,
} from "@/lib/transport-catalog";
import {
  buildSpecialInfraComponent,
  getSpecialInfraCatalogItem,
  SPECIAL_INFRA_CATALOG_ITEMS,
  SPECIAL_INFRA_FAMILIES,
} from "@/lib/special-infra-catalog";
import {
  buildTempWorkComponent,
  getTempWorkCatalogItem,
  TEMP_WORKS_CATALOG_ITEMS,
} from "@/lib/temp-works-catalog";
import {
  type RenderResolution,
  setComponentsRenderResolution,
  summarizeLodDistribution,
} from "@/lib/bim-lod-4d";
import {
  MASTER_STRUCTURE_CATEGORIES,
  searchMasterStructures,
} from "@/lib/master-structures";
import { consumePendingCatalogSelection } from "@/lib/site-assistant";
import {
  COVERAGE_REGISTRY_SUMMARY,
  searchCoverageRegistry,
} from "@/lib/coverage-registry";

type BrowserViewMode = "hardware" | "detailing" | "geotech" | "structural" | "arch" | "mep" | "transport" | "special_infra" | "bim_lod_4d" | "review_10" | "registry";

export default function ComponentBrowserPanel({ editor }: { editor: EditableModelEditor }) {
  const [generationIssue, setGenerationIssue] = useState<RoutingIssue>();
  const [generationEval, setGenerationEval] = useState<GenerationEvaluation>();
  const [viewMode, setViewMode] = useState<BrowserViewMode>("hardware");
  const [familyFilter, setFamilyFilter] = useState<string>("");
  const [query, setQuery] = useState<string>("");
  const [selectedCatalogId, setSelectedCatalogId] = useState<string>("hw.bolt.hsfg_hex");
  const [selectedVariantId, setSelectedVariantId] = useState<string>("M20x70-10.9");
  const [arrayRows, setArrayRows] = useState<number>(2);
  const [arrayCols, setArrayCols] = useState<number>(2);
  const [arraySpacingM, setArraySpacingM] = useState<number>(0.18);
  const [plateVariantId, setPlateVariantId] = useState<string>("300x300x16-2x2");
  const [includeTopWasher, setIncludeTopWasher] = useState<boolean>(true);
  const [includeBottomWasher, setIncludeBottomWasher] = useState<boolean>(true);
  const [includeNut, setIncludeNut] = useState<boolean>(true);
  const [registrySourceFilter, setRegistrySourceFilter] = useState<string>("");
  const [registryStatusFilter, setRegistryStatusFilter] = useState<string>("");
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [detailingFamilyFilter, setDetailingFamilyFilter] = useState<string>("");
  const [selectedDetailingId, setSelectedDetailingId] = useState<string>("det.rebar.longitudinal");
  const [selectedDetailingVariantId, setSelectedDetailingVariantId] = useState<string>("T20");
  const [detAssemblyKind, setDetAssemblyKind] = useState<string>("beam");
  const [detCodeProfile, setDetCodeProfile] = useState<CodeProfileId>("IN_IS456_2000_IS13920_2016");
  const [detBusy, setDetBusy] = useState<boolean>(false);
  const xrayMode = useProjectStore((s) => s.xrayMode);
  const setXrayMode = useProjectStore((s) => s.setXrayMode);
  const groundOpacity = useProjectStore((s) => s.groundOpacity);
  const setGroundOpacity = useProjectStore((s) => s.setGroundOpacity);
  const viewportClip = useProjectStore((s) => s.viewportClip);
  const setViewportClip = useProjectStore((s) => s.setViewportClip);

  const [geoFamilyFilter, setGeoFamilyFilter] = useState<string>("");
  const [selectedGeoId, setSelectedGeoId] = useState<string>("geo.shallow.pad_footing");
  const [selectedGeoVariantId, setSelectedGeoVariantId] = useState<string>("PAD-SLOPED-2.4x2.4");
  const [geoPresetKind, setGeoPresetKind] = useState<string>("shallow:isolated_sloped");
  const [surveyCsv, setSurveyCsv] = useState<string>(
    "x,y,z\n-10,-10,0.0\n10,-10,0.6\n-10,10,0.2\n10,10,1.2\n0,0,0.5",
  );
  const [geoCrs, setGeoCrs] = useState<string>("EPSG:32643");
  const [geoWaterElevM, setGeoWaterElevM] = useState<number>(-2.5);
  const [geoBusy, setGeoBusy] = useState<boolean>(false);

  const [strFamilyFilter, setStrFamilyFilter] = useState<string>("");
  const [selectedStrId, setSelectedStrId] = useState<string>("str_steel_i_section");
  const [selectedStrVariantId, setSelectedStrVariantId] = useState<string>("ISMB-400");
  const [strPresetKind, setStrPresetKind] = useState<string>("peb:pinned");
  const [strWindKn, setStrWindKn] = useState<number>(30);
  const [strBusy, setStrBusy] = useState<boolean>(false);
  const [strAnalysisSummary, setStrAnalysisSummary] = useState<{
    status: string;
    connected: boolean;
    maxUtilPct: number;
    maxDispMm: number;
    reactionFzKn: number;
  } | null>(null);

  const filteredStructural = useMemo(() => {
    const tokens = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
    return STRUCTURAL_CATALOG_ITEMS.filter((it) => {
      if (strFamilyFilter && it.family !== strFamilyFilter) return false;
      if (!tokens.length) return true;
      const hay = `${it.catalog_id} ${it.name} ${it.family} ${it.standards.join(" ")} ${it.variants.map((v) => v.label).join(" ")}`.toLowerCase();
      return tokens.every((t) => hay.includes(t));
    });
  }, [strFamilyFilter, query]);

  const activeStrItem = useMemo(
    () =>
      getStructuralCatalogItem(selectedStrId) ??
      filteredStructural[0] ??
      getStructuralCatalogItem("str_steel_i_section"),
    [selectedStrId, filteredStructural],
  );

  const activeStrVariant = useMemo(() => {
    if (!activeStrItem) return undefined;
    return (
      activeStrItem.variants.find((v) => v.variant_id === selectedStrVariantId) ??
      activeStrItem.variants[0]
    );
  }, [activeStrItem, selectedStrVariantId]);

  const [archFamilyFilter, setArchFamilyFilter] = useState<string>("");
  const [selectedArchId, setSelectedArchId] = useState<string>("arch_masonry_cavity_wall");
  const [selectedArchVariantId, setSelectedArchVariantId] = useState<string>("EXT-AAC-230-CAVITY");
  const [archBuildingType, setArchBuildingType] = useState<"residential" | "commercial">("residential");
  const [archFloorHeightM, setArchFloorHeightM] = useState<number>(3.4);
  const [archBusy, setArchBusy] = useState<boolean>(false);
  const [archScheduleSummary, setArchScheduleSummary] = useState<{
    doors: number;
    windows: number;
    glazingSqm: number;
    netWallSqm: number;
    floorSqm: number;
    egressOk: boolean;
  } | null>(null);

  const filteredArch = useMemo(() => {
    const tokens = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
    return ARCH_CATALOG_ITEMS.filter((it) => {
      if (archFamilyFilter && it.family !== archFamilyFilter) return false;
      if (!tokens.length) return true;
      const hay = `${it.catalog_id} ${it.name} ${it.family} ${it.standards.join(" ")} ${it.variants.map((v) => v.label).join(" ")}`.toLowerCase();
      return tokens.every((t) => hay.includes(t));
    });
  }, [archFamilyFilter, query]);

  const activeArchItem = useMemo(
    () =>
      getArchCatalogItem(selectedArchId) ??
      filteredArch[0] ??
      getArchCatalogItem("arch_masonry_cavity_wall"),
    [selectedArchId, filteredArch],
  );

  const activeArchVariant = useMemo(() => {
    if (!activeArchItem) return undefined;
    return (
      activeArchItem.variants.find((v) => v.variant_id === selectedArchVariantId) ??
      activeArchItem.variants[0]
    );
  }, [activeArchItem, selectedArchVariantId]);

  const [mepFamilyFilter, setMepFamilyFilter] = useState<string>("");
  const [selectedMepId, setSelectedMepId] = useState<string>("mep_hvac_duct_rect");
  const [selectedMepVariantId, setSelectedMepVariantId] = useState<string>("DUCT-600X300");
  const [mepFloors, setMepFloors] = useState<number>(2);
  const [mepBusy, setMepBusy] = useState<boolean>(false);
  const [mepAuditSummary, setMepAuditSummary] = useState<{
    passed: boolean;
    clashes: number;
    hardClashes: number;
    clearanceBreaches: number;
    connectedPorts: number;
  } | null>(null);

  const filteredMep = useMemo(() => {
    const tokens = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
    return MEP_CATALOG_ITEMS.filter((it) => {
      if (mepFamilyFilter && it.family !== mepFamilyFilter) return false;
      if (!tokens.length) return true;
      const hay = `${it.catalog_id} ${it.name} ${it.family} ${it.service_discipline} ${it.standards.join(" ")} ${it.variants.map((v) => v.label).join(" ")}`.toLowerCase();
      return tokens.every((t) => hay.includes(t));
    });
  }, [mepFamilyFilter, query]);

  const activeMepItem = useMemo(
    () =>
      getMepCatalogItem(selectedMepId) ??
      filteredMep[0] ??
      getMepCatalogItem("mep_hvac_duct_rect"),
    [selectedMepId, filteredMep],
  );

  const activeMepVariant = useMemo(() => {
    if (!activeMepItem) return undefined;
    return (
      activeMepItem.variants.find((v) => v.variant_id === selectedMepVariantId) ??
      activeMepItem.variants[0]
    );
  }, [activeMepItem, selectedMepVariantId]);

  const [trFamilyFilter, setTrFamilyFilter] = useState<string>("");
  const [selectedTrId, setSelectedTrId] = useState<string>("tr.bridge.psc_i_girder");
  const [selectedTrVariantId, setSelectedTrVariantId] = useState<string>("PSC-30M-12W");
  const [trSystem, setTrSystem] = useState<"bridge" | "road" | "railway" | "tunnel" | "aviation">("bridge");
  const [trCurveRadiusM, setTrCurveRadiusM] = useState<number>(180);
  const [trGradePct, setTrGradePct] = useState<number>(1.5);
  const [trSuperelevationPct, setTrSuperelevationPct] = useState<number>(4.0);
  const [trStationIntervalM, setTrStationIntervalM] = useState<number>(25);
  const [trBusy, setTrBusy] = useState<boolean>(false);
  const [trLastDoc, setTrLastDoc] = useState<Record<string, unknown> | null>(null);
  const [trSummary, setTrSummary] = useState<{
    system: string;
    totalLengthM: number;
    componentCount: number;
    totalVolumeM3: number;
    totalMassTons: number;
  } | null>(null);

  const filteredTransport = useMemo(() => {
    const tokens = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
    return TRANSPORT_CATALOG_ITEMS.filter((it) => {
      if (trFamilyFilter && it.family !== trFamilyFilter) return false;
      if (!tokens.length) return true;
      const hay = `${it.catalog_id} ${it.name} ${it.family} ${it.standards.join(" ")} ${it.variants.map((v) => v.label).join(" ")}`.toLowerCase();
      return tokens.every((t) => hay.includes(t));
    });
  }, [trFamilyFilter, query]);

  const activeTrItem = useMemo(
    () =>
      getTransportCatalogItem(selectedTrId) ??
      filteredTransport[0] ??
      getTransportCatalogItem("tr.bridge.psc_i_girder"),
    [selectedTrId, filteredTransport],
  );

  const activeTrVariant = useMemo(() => {
    if (!activeTrItem) return undefined;
    return (
      activeTrItem.variants.find((v) => v.variant_id === selectedTrVariantId) ??
      activeTrItem.variants[0]
    );
  }, [activeTrItem, selectedTrVariantId]);

  const [siFamilyFilter, setSiFamilyFilter] = useState<string>("");
  const [selectedSiId, setSelectedSiId] = useState<string>("si.hyd.gravity_dam_monolith");
  const [selectedSiVariantId, setSelectedSiVariantId] = useState<string>("DAM-GRAV-30H");
  const [siSystem, setSiSystem] = useState<"dams_hydraulic" | "water_env" | "marine" | "industrial" | "energy_telecom">("dams_hydraulic");
  const [siBusy, setSiBusy] = useState<boolean>(false);
  const [siSummary, setSiSummary] = useState<{
    system: string;
    componentCount: number;
    totalVolumeM3: number;
    totalMassTons: number;
  } | null>(null);

  useEffect(() => {
    const applyCatalogSelection = (detail?: { catalogId?: string; variantId?: string } | null) => {
      const cid = detail?.catalogId?.trim();
      if (!cid) return;
      const vid = detail?.variantId?.trim();
      setQuery(cid);
      if (cid.startsWith("hw.")) {
        setViewMode("hardware");
        setSelectedCatalogId(cid);
        if (vid) setSelectedVariantId(vid);
      } else if (cid.startsWith("det.")) {
        setViewMode("detailing");
        setSelectedDetailingId(cid);
        if (vid) setSelectedDetailingVariantId(vid);
      } else if (cid.startsWith("geo.")) {
        setViewMode("geotech");
        setSelectedGeoId(cid);
        if (vid) setSelectedGeoVariantId(vid);
      } else if (cid.startsWith("str_") || cid.startsWith("str.")) {
        setViewMode("structural");
        setSelectedStrId(cid);
        if (vid) setSelectedStrVariantId(vid);
      } else if (cid.startsWith("arch_") || cid.startsWith("arch.")) {
        setViewMode("arch");
        setSelectedArchId(cid);
        if (vid) setSelectedArchVariantId(vid);
      } else if (cid.startsWith("mep_") || cid.startsWith("mep.")) {
        setViewMode("mep");
        setSelectedMepId(cid);
        if (vid) setSelectedMepVariantId(vid);
      } else if (cid.startsWith("tr.")) {
        setViewMode("transport");
        setSelectedTrId(cid);
        if (vid) setSelectedTrVariantId(vid);
      } else if (cid.startsWith("si.")) {
        setViewMode("special_infra");
        setSelectedSiId(cid);
        if (vid) setSelectedSiVariantId(vid);
      }
      setStatusMessage(`Focused catalog item ${cid}${vid ? ` (${vid})` : ""}`);
    };
    const pending = consumePendingCatalogSelection();
    if (pending) applyCatalogSelection(pending);
    const listener = (event: Event) => {
      const detail = (event as CustomEvent<{ catalogId?: string; variantId?: string } | undefined>).detail;
      if (detail?.catalogId) {
        consumePendingCatalogSelection();
        applyCatalogSelection(detail);
      }
    };
    window.addEventListener("geoai:open-catalog", listener);
    return () => window.removeEventListener("geoai:open-catalog", listener);
  }, []);

  const filteredSpecialInfra = useMemo(() => {
    const tokens = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
    return SPECIAL_INFRA_CATALOG_ITEMS.filter((it) => {
      if (siFamilyFilter && it.family !== siFamilyFilter) return false;
      if (!tokens.length) return true;
      const hay = `${it.catalog_id} ${it.name} ${it.family} ${it.standards.join(" ")} ${it.variants.map((v) => v.label).join(" ")}`.toLowerCase();
      return tokens.every((t) => hay.includes(t));
    });
  }, [siFamilyFilter, query]);

  const activeSiItem = useMemo(
    () =>
      getSpecialInfraCatalogItem(selectedSiId) ??
      filteredSpecialInfra[0] ??
      getSpecialInfraCatalogItem("si.hyd.gravity_dam_monolith"),
    [selectedSiId, filteredSpecialInfra],
  );

  const activeSiVariant = useMemo(() => {
    if (!activeSiItem) return undefined;
    return (
      activeSiItem.variants.find((v) => v.variant_id === selectedSiVariantId) ??
      activeSiItem.variants[0]
    );
  }, [activeSiItem, selectedSiVariantId]);

  const [renderResolution, setRenderResolution] = useState<RenderResolution>("detailed");
  const [simDay4d, setSimDay4d] = useState<number>(30);
  const [selectedTwId, setSelectedTwId] = useState<string>("tw.formwork.mivan_wall_panel");
  const [selectedTwVariantId, setSelectedTwVariantId] = useState<string>("MIVAN-2400x600");
  const [bimBusy, setBimBusy] = useState<boolean>(false);
  const [bimSummary, setBimSummary] = useState<{
    passed?: boolean;
    clashes?: number;
    duplicates?: number;
    disconnected?: number;
    earnedValuePct?: number;
    completedCostUsd?: number;
  } | null>(null);

  const activeTwItem = useMemo(
    () => getTempWorkCatalogItem(selectedTwId) ?? TEMP_WORKS_CATALOG_ITEMS[0],
    [selectedTwId],
  );
  const activeTwVariant = useMemo(() => {
    if (!activeTwItem) return undefined;
    return activeTwItem.variants.find((v) => v.variant_id === selectedTwVariantId) ?? activeTwItem.variants[0];
  }, [activeTwItem, selectedTwVariantId]);

  const lodReadout = useMemo(
    () => summarizeLodDistribution(editor.document?.components ?? []),
    [editor.document?.components],
  );

  const [revCatFilter, setRevCatFilter] = useState<number | null>(null);
  const [selectedMasterId, setSelectedMasterId] = useState<string>("STRUC-01-001");
  const [assistantBrief, setAssistantBrief] = useState<string>("3-story commercial office building with curtain wall and elevator");
  const [jurisdiction, setJurisdiction] = useState<"IN" | "US" | "EU" | "UK">("IN");
  const [soilSbcKpa, setSoilSbcKpa] = useState<string>("220");
  const [windSpeedMs, setWindSpeedMs] = useState<string>("44");
  const [seismicZone, setSeismicZone] = useState<string>("Zone III");
  const [engineerName, setEngineerName] = useState<string>("");
  const [revBusy, setRevBusy] = useState<boolean>(false);
  const [reviewSummary, setReviewSummary] = useState<{
    structureLabel: string;
    signoffStatus: string;
    missingCount: number;
    currency: string;
    costLocal: number;
    ifcBytes: number;
    stepBytes: number;
    dxfBytes: number;
    glbBytes: number;
  } | null>(null);

  const filteredMasterStructures = useMemo(
    () => searchMasterStructures({ categoryNumber: revCatFilter, query, limit: 80 }),
    [revCatFilter, query],
  );

  const filteredGeotech = useMemo(
    () => searchGeotechCatalog({ family: geoFamilyFilter || undefined, query }),
    [geoFamilyFilter, query],
  );
  const activeGeoItem = useMemo(
    () =>
      getGeotechCatalogItem(selectedGeoId) ??
      filteredGeotech[0] ??
      getGeotechCatalogItem("geo.shallow.pad_footing"),
    [selectedGeoId, filteredGeotech],
  );
  const activeGeoVariant = useMemo(() => {
    if (!activeGeoItem) return undefined;
    return (
      activeGeoItem.variants.find((v) => v.variant_id === selectedGeoVariantId) ??
      activeGeoItem.variants[0]
    );
  }, [activeGeoItem, selectedGeoVariantId]);

  const filteredDetailing = useMemo(
    () => searchDetailingCatalog({ family: detailingFamilyFilter || undefined, query }),
    [detailingFamilyFilter, query],
  );
  const activeDetailingItem = useMemo(
    () =>
      getDetailingCatalogItem(selectedDetailingId) ??
      filteredDetailing[0] ??
      getDetailingCatalogItem("det.rebar.longitudinal"),
    [selectedDetailingId, filteredDetailing],
  );
  const activeDetailingVariant = useMemo(() => {
    if (!activeDetailingItem) return undefined;
    return (
      activeDetailingItem.variants.find((v) => v.variant_id === selectedDetailingVariantId) ??
      activeDetailingItem.variants[0]
    );
  }, [activeDetailingItem, selectedDetailingVariantId]);

  const filteredHardware = useMemo(
    () => searchHardwareCatalog({ family: familyFilter || undefined, query }),
    [familyFilter, query],
  );

  const activeItem = useMemo(
    () =>
      getHardwareCatalogItem(selectedCatalogId) ??
      filteredHardware[0] ??
      getHardwareCatalogItem("hw.bolt.hsfg_hex"),
    [selectedCatalogId, filteredHardware],
  );

  const activeVariant = useMemo(() => {
    if (!activeItem) return undefined;
    return (
      activeItem.variants.find((v) => v.variant_id === selectedVariantId) ?? activeItem.variants[0]
    );
  }, [activeItem, selectedVariantId]);

  const previewComponent = useMemo(() => {
    if (!activeItem || !activeVariant) return null;
    return buildHardwareComponent({
      catalogId: activeItem.catalog_id,
      componentId: `preview:${activeItem.catalog_id}`,
      variantId: activeVariant.variant_id,
    });
  }, [activeItem, activeVariant]);

  const inspectorPreviewComponent = useMemo(() => {
    if (viewMode === "hardware") return previewComponent;
    if (viewMode === "detailing" && activeDetailingItem && activeDetailingVariant) {
      return buildDetailingComponent({
        catalogId: activeDetailingItem.catalog_id,
        componentId: `preview:${activeDetailingItem.catalog_id}`,
        variantId: activeDetailingVariant.variant_id,
      });
    }
    if (viewMode === "geotech" && activeGeoItem && activeGeoVariant) {
      return buildGeotechComponent({
        catalogId: activeGeoItem.catalog_id,
        componentId: `preview:${activeGeoItem.catalog_id}`,
        variantId: activeGeoVariant.variant_id,
      });
    }
    if (viewMode === "structural" && activeStrItem && activeStrVariant) {
      return buildStructuralComponent({
        catalogId: activeStrItem.catalog_id,
        componentId: `preview:${activeStrItem.catalog_id}`,
        variantId: activeStrVariant.variant_id,
      });
    }
    if (viewMode === "arch" && activeArchItem && activeArchVariant) {
      return buildArchComponent({
        catalogId: activeArchItem.catalog_id,
        componentId: `preview:${activeArchItem.catalog_id}`,
        variantId: activeArchVariant.variant_id,
      });
    }
    if (viewMode === "mep" && activeMepItem && activeMepVariant) {
      return buildMepComponent({
        catalogId: activeMepItem.catalog_id,
        componentId: `preview:${activeMepItem.catalog_id}`,
        variantId: activeMepVariant.variant_id,
      });
    }
    if (viewMode === "transport" && activeTrItem && activeTrVariant) {
      return buildTransportComponent({
        catalogId: activeTrItem.catalog_id,
        componentId: `preview:${activeTrItem.catalog_id}`,
        variantId: activeTrVariant.variant_id,
      });
    }
    if (viewMode === "special_infra" && activeSiItem && activeSiVariant) {
      return buildSpecialInfraComponent({
        catalogId: activeSiItem.catalog_id,
        componentId: `preview:${activeSiItem.catalog_id}`,
        variantId: activeSiVariant.variant_id,
      });
    }
    if (viewMode === "bim_lod_4d" && activeTwItem && activeTwVariant) {
      return buildTempWorkComponent({
        catalogId: activeTwItem.catalog_id,
        componentId: `preview:${activeTwItem.catalog_id}`,
        variantId: activeTwVariant.variant_id,
      });
    }
    return null;
  }, [
    viewMode,
    previewComponent,
    activeDetailingItem,
    activeDetailingVariant,
    activeGeoItem,
    activeGeoVariant,
    activeStrItem,
    activeStrVariant,
    activeArchItem,
    activeArchVariant,
    activeMepItem,
    activeMepVariant,
    activeTrItem,
    activeTrVariant,
    activeSiItem,
    activeSiVariant,
    activeTwItem,
    activeTwVariant,
  ]);

  const registryMatches = useMemo(() => {
    if (viewMode !== "registry") return [];
    return searchCoverageRegistry({
      query,
      sourceDocument: registrySourceFilter || undefined,
      status: registryStatusFilter || undefined,
      limit: 80,
    });
  }, [viewMode, query, registrySourceFilter, registryStatusFilter]);

  const hardwareDocsDisabled = !editor.document || editor.saving || editor.loading || !!editor.loadError;

  const insertOriginM = (): [number, number, number] => {
    if (editor.selected) {
      const p = editor.selected.transform.position;
      return [p[0], p[1], Number((p[2] + 0.05).toFixed(4))];
    }
    return [0, 0, 0];
  };

  const handleSelectItem = (catalogId: string) => {
    setSelectedCatalogId(catalogId);
    const nextItem = getHardwareCatalogItem(catalogId);
    if (nextItem?.variants[0]) {
      setSelectedVariantId(nextItem.variants[0].variant_id);
    }
  };

  const handleInsertSingle = () => {
    if (!activeItem || !activeVariant || !editor.document) return;
    const compId = `${activeItem.catalog_id}:${crypto.randomUUID().slice(0, 8)}`;
    const comp = buildHardwareComponent({
      catalogId: activeItem.catalog_id,
      componentId: compId,
      variantId: activeVariant.variant_id,
      positionM: insertOriginM(),
      hostComponentId: editor.selected?.id ?? null,
    });
    const ok = editor.insertUniversalComponents([comp]);
    if (ok) {
      setStatusMessage(`Inserted ${comp.name} at (${comp.transform.position.join(", ")}) m`);
    }
  };

  const handleInsertArray = () => {
    if (!activeItem || !activeVariant || !editor.document) return;
    const arrId = `arr-${activeItem.profile}-${crypto.randomUUID().slice(0, 6)}`;
    const items = generateHardwareArray({
      arrayId: arrId,
      catalogId: activeItem.catalog_id,
      variantId: activeVariant.variant_id,
      originM: insertOriginM(),
      rows: Math.max(1, arrayRows),
      cols: Math.max(1, arrayCols),
      spacingXM: Math.max(0.02, arraySpacingM),
      spacingYM: Math.max(0.02, arraySpacingM),
      hostComponentId: editor.selected?.id ?? null,
    });
    const ok = editor.insertUniversalComponents(items);
    if (ok) {
      setStatusMessage(`Inserted ${items.length}× ${activeVariant.variant_id} array (${arrId})`);
    }
  };

  const handleInsertBoltedAssembly = () => {
    if (!editor.document) return;
    const asmId = `asm-plate-${crypto.randomUUID().slice(0, 6)}`;
    const boltVar =
      activeItem?.family === "bolts_studs" && activeVariant
        ? activeVariant.variant_id
        : "M20x70-10.9";
    const result = generateBoltedPlateAssembly({
      assemblyId: asmId,
      originM: insertOriginM(),
      plateVariantId,
      boltVariantId: boltVar,
      rows: Math.max(1, arrayRows),
      cols: Math.max(1, arrayCols),
      includeTopWasher,
      includeBottomWasher,
      includeNut,
      hostComponentId: editor.selected?.id ?? null,
    });
    const ok = editor.insertUniversalComponents(result.components);
    if (ok) {
      setStatusMessage(
        `Inserted bolted plate assembly (${result.summary.totalComponents} parts · ${result.summary.totalMassKg.toFixed(2)} kg)`,
      );
    }
  };

  const handleReplaceSelected = () => {
    if (!editor.selected || !activeItem || !activeVariant) return;
    const replaced = replaceHardwareVariant(editor.selected, {
      newCatalogId: activeItem.catalog_id,
      newVariantId: activeVariant.variant_id,
    });
    const ok = editor.replaceHardwareComponent(editor.selected.id, replaced);
    if (ok) {
      setStatusMessage(`Replaced ${editor.selected.name} with ${activeVariant.variant_id}`);
    }
  };

  const plateItem = getHardwareCatalogItem("hw.plate.structural");

  const handleInsertSingleDetailing = () => {
    if (!activeDetailingItem || !activeDetailingVariant || !editor.document) return;
    const cid = `${activeDetailingItem.catalog_id}:${crypto.randomUUID().slice(0, 8)}`;
    const comp = buildDetailingComponent({
      catalogId: activeDetailingItem.catalog_id,
      componentId: cid,
      variantId: activeDetailingVariant.variant_id,
      positionM: insertOriginM(),
      hostComponentId: editor.selected?.id ?? null,
    });
    if (editor.insertUniversalComponents([comp])) {
      setStatusMessage(`Inserted ${comp.name}`);
    }
  };

  const handleGenerateDetailingAssembly = async () => {
    if (!editor.document) return;
    setDetBusy(true);
    try {
      const asmId = `det-${detAssemblyKind}-${crypto.randomUUID().slice(0, 5)}`;
      const res = await api.post<{ components: EditableModelComponent[]; assembly_id: string }>(
        "/api/catalog/detailing/generate",
        {
          kind: detAssemblyKind,
          spec: { assembly_id: asmId, origin_m: insertOriginM(), code_profile_id: detCodeProfile },
        },
      );
      if (res?.components?.length && editor.insertUniversalComponents(res.components)) {
        setStatusMessage(
          `Generated ${detAssemblyKind.replaceAll("_", " ")} detailing assembly (${res.components.length} inspectable items)`,
        );
      }
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : "Could not generate detailing assembly");
    } finally {
      setDetBusy(false);
    }
  };

  const handleInsertSingleGeotech = () => {
    if (!activeGeoItem || !activeGeoVariant || !editor.document) return;
    const cid = `${activeGeoItem.catalog_id}:${crypto.randomUUID().slice(0, 8)}`;
    const comp = buildGeotechComponent({
      catalogId: activeGeoItem.catalog_id,
      componentId: cid,
      variantId: activeGeoVariant.variant_id,
      positionM: insertOriginM(),
      crs: geoCrs,
      verticalDatum: "MSL",
      missingEvidence: ["Site borehole exploration log not verified"],
    });
    if (editor.insertUniversalComponents([comp])) {
      setStatusMessage(`Inserted ${comp.name}`);
    }
  };

  const handleBuildTerrain = async () => {
    if (!editor.document) return;
    setGeoBusy(true);
    try {
      const res = await api.post<{ components: EditableModelComponent[]; earthwork: { cut_volume_m3: number; fill_volume_m3: number } }>(
        "/api/catalog/geotech/terrain",
        {
          csv_text: surveyCsv,
          crs: geoCrs,
          vertical_datum: "MSL",
          groundwater_elev_m: geoWaterElevM,
          boreholes: [
            {
              borehole_id: "BH-01",
              x_m: -4,
              y_m: -4,
              groundwater_depth_m: 3.0,
              strata: [
                { name: "Alluvial Silty Clay", soil_type: "Silty Clay", thickness_m: 3.0, gamma_kn_m3: 18.5, cohesion_kpa: 35, phi_deg: 20, color: "#8B6F4E" },
                { name: "Dense Sand", soil_type: "Dense Sand", thickness_m: 5.0, gamma_kn_m3: 20.0, cohesion_kpa: 0, phi_deg: 34, color: "#C29B61" },
                { name: "Weathered Bedrock", soil_type: "Bedrock", thickness_m: 4.0, gamma_kn_m3: 23.0, cohesion_kpa: 250, phi_deg: 38, color: "#64748B" },
              ],
            },
          ],
        },
      );
      if (res?.components?.length && editor.insertUniversalComponents(res.components)) {
        setStatusMessage(`Loaded terrain & 3-stratum borehole (${geoCrs} · WL ${geoWaterElevM} m)`);
      }
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : "Could not build terrain");
    } finally {
      setGeoBusy(false);
    }
  };

  const handleGenerateGeotechSystem = async () => {
    if (!editor.document) return;
    setGeoBusy(true);
    try {
      const [sysKind, subType] = geoPresetKind.split(":");
      const asmId = `geo-${sysKind}-${crypto.randomUUID().slice(0, 5)}`;
      const origin = insertOriginM();
      const spec: Record<string, unknown> = {
        assembly_id: asmId,
        origin_xy_m: [origin[0], origin[1]],
        missing_evidence: ["Site borehole exploration log not site-verified"],
      };
      if (sysKind === "shallow") spec.footing_type = subType;
      else if (sysKind === "deep") spec.system_type = subType;
      else spec.wall_type = subType;

      const res = await api.post<{ components: EditableModelComponent[]; ground_elev_m: number }>(
        "/api/catalog/geotech/generate",
        { kind: sysKind, spec },
      );
      if (res?.components?.length && editor.insertUniversalComponents(res.components)) {
        setStatusMessage(`Generated terrain-anchored ${subType.replaceAll("_", " ")} (${res.components.length} items)`);
      }
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : "Could not generate foundation system");
    } finally {
      setGeoBusy(false);
    }
  };

  const handleInsertSingleStructural = () => {
    if (!activeStrItem || !activeStrVariant) return;
    const comp = buildStructuralComponent({
      catalogId: activeStrItem.catalog_id,
      componentId: `str-${activeStrVariant.variant_id}-${crypto.randomUUID().slice(0, 5)}`,
      variantId: activeStrVariant.variant_id,
      positionM: insertOriginM(),
    });
    if (editor.insertUniversalComponents([comp])) {
      setStatusMessage(`Inserted structural ${activeStrVariant.label}`);
    }
  };

  const handleGenerateStructuralFrame = async () => {
    if (!editor.document) return;
    setStrBusy(true);
    try {
      const [sysKind, subMode] = strPresetKind.split(":");
      const asmId = `str-${sysKind}-${crypto.randomUUID().slice(0, 5)}`;
      const origin = insertOriginM();
      const spec: Record<string, unknown> = { assembly_id: asmId, origin_m: origin };
      if (sysKind === "rcc") spec.slab_system = subMode;
      else if (sysKind === "peb") spec.support_type = subMode;
      else spec.roof_type = subMode;
      const res = await api.post<{ components: EditableModelComponent[]; node_count: number }>(
        "/api/catalog/structural/generate",
        { system: sysKind, spec },
      );
      if (res?.components?.length && editor.insertUniversalComponents(res.components)) {
        setStatusMessage(`Generated ${sysKind.toUpperCase()} frame (${res.components.length} members, ${res.node_count} nodes)`);
      }
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : "Could not generate structural frame");
    } finally {
      setStrBusy(false);
    }
  };

  const handleRunStructuralAnalysis = async () => {
    if (!editor.document) return;
    setStrBusy(true);
    try {
      const res = await editor.analyzeUniversalStructure({ lateralWindKn: strWindKn });
      if (res?.summary) {
        setStrAnalysisSummary({
          status: res.status,
          connected: Boolean(res.connectivity?.passed),
          maxUtilPct: Math.round((res.summary.maxUtilizationRatio ?? 0) * 100),
          maxDispMm: Math.max(res.maxLateralDispMm ?? 0, res.maxVerticalDispMm ?? 0),
          reactionFzKn: res.summary.supportReactionTotalFzKn ?? 0,
        });
        setStatusMessage(
          `Analysis ${res.status}: eq.=${res.equilibriumProof?.verified ? "OK" : "ERR"}, max util=${Math.round((res.summary.maxUtilizationRatio ?? 0) * 100)}%`,
        );
      }
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : "Could not run structural analysis");
    } finally {
      setStrBusy(false);
    }
  };

  const handleInsertSingleArch = () => {
    if (!activeArchItem || !activeArchVariant) return;
    const comp = buildArchComponent({
      catalogId: activeArchItem.catalog_id,
      componentId: `arch-${activeArchVariant.variant_id}-${crypto.randomUUID().slice(0, 5)}`,
      variantId: activeArchVariant.variant_id,
      positionM: insertOriginM(),
    });
    if (editor.insertUniversalComponents([comp])) {
      setStatusMessage(`Inserted architectural ${activeArchVariant.label}`);
    }
  };

  const handleGenerateArchBuilding = async () => {
    if (!editor.document) return;
    setArchBusy(true);
    try {
      const asmId = `arch-${archBuildingType}-${crypto.randomUUID().slice(0, 5)}`;
      const origin = insertOriginM();
      const res = await api.post<{
        components: EditableModelComponent[];
        schedules?: {
          summary: {
            total_doors: number;
            total_windows: number;
            total_glazing_sqm: number;
            total_net_wall_envelope_sqm: number;
            total_floor_finish_sqm: number;
          };
          egress_audit?: { passed: boolean };
        };
      }>("/api/catalog/arch/generate", {
        building_type: archBuildingType,
        spec: { assembly_id: asmId, floor_height_m: archFloorHeightM, origin_m: origin },
      });
      if (res?.components?.length && editor.insertUniversalComponents(res.components)) {
        if (res.schedules?.summary) {
          setArchScheduleSummary({
            doors: res.schedules.summary.total_doors,
            windows: res.schedules.summary.total_windows,
            glazingSqm: res.schedules.summary.total_glazing_sqm,
            netWallSqm: res.schedules.summary.total_net_wall_envelope_sqm,
            floorSqm: res.schedules.summary.total_floor_finish_sqm,
            egressOk: Boolean(res.schedules.egress_audit?.passed ?? true),
          });
        }
        setStatusMessage(`Generated ${archBuildingType} building (${res.components.length} coordinated elements)`);
      }
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : "Could not generate architectural building");
    } finally {
      setArchBusy(false);
    }
  };

  const handleResyncFloorHeight = async () => {
    if (!editor.document) return;
    setArchBusy(true);
    try {
      const res = await editor.updateArchFloorHeight(archFloorHeightM);
      if (res) {
        setStatusMessage(`Resynced ${res.updated_components} components & ${res.updated_walls} net walls to ${archFloorHeightM} m floor height`);
      }
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : "Could not resync floor height");
    } finally {
      setArchBusy(false);
    }
  };

  const handleInsertSingleMep = () => {
    if (!activeMepItem || !activeMepVariant) return;
    const comp = buildMepComponent({
      catalogId: activeMepItem.catalog_id,
      componentId: `mep-${activeMepVariant.variant_id}-${crypto.randomUUID().slice(0, 5)}`,
      variantId: activeMepVariant.variant_id,
      positionM: insertOriginM(),
    });
    if (editor.insertUniversalComponents([comp])) {
      setStatusMessage(`Inserted MEPF ${activeMepVariant.label}`);
    }
  };

  const handleGenerateMepNetwork = async () => {
    if (!editor.document) return;
    setMepBusy(true);
    try {
      const asmId = `mep-${crypto.randomUUID().slice(0, 5)}`;
      const origin = insertOriginM();
      const res = await api.post<{
        components: EditableModelComponent[];
        coordination_audit?: {
          passed: boolean;
          clash_count: number;
          hard_clash_count: number;
          clearance_breaches: unknown[];
          connected_ports: number;
        };
      }>("/api/catalog/mep/generate", {
        spec: { assembly_id: asmId, floors: mepFloors, origin_m: origin },
      });
      if (res?.components?.length && editor.insertUniversalComponents(res.components)) {
        if (res.coordination_audit) {
          setMepAuditSummary({
            passed: res.coordination_audit.passed,
            clashes: res.coordination_audit.clash_count,
            hardClashes: res.coordination_audit.hard_clash_count,
            clearanceBreaches: res.coordination_audit.clearance_breaches?.length ?? 0,
            connectedPorts: res.coordination_audit.connected_ports,
          });
        }
        setStatusMessage(`Generated coordinated MEPF networks (${res.components.length} components)`);
      }
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : "Could not generate MEPF network");
    } finally {
      setMepBusy(false);
    }
  };

  const handleAuditMepCoordination = async () => {
    if (!editor.document) return;
    setMepBusy(true);
    try {
      const res = await api.post<{
        passed: boolean;
        clash_count: number;
        hard_clash_count: number;
        clearance_breaches: unknown[];
        connected_ports: number;
      }>("/api/catalog/mep/audit", {
        components: editor.document.components,
      });
      if (res) {
        setMepAuditSummary({
          passed: res.passed,
          clashes: res.clash_count,
          hardClashes: res.hard_clash_count,
          clearanceBreaches: res.clearance_breaches?.length ?? 0,
          connectedPorts: res.connected_ports,
        });
        setStatusMessage(`MEPF Audit ${res.passed ? "PASS" : "CLASH/CLEARANCE WARNINGS"} (${res.hard_clash_count} hard clashes, ${res.clearance_breaches?.length ?? 0} clearance breaches)`);
      }
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : "Could not audit MEPF coordination");
    } finally {
      setMepBusy(false);
    }
  };

  const handleInsertSingleTransport = () => {
    if (!activeTrItem || !activeTrVariant) return;
    const comp = buildTransportComponent({
      catalogId: activeTrItem.catalog_id,
      componentId: `tr-${activeTrVariant.variant_id}-${crypto.randomUUID().slice(0, 5)}`,
      variantId: activeTrVariant.variant_id,
      positionM: insertOriginM(),
      superelevationPct: trSuperelevationPct,
    });
    if (editor.insertUniversalComponents([comp])) {
      setStatusMessage(`Inserted ${activeTrVariant.label}`);
    }
  };

  const handleGenerateTransport = async () => {
    if (!editor.document) return;
    setTrBusy(true);
    try {
      const origin = insertOriginM();
      const res = await api.post<{
        system: string;
        alignment_summary?: { total_length_m?: number };
        quantities_summary?: { component_count?: number; total_volume_m3?: number; total_mass_tons?: number };
        components: EditableModelComponent[];
      }>("/api/catalog/transport/generate", {
        system: trSystem,
        spec: {
          alignment: {
            waypoints_xy: [
              [origin[0], origin[1]],
              [origin[0] + 60, origin[1]],
              [origin[0] + 120, origin[1] + 25],
            ],
            curve_radius_m: trCurveRadiusM,
            grade_pct: trGradePct,
            superelevation_pct: trSuperelevationPct,
            station_interval_m: trStationIntervalM,
          },
        },
      });
      if (res?.components?.length && editor.insertUniversalComponents(res.components)) {
        setTrLastDoc(res as unknown as Record<string, unknown>);
        setTrSummary({
          system: res.system,
          totalLengthM: res.alignment_summary?.total_length_m ?? 0,
          componentCount: res.quantities_summary?.component_count ?? res.components.length,
          totalVolumeM3: res.quantities_summary?.total_volume_m3 ?? 0,
          totalMassTons: res.quantities_summary?.total_mass_tons ?? 0,
        });
        setStatusMessage(`Generated ${res.system} alignment assembly (${res.components.length} components)`);
      }
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : "Could not generate transport corridor");
    } finally {
      setTrBusy(false);
    }
  };

  const handleUpdateTransportAlignment = async () => {
    if (!editor.document || !trLastDoc) return;
    setTrBusy(true);
    try {
      const res = await api.post<{
        system: string;
        alignment_summary?: { total_length_m?: number };
        quantities_summary?: { component_count?: number; total_volume_m3?: number; total_mass_tons?: number };
        components: EditableModelComponent[];
      }>("/api/catalog/transport/update-alignment", {
        document: trLastDoc,
        alignment_patch: {
          curve_radius_m: trCurveRadiusM,
          grade_pct: trGradePct,
          superelevation_pct: trSuperelevationPct,
          station_interval_m: trStationIntervalM,
        },
      });
      if (res?.components?.length) {
        editor.insertUniversalComponents(res.components);
        setTrLastDoc(res as unknown as Record<string, unknown>);
        setTrSummary({
          system: res.system,
          totalLengthM: res.alignment_summary?.total_length_m ?? 0,
          componentCount: res.quantities_summary?.component_count ?? res.components.length,
          totalVolumeM3: res.quantities_summary?.total_volume_m3 ?? 0,
          totalMassTons: res.quantities_summary?.total_mass_tons ?? 0,
        });
        setStatusMessage(`Updated ${res.system} alignment: R=${trCurveRadiusM}m, grade=${trGradePct}%`);
      }
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : "Could not update transport alignment");
    } finally {
      setTrBusy(false);
    }
  };

  const handleInsertSingleSpecialInfra = () => {
    if (!activeSiItem || !activeSiVariant) return;
    const comp = buildSpecialInfraComponent({
      catalogId: activeSiItem.catalog_id,
      componentId: `si-${activeSiVariant.variant_id}-${crypto.randomUUID().slice(0, 5)}`,
      variantId: activeSiVariant.variant_id,
      positionM: insertOriginM(),
    });
    if (editor.insertUniversalComponents([comp])) {
      setStatusMessage(`Inserted ${activeSiVariant.label}`);
    }
  };

  const handleGenerateSpecialInfra = async () => {
    if (!editor.document) return;
    setSiBusy(true);
    try {
      const origin = insertOriginM();
      const res = await api.post<{
        system: string;
        quantities_summary?: { component_count?: number; total_volume_m3?: number; total_mass_tons?: number };
        components: EditableModelComponent[];
      }>("/api/catalog/special-infra/generate", {
        system: siSystem,
        spec: { origin_m: origin },
      });
      if (res?.components?.length && editor.insertUniversalComponents(res.components)) {
        setSiSummary({
          system: res.system,
          componentCount: res.quantities_summary?.component_count ?? res.components.length,
          totalVolumeM3: res.quantities_summary?.total_volume_m3 ?? 0,
          totalMassTons: res.quantities_summary?.total_mass_tons ?? 0,
        });
        setStatusMessage(`Generated ${res.system} infrastructure system (${res.components.length} components)`);
      }
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : "Could not generate specialized infrastructure");
    } finally {
      setSiBusy(false);
    }
  };

  const handleViewportResolutionChange = (res: RenderResolution) => {
    setRenderResolution(res);
    if (editor.document?.components?.length) {
      const updated = setComponentsRenderResolution(editor.document.components, res);
      editor.insertUniversalComponents(updated);
    }
    setStatusMessage(`Viewport resolution set to '${res}' (LOD & quantities unchanged)`);
  };

  const handleInsertTempWork = () => {
    if (!activeTwItem || !activeTwVariant) return;
    const comp = buildTempWorkComponent({
      catalogId: activeTwItem.catalog_id,
      componentId: `tw-${activeTwVariant.variant_id}-${crypto.randomUUID().slice(0, 5)}`,
      variantId: activeTwVariant.variant_id,
      positionM: insertOriginM(),
    });
    if (editor.insertUniversalComponents([comp])) {
      setStatusMessage(`Inserted ${activeTwVariant.label} (Days ${activeTwVariant.install_day}-${activeTwVariant.removal_day})`);
    }
  };

  const handleRunExtendedBimAnd4d = async () => {
    if (!editor.document) return;
    setBimBusy(true);
    try {
      const [coordRes, schedRes] = await Promise.all([
        api.post<{
          passed: boolean;
          summary: { hard_clashes?: number; duplicate_count?: number; disconnected_count?: number };
        }>("/api/catalog/bim/coordinate-extended", { components: editor.document.components }),
        api.post<{
          time_linked_boq: { earned_value_pct: number; completed_cost_usd: number };
        }>("/api/catalog/bim/4d-schedule", { components: editor.document.components, simulation_day: simDay4d }),
      ]);
      setBimSummary({
        passed: coordRes?.passed,
        clashes: coordRes?.summary?.hard_clashes ?? 0,
        duplicates: coordRes?.summary?.duplicate_count ?? 0,
        disconnected: coordRes?.summary?.disconnected_count ?? 0,
        earnedValuePct: schedRes?.time_linked_boq?.earned_value_pct ?? 0,
        completedCostUsd: schedRes?.time_linked_boq?.completed_cost_usd ?? 0,
      });
      setStatusMessage(`BIM Coordination ${coordRes?.passed ? "PASS" : "ISSUES"} · Day ${simDay4d} EV ${schedRes?.time_linked_boq?.earned_value_pct ?? 0}%`);
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : "Could not run BIM coordination & 4D audit");
    } finally {
      setBimBusy(false);
    }
  };

  const applyDeliverablesResponse = (res: {
    structure_label?: string;
    engineering_review?: { signoff_status?: string; missing_inputs?: unknown[] };
    boq_and_cost?: { currency?: string; estimated_cost_local?: number };
    exports_summary?: { step_bytes?: number; ifc4_bytes?: number; dxf_ga_bytes?: number; glb_bytes?: number };
    model?: { components?: EditableModelComponent[] };
  }) => {
    if (res?.model?.components?.length) {
      editor.insertUniversalComponents(res.model.components);
    }
    setReviewSummary({
      structureLabel: String(res.structure_label ?? "Project"),
      signoffStatus: String(res.engineering_review?.signoff_status ?? "PRELIMINARY_MISSING_INPUTS"),
      missingCount: res.engineering_review?.missing_inputs?.length ?? 0,
      currency: String(res.boq_and_cost?.currency ?? jurisdiction),
      costLocal: Number(res.boq_and_cost?.estimated_cost_local ?? 0),
      ifcBytes: Number(res.exports_summary?.ifc4_bytes ?? 0),
      stepBytes: Number(res.exports_summary?.step_bytes ?? 0),
      dxfBytes: Number(res.exports_summary?.dxf_ga_bytes ?? 0),
      glbBytes: Number(res.exports_summary?.glb_bytes ?? 0),
    });
  };

  const handleOrchestrateBrief = async () => {
    if (!editor.document) return;
    setRevBusy(true);
    try {
      const res = await api.post<Parameters<typeof applyDeliverablesResponse>[0]>("/api/catalog/assistant/orchestrate", {
        brief_text: assistantBrief,
        jurisdiction,
        soil_bearing_kpa: soilSbcKpa ? Number(soilSbcKpa) : null,
        wind_speed_ms: windSpeedMs ? Number(windSpeedMs) : null,
        seismic_zone: seismicZone || null,
        engineer_name: engineerName || null,
        signoff_requested: Boolean(engineerName),
      });
      applyDeliverablesResponse(res);
      setStatusMessage(`Orchestrated '${res.structure_label ?? assistantBrief}' (${res.engineering_review?.signoff_status ?? ""})`);
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : "Could not orchestrate brief");
    } finally {
      setRevBusy(false);
    }
  };

  const handleGenerateMasterStructure = async () => {
    if (!editor.document) return;
    setGenerationIssue(undefined);
    setGenerationEval(undefined);
    setRevBusy(true);
    try {
      const projectId = editor.document.project_id;
      if (projectId > 0) {
        const result = await api.post<{ scenario_id: number; status: string; engineering_evaluation?: unknown }>(`/api/projects/${projectId}/design/generate`, {
          intent: { master_registry_id: selectedMasterId, execution_mode: "sync_revision", design_basis: {
            jurisdiction, soil_bearing_kpa: soilSbcKpa ? Number(soilSbcKpa) : null,
            wind_speed_ms: windSpeedMs ? Number(windSpeedMs) : null, seismic_zone: seismicZone || null,
          } },
        });
        const evalSummary = readGenerationEvaluation(result.engineering_evaluation);
        if (evalSummary) setGenerationEval(evalSummary);
        if (result.status === "completed") {
          const detail = { projectId, scenarioId: result.scenario_id };
          window.dispatchEvent(new CustomEvent("geoai:concept-built", { detail }));
          window.dispatchEvent(new CustomEvent("geoai:model-updated", { detail }));
          setStatusMessage(`Generated ${selectedMasterId} (scenario #${result.scenario_id})`);
        }
        return;
      }
      const gen = await api.post<{ components?: EditableModelComponent[]; structure_label?: string }>("/api/catalog/master-structures/generate", {
        registry_id: selectedMasterId,
      });
      if (gen?.components?.length) {
        editor.insertUniversalComponents(gen.components);
        const pkg = await api.post<Parameters<typeof applyDeliverablesResponse>[0]>("/api/catalog/engineering/deliverables-package", {
          document: gen,
          brief: {
            project_name: gen.structure_label ?? selectedMasterId,
            jurisdiction,
            soil_bearing_kpa: soilSbcKpa ? Number(soilSbcKpa) : null,
            wind_speed_ms: windSpeedMs ? Number(windSpeedMs) : null,
            seismic_zone: seismicZone || null,
            engineer_name: engineerName || null,
            signoff_requested: Boolean(engineerName),
          },
        });
        applyDeliverablesResponse(pkg);
        setStatusMessage(`Generated ${gen.structure_label ?? selectedMasterId} + Deliverables Package`);
      }
    } catch (err) {
      const issue = err instanceof ApiError ? routingIssue(err.detail) : undefined;
      if (issue) setGenerationIssue(issue);
      else setStatusMessage(err instanceof Error ? err.message : "Could not generate master structure");
    } finally {
      setRevBusy(false);
    }
  };

  return (
    <section className="space-y-3 p-3" aria-label="Universal Component Catalog">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Package className="size-4 text-primary" />
          <div>
            <h3 className="text-sm font-semibold">Universal Component Library</h3>
            <p className="text-[10px] text-muted-foreground">
              Hardware, Rebar/PT, Geotech &amp; {COVERAGE_REGISTRY_SUMMARY.total_registry_entries} tracked items
            </p>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-1 rounded-md border border-border bg-black/20 p-1">
        <button
          type="button"
          onClick={() => setViewMode("hardware")}
          className={`flex items-center justify-center gap-1 rounded px-1.5 py-1 text-[11px] transition ${
            viewMode === "hardware"
              ? "bg-primary/15 font-semibold text-primary"
              : "text-muted-foreground hover:text-foreground"
          }`}
        >
          <Wrench className="size-3" /> Hardware &amp; Plates
        </button>
        <button
          type="button"
          onClick={() => setViewMode("detailing")}
          className={`flex items-center justify-center gap-1 rounded px-1.5 py-1 text-[11px] transition ${
            viewMode === "detailing"
              ? "bg-primary/15 font-semibold text-primary"
              : "text-muted-foreground hover:text-foreground"
          }`}
        >
          <ShieldAlert className="size-3" /> Rebar &amp; PT
        </button>
        <button
          type="button"
          onClick={() => setViewMode("geotech")}
          className={`flex items-center justify-center gap-1 rounded px-1.5 py-1 text-[11px] transition ${
            viewMode === "geotech"
              ? "bg-primary/15 font-semibold text-primary"
              : "text-muted-foreground hover:text-foreground"
          }`}
        >
          <Mountain className="size-3" /> Terrain &amp; Found
        </button>
        <button
          type="button"
          onClick={() => setViewMode("structural")}
          className={`flex items-center justify-center gap-1 rounded px-1.5 py-1 text-[11px] transition ${
            viewMode === "structural"
              ? "bg-primary/15 font-semibold text-primary"
              : "text-muted-foreground hover:text-foreground"
          }`}
        >
          <Building2 className="size-3" /> Structural Frame
        </button>
        <button
          type="button"
          onClick={() => setViewMode("arch")}
          className={`flex items-center justify-center gap-1 rounded px-1.5 py-1 text-[11px] transition ${
            viewMode === "arch"
              ? "bg-primary/15 font-semibold text-primary"
              : "text-muted-foreground hover:text-foreground"
          }`}
        >
          <DoorOpen className="size-3" /> Arch &amp; Envelope
        </button>
        <button
          type="button"
          onClick={() => setViewMode("mep")}
          className={`flex items-center justify-center gap-1 rounded px-1.5 py-1 text-[11px] transition ${
            viewMode === "mep"
              ? "bg-primary/15 font-semibold text-primary"
              : "text-muted-foreground hover:text-foreground"
          }`}
        >
          <Zap className="size-3" /> MEPF &amp; Smart
        </button>
        <button
          type="button"
          onClick={() => setViewMode("transport")}
          className={`flex items-center justify-center gap-1 rounded px-1.5 py-1 text-[11px] transition ${
            viewMode === "transport"
              ? "bg-primary/15 font-semibold text-primary"
              : "text-muted-foreground hover:text-foreground"
          }`}
        >
          <Route className="size-3" /> Transport &amp; Civil
        </button>
        <button
          type="button"
          onClick={() => setViewMode("special_infra")}
          className={`flex items-center justify-center gap-1 rounded px-1.5 py-1 text-[11px] transition ${
            viewMode === "special_infra"
              ? "bg-primary/15 font-semibold text-primary"
              : "text-muted-foreground hover:text-foreground"
          }`}
        >
          <Waves className="size-3" /> Hydraulic &amp; Energy
        </button>
        <button
          type="button"
          onClick={() => setViewMode("bim_lod_4d")}
          className={`flex items-center justify-center gap-1 rounded px-1.5 py-1 text-[11px] transition ${
            viewMode === "bim_lod_4d"
              ? "bg-primary/15 font-semibold text-primary"
              : "text-muted-foreground hover:text-foreground"
          }`}
        >
          <CalendarClock className="size-3" /> BIM, LOD &amp; 4D
        </button>
        <button
          type="button"
          onClick={() => setViewMode("review_10")}
          className={`flex items-center justify-center gap-1 rounded px-1.5 py-1 text-[11px] transition ${
            viewMode === "review_10"
              ? "bg-primary/15 font-semibold text-primary"
              : "text-muted-foreground hover:text-foreground"
          }`}
        >
          <CheckCircle2 className="size-3" /> Generate &amp; Review
        </button>
        <button
          type="button"
          onClick={() => setViewMode("registry")}
          className={`flex items-center justify-center gap-1 rounded px-1.5 py-1 text-[11px] transition ${
            viewMode === "registry"
              ? "bg-primary/15 font-semibold text-primary"
              : "text-muted-foreground hover:text-foreground"
          }`}
        >
          <Database className="size-3" /> Coverage Registry
        </button>
      </div>

      <div className="relative">
        <Search className="pointer-events-none absolute left-2.5 top-2.5 size-3.5 text-muted-foreground" />
        <Input
          aria-label="Search component library"
          className="h-8 pl-8 text-xs"
          placeholder={
            viewMode === "hardware"
              ? "Search M20 bolt, F436 washer, ISO 4014, anchor…"
              : viewMode === "detailing"
                ? "Search Fe500 rebar, 135° stirrup, PT duct, waterstop, coupler…"
                : viewMode === "geotech"
                  ? "Search sloped footing, bored pile, caisson, retaining wall…"
                  : viewMode === "structural"
                    ? "Search ISMB, PEB tapered, baseplate, glulam, CLT, dome…"
                    : viewMode === "arch"
                      ? "Search cavity wall, curtain wall, door, window, elevator, BMU…"
                      : viewMode === "mep"
                        ? "Search AHU, duct, MDB tray, chilled pipe, sprinkler, solar PV, BMS…"
                        : viewMode === "transport"
                          ? "Search PSC girder, TBM ring, 60E1 rail, PQC pavement, runway, PAPI…"
                          : viewMode === "special_infra"
                            ? "Search gravity dam, spillway, clarifier, tetrapod, silo, solar PV, WTG…"
                            : "Search 479 structures, 685 components, 197 assets…"
          }
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
      </div>

      {statusMessage && (
        <p role="status" className="rounded border border-primary/30 bg-primary/10 px-2.5 py-1.5 text-[11px] text-primary">
          {statusMessage}
        </p>
      )}

      {inspectorPreviewComponent && <ComponentPreview3D component={inspectorPreviewComponent} />}

      {viewMode === "hardware" ? (
        <div className="space-y-3">
          <div className="flex flex-wrap gap-1" role="group" aria-label="Hardware family filters">
            <button
              type="button"
              onClick={() => setFamilyFilter("")}
              className={`rounded-full border px-2 py-0.5 text-[10px] transition ${
                familyFilter === ""
                  ? "border-primary bg-primary/15 font-medium text-primary"
                  : "border-border text-muted-foreground hover:text-foreground"
              }`}
            >
              All
            </button>
            {HARDWARE_FAMILIES.map((fam) => (
              <button
                key={fam.id}
                type="button"
                onClick={() => setFamilyFilter(fam.id)}
                className={`rounded-full border px-2 py-0.5 text-[10px] transition ${
                  familyFilter === fam.id
                    ? "border-primary bg-primary/15 font-medium text-primary"
                    : "border-border text-muted-foreground hover:text-foreground"
                }`}
              >
                {fam.label}
              </button>
            ))}
          </div>

          <div className="max-h-40 space-y-1 overflow-y-auto rounded-md border border-border/80 bg-black/20 p-1.5">
            {filteredHardware.length === 0 ? (
              <p className="p-2 text-center text-[11px] text-muted-foreground">No matching hardware found.</p>
            ) : (
              filteredHardware.map((item) => (
                <button
                  key={item.catalog_id}
                  type="button"
                  onClick={() => handleSelectItem(item.catalog_id)}
                  className={`flex w-full items-center justify-between rounded px-2 py-1.5 text-left text-xs transition ${
                    activeItem?.catalog_id === item.catalog_id
                      ? "bg-primary/15 text-primary"
                      : "hover:bg-white/5"
                  }`}
                >
                  <span className="truncate font-medium">{item.name}</span>
                  <span className="ml-2 shrink-0 text-[10px] text-muted-foreground">
                    {item.variants.length} vars
                  </span>
                </button>
              ))
            )}
          </div>

          {activeItem && activeVariant && previewComponent?.universal && (
            <div className="space-y-2.5 rounded-lg border border-border bg-muted/30 p-2.5 text-xs">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <p className="font-semibold text-foreground">{activeItem.name}</p>
                  <p className="text-[10px] text-muted-foreground">
                    {activeItem.standards.join(" · ")} · {activeItem.ifc_entity}
                  </p>
                </div>
                <span className="rounded bg-primary/10 px-1.5 py-0.5 text-[10px] font-medium text-primary">
                  LOD {previewComponent.universal.bim.achieved_lod}
                </span>
              </div>

              <label className="block space-y-1 text-[11px]">
                <span className="text-muted-foreground">Standard Variant</span>
                <select
                  aria-label="Hardware variant"
                  className="w-full rounded border border-border bg-background px-2 py-1 text-xs"
                  value={activeVariant.variant_id}
                  onChange={(e) => setSelectedVariantId(e.target.value)}
                >
                  {activeItem.variants.map((v) => (
                    <option key={v.variant_id} value={v.variant_id}>
                      {v.label} ({v.variant_id})
                    </option>
                  ))}
                </select>
              </label>

              <dl className="grid grid-cols-2 gap-x-2 gap-y-1 rounded bg-black/20 px-2 py-1.5 text-[11px]">
                <div>
                  <dt className="text-[10px] text-muted-foreground">Grade / Finish</dt>
                  <dd className="truncate font-medium">
                    {previewComponent.universal.material.grade}
                  </dd>
                </div>
                <div>
                  <dt className="text-[10px] text-muted-foreground">Unit Mass</dt>
                  <dd className="font-medium tabular-nums">
                    {(previewComponent.universal.quantities.mass_kg * 1000).toFixed(1)} g
                  </dd>
                </div>
                {activeVariant.diameter_mm != null && (
                  <div>
                    <dt className="text-[10px] text-muted-foreground">Diameter × Length</dt>
                    <dd className="tabular-nums">
                      Ø{activeVariant.diameter_mm} × {activeVariant.length_mm ?? activeVariant.nut_height_mm ?? "—"} mm
                    </dd>
                  </div>
                )}
                {activeVariant.tensile_strength_mpa != null && (
                  <div>
                    <dt className="text-[10px] text-muted-foreground">Tensile / Shear</dt>
                    <dd className="tabular-nums">
                      {activeVariant.tensile_strength_mpa} MPa
                      {activeVariant.shear_capacity_kn != null ? ` / ${activeVariant.shear_capacity_kn} kN` : ""}
                    </dd>
                  </div>
                )}
              </dl>

              <div className="flex flex-wrap gap-1.5">
                <Button size="sm" className="h-7 flex-1 text-xs" disabled={hardwareDocsDisabled} onClick={handleInsertSingle}>
                  Insert Single
                </Button>
                {editor.selected && (
                  <>
                    <Button
                      size="sm"
                      variant="secondary"
                      className="h-7 text-xs"
                      disabled={hardwareDocsDisabled}
                      onClick={handleReplaceSelected}
                      title="Replace selected component SKU while preserving placement & ID"
                    >
                      <RefreshCw className="mr-1 size-3" /> Replace
                    </Button>
                    <Button
                      size="sm"
                      variant="secondary"
                      className="h-7 text-xs"
                      disabled={hardwareDocsDisabled}
                      onClick={() => editor.duplicateSelected()}
                    >
                      <Copy className="mr-1 size-3" /> Duplicate
                    </Button>
                  </>
                )}
              </div>

              <details className="rounded border border-border/70 bg-black/15 px-2 py-1.5">
                <summary className="cursor-pointer text-[11px] font-medium">
                  Array Placement &amp; Bolted Plate Assembly
                </summary>
                <div className="mt-2 space-y-2">
                  <div className="grid grid-cols-3 gap-1.5">
                    <label className="text-[10px]">
                      Rows
                      <Input
                        aria-label="Array rows"
                        type="number"
                        min={1}
                        max={20}
                        className="h-7 text-xs"
                        value={arrayRows}
                        onChange={(e) => setArrayRows(Math.max(1, Number(e.target.value) || 1))}
                      />
                    </label>
                    <label className="text-[10px]">
                      Cols
                      <Input
                        aria-label="Array columns"
                        type="number"
                        min={1}
                        max={20}
                        className="h-7 text-xs"
                        value={arrayCols}
                        onChange={(e) => setArrayCols(Math.max(1, Number(e.target.value) || 1))}
                      />
                    </label>
                    <label className="text-[10px]">
                      Pitch (m)
                      <Input
                        aria-label="Array spacing"
                        type="number"
                        min={0.02}
                        step={0.02}
                        className="h-7 text-xs"
                        value={arraySpacingM}
                        onChange={(e) => setArraySpacingM(Math.max(0.02, Number(e.target.value) || 0.15))}
                      />
                    </label>
                  </div>
                  <Button
                    size="sm"
                    variant="secondary"
                    className="h-7 w-full text-xs"
                    disabled={hardwareDocsDisabled}
                    onClick={handleInsertArray}
                  >
                    <Layers className="mr-1 size-3" /> Insert {arrayRows}×{arrayCols} Array
                  </Button>

                  <div className="border-t border-border/60 pt-2">
                    <p className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
                      Complete Bolted Plate Stack
                    </p>
                    {plateItem && (
                      <label className="mb-1.5 block text-[10px]">
                        Plate Variant
                        <select
                          aria-label="Assembly plate variant"
                          className="mt-0.5 w-full rounded border border-border bg-background px-2 py-1 text-xs"
                          value={plateVariantId}
                          onChange={(e) => setPlateVariantId(e.target.value)}
                        >
                          {plateItem.variants.map((v) => (
                            <option key={v.variant_id} value={v.variant_id}>
                              {v.label}
                            </option>
                          ))}
                        </select>
                      </label>
                    )}
                    <div className="mb-2 flex flex-wrap gap-2 text-[10px]">
                      <label className="flex items-center gap-1">
                        <input
                          type="checkbox"
                          checked={includeTopWasher}
                          onChange={(e) => setIncludeTopWasher(e.target.checked)}
                        />
                        Top Washer
                      </label>
                      <label className="flex items-center gap-1">
                        <input
                          type="checkbox"
                          checked={includeBottomWasher}
                          onChange={(e) => setIncludeBottomWasher(e.target.checked)}
                        />
                        Bottom Washer
                      </label>
                      <label className="flex items-center gap-1">
                        <input
                          type="checkbox"
                          checked={includeNut}
                          onChange={(e) => setIncludeNut(e.target.checked)}
                        />
                        Hex Nut
                      </label>
                    </div>
                    <Button
                      size="sm"
                      className="h-7 w-full text-xs"
                      disabled={hardwareDocsDisabled}
                      onClick={handleInsertBoltedAssembly}
                    >
                      <Boxes className="mr-1 size-3" /> Insert Bolted Plate Assembly
                    </Button>
                  </div>
                </div>
              </details>
            </div>
          )}
        </div>
      ) : viewMode === "detailing" ? (
        <div className="space-y-3 text-xs">
          <div className="space-y-2 rounded-lg border border-primary/25 bg-primary/[0.04] p-2.5">
            <div className="flex items-center justify-between gap-2">
              <span className="font-semibold">Reinforced &amp; PT Member Generator</span>
              <Button
                size="sm"
                variant="secondary"
                className="h-6 px-2 text-[10px]"
                onClick={() => setXrayMode(xrayMode === "concrete" ? "off" : "concrete")}
              >
                <Eye className="mr-1 size-3" /> {xrayMode === "concrete" ? "Exit Concrete X-Ray" : "Concrete X-Ray"}
              </Button>
            </div>
            <div className="flex gap-1.5">
              <select
                aria-label="Detailing member type"
                className="min-w-0 flex-1 rounded border border-border bg-background px-2 py-1 text-xs"
                value={detAssemblyKind}
                onChange={(e) => setDetAssemblyKind(e.target.value)}
              >
                <option value="beam">Reinforced Beam (135° Stirrups)</option>
                <option value="column">Reinforced Column (Ties / Spiral + Couplers)</option>
                <option value="slab">Two-Way Slab + Top Chairs</option>
                <option value="pile_cap">Pile Cap + Starter Dowels</option>
                <option value="footing">Isolated Pad Footing + Starters</option>
                <option value="shear_wall">Shear Wall w/ Boundary Elements</option>
                <option value="pile">Bored Pile / Helical Shaft Cage</option>
                <option value="prestressed_girder">Prestressed Girder (Parabolic PT)</option>
                <option value="joint_interface">Joint Waterstop, Dowels &amp; Precast Embeds</option>
              </select>
              <Button
                size="sm"
                className="h-7 text-xs"
                disabled={hardwareDocsDisabled || detBusy}
                onClick={() => { void handleGenerateDetailingAssembly(); }}
              >
                {detBusy ? "Generating…" : "Generate"}
              </Button>
            </div>
          </div>

          <div className="flex flex-wrap gap-1" role="group" aria-label="Detailing family filters">
            <button
              type="button"
              onClick={() => setDetailingFamilyFilter("")}
              className={`rounded-full border px-2 py-0.5 text-[10px] ${
                detailingFamilyFilter === "" ? "border-primary bg-primary/15 font-medium text-primary" : "border-border text-muted-foreground"
              }`}
            >
              All
            </button>
            {DETAILING_FAMILIES.map((fam) => (
              <button
                key={fam.id}
                type="button"
                onClick={() => setDetailingFamilyFilter(fam.id)}
                className={`rounded-full border px-2 py-0.5 text-[10px] ${
                  detailingFamilyFilter === fam.id ? "border-primary bg-primary/15 font-medium text-primary" : "border-border text-muted-foreground"
                }`}
              >
                {fam.label}
              </button>
            ))}
          </div>

          <div className="max-h-36 space-y-1 overflow-y-auto rounded-md border border-border/80 bg-black/20 p-1.5">
            {filteredDetailing.map((item) => (
              <button
                key={item.catalog_id}
                type="button"
                onClick={() => {
                  setSelectedDetailingId(item.catalog_id);
                  if (item.variants[0]) setSelectedDetailingVariantId(item.variants[0].variant_id);
                }}
                className={`flex w-full items-center justify-between rounded px-2 py-1 text-left text-xs ${
                  activeDetailingItem?.catalog_id === item.catalog_id ? "bg-primary/15 text-primary" : "hover:bg-white/5"
                }`}
              >
                <span className="truncate font-medium">{item.name}</span>
                <span className="ml-2 shrink-0 text-[10px] text-muted-foreground">{item.variants.length} vars</span>
              </button>
            ))}
          </div>

          {activeDetailingItem && activeDetailingVariant && (
            <div className="space-y-2 rounded border border-border bg-muted/30 p-2">
              <div className="flex items-center justify-between">
                <span className="font-semibold">{activeDetailingItem.name}</span>
                <span className="text-[10px] text-muted-foreground">{activeDetailingItem.ifc_entity}</span>
              </div>
              <select
                aria-label="Detailing variant"
                className="w-full rounded border border-border bg-background px-2 py-1 text-xs"
                value={activeDetailingVariant.variant_id}
                onChange={(e) => setSelectedDetailingVariantId(e.target.value)}
              >
                {activeDetailingItem.variants.map((v) => (
                  <option key={v.variant_id} value={v.variant_id}>{v.label}</option>
                ))}
              </select>
              <Button size="sm" className="h-7 w-full text-xs" disabled={hardwareDocsDisabled} onClick={handleInsertSingleDetailing}>
                Insert Detailing Component
              </Button>
            </div>
          )}

          <RebarDetailingWorkspacePanel
            editor={editor}
            codeProfileId={detCodeProfile}
            onCodeProfileChange={setDetCodeProfile}
            onStatusMessage={setStatusMessage}
          />
        </div>
      ) : viewMode === "geotech" ? (
        <div className="space-y-3 text-xs">
          <div className="space-y-2 rounded-lg border border-primary/25 bg-primary/[0.04] p-2.5" aria-label="Subsurface inspection controls">
            <div className="flex items-center justify-between">
              <span className="font-semibold">Subsurface Inspection</span>
              <span className="text-[10px] tabular-nums text-muted-foreground">Ground Opacity {Math.round(groundOpacity * 100)}%</span>
            </div>
            <input
              aria-label="Ground opacity slider"
              type="range"
              min={0.1}
              max={1.0}
              step={0.05}
              value={groundOpacity}
              onChange={(e) => setGroundOpacity(Number(e.target.value))}
              className="w-full accent-primary"
            />
            <div className="flex gap-1.5">
              <Button
                size="sm"
                variant={viewportClip.mode === "vertical" ? "default" : "secondary"}
                className="h-6 flex-1 px-2 text-[10px]"
                onClick={() => setViewportClip({ ...viewportClip, mode: viewportClip.mode === "vertical" ? "off" : "vertical" })}
              >
                <Scissors className="mr-1 size-3" /> {viewportClip.mode === "vertical" ? "Clear V Cut" : "Section V (X)"}
              </Button>
              <Button
                size="sm"
                variant={viewportClip.mode === "horizontal" ? "default" : "secondary"}
                className="h-6 flex-1 px-2 text-[10px]"
                onClick={() => setViewportClip({ ...viewportClip, mode: viewportClip.mode === "horizontal" ? "off" : "horizontal" })}
              >
                <Scissors className="mr-1 size-3" /> {viewportClip.mode === "horizontal" ? "Clear H Cut" : "Section H (Z)"}
              </Button>
            </div>
          </div>

          <details className="rounded border border-border/80 bg-black/20 p-2">
            <summary className="cursor-pointer text-[11px] font-semibold">
              Survey CSV, Boreholes &amp; Strata ({geoCrs})
            </summary>
            <div className="mt-2 space-y-1.5">
              <div className="grid grid-cols-2 gap-1.5">
                <Input aria-label="Coordinate system CRS" className="h-7 text-[11px]" value={geoCrs} onChange={(e) => setGeoCrs(e.target.value)} />
                <Input aria-label="Groundwater elevation m" type="number" step={0.5} className="h-7 text-[11px]" value={geoWaterElevM} onChange={(e) => setGeoWaterElevM(Number(e.target.value))} />
              </div>
              <textarea
                aria-label="Survey CSV points"
                rows={3}
                className="w-full rounded border border-border bg-background p-1.5 font-mono text-[10px]"
                value={surveyCsv}
                onChange={(e) => setSurveyCsv(e.target.value)}
              />
              <Button size="sm" className="h-7 w-full text-xs" disabled={hardwareDocsDisabled || geoBusy} onClick={() => { void handleBuildTerrain(); }}>
                {geoBusy ? "Processing…" : "Build Terrain, Strata & Water Table"}
              </Button>
            </div>
          </details>

          <div className="space-y-2 rounded-lg border border-border bg-muted/30 p-2.5">
            <span className="block text-[11px] font-semibold">Terrain-Anchored Foundation / Wall</span>
            <select
              aria-label="Geotech system preset"
              className="w-full rounded border border-border bg-background px-2 py-1 text-xs"
              value={geoPresetKind}
              onChange={(e) => setGeoPresetKind(e.target.value)}
            >
              <option value="shallow:isolated_sloped">Shallow Sloped Pad Footing</option>
              <option value="shallow:raft">Shallow Concrete Raft Slab</option>
              <option value="deep:pile_group_bored">Deep Bored Pile Group + Cap</option>
              <option value="deep:helical_pile">Helical Screw Pile Group</option>
              <option value="deep:caisson_well">Open Well Caisson</option>
              <option value="retaining:cantilever">Cantilever Retaining Wall + Drain</option>
              <option value="retaining:sheet_pile_anchored">Anchored Sheet-Pile Wall</option>
            </select>
            <div className="flex gap-1.5">
              <Button size="sm" className="h-7 flex-1 text-xs" disabled={hardwareDocsDisabled || geoBusy} onClick={() => { void handleGenerateGeotechSystem(); }}>
                Generate System
              </Button>
              <Button size="sm" variant="secondary" className="h-7 text-xs" disabled={hardwareDocsDisabled || geoBusy} onClick={() => { void editor.recalculateTerrainFoundations({ groundDeltaM: 1.0 }); }}>
                Recalc (+1m Fill)
              </Button>
            </div>
          </div>

          <div className="flex flex-wrap gap-1" role="group" aria-label="Geotech family filters">
            <button
              type="button"
              onClick={() => setGeoFamilyFilter("")}
              className={`rounded-full border px-2 py-0.5 text-[10px] ${
                geoFamilyFilter === "" ? "border-primary bg-primary/15 font-medium text-primary" : "border-border text-muted-foreground"
              }`}
            >
              All
            </button>
            {GEOTECH_FAMILIES.map((fam) => (
              <button
                key={fam.id}
                type="button"
                onClick={() => setGeoFamilyFilter(fam.id)}
                className={`rounded-full border px-2 py-0.5 text-[10px] ${
                  geoFamilyFilter === fam.id ? "border-primary bg-primary/15 font-medium text-primary" : "border-border text-muted-foreground"
                }`}
              >
                {fam.label}
              </button>
            ))}
          </div>

          <div className="max-h-32 space-y-1 overflow-y-auto rounded-md border border-border/80 bg-black/20 p-1.5">
            {filteredGeotech.map((item) => (
              <button
                key={item.catalog_id}
                type="button"
                onClick={() => {
                  setSelectedGeoId(item.catalog_id);
                  if (item.variants[0]) setSelectedGeoVariantId(item.variants[0].variant_id);
                }}
                className={`flex w-full items-center justify-between rounded px-2 py-1 text-left text-xs ${
                  activeGeoItem?.catalog_id === item.catalog_id ? "bg-primary/15 text-primary" : "hover:bg-white/5"
                }`}
              >
                <span className="truncate font-medium">{item.name}</span>
                <span className="ml-2 shrink-0 text-[10px] text-muted-foreground">{item.variants.length} vars</span>
              </button>
            ))}
          </div>

          {activeGeoItem && activeGeoVariant && (
            <div className="space-y-1.5 rounded border border-border bg-muted/30 p-2">
              <select
                aria-label="Geotech variant"
                className="w-full rounded border border-border bg-background px-2 py-1 text-xs"
                value={activeGeoVariant.variant_id}
                onChange={(e) => setSelectedGeoVariantId(e.target.value)}
              >
                {activeGeoItem.variants.map((v) => (
                  <option key={v.variant_id} value={v.variant_id}>{v.label}</option>
                ))}
              </select>
              <Button size="sm" className="h-7 w-full text-xs" disabled={hardwareDocsDisabled} onClick={handleInsertSingleGeotech}>
                Insert Geotech Component
              </Button>
            </div>
          )}
        </div>
      ) : viewMode === "structural" ? (
        <div className="space-y-3 text-xs">
          <div className="space-y-2 rounded-lg border border-primary/25 bg-primary/[0.04] p-2.5" aria-label="Primary structural frame generator">
            <div className="flex items-center justify-between">
              <span className="font-semibold">Frame &amp; Long-Span Generator</span>
              <span className="text-[10px] text-muted-foreground">LOD 400</span>
            </div>
            <div className="grid grid-cols-3 gap-1.5">
              <select
                aria-label="Structural system preset"
                className="col-span-2 rounded border border-border bg-background px-2 py-1 text-[11px]"
                value={strPresetKind}
                onChange={(e) => setStrPresetKind(e.target.value)}
              >
                <option value="rcc:two_way_solid">RCC Frame (2-Way Slab &amp; Core)</option>
                <option value="rcc:flat_drop_panel">RCC Flat Slab + Drop Panels</option>
                <option value="peb:pinned">Steel PEB Shed (Pinned Bases)</option>
                <option value="peb:fixed">Steel PEB Shed (Fixed Bases)</option>
                <option value="longspan:glulam_clt_hall">Glulam Arch + CLT Roof Hall</option>
                <option value="longspan:ribbed_space_dome">MERO Space-Frame Dome</option>
                <option value="longspan:hypar_tensile_canopy">Hypar / PTFE Tensile Canopy</option>
              </select>
              <Input
                aria-label="Wind lateral load kN"
                type="number"
                step={5}
                className="h-7 text-[11px]"
                value={strWindKn}
                onChange={(e) => setStrWindKn(Number(e.target.value))}
              />
            </div>
            <div className="flex gap-1.5">
              <Button size="sm" className="h-7 flex-1 text-[11px]" disabled={hardwareDocsDisabled || strBusy} onClick={handleGenerateStructuralFrame}>
                Generate Frame
              </Button>
              <Button size="sm" variant="secondary" className="h-7 flex-1 text-[11px]" disabled={hardwareDocsDisabled || strBusy} onClick={handleRunStructuralAnalysis}>
                Analyze 3D Frame
              </Button>
            </div>
            {strAnalysisSummary && (
              <div role="status" aria-label="Structural analysis readout" className="grid grid-cols-2 gap-1 rounded bg-black/25 px-2 py-1.5 text-[10px]">
                <div>Status: <strong>{strAnalysisSummary.status}</strong> ({strAnalysisSummary.connected ? "Connected" : "Gaps"})</div>
                <div>Max Util: <strong>{strAnalysisSummary.maxUtilPct}%</strong></div>
                <div>Max Disp: <strong>{strAnalysisSummary.maxDispMm.toFixed(1)} mm</strong></div>
                <div>ΣFz Rxn: <strong>{strAnalysisSummary.reactionFzKn.toFixed(1)} kN</strong></div>
              </div>
            )}
          </div>

          <div className="flex flex-wrap gap-1" role="group" aria-label="Structural family filters">
            <button
              type="button"
              onClick={() => setStrFamilyFilter("")}
              className={`rounded-full border px-2 py-0.5 text-[10px] ${strFamilyFilter === "" ? "border-primary bg-primary/15 font-medium text-primary" : "border-border text-muted-foreground"}`}
            >
              All
            </button>
            {STRUCTURAL_FAMILIES.map((fam) => (
              <button
                key={fam.id}
                type="button"
                onClick={() => setStrFamilyFilter(fam.id)}
                className={`rounded-full border px-2 py-0.5 text-[10px] ${strFamilyFilter === fam.id ? "border-primary bg-primary/15 font-medium text-primary" : "border-border text-muted-foreground"}`}
              >
                {fam.label}
              </button>
            ))}
          </div>

          <div className="max-h-36 space-y-1 overflow-y-auto rounded border border-border/80 bg-black/20 p-1.5">
            {filteredStructural.map((item) => (
              <button
                key={item.catalog_id}
                type="button"
                onClick={() => {
                  setSelectedStrId(item.catalog_id);
                  if (item.variants[0]) setSelectedStrVariantId(item.variants[0].variant_id);
                }}
                className={`flex w-full items-center justify-between rounded px-2 py-1 text-left text-xs ${
                  activeStrItem?.catalog_id === item.catalog_id ? "bg-primary/15 text-primary" : "hover:bg-white/5"
                }`}
              >
                <span className="truncate font-medium">{item.name}</span>
                <span className="ml-2 shrink-0 text-[10px] text-muted-foreground">{item.variants.length} vars</span>
              </button>
            ))}
          </div>

          {activeStrItem && activeStrVariant && (
            <div className="space-y-1.5 rounded border border-border bg-muted/30 p-2">
              <select
                aria-label="Structural variant"
                className="w-full rounded border border-border bg-background px-2 py-1 text-xs"
                value={activeStrVariant.variant_id}
                onChange={(e) => setSelectedStrVariantId(e.target.value)}
              >
                {activeStrItem.variants.map((v) => (
                  <option key={v.variant_id} value={v.variant_id}>{v.label}</option>
                ))}
              </select>
              <Button size="sm" className="h-7 w-full text-xs" disabled={hardwareDocsDisabled} onClick={handleInsertSingleStructural}>
                Insert Structural Section
              </Button>
            </div>
          )}
        </div>
      ) : viewMode === "arch" ? (
        <div className="space-y-3 text-xs">
          <div className="space-y-2 rounded-lg border border-primary/25 bg-primary/[0.04] p-2.5" aria-label="Architecture and envelope generator">
            <div className="flex items-center justify-between">
              <span className="font-semibold">Building &amp; Envelope System</span>
              <button
                type="button"
                aria-label="Toggle envelope X-ray"
                onClick={() => setXrayMode(xrayMode === "envelope" ? "off" : "envelope")}
                className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] ${
                  xrayMode === "envelope" ? "bg-primary text-primary-foreground" : "bg-white/10 text-muted-foreground"
                }`}
              >
                <Eye className="size-3" /> Envelope X-Ray
              </button>
            </div>
            <div className="grid grid-cols-3 gap-1.5">
              <select
                aria-label="Architectural building preset"
                className="col-span-2 rounded border border-border bg-background px-2 py-1 text-[11px]"
                value={archBuildingType}
                onChange={(e) => setArchBuildingType(e.target.value as "residential" | "commercial")}
              >
                <option value="residential">Residential Apartments + Elevator &amp; ADA</option>
                <option value="commercial">Commercial Office + Curtain Wall &amp; Escalator</option>
              </select>
              <Input
                aria-label="Floor height m"
                type="number"
                min={2.6}
                max={6.0}
                step={0.1}
                className="h-7 text-[11px]"
                value={archFloorHeightM}
                onChange={(e) => setArchFloorHeightM(Number(e.target.value))}
              />
            </div>
            <div className="flex gap-1.5">
              <Button size="sm" className="h-7 flex-1 text-[11px]" disabled={hardwareDocsDisabled || archBusy} onClick={handleGenerateArchBuilding}>
                Generate Building
              </Button>
              <Button size="sm" variant="secondary" className="h-7 flex-1 text-[11px]" disabled={hardwareDocsDisabled || archBusy} onClick={handleResyncFloorHeight}>
                Resync Floor Height
              </Button>
            </div>
            {archScheduleSummary && (
              <div role="status" aria-label="Architectural schedule summary" className="grid grid-cols-2 gap-1 rounded bg-black/25 px-2 py-1.5 text-[10px]">
                <div>Doors / Windows: <strong>{archScheduleSummary.doors} / {archScheduleSummary.windows}</strong></div>
                <div>Net Wall Area: <strong>{archScheduleSummary.netWallSqm} m²</strong></div>
                <div>Finish Floor: <strong>{archScheduleSummary.floorSqm} m²</strong></div>
                <div>Egress / Lift: <strong>{archScheduleSummary.egressOk ? "PASS" : "CHECK"}</strong></div>
              </div>
            )}
          </div>

          <div className="flex flex-wrap gap-1" role="group" aria-label="Architecture family filters">
            <button
              type="button"
              onClick={() => setArchFamilyFilter("")}
              className={`rounded-full border px-2 py-0.5 text-[10px] ${archFamilyFilter === "" ? "border-primary bg-primary/15 font-medium text-primary" : "border-border text-muted-foreground"}`}
            >
              All
            </button>
            {ARCH_FAMILIES.map((fam) => (
              <button
                key={fam.id}
                type="button"
                onClick={() => setArchFamilyFilter(fam.id)}
                className={`rounded-full border px-2 py-0.5 text-[10px] ${archFamilyFilter === fam.id ? "border-primary bg-primary/15 font-medium text-primary" : "border-border text-muted-foreground"}`}
              >
                {fam.label}
              </button>
            ))}
          </div>

          <div className="max-h-36 space-y-1 overflow-y-auto rounded border border-border/80 bg-black/20 p-1.5">
            {filteredArch.map((item) => (
              <button
                key={item.catalog_id}
                type="button"
                onClick={() => {
                  setSelectedArchId(item.catalog_id);
                  if (item.variants[0]) setSelectedArchVariantId(item.variants[0].variant_id);
                }}
                className={`flex w-full items-center justify-between rounded px-2 py-1 text-left text-xs ${
                  activeArchItem?.catalog_id === item.catalog_id ? "bg-primary/15 text-primary" : "hover:bg-white/5"
                }`}
              >
                <span className="truncate font-medium">{item.name}</span>
                <span className="ml-2 shrink-0 text-[10px] text-muted-foreground">{item.variants.length} vars</span>
              </button>
            ))}
          </div>

          {activeArchItem && activeArchVariant && (
            <div className="space-y-1.5 rounded border border-border bg-muted/30 p-2">
              <select
                aria-label="Arch variant"
                className="w-full rounded border border-border bg-background px-2 py-1 text-xs"
                value={activeArchVariant.variant_id}
                onChange={(e) => setSelectedArchVariantId(e.target.value)}
              >
                {activeArchItem.variants.map((v) => (
                  <option key={v.variant_id} value={v.variant_id}>{v.label}</option>
                ))}
              </select>
              <Button size="sm" className="h-7 w-full text-xs" disabled={hardwareDocsDisabled} onClick={handleInsertSingleArch}>
                Insert Architectural Component
              </Button>
            </div>
          )}
        </div>
      ) : viewMode === "mep" ? (
        <div className="space-y-3 text-xs">
          <div className="space-y-2 rounded-lg border border-primary/25 bg-primary/[0.04] p-2.5" aria-label="MEPF and smart network generator">
            <div className="flex items-center justify-between">
              <span className="font-semibold">Connected MEPF &amp; Smart Network</span>
              <span className="text-[10px] text-muted-foreground">LOD 350</span>
            </div>
            <div className="flex items-center gap-2">
              <span className="text-[11px] text-muted-foreground">Floors:</span>
              <Input
                aria-label="MEPF floor count"
                type="number"
                min={1}
                max={10}
                className="h-7 w-20 text-[11px]"
                value={mepFloors}
                onChange={(e) => setMepFloors(Number(e.target.value))}
              />
              <Button size="sm" className="h-7 flex-1 text-[11px]" disabled={hardwareDocsDisabled || mepBusy} onClick={handleGenerateMepNetwork}>
                Generate MEPF System
              </Button>
            </div>
            <Button size="sm" variant="secondary" className="h-7 w-full text-[11px]" disabled={hardwareDocsDisabled || mepBusy} onClick={handleAuditMepCoordination}>
              Run Clash &amp; Maintenance Clearance Audit
            </Button>
            {mepAuditSummary && (
              <div role="status" aria-label="MEPF coordination audit readout" className="grid grid-cols-2 gap-1 rounded bg-black/25 px-2 py-1.5 text-[10px]">
                <div>Status: <strong>{mepAuditSummary.passed ? "PASS" : "WARNINGS"}</strong></div>
                <div>Ports Linked: <strong>{mepAuditSummary.connectedPorts}</strong></div>
                <div>Hard Clashes: <strong>{mepAuditSummary.hardClashes}</strong></div>
                <div>Clearance Breaches: <strong>{mepAuditSummary.clearanceBreaches}</strong></div>
              </div>
            )}
          </div>

          <div className="flex flex-wrap gap-1" role="group" aria-label="MEPF discipline filters">
            <button
              type="button"
              onClick={() => setMepFamilyFilter("")}
              className={`rounded-full border px-2 py-0.5 text-[10px] ${mepFamilyFilter === "" ? "border-primary bg-primary/15 font-medium text-primary" : "border-border text-muted-foreground"}`}
            >
              All
            </button>
            {MEP_FAMILIES.map((fam) => (
              <button
                key={fam.id}
                type="button"
                onClick={() => setMepFamilyFilter(fam.id)}
                className={`rounded-full border px-2 py-0.5 text-[10px] ${mepFamilyFilter === fam.id ? "border-primary bg-primary/15 font-medium text-primary" : "border-border text-muted-foreground"}`}
              >
                {fam.label}
              </button>
            ))}
          </div>

          <div className="max-h-36 space-y-1 overflow-y-auto rounded border border-border/80 bg-black/20 p-1.5">
            {filteredMep.map((item) => (
              <button
                key={item.catalog_id}
                type="button"
                onClick={() => {
                  setSelectedMepId(item.catalog_id);
                  if (item.variants[0]) setSelectedMepVariantId(item.variants[0].variant_id);
                }}
                className={`flex w-full items-center justify-between rounded px-2 py-1 text-left text-xs ${
                  activeMepItem?.catalog_id === item.catalog_id ? "bg-primary/15 text-primary" : "hover:bg-white/5"
                }`}
              >
                <span className="truncate font-medium">{item.name}</span>
                <span className="ml-2 shrink-0 text-[10px] text-muted-foreground">{item.variants.length} vars</span>
              </button>
            ))}
          </div>

          {activeMepItem && activeMepVariant && (
            <div className="space-y-1.5 rounded border border-border bg-muted/30 p-2">
              <select
                aria-label="MEPF variant"
                className="w-full rounded border border-border bg-background px-2 py-1 text-xs"
                value={activeMepVariant.variant_id}
                onChange={(e) => setSelectedMepVariantId(e.target.value)}
              >
                {activeMepItem.variants.map((v) => (
                  <option key={v.variant_id} value={v.variant_id}>{v.label}</option>
                ))}
              </select>
              <Button size="sm" className="h-7 w-full text-xs" disabled={hardwareDocsDisabled} onClick={handleInsertSingleMep}>
                Insert MEPF Component
              </Button>
            </div>
          )}
        </div>
      ) : viewMode === "transport" ? (
        <div className="space-y-3">
          <div className="space-y-2 rounded border border-border bg-muted/20 p-2">
            <div className="text-[11px] font-medium">Parametric Transport Corridor Generator</div>
            <div className="grid grid-cols-5 gap-1">
              {(["bridge", "road", "railway", "tunnel", "aviation"] as const).map((sys) => (
                <button
                  key={sys}
                  type="button"
                  onClick={() => setTrSystem(sys)}
                  className={`rounded border px-1 py-0.5 text-[10px] capitalize ${trSystem === sys ? "border-primary bg-primary/15 font-semibold text-primary" : "border-border text-muted-foreground"}`}
                >
                  {sys}
                </button>
              ))}
            </div>
            <div className="grid grid-cols-2 gap-1.5 text-[10px]">
              <label className="flex flex-col gap-0.5">
                <span className="text-muted-foreground">Curve Radius (m)</span>
                <Input type="number" min={20} step={20} className="h-7 text-[11px]" value={trCurveRadiusM} onChange={(e) => setTrCurveRadiusM(Number(e.target.value))} />
              </label>
              <label className="flex flex-col gap-0.5">
                <span className="text-muted-foreground">Grade (%)</span>
                <Input type="number" min={-12} max={12} step={0.5} className="h-7 text-[11px]" value={trGradePct} onChange={(e) => setTrGradePct(Number(e.target.value))} />
              </label>
              <label className="flex flex-col gap-0.5">
                <span className="text-muted-foreground">Superelevation (%)</span>
                <Input type="number" min={0} max={10} step={0.5} className="h-7 text-[11px]" value={trSuperelevationPct} onChange={(e) => setTrSuperelevationPct(Number(e.target.value))} />
              </label>
              <label className="flex flex-col gap-0.5">
                <span className="text-muted-foreground">Station Step (m)</span>
                <Input type="number" min={5} step={5} className="h-7 text-[11px]" value={trStationIntervalM} onChange={(e) => setTrStationIntervalM(Number(e.target.value))} />
              </label>
            </div>
            <div className="flex gap-1.5">
              <Button size="sm" className="h-7 flex-1 text-[11px]" disabled={hardwareDocsDisabled || trBusy} onClick={handleGenerateTransport}>
                Generate Corridor
              </Button>
              <Button size="sm" variant="secondary" className="h-7 flex-1 text-[11px]" disabled={hardwareDocsDisabled || trBusy || !trLastDoc} onClick={handleUpdateTransportAlignment}>
                Update Alignment
              </Button>
            </div>
            {trSummary && (
              <div role="status" aria-label="Transport alignment readout" className="grid grid-cols-2 gap-1 rounded bg-black/25 px-2 py-1.5 text-[10px]">
                <div>System: <strong className="uppercase">{trSummary.system}</strong></div>
                <div>Length: <strong>{trSummary.totalLengthM} m</strong></div>
                <div>Volume: <strong>{trSummary.totalVolumeM3} m3</strong></div>
                <div>Mass: <strong>{trSummary.totalMassTons} t</strong></div>
              </div>
            )}
          </div>

          <div className="flex flex-wrap gap-1" role="group" aria-label="Transport discipline filters">
            <button
              type="button"
              onClick={() => setTrFamilyFilter("")}
              className={`rounded-full border px-2 py-0.5 text-[10px] ${trFamilyFilter === "" ? "border-primary bg-primary/15 font-medium text-primary" : "border-border text-muted-foreground"}`}
            >
              All
            </button>
            {TRANSPORT_FAMILIES.map((fam) => (
              <button
                key={fam.id}
                type="button"
                onClick={() => setTrFamilyFilter(fam.id)}
                className={`rounded-full border px-2 py-0.5 text-[10px] ${trFamilyFilter === fam.id ? "border-primary bg-primary/15 font-medium text-primary" : "border-border text-muted-foreground"}`}
              >
                {fam.label}
              </button>
            ))}
          </div>

          <div className="max-h-36 space-y-1 overflow-y-auto rounded border border-border/80 bg-black/20 p-1.5">
            {filteredTransport.map((item) => (
              <button
                key={item.catalog_id}
                type="button"
                onClick={() => {
                  setSelectedTrId(item.catalog_id);
                  if (item.variants[0]) setSelectedTrVariantId(item.variants[0].variant_id);
                }}
                className={`flex w-full items-center justify-between rounded px-2 py-1 text-left text-xs ${
                  activeTrItem?.catalog_id === item.catalog_id ? "bg-primary/15 text-primary" : "hover:bg-white/5"
                }`}
              >
                <span className="truncate font-medium">{item.name}</span>
                <span className="ml-2 shrink-0 text-[10px] text-muted-foreground">{item.variants.length} vars</span>
              </button>
            ))}
          </div>

          {activeTrItem && activeTrVariant && (
            <div className="space-y-1.5 rounded border border-border bg-muted/30 p-2">
              <select
                aria-label="Transport variant"
                className="w-full rounded border border-border bg-background px-2 py-1 text-xs"
                value={activeTrVariant.variant_id}
                onChange={(e) => setSelectedTrVariantId(e.target.value)}
              >
                {activeTrItem.variants.map((v) => (
                  <option key={v.variant_id} value={v.variant_id}>{v.label}</option>
                ))}
              </select>
              <Button size="sm" className="h-7 w-full text-xs" disabled={hardwareDocsDisabled} onClick={handleInsertSingleTransport}>
                Insert Transport Component
              </Button>
            </div>
          )}
        </div>
      ) : viewMode === "special_infra" ? (
        <div className="space-y-3">
          <div className="space-y-2 rounded border border-border bg-muted/20 p-2">
            <div className="text-[11px] font-medium">Hydraulic, Marine, Industrial &amp; Energy Assemblies</div>
            <div className="grid grid-cols-3 gap-1">
              {(
                [
                  { id: "dams_hydraulic", label: "Dams & Canal" },
                  { id: "water_env", label: "Water / STP" },
                  { id: "marine", label: "Marine / Port" },
                  { id: "industrial", label: "Industrial" },
                  { id: "energy_telecom", label: "Energy / Wind" },
                ] as const
              ).map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => setSiSystem(opt.id)}
                  className={`rounded border px-1 py-0.5 text-[10px] ${siSystem === opt.id ? "border-primary bg-primary/15 font-semibold text-primary" : "border-border text-muted-foreground"}`}
                >
                  {opt.label}
                </button>
              ))}
            </div>
            <Button size="sm" className="h-7 w-full text-[11px]" disabled={hardwareDocsDisabled || siBusy} onClick={handleGenerateSpecialInfra}>
              Generate Infrastructure Project
            </Button>
            {siSummary && (
              <div role="status" aria-label="Specialized infrastructure summary" className="grid grid-cols-2 gap-1 rounded bg-black/25 px-2 py-1.5 text-[10px]">
                <div>System: <strong className="uppercase">{siSummary.system}</strong></div>
                <div>Items: <strong>{siSummary.componentCount}</strong></div>
                <div>Volume: <strong>{siSummary.totalVolumeM3} m3</strong></div>
                <div>Mass: <strong>{siSummary.totalMassTons} t</strong></div>
              </div>
            )}
          </div>

          <div className="flex flex-wrap gap-1" role="group" aria-label="Special infra discipline filters">
            <button
              type="button"
              onClick={() => setSiFamilyFilter("")}
              className={`rounded-full border px-2 py-0.5 text-[10px] ${siFamilyFilter === "" ? "border-primary bg-primary/15 font-medium text-primary" : "border-border text-muted-foreground"}`}
            >
              All
            </button>
            {SPECIAL_INFRA_FAMILIES.map((fam) => (
              <button
                key={fam.id}
                type="button"
                onClick={() => setSiFamilyFilter(fam.id)}
                className={`rounded-full border px-2 py-0.5 text-[10px] ${siFamilyFilter === fam.id ? "border-primary bg-primary/15 font-medium text-primary" : "border-border text-muted-foreground"}`}
              >
                {fam.label}
              </button>
            ))}
          </div>

          <div className="max-h-36 space-y-1 overflow-y-auto rounded border border-border/80 bg-black/20 p-1.5">
            {filteredSpecialInfra.map((item) => (
              <button
                key={item.catalog_id}
                type="button"
                onClick={() => {
                  setSelectedSiId(item.catalog_id);
                  if (item.variants[0]) setSelectedSiVariantId(item.variants[0].variant_id);
                }}
                className={`flex w-full items-center justify-between rounded px-2 py-1 text-left text-xs ${
                  activeSiItem?.catalog_id === item.catalog_id ? "bg-primary/15 text-primary" : "hover:bg-white/5"
                }`}
              >
                <span className="truncate font-medium">{item.name}</span>
                <span className="ml-2 shrink-0 text-[10px] text-muted-foreground">{item.variants.length} vars</span>
              </button>
            ))}
          </div>

          {activeSiItem && activeSiVariant && (
            <div className="space-y-1.5 rounded border border-border bg-muted/30 p-2">
              <select
                aria-label="Special infra variant"
                className="w-full rounded border border-border bg-background px-2 py-1 text-xs"
                value={activeSiVariant.variant_id}
                onChange={(e) => setSelectedSiVariantId(e.target.value)}
              >
                {activeSiItem.variants.map((v) => (
                  <option key={v.variant_id} value={v.variant_id}>{v.label}</option>
                ))}
              </select>
              <Button size="sm" className="h-7 w-full text-xs" disabled={hardwareDocsDisabled} onClick={handleInsertSingleSpecialInfra}>
                Insert Special Component
              </Button>
            </div>
          )}
        </div>
      ) : viewMode === "bim_lod_4d" ? (
        <div className="space-y-3 text-xs">
          <div className="space-y-2 rounded border border-border bg-muted/20 p-2">
            <div className="text-[11px] font-medium">Viewport Resolution (LOD &amp; Quantities Invariant)</div>
            <div className="grid grid-cols-3 gap-1">
              {(["simplified", "standard", "detailed"] as const).map((res) => (
                <button
                  key={res}
                  type="button"
                  onClick={() => handleViewportResolutionChange(res)}
                  className={`rounded border px-1.5 py-0.5 text-[10px] capitalize ${renderResolution === res ? "border-primary bg-primary/15 font-semibold text-primary" : "border-border text-muted-foreground"}`}
                >
                  {res}
                </button>
              ))}
            </div>
            <div className="grid grid-cols-2 gap-1 rounded bg-black/25 px-2 py-1.5 text-[10px]">
              <div>Tracked Elements: <strong>{lodReadout.componentCount}</strong></div>
              <div>LOD 500 Verified: <strong>{lodReadout.verifiedLod500Count}</strong></div>
              <div>Total Volume: <strong>{lodReadout.totalVolumeM3} m3</strong></div>
              <div>Total Mass: <strong>{lodReadout.totalMassKg} kg</strong></div>
            </div>
          </div>

          <div className="space-y-2 rounded border border-border bg-muted/20 p-2">
            <div className="flex items-center justify-between text-[11px]">
              <span className="font-medium">4D Sequence &amp; Extended Coordination</span>
              <span className="font-mono text-[10px]">Day {simDay4d}</span>
            </div>
            <input
              type="range"
              min={0}
              max={90}
              value={simDay4d}
              onChange={(e) => setSimDay4d(Number(e.target.value))}
              className="w-full"
              aria-label="4D Simulation Day"
            />
            <Button size="sm" className="h-7 w-full text-[11px]" disabled={hardwareDocsDisabled || bimBusy} onClick={handleRunExtendedBimAnd4d}>
              Run Coordination &amp; 4D BOQ Audit
            </Button>
            {bimSummary && (
              <div role="status" aria-label="BIM coordination and 4D summary" className="grid grid-cols-2 gap-1 rounded bg-black/25 px-2 py-1.5 text-[10px]">
                <div>Clashes / Dup: <strong>{bimSummary.clashes} / {bimSummary.duplicates}</strong></div>
                <div>Disconnected: <strong>{bimSummary.disconnected}</strong></div>
                <div>Earned Value: <strong>{bimSummary.earnedValuePct}%</strong></div>
                <div>Completed Cost: <strong>${bimSummary.completedCostUsd}</strong></div>
              </div>
            )}
          </div>

          <div className="space-y-1.5 rounded border border-border bg-muted/30 p-2">
            <div className="text-[11px] font-medium">Temporary Construction Works (4D Stage Linked)</div>
            <select
              aria-label="Temporary works family"
              className="w-full rounded border border-border bg-background px-2 py-1 text-xs"
              value={activeTwItem?.catalog_id ?? ""}
              onChange={(e) => {
                setSelectedTwId(e.target.value);
                const next = getTempWorkCatalogItem(e.target.value);
                if (next?.variants[0]) setSelectedTwVariantId(next.variants[0].variant_id);
              }}
            >
              {TEMP_WORKS_CATALOG_ITEMS.map((tw) => (
                <option key={tw.catalog_id} value={tw.catalog_id}>{tw.name}</option>
              ))}
            </select>
            {activeTwItem && activeTwVariant && (
              <>
                <select
                  aria-label="Temporary works variant"
                  className="w-full rounded border border-border bg-background px-2 py-1 text-xs"
                  value={activeTwVariant.variant_id}
                  onChange={(e) => setSelectedTwVariantId(e.target.value)}
                >
                  {activeTwItem.variants.map((v) => (
                    <option key={v.variant_id} value={v.variant_id}>{v.label}</option>
                  ))}
                </select>
                <Button size="sm" className="h-7 w-full text-xs" disabled={hardwareDocsDisabled} onClick={handleInsertTempWork}>
                  Insert Temp Work (Day {activeTwVariant.install_day}–{activeTwVariant.removal_day})
                </Button>
              </>
            )}
          </div>
        </div>
      ) : viewMode === "review_10" ? (
        <div className="space-y-3 text-xs">
          <div className="space-y-2 rounded border border-primary/25 bg-primary/[0.04] p-2">
            <div className="text-[11px] font-semibold">StruvoCivil Assistant &amp; Engineering Review</div>
            <Input
              aria-label="Assistant structure brief"
              className="h-7 text-[11px]"
              value={assistantBrief}
              onChange={(e) => setAssistantBrief(e.target.value)}
              placeholder="Describe structure (e.g. 5-story office, cable-stayed bridge, dome arena)…"
            />
            <div className="grid grid-cols-2 gap-1.5 text-[10px]">
              <select
                aria-label="Jurisdiction code"
                className="rounded border border-border bg-background px-1.5 py-1 text-[11px]"
                value={jurisdiction}
                onChange={(e) => setJurisdiction(e.target.value as "IN" | "US" | "EU" | "UK")}
              >
                <option value="IN">IN (IS / IRC)</option>
                <option value="US">US (ACI / AISC / AASHTO)</option>
                <option value="EU">EU (Eurocodes)</option>
                <option value="UK">UK (BS EN)</option>
              </select>
              <Input aria-label="Soil bearing kPa" className="h-7 text-[11px]" value={soilSbcKpa} onChange={(e) => setSoilSbcKpa(e.target.value)} placeholder="SBC kPa" />
              <Input aria-label="Wind speed m/s" className="h-7 text-[11px]" value={windSpeedMs} onChange={(e) => setWindSpeedMs(e.target.value)} placeholder="Wind m/s" />
              <Input aria-label="Seismic zone" className="h-7 text-[11px]" value={seismicZone} onChange={(e) => setSeismicZone(e.target.value)} placeholder="Seismic zone" />
            </div>
            <Input
              aria-label="Reviewing engineer name"
              className="h-7 text-[11px]"
              value={engineerName}
              onChange={(e) => setEngineerName(e.target.value)}
              placeholder="Reviewer name for Sign-Off (optional)…"
            />
            <Button size="sm" className="h-7 w-full text-[11px]" disabled={hardwareDocsDisabled || revBusy} onClick={handleOrchestrateBrief}>
              Orchestrate Brief → 3D + Deliverables
            </Button>
          </div>

          <div className="space-y-1.5 rounded border border-border bg-muted/20 p-2">
            <div className="flex items-center justify-between text-[11px] font-medium">
              <span>Master Catalog (479 Entries / 17 Cats)</span>
              <span className="text-[10px] text-muted-foreground">{filteredMasterStructures.length} shown</span>
            </div>
            <select
              aria-label="Master structure category"
              className="w-full rounded border border-border bg-background px-2 py-1 text-[11px]"
              value={revCatFilter ?? ""}
              onChange={(e) => setRevCatFilter(e.target.value ? Number(e.target.value) : null)}
            >
              <option value="">All 17 Categories (479 Structures)</option>
              {MASTER_STRUCTURE_CATEGORIES.map((c) => (
                <option key={c.category_number} value={c.category_number}>
                  {c.category_number}. {c.title} ({c.count})
                </option>
              ))}
            </select>
            <div className="max-h-32 space-y-1 overflow-y-auto rounded border border-border/80 bg-black/20 p-1">
              {filteredMasterStructures.map((ms) => (
                <button
                  key={ms.registry_id}
                  type="button"
                  onClick={() => setSelectedMasterId(ms.registry_id)}
                  className={`flex w-full items-center justify-between rounded px-2 py-1 text-left text-[11px] ${
                    selectedMasterId === ms.registry_id ? "bg-primary/15 text-primary" : "hover:bg-white/5"
                  }`}
                >
                  <span className="truncate font-medium">{ms.label}</span>
                  <span className="ml-2 shrink-0 font-mono text-[9px] text-muted-foreground">{ms.registry_id}</span>
                </button>
              ))}
            </div>
            {generationIssue && (
              <GenerationIssueCard
                issue={generationIssue}
                onSelect={(id) => {
                  setSelectedMasterId(id);
                  setGenerationIssue(undefined);
                }}
              />
            )}
            {generationEval && <GenerationEvaluationSummary evaluation={generationEval} />}
            <Button size="sm" variant="secondary" className="h-7 w-full text-[11px]" disabled={hardwareDocsDisabled || revBusy || Boolean(editor.document && editor.document.project_id > 0 && editor.dirty)} onClick={handleGenerateMasterStructure}>
              {editor.document && editor.document.project_id > 0 ? "Generate in new scenario" : "Generate Catalog Structure & Review Package"}
            </Button>
          </div>

          {reviewSummary && (
            <div role="status" aria-label="Deliverables and signoff summary" className="grid grid-cols-2 gap-1 rounded border border-border bg-black/25 px-2 py-1.5 text-[10px]">
              <div className="col-span-2 truncate font-semibold">{reviewSummary.structureLabel}</div>
              <div>Review: <strong>{reviewSummary.signoffStatus}</strong></div>
              <div>Missing Inputs: <strong>{reviewSummary.missingCount}</strong></div>
              <div>Est. BOQ: <strong>{reviewSummary.currency} {reviewSummary.costLocal}</strong></div>
              {reviewSummary.stepBytes > 0 && <div>STEP AP242 <strong>{(reviewSummary.stepBytes / 1024).toFixed(1)} KiB</strong></div>}
              <div>IFC4 / DXF / GLB: <strong>{(reviewSummary.ifcBytes / 1024).toFixed(1)}k / {(reviewSummary.dxfBytes / 1024).toFixed(1)}k / {(reviewSummary.glbBytes / 1024).toFixed(1)}k</strong></div>
            </div>
          )}
        </div>
      ) : (
        <div className="space-y-2.5 text-xs">
          <div className="grid grid-cols-2 gap-1.5 rounded border border-border/80 bg-black/20 p-2 text-[10px]">
            <div>
              <span className="text-muted-foreground">Structures:</span>{" "}
              <strong>{COVERAGE_REGISTRY_SUMMARY.master_structures_count}</strong> ({COVERAGE_REGISTRY_SUMMARY.master_categories_count} cats)
            </div>
            <div>
              <span className="text-muted-foreground">Components:</span>{" "}
              <strong>{COVERAGE_REGISTRY_SUMMARY.component_sub_items_count}</strong> ({COVERAGE_REGISTRY_SUMMARY.component_groups_count} groups)
            </div>
            <div>
              <span className="text-muted-foreground">Asset Catalog:</span>{" "}
              <strong>{COVERAGE_REGISTRY_SUMMARY.asset_catalog_count}</strong> ({COVERAGE_REGISTRY_SUMMARY.asset_catalog_supports_generation_count} gen)
            </div>
            <div>
              <span className="text-muted-foreground">Archetypes:</span>{" "}
              <strong>{COVERAGE_REGISTRY_SUMMARY.archetypes_count}</strong>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-1.5">
            <select
              aria-label="Registry source filter"
              className="rounded border border-border bg-background px-2 py-1 text-[11px]"
              value={registrySourceFilter}
              onChange={(e) => setRegistrySourceFilter(e.target.value)}
            >
              <option value="">All sources</option>
              <option value="master_structures">Master Structures (479)</option>
              <option value="component_list">Component Library (84)</option>
              <option value="asset_catalog">Asset Catalog (197)</option>
              <option value="universal_compiler_archetypes">Archetypes (15)</option>
            </select>
            <select
              aria-label="Registry status filter"
              className="rounded border border-border bg-background px-2 py-1 text-[11px]"
              value={registryStatusFilter}
              onChange={(e) => setRegistryStatusFilter(e.target.value)}
            >
              <option value="">All statuses</option>
              <option value="implemented_generator">Implemented Generator</option>
              <option value="implemented_primitive">Implemented Primitive</option>
              <option value="missing_component">Planned / Missing Component</option>
              <option value="duplicate_or_alias">Duplicate / Alias</option>
            </select>
          </div>

          <div className="max-h-72 space-y-1.5 overflow-y-auto pr-1">
            {registryMatches.map((entry) => (
              <div key={entry.registry_id} className="rounded border border-border/70 bg-black/20 p-2">
                <div className="flex items-start justify-between gap-2">
                  <span className="font-mono text-[10px] text-primary">{entry.registry_id}</span>
                  <span className="rounded bg-white/10 px-1.5 py-0.5 text-[9px] font-medium">
                    {entry.target_plan} · {entry.discipline}
                  </span>
                </div>
                <p className="mt-0.5 text-xs font-medium">{entry.raw_label}</p>
                <p className="text-[10px] text-muted-foreground">
                  {entry.implementation_status}
                  {entry.sub_item_count ? ` · ${entry.sub_item_count} sub-items` : ""}
                </p>
              </div>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}
