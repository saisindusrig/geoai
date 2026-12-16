"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import { Box, ChevronDown, ChevronRight, Eye, RotateCcw } from "lucide-react";
import type { EditableModelComponent } from "@/lib/types";
import { postBinary } from "@/lib/api";
import { evaluatedComponent, loadNativeGeometry, nativeKey } from "@/lib/native-catalog";
import { componentObject, releaseComponentObject } from "@/lib/sandbox-geometry";
import {
  computeFastenerStressMetrics,
  computeStructuralSectionProperties,
  resolveEffectiveProfile,
} from "@/lib/universal-math";
import type { HardwareGeometryDetail } from "@/lib/hardware-geometry";

interface ComponentPreview3DProps {
  component: EditableModelComponent | null;
}

const STRUCTURAL_PROFILES = new Set([
  "i_section",
  "h_section",
  "plate_girder",
  "castellated_beam",
  "tapered_peb",
  "c_channel",
  "l_angle",
  "t_section",
  "z_purlin",
  "shs_tube",
  "rhs_tube",
  "chs_tube",
  "rcc_beam",
  "rcc_column",
  "glulam_member",
  "clt_panel",
]);

const FASTENER_PROFILES = new Set([
  "hex_bolt",
  "tc_bolt",
  "anchor_bolt",
  "threaded_rod",
  "socket_screw",
  "anchor",
  "screw",
]);

function formatEngScientific(val: number): string {
  if (!Number.isFinite(val)) return "—";
  if (Math.abs(val) < 1e-4 && val !== 0) return val.toExponential(2);
  if (Math.abs(val) >= 100) return val.toFixed(1);
  if (Math.abs(val) >= 1) return val.toFixed(3);
  return val.toFixed(5);
}

