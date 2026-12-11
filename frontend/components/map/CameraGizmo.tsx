"use client";
import type { Viewer } from "cesium";
import { useEffect, useRef, useState } from "react";
import { cn } from "@/lib/utils";
import { useProjectStore } from "@/stores/projectStore";

const axisHeadings = [270, 180] as const;

export default function CameraGizmo({ viewer, Cesium, longitude, latitude }: {
  viewer: Viewer; Cesium: typeof import("cesium"); longitude: number; latitude: number;
}) {
  const [headingDeg, setHeadingDeg] = useState(0);
  const [pitchDeg, setPitchDeg] = useState(-45);
  const underground = useProjectStore((state) => state.undergroundView);
  const groundOpacity = useProjectStore((state) => state.groundOpacity);
  const [modelView, setModelView] = useState(false);
  useEffect(() => {
    const onPresentation = (event: Event) => {
      setModelView((event as CustomEvent<string>).detail === "model");
    };
    window.addEventListener("geoai:presentation-view", onPresentation);
    return () => window.removeEventListener("geoai:presentation-view", onPresentation);
  }, []);
  const canInspectBottom = underground || groundOpacity < 0.999 || modelView;
  const dragRef = useRef<{ pointerId: number; lastX: number; lastY: number } | null>(null);

  useEffect(() => {
    if (viewer.isDestroyed()) return;
    let lastPose = "";
    const update = () => {
      const camera = viewer.camera;
      const pose = [camera.heading, camera.pitch].map((value) => value.toFixed(3)).join(",");
      if (pose === lastPose) return;
      lastPose = pose;
      setHeadingDeg(Math.round(Cesium.Math.toDegrees(camera.heading)));
      setPitchDeg(Math.round(Cesium.Math.toDegrees(camera.pitch)));
    };
    update();
    return viewer.scene.postRender.addEventListener(update);
  }, [viewer, Cesium]);

  const orient = (axis: 0 | 1, positive: boolean) => {
    if (viewer.isDestroyed()) return;
    const heading = axisHeadings[axis] + (positive ? 0 : 180);
    const pitch = canInspectBottom ? 0 : -5;
    if (viewer.canvas?.dataset?.navigationMode) {
      window.dispatchEvent(new CustomEvent("geoai:orient-view", { detail: { heading, pitch } }));
      return;
    }
    const ray = viewer.camera.getPickRay(
      new Cesium.Cartesian2(viewer.canvas.clientWidth / 2, viewer.canvas.clientHeight / 2),
    );
    const center = ray && viewer.scene.globe.pick(ray, viewer.scene);
    const ground = viewer.scene.globe.getHeight(Cesium.Cartographic.fromDegrees(longitude, latitude)) ?? 0;
    const target = center ?? Cesium.Cartesian3.fromDegrees(longitude, latitude, ground);
    const range = Math.max(50, Cesium.Cartesian3.distance(viewer.camera.positionWC, target));
    viewer.camera.flyToBoundingSphere(new Cesium.BoundingSphere(target, 1), {
      offset: new Cesium.HeadingPitchRange(Cesium.Math.toRadians(heading), Cesium.Math.toRadians(pitch), range),
      duration: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 0.45,
    });
  };

  const handleDialPointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    if ((e.target as HTMLElement).closest("button")) return;
    e.preventDefault();
    e.currentTarget.setPointerCapture(e.pointerId);
    dragRef.current = { pointerId: e.pointerId, lastX: e.clientX, lastY: e.clientY };
  };

  const handleDialPointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    const drag = dragRef.current;
    if (!drag || drag.pointerId !== e.pointerId || viewer.isDestroyed()) return;
    const dx = e.clientX - drag.lastX;
    const dy = e.clientY - drag.lastY;
    drag.lastX = e.clientX;
    drag.lastY = e.clientY;
    if (dx === 0 && dy === 0) return;

    const ray = viewer.camera.getPickRay(
      new Cesium.Cartesian2(viewer.canvas.clientWidth / 2, viewer.canvas.clientHeight / 2),
    );
    const target = (ray && viewer.scene.globe.pick(ray, viewer.scene)) ??
      Cesium.Cartesian3.fromDegrees(longitude, latitude, 0);
    const range = Math.max(20, Cesium.Cartesian3.distance(viewer.camera.positionWC, target));
    const nextHeading = viewer.camera.heading + dx * 0.01;
    const nextPitch = Cesium.Math.clamp(
      viewer.camera.pitch - dy * 0.01,
      Cesium.Math.toRadians(-89),
      Cesium.Math.toRadians(canInspectBottom ? 85 : -3),
    );
    viewer.camera.lookAt(target, new Cesium.HeadingPitchRange(nextHeading, nextPitch, range));
    viewer.camera.lookAtTransform(Cesium.Matrix4.IDENTITY);
    viewer.scene.requestRender();
  };

  const handleDialPointerUp = (e: React.PointerEvent<HTMLDivElement>) => {
    if (dragRef.current?.pointerId === e.pointerId) {
      dragRef.current = null;
    }
  };

  // Position N/E/S/W cleanly along the 31px radius compass ring rotating with camera heading
  const dialCenter = 42;
  const ringRadius = 30;
  const cardinalPos = (baseAngleDeg: number) => {
    const rad = ((baseAngleDeg - headingDeg) * Math.PI) / 180;
    return {
      left: `${(dialCenter + Math.sin(rad) * ringRadius).toFixed(1)}px`,
      top: `${(dialCenter - Math.cos(rad) * ringRadius).toFixed(1)}px`,
    };
  };

  const cardinalBtn =
    "absolute grid size-5 -translate-x-1/2 -translate-y-1/2 place-items-center rounded-md text-[10px] font-semibold [text-shadow:0_1px_2px_#020617,0_0_3px_#020617] transition-colors hover:underline focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-white";

  return (
    <div
      role="group"
      aria-label="Camera orientation gizmo"
      className="workspace-camera-compass pointer-events-auto absolute right-3 top-3 z-40 select-none"
    >
      {/* Slim Interactive Rotating Compass Dial (drag to orbit) */}
      <div
        onPointerDown={handleDialPointerDown}
        onPointerMove={handleDialPointerMove}
        onPointerUp={handleDialPointerUp}
        onPointerCancel={handleDialPointerUp}
        title={`Heading ${((headingDeg % 360) + 360) % 360}° · Pitch ${pitchDeg}° · Drag to orbit`}
        className="relative size-[var(--workspace-compass-size,84px)] cursor-grab rounded-full bg-transparent active:cursor-grabbing"
      >
        <svg viewBox="0 0 84 84" className="pointer-events-none absolute inset-0 size-full drop-shadow-[0_1px_2px_#020617]" aria-hidden="true">
          <circle cx="42" cy="42" r="38" fill="none" stroke="#f8fafc" strokeWidth="1" opacity="0.8" />
          <circle cx="42" cy="42" r="19" fill="none" stroke="#f8fafc" opacity="0.6" strokeDasharray="2 2.5" strokeWidth="1" />
          <g transform={`rotate(${-headingDeg} 42 42)`}>
            {/* Crisp North & South Compass Needle */}
            <polygon points="42,21 45.5,42 38.5,42" fill="#5eead4" />
            <polygon points="42,63 45.5,42 38.5,42" fill="#e2e8f0" />
            <circle cx="42" cy="42" r="2.5" fill="#ffffff" stroke="#0f766e" strokeWidth="1.25" />
          </g>
        </svg>

        <button
          type="button"
          title="North (+Y) view"
          aria-label="Positive Y axis view"
          onClick={() => orient(1, true)}
          className={cn(cardinalBtn, "text-teal-200")}
          style={cardinalPos(0)}
        >
          N
        </button>
        <button
          type="button"
          title="East (+X) view"
          aria-label="Positive X axis view"
          onClick={() => orient(0, true)}
          className={cn(cardinalBtn, "text-white")}
          style={cardinalPos(90)}
        >
          E
        </button>
        <button
          type="button"
          title="South (−Y) view"
          aria-label="Negative Y axis view"
          onClick={() => orient(1, false)}
          className={cn(cardinalBtn, "text-white")}
          style={cardinalPos(180)}
        >
          S
        </button>
        <button
          type="button"
          title="West (−X) view"
          aria-label="Negative X axis view"
          onClick={() => orient(0, false)}
          className={cn(cardinalBtn, "text-white")}
          style={cardinalPos(270)}
        >
          W
        </button>
      </div>

    </div>
  );
}
