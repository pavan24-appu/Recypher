"use client";
import Link from "next/link";
import { Plus } from "lucide-react";
import { PageHeader } from "@/components/AppShell";
import { KpiCard } from "@/components/KpiCard";
import { EmptyState, ErrorState, LoadingCards, LoadingRows } from "@/components/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { useApi } from "@/lib/hooks";
import { inr, num } from "@/lib/landedCost";
import type { Requirement } from "@/lib/types";

type Kpis = {
  active_requirements: number; candidate_matches: number; liked_deals: number; saved_deals: number; pending_quote_requests: number;
  lowest_estimated_landed_cost: { delivered_inr_per_t: string; freight_rate_inr_per_tkm: string; as_of: string } | null;
};

export default function ReceiverDashboard() {
  const k = useApi<Kpis>("/api/kpis/receiver");
  const r = useApi<Requirement[]>("/api/requirements");
  return (
    <>
      <PageHeader title="Receiver dashboard" subtitle="Your sourcing requirements and candidate supply."
        actions={<Button asChild><Link href="/receiver/requirements/new"><Plus />New requirement</Link></Button>} />
      {k.loading ? <LoadingCards n={5} /> : k.error ? <ErrorState error={k.error} onRetry={k.reload} /> : k.data && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
          <KpiCard label="Active requirements" value={k.data.active_requirements} />
          <KpiCard label="Candidate matches" value={k.data.candidate_matches} hint="From your latest match runs" />
          <KpiCard label="Liked / saved deals" value={`${k.data.liked_deals} / ${k.data.saved_deals}`} />
          <KpiCard label="Lowest est. landed cost" value={k.data.lowest_estimated_landed_cost ? `${inr(k.data.lowest_estimated_landed_cost.delivered_inr_per_t)}/t` : "—"}
            hint={k.data.lowest_estimated_landed_cost ? `At ₹${k.data.lowest_estimated_landed_cost.freight_rate_inr_per_tkm}/t-km (demonstration assumption)` : "Run matching to estimate"} />
          <KpiCard label="Pending quote requests" value={k.data.pending_quote_requests} />
        </div>
      )}
      <h2 className="mb-3 mt-10 text-lg font-semibold">Requirements</h2>
      {r.loading ? <LoadingRows /> : r.error ? <ErrorState error={r.error} onRetry={r.reload} /> : !r.data?.length ? (
        <EmptyState title="No requirements yet" body="Describe what you need and where; we'll find nearby supply and compare delivered cost."
          action={<Button asChild><Link href="/receiver/requirements/new">Create a requirement</Link></Button>} />
      ) : (
        <Table>
          <THead><TR><TH>Requirement</TH><TH>Material</TH><TH className="text-right">Quantity</TH><TH className="text-right">Max price</TH><TH>Origin</TH><TH>Status</TH><TH /></TR></THead>
          <TBody>{r.data.map((q) => (
            <TR key={q.id}>
              <TD className="font-medium">{q.title}</TD><TD>{q.material_category}</TD>
              <TD className="text-right tabular-nums">{num(q.quantity_tonnes)} t</TD><TD className="text-right tabular-nums">{inr(q.max_price_inr)}/t</TD>
              <TD>{q.origin_label} · {num(q.radius_km)} km</TD><TD><Badge variant="secondary">{q.status}</Badge></TD>
              <TD><Button asChild size="sm" variant="outline"><Link href={`/receiver/requirements/${q.id}`}>View matches</Link></Button></TD>
            </TR>
          ))}</TBody>
        </Table>
      )}
    </>
  );
}
