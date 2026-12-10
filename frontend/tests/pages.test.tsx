import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { AuditView } from "@/components/admin/audit-view";
import { HistoryView } from "@/components/history/history-view";
import { RestoreView } from "@/components/restore/restore-view";
import { ToastProvider } from "@/components/ui/toast";
import { editorValue, typeInEditor } from "./editor-helpers";
import { deanonymizeResponse, job, mockFetch, SESSION } from "./fixtures";

afterEach(() => vi.unstubAllGlobals());

const TWO_JOBS = { items: [job("job-new", "SELECT a FROM t"), job("job-old", "SELECT b FROM u")], page: 1, pages: 1 };

function renderRestore(initialJob = "", post = () => ({ body: deanonymizeResponse() as unknown })) {
  const calls = mockFetch({
    "GET /api/jobs": () => ({ body: TWO_JOBS }),
    "GET /api/session": () => ({ body: SESSION }),
    "POST /api/deanonymize": post,
  });
  render(
    <ToastProvider>
      <RestoreView initialJob={initialJob} />
    </ToastProvider>,
  );
  return calls;
}

describe("RestoreView", () => {
  it("preselects the most recent job and restores with it", async () => {
    const calls = renderRestore();
    const recent = await screen.findByRole("radio", { name: /SELECT a FROM t/ });
    await waitFor(() => expect(recent).toHaveAttribute("aria-checked", "true"));
    typeInEditor("SQL returned by the AI", "SELECT col_0001 FROM obj_0001");
    await userEvent.click(screen.getByRole("button", { name: "Restore names" }));
    await waitFor(() => expect(editorValue("Restored SQL")).toBe("SELECT CustomerName FROM Customers"));
    const form = calls.find((c) => c.key === "POST /api/deanonymize")!.init!.body as FormData;
    expect(form.get("mapping_job")).toBe("job-new");
    expect(screen.getByRole("link", { name: "Download .sql" })).toHaveAttribute(
      "href",
      "/api/jobs/99999999-2222-3333-4444-555555555555/restored.sql",
    );
  });

  it("keeps the job chosen in History", async () => {
    renderRestore("job-old");
    await waitFor(() => expect(screen.getByRole("radio", { name: /SELECT b FROM u/ })).toHaveAttribute("aria-checked", "true"));
    expect(screen.getByRole("radio", { name: /SELECT a FROM t/ })).toHaveAttribute("aria-checked", "false");
  });

  it("restores with an uploaded mapping JSON", async () => {
    const calls = renderRestore();
    await userEvent.click(screen.getByRole("radio", { name: "Upload JSON" }));
    await userEvent.upload(screen.getByLabelText("Choose the mapping JSON"), new File(["{}"], "mapping_x.json"));
    expect(screen.getByText("mapping_x.json")).toBeInTheDocument();
    typeInEditor("SQL returned by the AI", "SELECT 1");
    await userEvent.click(screen.getByRole("button", { name: "Restore names" }));
    await screen.findByRole("heading", { name: "Report" });
    const form = calls.find((c) => c.key === "POST /api/deanonymize")!.init!.body as FormData;
    expect(form.get("mapping_file")).toBeInstanceOf(File);
    expect(form.get("mapping_job")).toBeNull();
  });

  it("underlines near misses in the AI's answer", async () => {
    const container = document.body;
    renderRestore("", () => ({
      body: deanonymizeResponse({
        source_text: "SELECT col_001 FROM obj_0001",
        report: { ...deanonymizeResponse().report, near_misses: [{ line: 1, col: 8, text: "col_001" }] },
      }),
    }));
    typeInEditor("SQL returned by the AI", "SELECT col_001 FROM obj_0001");
    await userEvent.click(screen.getByRole("button", { name: "Restore names" }));
    await screen.findByText("1 near-miss placeholder: not restored");
    await waitFor(() => expect(container.querySelector(".cm-near-miss")?.textContent).toBe("col_001"));
  });

  it("asks for a mapping before calling the API", async () => {
    const calls = mockFetch({ "GET /api/jobs": () => ({ body: { items: [], page: 1, pages: 1 } }) });
    render(
      <ToastProvider>
        <RestoreView />
      </ToastProvider>,
    );
    expect(await screen.findByText("No stored mapping yet")).toBeInTheDocument();
    typeInEditor("SQL returned by the AI", "SELECT 1");
    await userEvent.click(screen.getByRole("button", { name: "Restore names" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Choose the job whose mapping to use.");
    expect(calls.some((c) => c.key === "POST /api/deanonymize")).toBe(false);
  });
});

describe("HistoryView", () => {
  it("lists jobs with the actions still available, and filters by kind", async () => {
    const calls = mockFetch({
      "GET /api/jobs": () => ({
        body: {
          items: [
            job("r-1", "SELECT x FROM y", { kind: "restore", has_mapping: false, has_anonymized_sql: false, has_restored_sql: true, report_counts: { restored: 4, near_misses: 1 } }),
            job("a-1", "SELECT a FROM t"),
            job("a-0", "SELECT old FROM t", { has_mapping: false, has_anonymized_sql: false, expires_at: "2020-01-01T00:00:00Z" }),
          ],
          page: 1,
          pages: 1,
        },
      }),
    });
    render(<HistoryView />);
    const row = (await screen.findByText("SELECT a FROM t")).closest("tr")!;
    expect(within(row).getByRole("link", { name: "Restore with this mapping" })).toHaveAttribute("href", "/deanonymize?job=a-1");
    expect(within(row).getByRole("link", { name: "Mapping" })).toHaveAttribute("href", "/api/jobs/a-1/mapping.json");
    expect(within(row).getByText("Leak check passed")).toBeInTheDocument();
    const restoreRow = screen.getByText("SELECT x FROM y").closest("tr")!;
    expect(within(restoreRow).getByRole("link", { name: "Restored SQL" })).toHaveAttribute("href", "/api/jobs/r-1/restored.sql");
    expect(within(restoreRow).getByText("1 near miss")).toBeInTheDocument();
    const oldRow = screen.getByText("SELECT old FROM t").closest("tr")!;
    expect(within(oldRow).getByText("Expired")).toBeInTheDocument();
    expect(within(oldRow).getByText("content not available")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("radio", { name: /Restored/ }));
    await waitFor(() => expect(calls.at(-1)!.key).toBe("GET /api/jobs"));
    expect(vi.mocked(fetch).mock.calls.at(-1)![0]).toContain("kind=restore");
  });

  it("invites to anonymize when there is nothing yet", async () => {
    mockFetch({ "GET /api/jobs": () => ({ body: { items: [], page: 1, pages: 1 } }) });
    render(<HistoryView />);
    expect(await screen.findByText("No jobs yet")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Anonymize a script" })).toHaveAttribute("href", "/");
  });
});

describe("AuditView", () => {
  it("shows readable events and sends the filters with an inclusive end date", async () => {
    const page = {
      items: [
        { id: 2, ts: "2026-12-10T12:00:00Z", username: "alice", action: "download_mapping", outcome: "ok", job_id: "11111111-2222-3333-4444-555555555555", ip: "10.0.0.5", details: { by_prefix: { col: 2, obj: 1 } } },
        { id: 1, ts: "2026-12-10T11:00:00Z", username: null, action: "login_failed", outcome: "denied", job_id: null, ip: "10.0.0.9", details: {} },
      ],
      page: 1,
      pages: 1,
      actions: ["login", "login_failed", "download_mapping"],
    };
    const calls = mockFetch({ "GET /api/admin/audit": () => ({ body: page }) });
    render(<AuditView />);
    const table = await screen.findByRole("table");
    await within(table).findByText("Downloaded mapping");
    expect(within(table).getByText("Failed login")).toBeInTheDocument();
    expect(within(table).getByText("11111111")).toBeInTheDocument();
    expect(within(table).getByText("col 2 · obj 1")).toBeInTheDocument();
    expect(within(table).getByText("denied")).toBeInTheDocument();

    await userEvent.type(screen.getByLabelText("User"), "alice");
    await userEvent.selectOptions(screen.getByLabelText("Action"), "login_failed");
    await userEvent.type(screen.getByLabelText("To"), "2026-12-10");
    await userEvent.click(screen.getByRole("button", { name: "Filter" }));
    await waitFor(() => expect(calls.length).toBeGreaterThan(1));
    const url = vi.mocked(fetch).mock.calls.at(-1)![0] as string;
    expect(url).toContain("user=alice");
    expect(url).toContain("action=login_failed");
    expect(url).toContain("to=2026-12-11");
  });
});
