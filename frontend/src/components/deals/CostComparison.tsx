"use client";
import { Bar, BarChart, CartesianGrid, Cell, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { Candidate } from "@/lib/types";
import { inr, landedCost, num } from "@/lib/landedCost";
import { Badge } from "@/components/ui/badge";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { candidateLabel } from "./bits";

export function costRows(cands: Candidate[], rate: number, qty: number | string) {
  const rows = cands
    .filter((c) => c.route && c.listing.unit_price_inr !== null)
    .map((c) => {
      const lc = landedCost(c.route!.distance_km, rate, c.listing.unit_price_inr!, qty);
      return { id: c.listing.id, name: candidateLabel(c), km: c.route!.distance_km, precision: c.route!.precision,
               material: Number(c.listing.unit_price_inr), freight: lc.freightPerT, delivered: lc.deliveredPerT, total: lc.total,
               mode: c.transport.mode_label, tier: c.match.tier };
    })
    .sort((a, b) => a.delivered - b.delivered);
  return rows.map((r, i) => ({ ...r, lowest: i === 0 }));
}

export function CostComparison({ candidates, rate, quantity, onSelect }: {
  candidates: Candidate[]; rate: number; quantity: string; onSelect?: (id: string) => void;
}) {
  const rows = costRows(candidates, rate, quantity);
  if (!rows.length) {
    return <p className="text-sm text-muted-foreground">No candidates have both a road route and a declared price, so no landed cost can be compared.</p>;
  }
  return (
    <div className="space-y-6">
      <div className="h-[320px]" role="img" aria-label="Delivered cost per tonne, stacked material and freight">
        <ResponsiveContainer>
          <BarChart data={rows} layout="vertical" margin={{ left: 24, right: 24 }}>
            <CartesianGrid horizontal={false} strokeDasharray="3 3" />
            <XAxis type="number" tickFormatter={(v) => `₹${v}`} />
            <YAxis type="category" dataKey="name" width={170} tick={{ fontSize: 11 }} />
            <Tooltip formatter={(v: number, n) => [inr(v, 2), n]} />
            <Legend />
            <Bar dataKey="material" name="Material price /t" stackId="c" fill="#0f5e4a">
              {rows.map((r) => <Cell key={r.id} fillOpacity={r.lowest ? 1 : 0.75} />)}
            </Bar>
            <Bar dataKey="freight" name="Freight /t (assumed rate)" stackId="c" fill="#d97706" radius={[0, 4, 4, 0]}>
              {rows.map((r) => <Cell key={r.id} fillOpacity={r.lowest ? 1 : 0.75} />)}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
      <Table>
        <THead><TR><TH>Supplier</TH><TH className="text-right">Road km</TH><TH className="text-right">Material/t</TH>
          <TH className="text-right">Freight/t</TH><TH className="text-right">Delivered/t</TH><TH className="text-right">Total ({num(quantity)} t)</TH><TH>Mode</TH></TR></THead>
        <TBody>
          {rows.map((r) => (
            <TR key={r.id} className={r.lowest ? "bg-success/10" : "cursor-pointer"} onClick={() => onSelect?.(r.id)}>
              <TD className="font-medium">{r.name} {r.lowest && <Badge variant="success" className="ml-1">Lowest est. delivered</Badge>}</TD>
              <TD className="text-right tabular-nums">{num(r.km, 1)}{r.precision !== "exact" && <span title="Rounded to 5 km until the seller is disclosed">*</span>}</TD>
              <TD className="text-right tabular-nums">{inr(r.material)}</TD>
              <TD className="text-right tabular-nums">{inr(r.freight, 2)}</TD>
              <TD className="text-right font-semibold tabular-nums">{inr(r.delivered, 2)}</TD>
              <TD className="text-right tabular-nums">{inr(r.total)}</TD>
              <TD className="text-xs">{r.mode}</TD>
            </TR>
          ))}
        </TBody>
      </Table>
      <p className="text-xs text-muted-foreground">
        Freight/t = road distance (OSRM) × ₹{rate.toFixed(2)}/t-km (demonstration assumption). Delivered/t = material price + freight/t. Total = delivered/t × required quantity.
        * Distances for sealed sellers are rounded to 5 km until you like, shortlist or request a quote.
      </p>
    </div>
  );
}
