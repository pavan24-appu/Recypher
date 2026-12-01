"use client";
import { Fragment } from "react";
import { Building2, EyeOff, FileText, Info, Lock, Phone } from "lucide-react";
import type { Candidate, Listing, Match, Transport } from "@/lib/types";
import { isDisclosed } from "@/lib/types";
import { Badge } from "@/components/ui/badge";
import { Input, Label } from "@/components/ui/input";
import { Slider } from "@/components/ui/slider";

export function TierBadge({ tier }: { tier: Match["tier"] }) {
  const v = tier === "Potential Match" ? "success" : tier === "Requires Technical Verification" ? "warning" : "destructive";
  return <Badge variant={v}>{tier}</Badge>;
}

export function FreightRateControl({ value, onChange }: { value: number; onChange: (v: number) => void }) {
  return (
    <div className="rounded-lg border border-dashed border-warning/60 bg-warning/5 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Label htmlFor="freight-rate" className="flex items-center gap-2">
          Freight rate <Badge variant="warning">Demonstration assumption</Badge>
        </Label>
        <div className="flex items-center gap-1 text-sm">
          ₹<Input id="freight-rate" type="number" min={0} max={20} step={0.1} value={value}
            onChange={(e) => onChange(Math.max(0, Math.min(20, Number(e.target.value) || 0)))} className="h-8 w-20 text-right" />
          /tonne-km
        </div>
      </div>
      <Slider className="mt-3" aria-label="Freight rate sensitivity" min={1} max={10} step={0.1} value={[value]} onValueChange={(v) => onChange(v[0])} />
      <p className="mt-2 text-xs text-muted-foreground">
        Not an official logistics quote. Drag to see how delivered cost responds to freight rates; actual rates vary by carrier, lane, season and return loads.
      </p>
    </div>
  );
}

const COMPONENT_LABELS: Record<string, string> = {
  material: "Material / category similarity", quantity: "Quantity suitability",
  specification: "Specification completeness & alignment", price: "Price suitability", proximity: "Spatial proximity",
};

export function MatchRationale({ match }: { match: Match }) {
  return (
    <div className="space-y-3">
      <div className="flex items-center gap-3">
        <TierBadge tier={match.tier} />
        <span className="text-sm text-muted-foreground">Composite score <span className="font-semibold text-foreground">{(match.composite_score * 100).toFixed(0)}</span>/100</span>
      </div>
      {Object.entries(match.components).map(([k, c]) => (
        <div key={k}>
          <div className="flex justify-between text-xs"><span>{COMPONENT_LABELS[k]} <span className="text-muted-foreground">({(c.weight * 100).toFixed(0)}%)</span></span>
            <span className="tabular-nums">{(c.score * 100).toFixed(0)}</span></div>
          <div className="mt-1 h-1.5 rounded-full bg-secondary"><div className="h-1.5 rounded-full bg-primary" style={{ width: `${c.score * 100}%` }} /></div>
          <p className="mt-1 text-xs text-muted-foreground">{c.explanation}</p>
        </div>
      ))}
      {match.flags.length > 0 && (
        <ul className="space-y-1 rounded-md bg-warning/10 p-3 text-xs text-warning-foreground">
          {match.flags.map((f) => <li key={f} className="flex gap-2"><Info className="mt-0.5 h-3 w-3 shrink-0" />{f}</li>)}
        </ul>
      )}
      {match.missing_fields.length > 0 && (
        <p className="text-xs text-muted-foreground">Not declared (treated as unknown, not compatible): {match.missing_fields.join(", ")}</p>
      )}
      <p className="text-[11px] leading-snug text-muted-foreground">{match.disclaimer}</p>
    </div>
  );
}