export function ComponentPreview3D({ component: input }: ComponentPreview3DProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [exporting, setExporting] = useState<"step" | "ifc" | null>(null);
  const [exportError, setExportError] = useState<string | null>(null);
  const [collapsed, setCollapsed] = useState(false);
  const [detail, setDetail] = useState<HardwareGeometryDetail>("detailed");
  const [wireframe, setWireframe] = useState(false);
  const [autoRotate, setAutoRotate] = useState(true);
  const [resetTick, setResetTick] = useState(0);

  const [preview, setPreview] = useState<{
    key: string; component: EditableModelComponent; detail: HardwareGeometryDetail;
  } | null>(null);
  const [failure, setFailure] = useState<{ key: string; message: string } | null>(null);
  const key = input ? nativeKey(input, detail) : "";
  const current = preview?.key === key;
  const related = preview?.component.universal?.identity.catalog_id === input?.universal?.identity.catalog_id;
  const component = related && preview ? preview.component : input;
  const renderedDetail = related && preview ? preview.detail : detail;
  const cad = current ? component?.universal?.cad : null;

  useEffect(() => {
    if (!input?.universal || collapsed) return;
    let active = true;
    const timer = window.setTimeout(() => {
      void loadNativeGeometry([input], detail).then(() => {
        if (!active) return;
        setPreview({ key, component: evaluatedComponent(input, detail), detail });
        setFailure(null);
      }).catch(error => {
        if (active) setFailure({ key, message: error instanceof Error ? error.message : "CAD unavailable" });
      });
    }, 180);
    return () => { active = false; window.clearTimeout(timer); };
  }, [input, key, detail, collapsed]);

  const downloadPart = async (format: "step" | "ifc") => {
    if (!input?.universal || !current || exporting) return;
    setExporting(format);
    setExportError(null);
    try {
      const { identity } = input.universal;
      const blob = await postBinary("/api/catalog/part/" + format, {
        universal: input.universal,
        size: input.geometry.kind === "box" ? input.geometry.size : undefined,
      });
      const anchor = document.createElement("a");
      const name = (identity.catalog_id + "-" + identity.variant).replace(/[^A-Za-z0-9._-]/g, "_");
      anchor.download = name + "." + format;
      anchor.href = URL.createObjectURL(blob);
      anchor.click();
      window.setTimeout(() => URL.revokeObjectURL(anchor.href), 30_000);
    } catch (error) {
      setExportError(error instanceof Error ? error.message : "Part export failed");
    } finally {
      setExporting(null);
    }
  };

  const meshStats = useMemo(() => {
    if (!component) return { vertices: 0, triangles: 0 };
    const probe = componentObject(component, { detail: renderedDetail });
    let verts = 0;
    let tris = 0;
    probe.traverse((node) => {
      if (node instanceof THREE.Mesh) {
        const pos = node.geometry.getAttribute("position");
        if (pos) verts += pos.count;
        const idx = node.geometry.getIndex();
        tris += idx ? idx.count / 3 : pos ? pos.count / 3 : 0;
      }
    });
    releaseComponentObject(probe);
    return { vertices: verts, triangles: Math.round(tris) };
  }, [component, renderedDetail]);

  const orbitRef = useRef({
    theta: 0.68,
    phi: 1.12,
    zoomScale: 1.1,
    dragging: false,
    lastX: 0,
    lastY: 0,
  });

  const telemetry = useMemo(() => {
    if (!component?.universal) return null;
    const u = component.universal;
    const effProfile = resolveEffectiveProfile(
      u.geometry.profile,
      u.identity.catalog_id,
      u.identity.variant,
    );
    const sec = STRUCTURAL_PROFILES.has(effProfile)
      ? computeStructuralSectionProperties({ ...u.geometry, profile: effProfile, section_shape: effProfile })
      : null;
    const fast = FASTENER_PROFILES.has(effProfile)
      ? computeFastenerStressMetrics(u.geometry)
      : null;
    return {
      effProfile,
      catalogId: u.identity.catalog_id,
      variant: u.identity.variant,
      volumeM3: u.quantities.volume_m3,
      massKg: u.quantities.mass_kg,
      lengthM: u.quantities.length_m,
      snapCount: u.placement.snap_points?.length ?? 0,
      sec,
      fast,
    };
  }, [component]);

  useEffect(() => {
    if (!component || collapsed) return;
    const host = containerRef.current;
    if (!host) return;

    // Build Three.js scene group synchronously inside effect
    const rootObj = componentObject(component, { detail: renderedDetail });
    rootObj.traverse((node) => {
      if (node instanceof THREE.Mesh) {
        node.position.set(0, 0, 0);
        const mat = node.material;
        if (mat instanceof THREE.MeshStandardMaterial) {
          mat.wireframe = wireframe;
          mat.needsUpdate = true;
        }
      }
    });
    rootObj.position.set(0, 0, 0);

    let renderer: THREE.WebGLRenderer | null = null;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false });
      renderer.setClearColor(0x090f1d, 1);
    } catch {
      releaseComponentObject(rootObj);
      return;
    }

    const width = host.clientWidth || 300;
    const height = host.clientHeight || 240;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(width, height);
    host.innerHTML = "";
    host.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    // Metallic catalog finishes need reflections. Generate the studio map locally.
    const room = new RoomEnvironment();
    const generator = new THREE.PMREMGenerator(renderer);
    const environment = generator.fromScene(room, 0.035);
    scene.environment = environment.texture;
    scene.environmentIntensity = 2.4;
    room.dispose();
    generator.dispose();
    scene.add(new THREE.HemisphereLight(0xf1f5ff, 0x485977, 1.5));
    const keyLight = new THREE.DirectionalLight(0xffffff, 2.6);
    keyLight.position.set(6, 8, 10);
    scene.add(keyLight);
    const rimLight = new THREE.DirectionalLight(0xbadaff, 2.1);
    rimLight.position.set(-7, -5, 4);
    scene.add(rimLight);

    // Center & fit Z-up StruvoCivil group inside camera frustum
    const box = new THREE.Box3().setFromObject(rootObj);
    const center = box.getCenter(new THREE.Vector3());
    rootObj.position.sub(center);
    const sphere = box.getBoundingSphere(new THREE.Sphere());
    const radius = Math.max(0.0001, sphere.radius);

    const grid = new THREE.GridHelper(radius * 2.6, 8, 0x334155, 0x1e293b);
    grid.position.y = box.min.z - center.z - radius * 0.04;
    grid.material.transparent = true;
    grid.material.opacity = 0.48;
    scene.add(grid);

    const holder = new THREE.Group();
    // Convert StruvoCivil Z-up into preview Y-up nicely
    holder.rotation.x = -Math.PI * 0.5;
    holder.add(rootObj);
    scene.add(holder);

    const camera = new THREE.PerspectiveCamera(40, width / height, radius * 0.01, radius * 120);
    let rafId = 0;
    let disposed = false;

    const renderFrame = () => {
      if (disposed || !renderer) return;
      if (autoRotate && !orbitRef.current.dragging) {
        orbitRef.current.theta += 0.008;
      }
      const { theta, phi, zoomScale } = orbitRef.current;
      const dist = (radius / Math.sin(THREE.MathUtils.degToRad(20))) * zoomScale / Math.min(1, camera.aspect);
      camera.position.set(
        dist * Math.sin(phi) * Math.sin(theta),
        dist * Math.cos(phi),
        dist * Math.sin(phi) * Math.cos(theta),
      );
      camera.lookAt(0, 0, 0);
      renderer.render(scene, camera);
      rafId = requestAnimationFrame(renderFrame);
    };
    rafId = requestAnimationFrame(renderFrame);

    return () => {
      disposed = true;
      cancelAnimationFrame(rafId);
      releaseComponentObject(rootObj);
      grid.geometry.dispose();
      grid.material.dispose();
      environment.dispose();
      renderer?.dispose();
      host.innerHTML = "";
    };
  }, [component, renderedDetail, wireframe, autoRotate, collapsed, resetTick]);

  if (!component || !telemetry) return null;

  return (
    <section
      aria-label="Live 3D Precision Component Inspector"
      className="min-w-0 rounded-md border border-border bg-background text-xs shadow-sm"
    >
      <div className="flex flex-col gap-2 border-b border-border/60 p-2">
        <button
          type="button"
          onClick={() => setCollapsed((v) => !v)}
          className="flex min-w-0 items-center gap-1.5 font-medium text-foreground"
        >
          {collapsed ? <ChevronRight className="size-3.5" /> : <ChevronDown className="size-3.5" />}
          <Box className="size-3.5 text-primary" />
          <span className="shrink-0">CAD inspector</span>
          <span className="ml-auto truncate rounded bg-primary/10 px-1.5 py-0.5 font-mono text-[10px] text-primary" title={telemetry.effProfile}>
            {telemetry.effProfile}
          </span>
        </button>

        {!collapsed && (
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={() => setDetail((d) => (d === "detailed" ? "simplified" : "detailed"))}
              className={`rounded border px-1.5 py-0.5 text-[10px] ${
                detail === "detailed"
                  ? "border-primary bg-primary/15 text-primary"
                  : "border-border text-muted-foreground"
              }`}
              title="Switch between detailed and lightweight tessellation"
            >
              {detail === "detailed" ? "Detailed" : "Lightweight"}
            </button>
            <button
              type="button"
              onClick={() => setWireframe((w) => !w)}
              className={`rounded border px-1.5 py-0.5 text-[10px] ${
                wireframe ? "border-primary bg-primary/15 text-primary" : "border-border text-muted-foreground"
              }`}
            >
              Wire
            </button>
            <button
              type="button"
              onClick={() => setAutoRotate((r) => !r)}
              className={`rounded border px-1.5 py-0.5 text-[10px] ${
                autoRotate ? "border-primary bg-primary/15 text-primary" : "border-border text-muted-foreground"
              }`}
            >
              Spin
            </button>
            <button
              type="button"
              aria-label="Reset 3D camera"
              onClick={() => {
                orbitRef.current.theta = 0.68;
                orbitRef.current.phi = 1.12;
                orbitRef.current.zoomScale = 1.1;
                setResetTick((n) => n + 1);
              }}
              className="ml-auto rounded border border-border p-1 text-muted-foreground hover:text-foreground"
            >
              <RotateCcw className="size-3" />
            </button>
          </div>
        )}
      </div>

      {!collapsed && (
        <div className="space-y-2 p-2">
          <div
            className="relative h-[240px] w-full cursor-grab overflow-hidden rounded border border-border/60 bg-gradient-to-b from-slate-900 to-slate-950 active:cursor-grabbing"
            onPointerDown={(e) => {
              orbitRef.current.dragging = true;
              orbitRef.current.lastX = e.clientX;
              orbitRef.current.lastY = e.clientY;
            }}
            onPointerMove={(e) => {
              if (!orbitRef.current.dragging) return;
              const dx = e.clientX - orbitRef.current.lastX;
              const dy = e.clientY - orbitRef.current.lastY;
              orbitRef.current.lastX = e.clientX;
              orbitRef.current.lastY = e.clientY;
              orbitRef.current.theta -= dx * 0.01;
              orbitRef.current.phi = Math.max(0.25, Math.min(Math.PI - 0.25, orbitRef.current.phi - dy * 0.01));
            }}
            onPointerUp={() => {
              orbitRef.current.dragging = false;
            }}
            onPointerLeave={() => {
              orbitRef.current.dragging = false;
            }}
            onWheel={(e) => {
              orbitRef.current.zoomScale = Math.max(
                0.55,
                Math.min(4.0, orbitRef.current.zoomScale * (e.deltaY > 0 ? 1.1 : 0.9)),
              );
            }}
          >
            <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center gap-1 text-[10px] text-muted-foreground">
              <Eye className="size-4 text-primary/70" />
              <span>{cad ? "Native mesh" : "Preview"} · {meshStats.triangles.toLocaleString()} triangles</span>
            </div>
            <div ref={containerRef} className="relative z-10 h-full w-full" />
          </div>

          <div className="flex items-center gap-2 text-[11px]">
            <span className="mr-auto text-muted-foreground">Download part</span>
            {(["step", "ifc"] as const).map(format => (
              <button key={format} type="button" disabled={!cad || !!exporting}
                className="rounded border border-border px-2 py-1 font-medium hover:bg-accent disabled:opacity-50"
                onClick={() => void downloadPart(format)}>
                {exporting === format ? "Preparing…" : format === "step" ? "STEP" : "IFC4"}
              </button>
            ))}
          </div>
          {exportError && <p role="alert" className="text-[11px] text-destructive">{exportError}</p>}
          <div role="status" className="space-y-1 px-1 text-[10px] text-muted-foreground">
            {cad ? (
              <>
                <p>Native CAD · {cad.method} · {cad.source.replaceAll("_", " ")}</p>
                <p>Surface {formatEngScientific(cad.surface_area_m2)} m²</p>
                <p>Centroid {cad.centroid_m.map(v => Number((v * 1000).toFixed(2))).join(", ")} mm</p>
                {cad.assumptions.map((note, i) => <p key={i}>{note.replaceAll("_", " ")}</p>)}
              </>
            ) : failure?.key === key ? <p className="text-destructive">{failure.message} · Preview only</p>
              : <p>Computing native geometry · Preview values</p>}
          </div>
          <div className="grid grid-cols-2 gap-x-2 gap-y-1.5 rounded bg-muted/60 p-2 text-[10px] text-foreground">
            <div>
              <span className="text-muted-foreground">Vol: </span>
              <strong className="tabular-nums">{telemetry.volumeM3 < 0.001 ? (telemetry.volumeM3 * 1e6).toPrecision(5) + " cm³" : formatEngScientific(telemetry.volumeM3) + " m³"}</strong>
            </div>
            <div>
              <span className="text-muted-foreground">Mass: </span>
              <strong className="tabular-nums">{formatEngScientific(telemetry.massKg)} kg</strong>
            </div>
            <div>
              <span className="text-muted-foreground">Mesh: </span>
              <strong className="tabular-nums">{meshStats.triangles} tris</strong>
            </div>
            <div>
              <span className="text-muted-foreground">Len: </span>
              <strong className="tabular-nums">{telemetry.lengthM.toFixed(3)} m</strong>
            </div>
            <div>
              <span className="text-muted-foreground">Snaps: </span>
              <strong className="tabular-nums">{telemetry.snapCount} pts</strong>
            </div>
            <div>
              <span className="text-muted-foreground">Verts: </span>
              <strong className="tabular-nums">{meshStats.vertices}</strong>
            </div>
            {telemetry.fast && (
              <>
                <div>
                  <span className="text-muted-foreground">Pitch P: </span>
                  <strong className="tabular-nums">{telemetry.fast.pitch_mm} mm</strong>
                </div>
                <div>
                  <span className="text-muted-foreground">As: </span>
                  <strong className="tabular-nums">{telemetry.fast.tensile_stress_area_mm2} mm2</strong>
                </div>
                <div>
                  <span className="text-muted-foreground">d3: </span>
                  <strong className="tabular-nums">{telemetry.fast.core_diameter_d3_mm} mm</strong>
                </div>
              </>
            )}
            {telemetry.sec && (!cad || cad.section) && (
              <>
                <div>
                  <span className="text-muted-foreground">A: </span>
                  <strong className="tabular-nums">{formatEngScientific(cad?.section?.area_m2 ?? telemetry.sec.A_m2)} m2</strong>
                </div>
                <div>
                  <span className="text-muted-foreground">Iy: </span>
                  <strong className="tabular-nums">{formatEngScientific(cad?.section?.iy_m4 ?? telemetry.sec.Iy_m4)} m4</strong>
                </div>
                <div>
                  <span className="text-muted-foreground">{cad?.section ? "Iz: " : "J: "}</span>
                  <strong className="tabular-nums">{formatEngScientific(cad?.section?.iz_m4 ?? telemetry.sec.J_m4)} m4</strong>
                </div>
              </>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
