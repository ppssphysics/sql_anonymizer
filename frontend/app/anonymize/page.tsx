import type { Metadata } from "next";
import { AnonymizeView } from "@/components/anonymize/anonymize-view";

export const metadata: Metadata = { title: "Anonymize · SQL Anonymizer" };

export default async function AnonymizePage({ searchParams }: { searchParams: Promise<{ job?: string | string[] }> }) {
  const { job } = await searchParams;
  return <AnonymizeView key={typeof job === "string" ? job : ""} jobId={typeof job === "string" ? job : ""} />;
}
