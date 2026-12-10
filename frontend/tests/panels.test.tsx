import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MappingPanel } from "@/components/anonymize/mapping-panel";
import { ReportPanel } from "@/components/restore/report-panel";
import { CopyButton } from "@/components/ui/copy-button";
import { ToastProvider } from "@/components/ui/toast";
import { anonymizeResponse, deanonymizeResponse } from "./fixtures";

afterEach(() => vi.unstubAllGlobals());

describe("MappingPanel", () => {
  it("searches and filters the mapping by category", async () => {
    render(
      <ToastProvider>
        <MappingPanel result={anonymizeResponse()} retentionDays={30} />
      </ToastProvider>,
    );
    expect(screen.getByText(/Stored encrypted on this server for 30 days/)).toBeInTheDocument();
    const table = screen.getByRole("table");
    expect(within(table).getAllByRole("row")).toHaveLength(4); // header + 3
    await userEvent.click(screen.getByRole("button", { name: /Columns/ }));
    expect(within(table).getAllByRole("row")).toHaveLength(2);
    expect(within(table).getByText("CustomerName")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /^All/ }));
    await userEvent.type(screen.getByLabelText("Search the mapping"), "custom");
    expect(within(table).getAllByRole("row")).toHaveLength(3); // CustomerName + Customers
  });

  it("groups kept words and previews the AI prompt", async () => {
    render(
      <ToastProvider>
        <MappingPanel result={anonymizeResponse()} retentionDays={null} />
      </ToastProvider>,
    );
    expect(screen.getByText(/Kept in this server's memory only/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: /Kept words/ }));
    expect(screen.getByText("Keywords")).toBeInTheDocument();
    expect(screen.getByText("SELECT")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: /AI prompt/ }));
    expect(screen.getByText(/You are optimizing/)).toBeInTheDocument();
  });

  it("renders untrusted names as text, never as markup", () => {
    const evil = anonymizeResponse({
      mapping_entries: [{ placeholder: "col_0001", original: "<img src=x onerror=alert(1)>", original_token: "[<img src=x onerror=alert(1)>]", kinds: ["column"], occurrences: 1 }],
    });
    const { container } = render(
      <ToastProvider>
        <MappingPanel result={evil} retentionDays={30} />
      </ToastProvider>,
    );
    expect(container.querySelector("img")).toBeNull();
    expect(screen.getByText("[<img src=x onerror=alert(1)>]")).toBeInTheDocument();
  });
});

describe("ReportPanel", () => {
  const report = deanonymizeResponse({
    report: {
      near_misses: [{ line: 2, col: 5, text: "tbl_001" }],
      warnings: ["Line 3: an AI comment mentions placeholders"],
      unknown_identifiers: ["x"],
      unused_placeholders: ["col_0009"],
      ai_comments: [{ line: 3, col: 1, text: "-- note" }],
      restored_count: 4,
    },
  }).report;

  it("puts near misses first and lets you jump to them", async () => {
    const onReveal = vi.fn();
    render(<ReportPanel report={report} onReveal={onReveal} />);
    const alerts = screen.getAllByRole("alert");
    expect(alerts[0]).toHaveTextContent("1 near-miss placeholder: not restored");
    expect(screen.getByText("1 near miss")).toBeInTheDocument();
    expect(screen.getByText("1 new identifier")).toBeInTheDocument();
    await userEvent.click(within(alerts[0]!).getByRole("button", { name: /tbl_001/ }));
    expect(onReveal).toHaveBeenCalledWith(2, 5, 7);
    await userEvent.click(screen.getByRole("button", { name: /-- note/ }));
    expect(onReveal).toHaveBeenLastCalledWith(3, 1, 7);
    expect(screen.queryByText("No placeholder problems found")).toBeNull();
  });

  it("reports a clean restore", () => {
    render(<ReportPanel report={deanonymizeResponse().report} onReveal={() => {}} />);
    expect(screen.getByText("No placeholder problems found")).toBeInTheDocument();
  });
});

describe("CopyButton", () => {
  it("copies the exact text and confirms with a toast", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("isSecureContext", true);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    render(
      <ToastProvider>
        <CopyButton text={"SELECT 1\nFROM t"} label="Copy" />
      </ToastProvider>,
    );
    await userEvent.click(screen.getByRole("button", { name: "Copy" }));
    expect(writeText).toHaveBeenCalledWith("SELECT 1\nFROM t");
    expect(await screen.findByText("Copied to clipboard")).toBeInTheDocument();
  });

  it("falls back to the legacy copy command outside a secure context", async () => {
    vi.stubGlobal("isSecureContext", false);
    const exec = vi.fn().mockReturnValue(true);
    Object.defineProperty(document, "execCommand", { value: exec, configurable: true });
    render(
      <ToastProvider>
        <CopyButton text="SELECT 2" label="Copy" />
      </ToastProvider>,
    );
    await userEvent.click(screen.getByRole("button", { name: "Copy" }));
    expect(exec).toHaveBeenCalledWith("copy");
    expect(document.querySelectorAll("textarea")).toHaveLength(0);
  });
});
