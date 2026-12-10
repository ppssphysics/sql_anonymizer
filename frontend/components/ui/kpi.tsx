import type { ReactNode } from "react";
import { cn } from "@/lib/cn";
import { SectionLabel } from "./card";

export function Kpi({
  label,
  value,
  sub,
  tone = "default",
}: {
  label: string;
  value: ReactNode;
  sub?: ReactNode;
  tone?: "default" | "ok" | "danger";
}) {
  return (
    <div className="rounded-xl border border-border bg-surface px-4 py-3 shadow-card">
      <SectionLabel>{label}</SectionLabel>
      <div
        className={cn(
          "font-numeric mt-1.5 text-xl font-semibold",
          tone === "ok" && "text-ok",
          tone === "danger" && "text-danger",
        )}
      >
        {value}
      </div>
      {sub && <div className="mt-0.5 text-xs text-muted">{sub}</div>}
    </div>
  );
}
