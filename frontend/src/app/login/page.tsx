"use client";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { Me } from "@/lib/types";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label } from "@/components/ui/input";

const HOME = { receiver: "/receiver", sender: "/sender", technical_reviewer: "/review" } as const;

function safeNext(n: string | null): string | null {
  // Only same-origin relative paths: blocks open redirects like //evil.com or /\evil.com
  return n && /^\/(?![/\\])/.test(n) ? n : null;
}

function LoginForm() {
  const router = useRouter();
  const params = useSearchParams();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const me = await api<Me>("/api/auth/login", { body: { email, password } });
      router.replace(safeNext(params.get("next")) ?? HOME[me.role]);
    } catch (err) {
      const a = err as ApiError;
      setError(a.status === 429
        ? `${a.message} (retry in ~${(a.details as { retry_after_s?: number })?.retry_after_s ?? 60}s)`
        : a.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className="w-full max-w-sm">
      <CardHeader>
        <CardTitle>Sign in to Recypher</CardTitle>
        <CardDescription>Senders, receivers and technical reviewers.</CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={submit} className="space-y-4">
          <div className="space-y-1.5"><Label htmlFor="email">Email</Label>
            <Input id="email" type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} /></div>
          <div className="space-y-1.5"><Label htmlFor="password">Password</Label>
            <Input id="password" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} /></div>
          {error && <Alert variant="destructive"><AlertDescription>{error}</AlertDescription></Alert>}
          <Button type="submit" className="w-full" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</Button>
        </form>
        <p className="mt-4 text-xs text-muted-foreground">
          Demo accounts (e.g. <span className="font-mono">receiver@sample.recypher.test</span>) are created by the seed script with the
          password set in <span className="font-mono">RECYPHER_SEED_DEMO_PASSWORD</span>.
        </p>
        <p className="mt-3 text-sm">No account? <Link className="text-primary underline" href="/register">Register</Link></p>
      </CardContent>
    </Card>
  );
}

export default function LoginPage() {
  return (
    <div className="flex min-h-screen items-center justify-center p-6">
      <Suspense><LoginForm /></Suspense>
    </div>
  );
}
