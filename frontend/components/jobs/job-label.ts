import type { JobSummary } from "@/lib/api";
import { relativeTime } from "@/lib/format";

/** "2 hours ago · SELECT c.Name FROM dbo.Customers…" (labels are already truncated by the API). */
export function formatJob(j: JobSummary): string {
  return `${relativeTime(j.created_at)} · ${j.label}`;
}

export function placeholderTotal(j: JobSummary): number {
  return Object.values(j.placeholder_counts ?? {}).reduce((a, b) => a + b, 0);
}
