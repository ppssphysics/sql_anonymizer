"use client";

import { useState } from "react";

type Props = { text: string; label: string; primary?: boolean };

/** Copies `text` to the clipboard. Falls back to the legacy copy command outside secure contexts
 * (plain HTTP on a non-loopback host), where navigator.clipboard is unavailable. */
export function CopyButton({ text, label, primary = false }: Props) {
  const [copied, setCopied] = useState(false);

  async function copy() {
    let ok = false;
    if (navigator.clipboard && window.isSecureContext) {
      try {
        await navigator.clipboard.writeText(text);
        ok = true;
      } catch {
        ok = false;
      }
    }
    if (!ok) {
      const area = document.createElement("textarea");
      area.value = text;
      area.className = "visually-hidden";
      area.setAttribute("readonly", "");
      document.body.appendChild(area);
      area.select();
      ok = document.execCommand("copy");
      area.remove();
    }
    if (ok) {
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    }
  }

  return (
    <button type="button" className={primary ? "primary" : undefined} onClick={copy}>
      {copied ? "Copied" : label}
    </button>
  );
}
