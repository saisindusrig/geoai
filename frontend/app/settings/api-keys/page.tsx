"use client";

import Link from "next/link";
import { ArrowLeft } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { ContentSkeleton, InlineSpinner } from "@/components/ui/loading-feedback";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { api } from "@/lib/api";
import type { SatelliteTileConfig, TerrainTileConfig } from "@/lib/map-imagery";
import type { SystemStatus } from "@/lib/types";

interface Providers {
  cesium_ion_available: boolean;
  google_3d_tiles_available: boolean;
  google_geocoding_available?: boolean;
  osm_provider_mode?: string;
  mapbox_available: boolean;
  satellite_config: SatelliteTileConfig;
  terrain_config: TerrainTileConfig;
}

const PROVIDERS = [
  { env: "GOOGLE_MAPS_API_KEY", label: "Google Maps Platform (Browser)", use: "Photorealistic 3D Tiles (HTTP-referrer restricted; Map Tiles API)" },
  { env: "GOOGLE_MAPS_SERVER_API_KEY", label: "Google Maps Platform (Server)", use: "Geocoding API v4 (backend-only; IP restricted, opt-in via GOOGLE_MAPS_GEOCODE_ENABLED)" },
  { env: "CESIUM_ION_READ_TOKEN", label: "Cesium ion (restricted read)", use: "Browser access to world terrain & OSM 3D buildings; keep upload/write keys on the server" },
  { env: "MAPBOX_TOKEN", label: "Mapbox", use: "Temporary geocoding (no cache) + HD satellite imagery" },
  { env: "OPENAI_API_KEY", label: "OpenAI", use: "AI design generation" },
  { env: "ANTHROPIC_API_KEY", label: "Anthropic", use: "AI design generation" },
  { env: "GEMINI_API_KEY", label: "Google AI Studio (Gemini)", use: "Active primary AI provider (gemini-2.5-flash, gemini-2.5-pro)" },
];

