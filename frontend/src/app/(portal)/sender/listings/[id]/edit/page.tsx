"use client";
import { use } from "react";
import { PageHeader } from "@/components/AppShell";
import { ListingForm } from "@/components/sender/ListingForm";
import { ErrorState, LoadingRows } from "@/components/states";
import { useApi } from "@/lib/hooks";
import type { Listing } from "@/lib/types";

export default function EditListing({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { data, error, loading, reload } = useApi<Listing>(`/api/listings/${id}`);
  if (loading) return <LoadingRows n={8} />;
  if (error) return <ErrorState error={error} onRetry={reload} />;
  if (!data) return null;
  return (
    <>
      <PageHeader title={`Edit: ${data.title}`} subtitle={`Review status: ${data.review_status}`} />
      <ListingForm existing={data} />
    </>
  );
}
