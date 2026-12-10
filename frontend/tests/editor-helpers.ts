import { EditorView } from "@codemirror/view";
import { act, screen } from "@testing-library/react";

export function editorView(label: string): EditorView {
  const content = screen.getByLabelText(label);
  const view = EditorView.findFromDOM(content);
  if (!view) throw new Error(`no editor labelled ${label}`);
  return view;
}

export function editorValue(label: string): string {
  return editorView(label).state.doc.toString();
}

/** Replace the editor's text the way typing or pasting would (it reaches onChange). */
export function typeInEditor(label: string, text: string): void {
  const view = editorView(label);
  act(() => {
    view.dispatch({ changes: { from: 0, to: view.state.doc.length, insert: text }, userEvent: "input.paste" });
  });
}