export default function ProviderStatusPage() {
  const pending = useRef(true);
  const [retryVersion, setRetryVersion] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [providers, setProviders] = useState<Providers | null>(null);
  const [systemStatus, setSystemStatus] = useState<SystemStatus | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let disposed = false;
    Promise.all([
      api.get<Providers>("/api/geocode/tile-providers").catch(() => null),
      api.get<SystemStatus>("/api/system/status").catch(() => null),
    ]).then(([tileProviders, status]) => {
      if (disposed) return;
      if (tileProviders) setProviders(tileProviders);
      if (status) setSystemStatus(status);
      setError(!tileProviders || !status ? "Some provider status could not be loaded. Check your connection and retry. Any previous results remain visible." : null);
      pending.current = false;
      setLoading(false);
    });
    return () => { disposed = true; };
  }, [retryVersion]);

  const status = (env: string): boolean | null => {
    if (systemStatus) {
      if (env === "OPENAI_API_KEY") return systemStatus.ai.openai_configured;
      if (env === "ANTHROPIC_API_KEY") return systemStatus.ai.anthropic_configured;
      if (env === "GEMINI_API_KEY") return systemStatus.ai.gemini_configured;
      if (env === "GOOGLE_MAPS_SERVER_API_KEY" && systemStatus.maps?.google_geocoding_configured !== undefined) {
        return Boolean(systemStatus.maps.google_geocoding_configured && systemStatus.maps.google_geocoding_enabled);
      }
    }
    if (!providers) return null;
    if (env === "CESIUM_ION_READ_TOKEN") return providers.cesium_ion_available;
    if (env === "GOOGLE_MAPS_API_KEY") return providers.google_3d_tiles_available;
    if (env === "GOOGLE_MAPS_SERVER_API_KEY") return providers.google_geocoding_available ?? null;
    if (env === "MAPBOX_TOKEN") return providers.mapbox_available;
    return null;
  };

  const satelliteLabel =
    providers?.satellite_config.provider === "mapbox"
      ? "Mapbox HD satellite (512px, zoom 22)"
      : "Esri World Imagery (zoom 22 fallback)";

  const terrainLabel = `Esri World Topo (tiles to z${providers?.terrain_config.max_zoom ?? 17}, overzoom to z20)`;

  return (
    <div className="flex-1 overflow-y-auto bg-background text-foreground">
      <div className="mx-auto max-w-3xl w-full px-6 py-8 pb-24 space-y-5">
        <div className="border-b border-border pb-5">
          <Link
            href="/settings"
            className="mb-3 inline-flex items-center gap-1.5 text-xs font-semibold text-primary hover:underline"
          >
            <ArrowLeft className="size-3.5" /> Back to settings
          </Link>
          <h1 className="text-3xl font-semibold tracking-tight text-foreground">Provider Status</h1>
          <p className="mt-1.5 text-sm text-foreground-secondary">
            Live status from <code className="font-data text-xs">/api/system/status</code> and tile providers.
            Keys are configured in backend <code className="font-data text-xs">.env</code>, not entered in this UI.
          </p>
        </div>

        <Card float className="border-primary/25 bg-primary/[0.04]">
          <CardContent className="space-y-3 p-5">
            <div><h2 className="text-base font-semibold">Connect Cesium World Terrain</h2><p className="mt-1 text-xs leading-relaxed text-muted-foreground">A restricted Cesium read token enables World Terrain (asset 1) and OSM Buildings (asset 96188), subject to your account access. Check the live provider status below before changing configuration.</p></div>
            <ol className="space-y-1.5 text-xs text-muted-foreground"><li>1. Create an app token with <code className="text-foreground">assets:read</code> only.</li><li>2. Restrict it to assets <code className="text-foreground">1</code> and <code className="text-foreground">96188</code>; allow the browser origin used by this deployment.</li><li>3. Add <code className="text-foreground">CESIUM_ION_READ_TOKEN=your_token</code> to the project root <code className="text-foreground">.env</code> and restart the backend.</li></ol>
            <a className="inline-flex items-center rounded-lg bg-primary px-3 py-2 text-xs font-semibold text-primary-foreground" href="https://ion.cesium.com/tokens" target="_blank" rel="noreferrer">Create Cesium ion token</a>
          </CardContent>
        </Card>

        {loading && <ContentSkeleton label="Loading provider status…" layout="rows" />}
        {error && <div role="alert" className="border-l-2 border-warning p-3 text-sm text-warning-text">{error}</div>}
        {(error || loading) && <Button variant="outline" disabled={loading} aria-busy={loading} onClick={() => {
          if (pending.current) return;
          pending.current = true;
          setLoading(true);
          setError(null);
          setRetryVersion(value => value + 1);
        }}>{loading && <InlineSpinner />}{loading ? "Loading provider status…" : "Retry provider status"}</Button>}

        {systemStatus && (
          <Card float className="divide-y divide-border">
            <CardContent className="py-3 px-4 flex items-center justify-between gap-4">
              <div>
                <div className="text-sm font-medium">Database</div>
                <div className="text-xs text-muted-foreground">{systemStatus.database_mode_label}</div>
              </div>
              <Badge variant={systemStatus.postgis_available ? "success" : "warning"}>
                {systemStatus.postgis_available ? "PostGIS" : "SQLite"}
              </Badge>
            </CardContent>
            <CardContent className="py-3 px-4 flex items-center justify-between gap-4">
              <div>
                <div className="text-sm font-medium">Jobs & storage</div>
                <div className="text-xs text-muted-foreground">
                  {systemStatus.job_store} · {systemStatus.storage_mode}
                </div>
              </div>
              <Badge variant={systemStatus.redis_available ? "success" : "secondary"}>
                Redis {systemStatus.redis_available ? "on" : "off"}
              </Badge>
            </CardContent>
            <CardContent className="py-3 px-4 flex items-center justify-between gap-4">
              <div>
                <div className="text-sm font-medium">AI provider</div>
                <div className="text-xs text-muted-foreground">
                  Active: {systemStatus.ai.active_provider}
                  {systemStatus.ai.mock_mode ? " (mock)" : ""}
                </div>
              </div>
              <Badge variant={systemStatus.ai.mock_mode ? "warning" : "success"}>
                {systemStatus.ai.configured_provider || "default"}
              </Badge>
            </CardContent>
            {systemStatus.production && (
              <CardContent className="py-3 px-4">
                <div className="flex flex-wrap gap-2">
                  <Badge variant={systemStatus.production.deployment_ready ? "success" : "warning"}>
                    {systemStatus.production.deployment_ready ? "Deployment ready" : "Needs attention"}
                  </Badge>
                  {systemStatus.production.critical_count > 0 && (
                    <Badge variant="destructive">{systemStatus.production.critical_count} critical</Badge>
                  )}
                </div>
              </CardContent>
            )}
          </Card>
        )}

        {providers && (
          <Card float className="divide-y divide-border">
            <CardContent className="py-3 px-4 flex items-center justify-between gap-4">
              <div>
                <div className="text-sm font-medium">Satellite imagery</div>
                <div className="text-xs text-muted-foreground">{satelliteLabel}</div>
              </div>
              <Badge variant={providers.satellite_config.provider === "mapbox" ? "success" : "default"}>
                {providers.satellite_config.provider === "mapbox" ? "HD" : "standard"}
              </Badge>
            </CardContent>
            <CardContent className="py-3 px-4 flex items-center justify-between gap-4">
              <div>
                <div className="text-sm font-medium">Terrain basemap</div>
                <div className="text-xs text-muted-foreground">{terrainLabel}</div>
              </div>
              <Badge variant="success">HD</Badge>
            </CardContent>
            <CardContent className="py-3 px-4 flex items-center justify-between gap-4">
              <div>
                <div className="text-sm font-medium">3D buildings</div>
                <div className="text-xs text-muted-foreground">
                  {providers.google_3d_tiles_available
                    ? "Google Photorealistic 3D Tiles"
                    : providers.cesium_ion_available
                      ? "Cesium OSM Buildings (Ion)"
                      : "Procedural OSM extrusions only"}
                </div>
              </div>
              <Badge
                variant={
                  providers.google_3d_tiles_available || providers.cesium_ion_available
                    ? "success"
                    : "warning"
                }
              >
                {providers.google_3d_tiles_available
                  ? "Google"
                  : providers.cesium_ion_available
                    ? "Cesium"
                    : "fallback"}
              </Badge>
            </CardContent>
            <CardContent className="py-3 px-4 flex items-center justify-between gap-4">
              <div>
                <div className="text-sm font-medium">Geocoding</div>
                <div className="text-xs text-muted-foreground">
                  {providers.google_geocoding_available
                    ? "Google v4 (verified Google 3D layer only) + OSM fallback"
                    : providers.mapbox_available
                      ? "Mapbox temporary (no cache) + OSM fallback"
                      : `OSM geocoder (${(providers.osm_provider_mode || "public_nominatim").replace(/_/g, " ")})`}
                </div>
              </div>
              <Badge variant={providers.google_geocoding_available || providers.osm_provider_mode === "self_hosted_nominatim" || providers.osm_provider_mode === "commercial_osm" ? "success" : "warning"}>
                {providers.google_geocoding_available
                  ? "Google v4"
                  : providers.osm_provider_mode === "self_hosted_nominatim"
                    ? "Self-hosted"
                    : providers.osm_provider_mode === "commercial_osm"
                      ? "Commercial OSM"
                      : "Public OSM"}
              </Badge>
            </CardContent>
          </Card>
        )}

        <Card float className="divide-y divide-border">
          {PROVIDERS.map((k) => {
            const s = status(k.env);
            return (
              <CardContent key={k.env} className="flex items-center gap-4 py-3 px-4">
                <div className="flex-1">
                  <div className="text-sm font-medium">{k.label}</div>
                  <div className="text-xs text-muted-foreground">
                    <code className="font-data">{k.env}</code>: {k.use}
                  </div>
                </div>
                {s === null ? (
                  <Badge variant="default">{loading ? "Checking" : "Unknown"}</Badge>
                ) : s ? (
                  <Badge variant="success">active</Badge>
                ) : (
                  <Badge variant="warning">fallback</Badge>
                )}
              </CardContent>
            );
          })}
        </Card>
      </div>
    </div>
  );
}
