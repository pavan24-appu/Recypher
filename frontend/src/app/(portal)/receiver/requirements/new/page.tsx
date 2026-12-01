"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Sparkles } from "lucide-react";
import { PageHeader } from "@/components/AppShell";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label, NativeSelect } from "@/components/ui/input";
import { Slider } from "@/components/ui/slider";
import { RecypherMap } from "@/components/map/RecypherMap";
import { api, ApiError } from "@/lib/api";
import { CATEGORIES, PHYSICAL_STATES, type Requirement } from "@/lib/types";

const KUNIGAL = {
  title: "Fly ash for brick manufacturing — Kunigal", material_category: "Fly ash", quantity_tonnes: "500", min_lot_tonnes: "",
  max_price_inr: "800", origin_label: "Kunigal, Karnataka", latitude: "13.0230", longitude: "77.0290", radius_km: 100,
  end_use: "Brick manufacturing", max_moisture_pct: "", min_purity_pct: "", physical_states: [] as string[],
};
const BLANK = { ...KUNIGAL, title: "", quantity_tonnes: "", max_price_inr: "", origin_label: "", end_use: "", radius_km: 50 };

export default function NewRequirement() {
  const router = useRouter();
  const [f, setF] = useState(BLANK);
  const [err, setErr] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setErr(null);
    try {
      const r = await api<Requirement>("/api/requirements", { body: {
        title: f.title, material_category: f.material_category, quantity_tonnes: f.quantity_tonnes,
        min_lot_tonnes: f.min_lot_tonnes || null, max_price_inr: f.max_price_inr, origin_label: f.origin_label,
        latitude: Number(f.latitude), longitude: Number(f.longitude), radius_km: String(f.radius_km), end_use: f.end_use || null,
        required_specs: { max_moisture_pct: f.max_moisture_pct || null, min_purity_pct: f.min_purity_pct || null,
                          physical_states: f.physical_states.length ? f.physical_states : null },
      } });
      router.push(`/receiver/requirements/${r.id}`);
    } catch (e) { setErr(e as ApiError); } finally { setBusy(false); }
  }

  const lat = Number(f.latitude), lon = Number(f.longitude);
  const validPoint = Number.isFinite(lat) && Number.isFinite(lon) && Math.abs(lat) <= 90 && Math.abs(lon) <= 180;

  return (
    <>
      <PageHeader title="New requirement" subtitle="Tell suppliers what you need. Unspecified specs stay open — they are never assumed."
        actions={<Button variant="outline" onClick={() => setF(KUNIGAL)} data-testid="preset-kunigal"><Sparkles />Use preset: 500 t fly ash · Kunigal</Button>} />
      <form onSubmit={submit} className="grid gap-6 lg:grid-cols-[1fr_1fr]">
        <Card>
          <CardHeader><CardTitle>What and how much</CardTitle></CardHeader>
          <CardContent className="space-y-4">
            <div className="space-y-1.5"><Label htmlFor="t">Title</Label><Input id="t" required value={f.title} onChange={set("title")} /></div>
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1.5"><Label htmlFor="cat">Material</Label>
                <NativeSelect id="cat" value={f.material_category} onChange={set("material_category")}>{CATEGORIES.map((c) => <option key={c}>{c}</option>)}</NativeSelect></div>
              <div className="space-y-1.5"><Label htmlFor="use">End use</Label><Input id="use" value={f.end_use} onChange={set("end_use")} placeholder="e.g. Brick manufacturing" /></div>
              <div className="space-y-1.5"><Label htmlFor="qty">Quantity (tonnes)</Label><Input id="qty" type="number" min={1} required value={f.quantity_tonnes} onChange={set("quantity_tonnes")} /></div>
              <div className="space-y-1.5"><Label htmlFor="lot">Minimum lot (t, optional)</Label><Input id="lot" type="number" min={1} value={f.min_lot_tonnes} onChange={set("min_lot_tonnes")} placeholder="default 20% of quantity" /></div>
              <div className="space-y-1.5"><Label htmlFor="max">Max material price (₹/tonne)</Label><Input id="max" type="number" min={0} required value={f.max_price_inr} onChange={set("max_price_inr")} /></div>
            </div>
            <fieldset className="space-y-3 rounded-md border p-3">
              <legend className="px-1 text-xs font-medium text-muted-foreground">Mandatory specifications (optional)</legend>
              <div className="grid grid-cols-2 gap-3">
                <div className="space-y-1.5"><Label htmlFor="mm">Max moisture %</Label><Input id="mm" type="number" min={0} max={100} value={f.max_moisture_pct} onChange={set("max_moisture_pct")} /></div>
                <div className="space-y-1.5"><Label htmlFor="mp">Min purity %</Label><Input id="mp" type="number" min={0} max={100} value={f.min_purity_pct} onChange={set("min_purity_pct")} /></div>
              </div>
              <div className="flex flex-wrap gap-2">{PHYSICAL_STATES.map((s) => (
                <label key={s} className="flex items-center gap-1 text-xs">
                  <input type="checkbox" checked={f.physical_states.includes(s)}
                    onChange={(e) => setF({ ...f, physical_states: e.target.checked ? [...f.physical_states, s] : f.physical_states.filter((x) => x !== s) })} />{s}
                </label>))}</div>
              <p className="text-xs text-muted-foreground">Suppliers that haven&apos;t declared a mandatory spec are kept but flagged “Requires Technical Verification”.</p>
            </fieldset>
          </CardContent>
        </Card>
        <Card>
          <CardHeader><CardTitle>Where</CardTitle></CardHeader>
          <CardContent className="space-y-4">
            <div className="space-y-1.5"><Label htmlFor="ol">Delivery location</Label><Input id="ol" required value={f.origin_label} onChange={set("origin_label")} /></div>
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1.5"><Label htmlFor="lat">Latitude</Label><Input id="lat" required inputMode="decimal" value={f.latitude} onChange={set("latitude")} /></div>
              <div className="space-y-1.5"><Label htmlFor="lon">Longitude</Label><Input id="lon" required inputMode="decimal" value={f.longitude} onChange={set("longitude")} /></div>
            </div>
            <div className="space-y-2"><Label>Search radius: <span className="tabular-nums">{f.radius_km} km</span></Label>
              <Slider aria-label="Search radius" min={10} max={300} step={5} value={[f.radius_km]} onValueChange={(v) => setF({ ...f, radius_km: v[0] })} /></div>
            {validPoint && <RecypherMap className="h-64" center={{ lat, lon }} radiusKm={f.radius_km}
              markers={[{ id: "o", lat, lon, kind: "origin", label: f.origin_label || "Delivery point" }]} />}
          </CardContent>
        </Card>
        <div className="lg:col-span-2">
          {err && <Alert variant="destructive" className="mb-3"><AlertDescription>{err.message}</AlertDescription></Alert>}
          <Button type="submit" size="lg" disabled={busy} data-testid="submit-requirement">{busy ? "Saving…" : "Save & find matches"}</Button>
        </div>
      </form>
    </>
  );
}
