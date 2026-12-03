"use client";
import type { Viewer } from "cesium";
import { useEffect, useState } from "react";
import { useProjectStore } from "@/stores/projectStore";

const axes = [
  { name: "X", heading: 270, pitch: 0 },
  { name: "Y", heading: 180, pitch: 0 },
  { name: "Z", heading: 0, pitch: -90 },
] as const;

export default function CameraGizmo({ viewer, Cesium, longitude, latitude }: {
  viewer: Viewer; Cesium: typeof import("cesium"); longitude: number; latitude: number;
}) {
  const [headingDeg, setHeadingDeg] = useState(0);
  const [pitchDeg, setPitchDeg] = useState(-45);
  const underground = useProjectStore(state => state.undergroundView);

  useEffect(() => {
    if (viewer.isDestroyed()) return;
    let lastPose = "";
    const update = () => {
      const camera = viewer.camera;
      const pose = [camera.heading, camera.pitch].map(value => value.toFixed(3)).join(",");
      if (pose === lastPose) return;
      lastPose = pose;
      setHeadingDeg(Math.round(Cesium.Math.toDegrees(camera.heading)));
      setPitchDeg(Math.round(Cesium.Math.toDegrees(camera.pitch)));
    };
    update();
    return viewer.scene.postRender.addEventListener(update);
  }, [viewer, Cesium]);

  const orient = (axis: number, positive: boolean) => {
    if (viewer.isDestroyed()) return;
    const selected = axes[axis];
    const heading = selected.heading + (positive || axis === 2 ? 0 : 180);
    const pitch = axis === 2 && !positive ? 90 : axis !== 2 && !underground ? -5 : selected.pitch;
    if (viewer.canvas?.dataset?.navigationMode) {
      window.dispatchEvent(new CustomEvent("geoai:orient-view", { detail: { heading, pitch } }));
      return;
    }
    const ray = viewer.camera.getPickRay(new Cesium.Cartesian2(viewer.canvas.clientWidth / 2, viewer.canvas.clientHeight / 2));
    const center = ray && viewer.scene.globe.pick(ray, viewer.scene);
    const ground = viewer.scene.globe.getHeight(Cesium.Cartographic.fromDegrees(longitude, latitude)) ?? 0;
    const target = center ?? Cesium.Cartesian3.fromDegrees(longitude, latitude, ground);
    const range = Math.max(50, Cesium.Cartesian3.distance(viewer.camera.positionWC, target));
    viewer.camera.flyToBoundingSphere(new Cesium.BoundingSphere(target, 1), {
      offset: new Cesium.HeadingPitchRange(Cesium.Math.toRadians(heading), Cesium.Math.toRadians(pitch), range),
      duration: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 0.5,
    });
  };

  const buttonClass = "absolute grid -translate-x-1/2 -translate-y-1/2 place-items-center rounded-md border border-border bg-background text-[10px] font-semibold tracking-wide text-foreground shadow-sm transition-colors hover:border-primary hover:bg-primary/10 hover:text-primary disabled:border-border/80 disabled:bg-background/90 disabled:text-muted-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary";

  return (
    <div role="group" aria-label="Camera orientation gizmo" className="absolute right-3 top-3 z-40 select-none bg-transparent p-1">
      <div className="relative size-[108px]">
        <svg viewBox="0 0 108 108" className="pointer-events-none absolute inset-0 size-full text-white/70 drop-shadow-[0_1px_2px_rgba(0,0,0,0.65)]" aria-hidden="true">
          <circle cx="54" cy="54" r="44" fill="none" stroke="currentColor" strokeOpacity=".28" strokeWidth="1" />
          <circle cx="54" cy="54" r="28" fill="none" stroke="currentColor" strokeOpacity=".22" strokeDasharray="2 3" />
          <g transform={`rotate(${-headingDeg} 54 54)`}>
            <polygon points="54,18 57.5,31 50.5,31" fill="var(--primary)" fillOpacity=".85" />
            <polygon points="54,90 57.5,77 50.5,77" fill="currentColor" fillOpacity=".28" />
            <line x1="22" y1="54" x2="32" y2="54" stroke="currentColor" strokeOpacity=".28" strokeWidth="1.25" />
            <line x1="76" y1="54" x2="86" y2="54" stroke="currentColor" strokeOpacity=".28" strokeWidth="1.25" />
          </g>
        </svg>

        <button
          type="button"
          title="North (+Y) view"
          aria-label="Positive Y axis view"
          onClick={() => orient(1, true)}
          className={`${buttonClass} h-6 min-h-6 w-[26px] min-w-[26px] border-primary/50 text-primary`}
          style={{ left: "54px", top: "13px" }}
        >
          N
        </button>
        <button
          type="button"
          title="South (−Y) view"
          aria-label="Negative Y axis view"
          onClick={() => orient(1, false)}
          className={`${buttonClass} h-6 min-h-6 w-[26px] min-w-[26px]`}
          style={{ left: "54px", top: "95px" }}
        >
          S
        </button>
        <button
          type="button"
          title="West (−X) view"
          aria-label="Negative X axis view"
          onClick={() => orient(0, false)}
          className={`${buttonClass} h-[26px] min-h-[26px] w-6 min-w-6`}
          style={{ left: "13px", top: "54px" }}
        >
          W
        </button>
        <button
          type="button"
          title="East (+X) view"
          aria-label="Positive X axis view"
          onClick={() => orient(0, true)}
          className={`${buttonClass} h-[26px] min-h-[26px] w-6 min-w-6`}
          style={{ left: "95px", top: "54px" }}
        >
          E
        </button>
        <button
          type="button"
          title={`Top (+Z) view · Pitch ${pitchDeg}°`}
          aria-label="Positive Z axis view"
          onClick={() => orient(2, true)}
          className={`${buttonClass} h-6 min-h-6 w-8 min-w-8 bg-primary text-primary-foreground border-primary hover:bg-primary/90 hover:text-primary-foreground`}
          style={{ left: "54px", top: "40px" }}
        >
          TOP
        </button>
        <button
          type="button"
          disabled={!underground}
          title={underground ? "Bottom (−Z) view" : "Enable underground view to inspect from below"}
          aria-label="Negative Z axis view"
          onClick={() => orient(2, false)}
          className={`${buttonClass} h-6 min-h-6 w-8 min-w-8 text-[9px]`}
          style={{ left: "54px", top: "68px" }}
        >
          BTM
        </button>
      </div>
    </div>
  );
}
