"use client";

import { useEffect, useState, type FormEvent } from "react";
import { api, type AnonymizeResponse, type AppConfig, type JobSummary } from "@/lib/api";
import { AnonymizeResult } from "./AnonymizeResult";
import { ErrorBanner } from "./ErrorBanner";
import { JobSelect } from "./JobSelect";
import { SqlInput } from "./SqlInput";

export function AnonymizeView() {
  const [config, setConfig] = useState<AppConfig | null>(null);
  const [jobs, setJobs] = useState<JobSummary[]>([]);
  const [sql, setSql] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [fileKey, setFileKey] = useState(0);
  const [inputOpen, setInputOpen] = useState(true);
  const [numbers, setNumbers] = useState(false);
  const [aliases, setAliases] = useState(true);
  const [extraAllowlist, setExtraAllowlist] = useState("");
  const [extendJob, setExtendJob] = useState("");
  const [extendFile, setExtendFile] = useState<File | null>(null);
  const [extendKey, setExtendKey] = useState(0);
  const [result, setResult] = useState<AnonymizeResponse | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  const refreshJobs = () =>
    api.jobs("anonymize").then((l) => setJobs(l.items), () => setJobs([]));

  useEffect(() => {
    api.config().then(
      (c) => {
        setConfig(c);
        setNumbers(c.anonymize_numbers);
        setAliases(c.anonymize_aliases);
      },
      (e) => setError(e),
    );
    void refreshJobs();
  }, []);

  async function submit(ev: FormEvent) {
    ev.preventDefault();
    const form = new FormData();
    if (file) form.append("sql_file", file);
    else form.append("sql", sql);
    form.append("anonymize_numbers", String(numbers));
    form.append("anonymize_aliases", String(aliases));
    if (extraAllowlist.trim()) form.append("extra_allowlist", extraAllowlist);
    if (extendFile) form.append("extend_file", extendFile);
    else if (extendJob) form.append("extend_job", extendJob);

    setBusy(true);
    setError(null);
    try {
      const res = await api.anonymize(form);
      setResult(res);
      setSql(res.source_text); // the server-decoded text, also for uploads
      setFile(null);
      setFileKey((k) => k + 1);
      setInputOpen(false);
      void refreshJobs();
    } catch (e) {
      setError(e);
      setResult(null);
      setInputOpen(true);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <h1>Anonymize a T-SQL script</h1>
      <p className="muted">
        Comments are removed, then every object name, alias, variable and string literal is replaced by a placeholder.
        Paste the result into the AI, then use page 2 to restore the names.
      </p>
      <ErrorBanner error={error} />
      <form className="card" onSubmit={submit}>
        <SqlInput
          label="T-SQL script"
          placeholder="Paste your T-SQL here"
          value={sql}
          onValueChange={setSql}
          onFileChange={setFile}
          fileInputKey={fileKey}
          open={inputOpen}
          onOpenChange={setInputOpen}
        />
        <details>
          <summary>Options</summary>
          <div className="options">
            <label>
              <input type="checkbox" checked={numbers} onChange={(e) => setNumbers(e.target.checked)} /> Anonymize
              numeric literals
            </label>
            <label>
              <input type="checkbox" checked={aliases} onChange={(e) => setAliases(e.target.checked)} /> Anonymize
              table aliases
            </label>
            <label htmlFor="extra_allowlist">
              Extra allowlist (comma-separated names to keep as is; always kept: {config?.allowlist.join(", ")})
            </label>
            <input
              type="text"
              id="extra_allowlist"
              value={extraAllowlist}
              onChange={(e) => setExtraAllowlist(e.target.value)}
            />
            <fieldset>
              <legend>Extend an existing mapping (same placeholders across scripts)</legend>
              <JobSelect
                id="extend_job"
                jobs={jobs}
                value={extendJob}
                onChange={setExtendJob}
                emptyLabel="— none —"
                ariaLabel="Job to extend"
              />{" "}
              <span className="muted">or</span>{" "}
              <input
                key={extendKey}
                type="file"
                accept=".json"
                aria-label="Mapping JSON to extend"
                onChange={(e) => setExtendFile(e.target.files?.[0] ?? null)}
              />
              {extendFile && (
                <button
                  type="button"
                  onClick={() => {
                    setExtendFile(null);
                    setExtendKey((k) => k + 1);
                  }}
                >
                  Clear
                </button>
              )}
            </fieldset>
          </div>
        </details>
        <div className="form-actions">
          <button type="submit" className="primary" disabled={busy}>
            {busy ? "Anonymizing…" : "Anonymize"}
          </button>
        </div>
      </form>
      {result && <AnonymizeResult result={result} retentionDays={config?.retention_days ?? null} />}
    </>
  );
}
