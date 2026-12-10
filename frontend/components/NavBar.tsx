"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const LINKS = [
  { href: "/", label: "1. Anonymize" },
  { href: "/deanonymize", label: "2. De-anonymize" },
];

export function NavBar() {
  const path = usePathname();
  return (
    <header className="top">
      <span className="brand">SQL Anonymizer</span>
      <nav>
        {LINKS.map((l) => (
          <Link key={l.href} href={l.href} aria-current={path === l.href ? "page" : undefined}>
            {l.label}
          </Link>
        ))}
      </nav>
      <span className="note">Nothing leaves this server. Download the mapping JSON to keep a portable copy.</span>
    </header>
  );
}
