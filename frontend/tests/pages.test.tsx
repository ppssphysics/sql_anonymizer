import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { AuditView } from "@/components/admin/audit-view";
import { RestoreView } from "@/components/restore/restore-view";
import { ToastProvider } from "@/components/ui/toast";
import { editorValue, typeInEditor } from "./editor-helpers";
import { deanonymizeResponse, job, mockFetch, SESSION, workItemDetail } from "./fixtures";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));

afterEach(() => vi.unstubAllGlobals());

const WITH_RUNS = workItemDetail("w-1", "Month-end report", {
  status: "anonymized",
  has_mapping: true,
  runs: [job("run-new", "SELECT a FROM t"), job("run-old", "SELECT b FROM u")],
});

function renderRestore(detail: unknown = WITH_RUNS, post = () => ({ body: deanonymizeResponse() as unknown })) {
  const calls = mockFetch({
    "GET /api/work-items/w-1": () => ({ body: detail }),
    "GET /api/session": () => ({ body: SESSION }),
    "POST /api/deanonymize": post,
  });
  render(
    <ToastProvider>
      <RestoreView jobId="w-1" />
    </ToastProvider>,
  );
  return calls;
}

describe("RestoreView", () => {
  it("uses the job's latest mapping and restores inside the job", async () => {
    const calls = renderRestore();
    const latest = await screen.findByRole("radio", { name: /SELECT a FROM t/ });
    await waitFor(() => expect(latest).toHaveAttribute("aria-checked", "true"));
    typeInEditor("SQL returned by the AI", "SELECT col_0001 FROM obj_0001");
    await userEvent.click(screen.getByRole("button", { name: "Restore names" }));
    await waitFor(() => expect(editorValue("Restored SQL")).toBe("SELECT CustomerName FROM Customers"));
    const form = calls.find((c) => c.key === "POST /api/deanonymize")!.init!.body as FormData;
    expect(form.get("work_item_id")).toBe("w-1");
    expect(form.get("mapping_job")).toBe("run-new");
  });

  it("can use an older mapping of the job", async () => {
    const calls = renderRestore();
    await userEvent.click(await screen.findByRole("radio", { name: /SELECT b FROM u/ }));
    typeInEditor("SQL returned by the AI", "SELECT 1");
    await userEvent.click(screen.getByRole("button", { name: "Restore names" }));
    await screen.findByRole("heading", { name: "Report" });
    const form = calls.find((c) => c.key === "POST /api/deanonymize")!.init!.body as FormData;
    expect(form.get("mapping_job")).toBe("run-old");
  });

  it("restores with an uploaded mapping JSON", async () => {
    const calls = renderRestore();
    await screen.findByRole("radio", { name: /SELECT a FROM t/ });
    await userEvent.click(screen.getByRole("radio", { name: "Upload JSON" }));
    await userEvent.upload(screen.getByLabelText("Choose the mapping JSON"), new File(["{}"], "mapping_x.json"));
    typeInEditor("SQL returned by the AI", "SELECT 1");
    await userEvent.click(screen.getByRole("button", { name: "Restore names" }));
    await screen.findByRole("heading", { name: "Report" });
    const form = calls.find((c) => c.key === "POST /api/deanonymize")!.init!.body as FormData;
    expect(form.get("mapping_file")).toBeInstanceOf(File);
    expect(form.get("mapping_job")).toBeNull();
    expect(form.get("work_item_id")).toBe("w-1");
  });

  it("a job without a stored mapping starts in upload mode", async () => {
    const calls = renderRestore(workItemDetail("w-1", "New job"));
    await waitFor(() => expect(screen.getByRole("radio", { name: "Upload JSON" })).toHaveAttribute("aria-checked", "true"));
    typeInEditor("SQL returned by the AI", "SELECT 1");
    await userEvent.click(screen.getByRole("button", { name: "Restore names" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Choose the mapping JSON file.");
    expect(calls.some((c) => c.key === "POST /api/deanonymize")).toBe(false);
  });

  it("underlines near misses in the AI's answer", async () => {
    renderRestore(WITH_RUNS, () => ({
      body: deanonymizeResponse({
        source_text: "SELECT col_001 FROM obj_0001",
        report: { ...deanonymizeResponse().report, near_misses: [{ line: 1, col: 8, text: "col_001" }] },
      }),
    }));
    await screen.findByRole("radio", { name: /SELECT a FROM t/ });
    typeInEditor("SQL returned by the AI", "SELECT col_001 FROM obj_0001");
    await userEvent.click(screen.getByRole("button", { name: "Restore names" }));
    await screen.findByText("1 near-miss placeholder: not restored");
    await waitFor(() => expect(document.body.querySelector(".cm-near-miss")?.textContent).toBe("col_001"));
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
    expect(within(table).getByText("col 2 · obj 1")).toBeInTheDocument();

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
