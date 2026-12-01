import Link from "next/link";
import { ArrowRight, EyeOff, MapPinned, Route, ShieldCheck, Truck } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";

// Illustrative figures only — not platform statistics.
const SAMPLE_METRICS = [
  { label: "Sample listings in demo corpus", value: "18" },
  { label: "Sample districts covered", value: "5" },
  { label: "Example requirement", value: "500 t fly ash" },
  { label: "Example search radius", value: "100 km" },
];

const FEATURES = [
  { icon: MapPinned, title: "Discover nearby supply", body: "PostGIS radius search over sender facilities, with category and material filters." },
  { icon: Route, title: "Real road distance", body: "OSRM road routing for every candidate — never straight-line estimates. If routing is down, we say so." },
  { icon: Truck, title: "Transport mode & landed cost", body: "Predicted vehicle type, trips and a freight + material cost stack per delivered tonne." },
  { icon: EyeOff, title: "Blind-seller privacy", body: "Supplier identity, address and contacts stay sealed until a buyer likes, shortlists or requests a quote." },
];

export default function Showcase() {
  return (
    <div className="min-h-screen">
      <header className="container flex h-16 items-center justify-between">
        <span className="text-lg font-semibold">Recypher</span>
        <div className="flex gap-2">
          <Button asChild variant="ghost"><Link href="/register">Create account</Link></Button>
          <Button asChild><Link href="/login">Sign in</Link></Button>
        </div>
      </header>

      <section className="container grid gap-10 py-16 lg:grid-cols-[1.2fr_1fr] lg:py-24">
        <div>
          <Badge variant="secondary" className="mb-5">Industrial by-product exchange · Karnataka pilot</Badge>
          <h1 className="text-4xl font-semibold leading-tight tracking-tight md:text-5xl">
            Find the right industrial resource. Discover nearby opportunities. Compare the true estimated sourcing cost.
          </h1>
          <p className="mt-5 max-w-xl text-lg text-muted-foreground">
            Recypher connects by-product generators — fly ash, slag, bagasse, foundry sand and more — with industrial buyers,
            ranking feasible deals by delivered cost, specification readiness and transport practicality.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Button asChild size="lg"><Link href="/login?next=/receiver/requirements/new">Try the buyer walkthrough <ArrowRight /></Link></Button>
            <Button asChild size="lg" variant="outline"><Link href="/register">List a by-product</Link></Button>
          </div>
        </div>

        <Card className="self-start">
          <CardContent className="p-6">
            <div className="mb-4 flex items-center justify-between">
              <p className="text-sm font-medium">Demo environment</p>
              <Badge variant="sample">Sample data — illustrative only</Badge>
            </div>
            <dl className="grid grid-cols-2 gap-4">
              {SAMPLE_METRICS.map((m) => (
                <div key={m.label} className="rounded-md bg-muted/60 p-4">
                  <dt className="text-xs text-muted-foreground">{m.label}</dt>
                  <dd className="mt-1 text-xl font-semibold tabular-nums">{m.value}</dd>
                </div>
              ))}
            </dl>
            <p className="mt-4 text-xs text-muted-foreground">
              These numbers describe the seeded demo corpus, not real market activity. Facilities, companies and specifications in the demo are fictional.
            </p>
          </CardContent>
        </Card>
      </section>

      <section className="border-t bg-card/60">
        <div className="container grid gap-6 py-14 md:grid-cols-2 lg:grid-cols-4">
          {FEATURES.map((f) => (
            <div key={f.title}>
              <f.icon className="h-5 w-5 text-primary" />
              <h3 className="mt-3 font-medium">{f.title}</h3>
              <p className="mt-1 text-sm text-muted-foreground">{f.body}</p>
            </div>
          ))}
        </div>
      </section>

      <footer className="container flex flex-wrap items-center gap-2 py-8 text-xs text-muted-foreground">
        <ShieldCheck className="h-4 w-4" />
        Match scores are preliminary recommendations. Recypher does not certify material safety, chemical compatibility or regulatory compliance.
        Freight rates shown are demonstration assumptions, not logistics quotes.
      </footer>
    </div>
  );
}
