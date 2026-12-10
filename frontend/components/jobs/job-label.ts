import type { JobSummary } from "@/lib/api";

export function placeholderTotal(j: JobSummary): number {
  return Object.values(j.placeholder_counts ?? {}).reduce((a, b) => a + b, 0);
}
