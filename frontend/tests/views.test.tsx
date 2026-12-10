import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { AnonymizeView } from "@/components/AnonymizeView";
import { DeanonymizeView } from "@/components/DeanonymizeView";
import { anonymizeResponse, deanonymizeResponse, mockFetch } from "./fixtures";

const CONFIG = {
  allowlist: ["dbo", "sys"],
  anonymize_numbers: false,
  anonymize_aliases: true,
  max_upload_bytes: 10485760,
  ai_instructions: "You are optimizing...",
  store_mappings: false,
  retention_days: null,
};
const SESSION = { authenticated: false, user: null, csrf_token: "tok-123" };
const JOBS = { items: [], page: 1, pages: 1 };

function job(id: string, label: string, overrides: Record<string, unknown> = {}) {
  return {
    job_id: id, kind: "anonymize", created_at: "2026-12-10T12:00:00Z", expires_at: "2027-01-09T12:00:00Z",
    label, leak_ok: true, original_chars: 20, output_chars: 25, placeholder_counts: { col: 1, obj: 1 },
    report_counts: null, parent_job_id: null, has_mapping: true, has_anonymized_sql: true, has_restored_sql: false,
    ...overrides,
  };
}

afterEach(() => vi.unstubAllGlobals());

describe("AnonymizeView", () => {
  it("sends the script with the CSRF token, then collapses the input and shows the result", async () => {
    const calls = mockFetch({
      "GET /api/config": () => ({ body: CONFIG }),
      "GET /api/jobs": () => ({ body: JOBS }),
      "GET /api/session": () => ({ body: SESSION }),
      "POST /api/anonymize": () => ({ body: anonymizeResponse({ source_text: "SELECT c.CustomerName FROM dbo.Customers c" }) }),
    });
    const { container } = render(<AnonymizeView />);
    await userEvent.type(screen.getByLabelText("T-SQL script"), "SELECT c.CustomerName FROM dbo.Customers c");
    await userEvent.click(screen.getByRole("button", { name: "Anonymize" }));

    expect(await screen.findByLabelText("Anonymized SQL")).toHaveValue("SELECT a_0001.col_0001 FROM dbo.obj_0001 a_0001");
    const post = calls.find((c) => c.key === "POST /api/anonymize")!;
    expect((post.init!.headers as Record<string, string>)["X-CSRF-Token"]).toBe("tok-123");
    const form = post.init!.body as FormData;
    expect(form.get("sql")).toBe("SELECT c.CustomerName FROM dbo.Customers c");
    expect(form.get("anonymize_numbers")).toBe("false");
    expect(form.get("anonymize_aliases")).toBe("true");
    expect(post.init!.cache).toBe("no-store");
    expect(container.querySelector("details.sql-input")!.hasAttribute("open")).toBe(false);
    expect(screen.getByText("(1 line)")).toBeInTheDocument();
  });

  it("shows API errors with their position and keeps the input open", async () => {
    mockFetch({
      "GET /api/config": () => ({ body: CONFIG }),
      "GET /api/jobs": () => ({ body: JOBS }),
      "GET /api/session": () => ({ body: SESSION }),
      "POST /api/anonymize": () => ({
        status: 400,
        body: { error: { code: "sql_lex_error", message: "Unterminated string literal (line 1, column 8)", line: 1, col: 8 } },
      }),
    });
    const { container } = render(<AnonymizeView />);
    await userEvent.type(screen.getByLabelText("T-SQL script"), "SELECT 'oops");
    await userEvent.click(screen.getByRole("button", { name: "Anonymize" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Unterminated string literal");
    expect(screen.getByRole("alert")).toHaveTextContent("at line 1, column 8");
    expect(container.querySelector("details.sql-input")!.hasAttribute("open")).toBe(true);
  });

  it("sends an uploaded file instead of the text, and shows the server-decoded text afterwards", async () => {
    const calls = mockFetch({
      "GET /api/config": () => ({ body: CONFIG }),
      "GET /api/jobs": () => ({ body: JOBS }),
      "GET /api/session": () => ({ body: SESSION }),
      "POST /api/anonymize": () => ({ body: anonymizeResponse({ encoding: "UTF-16 LE (BOM)", source_text: "SELECT Größe FROM t" }) }),
    });
    render(<AnonymizeView />);
    const file = new File(["SELECT Gr?sse FROM t"], "q.sql");
    await userEvent.upload(screen.getByLabelText(/upload a file/), file);
    await userEvent.click(screen.getByRole("button", { name: "Anonymize" }));
    await screen.findByText(/UTF-16 LE \(BOM\)/);
    const form = calls.find((c) => c.key === "POST /api/anonymize")!.init!.body as FormData;
    expect(form.get("sql_file")).toBeInstanceOf(File);
    expect(form.get("sql")).toBeNull();
    expect(screen.getByLabelText("T-SQL script")).toHaveValue("SELECT Größe FROM t");
  });

  it("never writes SQL to browser storage or the console", async () => {
    const setItem = vi.spyOn(Storage.prototype, "setItem");
    const log = vi.spyOn(console, "log");
    const err = vi.spyOn(console, "error");
    mockFetch({
      "GET /api/config": () => ({ body: CONFIG }),
      "GET /api/jobs": () => ({ body: JOBS }),
      "GET /api/session": () => ({ body: SESSION }),
      "POST /api/anonymize": () => ({ body: anonymizeResponse() }),
    });
    render(<AnonymizeView />);
    await userEvent.type(screen.getByLabelText("T-SQL script"), "SELECT Secret FROM t");
    await userEvent.click(screen.getByRole("button", { name: "Anonymize" }));
    await screen.findByLabelText("Anonymized SQL");
    expect(setItem).not.toHaveBeenCalled();
    expect(log).not.toHaveBeenCalled();
    expect(err).not.toHaveBeenCalled();
    expect(document.cookie).toBe("");
  });
});

describe("DeanonymizeView", () => {
  it("preselects the job passed from the history page", async () => {
    mockFetch({
      "GET /api/jobs": () => ({ body: { items: [job("job-1", "SELECT a FROM t"), job("job-2", "SELECT b FROM u")], page: 1, pages: 1 } }),
      "GET /api/session": () => ({ body: SESSION }),
    });
    render(<DeanonymizeView initialJob="job-2" />);
    await waitFor(() => expect(screen.getByLabelText("From your jobs")).toHaveValue("job-2"));
  });

  it("uses the chosen session job as mapping source", async () => {
    const calls = mockFetch({
      "GET /api/jobs": () => ({
        body: {
          items: [job("job-1", "SELECT a FROM t")],
          page: 1,
          pages: 1,
        },
      }),
      "GET /api/session": () => ({ body: SESSION }),
      "POST /api/deanonymize": () => ({ body: deanonymizeResponse() }),
    });
    render(<DeanonymizeView />);
    await waitFor(() => expect(screen.getByRole("option", { name: /SELECT a FROM t/ })).toBeInTheDocument());
    await userEvent.selectOptions(screen.getByLabelText("From your jobs"), "job-1");
    await userEvent.type(screen.getByLabelText("SQL returned by the AI"), "SELECT col_0001 FROM obj_0001");
    await userEvent.click(screen.getByRole("button", { name: "Restore names" }));
    expect(await screen.findByLabelText("Restored SQL")).toHaveValue("SELECT CustomerName FROM Customers");
    const form = calls.find((c) => c.key === "POST /api/deanonymize")!.init!.body as FormData;
    expect(form.get("mapping_job")).toBe("job-1");
  });
});

describe("HistoryView", () => {
  it("lists jobs with the actions that are still available", async () => {
    const { HistoryView } = await import("@/components/HistoryView");
    mockFetch({
      "GET /api/jobs": () => ({
        body: {
          items: [
            job("r-1", "SELECT x FROM y", { kind: "restore", has_mapping: false, has_anonymized_sql: false, has_restored_sql: true, report_counts: { restored: 4, near_misses: 1 } }),
            job("a-1", "SELECT a FROM t"),
            job("a-0", "SELECT old FROM t", { has_mapping: false, has_anonymized_sql: false }),
          ],
          page: 1,
          pages: 1,
        },
      }),
    });
    render(<HistoryView />);
    expect(await screen.findByText("SELECT a FROM t")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Restore with this mapping" })).toHaveAttribute("href", "/deanonymize?job=a-1");
    expect(screen.getByRole("link", { name: "Mapping" })).toHaveAttribute("href", "/api/jobs/a-1/mapping.json");
    expect(screen.getByRole("link", { name: "Restored SQL" })).toHaveAttribute("href", "/api/jobs/r-1/restored.sql");
    expect(screen.getByText("1 near miss(es)")).toBeInTheDocument();
    expect(screen.getByText("content not available")).toBeInTheDocument();
  });
});

describe("AuditView", () => {
  it("shows events and sends the filters, with an inclusive end date", async () => {
    const { AuditView } = await import("@/components/AuditView");
    const page = {
      items: [
        { id: 2, ts: "2026-12-10T12:00:00Z", username: "alice", action: "download_mapping", outcome: "ok", job_id: "11111111-2222-3333-4444-555555555555", ip: "10.0.0.5", details: {} },
        { id: 1, ts: "2026-12-10T11:00:00Z", username: null, action: "login_failed", outcome: "denied", job_id: null, ip: "10.0.0.9", details: { error_code: "x" } },
      ],
      page: 1,
      pages: 1,
      actions: ["login", "login_failed", "download_mapping"],
    };
    const calls = mockFetch({ "GET /api/admin/audit": () => ({ body: page }) });
    render(<AuditView />);
    expect(await screen.findByText("download_mapping", { selector: "code" })).toBeInTheDocument();
    expect(screen.getByText("11111111")).toBeInTheDocument();
    expect(screen.getByText("error_code=x")).toBeInTheDocument();

    await userEvent.type(screen.getByLabelText("User"), "alice");
    await userEvent.selectOptions(screen.getByLabelText(/Action/), "login_failed");
    await userEvent.type(screen.getByLabelText("To"), "2026-12-10");
    await userEvent.click(screen.getByRole("button", { name: "Filter" }));
    await waitFor(() => expect(calls.length).toBeGreaterThan(1));
    const fetched = (vi.mocked(fetch).mock.calls.at(-1)![0] as string);
    expect(fetched).toContain("user=alice");
    expect(fetched).toContain("action=login_failed");
    expect(fetched).toContain("to=2026-12-11");
  });
});
