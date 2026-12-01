"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useContext } from "react";
import { LogOut, Recycle } from "lucide-react";
import { api } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import type { Me, Role } from "@/lib/types";
import { cn } from "@/lib/utils";
import { Button } from "./ui/button";
import { Skeleton } from "./ui/skeleton";

const NAV: Record<Role, { href: string; label: string }[]> = {
  receiver: [
    { href: "/receiver", label: "Dashboard" },
    { href: "/receiver/requirements/new", label: "New requirement" },
    { href: "/discover", label: "Discovery map" },
    { href: "/receiver/quotes", label: "Saved & quotes" },
  ],
  sender: [
    { href: "/sender", label: "Dashboard" },
    { href: "/sender/listings/new", label: "New listing" },
    { href: "/sender/quotes", label: "Connection requests" },
    { href: "/discover", label: "Market map" },
  ],
  technical_reviewer: [{ href: "/review", label: "Review queue" }],
};
const HOME: Record<Role, string> = { receiver: "/receiver", sender: "/sender", technical_reviewer: "/review" };
const SECTION_ROLE: [string, Role[]][] = [
  ["/receiver", ["receiver"]], ["/sender", ["sender"]], ["/review", ["technical_reviewer"]], ["/discover", ["receiver", "sender"]],
];

const MeContext = createContext<Me | null>(null);
export const useMe = () => useContext(MeContext);

export function AppShell({ children }: { children: React.ReactNode }) {
  const { data: me, loading } = useApi<Me>("/api/auth/me");
  const path = usePathname();
  const router = useRouter();

  const allowed = SECTION_ROLE.find(([p]) => path.startsWith(p))?.[1];
  const forbidden = me && allowed && !allowed.includes(me.role);

  async function logout() {
    await api("/api/auth/logout", { method: "POST" }).catch(() => undefined);
    router.replace("/login");
  }

  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-30 border-b bg-background/90 backdrop-blur">
        <div className="container flex h-14 items-center gap-6">
          <Link href={me ? HOME[me.role] : "/"} className="flex items-center gap-2 font-semibold">
            <Recycle className="h-5 w-5 text-primary" /> Recypher
          </Link>
          <nav className="flex flex-1 items-center gap-1 overflow-x-auto">
            {me && NAV[me.role].map((n) => (
              <Link key={n.href} href={n.href}
                className={cn("rounded-md px-3 py-1.5 text-sm text-muted-foreground hover:bg-secondary hover:text-foreground",
                  path === n.href && "bg-secondary text-foreground")}>{n.label}</Link>
            ))}
          </nav>
          {loading ? <Skeleton className="h-6 w-40" /> : me && (
            <div className="flex items-center gap-3 text-sm">
              <span className="hidden text-muted-foreground md:inline">{me.display_name} · <span className="font-mono text-xs">{me.role}</span></span>
              <Button variant="ghost" size="sm" onClick={logout}><LogOut />Sign out</Button>
            </div>
          )}
        </div>
      </header>
      <main className="container py-8">
        {forbidden ? (
          <div className="rounded-lg border bg-card p-8 text-center">
            <p className="font-medium">This area isn&apos;t available for the {me.role} role.</p>
            <Link className="text-primary underline" href={HOME[me.role]}>Go to your dashboard</Link>
          </div>
        ) : <MeContext.Provider value={me}>{children}</MeContext.Provider>}
      </main>
    </div>
  );
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: React.ReactNode; actions?: React.ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-muted-foreground">{subtitle}</p>}
      </div>
      {actions && <div className="flex gap-2">{actions}</div>}
    </div>
  );
}
