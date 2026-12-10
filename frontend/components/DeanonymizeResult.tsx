import { downloads, type DeanonymizeResponse } from "@/lib/api";
import { Banner } from "./Banner";
import { CopyButton } from "./CopyButton";

export function DeanonymizeResult({ result }: { result: DeanonymizeResponse }) {
  const r = result.report;
  return (
    <section className="result two-col" aria-label="Restore result">
      <div>
        <h2>Restored SQL</h2>
        <textarea
          className="code"
          rows={22}
          readOnly
          spellCheck={false}
          aria-label="Restored SQL"
          value={result.restored_sql}
        />
        <div className="actions">
          <CopyButton text={result.restored_sql} label="Copy" primary />
          <a className="button" href={downloads.restored(result.job_id)}>
            Download .sql
          </a>
        </div>
        <p className="muted small">
          Input: {result.encoding} · {r.restored_count} placeholder occurrence(s) restored.
        </p>
      </div>
      <aside className="report" aria-label="Report">
        <h2>Report</h2>
        {r.near_misses.length > 0 && (
          <Banner kind="red">
            <strong>{r.near_misses.length} near-miss placeholder(s).</strong> The AI probably changed these names; they
            were NOT restored. Fix them before using the script.
            <ul>
              {r.near_misses.map((n, i) => (
                <li key={i}>
                  line {n.line}, col {n.col}: <code>{n.text}</code>
                </li>
              ))}
            </ul>
          </Banner>
        )}
        {r.warnings.map((w, i) => (
          <Banner kind="amber" key={i}>
            {w}
          </Banner>
        ))}
        {r.near_misses.length === 0 && r.warnings.length === 0 && (
          <Banner kind="green">No placeholder problems found.</Banner>
        )}

        <h3>New identifiers from the AI ({r.unknown_identifiers.length})</h3>
        {r.unknown_identifiers.length > 0 ? (
          <>
            <p className="muted small">Kept as written (new aliases, CTEs, temp tables…). Please review.</p>
            <p>
              {r.unknown_identifiers.map((u) => (
                <code key={u}>{u} </code>
              ))}
            </p>
          </>
        ) : (
          <p className="muted">None.</p>
        )}

        <h3>Comments added by the AI ({r.ai_comments.length})</h3>
        {r.ai_comments.length > 0 ? (
          <ul>
            {r.ai_comments.map((c, i) => (
              <li key={i}>
                line {c.line}: <code>{c.text}</code>
              </li>
            ))}
          </ul>
        ) : (
          <p className="muted">None.</p>
        )}

        <h3>Unused placeholders ({r.unused_placeholders.length})</h3>
        {r.unused_placeholders.length > 0 ? (
          <>
            <p className="muted small">
              In the mapping but not in the AI output (the AI may have removed redundant code).
            </p>
            <p>
              {r.unused_placeholders.map((u) => (
                <code key={u}>{u} </code>
              ))}
            </p>
          </>
        ) : (
          <p className="muted">None.</p>
        )}
      </aside>
    </section>
  );
}
