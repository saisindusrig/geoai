"use client";
import {outcome,type WorkspaceCommand} from "@/lib/workspace-assistant";
import {frameEntities} from "@/lib/visual-framing";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";
import type * as Cesium from "cesium";
import type { EditableModelEditor } from "@/hooks/useEditableModelEditor";
import { isComponentDisplayVisible, useProjectStore } from "@/stores/projectStore";
import { componentDisplayName } from "@/lib/component-presentation";
import { toast } from "@/lib/toast";
import { cameraLease } from "@/lib/editor-transform";
import { dragStarted, intersectsRectangle, selectionOperation } from "@/lib/viewport-interaction";

type Props = { viewer: Cesium.Viewer; C: typeof Cesium; editor: EditableModelEditor; modelView: boolean; underground?: boolean; entities: () => Cesium.Entity[]; bounds: () => Cesium.BoundingSphere | null; fit: () => void; onSitePick?: (point: Point) => void; helpContainer?: HTMLDivElement | null };
type Point = { x: number; y: number };
type Box = Point & { width: number; height: number };
export default function WorkspaceMouseControls(props: Props) {
  const latest = useRef(props); useLayoutEffect(() => { latest.current = props; });
  const [mode, setMode] = useState<"select" | "orbit" | "pan">("orbit");
  const [box, setBox] = useState<Box | null>(null);
  const [menu, setMenu] = useState<(Point & { ids: string[] }) | null>(null);
  const [help, setHelp] = useState(false);
  const drawingTool = useProjectStore(state => state.activeTool);
  const measurementTool = useProjectStore(state => state.scene3dMeasureTool);
  const readPreferences = () => { try { return JSON.parse(localStorage.getItem("geoai:mouse-preferences") ?? "{}"); } catch { return {}; } };
  const [sensitivity, setSensitivity] = useState(() => Math.max(.25,Math.min(2, Number(readPreferences().sensitivity) || 1)));
  const [invert, setInvert] = useState(() => readPreferences().invert === true);
  const prefs = useRef({ mode, sensitivity, invert }); useLayoutEffect(() => { prefs.current = { mode, sensitivity, invert }; const v = latest.current.viewer; if (v && !v.isDestroyed?.() && v.canvas) v.canvas.dataset.navigationMode = mode; }, [mode,sensitivity,invert]);
  const savePreference = (value: number, reversed: boolean) => { setSensitivity(value); setInvert(reversed); try { localStorage.setItem("geoai:mouse-preferences", JSON.stringify({ sensitivity: value, invert: reversed })); } catch { /* session preferences still work */ } };
  useEffect(() => {
    const { viewer, C } = latest.current;
    if (viewer.isDestroyed?.()) return;
    const canvas = viewer.canvas, controller = viewer.scene.screenSpaceCameraController;
    const old = { rotate: controller.rotateEventTypes, translate: controller.translateEventTypes, zoom: controller.zoomEventTypes, tilt: controller.tiltEventTypes, look: controller.lookEventTypes };
    // Desktop gestures have one owner; Cesium retains pinch handling.
    controller.rotateEventTypes = [C.CameraEventType.PINCH]; controller.translateEventTypes = [];
    controller.zoomEventTypes = [C.CameraEventType.PINCH]; controller.tiltEventTypes = []; controller.lookEventTypes = [];
    canvas.tabIndex = 0; canvas.setAttribute("aria-label", "3D workspace viewport");
    let pivot: Cesium.Cartesian3 | null = null;
    let firstClick: {point:Point;time:number;ids:string[]} | null = null;
    const recentClick=(p:Point)=>firstClick && performance.now()-firstClick.time<1200 && Math.hypot(p.x-firstClick.point.x,p.y-firstClick.point.y)<5 ? firstClick : null;
    let active: { pointer: number; start: Point; last: Point; kind: "select" | "orbit" | "pan"; dragged: boolean; clickSelect: boolean; shift: boolean; ctrl: boolean; release: () => void } | null = null;
    const point = (e: MouseEvent) => { const rect = canvas.getBoundingClientRect(); return { x: e.clientX - rect.left, y: e.clientY - rect.top }; };
    const available = () => { const s = useProjectStore.getState(); return s.activeTool === "select" && s.scene3dMeasureTool === "none"; };
    const picked = (p: Point) => [...new Set(viewer.scene.drillPick(new C.Cartesian2(p.x, p.y), 32).flatMap(hit => {
      const id = hit.id?.properties?.getValue(viewer.clock.currentTime)?.editableComponentId;
      const storeState = useProjectStore.getState();
      return latest.current.editor.document?.components.some(c => c.id === id && isComponentDisplayVisible(c, storeState.componentVisibilityOverrides, storeState.hiddenComponentIds)) ? [String(id)] : [];
    }))];
    const spheres = (ids?: string[]) => latest.current.entities().flatMap(entity => {
      const data = entity.properties?.getValue(viewer.clock.currentTime), position = entity.position?.getValue(viewer.clock.currentTime);
      return entity.show && entity.id.startsWith("editable:") && position && (!ids || ids.includes(data?.editableComponentId)) ? [new C.BoundingSphere(position, Number(data?.previewRadiusM) || .1)] : [];
    });
    const focus = (ids: string[],confirm?: (ok:boolean)=>void) => { const values = spheres(ids); if (!values.length) { if(confirm)confirm(false);else latest.current.fit(); return; } const sphere = C.BoundingSphere.fromBoundingSpheres(values); const heading=viewer.camera.heading,pitch=C.Math.toRadians(-30);
      const framed=latest.current.modelView ? frameEntities(C,latest.current.entities(),sphere,heading,pitch,Number((viewer.camera.frustum as {fovy?:number}).fovy??Math.PI/3),canvas.clientWidth/Math.max(1,canvas.clientHeight),e=>ids.includes(e.properties?.getValue(viewer.clock.currentTime)?.editableComponentId)) : null;
      pivot = C.Cartesian3.clone(framed?.sphere.center ?? sphere.center); viewer.camera.flyToBoundingSphere(framed?.sphere ?? sphere, { duration: .35, complete:()=>confirm?.(true),cancel:()=>confirm?.(false), offset: new C.HeadingPitchRange(heading,pitch,framed?.range ?? Math.max(sphere.radius * 3.5, 2)) }); };
    const pivotAt = (p: Point) => {
      if (!latest.current.modelView) { const ray = viewer.camera.getPickRay(new C.Cartesian2(p.x, p.y)); const ground = ray && viewer.scene.globe.pick(ray, viewer.scene); if (ground) return ground; }
      const selected = spheres(latest.current.editor.selectedIds);
      if (selected.length) return C.BoundingSphere.fromBoundingSpheres(selected).center;
      if (latest.current.modelView) return pivot ?? latest.current.bounds()?.center ?? null;
      return pivot ?? latest.current.bounds()?.center ?? viewer.camera.pickEllipsoid(new C.Cartesian2(p.x, p.y)) ?? null;
    };
    const cameraDestination = (position: Cesium.Cartesian3) => {
      if (latest.current.modelView || latest.current.underground || useProjectStore.getState().groundOpacity < 0.999) return position;
      const location = C.Cartographic.fromCartesian(position), terrain = viewer.scene.globe.getHeight(location);
      const minimum = (Number.isFinite(terrain) ? terrain! : 0) + .5;
      const clampedHeight = Math.min(Math.max(location.height, minimum), 19_500_000);
      return clampedHeight !== location.height ? C.Cartesian3.fromRadians(location.longitude, location.latitude, clampedHeight) : position;
    };
    let inertiaRaf: number | null = null;
    let velocity = { vx: 0, vy: 0, kind: "orbit" as "orbit" | "pan", lastAt: 0 };
    const stopInertia = () => {
      if (inertiaRaf !== null) {
        cancelAnimationFrame(inertiaRaf);
        inertiaRaf = null;
      }
    };
    const applyCameraDelta = (kind: "orbit" | "pan", dx: number, dy: number) => {
      if (!pivot || viewer.isDestroyed?.()) return;
      if (kind === "orbit") {
        if (C.Cartesian3.equals(pivot, C.Cartesian3.ZERO)) {
          const alt = Math.max(1_000, C.Cartesian3.magnitude(viewer.camera.positionWC) - 6_378_137);
          const speed = C.Math.clamp(alt / 8_000_000, 0.25, 1.0) * 0.004 * prefs.current.sensitivity;
          const rotUp = C.Quaternion.fromAxisAngle(viewer.camera.upWC, -dx * speed);
          const rotRight = C.Quaternion.fromAxisAngle(viewer.camera.rightWC, -dy * speed);
          const rotation = C.Matrix3.fromQuaternion(C.Quaternion.multiply(rotUp, rotRight, new C.Quaternion()));
          const rotate = (value: Cesium.Cartesian3) => C.Matrix3.multiplyByVector(rotation, value, new C.Cartesian3());
          const nextPos = rotate(viewer.camera.positionWC);
          const lookDir = C.Cartesian3.negate(C.Cartesian3.normalize(nextPos, new C.Cartesian3()), new C.Cartesian3());
          const nextUp = rotate(viewer.camera.upWC);
          const right = C.Cartesian3.normalize(C.Cartesian3.cross(lookDir, nextUp, new C.Cartesian3()), new C.Cartesian3());
          const orthoUp = C.Cartesian3.normalize(C.Cartesian3.cross(right, lookDir, new C.Cartesian3()), new C.Cartesian3());
          viewer.camera.setView({ destination: cameraDestination(nextPos), orientation: { direction: lookDir, up: orthoUp } });
        } else {
          const tilt = C.Math.clamp(viewer.camera.pitch - dy * .005 * prefs.current.sensitivity, -Math.PI / 2 + .01, Math.PI / 2 - .01) - viewer.camera.pitch;
          const heading = C.Quaternion.fromAxisAngle(C.Ellipsoid.WGS84.geodeticSurfaceNormal(pivot, new C.Cartesian3()), -dx * .005 * prefs.current.sensitivity);
          const pitch = C.Quaternion.fromAxisAngle(viewer.camera.rightWC, tilt);
          const rotation = C.Matrix3.fromQuaternion(C.Quaternion.multiply(heading, pitch, new C.Quaternion()));
          const rotate = (value: Cesium.Cartesian3) => C.Matrix3.multiplyByVector(rotation, value, new C.Cartesian3());
          viewer.camera.setView({ destination: cameraDestination(C.Cartesian3.add(pivot, rotate(C.Cartesian3.subtract(viewer.camera.positionWC, pivot, new C.Cartesian3())), new C.Cartesian3())), orientation: { direction: rotate(viewer.camera.directionWC), up: rotate(viewer.camera.upWC) } });
        }
      } else {
        const distance = C.Cartesian3.distance(viewer.camera.positionWC, pivot), scale = distance * .0015 * prefs.current.sensitivity;
        const delta = C.Cartesian3.add(C.Cartesian3.multiplyByScalar(viewer.camera.rightWC, -dx * scale, new C.Cartesian3()), C.Cartesian3.multiplyByScalar(viewer.camera.upWC, dy * scale, new C.Cartesian3()), new C.Cartesian3());
        pivot = C.Cartesian3.add(pivot, delta, new C.Cartesian3());
        viewer.camera.setView({ destination: cameraDestination(C.Cartesian3.add(viewer.camera.positionWC, delta, new C.Cartesian3())), orientation: { direction: viewer.camera.directionWC, up: viewer.camera.upWC } });
      }
      viewer.scene.requestRender();
    };
    const startInertia = (kind: "orbit" | "pan", vx0: number, vy0: number) => {
      stopInertia();
      let vx = vx0;
      let vy = vy0;
      const step = () => {
        vx *= 0.88;
        vy *= 0.88;
        if (viewer.isDestroyed?.() || Math.hypot(vx, vy) < 0.15) {
          inertiaRaf = null;
          return;
        }
        applyCameraDelta(kind, vx, vy);
        inertiaRaf = requestAnimationFrame(step);
      };
      inertiaRaf = requestAnimationFrame(step);
    };
    const stop = (cancel = false) => {
      if (cancel) stopInertia();
      const gesture = active; active = null; if (!gesture) return;
      if (!cancel && available() && gesture.kind === "select" && gesture.dragged) {
        const rectangle = { x: Math.min(gesture.start.x, gesture.last.x), y: Math.min(gesture.start.y, gesture.last.y), width: Math.abs(gesture.last.x - gesture.start.x), height: Math.abs(gesture.last.y - gesture.start.y) };
        const ids = latest.current.entities().filter(e => e.show && e.id.startsWith("editable:")).flatMap(entity => {
          const position = entity.position?.getValue(viewer.clock.currentTime), data = entity.properties?.getValue(viewer.clock.currentTime);
          if (!position || C.Cartesian3.dot(C.Cartesian3.subtract(position, viewer.camera.positionWC, new C.Cartesian3()), viewer.camera.directionWC) <= 0) return [];
          const screen = C.SceneTransforms.worldToWindowCoordinates(viewer.scene, position); if (!screen) return [];
          const radius = Number(data?.previewRadiusM) || .1;
          const pixels = viewer.camera.getPixelSize(new C.BoundingSphere(position, radius), canvas.width, canvas.height);
          const r = radius / Math.max(pixels, 1e-8) * canvas.clientWidth / canvas.width;
          const corners = (data.previewCorners as number[][] | undefined)?.flatMap(p => { const point=C.SceneTransforms.worldToWindowCoordinates(viewer.scene,C.Cartesian3.fromArray(p)); return point ? [point] : []; });
          const left=corners?.length ? Math.min(...corners.map(p=>p.x)) : screen.x-r, top=corners?.length ? Math.min(...corners.map(p=>p.y)) : screen.y-r;
          const right=corners?.length ? Math.max(...corners.map(p=>p.x)) : screen.x+r, bottom=corners?.length ? Math.max(...corners.map(p=>p.y)) : screen.y+r;
          return intersectsRectangle(rectangle, { x:left, y:top, width:right-left, height:bottom-top }) ? [String(data.editableComponentId)] : [];
        });
        latest.current.editor.selectMany(selectionOperation(latest.current.editor.selectedIds, ids, gesture.ctrl ? "remove" : gesture.shift ? "add" : "replace"));
      } else if (!cancel && latest.current.editor.tool === "select" && gesture.clickSelect && !gesture.dragged && available()) {
        const ids = picked(gesture.last).slice(0, 1);
        if(ids.length && !recentClick(gesture.last))firstClick={point:gesture.last,time:performance.now(),ids};
        if (!ids.length && !latest.current.modelView && !gesture.ctrl && !gesture.shift && !useProjectStore.getState().pendingSave && latest.current.onSitePick) latest.current.onSitePick(gesture.last);
        else {
          useProjectStore.getState().setSelectedObject3d(null);
          latest.current.editor.selectMany(selectionOperation(latest.current.editor.selectedIds, ids, gesture.ctrl ? "toggle" : gesture.shift ? "add" : "replace"));
        }
      }
      gesture.release(); delete canvas.dataset.mouseOwner; setBox(null);
      if (canvas.hasPointerCapture(gesture.pointer)) canvas.releasePointerCapture(gesture.pointer);
      if (!cancel && gesture.kind !== "select" && pivot && performance.now() - velocity.lastAt < 80 && Math.hypot(velocity.vx, velocity.vy) > 0.75) {
        startInertia(gesture.kind, velocity.vx, velocity.vy);
      }
    };
    const down = (e: PointerEvent) => {
      if (e.pointerType === "touch" || active || canvas.dataset.mouseOwner) return;
      stopInertia();
      const p = point(e); canvas.focus({ preventScroll: true }); setMenu(null);
      const editing = latest.current.editor.tool !== "select";
      if (e.button === 0) {
        const id = viewer.scene.pick(new C.Cartesian2(p.x, p.y), 5, 5)?.id;
        if (String(typeof id === "string" ? id : id?.id ?? "").startsWith("transform:")) return;
      }
      const clickSelect = e.button === 0 && !editing && available();
      const boxSelect = clickSelect && prefs.current.mode === "select" && (e.shiftKey || e.ctrlKey || e.metaKey);
      const kind = e.button === 1 ? (e.shiftKey ? "orbit" : "pan")
        : e.button !== 0 || !available() ? null
          : boxSelect ? "select" : !editing && prefs.current.mode === "pan" ? "pan" : "orbit";
      if (!kind) return;
      e.preventDefault(); e.stopImmediatePropagation(); viewer.camera.cancelFlight();
      const globeOrbit = !latest.current.modelView && viewer.camera.positionCartographic.height > 250_000;
      const editBounds = editing && kind === "orbit" ? spheres(latest.current.editor.selectedIds) : [];
      pivot = editBounds.length ? C.BoundingSphere.fromBoundingSpheres(editBounds).center
        : globeOrbit ? C.Cartesian3.ZERO : (pivotAt(p) ?? (!latest.current.modelView ? C.Cartesian3.ZERO : null));
      if (!clickSelect && kind !== "select" && !pivot) return;
      velocity.lastAt = -Infinity;
      active = { pointer: e.pointerId, start: p, last: p, kind, dragged: false, clickSelect, shift: e.shiftKey, ctrl: e.ctrlKey || e.metaKey, release: cameraLease(controller) };
      canvas.dataset.mouseOwner = kind; canvas.setPointerCapture(e.pointerId);
    };
    const move = (e: PointerEvent) => {
      if (!active || active.pointer !== e.pointerId) return; e.preventDefault(); e.stopImmediatePropagation();
      const p = point(e), previous = active.dragged ? active.last : active.start, dx = p.x - previous.x, dy = p.y - previous.y;
      active.last = p; active.dragged ||= dragStarted(p.x, p.y, active.start.x, active.start.y);
      if (active.kind === "select") { if (active.dragged) setBox({ x: Math.min(p.x, active.start.x), y: Math.min(p.y, active.start.y), width: Math.abs(p.x - active.start.x), height: Math.abs(p.y - active.start.y) }); return; }
      if (!pivot || !active.dragged) return;
      velocity = { vx: dx, vy: dy, kind: active.kind, lastAt: performance.now() };
      applyCameraDelta(active.kind, dx, dy);
    };
    const wheel = (e: WheelEvent) => {
      if (active || canvas.dataset.mouseOwner === "transform" || !controller.enableInputs) return;
      stopInertia();
      const p = point(e); let target: Cesium.Cartesian3 | null = null;
      if (latest.current.modelView && viewer.scene.pickPositionSupported) {
        try {
          const pickedPos = viewer.scene.pickPosition(new C.Cartesian2(p.x, p.y)) ?? null;
          const b = latest.current.bounds();
          if (pickedPos && b && C.Cartesian3.distance(pickedPos, b.center) <= Math.max(b.radius * 6, 500)) {
            target = pickedPos;
          }
        } catch {
          /* use the last valid pivot when depth is unavailable */
        }
      }
      target ??= pivotAt(p); if (!target) return; e.preventDefault(); e.stopImmediatePropagation(); viewer.camera.cancelFlight();
      const ray = viewer.camera.getPickRay(new C.Cartesian2(p.x, p.y)); if (!ray) return;
      const distance = C.Cartesian3.distance(viewer.camera.positionWC, target), factor = Math.exp(C.Math.clamp(e.deltaY * (e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? canvas.clientHeight : 1) * .001 * prefs.current.sensitivity * (prefs.current.invert ? -1 : 1), -.5, .5));
      if (!latest.current.modelView && viewer.camera.positionCartographic.height > 250_000) {
        const radial = C.Cartesian3.normalize(viewer.camera.positionWC, new C.Cartesian3());
        const earthR = 6_378_137;
        const alt = C.Cartesian3.magnitude(viewer.camera.positionWC) - earthR;
        const nextAlt = C.Math.clamp(alt * factor, 1_000, 19_500_000);
        const nextPos = C.Cartesian3.multiplyByScalar(radial, earthR + nextAlt, new C.Cartesian3());
        const lookDir = C.Cartesian3.negate(radial, new C.Cartesian3());
        const right = C.Cartesian3.normalize(C.Cartesian3.cross(lookDir, viewer.camera.upWC, new C.Cartesian3()), new C.Cartesian3());
        const orthoUp = C.Cartesian3.normalize(C.Cartesian3.cross(right, lookDir, new C.Cartesian3()), new C.Cartesian3());
        viewer.camera.setView({ destination: nextPos, orientation: { direction: lookDir, up: orthoUp } });
        pivot = C.Cartesian3.ZERO;
        viewer.scene.requestRender();
        return;
      }
      const step = distance - C.Math.clamp(distance * factor, .25, 19_500_000);
      viewer.camera.setView({ destination: cameraDestination(C.Cartesian3.add(viewer.camera.positionWC, C.Cartesian3.multiplyByScalar(ray.direction, step, new C.Cartesian3()), new C.Cartesian3())), orientation: { direction: viewer.camera.directionWC, up: viewer.camera.upWC } }); pivot = target; viewer.scene.requestRender();
    };
    const context = (e: MouseEvent) => { e.preventDefault(); if (!available() || active || canvas.dataset.mouseOwner === "transform") return; const p = point(e); setMenu({ x: Math.min(p.x, canvas.clientWidth - 245), y: Math.min(p.y, canvas.clientHeight - 380), ids: picked(p) }); };
    const double = (e: MouseEvent) => { if (!available() || latest.current.editor.tool !== "select") return; e.preventDefault(); e.stopImmediatePropagation(); const p=point(e);const storeState=useProjectStore.getState();const ids=(recentClick(p)?.ids ?? picked(p)).filter(id=>latest.current.editor.document?.components.some(c=>c.id===id&&isComponentDisplayVisible(c,storeState.componentVisibilityOverrides,storeState.hiddenComponentIds))).slice(0,1);firstClick=null; if (ids.length) { latest.current.editor.selectMany(ids); focus(ids); window.dispatchEvent(new Event("geoai:selection-inspect")); } };
    const key = (event: KeyboardEvent) => {
      if (document.activeElement !== canvas) return;
      if (event.key === "Escape") {
        if (active) event.preventDefault();
        stop(true); setMenu(null);
      }
      if (canvas.dataset.mouseOwner === "transform" || !available() || event.ctrlKey || event.metaKey || event.altKey) return;
      if (event.key.toLowerCase() === "f" || event.key === "Home") {
        event.preventDefault();
        event.stopImmediatePropagation();
        if (event.key === "Home" || !latest.current.editor.selectedIds.length) {
          pivot = null;
          latest.current.fit();
        } else fitSelection();
      }
    };
    const up = (e: PointerEvent) => { if (active?.pointer === e.pointerId) { e.stopImmediatePropagation(); stop(); } };
    const cancel = () => stop(true);
    const suppressClick = (e: MouseEvent) => { if (available()) e.stopImmediatePropagation(); };
    canvas.addEventListener("pointerdown", down, true); canvas.addEventListener("pointermove", move, true); window.addEventListener("pointerup", up, true);
    canvas.addEventListener("wheel", wheel, { capture: true, passive: false }); canvas.addEventListener("contextmenu", context); canvas.addEventListener("dblclick", double, true); canvas.addEventListener("click", suppressClick, true);
    canvas.addEventListener("pointercancel", cancel); canvas.addEventListener("lostpointercapture", cancel); window.addEventListener("blur", cancel); canvas.addEventListener("keydown", key, true);
    const modeChange = () => { stop(true); setMenu(null); }; window.addEventListener("geoai:cancel-gesture", modeChange);
    const orient = (event:Event) => {
      stop(true); const detail=(event as CustomEvent<{heading:number;pitch:number}>).detail;
      const values=spheres(latest.current.editor.selectedIds);
      const sphere=values.length ? C.BoundingSphere.fromBoundingSpheres(values) : latest.current.bounds();
      const target=latest.current.modelView && sphere ? sphere.center : pivotAt({x:canvas.clientWidth/2,y:canvas.clientHeight/2}); if(!target)return;
      pivot=C.Cartesian3.clone(target); viewer.camera.cancelFlight();
      const heading=C.Math.toRadians(detail.heading),pitch=C.Math.toRadians(detail.pitch);
      const framed=sphere&&latest.current.modelView ? frameEntities(C,latest.current.entities(),sphere,heading,pitch,Number((viewer.camera.frustum as {fovy?:number}).fovy??Math.PI/3),canvas.clientWidth/Math.max(1,canvas.clientHeight),values.length ? e=>latest.current.editor.selectedIds.includes(e.properties?.getValue(viewer.clock.currentTime)?.editableComponentId) : undefined) : null;
      viewer.camera.flyToBoundingSphere(framed?.sphere ?? new C.BoundingSphere(target,sphere?.radius ?? 1),{duration:.35,offset:new C.HeadingPitchRange(heading,pitch,framed?.range ?? (sphere ? Math.max(.5,sphere.radius*3.4) : Math.max(50,C.Cartesian3.distance(viewer.camera.positionWC,target))))});
    }; window.addEventListener("geoai:orient-view",orient);
    const assistantFocus=(event:Event)=>{const command=(event as CustomEvent<WorkspaceCommand>).detail;if(command.operation!=='focus_components')return;const ed=latest.current.editor;if(command.projectId!==ed.document?.project_id||command.revisionId!==ed.baseRevision?.id||ed.dirty){outcome(command,false,'Camera source changed.');return;}focus(command.componentIds,ok=>outcome(command,ok,ok?'Camera focused on the requested saved geometry.':'Camera focus failed or was cancelled; no completion is claimed.'));};
    window.addEventListener('geoai:workspace-camera',assistantFocus);
    const fitSelection = () => {
      const visibleIds = latest.current.editor.selectedIds;
      if (!spheres(visibleIds).length) {
        toast("There are no visible selected objects to frame.", { variant: "default" });
        return;
      }
      focus(visibleIds);
    };
    window.addEventListener("geoai:fit-selection",fitSelection);
    return () => { stop(true); controller.rotateEventTypes = old.rotate; controller.translateEventTypes = old.translate; controller.zoomEventTypes = old.zoom; controller.tiltEventTypes = old.tilt; controller.lookEventTypes = old.look;
      window.removeEventListener("geoai:workspace-camera",assistantFocus); window.removeEventListener("geoai:fit-selection",fitSelection); window.removeEventListener("geoai:orient-view",orient); delete canvas.dataset.navigationMode;
      canvas.removeEventListener("pointerdown", down, true); canvas.removeEventListener("pointermove", move, true); window.removeEventListener("pointerup", up, true); canvas.removeEventListener("wheel", wheel, true); canvas.removeEventListener("contextmenu", context); canvas.removeEventListener("dblclick", double, true); canvas.removeEventListener("click", suppressClick, true); canvas.removeEventListener("pointercancel", cancel); canvas.removeEventListener("lostpointercapture", cancel); window.removeEventListener("blur", cancel); canvas.removeEventListener("keydown", key, true); window.removeEventListener("geoai:cancel-gesture", modeChange); };
  }, [props.viewer, props.C]);
  useEffect(() => {
    const onOpenHelp = () => setHelp(true);
    const onNavMode = (event: Event) => {
      const next = (event as CustomEvent<"select" | "orbit" | "pan">).detail;
      if (next === "select" || next === "orbit" || next === "pan") setMode(next);
    };
    window.addEventListener("geoai:open-workspace-help", onOpenHelp);
    window.addEventListener("geoai:navigation-mode", onNavMode);
    return () => {
      window.removeEventListener("geoai:open-workspace-help", onOpenHelp);
      window.removeEventListener("geoai:navigation-mode", onNavMode);
    };
  }, []);
  useEffect(() => { window.dispatchEvent(new Event("geoai:cancel-gesture")); }, [props.editor.tool, props.modelView, mode, drawingTool, measurementTool]);
  const act = (action: "inspect" | "fit" | "translate" | "rotate" | "scale") => { const ids = menu?.ids[0] ? [menu.ids[0]] : props.editor.selectedIds; props.editor.selectMany(ids); if (action === "inspect") window.dispatchEvent(new Event("geoai:inspect-component")); else if (action === "fit") window.dispatchEvent(new CustomEvent("geoai:locate-component", { detail: ids[0] })); else props.editor.setTool(action); setMenu(null); };
  const target = props.editor.document?.components.find(c => c.id === (menu?.ids[0] ?? props.editor.selectedIds[0]));
  const overlapName=(id:string)=>{const c=props.editor.document?.components.find(c=>c.id===id);return c?componentDisplayName(c):"Unavailable component";};
  const editable = !!target && !target.locked && target.geometry.kind !== "asset_instance" && !props.editor.comparison && !props.editor.platformPreview;
  const helpModal = help ? (
    <div role="dialog" aria-label="Workspace tools and controls guide" className="fixed inset-0 z-[120] flex items-center justify-center bg-black/45 p-4 backdrop-blur-xs" onClick={() => setHelp(false)}>
      <div className="max-h-[85dvh] w-full max-w-2xl overflow-y-auto rounded-2xl border border-border bg-background p-5 text-xs leading-relaxed text-foreground shadow-2xl" onClick={e => e.stopPropagation()}>
        <div className="mb-3 flex items-center justify-between border-b border-border pb-3">
          <div>
            <h2 className="text-sm font-semibold">StruvoCivil 3D Workspace — Complete Tool Guide</h2>
            <p className="text-[11px] text-muted-foreground">How to navigate, draw site geometry, generate 3D models, inspect, analyze, and export.</p>
          </div>
          <button type="button" aria-label="Close workspace help" onClick={() => setHelp(false)} className="grid size-8 place-items-center rounded-lg text-muted-foreground hover:bg-muted/60 hover:text-foreground"><X className="size-4" /></button>
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <section className="space-y-1.5 rounded-xl border border-border bg-card/50 p-3">
            <h3 className="font-semibold text-primary">1. Mouse &amp; 3D Navigation</h3>
            <p><strong>Select:</strong> Click an object. Drag to orbit, or hold Shift or Ctrl while dragging to select with a box.</p>
            <p><strong>Middle drag:</strong> Pan the camera across the site or model.</p>
            <p><strong>Shift + middle drag:</strong> Orbit around the focused point or model center.</p>
            <p><strong>While moving, rotating or scaling:</strong> Drag away from the handles to orbit the selection. Drag a colored handle to edit.</p>
            <p><strong>Scroll wheel:</strong> Zoom toward the cursor.</p>
            <p><strong>Selection modifiers:</strong> Shift adds. Ctrl or Cmd toggles a clicked object or removes objects inside the box.</p>
            <p><strong>Double-click / F:</strong> Focus on selected component · <strong>Home:</strong> Fit entire model.</p>
          </section>
          <section className="space-y-1.5 rounded-xl border border-border bg-card/50 p-3">
            <h3 className="font-semibold text-primary">2. Left Tool Rail (Edit &amp; Site)</h3>
            <p><strong>EDIT:</strong> Select, Move (<code>G</code>), Rotate (<code>R</code>), Scale (<code>S</code>) with <code>X/Y/Z</code> axis constraints and exact numeric input (Enter to confirm, Esc to cancel).</p>
            <p><strong>SITE:</strong> Draw rectangular boundary, polygon boundary, alignment centerline, or corridor on the map, then click <strong>Save site geometry</strong> in the header.</p>
            <p><strong>VIEW &amp; ACTIONS:</strong> Measure distance/elevation/slope/area/clearance, section/clip, duplicate, delete, Undo/Redo.</p>
          </section>
          <section className="space-y-1.5 rounded-xl border border-border bg-card/50 p-3">
            <h3 className="font-semibold text-primary">3. StruvoCivil Assistant (Right Panel)</h3>
            <p><strong>Generate 3D Model:</strong> Ask for a bridge, building, flyover, road, or pipeline on your site — the Assistant reasons through span, piers, girders, and clearance before generating.</p>
            <p><strong>Attach (Import):</strong> Upload CAD (<code>.dxf</code>), GeoJSON/JSON, or photos/sketches (or paste an image) to generate a matching 3D model.</p>
            <p><strong>Eye toggle:</strong> Shares a snapshot of the 3D viewport so the Assistant can see your model and inspect/fix issues.</p>
          </section>
          <section className="space-y-1.5 rounded-xl border border-border bg-card/50 p-3">
            <h3 className="font-semibold text-primary">4. Workflow, Dock &amp; Inspector</h3>
            <p><strong>Workflow bar (top):</strong> Switch between <em>1 Site</em>, <em>2 3D Model</em>, <em>3 Analyze</em>, and <em>4 Review</em>, and save revisions with <strong>Save model</strong>.</p>
            <p><strong>Bottom Dock:</strong> Toggle <em>Model view / Site view</em>, <em>Standard views</em> (Isometric/Top/Front/Side), <em>Focus Structure</em>, <em>Fit All</em>, and <em>Graphics quality</em>.</p>
            <p><strong>Right Inspector:</strong> Open <em>Layers</em>, <em>Inspect</em>, <em>History</em>, <em>Analysis</em>, <em>Review</em>, and <em>Proposals</em>, or use <strong>Export</strong> in the header for reports &amp; CAD.</p>
          </section>
        </div>
        <div className="mt-4 flex flex-wrap items-center justify-between gap-4 border-t border-border pt-3">
          <label className="flex items-center gap-2"><span>Mouse sensitivity</span><input aria-label="Mouse sensitivity" type="range" min="0.25" max="2" step="0.25" value={sensitivity} onChange={e => savePreference(Number(e.target.value), invert)} /><span className="font-mono text-[11px] text-muted-foreground">{sensitivity}×</span></label>
          <label className="flex items-center gap-2"><input type="checkbox" checked={invert} onChange={e => savePreference(sensitivity, e.target.checked)} />Invert wheel zoom</label>
          <button type="button" className="rounded-lg bg-primary px-3 py-1.5 font-medium text-primary-foreground" onClick={() => setHelp(false)}>Got it</button>
        </div>
      </div>
    </div>
  ) : null;
  return <>
    {box && <div aria-hidden="true" className="workspace-selection-box pointer-events-none absolute z-40" style={{ left: box.x, top: box.y, width: box.width, height: box.height }} />}
    {helpModal && typeof document !== "undefined" ? createPortal(helpModal, document.body) : null}
    {menu && <div role="menu" aria-label="Object actions" className="absolute z-50 w-60 overflow-auto rounded border border-white/20 bg-background p-2 text-xs shadow-xl" style={{ left: Math.max(70, menu.x), top: Math.max(0, menu.y), maxHeight: Math.max(120, props.viewer.canvas.clientHeight-8) }}>
      <p className="truncate px-2 py-1 font-semibold">{target ? componentDisplayName(target) : "No object here"}</p>{(["inspect", "fit", "translate", "rotate", "scale"] as const).map(action => <button role="menuitem" key={action} disabled={!target || !["inspect", "fit"].includes(action) && (!editable || action === "scale" && target.geometry.kind === "cad_mesh")} className="block w-full rounded px-2 py-1.5 text-left hover:bg-white/10 disabled:opacity-40" onClick={() => act(action)}>{{ inspect: "Inspect", fit: "Fit selection", translate: "Move", rotate: "Rotate", scale: "Scale" }[action]}</button>)}{menu.ids.length > 1 && <><p className="mt-2 px-2 text-muted-foreground">Choose overlapping object</p><div className="max-h-32 overflow-auto">{menu.ids.map(id => <button key={id} role="menuitem" className="block w-full truncate px-2 py-1.5 text-left hover:bg-white/10" onClick={() => { props.editor.selectMany([id]); setMenu({ ...menu, ids: [id, ...menu.ids.filter(value => value !== id)] }); }}>{overlapName(id)}</button>)}</div></>}<button className="px-2 py-1 text-muted-foreground" onClick={() => setMenu(null)}>Close</button>
    </div>}
  </>;
}
