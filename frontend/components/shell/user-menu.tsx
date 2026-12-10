"use client";

import { ChevronDown, KeyRound, LogOut, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { logout, type Schemas } from "@/lib/api";
import { cn } from "@/lib/cn";

type User = NonNullable<Schemas["SessionInfo"]["user"]>;

export function UserMenu({ user }: { user: User }) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  async function signOut() {
    try {
      await logout();
    } finally {
      window.location.assign("/login"); // full reload: drops every result held in memory
    }
  }

  const initials = user.username.slice(0, 2).toUpperCase();
  return (
    <div ref={box} className="relative">
      <button
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`Account menu for ${user.username}`}
        onClick={() => setOpen((o) => !o)}
        className="flex items-center gap-2 rounded-lg py-1 pr-2 pl-1 hover:bg-surface-sunken"
      >
        <span className="grid size-7 place-items-center rounded-full bg-accent text-[11px] font-semibold text-white">
          {initials}
        </span>
        <span className="hidden text-sm font-medium text-ink sm:inline">{user.username}</span>
        <ChevronDown className={cn("size-4 text-muted transition-transform", open && "rotate-180")} aria-hidden />
      </button>
      {open && (
        <div
          role="menu"
          className="absolute right-0 z-40 mt-2 w-60 overflow-hidden rounded-xl border border-border bg-surface shadow-pop animate-fade-in"
        >
          <div className="border-b border-border-soft px-4 py-3">
            <div className="text-sm font-semibold text-ink">{user.username}</div>
            <div className="mt-0.5 flex items-center gap-1 text-xs text-muted">
              {user.role === "admin" && <ShieldCheck className="size-3.5 text-accent" aria-hidden />}
              {user.role === "admin" ? "Administrator" : "User"}
            </div>
          </div>
          <div className="p-1">
            <Link
              role="menuitem"
              href="/account/password"
              onClick={() => setOpen(false)}
              className="flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm text-ink-soft hover:bg-surface-sunken"
            >
              <KeyRound className="size-4 text-muted" aria-hidden />
              Change password
            </Link>
            <button
              role="menuitem"
              type="button"
              onClick={signOut}
              className="flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-sm text-ink-soft hover:bg-danger-bg hover:text-danger-text"
            >
              <LogOut className="size-4" aria-hidden />
              Log out
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
