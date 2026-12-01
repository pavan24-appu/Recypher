"use client";
import { useState } from "react";
import { PageHeader } from "@/components/AppShell";
import { EmptyState, ErrorState, LoadingRows } from "@/components/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Textarea } from "@/components/ui/input";
import { api, ApiError } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { inr, num } from "@/lib/landedCost";
import type { Quote } from "@/lib/types";

export default function SenderQuotes() {
  const q = useApi<Quote[]>("/api/quotes");
  const [resp, setResp] = useState<Record<string, string>>({});
  const [err, setErr] = useState<string | null>(null);

  async function setStatus(id: string, status: Quote["status"]) {
    setErr(null);
    try { await api(`/api/quotes/${id}/status`, { method: "PATCH", body: { status, response: resp[id] || null } }); q.reload(); }
    catch (e) { setErr((e as ApiError).message); }
  }

  return (
    <>
      <PageHeader title="Connection requests" subtitle="Buyers who requested a quote. The buyer can now see your facility details." />
      {err && <p className="mb-3 text-sm text-destructive">{err}</p>}
      {q.loading ? <LoadingRows /> : q.error ? <ErrorState error={q.error} onRetry={q.reload} /> : !q.data?.length ? (
        <EmptyState title="No requests yet" body="When a buyer requests a quote on one of your listings it appears here." />
      ) : (
        <div className="space-y-3">{q.data.map((x) => (
          <Card key={x.id}><CardContent className="grid gap-4 p-4 md:grid-cols-[2fr_1fr]">
            <div className="space-y-1 text-sm">
              <div className="flex items-center gap-2"><Badge variant={x.status === "Pending" ? "warning" : x.status === "Accepted" ? "success" : "secondary"}>{x.status}</Badge>
                <span className="font-medium">{x.requirement?.title}</span></div>
              <p>{num(x.quantity_tonnes)} t of “{x.listing?.title}” · delivery to {x.requirement?.origin_label}{x.requirement?.end_use ? ` · ${x.requirement.end_use}` : ""}</p>
              {x.proposed_price_inr && <p>Proposed price: {inr(x.proposed_price_inr)}/t</p>}
              {x.delivery_window && <p>Window: {x.delivery_window}</p>}
              {x.message && <p className="rounded-md bg-muted/60 p-2">{x.message}</p>}
              {x.cost_snapshot?.route && <p className="text-xs text-muted-foreground">Road distance {num(x.cost_snapshot.route.distance_km, 1)} km (OSRM)</p>}
            </div>
            <div className="space-y-2">
              {x.status === "Pending" && <>
                <Textarea placeholder="Optional response to the buyer" maxLength={2000} value={resp[x.id] ?? ""} onChange={(e) => setResp({ ...resp, [x.id]: e.target.value })} />
                <div className="flex gap-2"><Button size="sm" onClick={() => setStatus(x.id, "Accepted")}>Accept</Button>
                  <Button size="sm" variant="outline" onClick={() => setStatus(x.id, "Rejected")}>Reject</Button></div></>}
              {x.status === "Accepted" && <Button size="sm" variant="outline" onClick={() => setStatus(x.id, "Completed")}>Mark completed</Button>}
              {x.sender_response && <p className="text-xs text-muted-foreground">Your response: {x.sender_response}</p>}
            </div>
          </CardContent></Card>
        ))}</div>
      )}
    </>
  );
}
