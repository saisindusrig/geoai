"use client";

import { useEffect, useRef, useState } from "react";
import { Search, MapPin } from "lucide-react";
import type { GeocodeResult } from "@/lib/types";
import { api } from "@/lib/api";

export default function WorkspaceSearch({
  onClose,
  onNavigate,
  variant = "dock",
}: {
  onClose: () => void;
  onNavigate: (lng: number, lat: number) => void;
  variant?: "dock" | "floating";
}) {
  const [query, setQuery] = useState("");
  const [places, setPlaces] = useState<GeocodeResult[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [active, setActive] = useState(0);
  const request = useRef(0);
  const inputRef = useRef<HTMLInputElement>(null);
  useEffect(() => {
    const dismiss = (event: PointerEvent) => {
      if (!(event.target instanceof Element) || !event.target.closest('[data-workspace-popup="search"]')) {
        setPlaces([]);
        setError("");
        onClose();
      }
    };
    document.addEventListener("pointerdown", dismiss);
    return () => document.removeEventListener("pointerdown", dismiss);
  }, [onClose]);
  useEffect(() => {
    const focusSearch = () => inputRef.current?.focus();
    window.addEventListener("geoai:open-location-search", focusSearch);
    return () => window.removeEventListener("geoai:open-location-search", focusSearch);
  }, []);
  const resultList = useRef<HTMLDivElement>(null);
  useEffect(() => () => { request.current++; }, []);
  useEffect(() => { resultList.current?.querySelector('[aria-current="true"]')?.scrollIntoView({ block: "nearest" }); }, [active]);
  const coordinate = query.trim().match(/^(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)$/);
  const lat = coordinate ? Number(coordinate[1]) : NaN, lng = coordinate ? Number(coordinate[2]) : NaN;
  const validCoordinate = !!coordinate && Math.abs(lat) <= 90 && Math.abs(lng) <= 180;
  const searchPlaces = async () => {
    const sequence = ++request.current;
    setError(""); setPlaces([]);
    if (validCoordinate) { onNavigate(lng, lat); onClose(); return; }
    if (coordinate) { setError("Latitude must be −90 to 90 and longitude −180 to 180."); return; }
    if (query.trim().length < 2) { setError("Enter at least two characters or latitude, longitude."); return; }
    setBusy(true);
    try { const data = await api.get<{ results: GeocodeResult[] }>(`/api/geocode?q=${encodeURIComponent(query.trim())}`); if (sequence === request.current) { setPlaces(data.results); setActive(0); if (!data.results.length) setError("No places found. Try a city, address or coordinates."); } }
    catch { if (sequence === request.current) setError("Location search is unavailable. Try again or enter coordinates."); }
    finally { if (sequence === request.current) setBusy(false); }
  };
  const choose = (index: number) => {
    const place = places[index];
    if (!place) return;
    onNavigate(place.lng, place.lat);
    setPlaces([]);
    setError("");
    onClose();
  };
  const count = places.length;
  const isDock = variant === "dock";
  return <section data-workspace-popup="search" aria-label="Workspace search" className={isDock ? "relative w-full max-w-[380px]" : "absolute left-1/2 top-[72px] z-50 w-[480px] max-w-[calc(100%-5rem)] -translate-x-1/2"}>
    <div className={isDock ? "flex h-8 items-center gap-2 border-b border-border/70 px-1 text-foreground transition-colors focus-within:border-primary" : "flex items-center gap-2.5 rounded-xl border border-border bg-background/95 px-3.5 text-foreground shadow-xl backdrop-blur-md"}>
      <Search className="size-3.5 shrink-0 text-muted-foreground" />
      <input
        ref={inputRef}
        autoFocus={!isDock}
        aria-label="Search workspace query"
        className={isDock ? "h-7 min-w-0 flex-1 !border-0 !bg-transparent !shadow-none text-xs text-foreground placeholder:text-muted-foreground outline-none !ring-0 !outline-none" : "h-11 min-w-0 flex-1 !border-0 !bg-transparent !shadow-none text-sm text-foreground placeholder:text-muted-foreground outline-none !ring-0 !outline-none"}
        placeholder="City, address or latitude, longitude…"
        value={query}
        onChange={event => { request.current++; setBusy(false); setQuery(event.target.value); setActive(0); setPlaces([]); setError(""); }}
        onKeyDown={event => {
          if (event.key === "Escape") { event.stopPropagation(); setPlaces([]); setError(""); onClose(); }
          if (event.key === "ArrowDown" || event.key === "ArrowUp") { event.preventDefault(); setActive(previous => Math.max(0, Math.min(count - 1, previous + (event.key === "ArrowDown" ? 1 : -1)))); }
          if (event.key === "Enter") { event.preventDefault(); if (!places.length) void searchPlaces(); else choose(active); }
        }}
      />
      <button type="button" className="shrink-0 rounded-lg bg-primary px-2.5 py-1 text-xs font-medium text-primary-foreground transition-colors hover:bg-primary/90 disabled:opacity-40" disabled={busy} onClick={() => void searchPlaces()}>{busy ? "Searching…" : "Find"}</button>
    </div>
    {error && <p role="alert" className={isDock ? "absolute left-0 right-0 top-full z-50 mt-1.5 rounded-lg border border-destructive/30 bg-background/95 px-3.5 py-2.5 text-xs text-destructive shadow-md backdrop-blur-md" : "mt-2 rounded-lg border border-destructive/30 bg-background/95 px-3.5 py-2.5 text-xs text-destructive shadow-md backdrop-blur-md"}>{error}</p>}
    {places.length > 0 && <div ref={resultList} className={isDock ? "absolute left-0 right-0 top-full z-50 mt-1.5 max-h-64 overflow-y-auto rounded-xl border border-border bg-background/95 p-1.5 text-foreground shadow-xl backdrop-blur-md" : "mt-2 max-h-64 overflow-y-auto rounded-xl border border-border bg-background/95 p-1.5 text-foreground shadow-xl backdrop-blur-md"} aria-label="Search results">{places.map((place, index) => <button type="button" key={`${place.name}-${index}`} aria-current={active === index ? "true" : undefined} className={`flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-xs transition-colors ${active === index ? "bg-primary/10 text-foreground" : "hover:bg-muted/60"}`} onClick={() => choose(index)}><MapPin className="size-4 shrink-0 text-primary" /><span>{place.name}<span className="block text-[10px] text-muted-foreground">{place.lat.toFixed(5)}, {place.lng.toFixed(5)} · {place.provider}</span></span></button>)}</div>}
  </section>;
}





