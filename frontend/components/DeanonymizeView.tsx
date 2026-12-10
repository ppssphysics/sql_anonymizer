"use client";

import { useEffect, useState, type FormEvent } from "react";
import { api, type DeanonymizeResponse, type JobSummary } from "@/lib/api";
import { DeanonymizeResult } from "./DeanonymizeResult";
import { ErrorBanner } from "./ErrorBanner";
import { JobSelect } from "./JobSelect";
import { SqlInput } from "./SqlInput";

export function DeanonymizeView({ initialJob = "" }: { initialJob?: string }) {
  const [jobs, setJobs] = useState<JobSummary[]>([]);
  const [sql, setSql] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [fileKey, setFileKey] = useState(0);
  const [inputOpen, setInputOpen] = useState(true);
  const [mappingJob, setMappingJob] = useState(initialJob);
  const [mappingFile, setMappingFile] = useState<File | null>(null);
  const [result, setResult] = useState<DeanonymizeResponse | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.jobs("anonymize").then(
      (l) => setJobs(l.items),
      () => setJobs([]),
    );
  }, []);

  async function submit(ev: FormEvent) {
    ev.preventDefault();
    const form = new FormData();
    if (file) form.append("sql_file", file);
    else form.append("sql", sql);
    if (mappingFile) form.append("mapping_file", mappingFile);
    else if (mappingJob) form.append("mapping_job", mappingJob);

    setBusy(true);
    setError(null);
    try {
      const res = await api.deanonymize(form);
      setResult(res);
      setSql(res.source_text);
      setFile(null);
      setFileKey((k) => k + 1);
      setInputOpen(false);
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
      <h1>De-anonymize the AI&apos;s answer</h1>
      <p className="muted">
        Paste the optimized SQL returned by the AI and choose the mapping it was anonymized with. Original names and
        values are put back.
      </p>
      <ErrorBanner error={error} />
      <form className="card" onSubmit={submit}>
        <SqlInput
          label="SQL returned by the AI"
          placeholder="Paste the AI's SQL here (placeholders such as tbl_0001)"
          value={sql}
          onValueChange={setSql}
          onFileChange={setFile}
          fileInputKey={fileKey}
          open={inputOpen}
          onOpenChange={setInputOpen}
        />
        <fieldset>
          <legend>Mapping</legend>
          <label htmlFor="mapping_job">From your jobs</label>
          <JobSelect
            id="mapping_job"
            jobs={jobs}
            value={mappingJob}
            onChange={setMappingJob}
            emptyLabel="— choose a job —"
          />
          <label htmlFor="mapping_file">…or upload the mapping JSON</label>
          <input
            type="file"
            id="mapping_file"
            accept=".json"
            onChange={(e) => setMappingFile(e.target.files?.[0] ?? null)}
          />
        </fieldset>
        <div className="form-actions">
          <button type="submit" className="primary" disabled={busy}>
            {busy ? "Restoring…" : "Restore names"}
          </button>
        </div>
      </form>
      {result && <DeanonymizeResult result={result} />}
    </>
  );
}
