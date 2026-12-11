import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { AnonymizeView } from "@/components/anonymize/anonymize-view";
import { ToastProvider } from "@/components/ui/toast";
import { editorValue, typeInEditor } from "./editor-helpers";
import { anonymizeResponse, CONFIG, job, mockFetch, SESSION, workItem, workItemDetail } from "./fixtures";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));

const DRAFT = workItemDetail("w-1", "Month-end report");
const WITH_MAPPING = workItemDetail("w-1", "Month-end report", {
  status: "anonymized", has_mapping: true, anonymize_runs: 1, runs: [job("run-1", "SELECT a FROM t")],
});

function setup(post: () => { status?: number; body: unknown }, detail: unknown = DRAFT) {
  const calls = mockFetch({
    "GET /api/config": () => ({ body: CONFIG }),
    "GET /api/work-items/w-1": () => ({ body: detail }),
    "GET /api/session": () => ({ body: SESSION }),
    "POST /api/anonymize": post,
  });
  render(
    <ToastProvider>
      <AnonymizeView jobId="w-1" />
    </ToastProvider>,
  );
  return calls;
}

afterEach(() => vi.unstubAllGlobals());

describe("AnonymizeView", () => {
  it("sends the script with the CSRF token and shows the anonymized SQL", async () => {
    const calls = setup(() => ({ body: anonymizeResponse() }));
    typeInEditor("T-SQL script", "SELECT c.CustomerName FROM dbo.Customers c");
    await userEvent.click(screen.getByRole("button", { name: "Anonymize" }));

    await screen.findByText("Leak check passed");
    expect(editorValue("Anonymized SQL")).toBe("SELECT a_0001.col_0001 FROM dbo.obj_0001 a_0001");
    const post = calls.find((c) => c.key === "POST /api/anonymize")!;
    expect((post.init!.headers as Record<string, string>)["X-CSRF-Token"]).toBe("tok-123");
    const form = post.init!.body as FormData;
    expect(form.get("sql")).toBe("SELECT c.CustomerName FROM dbo.Customers c");
    expect(form.get("anonymize_numbers")).toBe("false");
    expect(form.get("anonymize_aliases")).toBe("true");
    expect(post.init!.cache).toBe("no-store");
    expect(form.get("work_item_id")).toBe("w-1");
    expect(form.get("continue_mapping")).toBeNull(); // the job had no mapping yet
    // the job banner and the next step
    expect(screen.getAllByText("Month-end report").length).toBeGreaterThan(0);
    expect(screen.getByRole("link", { name: /Restore the AI's answer/ })).toHaveAttribute("href", "/deanonymize?job=w-1");
    expect(screen.getByRole("link", { name: ".sql" })).toHaveAttribute(
      "href",
      "/api/jobs/11111111-2222-3333-4444-555555555555/anonymized.sql",
    );
    expect(screen.getByRole("button", { name: "Copy with AI instructions" })).toBeEnabled();
    expect(screen.getByText(/Confidential: keep internal, never send to the AI/)).toBeInTheDocument();
    expect(await screen.findByText("Anonymized: no names left in the output")).toBeInTheDocument();
  });

  it("blocks copy and download when the leak check fails", async () => {
    setup(() => ({
      body: anonymizeResponse({
        leak_report: { ok: false, findings: [{ line: 1, col: 8, placeholder: "col_0001", original: "CustomerName", reason: "exact" }] },
        anonymized_sql: null,
        prompt_text: null,
      }),
    }));
    typeInEditor("T-SQL script", "SELECT 1");
    await userEvent.click(screen.getByRole("button", { name: "Anonymize" }));
    const panel = await screen.findByText("Leak check failed: output blocked");
    expect(within(panel.closest("[role=alert]") as HTMLElement).getByText("CustomerName")).toBeInTheDocument();
    expect(screen.queryByLabelText("Anonymized SQL")).toBeNull();
    expect(screen.queryByRole("button", { name: "Copy" })).toBeNull();
    expect(screen.queryByRole("link", { name: ".sql" })).toBeNull();
    expect(screen.getByRole("button", { name: "Copy with AI instructions" })).toBeDisabled();
    // the mapping (internal) can still be downloaded
    expect(screen.getByRole("link", { name: "Download mapping (.json)" })).toBeInTheDocument();
  });

  it("shows API errors with their position", async () => {
    setup(() => ({
      status: 400,
      body: { error: { code: "sql_lex_error", message: "Unterminated string literal (line 1, column 8)", line: 1, col: 8 } },
    }));
    typeInEditor("T-SQL script", "SELECT 'oops");
    await userEvent.click(screen.getByRole("button", { name: "Anonymize" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Unterminated string literal");
    expect(alert).toHaveTextContent("At line 1, column 8.");
    expect(within(alert).getByRole("button", { name: "Show in editor" })).toBeInTheDocument();
  });

  it("refuses to submit an empty script without calling the API", async () => {
    const calls = setup(() => ({ body: anonymizeResponse() }));
    await userEvent.click(screen.getByRole("button", { name: "Anonymize" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Paste a T-SQL script");
    expect(calls.some((c) => c.key === "POST /api/anonymize")).toBe(false);
  });

  it("sends an uploaded file, then shows the server-decoded text", async () => {
    const calls = setup(() => ({ body: anonymizeResponse({ encoding: "UTF-16 LE (BOM)", source_text: "SELECT Größe FROM t" }) }));
    await userEvent.upload(screen.getByLabelText("Upload a .sql or .txt file"), new File(["SELECT Gr?sse FROM t"], "q.sql"));
    await waitFor(() => expect(editorValue("T-SQL script")).toBe("SELECT Gr?sse FROM t")); // preview
    expect(screen.getByText(/q\.sql · 20 B · decoded on the server/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Anonymize" }));
    await screen.findByText("Input: UTF-16 LE (BOM)");
    const form = calls.find((c) => c.key === "POST /api/anonymize")!.init!.body as FormData;
    expect(form.get("sql_file")).toBeInstanceOf(File);
    expect(form.get("sql")).toBeNull();
    expect(editorValue("T-SQL script")).toBe("SELECT Größe FROM t");
  });

  it("an edit after choosing a file makes the edited text the source", async () => {
    const calls = setup(() => ({ body: anonymizeResponse() }));
    await userEvent.upload(screen.getByLabelText("Upload a .sql or .txt file"), new File(["SELECT 1"], "q.sql"));
    await waitFor(() => expect(editorValue("T-SQL script")).toBe("SELECT 1"));
    typeInEditor("T-SQL script", "SELECT 2");
    await userEvent.click(screen.getByRole("button", { name: "Anonymize" }));
    await screen.findByText("Leak check passed");
    const form = calls.find((c) => c.key === "POST /api/anonymize")!.init!.body as FormData;
    expect(form.get("sql")).toBe("SELECT 2");
    expect(form.get("sql_file")).toBeNull();
  });

  it("sends the options, and keeps the job's placeholders unless told otherwise", async () => {
    const calls = setup(() => ({ body: anonymizeResponse() }), WITH_MAPPING);
    await screen.findByText("Month-end report");
    await userEvent.click(screen.getByText("Options"));
    await userEvent.click(screen.getByRole("switch", { name: "Anonymize numeric literals" }));
    await userEvent.type(screen.getByLabelText("Extra allowlist"), "Common");
    expect(screen.getByRole("switch", { name: "Keep this job's placeholders" })).toHaveAttribute("aria-checked", "true");
    typeInEditor("T-SQL script", "SELECT 1");
    await userEvent.click(screen.getByRole("button", { name: "Anonymize" }));
    await screen.findByText("Leak check passed");
    let form = calls.filter((c) => c.key === "POST /api/anonymize").at(-1)!.init!.body as FormData;
    expect(form.get("anonymize_numbers")).toBe("true");
    expect(form.get("extra_allowlist")).toBe("Common");
    expect(form.get("continue_mapping")).toBe("true");

    await userEvent.click(screen.getByRole("switch", { name: "Keep this job's placeholders" }));
    await userEvent.click(screen.getByRole("button", { name: "Anonymize" }));
    await waitFor(() => expect(calls.filter((c) => c.key === "POST /api/anonymize")).toHaveLength(2));
    form = calls.filter((c) => c.key === "POST /api/anonymize").at(-1)!.init!.body as FormData;
    expect(form.get("continue_mapping")).toBe("false");
  });

  it("shows semantic naming as coming soon, and never sends it while unavailable", async () => {
    const calls = setup(() => ({ body: anonymizeResponse() }));
    await screen.findByText("Month-end report");
    await userEvent.click(screen.getByText("Options"));
    const toggle = screen.getByRole("switch", { name: "Preserve semantic relationships" });
    expect(toggle).toBeDisabled();
    expect(toggle).toHaveAttribute("aria-checked", "false");
    expect(screen.getByText("Coming soon")).toBeInTheDocument();
    expect(screen.getByText("Waiting for the internal AI naming service, not deployed yet.")).toBeInTheDocument();
    typeInEditor("T-SQL script", "SELECT 1");
    await userEvent.click(screen.getByRole("button", { name: "Anonymize" }));
    await screen.findByText("Leak check passed");
    const form = calls.find((c) => c.key === "POST /api/anonymize")!.init!.body as FormData;
    expect(form.get("preserve_semantics")).toBeNull();
  });

  it("asks which job first when none is selected", async () => {
    mockFetch({
      "GET /api/work-items": () => ({ body: { items: [workItem("w-1", "Month-end report"), workItem("w-2", null)], page: 1, pages: 1, total: 2 } }),
    });
    render(
      <ToastProvider>
        <AnonymizeView />
      </ToastProvider>,
    );
    expect(await screen.findByText("Which job is this for?")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Month-end report/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Untitled job/ })).toBeInTheDocument();
    expect(screen.queryByLabelText("T-SQL script")).toBeNull();
  });

  it("never writes SQL to browser storage or the console", async () => {
    const setItem = vi.spyOn(Storage.prototype, "setItem");
    const log = vi.spyOn(console, "log");
    const err = vi.spyOn(console, "error");
    setup(() => ({ body: anonymizeResponse() }));
    typeInEditor("T-SQL script", "SELECT Secret FROM t");
    await userEvent.click(screen.getByRole("button", { name: "Anonymize" }));
    await screen.findByText("Leak check passed");
    expect(setItem).not.toHaveBeenCalled();
    expect(log).not.toHaveBeenCalled();
    expect(err).not.toHaveBeenCalled();
    expect(document.cookie).toBe("");
  });
});
