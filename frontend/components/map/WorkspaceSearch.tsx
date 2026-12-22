"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Search, MapPin } from "lucide-react";
import type { GeocodeMapContext, GeocodeResponse, GeocodeResult } from "@/lib/types";
import { api } from "@/lib/api";

function formatResultMeta(place: GeocodeResult): string {
  const parts = [`${place.lat.toFixed(5)}, ${place.lng.toFixed(5)}`, place.provider];
  const accuracy = place.accuracy_label || place.granularity;
  if (accuracy) parts.push(accuracy.toLowerCase().replace(/_/g, " "));
  if (place.readiness) parts.push(place.readiness.toLowerCase());
  if (place.provider === "nominatim") parts.push("© OSM");
  return parts.join(" · ");
}

export default function WorkspaceSearch({
  onClose,
  onNavigate,
  variant = "dock",
  mapContext = "osm",
}: {
  onClose: () => void;
  onNavigate: (lng: number, lat: number) => void;
  variant?: "dock" | "floating";
  mapContext?: GeocodeMapContext;
}) {
  const [query, setQuery] = useState("");
  const [places, setPlaces] = useState<GeocodeResult[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [fallbackNote, setFallbackNote] = useState<string | null>(null);
  const [active, setActive] = useState(0);
  const [trackedMapContext, setTrackedMapContext] = useState(mapContext);
  const request = useRef(0);
  const abortRef = useRef<AbortController | null>(null);
  const inflightKeyRef = useRef<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  if (mapContext !== trackedMapContext) {
    setTrackedMapContext(mapContext);
    setBusy(false);
    setPlaces([]);
    setFallbackNote(null);
    setError("");
    setActive(0);
  }

  const cancelAndClear = useCallback(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    inflightKeyRef.current = null;
    request.current++;
    setBusy(false);
    setPlaces([]);
    setFallbackNote(null);
    setError("");
    setActive(0);
  }, []);

  // Abort in-flight requests on map context change (state resets during render above).
  useEffect(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    inflightKeyRef.current = null;
    request.current++;
  }, [mapContext]);

  useEffect(() => {
    const dismiss = (event: PointerEvent) => {
      if (!(event.target instanceof Element) || !event.target.closest('[data-workspace-popup="search"]')) {
        cancelAndClear();
        onClose();
      }
    };
    document.addEventListener("pointerdown", dismiss);
    return () => document.removeEventListener("pointerdown", dismiss);
  }, [onClose, cancelAndClear]);

  useEffect(() => {
    const focusSearch = () => inputRef.current?.focus();
    window.addEventListener("geoai:open-location-search", focusSearch);
    return () => window.removeEventListener("geoai:open-location-search", focusSearch);
  }, []);

  const resultList = useRef<HTMLDivElement>(null);
  useEffect(() => () => {
    abortRef.current?.abort();
    request.current++;
  }, []);
  useEffect(() => {
    resultList.current?.querySelector('[aria-current="true"]')?.scrollIntoView({ block: "nearest" });
  }, [active]);

  const coordinate = query.trim().match(/^(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)$/);
  const lat = coordinate ? Number(coordinate[1]) : NaN;
  const lng = coordinate ? Number(coordinate[2]) : NaN;
  const validCoordinate = !!coordinate && Math.abs(lat) <= 90 && Math.abs(lng) <= 180;

  const searchPlaces = async () => {
    const trimmed = query.trim();
    if (validCoordinate) {
      cancelAndClear();
      onNavigate(lng, lat);
      onClose();
      return;
    }
    if (coordinate) {
      cancelAndClear();
      setError("Latitude must be −90 to 90 and longitude −180 to 180.");
      return;
    }
    if (trimmed.length < 2) {
      cancelAndClear();
      setError("Enter at least two characters or latitude, longitude.");
      return;
    }

    const dedupKey = `${mapContext}::${trimmed.toLowerCase().replace(/\s+/g, " ")}`;
    if (busy && inflightKeyRef.current === dedupKey) {
      return;
    }

    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    inflightKeyRef.current = dedupKey;
    const sequence = ++request.current;

    setError("");
    setFallbackNote(null);
    setPlaces([]);
    setBusy(true);
    try {
      const data = await api.get<GeocodeResponse>(
        `/api/geocode?q=${encodeURIComponent(trimmed)}&map_context=${encodeURIComponent(mapContext)}`,
        controller.signal,
      );
      if (sequence !== request.current || controller.signal.aborted) return;
      if (data.status === "UNAVAILABLE") {
        setError(data.message || "Location search is unavailable. Enter latitude, longitude directly.");
        return;
      }
      if (data.fallback_used && data.provider_used) {
        const reason = data.fallback_reason ? ` (${data.fallback_reason.replace(/_/g, " ")})` : "";
        setFallbackNote(`Fallback active: ${data.provider_used}${reason}`);
      }
      setPlaces(data.results);
      setActive(0);
      if (!data.results.length) {
        setError("No places found. Try a city, address or coordinates.");
      }
    } catch (err) {
      if ((err as { name?: string })?.name === "AbortError" || controller.signal.aborted) return;
      if (sequence === request.current) {
        setError("Location search is unavailable. Try again or enter coordinates.");
      }
    } finally {
      if (sequence === request.current) {
        inflightKeyRef.current = null;
        abortRef.current = null;
        setBusy(false);
      }
    }
  };

  const choose = (index: number) => {
    const place = places[index];
    if (!place) return;
    onNavigate(place.lng, place.lat);
    cancelAndClear();
    onClose();
  };

  const count = places.length;
  const isDock = variant === "dock";
  return (
    <section
      data-workspace-popup="search"
      aria-label="Workspace search"
      className={isDock ? "relative w-full max-w-[380px]" : "absolute left-1/2 top-[72px] z-50 w-[480px] max-w-[calc(100%-5rem)] -translate-x-1/2"}
    >
      <div className={isDock ? "workspace-dock-search flex h-8 items-center gap-2 px-2 text-foreground transition-colors" : "flex items-center gap-2.5 rounded-xl border border-border bg-background/95 px-3.5 text-foreground shadow-xl backdrop-blur-md"}>
        <Search className="size-3.5 shrink-0 text-muted-foreground" />
        <input
          ref={inputRef}
          autoFocus={!isDock}
          aria-label="Search workspace query"
          className={isDock ? "h-7 min-w-0 flex-1 !border-0 !bg-transparent !shadow-none text-xs text-foreground placeholder:text-muted-foreground outline-none !ring-0 !outline-none" : "h-11 min-w-0 flex-1 !border-0 !bg-transparent !shadow-none text-sm text-foreground placeholder:text-muted-foreground outline-none !ring-0 !outline-none"}
          placeholder="Search map"
          title="Search by city, address or coordinates"
          value={query}
          onChange={event => {
            cancelAndClear();
            setQuery(event.target.value);
          }}
          onKeyDown={event => {
            if (event.key === "Escape") {
              event.stopPropagation();
              cancelAndClear();
              onClose();
            }
            if (event.key === "ArrowDown" || event.key === "ArrowUp") {
              event.preventDefault();
              setActive(previous => Math.max(0, Math.min(count - 1, previous + (event.key === "ArrowDown" ? 1 : -1))));
            }
            if (event.key === "Enter") {
              event.preventDefault();
              if (!places.length) void searchPlaces();
              else choose(active);
            }
          }}
        />
        <button
          type="button"
          className="shrink-0 rounded-lg bg-primary px-2.5 py-1 text-xs font-medium text-primary-foreground transition-colors hover:bg-primary/90 disabled:opacity-40"
          disabled={busy}
          onClick={() => void searchPlaces()}
        >
          {busy ? "Searching…" : "Find"}
        </button>
      </div>
      {error && (
        <p role="alert" className={isDock ? "absolute left-0 right-0 top-full z-50 mt-1.5 rounded-lg border border-destructive/30 bg-background/95 px-3.5 py-2.5 text-xs text-destructive shadow-md backdrop-blur-md" : "mt-2 rounded-lg border border-destructive/30 bg-background/95 px-3.5 py-2.5 text-xs text-destructive shadow-md backdrop-blur-md"}>
          {error}
        </p>
      )}
      {places.length > 0 && (
        <div
          ref={resultList}
          className={isDock ? "absolute left-0 right-0 top-full z-50 mt-1.5 max-h-64 overflow-y-auto rounded-xl border border-border bg-background/95 p-1.5 text-foreground shadow-xl backdrop-blur-md" : "mt-2 max-h-64 overflow-y-auto rounded-xl border border-border bg-background/95 p-1.5 text-foreground shadow-xl backdrop-blur-md"}
          aria-label="Search results"
        >
          {fallbackNote && (
            <p className="mb-1 rounded-md border border-warning/30 bg-warning/10 px-2.5 py-1 text-[10px] text-warning-text">
              {fallbackNote}
            </p>
          )}
          {places.map((place, index) => (
            <button
              type="button"
              key={`${place.name}-${place.provider}-${index}`}
              aria-current={active === index ? "true" : undefined}
              className={`flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-xs transition-colors ${active === index ? "bg-primary/10 text-foreground" : "hover:bg-muted/60"}`}
              onClick={() => choose(index)}
            >
              <MapPin className="size-4 shrink-0 text-primary" />
              <span>
                {place.name}
                <span className="block text-[10px] text-muted-foreground">{formatResultMeta(place)}</span>
              </span>
            </button>
          ))}
        </div>
      )}
    </section>
  );
}
