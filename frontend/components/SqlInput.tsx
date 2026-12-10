"use client";

import type { ChangeEvent } from "react";

type Props = {
  label: string;
  placeholder: string;
  value: string;
  onValueChange: (text: string) => void;
  onFileChange: (file: File | null) => void;
  /** Change this to clear the file picker (e.g. after a result is shown). */
  fileInputKey: number;
  open: boolean;
  onOpenChange: (open: boolean) => void;
};

export function lineCount(text: string): number {
  if (text === "") return 0;
  const lines = text.split(/\r\n|\r|\n/).length;
  return /(\r\n|\r|\n)$/.test(text) ? lines - 1 : lines;
}

/** Collapsible script box with a file picker. Choosing a file previews it in the box; the server
 * still decodes the file itself (UTF-16 / Windows-1252 detection) and returns the decoded text. */
export function SqlInput(props: Props) {
  const n = lineCount(props.value);

  function onFile(ev: ChangeEvent<HTMLInputElement>) {
    const file = ev.target.files?.[0] ?? null;
    props.onFileChange(file);
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") props.onValueChange(reader.result);
    };
    reader.readAsText(file); // honours a UTF-8 / UTF-16 byte-order mark
  }

  return (
    <details
      className="sql-input"
      open={props.open}
      onToggle={(e) => props.onOpenChange((e.currentTarget as HTMLDetailsElement).open)}
    >
      <summary>
        {props.label}
        {n > 0 && (
          <>
            {" "}
            <span className="muted small">
              ({n} line{n === 1 ? "" : "s"})
            </span>
          </>
        )}
      </summary>
      <textarea
        id="sql"
        name="sql"
        rows={14}
        spellCheck={false}
        aria-label={props.label}
        placeholder={props.placeholder}
        value={props.value}
        onChange={(e) => props.onValueChange(e.target.value)}
      />
      <div className="row">
        <label htmlFor="sql_file">…or upload a file (.sql, .txt; UTF-8, UTF-16 or Windows-1252):</label>
        <input key={props.fileInputKey} type="file" id="sql_file" accept=".sql,.txt" onChange={onFile} />
      </div>
    </details>
  );
}
