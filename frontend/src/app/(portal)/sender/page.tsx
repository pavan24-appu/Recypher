"use client";
import Link from "next/link";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { PageHeader } from "@/components/AppShell";
import { KpiCard } from "@/components/KpiCard";
import { EmptyState, ErrorState, LoadingCards, LoadingRows } from "@/components/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { api, ApiError } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { inr, num } from "@/lib/landedCost";
import type { Listing } from "@/lib/types";

type Kpis = { active_listings: number; total_active_tonnage: string; match_volume: number; incoming_connection_requests: number;
  recent_enquiries: { id: string; quantity_tonnes: string; status: string; created_at: string }[] };

export default function SenderDashboard() {
  const k = useApi<Kpis>("/api/kpis/sender");
  const l = useApi<Listing[]>("/api/listings/mine");

  async function remove(id: string) {
    if (!confirm("Delete this listing? Listings with quote requests can only be closed.")) return;
    try { await api(`/api/listings/${id}`, { method: "DELETE" }); l.reload(); k.reload(); }
    catch (e) { alert((e as ApiError).message); }
  }

  return (
    <>
      <PageHeader title="Sender dashboard" subtitle="Your by-product listings and buyer demand."
        actions={<Button asChild><Link href="/sender/listings/new"><Plus />New listing</Link></Button>} />
      {k.loading ? <LoadingCards n={5} /> : k.error ? <ErrorState error={k.error} onRetry={k.reload} /> : k.data && (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
          <KpiCard label="Active listings" value={k.data.active_listings} />
          <KpiCard label="Total active tonnage" value={`${num(k.data.total_active_tonnage)} t`} />
          <KpiCard label="Match volume" value={k.data.match_volume} hint="Active buyer requirements your listings satisfy" />
          <KpiCard label="Incoming connection requests" value={k.data.incoming_connection_requests} hint={<Link className="underline" href="/sender/quotes">Review</Link>} />
          <KpiCard label="Recent enquiries" value={k.data.recent_enquiries.length}
            hint={k.data.recent_enquiries[0] ? `Latest ${new Date(k.data.recent_enquiries[0].created_at).toLocaleDateString("en-IN")}` : "None yet"} />
        </div>
      )}
      <h2 className="mb-3 mt-10 text-lg font-semibold">Listings</h2>
      {l.loading ? <LoadingRows /> : l.error ? <ErrorState error={l.error} onRetry={l.reload} /> : !l.data?.length ? (
        <EmptyState title="No listings yet" body="Publish your first by-product. Buyers see the material, not your identity, until they engage."
          action={<Button asChild><Link href="/sender/listings/new">Create listing</Link></Button>} />
      ) : (
        <Table>
          <THead><TR><TH>Listing</TH><TH>Category</TH><TH className="text-right">Qty</TH><TH className="text-right">Price</TH><TH>Normalized</TH><TH>Review</TH><TH>Status</TH><TH /></TR></THead>
          <TBody>{l.data.map((x) => (
            <TR key={x.id}>
              <TD className="font-medium">{x.title} {x.is_sample && <Badge variant="sample">Sample</Badge>}</TD>
              <TD>{x.material_category}</TD>
              <TD className="text-right tabular-nums">{num(x.quantity_tonnes)} t</TD>
              <TD className="text-right tabular-nums">{x.unit_price_inr ? `${inr(x.unit_price_inr)}/t` : <span className="text-muted-foreground">—</span>}</TD>
              <TD className="text-xs">{x.normalized?.material ?? "—"} <Badge variant="outline">{x.normalization_method}</Badge></TD>
              <TD className="text-xs">{x.review_status}</TD>
              <TD><Badge variant={x.status === "active" ? "success" : "secondary"}>{x.status}</Badge></TD>
              <TD className="flex gap-1">
                <Button asChild size="icon" variant="ghost" aria-label="Edit"><Link href={`/sender/listings/${x.id}/edit`}><Pencil /></Link></Button>
                <Button size="icon" variant="ghost" aria-label="Delete" onClick={() => remove(x.id)}><Trash2 /></Button>
              </TD>
            </TR>
          ))}</TBody>
        </Table>
      )}
    </>
  );
}