export function TransportCard({ t }: { t: Transport }) {
  return (
    <div className="space-y-2 text-sm">
      <div className="flex items-center justify-between">
        <span className="font-medium">{t.mode_label}</span>
        <Badge variant="secondary">feasibility {(t.feasibility * 100).toFixed(0)}%</Badge>
      </div>
      {t.trips !== null && <p className="text-xs text-muted-foreground">≈ {t.trips} trip(s) × {t.payload_per_trip_t} t (indicative payload)</p>}
      <ul className="list-disc space-y-0.5 pl-4 text-xs">{t.rationale.map((r) => <li key={r}>{r}</li>)}</ul>
      {t.caveats.length > 0 && <ul className="list-disc space-y-0.5 pl-4 text-xs text-warning-foreground">{t.caveats.map((r) => <li key={r}>{r}</li>)}</ul>}
      {t.alternatives.length > 0 && <p className="text-xs text-muted-foreground">Alternatives: {t.alternatives.map((a) => `${a.mode_label} (${Math.round(a.suitability * 100)}%)`).join(" · ")}</p>}
    </div>
  );
}

export function SellerPanel({ listing }: { listing: Listing }) {
  const s = listing.seller;
  if (!isDisclosed(s)) {
    return (
      <div className="rounded-lg border border-dashed bg-muted/40 p-4">
        <div className="flex items-center gap-2 font-medium"><EyeOff className="h-4 w-4" /> Seller sealed · <span className="font-mono">{s.seller_alias}</span></div>
        <p className="mt-1 text-sm text-muted-foreground">{listing.district}, {listing.state} · location shown as an ≈11 km grid cell.</p>
        <p className="mt-2 text-xs text-muted-foreground"><Lock className="mr-1 inline h-3 w-3" />{listing.sealed_notice}</p>
        {!!listing.document_count && <p className="mt-1 text-xs text-muted-foreground">{listing.document_count} supporting document(s) available after disclosure.</p>}
      </div>
    );
  }
  return (
    <div className="rounded-lg border bg-success/5 p-4" data-testid="seller-disclosed">
      <div className="flex items-center gap-2 font-medium"><Building2 className="h-4 w-4" />{s.legal_entity_name}</div>
      <dl className="mt-2 grid grid-cols-[110px_1fr] gap-y-1 text-sm">
        <dt className="text-muted-foreground">Plant address</dt><dd>{s.plant_address ?? "—"}</dd>
        <dt className="text-muted-foreground">Facility ID</dt><dd className="font-mono text-xs">{s.facility_code ?? "—"}</dd>
        <dt className="text-muted-foreground">Contact</dt>
        <dd className="flex flex-wrap items-center gap-2">{s.contact_name ?? "—"}{s.contact_phone && <span className="inline-flex items-center gap-1"><Phone className="h-3 w-3" />{s.contact_phone}</span>}{s.contact_email}</dd>
        <dt className="text-muted-foreground">Coordinates</dt><dd className="font-mono text-xs">{listing.location.lat.toFixed(4)}, {listing.location.lon.toFixed(4)}</dd>
      </dl>
      {listing.documents.length > 0 && (
        <ul className="mt-3 space-y-1 text-sm">
          {listing.documents.map((d) => (
            <li key={d.id}><a className="inline-flex items-center gap-1 text-primary underline" href={`/api/listings/${listing.id}/documents/${d.id}`}><FileText className="h-3 w-3" />{d.filename}</a></li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function SpecList({ l }: { l: Listing }) {
  const rows: [string, string | null][] = [
    ["Quantity", `${l.quantity_tonnes} t`], ["Unit price", l.unit_price_inr ? `₹${l.unit_price_inr}/t` : null],
    ["Physical state", l.physical_state], ["Moisture", l.moisture_pct ? `${l.moisture_pct}%` : null],
    ["Purity", l.purity_pct ? `${l.purity_pct}%` : null],
    ["Chemistry", l.chemical_composition ? Object.entries(l.chemical_composition).map(([k, v]) => `${k.replace("_pct", "")} ${v}%`).join(", ") : null],
    ["Review", l.review_status],
  ];
  return (
    <dl className="grid grid-cols-[120px_1fr] gap-y-1 text-sm">
      {rows.map(([k, v]) => (
        <Fragment key={k}>
          <dt className="text-muted-foreground">{k}</dt>
          <dd>{v ?? <span className="italic text-muted-foreground">not declared</span>}</dd>
        </Fragment>
      ))}
    </dl>
  );
}

export const candidateLabel = (c: Candidate) =>
  isDisclosed(c.listing.seller) ? c.listing.seller.legal_entity_name : `${c.listing.seller.seller_alias} · ${c.listing.district}`;
