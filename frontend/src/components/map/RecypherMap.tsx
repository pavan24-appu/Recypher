"use client";
import { useEffect, useRef } from "react";
import type { GeoJSONSource, Map as MlMap, Marker, StyleSpecification } from "maplibre-gl";

export type MapMarker = {
  id: string; lat: number; lon: number;
  kind: "origin" | "supplier" | "supplier-sealed" | "selected";
  label: string;
};

const TILE_URL = process.env.NEXT_PUBLIC_TILE_URL ?? "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
const STYLE: StyleSpecification = {
  version: 8,
  sources: { osm: { type: "raster", tiles: [TILE_URL], tileSize: 256, maxzoom: 19,
    attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors' } },
  layers: [{ id: "osm", type: "raster", source: "osm" }],
};

const COLORS: Record<MapMarker["kind"], string> = {
  origin: "#0f5e4a", supplier: "#b45309", "supplier-sealed": "#78716c", selected: "#dc2626",
};

// Display-only circle for the search radius (true search is PostGIS ST_DWithin on the server).
function circle(lat: number, lon: number, km: number, steps = 96) {
  const coords: [number, number][] = [];
  for (let i = 0; i <= steps; i++) {
    const t = (i / steps) * 2 * Math.PI;
    const dLat = (km / 110.574) * Math.sin(t);
    const dLon = (km / (111.32 * Math.cos((lat * Math.PI) / 180))) * Math.cos(t);
    coords.push([lon + dLon, lat + dLat]);
  }
  return { type: "Feature" as const, properties: {}, geometry: { type: "Polygon" as const, coordinates: [coords] } };
}

export function RecypherMap({ center, radiusKm, markers, selectedId, onSelect, route, className = "h-[480px]" }: {
  center: { lat: number; lon: number }; radiusKm?: number; markers: MapMarker[]; selectedId?: string | null;
  onSelect?: (id: string) => void; route?: GeoJSON.LineString | null; className?: string;
}) {
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<MlMap | null>(null);
  const markerRefs = useRef<Marker[]>([]);
  const ready = useRef(false);
  const lib = useRef<typeof import("maplibre-gl").default | null>(null);
  const latest = useRef({ center, radiusKm, markers, selectedId, route, onSelect });
  latest.current = { center, radiusKm, markers, selectedId, route, onSelect };

  useEffect(() => {
    let cancelled = false;
    (async () => {
      const maplibre = (await import("maplibre-gl")).default;
      if (cancelled || !el.current) return;
      lib.current = maplibre;
      const m = new maplibre.Map({ container: el.current, style: STYLE, center: [center.lon, center.lat], zoom: 8.2 });
      m.addControl(new maplibre.NavigationControl({ showCompass: false }), "top-right");
      m.addControl(new maplibre.ScaleControl({ unit: "metric" }));
      m.on("load", () => {
        m.addSource("radius", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
        m.addLayer({ id: "radius-fill", type: "fill", source: "radius", paint: { "fill-color": "#0f5e4a", "fill-opacity": 0.06 } });
        m.addLayer({ id: "radius-line", type: "line", source: "radius", paint: { "line-color": "#0f5e4a", "line-width": 1.5, "line-dasharray": [2, 2] } });
        m.addSource("route", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
        m.addLayer({ id: "route-line", type: "line", source: "route", layout: { "line-cap": "round", "line-join": "round" },
          paint: { "line-color": "#1d4ed8", "line-width": 4, "line-opacity": 0.85 } });
        ready.current = true;
        sync();
      });
      map.current = m;
    })();
    return () => { cancelled = true; markerRefs.current.forEach((mk) => mk.remove()); map.current?.remove(); map.current = null; ready.current = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function sync() {
    const m = map.current;
    const maplibre = lib.current;
    if (!m || !maplibre || !ready.current) return;
    const { center: c, radiusKm: r, markers: mks, selectedId: sel, route: rt, onSelect: os } = latest.current;
    (m.getSource("radius") as GeoJSONSource).setData(r ? circle(c.lat, c.lon, r) : { type: "FeatureCollection", features: [] });
    (m.getSource("route") as GeoJSONSource).setData(rt ? { type: "Feature", properties: {}, geometry: rt } : { type: "FeatureCollection", features: [] });
    markerRefs.current.forEach((mk) => mk.remove());
    markerRefs.current = mks.map((mk) => {
      const kind = mk.id === sel && mk.kind !== "origin" ? "selected" : mk.kind;
      const dot = document.createElement("button");
      dot.type = "button";
      dot.setAttribute("aria-label", mk.label);
      dot.title = mk.label;
      const size = kind === "origin" ? 18 : 14;
      Object.assign(dot.style, {
        width: `${size}px`, height: `${size}px`, borderRadius: kind === "origin" ? "4px" : "9999px",
        background: COLORS[kind], border: "2px solid white", boxShadow: "0 1px 4px rgba(0,0,0,.35)", cursor: "pointer",
        outline: kind === "supplier-sealed" ? "2px dashed rgba(120,113,108,.5)" : "none", outlineOffset: "2px",
      });
      if (os && mk.kind !== "origin") dot.addEventListener("click", () => os(mk.id));
      return new maplibre.Marker({ element: dot }).setLngLat([mk.lon, mk.lat]).addTo(m);
    });
    if (rt?.coordinates?.length) {
      const b = new maplibre.LngLatBounds();
      rt.coordinates.forEach((p) => b.extend(p as [number, number]));
      m.fitBounds(b, { padding: 50, duration: 500, maxZoom: 12 });
    }
  }

  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { sync(); }, [center.lat, center.lon, radiusKm, markers, selectedId, route]);

  useEffect(() => { map.current?.easeTo({ center: [center.lon, center.lat], duration: 400 }); }, [center.lat, center.lon]);

  return (
    <div className={`relative overflow-hidden rounded-lg border ${className}`}>
      <div ref={el} className="absolute inset-0" />
      <div className="pointer-events-none absolute bottom-8 left-2 rounded bg-white/90 px-2 py-1 text-[11px] text-stone-600 shadow">
        <span className="mr-2 inline-block h-2.5 w-2.5 rounded-sm" style={{ background: COLORS.origin }} />Origin
        <span className="ml-3 mr-2 inline-block h-2.5 w-2.5 rounded-full" style={{ background: COLORS.supplier }} />Disclosed supplier
        <span className="ml-3 mr-2 inline-block h-2.5 w-2.5 rounded-full" style={{ background: COLORS["supplier-sealed"] }} />Sealed (≈11 km cell)
      </div>
    </div>
  );
}
