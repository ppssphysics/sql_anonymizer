import type { LucideIcon } from "lucide-react";
import { cn } from "@/lib/cn";

export function Tabs<T extends string>({
  items,
  value,
  onChange,
  label,
}: {
  items: { id: T; label: string; icon?: LucideIcon; count?: number }[];
  value: T;
  onChange: (id: T) => void;
  label: string;
}) {
  return (
    <div role="tablist" aria-label={label} className="flex gap-1 border-b border-border px-2">
      {items.map((it) => {
        const active = it.id === value;
        const Icon = it.icon;
        return (
          <button
            key={it.id}
            id={`tab-${it.id}`}
            type="button"
            role="tab"
            aria-selected={active}
            aria-controls={`panel-${it.id}`}
            onClick={() => onChange(it.id)}
            className={cn(
              "-mb-px inline-flex items-center gap-2 border-b-2 px-3 py-2.5 text-sm font-medium transition-colors",
              active ? "border-accent text-ink" : "border-transparent text-muted hover:text-ink",
            )}
          >
            {Icon && <Icon className="size-4" aria-hidden />}
            {it.label}
            {it.count !== undefined && (
              <span
                className={cn(
                  "font-numeric rounded-full px-1.5 text-xs",
                  active ? "bg-accent-soft text-accent-strong" : "bg-surface-sunken text-muted",
                )}
              >
                {it.count}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}
