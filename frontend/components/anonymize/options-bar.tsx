"use client";

import { Layers, ListPlus, Settings2, Sparkles } from "lucide-react";
import type { AppConfig } from "@/lib/api";
import { Chip } from "../ui/chip";
import { Dropzone } from "../ui/dropzone";
import { TextInput } from "../ui/field";
import { Toggle } from "../ui/toggle";

export type AnonymizeOptionsState = {
  numbers: boolean;
  aliases: boolean;
  extraAllowlist: string;
  /** Continue the job's latest mapping (same placeholders). Only offered when the job has one. */
  continueMapping: boolean;
  extendFile: File | null;
  /** Upcoming: meaningful neutral names from the internal AI service. */
  semantics: boolean;
};

const SEMANTIC_HINT: Record<string, string> = {
  not_implemented: "Waiting for the internal AI naming service, not deployed yet.",
  disabled: "Not enabled on this server.",
  not_configured: "The internal AI naming service is not configured.",
};

export function OptionsBar({
  value,
  onChange,
  config,
  jobHasMapping,
}: {
  value: AnonymizeOptionsState;
  onChange: (v: AnonymizeOptionsState) => void;
  config: AppConfig | null;
  jobHasMapping: boolean;
}) {
  const set = (patch: Partial<AnonymizeOptionsState>) => onChange({ ...value, ...patch });
  const continuing = jobHasMapping && value.continueMapping && !value.extendFile;
  return (
    <details className="group rounded-xl border border-border bg-surface shadow-card [&_summary::-webkit-details-marker]:hidden">
      <summary className="flex cursor-pointer list-none items-center gap-3 px-4 py-2.5 text-sm">
        <Settings2 className="size-4 text-muted" aria-hidden />
        <span className="font-medium text-ink">Options</span>
        <span className="truncate text-xs text-muted">
          {value.numbers ? "Numbers anonymized" : "Numbers kept"} · {value.aliases ? "aliases anonymized" : "aliases kept"}
          {value.extraAllowlist.trim() && " · extra allowlist"}
          {continuing && " · keeping this job's placeholders"}
          {value.extendFile && " · extending an uploaded mapping"}
          {value.semantics && " · preserving semantic relationships"}
        </span>
        <span className="ml-auto text-xs text-accent group-open:hidden">Show</span>
        <span className="ml-auto hidden text-xs text-accent group-open:inline">Hide</span>
      </summary>
      <div className="grid gap-5 border-t border-border-soft px-4 py-4 md:grid-cols-3">
        <div className="space-y-3">
          <Toggle
            checked={value.numbers}
            onChange={(numbers) => set({ numbers })}
            label="Anonymize numeric literals"
            description="Numbers are kept by default; they rarely identify anything."
          />
          <Toggle
            checked={value.aliases}
            onChange={(aliases) => set({ aliases })}
            label="Anonymize table aliases"
            description="Turn off to keep short aliases such as o or c readable."
          />
          <SemanticToggle value={value.semantics} onChange={(semantics) => set({ semantics })} config={config} />
        </div>
        <div>
          <label htmlFor="extra_allowlist" className="flex items-center gap-2 text-sm font-medium text-ink">
            <ListPlus className="size-4 text-muted" aria-hidden />
            Extra allowlist
          </label>
          <TextInput
            id="extra_allowlist"
            className="mt-1.5"
            placeholder="Comma-separated names to keep as they are"
            value={value.extraAllowlist}
            onChange={(e) => set({ extraAllowlist: e.target.value })}
          />
          <p className="mt-1.5 text-xs text-muted">
            Always kept: <span className="font-mono">{config?.allowlist.join(", ") ?? "…"}</span>
          </p>
        </div>
        <div>
          <div className="flex items-center gap-2 text-sm font-medium text-ink">
            <Layers className="size-4 text-muted" aria-hidden />
            Placeholders
          </div>
          {jobHasMapping ? (
            <div className="mt-2">
              <Toggle
                checked={value.continueMapping}
                onChange={(continueMapping) => set({ continueMapping })}
                label="Keep this job's placeholders"
                description="Names already seen in this job keep their placeholder, so the AI sees consistent names across rounds."
              />
            </div>
          ) : (
            <p className="mt-0.5 text-xs text-muted">This job has no mapping yet: a new one is created.</p>
          )}
          <div className="mt-3">
            <Dropzone
              compact
              accept=".json"
              file={value.extendFile}
              onFile={(extendFile) => set({ extendFile })}
              label="Extend an uploaded mapping instead"
            />
          </div>
        </div>
      </div>
    </details>
  );
}

function SemanticToggle({
  value,
  onChange,
  config,
}: {
  value: boolean;
  onChange: (v: boolean) => void;
  config: AppConfig | null;
}) {
  const state = config?.semantic_naming;
  const available = state?.available ?? false;
  return (
    <Toggle
      checked={available && value}
      onChange={onChange}
      disabled={!available}
      label="Preserve semantic relationships"
      badge={
        !available && (
          <Chip tone="neutral" icon={Sparkles}>
            Coming soon
          </Chip>
        )
      }
      description={
        <>
          Give placeholders neutral but meaningful names (tbl_party, col_party_key) so the AI understands how tables relate.
          Identifier names are sent to the internal AI service, never the SQL or its values.
          {!available && state && <span className="mt-0.5 block italic">{SEMANTIC_HINT[state.reason] ?? ""}</span>}
        </>
      }
    />
  );
}
