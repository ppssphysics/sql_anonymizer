"use client";

import { FileUp, X, type LucideIcon } from "lucide-react";
import { useId, useRef, useState, type DragEvent } from "react";
import { cn } from "@/lib/cn";

/** Drag-and-drop or click-to-browse file input. One file at a time. */
export function Dropzone({
  accept,
  file,
  onFile,
  label,
  hint,
  icon: Icon = FileUp,
  compact = false,
  inputId,
}: {
  accept: string;
  file: File | null;
  onFile: (file: File | null) => void;
  label: string;
  hint?: string;
  icon?: LucideIcon;
  compact?: boolean;
  inputId?: string;
}) {
  const fallbackId = useId();
  const id = inputId ?? fallbackId;
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);

  function take(f: File | null) {
    onFile(f);
    if (input.current) input.current.value = "";
  }

  function onDrop(e: DragEvent) {
    e.preventDefault();
    setOver(false);
    take(e.dataTransfer.files?.[0] ?? null);
  }

  if (file) {
    return (
      <div className="flex items-center gap-2 rounded-lg border border-accent/30 bg-accent-soft px-3 py-2 text-sm">
        <Icon className="size-4 text-accent" aria-hidden />
        <span className="min-w-0 flex-1 truncate font-medium text-accent-strong" title={file.name}>
          {file.name}
        </span>
        <span className="font-numeric text-xs text-muted">{formatBytes(file.size)}</span>
        <button
          type="button"
          onClick={() => take(null)}
          aria-label={`Remove ${file.name}`}
          className="rounded p-0.5 text-muted hover:bg-surface hover:text-ink"
        >
          <X className="size-4" aria-hidden />
        </button>
      </div>
    );
  }

  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={onDrop}
      className={cn(
        "relative flex items-center gap-3 rounded-lg border border-dashed text-sm transition-colors",
        compact ? "px-3 py-2" : "flex-col justify-center px-4 py-5 text-center",
        over ? "border-accent bg-accent-soft" : "border-border-input bg-surface-muted hover:border-faint",
      )}
    >
      <Icon className={cn("text-faint", compact ? "size-4" : "size-5")} aria-hidden />
      <div className={compact ? "min-w-0 flex-1" : undefined}>
        <label htmlFor={id} className="cursor-pointer font-medium text-accent hover:text-accent-strong">
          {label}
        </label>
        <span className="text-muted"> or drop it here</span>
        {hint && <div className="mt-0.5 text-xs text-faint">{hint}</div>}
      </div>
      <input
        ref={input}
        id={id}
        type="file"
        accept={accept}
        className="visually-hidden"
        onChange={(e) => take(e.target.files?.[0] ?? null)}
      />
    </div>
  );
}

export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}
