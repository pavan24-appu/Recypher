"use client";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Plus, Trash2, Upload } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { CATEGORIES, PHYSICAL_STATES, type Listing } from "@/lib/types";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label, NativeSelect, Textarea } from "@/components/ui/input";

type Facility = { id: string; legal_entity_name: string; district: string };
const emptyFacility = { legal_entity_name: "", plant_address: "", facility_code: "", contact_name: "", contact_phone: "",
  contact_email: "", district: "", state: "Karnataka", industry: "", latitude: "", longitude: "" };

// Optional fields are sent as null when blank — the platform never fills in unverified specs.
const nul = (s: string) => (s.trim() === "" ? null : s.trim());

export function ListingForm({ existing }: { existing?: Listing }) {
  const router = useRouter();
  const fac = useApi<Facility[]>(existing ? null : "/api/facilities/mine");
  const [newFac, setNewFac] = useState(emptyFacility);
  const [facilityId, setFacilityId] = useState<string>("");
  const [f, setF] = useState({
    title: existing?.title ?? "", material_category: existing?.material_category ?? "Fly ash",
    raw_description: existing?.raw_description ?? "", quantity_tonnes: existing?.quantity_tonnes ?? "",
    unit_price_inr: existing?.unit_price_inr ?? "", physical_state: existing?.physical_state ?? "",
    moisture_pct: existing?.moisture_pct ?? "", purity_pct: existing?.purity_pct ?? "",
    available_from: existing?.available_from ?? "", status: existing?.status ?? "active",
  });
  const [chem, setChem] = useState<[string, string][]>(Object.entries(existing?.chemical_composition ?? {}).map(([k, v]) => [k, String(v)]));
  const [file, setFile] = useState<File | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => setF({ ...f, [k]: e.target.value });

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true); setErr(null);
    try {
      const chemObj = chem.filter(([k, v]) => k.trim() && v.trim()).reduce<Record<string, number>>((a, [k, v]) => ({ ...a, [k.trim()]: Number(v) }), {});
      const body = {
        title: f.title, material_category: f.material_category, raw_description: f.raw_description,
        quantity_tonnes: f.quantity_tonnes, unit_price_inr: nul(f.unit_price_inr), physical_state: nul(f.physical_state),
        moisture_pct: nul(f.moisture_pct), purity_pct: nul(f.purity_pct),
        chemical_composition: Object.keys(chemObj).length ? chemObj : null, available_from: nul(f.available_from),
      };
      let listing: Listing;
      if (existing) {
        listing = await api<Listing>(`/api/listings/${existing.id}`, { method: "PATCH", body: { ...body, status: f.status } });
      } else {
        let fid = facilityId;
        if (!fid) {
          const created = await api<Facility>("/api/facilities", { body: {
            ...Object.fromEntries(Object.entries(newFac).map(([k, v]) => [k, nul(v)])),
            legal_entity_name: newFac.legal_entity_name, district: newFac.district, state: newFac.state || "Karnataka",
            latitude: Number(newFac.latitude), longitude: Number(newFac.longitude) } });
          fid = created.id;
        }
        listing = await api<Listing>("/api/listings", { body: { ...body, facility_id: fid } });
      }
      if (file) {
        const fd = new FormData();
        fd.append("file", file);
        await api(`/api/listings/${listing.id}/documents`, { form: fd });
      }
      router.push("/sender");
    } catch (e2) {
      const a = e2 as ApiError;
      const d = Array.isArray(a.details) ? (a.details as { loc: string[]; msg: string }[]).map((x) => `${x.loc.slice(-1)[0]}: ${x.msg}`).join("; ") : "";
      setErr(`${a.message}${d ? ` — ${d}` : ""}`);
    } finally { setBusy(false); }
  }

  return (
    <form onSubmit={submit} className="grid gap-6 lg:grid-cols-2">
      {!existing && (
        <Card className="lg:col-span-2">
          <CardHeader><CardTitle>Facility</CardTitle>
            <CardDescription>Identity, address, contacts and exact coordinates stay sealed from buyers until they like, shortlist or request a quote.</CardDescription></CardHeader>
          <CardContent className="space-y-4">
            <NativeSelect aria-label="Facility" value={facilityId} onChange={(e) => setFacilityId(e.target.value)}>
              <option value="">+ Add a new facility</option>
              {fac.data?.map((x) => <option key={x.id} value={x.id}>{x.legal_entity_name} — {x.district}</option>)}
            </NativeSelect>
            {!facilityId && (
              <div className="grid gap-3 md:grid-cols-3">
                {([["legal_entity_name", "Legal entity name *"], ["plant_address", "Plant address"], ["facility_code", "Facility / consent ID"],
                   ["contact_name", "Contact name"], ["contact_phone", "Contact phone"], ["contact_email", "Contact email"],
                   ["district", "District *"], ["industry", "Industry"], ["state", "State"],
                   ["latitude", "Latitude *"], ["longitude", "Longitude *"]] as const).map(([k, l]) => (
                  <div key={k} className="space-y-1"><Label htmlFor={`fac-${k}`}>{l}</Label>
                    <Input id={`fac-${k}`} required={l.endsWith("*")} value={newFac[k]} onChange={(e) => setNewFac({ ...newFac, [k]: e.target.value })} /></div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      )}
      <Card>
        <CardHeader><CardTitle>By-product</CardTitle></CardHeader>
        <CardContent className="space-y-4">
          <div className="space-y-1.5"><Label htmlFor="title">Listing title</Label><Input id="title" required maxLength={200} value={f.title} onChange={set("title")} /></div>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5"><Label htmlFor="cat">Category</Label>
              <NativeSelect id="cat" value={f.material_category} onChange={set("material_category")}>{CATEGORIES.map((c) => <option key={c}>{c}</option>)}</NativeSelect></div>
            <div className="space-y-1.5"><Label htmlFor="qty">Quantity available (t) *</Label><Input id="qty" type="number" min={0.01} step="0.01" required value={f.quantity_tonnes} onChange={set("quantity_tonnes")} /></div>
            <div className="space-y-1.5"><Label htmlFor="price">Unit price (₹/t)</Label><Input id="price" type="number" min={0} step="0.01" value={f.unit_price_inr} onChange={set("unit_price_inr")} placeholder="leave blank if not set" /></div>
            <div className="space-y-1.5"><Label htmlFor="avail">Available from</Label><Input id="avail" type="date" value={f.available_from} onChange={set("available_from")} /></div>
          </div>
          <div className="space-y-1.5"><Label htmlFor="desc">Description (kept verbatim)</Label>
            <Textarea id="desc" required rows={6} maxLength={6000} value={f.raw_description} onChange={set("raw_description")}
              placeholder="Source process, storage, handling, any test results you have…" />
            <p className="text-xs text-muted-foreground">We extract material, source and physical form from this text (LLM if configured, otherwise deterministic rules). Your original wording is preserved.</p></div>
          {existing && (
            <div className="space-y-1.5"><Label htmlFor="st">Status</Label>
              <NativeSelect id="st" value={f.status} onChange={set("status")}><option value="active">active</option><option value="paused">paused</option><option value="closed">closed</option></NativeSelect></div>
          )}
        </CardContent>
      </Card>
      <Card>
        <CardHeader><CardTitle>Specifications</CardTitle><CardDescription>All optional. Leave blank if unknown — blanks are shown to buyers as “not declared”, never guessed.</CardDescription></CardHeader>
        <CardContent className="space-y-4">
          <div className="grid grid-cols-3 gap-3">
            <div className="space-y-1.5"><Label htmlFor="ps">Physical state</Label>
              <NativeSelect id="ps" value={f.physical_state} onChange={set("physical_state")}><option value="">not declared</option>{PHYSICAL_STATES.map((p) => <option key={p}>{p}</option>)}</NativeSelect></div>
            <div className="space-y-1.5"><Label htmlFor="mo">Moisture %</Label><Input id="mo" type="number" min={0} max={100} step="0.01" value={f.moisture_pct} onChange={set("moisture_pct")} /></div>
            <div className="space-y-1.5"><Label htmlFor="pu">Purity %</Label><Input id="pu" type="number" min={0} max={100} step="0.01" value={f.purity_pct} onChange={set("purity_pct")} /></div>
          </div>
          <div className="space-y-2">
            <Label>Chemical composition (% by mass)</Label>
            {chem.map(([k, v], i) => (
              <div key={i} className="flex gap-2">
                <Input aria-label="Component" placeholder="e.g. SiO2_pct" value={k} onChange={(e) => setChem(chem.map((r, j) => j === i ? [e.target.value, r[1]] : r))} />
                <Input aria-label="Percent" type="number" min={0} max={100} step="0.01" value={v} onChange={(e) => setChem(chem.map((r, j) => j === i ? [r[0], e.target.value] : r))} className="w-32" />
                <Button type="button" variant="ghost" size="icon" aria-label="Remove" onClick={() => setChem(chem.filter((_, j) => j !== i))}><Trash2 /></Button>
              </div>
            ))}
            <Button type="button" variant="outline" size="sm" onClick={() => setChem([...chem, ["", ""]])}><Plus />Add component</Button>
          </div>
          <div className="space-y-1.5"><Label htmlFor="doc">Supporting document (PDF, PNG, JPG, CSV, XLSX · max 15 MB)</Label>
            <div className="flex items-center gap-2"><Upload className="h-4 w-4 text-muted-foreground" />
              <Input id="doc" type="file" accept=".pdf,.png,.jpg,.jpeg,.csv,.xlsx" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></div></div>
        </CardContent>
      </Card>
      <div className="lg:col-span-2">
        {err && <Alert variant="destructive" className="mb-3"><AlertDescription>{err}</AlertDescription></Alert>}
        <Button type="submit" size="lg" disabled={busy}>{busy ? "Saving…" : existing ? "Save changes" : "Publish listing"}</Button>
        {existing && <p className="mt-2 text-xs text-muted-foreground">Changing material facts sends the listing back to “Technical review pending”.</p>}
      </div>
    </form>
  );
}
