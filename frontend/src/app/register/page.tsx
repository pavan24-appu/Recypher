"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { api, ApiError } from "@/lib/api";
import type { Me } from "@/lib/types";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label, NativeSelect } from "@/components/ui/input";

export default function RegisterPage() {
  const router = useRouter();
  const [f, setF] = useState({ email: "", password: "", role: "receiver", display_name: "", org_name: "" });
  const [errors, setErrors] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErrors([]);
    try {
      const me = await api<Me>("/api/auth/register", { body: { ...f, org_name: f.org_name || null } });
      router.replace(me.role === "sender" ? "/sender" : "/receiver");
    } catch (err) {
      const a = err as ApiError;
      const pw = (a.details as { password?: string[] })?.password;
      setErrors(pw ?? [a.message]);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center p-6">
      <Card className="w-full max-w-md">
        <CardHeader><CardTitle>Create a Recypher account</CardTitle></CardHeader>
        <CardContent>
          <form onSubmit={submit} className="space-y-4">
            <div className="space-y-1.5"><Label htmlFor="role">I am a…</Label>
              <NativeSelect id="role" value={f.role} onChange={set("role")}>
                <option value="receiver">Receiver — industrial buyer</option>
                <option value="sender">Sender — by-product generator / supplier</option>
              </NativeSelect></div>
            <div className="space-y-1.5"><Label htmlFor="dn">Your name</Label><Input id="dn" required value={f.display_name} onChange={set("display_name")} /></div>
            <div className="space-y-1.5"><Label htmlFor="org">Organisation (optional)</Label><Input id="org" value={f.org_name} onChange={set("org_name")} /></div>
            <div className="space-y-1.5"><Label htmlFor="em">Email</Label><Input id="em" type="email" autoComplete="username" required value={f.email} onChange={set("email")} /></div>
            <div className="space-y-1.5"><Label htmlFor="pw">Password (12+ characters)</Label>
              <Input id="pw" type="password" autoComplete="new-password" minLength={12} required value={f.password} onChange={set("password")} /></div>
            {errors.length > 0 && <Alert variant="destructive"><AlertDescription><ul className="list-disc pl-4">{errors.map((e) => <li key={e}>{e}</li>)}</ul></AlertDescription></Alert>}
            <Button type="submit" className="w-full" disabled={busy}>{busy ? "Creating…" : "Create account"}</Button>
            <p className="text-xs text-muted-foreground">Technical reviewer accounts are provisioned by an administrator.</p>
          </form>
          <p className="mt-4 text-sm">Already registered? <Link className="text-primary underline" href="/login">Sign in</Link></p>
        </CardContent>
      </Card>
    </div>
  );
}
