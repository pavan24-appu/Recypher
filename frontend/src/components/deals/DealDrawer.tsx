"use client";
import { useEffect, useState } from "react";
import { Bookmark, Heart, Loader2, Send, WifiOff } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import type { Candidate, LandedCost, Listing, Requirement } from "@/lib/types";
import { inr, landedCost, num } from "@/lib/landedCost";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Label, Textarea } from "@/components/ui/input";
import { Sheet } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { RecypherMap } from "@/components/map/RecypherMap";
import { candidateLabel, MatchRationale, SellerPanel, SpecList, TransportCard } from "./bits";

type RouteResp = {
  route: { distance_km: number; duration_min: number; geometry: GeoJSON.LineString | null; precision: string; geometry_truncated_km?: number };
  origin: { lat: number; lon: number; label: string }; landed_cost: LandedCost | null; disclosed: boolean;
};

export function DealDrawer({ candidate, requirement, rate, open, onOpenChange, onChanged }: {
  candidate: Candidate | null; requirement: Requirement; rate: number; open: boolean;
  onOpenChange: (o: boolean) => void; onChanged: () => void;
}) {
  const [route, setRoute] = useState<RouteResp | null>(null);
  const [routeErr, setRouteErr] = useState<ApiError | null>(null);
  const [routeLoading, setRouteLoading] = useState(false);
  const [listing, setListing] = useState<Listing | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [quote, setQuote] = useState({ quantity: "", price: "", window: "", message: "" });

  const id = candidate?.listing.id;
  useEffect(() => {
    if (!candidate || !open) return;
    setListing(candidate.listing);
    setMsg(null);
    setQuote({ quantity: String(Math.min(Number(candidate.listing.quantity_tonnes), Number(requirement.quantity_tonnes))), price: "", window: "", message: "" });
    void loadRoute();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id, open]);

  async function loadRoute() {
    if (!candidate) return;
    setRouteLoading(true); setRouteErr(null); setRoute(null);
    try {
      setRoute(await api<RouteResp>(`/api/requirements/${requirement.id}/deals/${candidate.listing.id}/route`, { query: { freight_rate: rate } }));
    } catch (e) { setRouteErr(e as ApiError); } finally { setRouteLoading(false); }
  }

  async function engage(kind: "like" | "shortlist") {
    if (!candidate) return;
    setBusy(kind);
    try {
      const r = await api<{ listing: Listing; unsealed_now: boolean }>(`/api/deals/${candidate.listing.id}/${kind}`, { body: { requirement_id: requirement.id } });
      setListing(r.listing);
      setMsg(r.unsealed_now ? "Seller details unsealed. This disclosure is recorded in the audit trail." : `Deal ${kind === "like" ? "liked" : "shortlisted"}.`);
      await loadRoute();     // exact route now available
      onChanged();
    } catch (e) { setMsg((e as ApiError).message); } finally { setBusy(null); }
  }

  async function submitQuote(e: React.FormEvent) {
    e.preventDefault();
    if (!candidate) return;
    setBusy("quote");
    try {
      const r = await api<{ listing: Listing; status: string }>("/api/quotes", { body: {
        requirement_id: requirement.id, listing_id: candidate.listing.id, quantity_tonnes: quote.quantity,
        proposed_price_inr: quote.price || null, delivery_window: quote.window || null, message: quote.message || null,
        freight_rate_inr_per_tkm: rate.toFixed(3),
      } });
      setListing(r.listing);
      setMsg(`Quote request submitted (${r.status}). You can track it under “Saved & quotes”.`);
      onChanged();
    } catch (e) { setMsg((e as ApiError).message); } finally { setBusy(null); }
  }

  if (!candidate || !listing) return null;
  const c = candidate;
  const live = route && listing.unit_price_inr ? landedCost(route.route.distance_km, rate, listing.unit_price_inr, requirement.quantity_tonnes) : null;
  const sealed = listing.disclosure === "sealed";

  return (
    <Sheet open={open} onOpenChange={onOpenChange} title={candidateLabel({ ...c, listing })}
      description={<>{listing.material_category} · {num(listing.quantity_tonnes)} t · {listing.district}{listing.is_sample && <Badge variant="sample" className="ml-2">Sample</Badge>}</>}>
      <div className="space-y-6">
        <SellerPanel listing={listing} />

        <section>
          <h4 className="mb-2 text-sm font-semibold">Road route (OSRM)</h4>
          {routeLoading && <Skeleton className="h-64" />}
          {routeErr && (
            <Alert variant="warning">
              <WifiOff className="h-4 w-4" />
              <AlertTitle>{routeErr.code === "routing_unavailable" ? "Routing service unavailable" : routeErr.message}</AlertTitle>
              <AlertDescription className="flex items-center gap-3">
                No road distance, duration or freight estimate is shown — we don&apos;t substitute straight-line distance.
                <Button size="sm" variant="outline" onClick={loadRoute}>Retry</Button>
              </AlertDescription>
            </Alert>
          )}
          {route && (
            <>
              <RecypherMap className="h-64" center={route.origin}
                markers={[{ id: "o", lat: route.origin.lat, lon: route.origin.lon, kind: "origin", label: route.origin.label },
                          { id: listing.id, lat: listing.location.lat, lon: listing.location.lon, kind: sealed ? "supplier-sealed" : "supplier", label: candidateLabel({ ...c, listing }) }]}
                route={route.route.geometry} />
              <div className="mt-3 grid grid-cols-3 gap-3 text-sm">
                <div><p className="text-xs text-muted-foreground">Road distance</p><p className="font-semibold tabular-nums">{num(route.route.distance_km, 1)} km</p></div>
                <div><p className="text-xs text-muted-foreground">Driving time</p><p className="font-semibold tabular-nums">{Math.floor(route.route.duration_min / 60)} h {Math.round(route.route.duration_min % 60)} min</p></div>
                <div><p className="text-xs text-muted-foreground">Precision</p><p className="text-xs">{route.route.precision === "exact" ? "Exact" : "Rounded to 5 km; last ~6 km of route hidden until disclosure"}</p></div>
              </div>
            </>
          )}
        </section>

        {live && (
          <section className="rounded-lg border p-4">
            <h4 className="text-sm font-semibold">Estimated landed cost <Badge variant="warning" className="ml-1">₹{rate.toFixed(2)}/t-km demonstration assumption</Badge></h4>
            <dl className="mt-3 grid grid-cols-2 gap-y-1 text-sm">
              <dt className="text-muted-foreground">Material price</dt><dd className="text-right tabular-nums">{inr(listing.unit_price_inr, 2)}/t</dd>
              <dt className="text-muted-foreground">Freight ({num(route!.route.distance_km, 1)} km × ₹{rate.toFixed(2)})</dt><dd className="text-right tabular-nums">{inr(live.freightPerT, 2)}/t</dd>
              <dt className="font-medium">Delivered cost</dt><dd className="text-right font-semibold tabular-nums">{inr(live.deliveredPerT, 2)}/t</dd>
              <dt className="text-muted-foreground">Total for {num(requirement.quantity_tonnes)} t</dt><dd className="text-right tabular-nums">{inr(live.total)}</dd>
            </dl>
          </section>
        )}
        {route && !listing.unit_price_inr && <p className="text-sm text-muted-foreground">Price not declared by the supplier — landed cost can&apos;t be estimated.</p>}

        <section className="grid gap-6 md:grid-cols-2">
          <div><h4 className="mb-2 text-sm font-semibold">Why this match</h4><MatchRationale match={c.match} /></div>
          <div className="space-y-6">
            <div><h4 className="mb-2 text-sm font-semibold">Predicted transport mode</h4><TransportCard t={c.transport} /></div>
            <div><h4 className="mb-2 text-sm font-semibold">Declared specification</h4><SpecList l={listing} /></div>
          </div>
        </section>

        {listing.raw_description && (
          <section><h4 className="mb-1 text-sm font-semibold">Supplier description</h4>
            <p className="whitespace-pre-wrap rounded-md bg-muted/50 p-3 text-sm">{listing.raw_description}</p></section>
        )}

        {msg && <Alert variant="info"><AlertDescription>{msg}</AlertDescription></Alert>}

        <div className="flex flex-wrap gap-2">
          <Button variant="outline" onClick={() => engage("like")} disabled={!!busy} data-testid="like-deal">
            {busy === "like" ? <Loader2 className="animate-spin" /> : <Heart />} Like {sealed && "& unseal seller"}
          </Button>
          <Button variant="outline" onClick={() => engage("shortlist")} disabled={!!busy}>
            {busy === "shortlist" ? <Loader2 className="animate-spin" /> : <Bookmark />} Shortlist
          </Button>
        </div>

        <form onSubmit={submitQuote} className="space-y-3 rounded-lg border p-4">
          <h4 className="text-sm font-semibold">Request a quote / connection</h4>
          {c.engagement.quote_status && <Badge variant="secondary">Existing request: {c.engagement.quote_status}</Badge>}
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1"><Label htmlFor="q-qty">Quantity (t)</Label>
              <Input id="q-qty" type="number" min={1} max={Number(listing.quantity_tonnes)} required value={quote.quantity} onChange={(e) => setQuote({ ...quote, quantity: e.target.value })} /></div>
            <div className="space-y-1"><Label htmlFor="q-price">Proposed price ₹/t (optional)</Label>
              <Input id="q-price" type="number" min={0} value={quote.price} onChange={(e) => setQuote({ ...quote, price: e.target.value })} /></div>
          </div>
          <div className="space-y-1"><Label htmlFor="q-win">Delivery window (optional)</Label>
            <Input id="q-win" maxLength={120} placeholder="e.g. Jan–Mar 2027, 125 t/month" value={quote.window} onChange={(e) => setQuote({ ...quote, window: e.target.value })} /></div>
          <div className="space-y-1"><Label htmlFor="q-msg">Message (optional)</Label>
            <Textarea id="q-msg" maxLength={2000} value={quote.message} onChange={(e) => setQuote({ ...quote, message: e.target.value })} /></div>
          <p className="text-xs text-muted-foreground">Sending a request shares your requirement with this supplier and unseals their identity to you. The current freight-rate assumption and route are snapshotted with the request.</p>
          <Button type="submit" disabled={!!busy} data-testid="submit-quote">{busy === "quote" ? <Loader2 className="animate-spin" /> : <Send />} Send quote request</Button>
        </form>
      </div>
    </Sheet>
  );
}
