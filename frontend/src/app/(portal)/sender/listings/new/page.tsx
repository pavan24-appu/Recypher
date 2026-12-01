import { PageHeader } from "@/components/AppShell";
import { ListingForm } from "@/components/sender/ListingForm";

export default function NewListing() {
  return (
    <>
      <PageHeader title="New by-product listing" subtitle="Only quantity and description are required. Declare what you know; leave the rest blank." />
      <ListingForm />
    </>
  );
}
