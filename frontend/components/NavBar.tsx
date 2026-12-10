"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { logout } from "@/lib/api";
import { useSession } from "./SessionProvider";

const LINKS = [
  { href: "/", label: "1. Anonymize" },
  { href: "/deanonymize", label: "2. De-anonymize" },
  { href: "/history", label: "History" },
];

export function NavBar() {
  const path = usePathname();
  const { session } = useSession();
  const user = session?.authenticated ? session.user : null;

  async function onLogout() {
    try {
      await logout();
    } finally {
      window.location.assign("/login"); // full reload: drops every result held in memory
    }
  }

  return (
    <header className="top">
      <span className="brand">SQL Anonymizer</span>
      {user && !user.must_change_password && (
        <nav>
          {LINKS.map((l) => (
            <Link key={l.href} href={l.href} aria-current={path === l.href ? "page" : undefined}>
              {l.label}
            </Link>
          ))}
          {user.role === "admin" && (
            <Link href="/admin/audit" aria-current={path === "/admin/audit" ? "page" : undefined}>
              Admin
            </Link>
          )}
        </nav>
      )}
      <span className="note">Nothing leaves this server: you copy the anonymized SQL to the AI yourself.</span>
      {user && (
        <span className="user">
          {user.username}
          {user.role === "admin" && " (admin)"}{" "}
          <button type="button" onClick={onLogout}>
            Log out
          </button>
        </span>
      )}
    </header>
  );
}
