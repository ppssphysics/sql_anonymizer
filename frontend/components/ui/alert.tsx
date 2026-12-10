import { AlertTriangle, CheckCircle2, Info, ShieldAlert, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";
import type { Tone } from "./chip";

const STYLES: Record<Exclude<Tone, "neutral">, { box: string; icon: LucideIcon; iconCls: string }> = {
  accent: { box: "border-accent/25 bg-accent-soft text-accent-strong", icon: Info, iconCls: "text-accent" },
  ok: { box: "border-ok/25 bg-ok-bg text-ok-text", icon: CheckCircle2, iconCls: "text-ok" },
  warn: { box: "border-warn/30 bg-warn-bg text-warn-text", icon: AlertTriangle, iconCls: "text-warn" },
  danger: { box: "border-danger/25 bg-danger-bg text-danger-text", icon: ShieldAlert, iconCls: "text-danger" },
};

export function Alert({
  tone = "accent",
  title,
  children,
  icon,
  actions,
  className,
}: {
  tone?: Exclude<Tone, "neutral">;
  title?: ReactNode;
  children?: ReactNode;
  icon?: LucideIcon;
  actions?: ReactNode;
  className?: string;
}) {
  const s = STYLES[tone];
  const Icon = icon ?? s.icon;
  return (
    <div
      role={tone === "danger" ? "alert" : "status"}
      className={cn("flex gap-3 rounded-xl border px-4 py-3 text-sm animate-slide-up", s.box, className)}
    >
      <Icon className={cn("mt-0.5 size-4 shrink-0", s.iconCls)} aria-hidden />
      <div className="min-w-0 flex-1">
        {title && <div className="font-semibold">{title}</div>}
        {children && <div className={cn(title ? "mt-1" : null, "leading-relaxed")}>{children}</div>}
      </div>
      {actions && <div className="flex shrink-0 items-start gap-2">{actions}</div>}
    </div>
  );
}
