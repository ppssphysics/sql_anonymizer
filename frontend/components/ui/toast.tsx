"use client";

import { CheckCircle2, Info, ShieldAlert, X } from "lucide-react";
import { createContext, useCallback, useContext, useRef, useState, type ReactNode } from "react";
import { cn } from "@/lib/cn";

type ToastTone = "ok" | "info" | "danger";
type ToastItem = { id: number; title: string; tone: ToastTone };
type Ctx = (title: string, tone?: ToastTone) => void;

const ToastContext = createContext<Ctx>(() => {});

export function useToast(): Ctx {
  return useContext(ToastContext);
}

const ICONS = { ok: CheckCircle2, info: Info, danger: ShieldAlert };
const ICON_CLS = { ok: "text-ok", info: "text-accent", danger: "text-danger" };

/** Short confirmations ("Copied", "Download started"). Never shows SQL or names. */
export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const next = useRef(1);

  const dismiss = useCallback((id: number) => setItems((all) => all.filter((t) => t.id !== id)), []);

  const toast = useCallback<Ctx>(
    (title, tone = "ok") => {
      const id = next.current++;
      setItems((all) => [...all.slice(-2), { id, title, tone }]);
      setTimeout(() => dismiss(id), 2600);
    },
    [dismiss],
  );

  return (
    <ToastContext.Provider value={toast}>
      {children}
      <div aria-live="polite" className="pointer-events-none fixed right-4 bottom-4 z-50 flex flex-col items-end gap-2">
        {items.map((t) => {
          const Icon = ICONS[t.tone];
          return (
            <div
              key={t.id}
              className="pointer-events-auto flex items-center gap-2.5 rounded-xl border border-border bg-surface py-2.5 pr-2 pl-3.5 text-sm shadow-pop animate-slide-up"
            >
              <Icon className={cn("size-4", ICON_CLS[t.tone])} aria-hidden />
              <span className="font-medium text-ink">{t.title}</span>
              <button
                type="button"
                onClick={() => dismiss(t.id)}
                aria-label="Dismiss"
                className="rounded p-0.5 text-faint hover:text-ink"
              >
                <X className="size-3.5" aria-hidden />
              </button>
            </div>
          );
        })}
      </div>
    </ToastContext.Provider>
  );
}
