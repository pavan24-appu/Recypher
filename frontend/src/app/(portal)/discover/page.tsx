"use client";
import { useEffect, useMemo, useState } from "react";
import { Search } from "lucide-react";
import { PageHeader } from "@/components/AppShell";
import { SellerPanel, SpecList } from "@/components/deals/bits";
import { RecypherMap, type MapMarker } from "@/components/map/RecypherMap";
import { ErrorState } from "@/components/states";
import { Badge } from "@/components/ui/badge";
import { Input, Label, NativeSelect } from "@/components/ui/input";
import { Sheet } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { Slider } from "@/components/ui/slider";
import { useApi } from "@/lib/hooks";
import { num } from "@/lib/landedCost";
import { CATEGORIES, isDisclosed, type Listing } from "@/lib/types";

const PLACES = {
  Kunigal: { lat: 13.023, lon: 77.029 }, Tumakuru: { lat: 13.3409, lon: 77.101 }, Bengaluru: { lat: 12.9716, lon: 77.5946 },
  Mysuru: { lat: 12.2958, lon: 76.6394 }, Mandya: { lat: 12.524, lon: 76.896 },
} as const;

export default function Discover() {
  const [place, setPlace] = useState<keyof typeof PLACES>("Kunigal");
  const [radius, setRadius] = useState(100);
  const [category, setCategory] = useState("");
  const [qInput, setQInput] = useState("");
  const [q, setQ] = useState("");
  const [sel, setSel] = useState<string | null>(null);
  useEffect(() => { const t = setTimeout(() => setQ(qInput.trim()), 350); return () => clearTimeout(t); }, [qInput]);

  const center = PLACES[place];
  const { data, error, loading, reload } = useApi<{ items: Listing[]; note: string }>("/api/map/listings",
    { lat: center.lat, lon: center.lon, radius_km: radius, category: category || undefined, q: q || undefined });
  const markers: MapMarker[] = useMemo(() => [
    { id: "origin", ...center, kind: "origin", label: `${place} (search centre)` },
    ...(data?.items ?? []).map((l) => ({ id: l.id, lat: l.location.lat, lon: l.location.lon,
      kind: (l.disclosure === "sealed" ? "supplier-sealed" : "supplier") as MapMarker["kind"],
      label: `${l.material_category} · ${num(l.quantity_tonnes)} t · ${isDisclosed(l.seller) ? l.seller.legal_entity_name : l.seller.seller_alias}` })),
  ], [data, center, place]);
  const selected = data?.items.find((l) => l.id === sel) ?? null;

  return (
    <>
      <PageHeader title="Spatial discovery" subtitle="Nearby by-product supply across the Karnataka sample corpus. Sealed suppliers appear at an ≈11 km grid-cell centre." />
      <div className="mb-4 grid gap-4 rounded-lg border bg-card p-4 md:grid-cols-4">
        <div className="space-y-1.5"><Label htmlFor="kw">Material keyword</Label>
          <div className="relative"><Search className="absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
            <Input id="kw" className="pl-8" placeholder="e.g. fly ash, slag" value={qInput} onChange={(e) => setQInput(e.target.value)} maxLength={80} /></div></div>
        <div className="space-y-1.5"><Label htmlFor="cat">Category</Label>
          <NativeSelect id="cat" value={category} onChange={(e) => setCategory(e.target.value)}><option value="">All categories</option>{CATEGORIES.map((c) => <option key={c}>{c}</option>)}</NativeSelect></div>
        <div className="space-y-1.5"><Label htmlFor="pl">Centre</Label>
          <NativeSelect id="pl" value={place} onChange={(e) => setPlace(e.target.value as keyof typeof PLACES)}>{Object.keys(PLACES).map((p) => <option key={p}>{p}</option>)}</NativeSelect></div>
        <div className="space-y-2"><Label>Radius: {radius} km</Label><Slider aria-label="Radius" min={10} max={300} step={5} value={[radius]} onValueChange={(v) => setRadius(v[0])} /></div>
      </div>
      {error ? <ErrorState error={error} onRetry={reload} /> : (
        <div className="grid gap-4 lg:grid-cols-[2fr_1fr]">
          <div className="relative">
            <RecypherMap className="h-[560px]" center={center} radiusKm={radius} markers={markers} selectedId={sel} onSelect={setSel} />
            {loading && <div className="absolute right-14 top-3 rounded bg-white/90 px-2 py-1 text-xs shadow">Loading…</div>}
          </div>
          <div className="max-h-[560px] space-y-2 overflow-y-auto">
            {loading && !data ? Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-16" />) :
              !data?.items.length ? <p className="text-sm text-muted-foreground">No active listings match these filters.</p> :
              data.items.map((l) => (
                <button key={l.id} onClick={() => setSel(l.id)} className={`w-full rounded-md border p-3 text-left text-sm hover:bg-secondary ${sel === l.id ? "border-primary" : ""}`}>
                  <div className="flex items-center justify-between"><span className="font-medium">{l.material_category}</span>
                    {l.is_sample && <Badge variant="sample">Sample</Badge>}</div>
                  <p className="text-xs text-muted-foreground">{num(l.quantity_tonnes)} t · {l.unit_price_inr ? `₹${num(l.unit_price_inr)}/t` : "price n/d"} · {l.district} · {l.disclosure}</p>
                </button>))}
            {data && <p className="text-xs text-muted-foreground">{data.note}</p>}
          </div>
        </div>
      )}
      <Sheet open={!!selected} onOpenChange={(o) => !o && setSel(null)} title={selected?.title ?? ""} description={selected ? `${selected.material_category} · ${selected.district}` : ""}>
        {selected && <div className="space-y-4"><SellerPanel listing={selected} /><SpecList l={selected} />
          {selected.raw_description && <p className="whitespace-pre-wrap rounded-md bg-muted/50 p-3 text-sm">{selected.raw_description}</p>}
          <p className="text-xs text-muted-foreground">To compare delivered cost and request a quote, create a requirement — matching computes OSRM road distances from your delivery point.</p></div>}
      </Sheet>
    </>
  );
}
