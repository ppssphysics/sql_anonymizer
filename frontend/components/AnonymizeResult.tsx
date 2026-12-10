import { downloads, type AnonymizeResponse } from "@/lib/api";
import { Banner } from "./Banner";
import { CopyButton } from "./CopyButton";

type Props = {
  result: AnonymizeResponse;
  /** Days the mapping is kept on the server, or null when it is kept in memory only. */
  retentionDays?: number | null;
};

export function AnonymizeResult({ result, retentionDays = null }: Props) {
  const { leak_report: leak, stats } = result;
  return (
    <section className="result" aria-label="Anonymization result">
      <p className="muted">
        Input: {result.encoding} · {stats.original_chars} characters, {stats.stripped_chars} after comment removal.
      </p>

      {leak.ok ? (
        <Banner kind="green">Leak check passed: no original name or value was found in the anonymized SQL.</Banner>
      ) : (
        <Banner kind="red">
          <strong>Leak check FAILED.</strong> Copy and download are blocked. Matches found:
          <table>
            <thead>
              <tr>
                <th>Line</th>
                <th>Column</th>
                <th>Original</th>
                <th>Placeholder</th>
                <th>Match</th>
              </tr>
            </thead>
            <tbody>
              {leak.findings.map((f, i) => (
                <tr key={i}>
                  <td>{f.line}</td>
                  <td>{f.col}</td>
                  <td>
                    <code>{f.original}</code>
                  </td>
                  <td>
                    <code>{f.placeholder}</code>
                  </td>
                  <td>{f.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Banner>
      )}

      {result.warnings.map((w, i) => (
        <Banner kind="amber" key={i}>
          {w}
        </Banner>
      ))}

      {leak.ok && result.anonymized_sql !== null && (
        <>
          <h2>Anonymized SQL</h2>
          <textarea
            className="code"
            rows={16}
            readOnly
            spellCheck={false}
            aria-label="Anonymized SQL"
            value={result.anonymized_sql}
          />
          <div className="actions">
            <CopyButton text={result.anonymized_sql} label="Copy" />
            {result.prompt_text !== null && (
              <CopyButton text={result.prompt_text} label="Copy with AI instructions" primary />
            )}
            <a className="button" href={downloads.anonymized(result.job_id)}>
              Download .sql
            </a>
          </div>
          <p className="muted small">
            Dynamic SQL inside string literals (e.g. <code>sp_executesql N&apos;…&apos;</code>) is replaced as a single
            string placeholder.
          </p>
        </>
      )}

      <h2>Mapping</h2>
      <div className="confidential">
        <strong>Confidential: keep internal, never send to the AI.</strong> It contains the real names and values.{" "}
        {retentionDays !== null
          ? `It is stored encrypted on this server for ${retentionDays} days (see History).`
          : "It is kept in this server's memory only and is lost when the server restarts."}{" "}
        <a className="button" href={downloads.mapping(result.job_id)}>
          Download mapping (.json)
        </a>
      </div>

      <h2>Statistics</h2>
      <table className="stats">
        <thead>
          <tr>
            <th>Placeholder prefix</th>
            <th>Count</th>
          </tr>
        </thead>
        <tbody>
          {Object.entries(stats.placeholders_by_prefix).map(([prefix, n]) => (
            <tr key={prefix}>
              <td>
                <code>{prefix}_</code>
              </td>
              <td>{n}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <details>
        <summary>Kept words — please review ({result.kept_words.length})</summary>
        <p className="muted small">
          These words were left unchanged as keywords, built-ins, types, hints or allowlisted/system names. If one of
          them is really one of your table or column names, put it in brackets in your script (e.g.{" "}
          <code>[Status]</code>) and anonymize again: bracketed names are always anonymized.
        </p>
        <table>
          <thead>
            <tr>
              <th>Word</th>
              <th>Reason</th>
              <th>Count</th>
            </tr>
          </thead>
          <tbody>
            {result.kept_words.map((k) => (
              <tr key={k.word}>
                <td>
                  <code>{k.word}</code>
                </td>
                <td>{k.reason}</td>
                <td>{k.count}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>

      <details>
        <summary>Mapping table ({result.mapping_entries.length} entries)</summary>
        <table>
          <thead>
            <tr>
              <th>Placeholder</th>
              <th>Original</th>
              <th>Kinds</th>
              <th>Occurrences</th>
            </tr>
          </thead>
          <tbody>
            {result.mapping_entries.map((e) => (
              <tr key={e.placeholder}>
                <td>
                  <code>{e.placeholder}</code>
                </td>
                <td>
                  <code>{e.original_token}</code>
                </td>
                <td>{e.kinds.join(", ")}</td>
                <td>{e.occurrences}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </section>
  );
}
