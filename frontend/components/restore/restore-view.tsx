"use client";

import { Bot, Download, Eraser, RotateCcw, ScanSearch, Upload } from "lucide-react";
import { useEffect, useRef, useState, type DragEvent } from "react";
import { api, downloads, workItems, type DeanonymizeResponse, type WorkItemDetail } from "@/lib/api";
import { cn } from "@/lib/cn";
import { count } from "@/lib/format";
import { JobBanner } from "../jobs/job-banner";
import { JobPicker } from "../jobs/job-picker";
import { PageHeader } from "../shell/page-header";
import { WorkflowSteps } from "../shell/workflow-steps";
import { SqlEditor, type EditorMark, type SqlEditorHandle } from "../sql/sql-editor";
import { Button, ButtonLink } from "../ui/button";
import { Card, CardHeader } from "../ui/card";
import { Kbd } from "../ui/chip";
import { CopyButton } from "../ui/copy-button";
import { formatBytes } from "../ui/dropzone";
import { EmptyState } from "../ui/empty-state";
import { ErrorAlert } from "../ui/error-alert";
import { useToast } from "../ui/toast";
import { MappingSource, type MappingSourceMode } from "./mapping-source";
import { ReportPanel } from "./report-panel";

const EDITOR_HEIGHT = "h-[clamp(300px,52vh,560px)]";

const DESCRIPTION =
  "Paste the optimized SQL your AI returned. Placeholders are replaced by the original names and values, and anything suspicious is reported.";

export function RestoreView({ jobId = "" }: { jobId?: string }) {
  if (!jobId) {
    return (
      <>
        <PageHeader title="Restore the real names" description={DESCRIPTION} aside={<WorkflowSteps current={3} />} />
        <JobPicker step="restore" />
      </>
    );
  }
  return <RestoreWorkspace jobId={jobId} />;
}

