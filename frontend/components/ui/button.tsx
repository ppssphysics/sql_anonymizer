import { Loader2, type LucideIcon } from "lucide-react";
import type { AnchorHTMLAttributes, ButtonHTMLAttributes, ReactNode } from "react";
import { cn } from "@/lib/cn";

export type ButtonVariant = "primary" | "secondary" | "ghost" | "danger" | "danger-ghost";
export type ButtonSize = "sm" | "md" | "lg";

const VARIANTS: Record<ButtonVariant, string> = {
  primary: "bg-accent text-white border-accent hover:bg-accent-strong hover:border-accent-strong shadow-card",
  secondary: "bg-surface text-ink border-border-input hover:bg-surface-muted hover:border-faint shadow-card",
  ghost: "bg-transparent text-muted border-transparent hover:bg-surface-sunken hover:text-ink",
  danger: "bg-danger text-white border-danger hover:bg-danger-text",
  "danger-ghost": "bg-transparent text-danger border-transparent hover:bg-danger-bg hover:text-danger-text",
};
const SIZES: Record<ButtonSize, string> = {
  sm: "h-8 px-2.5 text-xs gap-1.5 rounded-md",
  md: "h-9 px-3.5 text-sm gap-2 rounded-lg",
  lg: "h-11 px-5 text-sm gap-2 rounded-lg",
};
const ICON_SIZES: Record<ButtonSize, string> = { sm: "size-3.5", md: "size-4", lg: "size-4" };

export function buttonClasses(variant: ButtonVariant = "secondary", size: ButtonSize = "md", className?: string) {
  return cn(
    "inline-flex shrink-0 items-center justify-center whitespace-nowrap border font-medium transition-colors",
    "disabled:pointer-events-none disabled:opacity-50 aria-disabled:pointer-events-none aria-disabled:opacity-50",
    VARIANTS[variant],
    SIZES[size],
    className,
  );
}

type Common = {
  variant?: ButtonVariant;
  size?: ButtonSize;
  icon?: LucideIcon;
  iconRight?: LucideIcon;
  loading?: boolean;
  children?: ReactNode;
};

export function Button({
  variant = "secondary",
  size = "md",
  icon: Icon,
  iconRight: IconRight,
  loading = false,
  className,
  children,
  disabled,
  type = "button",
  ...props
}: Common & ButtonHTMLAttributes<HTMLButtonElement>) {
  const iconCls = ICON_SIZES[size];
  return (
    <button
      type={type}
      className={buttonClasses(variant, size, className)}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      {...props}
    >
      {loading ? <Loader2 className={cn(iconCls, "animate-spin")} aria-hidden /> : Icon && <Icon className={iconCls} aria-hidden />}
      {children}
      {IconRight && <IconRight className={iconCls} aria-hidden />}
    </button>
  );
}

/** A link that looks like a button (downloads, navigation). */
export function ButtonLink({
  variant = "secondary",
  size = "md",
  icon: Icon,
  iconRight: IconRight,
  className,
  children,
  disabled = false,
  ...props
}: Common & AnchorHTMLAttributes<HTMLAnchorElement> & { disabled?: boolean }) {
  const iconCls = ICON_SIZES[size];
  return (
    <a
      className={buttonClasses(variant, size, className)}
      aria-disabled={disabled || undefined}
      tabIndex={disabled ? -1 : undefined}
      {...props}
    >
      {Icon && <Icon className={iconCls} aria-hidden />}
      {children}
      {IconRight && <IconRight className={iconCls} aria-hidden />}
    </a>
  );
}
