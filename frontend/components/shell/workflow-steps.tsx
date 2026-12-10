import { Check } from "lucide-react";
import { cn } from "@/lib/cn";

const STEPS = ["Anonymize", "Ask your AI", "Restore"] as const;

/** 1 Anonymize -> 2 Ask your AI -> 3 Restore, with the current step highlighted. */
export function WorkflowSteps({ current }: { current: 1 | 3 }) {
  return (
    <ol className="flex items-center gap-2 text-xs" aria-label="Workflow">
      {STEPS.map((label, i) => {
        const n = i + 1;
        const done = n < current;
        const active = n === current;
        return (
          <li key={label} className="flex items-center gap-2">
            {i > 0 && <span className={cn("h-px w-6", done || active ? "bg-accent/40" : "bg-border")} aria-hidden />}
            <span
              aria-current={active ? "step" : undefined}
              className={cn(
                "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 font-medium",
                active && "border-accent bg-accent-soft text-accent-strong",
                done && "border-ok/30 bg-ok-bg text-ok-text",
                !active && !done && "border-border text-muted",
              )}
            >
              <span
                className={cn(
                  "grid size-4 place-items-center rounded-full text-[10px] font-semibold",
                  active && "bg-accent text-white",
                  done && "bg-ok text-white",
                  !active && !done && "bg-surface-sunken text-muted",
                )}
              >
                {done ? <Check className="size-3" aria-hidden /> : n}
              </span>
              {label}
            </span>
          </li>
        );
      })}
    </ol>
  );
}