function RestoreWorkspace({ jobId }: { jobId: string }) {
  const toast = useToast();
  const [job, setJob] = useState<WorkItemDetail | null>(null);
  const [mode, setMode] = useState<MappingSourceMode>("job");
  const [runId, setRunId] = useState("");
  const [mappingFile, setMappingFile] = useState<File | null>(null);
  const [sql, setSql] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<DeanonymizeResponse | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [dragging, setDragging] = useState(false);
  const answer = useRef<SqlEditorHandle>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    workItems.get(jobId).then((j) => {
      setJob(j);
      const latest = j.runs.find((r) => r.kind === "anonymize" && r.has_mapping);
      if (latest) setRunId((cur) => cur || latest.job_id);
      else setMode("file"); // nothing stored in this job: upload the JSON
    }, setError);
  }, [jobId]);

  const mappingRuns = (job?.runs ?? []).filter((r) => r.kind === "anonymize" && r.has_mapping);

  function takeFile(f: File | null) {
    setFile(f);
    if (fileInput.current) fileInput.current.value = "";
    if (!f) return;
    const reader = new FileReader();
    reader.onload = () => typeof reader.result === "string" && setSql(reader.result);
    reader.readAsText(f);
  }

  function onEdit(text: string) {
    setSql(text);
    if (file) setFile(null);
    if (result) setResult(null); // positions in the report no longer match the text
  }

  async function submit() {
    if (busy) return;
    if (!file && !sql.trim()) {
      setError(new Error("Paste the SQL returned by your AI first."));
      return;
    }
    if (mode === "job" ? !runId : !mappingFile) {
      setError(new Error(mode === "job" ? "This job has no stored mapping: upload the mapping JSON." : "Choose the mapping JSON file."));
      return;
    }
    const form = new FormData();
    if (file) form.append("sql_file", file);
    else form.append("sql", sql);
    form.append("work_item_id", jobId);
    if (mode === "file" && mappingFile) form.append("mapping_file", mappingFile);
    else form.append("mapping_job", runId);

    setBusy(true);
    setError(null);
    try {
      const res = await api.deanonymize(form);
      setResult(res);
      setSql(res.source_text);
      setFile(null);
      void workItems.get(jobId).then(setJob, () => {});
      toast(
        res.report.near_misses.length
          ? `Restored, but ${res.report.near_misses.length} placeholder(s) need attention`
          : "Real names restored",
        res.report.near_misses.length ? "danger" : "ok",
      );
    } catch (e) {
      setError(e);
      setResult(null);
    } finally {
      setBusy(false);
    }
  }

  function onDrop(e: DragEvent) {
    e.preventDefault();
    setDragging(false);
    const f = e.dataTransfer.files?.[0];
    if (!f) return;
    if (f.name.toLowerCase().endsWith(".json")) {
      setMode("file");
      setMappingFile(f);
    } else takeFile(f);
  }

  const marks: EditorMark[] =
    result?.report.near_misses.map((n) => ({ line: n.line, col: n.col, length: n.text.length })) ?? [];
  const lines = sql ? sql.split(/\r\n|\r|\n/).length : 0;

  return (
    <>
      <PageHeader title="Restore the real names" description={DESCRIPTION} aside={<WorkflowSteps current={3} />} />
      <div className="space-y-4">
        {job && <JobBanner job={job} switchHref="/deanonymize" />}
        <MappingSource
          mode={mode}
          onMode={setMode}
          runs={mappingRuns}
          runId={runId}
          onRun={setRunId}
          file={mappingFile}
          onFile={setMappingFile}
        />
        <ErrorAlert error={error} onReveal={(l, c) => answer.current?.reveal(l, c, 1)} />

        <div className="grid gap-4 lg:grid-cols-2">
          <Card
            className={cn("flex flex-col overflow-hidden", dragging && "ring-2 ring-accent")}
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={onDrop}
          >
            <CardHeader
              icon={Bot}
              title="Your AI's answer"
              description={
                file
                  ? `${file.name} · ${formatBytes(file.size)}`
                  : lines
                    ? `${count(lines)} lines · placeholders highlighted`
                    : "Paste the SQL, or drop the file here"
              }
              actions={
                <>
                  <input
                    ref={fileInput}
                    id="sql_file"
                    type="file"
                    accept=".sql,.txt"
                    aria-label="Upload the AI's SQL as a file"
                    className="visually-hidden"
                    onChange={(e) => takeFile(e.target.files?.[0] ?? null)}
                  />
                  <Button size="sm" icon={Upload} onClick={() => fileInput.current?.click()}>
                    Upload
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    icon={Eraser}
                    disabled={!sql && !file}
                    onClick={() => {
                      takeFile(null);
                      setSql("");
                      setResult(null);
                      setError(null);
                    }}
                  >
                    Clear
                  </Button>
                </>
              }
            />
            <div className={EDITOR_HEIGHT}>
              <SqlEditor
                ref={answer}
                label="SQL returned by the AI"
                value={sql}
                onChange={onEdit}
                onSubmit={submit}
                highlightPlaceholders
                marks={marks}
                placeholder={"-- Paste the SQL returned by your AI\nSELECT a_0001.col_0001 FROM dbo.obj_0001 a_0001 ..."}
              />
            </div>
            <div className="flex items-center gap-3 border-t border-border-soft bg-surface-muted px-4 py-3">
              <span className="ml-auto hidden items-center gap-1 text-xs text-muted sm:inline-flex">
                <Kbd>Ctrl</Kbd>/<Kbd>⌘</Kbd>+<Kbd>Enter</Kbd>
              </span>
              <Button variant="primary" size="lg" icon={RotateCcw} loading={busy} onClick={submit}>
                {busy ? "Restoring…" : "Restore names"}
              </Button>
            </div>
          </Card>

          <Card className="flex flex-col overflow-hidden">
            <CardHeader
              icon={ScanSearch}
              title="Restored SQL"
              description={result ? `${count(result.report.restored_count)} placeholders replaced` : "Ready to run on your server."}
              actions={
                result ? (
                  <>
                    <CopyButton size="sm" variant="primary" text={result.restored_sql} label="Copy" />
                    <ButtonLink
                      size="sm"
                      icon={Download}
                      href={downloads.restored(result.job_id)}
                      onClick={() => toast("Download started", "info")}
                    >
                      Download .sql
                    </ButtonLink>
                  </>
                ) : undefined
              }
            />
            <div className={EDITOR_HEIGHT}>
              {result ? (
                <SqlEditor label="Restored SQL" value={result.restored_sql} readOnly />
              ) : (
                <EmptyState icon={ScanSearch} title="The restored SQL appears here" className="h-full">
                  With your real table, column and variable names, and your original string values.
                </EmptyState>
              )}
            </div>
          </Card>
        </div>

        {result && (
          <ReportPanel report={result.report} onReveal={(line, col, length) => answer.current?.reveal(line, col, length)} />
        )}
      </div>
    </>
  );
}
