import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

/** An accessible switch: a button with role="switch". */
export function Toggle({
  checked,
  onChange,
  label,
  description,
  id,
  disabled = false,
  badge,
}: {
  checked: boolean;
  onChange: (value: boolean) => void;
  label: string;
  description?: ReactNode;
  id?: string;
  disabled?: boolean;
  /** Shown next to the label, e.g. "Coming soon". */
  badge?: ReactNode;
}) {
  return (
    <label className={cn("flex items-start gap-3", disabled ? "cursor-not-allowed" : "cursor-pointer")}>
      <button
        id={id}
        type="button"
        role="switch"
        aria-checked={checked}
        aria-label={label}
        disabled={disabled}
        onClick={() => onChange(!checked)}
        className={cn(
          "relative mt-0.5 inline-flex h-5 w-9 shrink-0 items-center rounded-full border transition-colors disabled:opacity-50",
          checked ? "border-accent bg-accent" : "border-border-input bg-surface-sunken",
        )}
      >
        <span
          className={cn(
            "inline-block size-3.5 rounded-full bg-white shadow-card transition-transform",
            checked ? "translate-x-[18px]" : "translate-x-[2px]",
          )}
        />
      </button>
      <span className="text-sm">
        <span className={cn("font-medium", disabled ? "text-muted" : "text-ink")}>{label}</span>
        {badge && <span className="ml-2 align-middle">{badge}</span>}
        {description && <span className="block text-xs text-muted">{description}</span>}
      </span>
    </label>
  );
}
