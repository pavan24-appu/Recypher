"use client";
import { use, useState } from "react";
import { FileText, Lock } from "lucide-react";
import { PageHeader } from "@/components/AppShell";
import { ErrorState, LoadingRows } from "@/components/states";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label, NativeSelect, Textarea } from "@/components/ui/input";
import { api, ApiError } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import type { Listing } from "@/lib/types";

type WB = {
  listing: Listing & { documents: { id: string; filename: string; content_type: string; size_bytes: number; sha256: string }[] };
  raw_description: string;
  normalized: { attributes: { material: string | null; category: string; source: string | null; physical_form: string | null;
    evidence?: Record<string, string | null> } | null; method: string | null; model: string | null; note: string | null };
  declared_specs: Record<string, unknown>; missing_fields: string[];
  annotations: { id: string; field: string | null; note: string; reviewer: string; created_at: string }[];
  status_history: { from: string; to: string; note: string | null; changed_at: string }[];
  allowed_statuses: string[]; disclaimer: string;
};

export default function Workbench({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const wb = useApi<WB>(`/api/review/listings/${id}`);
  const [note, setNote] = useState({ field: "", note: "" });
  const [status, setStatus] = useState({ status: "", note: "" });
  const [err, setErr] = useState<string | null>(null);

  async function annotate(e: React.FormEvent) {
    e.preventDefault(); setErr(null);
    try { await api(`/api/review/listings/${id}/annotations`, { body: { field: note.field || null, note: note.note } }); setNote({ field: "", note: "" }); wb.reload(); }
    catch (e2) { setErr((e2 as ApiError).message); }
  }
  async function changeStatus(e: React.FormEvent) {
    e.preventDefault(); setErr(null);
    try { await api(`/api/review/listings/${id}/status`, { body: { status: status.status, note: status.note || null } }); wb.reload(); }
    catch (e2) { setErr((e2 as ApiError).message); }
  }

  if (wb.loading) return <LoadingRows n={8} />;
  if (wb.error) return <ErrorState error={wb.error} onRetry={wb.reload} />;
  const d = wb.data!;
  const n = d.normalized.attributes;

  return (
    <>
      <PageHeader title={`${d.listing.material_category} · ${d.listing.quantity_tonnes} t`}
        subtitle={<><Lock className="mr-1 inline h-3 w-3" />Seller {"seller_alias" in d.listing.seller ? d.listing.seller.seller_alias : ""} · {d.listing.district} — current status: <b>{d.listing.review_status}</b></>} />
      <Alert variant="warning" className="mb-6"><AlertTitle>No certification</AlertTitle><AlertDescription>{d.disclaimer}</AlertDescription></Alert>

      <div className="grid gap-4 lg:grid-cols-3">
        <Card><CardHeader><CardTitle className="text-base">Raw supplier description</CardTitle></CardHeader>
          <CardContent><p className="whitespace-pre-wrap rounded-md bg-muted/50 p-3 text-sm" data-testid="raw-description">{d.raw_description}</p>
            <p className="mt-2 text-xs text-muted-foreground">Verbatim text; direct identifiers are redacted for reviewers.</p></CardContent></Card>

        <Card><CardHeader><CardTitle className="flex items-center gap-2 text-base">Normalized attributes <Badge variant="outline">{d.normalized.method ?? "none"}</Badge></CardTitle></CardHeader>
          <CardContent className="space-y-2 text-sm">
            {n ? (["material", "category", "source", "physical_form"] as const).map((k) => (
              <div key={k} className="grid grid-cols-[100px_1fr] gap-2">
                <span className="text-muted-foreground">{k}</span>
                <span>{n[k] ?? <i className="text-muted-foreground">null</i>}
                  {n.evidence?.[k] && <span className="block text-xs text-muted-foreground">evidence: “{n.evidence[k]}”</span>}</span>
              </div>)) : <p className="text-muted-foreground">Not normalized.</p>}
            {d.normalized.model && <p className="text-xs text-muted-foreground">Model: {d.normalized.model}</p>}
            {d.normalized.note && <p className="text-xs text-muted-foreground">Note: {d.normalized.note}</p>}
          </CardContent></Card>

        <Card><CardHeader><CardTitle className="text-base">Declared specifications</CardTitle></CardHeader>
          <CardContent className="space-y-2 text-sm">
            {Object.entries(d.declared_specs).map(([k, v]) => (
              <div key={k} className="grid grid-cols-[140px_1fr] gap-2">
                <span className="text-muted-foreground">{k}</span>
                <span className={v === null ? "text-warning-foreground" : ""}>{v === null ? "missing" : typeof v === "object" ? JSON.stringify(v) : String(v)}</span>
              </div>))}
            <div className="pt-2"><p className="text-xs font-medium">Missing fields ({d.missing_fields.length})</p>
              <div className="mt-1 flex flex-wrap gap-1">{d.missing_fields.map((m) => <Badge key={m} variant="warning">{m}</Badge>)}</div></div>
          </CardContent></Card>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <Card><CardHeader><CardTitle className="text-base">Uploaded files</CardTitle></CardHeader>
          <CardContent className="space-y-2 text-sm">
            {d.listing.documents.length ? d.listing.documents.map((f) => (
              <a key={f.id} className="flex items-center gap-2 text-primary underline" href={`/api/listings/${d.listing.id}/documents/${f.id}`}>
                <FileText className="h-4 w-4" />{f.filename} <span className="text-xs text-muted-foreground">({Math.round(f.size_bytes / 1024)} KB · sha256 {f.sha256.slice(0, 10)}…)</span></a>
            )) : <p className="text-muted-foreground">No files uploaded.</p>}
            <p className="text-xs text-muted-foreground">Downloads are recorded in the audit trail.</p>
          </CardContent></Card>

        <Card><CardHeader><CardTitle className="text-base">Reviewer annotations</CardTitle></CardHeader>
          <CardContent className="space-y-3 text-sm">
            {d.annotations.map((a) => (<div key={a.id} className="rounded-md border p-2"><p className="text-xs text-muted-foreground">{a.reviewer} · {a.field ?? "general"} · {new Date(a.created_at).toLocaleString("en-IN")}</p><p>{a.note}</p></div>))}
            <form onSubmit={annotate} className="space-y-2">
              <Input aria-label="Field" placeholder="Field (optional, e.g. moisture_pct)" value={note.field} onChange={(e) => setNote({ ...note, field: e.target.value })} />
              <Textarea aria-label="Annotation" required placeholder="Observation or request for information…" value={note.note} onChange={(e) => setNote({ ...note, note: e.target.value })} />
              <Button size="sm" type="submit">Add annotation</Button>
            </form>
          </CardContent></Card>

        <Card><CardHeader><CardTitle className="text-base">Review status</CardTitle></CardHeader>
          <CardContent className="space-y-3 text-sm">
            <form onSubmit={changeStatus} className="space-y-2">
              <Label htmlFor="rs">Set status</Label>
              <NativeSelect id="rs" required value={status.status} onChange={(e) => setStatus({ ...status, status: e.target.value })}>
                <option value="" disabled>Choose…</option>{d.allowed_statuses.map((s) => <option key={s}>{s}</option>)}</NativeSelect>
              <Textarea aria-label="Status note" placeholder="Reason (optional)" value={status.note} onChange={(e) => setStatus({ ...status, note: e.target.value })} />
              <Button size="sm" type="submit">Update status</Button>
            </form>
            {err && <p className="text-destructive">{err}</p>}
            <div><p className="text-xs font-medium">History</p>
              <ul className="mt-1 space-y-1 text-xs text-muted-foreground">{d.status_history.map((h, i) => <li key={i}>{new Date(h.changed_at).toLocaleString("en-IN")}: {h.from} → {h.to}{h.note ? ` (${h.note})` : ""}</li>)}</ul></div>
          </CardContent></Card>
      </div>
    </>
  );
}
