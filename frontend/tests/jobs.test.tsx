import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { JobView } from "@/components/jobs/job-view";
import { MyListView } from "@/components/jobs/my-list-view";
import { ToastProvider } from "@/components/ui/toast";
import { job, mockFetch, workItem, workItemDetail } from "./fixtures";

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));

afterEach(() => {
  vi.unstubAllGlobals();
  push.mockReset();
});

const LIST = {
  items: [
    workItem("w-review", "Month-end report", { status: "needs_review", reference: "INC-1", target: "SalesDB on PRD", anonymize_runs: 1, restore_runs: 2, has_mapping: true, latest_anonymize: job("run-1", "SELECT 1") }),
    workItem("w-draft", "Document HR", { purpose: "documentation" }),
    workItem("w-anon", null, { status: "anonymized", anonymize_runs: 1, has_mapping: true, latest_anonymize: job("run-2", "SELECT 2") }),
  ],
  page: 1,
  pages: 1,
  total: 3,
};

function renderList(list: unknown = LIST) {
  const calls = mockFetch({
    "GET /api/work-items": () => ({ body: list }),
    "GET /api/session": () => ({ body: { authenticated: true, user: null, csrf_token: "tok" } }),
    "POST /api/work-items": () => ({ status: 201, body: workItemDetail("w-new", "New thing") }),
  });
  render(
    <ToastProvider>
      <MyListView />
    </ToastProvider>,
  );
  return calls;
}

const rowOf = async (text: string) => (await screen.findByText(text)).closest("tr")!;

describe("MyListView", () => {
  it("lists jobs with their details, status and a next step that fits", async () => {
    renderList();
    const review = await rowOf("Month-end report");
    expect(within(review).getByText("INC-1")).toBeInTheDocument();
    expect(within(review).getByText("SalesDB on PRD")).toBeInTheDocument();
    expect(within(review).getByText("Needs review")).toBeInTheDocument();
    expect(within(review).getByText("2 restores")).toBeInTheDocument();
    expect(within(review).getByRole("link", { name: "Review" })).toHaveAttribute("href", "/jobs/w-review");
    expect(within(review).getByRole("link", { name: "Mapping" })).toHaveAttribute("href", "/api/jobs/run-1/mapping.json");
    expect(within(await rowOf("Document HR")).getByRole("link", { name: "Anonymize" })).toHaveAttribute("href", "/anonymize?job=w-draft");
    expect(within(await rowOf("Untitled job")).getByRole("link", { name: "Restore" })).toHaveAttribute("href", "/deanonymize?job=w-anon");
    expect(screen.getByText("3 jobs")).toBeInTheDocument();
  });

  it("searches (debounced) and filters by reason", async () => {
    renderList();
    await screen.findByText("Month-end report");
    await userEvent.type(screen.getByLabelText("Search jobs"), "sales");
    await waitFor(() => expect(String(vi.mocked(fetch).mock.calls.at(-1)![0])).toContain("q=sales"));
    await userEvent.selectOptions(screen.getByLabelText("Filter by reason"), "documentation");
    await waitFor(() => expect(String(vi.mocked(fetch).mock.calls.at(-1)![0])).toContain("purpose=documentation"));
  });

  it("creates a job from the dialog and goes to its first step", async () => {
    const calls = renderList({ items: [], page: 1, pages: 1, total: 0 });
    await userEvent.click(await screen.findByRole("button", { name: "Start your first job" }));
    const dialog = screen.getByRole("dialog");
    const create = within(dialog).getByRole("button", { name: "Create and anonymize" });
    expect(create).toBeDisabled(); // a title is required
    await userEvent.type(within(dialog).getByLabelText("Title"), "  New thing ");
    await userEvent.click(within(dialog).getByRole("radio", { name: "Data modelling" }));
    await userEvent.type(within(dialog).getByLabelText("Reference"), "CHG-9");
    await userEvent.click(within(dialog).getByRole("radio", { name: /Restore an AI answer/ }));
    await userEvent.click(within(dialog).getByRole("button", { name: "Create and restore" }));
    await waitFor(() => expect(push).toHaveBeenCalledWith("/deanonymize?job=w-new"));
    const body = JSON.parse(calls.find((c) => c.key === "POST /api/work-items")!.init!.body as string);
    expect(body).toEqual({ title: "New thing", purpose: "data_modeling", reference: "CHG-9", target: null, notes: null });
  });
});

describe("JobView", () => {
  const DETAIL = workItemDetail("w-1", "Month-end report", {
    status: "needs_review",
    reference: "INC-1",
    target: "SalesDB on PRD",
    notes: "Slow at month-end",
    has_mapping: true,
    anonymize_runs: 1,
    restore_runs: 1,
    runs: [
      job("run-r", "SELECT CustomerName", { kind: "restore", has_mapping: false, has_anonymized_sql: false, has_restored_sql: true, report_counts: { restored: 4, near_misses: 1 } }),
      job("run-a", "SELECT CustomerName"),
    ],
  });

  function renderJob(routes: Record<string, (init?: RequestInit) => { status?: number; body: unknown }> = {}) {
    const calls = mockFetch({
      "GET /api/work-items/w-1": () => ({ body: DETAIL }),
      "GET /api/session": () => ({ body: { authenticated: true, user: null, csrf_token: "tok" } }),
      ...routes,
    });
    render(
      <ToastProvider>
        <JobView id="w-1" />
      </ToastProvider>,
    );
    return calls;
  }

  it("shows the details, the runs and their downloads", async () => {
    renderJob();
    expect(await screen.findByRole("heading", { name: "Month-end report" })).toBeInTheDocument();
    expect(screen.getByText("Slow at month-end")).toBeInTheDocument();
    expect(screen.getAllByText("INC-1").length).toBeGreaterThan(0);
    expect(screen.getByText("1 near miss")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Restored SQL" })).toHaveAttribute("href", "/api/jobs/run-r/restored.sql");
    expect(screen.getByRole("link", { name: "Mapping" })).toHaveAttribute("href", "/api/jobs/run-a/mapping.json");
    expect(screen.getByRole("link", { name: /Anonymize a revised script/ })).toHaveAttribute("href", "/anonymize?job=w-1");
  });

  it("edits the details", async () => {
    const calls = renderJob({
      "PATCH /api/work-items/w-1": () => ({ body: { ...DETAIL, notes: "Fixed with an index" } }),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Edit" }));
    const notes = within(screen.getByRole("dialog")).getByLabelText("Notes");
    await userEvent.clear(notes);
    await userEvent.type(notes, "Fixed with an index");
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Fixed with an index")).toBeInTheDocument();
    const body = JSON.parse(calls.find((c) => c.key === "PATCH /api/work-items/w-1")!.init!.body as string);
    expect(body.notes).toBe("Fixed with an index");
    expect(body.title).toBe("Month-end report");
  });

  it("deletes after confirmation and returns to My List", async () => {
    const calls = renderJob({ "DELETE /api/work-items/w-1": () => ({ status: 204, body: null }) });
    await userEvent.click(await screen.findByRole("button", { name: "Delete" }));
    expect(calls.some((c) => c.key.startsWith("DELETE"))).toBe(false);
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Delete job" }));
    await waitFor(() => expect(push).toHaveBeenCalledWith("/"));
  });
});
