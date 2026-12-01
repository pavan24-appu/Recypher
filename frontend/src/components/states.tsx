"use client";
import { AlertTriangle, Inbox, RotateCw } from "lucide-react";
import { ApiError } from "@/lib/api";
import { Alert, AlertDescription, AlertTitle } from "./ui/alert";
import { Button } from "./ui/button";
import { Card, CardContent } from "./ui/card";
import { Skeleton } from "./ui/skeleton";

export function LoadingCards({ n = 4, className = "h-24" }: { n?: number; className?: string }) {
  return (
    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4" aria-busy="true" aria-label="Loading">
      {Array.from({ length: n }).map((_, i) => <Skeleton key={i} className={className} />)}
    </div>
  );
}

export function LoadingRows({ n = 5 }: { n?: number }) {
  return <div className="space-y-2" aria-busy="true">{Array.from({ length: n }).map((_, i) => <Skeleton key={i} className="h-12" />)}</div>;
}

export function EmptyState({ title, body, action }: { title: string; body?: string; action?: React.ReactNode }) {
  return (
    <Card className="border-dashed">
      <CardContent className="flex flex-col items-center gap-2 py-12 text-center">
        <Inbox className="h-8 w-8 text-muted-foreground" />
        <p className="font-medium">{title}</p>
        {body && <p className="max-w-md text-sm text-muted-foreground">{body}</p>}
        {action && <div className="mt-2">{action}</div>}
      </CardContent>
    </Card>
  );
}

export function ErrorState({ error, onRetry }: { error: ApiError | Error; onRetry?: () => void }) {
  const e = error as ApiError;
  return (
    <Alert variant="destructive">
      <AlertTriangle className="h-4 w-4" />
      <AlertTitle>{e.status === 403 ? "Not permitted" : e.status === 404 ? "Not found" : "Something went wrong"}</AlertTitle>
      <AlertDescription className="flex flex-wrap items-center gap-3">
        <span>{e.message}{e.requestId ? ` (ref ${e.requestId.slice(0, 8)})` : ""}</span>
        {onRetry && <Button size="sm" variant="outline" onClick={onRetry}><RotateCw />Retry</Button>}
      </AlertDescription>
    </Alert>
  );
}
