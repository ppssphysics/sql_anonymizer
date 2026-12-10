import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { AnonymizeResult } from "@/components/AnonymizeResult";
import { CopyButton } from "@/components/CopyButton";
import { DeanonymizeResult } from "@/components/DeanonymizeResult";
import { ErrorBanner } from "@/components/ErrorBanner";
import { lineCount, SqlInput } from "@/components/SqlInput";
import { ApiError } from "@/lib/api";
import { anonymizeResponse, deanonymizeResponse } from "./fixtures";

afterEach(() => vi.unstubAllGlobals());

describe("AnonymizeResult", () => {
  it("shows the SQL, copy buttons and downloads when the leak check passes", () => {
    render(<AnonymizeResult result={anonymizeResponse()} />);
    expect(screen.getByText(/Leak check passed/)).toBeInTheDocument();
    expect(screen.getByLabelText("Anonymized SQL")).toHaveValue("SELECT a_0001.col_0001 FROM dbo.obj_0001 a_0001");
    expect(screen.getByRole("button", { name: "Copy" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Copy with AI instructions" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Download .sql" })).toHaveAttribute(
      "href",
      "/api/jobs/11111111-2222-3333-4444-555555555555/anonymized.sql",
    );
    expect(screen.getByText(/Confidential: keep internal, never send to the AI/)).toBeInTheDocument();
  });

  it("hides the SQL box, copy buttons and SQL download when the leak check fails", () => {
    const result = anonymizeResponse({
      leak_report: { ok: false, findings: [{ line: 1, col: 8, placeholder: "col_0001", original: "CustomerName", reason: "exact" }] },
      anonymized_sql: null,
      prompt_text: null,
    });
    render(<AnonymizeResult result={result} />);
    const alert = screen.getByRole("alert");
    expect(alert).toHaveTextContent("Leak check FAILED");
    expect(within(alert).getByText("CustomerName")).toBeInTheDocument();
    expect(screen.queryByLabelText("Anonymized SQL")).toBeNull();
    expect(screen.queryByRole("button", { name: /Copy/ })).toBeNull();
    expect(screen.queryByRole("link", { name: "Download .sql" })).toBeNull();
    // the mapping (internal) can still be downloaded
    expect(screen.getByRole("link", { name: "Download mapping (.json)" })).toBeInTheDocument();
  });

  it("renders untrusted SQL as text, never as markup", () => {
    const evil = "SELECT '<script>alert(1)</script><img src=x onerror=alert(2)>' AS x";
    const { container } = render(
      <AnonymizeResult
        result={anonymizeResponse({
          anonymized_sql: evil,
          kept_words: [{ word: "<b>bold</b>", reason: "keyword", count: 1 }],
        })}
      />,
    );
    expect(container.querySelector("script")).toBeNull();
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("b")).toBeNull();
    expect(screen.getByLabelText("Anonymized SQL")).toHaveValue(evil);
    expect(screen.getByText("<b>bold</b>")).toBeInTheDocument();
  });
});

describe("CopyButton", () => {
  it("copies the exact text with the clipboard API", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("isSecureContext", true);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    render(<CopyButton text={"SELECT 1\nFROM t"} label="Copy" />);
    await userEvent.click(screen.getByRole("button", { name: "Copy" }));
    expect(writeText).toHaveBeenCalledWith("SELECT 1\nFROM t");
    expect(await screen.findByRole("button", { name: "Copied" })).toBeInTheDocument();
  });

  it("falls back to the legacy copy command outside a secure context", async () => {
    vi.stubGlobal("isSecureContext", false);
    const exec = vi.fn().mockReturnValue(true);
    Object.defineProperty(document, "execCommand", { value: exec, configurable: true });
    render(<CopyButton text="SELECT 2" label="Copy" />);
    await userEvent.click(screen.getByRole("button", { name: "Copy" }));
    expect(exec).toHaveBeenCalledWith("copy");
    expect(document.querySelectorAll("textarea")).toHaveLength(0); // temporary element removed
  });
});

describe("SqlInput", () => {
  function setup(open = true) {
    const props = {
      label: "T-SQL script",
      placeholder: "Paste",
      value: "",
      onValueChange: vi.fn(),
      onFileChange: vi.fn(),
      fileInputKey: 0,
      open,
      onOpenChange: vi.fn(),
    };
    return { props, ...render(<SqlInput {...props} />) };
  }

  it("previews a chosen file in the box", async () => {
    const { props } = setup();
    const file = new File(["SELECT a\nFROM t\n"], "q.sql", { type: "application/sql" });
    await userEvent.upload(screen.getByLabelText(/upload a file/), file);
    expect(props.onFileChange).toHaveBeenCalledWith(file);
    await waitFor(() => expect(props.onValueChange).toHaveBeenCalledWith("SELECT a\nFROM t\n"));
  });

  it("is collapsible and shows the line count in its title", () => {
    const { container, rerender, props } = setup(false);
    const details = container.querySelector("details")!;
    expect(details.open).toBe(false);
    rerender(<SqlInput {...props} value={"a\nb\nc\n"} open={false} />);
    expect(screen.getByText("(3 lines)")).toBeInTheDocument();
    rerender(<SqlInput {...props} value="a" open />);
    expect(container.querySelector("details")!.open).toBe(true);
    expect(screen.getByText("(1 line)")).toBeInTheDocument();
  });

  it("counts lines like the server does", () => {
    expect(lineCount("")).toBe(0);
    expect(lineCount("a")).toBe(1);
    expect(lineCount("a\n")).toBe(1);
    expect(lineCount("a\r\nb")).toBe(2);
  });
});

describe("DeanonymizeResult", () => {
  it("shows near misses first, prominently", () => {
    const result = deanonymizeResponse({
      report: {
        near_misses: [{ line: 2, col: 5, text: "tbl_001" }],
        warnings: ["Line 3: an AI comment mentions placeholders"],
        unknown_identifiers: ["x"],
        unused_placeholders: ["col_0009"],
        ai_comments: [{ line: 3, col: 1, text: "-- note" }],
        restored_count: 4,
      },
    });
    render(<DeanonymizeResult result={result} />);
    const report = screen.getByRole("complementary", { name: "Report" });
    const alerts = within(report).getAllByRole("alert");
    expect(alerts[0]).toHaveTextContent("1 near-miss placeholder");
    expect(alerts[0]).toHaveTextContent("tbl_001");
    const text = report.textContent ?? "";
    expect(text.indexOf("near-miss")).toBeLessThan(text.indexOf("AI comment mentions"));
    expect(screen.queryByText("No placeholder problems found.")).toBeNull();
    expect(screen.getByLabelText("Restored SQL")).toHaveValue("SELECT CustomerName FROM Customers");
  });

  it("reports a clean restore", () => {
    render(<DeanonymizeResult result={deanonymizeResponse()} />);
    expect(screen.getByText("No placeholder problems found.")).toBeInTheDocument();
  });
});

describe("ErrorBanner", () => {
  it("shows the API message with the position in the SQL", () => {
    const err = new ApiError(400, { code: "sql_lex_error", message: "Unterminated string literal (line 2, column 3)", line: 2, col: 3 });
    render(<ErrorBanner error={err} />);
    expect(screen.getByRole("alert")).toHaveTextContent("Unterminated string literal (line 2, column 3) (at line 2, column 3)");
  });

  it("renders nothing without an error", () => {
    const { container } = render(<ErrorBanner error={null} />);
    expect(container).toBeEmptyDOMElement();
  });
});

