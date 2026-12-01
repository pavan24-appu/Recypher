// Client-side mirror of backend/app/services/landed_cost.py for the live freight-rate
// sensitivity control. Integer paise arithmetic avoids float drift. The server remains
// authoritative (quote snapshots are recomputed server-side).
//   Freight/t = road km × rate ; Delivered/t = price + freight ; Total = delivered × qty

const toPaise = (x: number | string) => Math.round(Number(x) * 100);

export type ClientLandedCost = { freightPerT: number; deliveredPerT: number; total: number };

export function landedCost(roadKm: number | string, ratePerTkm: number | string, pricePerT: number | string,
                           qtyT: number | string): ClientLandedCost {
  // km and rate are given to 2 and 3 decimals; work in 1/100000 units then round half-up to paise
  const freightP = Math.round((Math.round(Number(roadKm) * 100) * Math.round(Number(ratePerTkm) * 1000)) / 1000);
  const deliveredP = toPaise(pricePerT) + freightP;
  const totalP = Math.round(deliveredP * Number(qtyT));
  return { freightPerT: freightP / 100, deliveredPerT: deliveredP / 100, total: totalP / 100 };
}

export const inr = (n: number | string | null | undefined, digits = 0) =>
  n === null || n === undefined || n === "" ? "—"
    : new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: digits }).format(Number(n));

export const num = (n: number | string | null | undefined, digits = 0) =>
  n === null || n === undefined || n === "" ? "—" : new Intl.NumberFormat("en-IN", { maximumFractionDigits: digits }).format(Number(n));
