"use client";

import { X, type LucideIcon } from "lucide-react";
import { useEffect, useRef, type ReactNode } from "react";
import { cn } from "@/lib/cn";

/**
 * Modal dialog on the native <dialog> element: focus is trapped and Escape closes it, natively.
 */
export function Dialog({
  open,
  onClose,
  title,
  description,
  icon: Icon,
  tone = "accent",
  children,
  footer,
  size = "md",
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: ReactNode;
  icon?: LucideIcon;
  tone?: "accent" | "danger" | "warn" | "ok";
  children?: ReactNode;
  footer?: ReactNode;
  size?: "md" | "lg";
}) {
  const ref = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    // (the fallbacks only matter for environments without the dialog API, such as old jsdom)
    if (open && !el.open) {
      if (typeof el.showModal === "function") el.showModal();
      else el.setAttribute("open", "");
    } else if (!open && el.open) {
      if (typeof el.close === "function") el.close();
      else el.removeAttribute("open");
    }
  }, [open]);

  const toneCls = {
    accent: "bg-accent-soft text-accent",
    danger: "bg-danger-bg text-danger",
    warn: "bg-warn-bg text-warn-text",
    ok: "bg-ok-bg text-ok",
  }[tone];

  return (
    <dialog
      ref={ref}
      aria-labelledby="dialog-title"
      onClose={onClose}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onClick={(e) => e.target === ref.current && onClose()} // click on the backdrop
      className={cn(
        "m-auto max-h-[90vh] rounded-2xl border border-border bg-surface p-0 text-ink shadow-pop",
        "backdrop:bg-ink/40 backdrop:backdrop-blur-[2px] open:animate-slide-up",
        size === "lg" ? "w-[min(94vw,620px)]" : "w-[min(92vw,440px)]",
      )}
    >
      {open && (
        <div className="p-6">
          <div className="flex items-start gap-3">
            {Icon && (
              <span className={cn("grid size-10 shrink-0 place-items-center rounded-xl", toneCls)}>
                <Icon className="size-5" aria-hidden />
              </span>
            )}
            <div className="min-w-0 flex-1">
              <h2 id="dialog-title" className="text-base font-semibold text-ink">
                {title}
              </h2>
              {description && <div className="mt-1 text-sm text-muted">{description}</div>}
            </div>
            <button type="button" onClick={onClose} aria-label="Close" className="rounded-md p-1 text-faint hover:bg-surface-sunken hover:text-ink">
              <X className="size-4" aria-hidden />
            </button>
          </div>
          {children && <div className="mt-5">{children}</div>}
          {footer && <div className="mt-6 flex justify-end gap-2">{footer}</div>}
        </div>
      )}
    </dialog>
  );
}
