"use client";

import { Check, Copy, type LucideIcon } from "lucide-react";
import { useState } from "react";
import { Button, type ButtonSize, type ButtonVariant } from "./button";
import { useToast } from "./toast";

/** Copies text to the clipboard. Falls back to the legacy copy command outside secure
 * contexts (plain HTTP on a non-loopback host), where navigator.clipboard is unavailable. */
export async function copyText(text: string): Promise<boolean> {
  if (navigator.clipboard && window.isSecureContext) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // fall through to the legacy path
    }
  }
  const area = document.createElement("textarea");
  area.value = text;
  area.className = "visually-hidden";
  area.setAttribute("readonly", "");
  document.body.appendChild(area);
  area.select();
  const ok = document.execCommand("copy");
  area.remove();
  return ok;
}

export function CopyButton({
  text,
  label,
  toastLabel = "Copied to clipboard",
  variant = "secondary",
  size = "md",
  icon = Copy,
  disabled = false,
}: {
  text: string;
  label: string;
  toastLabel?: string;
  variant?: ButtonVariant;
  size?: ButtonSize;
  icon?: LucideIcon;
  disabled?: boolean;
}) {
  const toast = useToast();
  const [copied, setCopied] = useState(false);

  async function onClick() {
    if (await copyText(text)) {
      setCopied(true);
      toast(toastLabel);
      setTimeout(() => setCopied(false), 1500);
    } else {
      toast("Copy failed: select the text and copy it manually", "danger");
    }
  }

  return (
    <Button variant={variant} size={size} icon={copied ? Check : icon} onClick={onClick} disabled={disabled}>
      {copied ? "Copied" : label}
    </Button>
  );
}
