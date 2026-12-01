"use client";
import { PageHeader } from "@/components/AppShell";
import { SellerPanel } from "@/components/deals/bits";
import { EmptyState, ErrorState, LoadingRows } from "@/components/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { api } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { inr, num } from "@/lib/landedCost";
import type { Listing, Quote } from "@/lib/types";

type Saved = { listing: Listing; liked: boolean; shortlisted: boolean; note: string | null };
const STATUS_VARIANT = { Pending: "warning", Accepted: "success", Rejected: "destructive", Completed: "secondary" } as const;

export default function ReceiverQuotes() {
  const q = useApi<Quote[]>("/api/quotes");
  const s = useApi<Saved[]>("/api/deals/saved");

  async function complete(id: string) {
    await api(`/api/quotes/${id}/status`, { method: "PATCH", body: { status: "Completed" } });
    q.reload();
  }

  return (
    <>
      <PageHeader title="Saved deals & quote requests" subtitle="Requests persist across sessions; suppliers respond from their portal." />
      <h2 className="mb-3 text-lg font-semibold">Quote / connection requests</h2>
      {q.loading ? <LoadingRows /> : q.error ? <ErrorState error={q.error} onRetry={q.reload} /> : !q.data?.length ? (
        <EmptyState title="No quote requests yet" body="Open a deal from a requirement's matches and send a request." />
      ) : (
        <div className="space-y-3" data-testid="quote-list">
          {q.data.map((x) => (
            <Card key={x.id}><CardContent className="grid gap-4 p-4 md:grid-cols-[2fr_1fr_auto]">
              <div>
                <div className="flex items-center gap-2"><Badge variant={STATUS_VARIANT[x.status]}>{x.status}</Badge>
                  <span className="font-medium">{x.listing?.material_category} · {num(x.quantity_tonnes)} t</span></div>
                {x.listing && <div className="mt-3"><SellerPanel listing={x.listing} /></div>}
                {x.sender_response && <p className="mt-2 rounded-md bg-muted/60 p-2 text-sm"><span className="font-medium">Supplier: </span>{x.sender_response}</p>}
              </div>
              <div className="text-sm">
                <p className="text-xs text-muted-foreground">Snapshot at submission</p>
                {x.cost_snapshot?.route ? <p>{num(x.cost_snapshot.route.distance_km, 1)} km road</p> : <p className="text-muted-foreground">{x.cost_snapshot?.routing_status?.message ?? "No route"}</p>}
                {x.cost_snapshot?.landed_cost && <p className="font-semibold">{inr(x.cost_snapshot.landed_cost.delivered_cost_inr_per_t, 0)}/t delivered</p>}
                <p className="text-xs text-muted-foreground">at ₹{x.cost_snapshot?.freight_rate_inr_per_tkm}/t-km (demonstration assumption)</p>
                <p className="mt-1 text-xs text-muted-foreground">Sent {new Date(x.created_at).toLocaleString("en-IN")}</p>
              </div>
              <div>{x.status === "Accepted" && <Button size="sm" variant="outline" onClick={() => complete(x.id)}>Mark completed</Button>}</div>
            </CardContent></Card>
          ))}
        </div>
      )}
      <h2 className="mb-3 mt-10 text-lg font-semibold">Liked & shortlisted</h2>
      {s.loading ? <LoadingRows n={2} /> : s.error ? <ErrorState error={s.error} onRetry={s.reload} /> : !s.data?.length ? (
        <EmptyState title="Nothing saved yet" body="Liking or shortlisting a deal reveals the supplier's identity to you." />
      ) : (
        <div className="grid gap-3 md:grid-cols-2">{s.data.map((x) => (
          <Card key={x.listing.id}><CardContent className="space-y-2 p-4">
            <div className="flex gap-2">{x.liked && <Badge variant="success">Liked</Badge>}{x.shortlisted && <Badge variant="secondary">Shortlisted</Badge>}
              <span className="text-sm">{x.listing.material_category} · {num(x.listing.quantity_tonnes)} t</span></div>
            <SellerPanel listing={x.listing} />
          </CardContent></Card>
        ))}</div>
      )}
    </>
  );
}
