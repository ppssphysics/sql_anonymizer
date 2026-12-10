"use client";

import { ListTodo, Lock, RotateCcw, ScrollText, Users, VenetianMask, Wand2, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";
import { useSession } from "../SessionProvider";
import { Tooltip } from "../ui/tooltip";
import { UserMenu } from "./user-menu";

type NavItem = { href: string; label: string; icon: LucideIcon; admin?: boolean };

const NAV: NavItem[] = [
  { href: "/", label: "My List", icon: ListTodo },
  { href: "/anonymize", label: "Anonymize", icon: Wand2 },
  { href: "/deanonymize", label: "Restore", icon: RotateCcw },
  { href: "/admin/users", label: "Users", icon: Users, admin: true },
  { href: "/admin/audit", label: "Audit log", icon: ScrollText, admin: true },
];

export function AppShell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const params = useSearchParams();
  const { session } = useSession();
  // Anonymize <-> Restore keep the job you are working in.
  const job = (path === "/anonymize" || path === "/deanonymize") && params.get("job");
  const withJob = (href: string) =>
    job && (href === "/anonymize" || href === "/deanonymize") ? `${href}?job=${encodeURIComponent(job)}` : href;
  const user = session?.authenticated ? session.user : null;
  const ready = user !== null && !user.must_change_password;
  const bare = path === "/login";

  return (
    <div className="flex min-h-screen flex-col">
      {!bare && (
        <header className="sticky top-0 z-30 border-b border-border bg-surface/90 backdrop-blur">
          <div className="mx-auto flex h-14 max-w-[1440px] items-center gap-6 px-4 sm:px-6">
            <Link href="/" className="flex items-center gap-2.5" aria-label="SQL Anonymizer home">
              <span className="grid size-8 place-items-center rounded-lg bg-ink text-white">
                <VenetianMask className="size-[18px]" aria-hidden />
              </span>
              <span className="hidden text-sm font-semibold tracking-tight text-ink md:inline">SQL Anonymizer</span>
            </Link>
            {ready && (
              <nav aria-label="Main" className="flex items-center gap-1">
                {NAV.filter((n) => !n.admin || user.role === "admin").map((n) => {
                  const active = n.href === "/" ? path === "/" || path.startsWith("/jobs/") : path.startsWith(n.href);
                  const Icon = n.icon;
                  return (
                    <Link
                      key={n.href}
                      href={withJob(n.href)}
                      aria-current={active ? "page" : undefined}
                      className={cn(
                        "inline-flex items-center gap-2 rounded-lg px-3 py-1.5 text-sm font-medium transition-colors",
                        active ? "bg-accent-soft text-accent-strong" : "text-muted hover:bg-surface-sunken hover:text-ink",
                      )}
                    >
                      <Icon className="size-4" aria-hidden />
                      <span className="hidden sm:inline">{n.label}</span>
                    </Link>
                  );
                })}
              </nav>
            )}
            <div className="ml-auto flex items-center gap-3">
              <Tooltip label="You copy the anonymized SQL to the AI yourself" side="bottom">
                <span
                  tabIndex={0}
                  className="hidden items-center gap-1.5 rounded-full border border-ok/25 bg-ok-bg px-2.5 py-1 text-xs font-medium text-ok-text lg:inline-flex"
                >
                  <Lock className="size-3.5" aria-hidden />
                  Nothing leaves this server
                </span>
              </Tooltip>
              {user && <UserMenu user={user} />}
            </div>
          </div>
        </header>
      )}
      <main className={cn("mx-auto w-full flex-1", bare ? "" : "max-w-[1440px] px-4 py-6 sm:px-6")}>{children}</main>
    </div>
  );
}
