import { act, render, screen } from "@testing-library/react";
import { createRef } from "react";
import { SqlEditor, editorText, type SqlEditorHandle } from "@/components/sql/sql-editor";
import { editorValue, editorView, typeInEditor } from "./editor-helpers";

describe("SqlEditor", () => {
  it("shows the value and labels its editable area", () => {
    render(<SqlEditor label="T-SQL script" value={"SELECT 1\nFROM t"} />);
    expect(editorValue("T-SQL script")).toBe("SELECT 1\nFROM t");
    expect(editorText(document, "T-SQL script")).toBe("SELECT 1\nFROM t");
  });

  it("reports user edits but not changes made by the app", () => {
    const onChange = vi.fn();
    const { rerender } = render(<SqlEditor label="Script" value="a" onChange={onChange} />);
    rerender(<SqlEditor label="Script" value="loaded from a file" onChange={onChange} />);
    expect(editorValue("Script")).toBe("loaded from a file");
    expect(onChange).not.toHaveBeenCalled();
    typeInEditor("Script", "typed by the user");
    expect(onChange).toHaveBeenCalledWith("typed by the user");
  });

  it("is read-only when asked", () => {
    render(<SqlEditor label="Out" value="SELECT 1" readOnly />);
    expect(editorView("Out").state.readOnly).toBe(true);
    expect(screen.getByLabelText("Out")).toHaveAttribute("aria-readonly", "true");
  });

  it("colours placeholders by category, including sigils and case variants", () => {
    const sql = "SELECT a_0001.col_0001, 'str_0001', @v_0001 FROM #tmp_0001 JOIN TBL_0002 ON 1=1 -- col_0003x";
    const { container } = render(<SqlEditor label="Out" value={sql} highlightPlaceholders />);
    const marked = [...container.querySelectorAll(".ph")].map((el) => [el.textContent, el.className.replace("ph ", "")]);
    expect(marked).toEqual([
      ["a_0001", "ph-alias"],
      ["col_0001", "ph-column"],
      ["str_0001", "ph-string"],
      ["@v_0001", "ph-variable"],
      ["#tmp_0001", "ph-object"],
      ["TBL_0002", "ph-object"],
    ]);
  });

  it("underlines near misses and can reveal a position", () => {
    const ref = createRef<SqlEditorHandle>();
    const { container } = render(
      <SqlEditor ref={ref} label="Answer" value={"SELECT col_0001,\n       col_008 FROM t"} marks={[{ line: 2, col: 8, length: 7 }]} />,
    );
    expect(container.querySelector(".cm-near-miss")?.textContent).toBe("col_008");
    act(() => ref.current!.reveal(2, 8, 7));
    const sel = editorView("Answer").state.selection.main;
    expect(editorView("Answer").state.sliceDoc(sel.from, sel.to)).toBe("col_008");
  });

  it("submits with Ctrl/Cmd+Enter", () => {
    const onSubmit = vi.fn();
    render(<SqlEditor label="Script" value="SELECT 1" onSubmit={onSubmit} />);
    const content = screen.getByLabelText("Script");
    act(() => {
      content.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", keyCode: 13, ctrlKey: true, bubbles: true }));
    });
    expect(onSubmit).toHaveBeenCalled();
  });
});
