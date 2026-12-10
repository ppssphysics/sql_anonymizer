import type { Metadata } from "next";
import { DeanonymizeView } from "@/components/DeanonymizeView";

export const metadata: Metadata = { title: "De-anonymize · SQL Anonymizer" };

export default async function DeanonymizePage({ searchParams }: { searchParams: Promise<{ job?: string | string[] }> }) {
  const { job } = await searchParams;
  return <DeanonymizeView initialJob={typeof job === "string" ? job : ""} />;
}
