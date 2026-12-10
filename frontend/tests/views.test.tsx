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
  it("uses the chosen session job as mapping source", async () => {
    const calls = mockFetch({
      "GET /api/jobs": () => ({
        body: {
          items: [{ job_id: "job-1", kind: "anonymize", created_at: "2026-12-10T12:00:00Z", label: "SELECT a FROM t", leak_ok: true, has_mapping: true, has_anonymized_sql: true }],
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
