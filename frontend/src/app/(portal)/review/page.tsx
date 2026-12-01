"use client";
import Link from "next/link";
import { useState } from "react";
import { PageHeader } from "@/components/AppShell";
import { EmptyState, ErrorState, LoadingRows } from "@/components/states";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { NativeSelect } from "@/components/ui/input";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { useApi } from "@/lib/hooks";
import { REVIEW_STATUSES } from "@/lib/types";

type Q = { items: { id: string; material_category: string; review_status: string; missing_count: number;
  normalization_method: string | null; updated_at: string; is_sample: boolean }[]; disclaimer: string };

export default function ReviewQueue() {
  const [status, setStatus] = useState("");
  const q = useApi<Q>("/api/review/queue", { status: status || undefined });
  return (
    <>
      <PageHeader title="Technical material review" subtitle="Assess completeness of submitted information. Seller identities are sealed for reviewers."
        actions={<NativeSelect aria-label="Filter by status" value={status} onChange={(e) => setStatus(e.target.value)} className="w-72">
          <option value="">All statuses</option>{REVIEW_STATUSES.map((s) => <option key={s}>{s}</option>)}</NativeSelect>} />
      {q.data && <Alert variant="warning" className="mb-4"><AlertDescription>{q.data.disclaimer}</AlertDescription></Alert>}
      {q.loading ? <LoadingRows /> : q.error ? <ErrorState error={q.error} onRetry={q.reload} /> : !q.data?.items.length ? (
        <EmptyState title="Queue is empty" />
      ) : (
        <Table>
          <THead><TR><TH>Listing</TH><TH>Category</TH><TH>Missing fields</TH><TH>Normalization</TH><TH>Status</TH><TH>Updated</TH><TH /></TR></THead>
          <TBody>{q.data.items.map((x) => (
            <TR key={x.id}>
              <TD className="font-mono text-xs">{x.id.slice(0, 8)} {x.is_sample && <Badge variant="sample">Sample</Badge>}</TD>
              <TD>{x.material_category}</TD>
              <TD><Badge variant={x.missing_count ? "warning" : "success"}>{x.missing_count}</Badge></TD>
              <TD><Badge variant="outline">{x.normalization_method ?? "—"}</Badge></TD>
              <TD className="text-xs">{x.review_status}</TD>
              <TD className="text-xs">{new Date(x.updated_at).toLocaleString("en-IN")}</TD>
              <TD><Button asChild size="sm" variant="outline"><Link href={`/review/${x.id}`}>Open workbench</Link></Button></TD>
            </TR>
          ))}</TBody>
        </Table>
      )}
    </>
  );
}
