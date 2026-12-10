import type { JobSummary } from "@/lib/api";

type Props = {
  id: string;
  jobs: JobSummary[];
  value: string;
  onChange: (jobId: string) => void;
  emptyLabel: string;
  ariaLabel?: string;
};

export function formatTime(iso: string): string {
  return new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

export function JobSelect({ id, jobs, value, onChange, emptyLabel, ariaLabel }: Props) {
  return (
    <select id={id} value={value} aria-label={ariaLabel} onChange={(e) => onChange(e.target.value)}>
      <option value="">{emptyLabel}</option>
      {jobs.map((j) => (
        <option key={j.job_id} value={j.job_id} disabled={!j.has_mapping}>
          {formatTime(j.created_at)} · {j.label}
        </option>
      ))}
    </select>
  );
}
