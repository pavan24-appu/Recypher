"use client";
import { use, useMemo, useState } from "react";
import { Heart, RotateCw, ShieldAlert, Trophy, WifiOff } from "lucide-react";
import { PageHeader } from "@/components/AppShell";
import { CostComparison } from "@/components/deals/CostComparison";
import { DealDrawer } from "@/components/deals/DealDrawer";
import { candidateLabel, FreightRateControl, TierBadge } from "@/components/deals/bits";
import { RecypherMap, type MapMarker } from "@/components/map/RecypherMap";
import { EmptyState, ErrorState, LoadingCards, LoadingRows } from "@/components/states";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useApi } from "@/lib/hooks";
import { inr, landedCost, num } from "@/lib/landedCost";
import type { Candidate, MatchResponse } from "@/lib/types";

export default function RequirementMatches({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const [rate, setRate] = useState(3.5);
  const { data, error, loading, reload } = useApi<MatchResponse>(`/api/requirements/${id}/matches`);
  const [selected, setSelected] = useState<string | null>(null);

  const byId = useMemo(() => new Map((data?.candidates ?? []).map((c) => [c.listing.id, c])), [data]);
  const ranked = (data?.recommended_feasible_deals ?? []).map((r) => ({ r, c: byId.get(r.listing_id)! })).filter((x) => x.c);
  const markers: MapMarker[] = useMemo(() => !data ? [] : [
    { id: "origin", lat: data.requirement.latitude, lon: data.requirement.longitude, kind: "origin", label: data.requirement.origin_label },
    ...data.candidates.map((c) => ({ id: c.listing.id, lat: c.listing.location.lat, lon: c.listing.location.lon,
      kind: (c.listing.disclosure === "sealed" ? "supplier-sealed" : "supplier") as MapMarker["kind"], label: candidateLabel(c) })),
  ], [data]);

  if (loading && !data) return <><LoadingCards n={3} className="h-20" /><div className="mt-6"><LoadingRows n={6} /></div></>;
  if (error) return <ErrorState error={error} onRetry={reload} />;
  if (!data) return null;
  const req = data.requirement;

  return (
    <>
      <PageHeader title={req.title}
        subtitle={`${num(req.quantity_tonnes)} t ${req.material_category} · max ₹${num(req.max_price_inr)}/t · ${req.origin_label} · ${num(req.radius_km)} km radius${req.end_use ? ` · ${req.end_use}` : ""}`}
        actions={<Button variant="outline" onClick={reload} disabled={loading}><RotateCw className={loading ? "animate-spin" : ""} />Re-run matching</Button>} />

      <Alert variant="info" className="mb-4"><ShieldAlert className="h-4 w-4" /><AlertDescription>{data.disclaimer}</AlertDescription></Alert>
      {data.routing.status !== "ok" && (
        <Alert variant="warning" className="mb-4" data-testid="routing-unavailable">
          <WifiOff className="h-4 w-4" />
          <AlertTitle>{data.routing.status === "unavailable" ? "Routing service unavailable" : "Some routes unavailable"}</AlertTitle>
          <AlertDescription>{data.routing.status === "unavailable"
            ? "Road distances, driving times and landed costs can't be computed right now. Candidates are still listed using hard constraints, but no deals are ranked and no route metrics are estimated."
            : data.routing.message}</AlertDescription>
        </Alert>
      )}

      <div className="mb-6 grid gap-4 lg:grid-cols-[2fr_1fr]">
        <FreightRateControl value={rate} onChange={setRate} />
        <Card><CardContent className="grid grid-cols-3 gap-2 p-4 text-center text-sm">
          <div><p className="text-2xl font-semibold">{data.candidates.length}</p><p className="text-xs text-muted-foreground">candidates</p></div>
          <div><p className="text-2xl font-semibold">{ranked.length}</p><p className="text-xs text-muted-foreground">feasible deals</p></div>
          <div><p className="text-2xl font-semibold">{data.excluded_by_hard_constraints.count}</p><p className="text-xs text-muted-foreground">excluded by constraints</p></div>
        </CardContent></Card>
      </div>

      {!data.candidates.length ? (
        <EmptyState title="No suppliers meet the hard constraints" body="Try a larger radius, a higher price ceiling, or a smaller minimum lot." />
      ) : (
        <Tabs defaultValue="ranked">
          <TabsList>
            <TabsTrigger value="ranked">Recommended feasible deals</TabsTrigger>
            <TabsTrigger value="compare">Cost comparison</TabsTrigger>
            <TabsTrigger value="map">Map</TabsTrigger>
            <TabsTrigger value="all">All candidates ({data.candidates.length})</TabsTrigger>
          </TabsList>

          <TabsContent value="ranked" className="space-y-3">
            {!ranked.length && <EmptyState title="No deals can be ranked yet"
              body={data.routing.status === "unavailable" ? "Ranking needs real road distances. Retry when routing is back." : "Candidates lack a price, route or enough information. See All candidates."} />}
            {ranked.map(({ r, c }) => <DealRow key={c.listing.id} c={c} rank={r.rank} score={r.feasibility_rank_score} rate={rate} qty={req.quantity_tonnes} onOpen={() => setSelected(c.listing.id)} />)}
            {data.not_ranked.length > 0 && ranked.length > 0 && (
              <p className="text-xs text-muted-foreground">{data.not_ranked.length} candidate(s) not ranked: {Array.from(new Set(data.not_ranked.map((n) => n.reason))).join(" · ")}</p>
            )}
          </TabsContent>

          <TabsContent value="compare"><CostComparison candidates={data.candidates} rate={rate} quantity={req.quantity_tonnes} onSelect={setSelected} /></TabsContent>

          <TabsContent value="map">
            <RecypherMap center={{ lat: req.latitude, lon: req.longitude }} radiusKm={Number(req.radius_km)} markers={markers}
              selectedId={selected} onSelect={setSelected} />
          </TabsContent>

          <TabsContent value="all" className="space-y-3">
            {data.candidates.map((c) => <DealRow key={c.listing.id} c={c} rate={rate} qty={req.quantity_tonnes} onOpen={() => setSelected(c.listing.id)} />)}
          </TabsContent>
        </Tabs>
      )}

      <DealDrawer open={!!selected} onOpenChange={(o) => !o && setSelected(null)} candidate={selected ? byId.get(selected) ?? null : null}
        requirement={req} rate={rate} onChanged={reload} />
    </>
  );
}

function DealRow({ c, rank, score, rate, qty, onOpen }: { c: Candidate; rank?: number; score?: number; rate: number; qty: string; onOpen: () => void }) {
  const lc = c.route && c.listing.unit_price_inr ? landedCost(c.route.distance_km, rate, c.listing.unit_price_inr, qty) : null;
  return (
    <Card className="cursor-pointer transition-shadow hover:shadow-md" onClick={onOpen} data-testid="deal-row">
      <CardContent className="grid items-center gap-4 p-4 md:grid-cols-[auto_2fr_1fr_1fr_1fr_auto]">
        <div className="flex h-9 w-9 items-center justify-center rounded-full bg-secondary text-sm font-semibold">{rank ?? "–"}</div>
        <div>
          <p className="font-medium">{candidateLabel(c)} {c.listing.is_sample && <Badge variant="sample">Sample</Badge>}</p>
          <p className="text-xs text-muted-foreground">{c.listing.material_category} · {num(c.listing.quantity_tonnes)} t · {c.listing.unit_price_inr ? `₹${num(c.listing.unit_price_inr)}/t` : "price not declared"}</p>
          <div className="mt-1 flex flex-wrap gap-1"><TierBadge tier={c.match.tier} />
            {c.engagement.disclosed ? <Badge variant="success"><Heart className="h-3 w-3" />Disclosed</Badge> : <Badge variant="outline">Sealed</Badge>}
            {c.engagement.quote_status && <Badge variant="secondary">Quote: {c.engagement.quote_status}</Badge>}</div>
        </div>
        <div className="text-sm"><p className="text-xs text-muted-foreground">Road</p>
          {c.route ? <p className="tabular-nums">{num(c.route.distance_km, 1)} km · {Math.round(c.route.duration_min)} min</p> : <p className="text-muted-foreground">Routing unavailable</p>}</div>
        <div className="text-sm"><p className="text-xs text-muted-foreground">Transport</p><p className="text-xs">{c.transport.mode_label}</p></div>
        <div className="text-sm"><p className="text-xs text-muted-foreground">Est. delivered</p>
          {lc ? <p className="font-semibold tabular-nums">{inr(lc.deliveredPerT, 0)}/t</p> : <p className="text-xs text-muted-foreground">{c.landed_cost_unavailable_reason}</p>}</div>
        <div className="text-right text-xs text-muted-foreground">
          {c.is_lowest_delivered && <Badge variant="success" className="mb-1"><Trophy className="h-3 w-3" />Lowest</Badge>}
          <p>match {(c.match.composite_score * 100).toFixed(0)}</p>{score !== undefined && <p>rank score {(score * 100).toFixed(0)}</p>}
        </div>
      </CardContent>
    </Card>
  );
}
