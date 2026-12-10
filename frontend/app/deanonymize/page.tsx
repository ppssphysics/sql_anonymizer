import type { Metadata } from "next";
import { RestoreView } from "@/components/restore/restore-view";

export const metadata: Metadata = { title: "Restore · SQL Anonymizer" };

export default async function RestorePage({ searchParams }: { searchParams: Promise<{ job?: string | string[] }> }) {
  const { job } = await searchParams;
  return <RestoreView key={typeof job === "string" ? job : ""} jobId={typeof job === "string" ? job : ""} />;
}
