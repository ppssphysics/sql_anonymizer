"use client";

import { defaultKeymap, history, historyKeymap } from "@codemirror/commands";
import { MSSQL, sql } from "@codemirror/lang-sql";
import { HighlightStyle, syntaxHighlighting } from "@codemirror/language";
import { highlightSelectionMatches, search, searchKeymap } from "@codemirror/search";
import { Annotation, Compartment, EditorState, RangeSetBuilder, type Extension } from "@codemirror/state";
import {
  Decoration,
  EditorView,
  MatchDecorator,
  ViewPlugin,
  drawSelection,
  highlightActiveLine,
  highlightActiveLineGutter,
  highlightSpecialChars,
  hoverTooltip,
  keymap,
  lineNumbers,
  placeholder as placeholderExt,
  type DecorationSet,
  type ViewUpdate,
} from "@codemirror/view";
import { tags as t } from "@lezer/highlight";
import { useEffect, useImperativeHandle, useMemo, useRef, type Ref } from "react";
import type { Schemas } from "@/lib/api";
import { cn } from "@/lib/cn";
import { useNonce } from "../nonce";
import { CATEGORY_LABEL, PLACEHOLDER_RE, canonicalPlaceholder, categoryOfPrefix } from "./placeholders";

type MappingEntry = Schemas["MappingEntryOut"];

export type EditorMark = { line: number; col: number; length: number };

/** Marks changes made by the app (not the user): they are not reported through onChange. */
const external = Annotation.define<boolean>();

export type SqlEditorHandle = {
  /** Put the cursor at a 1-based line/column, select `length` characters and scroll there. */
  reveal: (line: number, col: number, length?: number) => void;
  focus: () => void;
};

type Props = {
  value: string;
  onChange?: (value: string) => void;
  label: string;
  readOnly?: boolean;
  placeholder?: string;
  /** Colour placeholders by category (anonymized output, AI answers). */
  highlightPlaceholders?: boolean;
  /** Mapping entries: hovering a placeholder shows the original name it stands for. */
  entries?: MappingEntry[];
  /** Ranges to underline (near-miss placeholders). */
  marks?: EditorMark[];
  /** Ctrl/Cmd+Enter */
  onSubmit?: () => void;
  wrap?: boolean;
  className?: string;
  ref?: Ref<SqlEditorHandle>;
};

const highlight = HighlightStyle.define([
  { tag: t.keyword, color: "#1e40af", fontWeight: "500" },
  { tag: [t.typeName, t.standard(t.name)], color: "#0f766e" },
  { tag: [t.string, t.special(t.string)], color: "#3f7d5a" },
  { tag: [t.number, t.bool, t.null], color: "#c2410c" },
  { tag: [t.lineComment, t.blockComment, t.comment], color: "#8a8f99", fontStyle: "italic" },
  { tag: [t.operator, t.punctuation, t.bracket], color: "#5b606b" },
  { tag: t.special(t.name), color: "#be185d" },
]);

const theme = EditorView.theme({
  "&": { height: "100%", fontSize: "13px", backgroundColor: "var(--color-surface)", color: "var(--color-ink)" },
  "&.cm-focused": { outline: "none" },
  ".cm-scroller": { fontFamily: "var(--font-mono)", lineHeight: "1.65" },
  ".cm-content": { padding: "10px 0", caretColor: "var(--color-accent)" },
  ".cm-line": { padding: "0 14px 0 10px" },
  ".cm-gutters": {
    backgroundColor: "var(--color-surface-muted)",
    color: "var(--color-faint)",
    borderRight: "1px solid var(--color-border-soft)",
  },
  ".cm-lineNumbers .cm-gutterElement": { padding: "0 10px 0 14px", minWidth: "3ch" },
  ".cm-activeLine": { backgroundColor: "rgb(47 91 234 / 0.045)" },
  ".cm-activeLineGutter": { backgroundColor: "rgb(47 91 234 / 0.07)", color: "var(--color-ink-soft)" },
  "&.cm-focused .cm-selectionBackground, .cm-selectionBackground": { backgroundColor: "rgb(47 91 234 / 0.16)" },
  ".cm-placeholder": { color: "var(--color-faint)", fontStyle: "normal" },
  ".cm-selectionMatch": { backgroundColor: "rgb(232 147 12 / 0.18)" },
  ".cm-tooltip": {
    border: "1px solid var(--color-border)",
    borderRadius: "10px",
    backgroundColor: "var(--color-surface)",
    boxShadow: "var(--shadow-pop)",
    overflow: "hidden",
  },
  ".cm-panels": { backgroundColor: "var(--color-surface-muted)", color: "var(--color-ink)" },
  ".cm-panels.cm-panels-top": { borderBottom: "1px solid var(--color-border)" },
  ".cm-textfield": { borderRadius: "6px", border: "1px solid var(--color-border-input)", padding: "2px 6px" },
  ".cm-button": { borderRadius: "6px", backgroundImage: "none", border: "1px solid var(--color-border-input)" },
});

/* ---- placeholder colouring ------------------------------------------------------------------ */
const placeholderMatcher = new MatchDecorator({
  regexp: PLACEHOLDER_RE,
  decorate: (add, from, to, match) => {
    const category = categoryOfPrefix(match[2] ?? "");
    if (category) add(from, to, Decoration.mark({ class: `ph ph-${category}` }));
  },
});

const placeholderHighlighting = ViewPlugin.fromClass(
  class {
    decorations: DecorationSet;
    constructor(view: EditorView) {
      this.decorations = placeholderMatcher.createDeco(view);
    }
    update(u: ViewUpdate) {
      this.decorations = placeholderMatcher.updateDeco(u, this.decorations);
    }
  },
  { decorations: (v) => v.decorations },
);

/* ---- hover: placeholder -> original ----------------------------------------------------------- */
function placeholderTooltip(entries: MappingEntry[]): Extension {
  const byPlaceholder = new Map(entries.map((e) => [e.placeholder.toLowerCase(), e]));
  return hoverTooltip((view, pos) => {
    const line = view.state.doc.lineAt(pos);
    PLACEHOLDER_RE.lastIndex = 0;
    let m: RegExpExecArray | null;
    while ((m = PLACEHOLDER_RE.exec(line.text))) {
      const from = line.from + m.index;
      const to = from + m[0].length;
      if (pos < from || pos > to) continue;
      const entry = byPlaceholder.get(canonicalPlaceholder(m[0]));
      const category = categoryOfPrefix(m[2] ?? "");
      if (!entry || !category) return null;
      return {
        pos: from,
        end: to,
        above: true,
        create: () => {
          // textContent only: names are data, never markup
          const dom = document.createElement("div");
          dom.className = "px-3 py-2 text-xs max-w-sm";
          const head = document.createElement("div");
          head.className = "flex items-center gap-2 text-muted";
          const ph = document.createElement("span");
          ph.className = `ph ph-${category} font-mono`;
          ph.textContent = entry.placeholder;
          const cat = document.createElement("span");
          cat.textContent = `${CATEGORY_LABEL[category]} · ${entry.occurrences}×`;
          head.append(ph, cat);
          const original = document.createElement("div");
          original.className = "mt-1.5 font-mono text-[13px] font-medium text-ink break-all";
          original.textContent = entry.original_token;
          const note = document.createElement("div");
          note.className = "mt-1 text-[11px] text-faint";
          note.textContent = "Real name: shown only to you, never sent to the AI";
          dom.append(head, original, note);
          return { dom };
        },
      };
    }
    return null;
  });
}

/* ---- underlined ranges (near misses) ---------------------------------------------------------- */
function markRanges(state: EditorState, marks: EditorMark[]): Extension {
  const builder = new RangeSetBuilder<Decoration>();
  const sorted = marks
    .map((m) => {
      if (m.line < 1 || m.line > state.doc.lines) return null;
      const line = state.doc.line(m.line);
      const from = Math.min(line.to, line.from + m.col - 1);
      return { from, to: Math.min(line.to, from + Math.max(1, m.length)) };
    })
    .filter((r): r is { from: number; to: number } => r !== null && r.to > r.from)
    .sort((a, b) => a.from - b.from);
  for (const r of sorted) builder.add(r.from, r.to, Decoration.mark({ class: "cm-near-miss" }));
  return EditorView.decorations.of(builder.finish());
}

export function SqlEditor({
  value,
  onChange,
  label,
  readOnly = false,
  placeholder,
  highlightPlaceholders = false,
  entries,
  marks,
  onSubmit,
  wrap = false,
  className,
  ref,
}: Props) {
  const nonce = useNonce();
  const host = useRef<HTMLDivElement>(null);
  const view = useRef<EditorView | null>(null);
  const onChangeRef = useRef(onChange);
  const onSubmitRef = useRef(onSubmit);
  onChangeRef.current = onChange;
  onSubmitRef.current = onSubmit;

  const compartments = useMemo(
    () => ({ hover: new Compartment(), marks: new Compartment(), wrap: new Compartment(), ph: new Compartment() }),
    [],
  );

  // Create the editor once.
  useEffect(() => {
    if (!host.current) return;
    const v = new EditorView({
      parent: host.current,
      state: EditorState.create({
        doc: value,
        extensions: [
          EditorView.cspNonce.of(nonce),
          lineNumbers(),
          highlightActiveLineGutter(),
          highlightSpecialChars(),
          history(),
          drawSelection(),
          highlightActiveLine(),
          highlightSelectionMatches(),
          search({ top: true }),
          sql({ dialect: MSSQL, upperCaseKeywords: true }),
          syntaxHighlighting(highlight),
          theme,
          keymap.of([
            { key: "Mod-Enter", run: () => (onSubmitRef.current ? (onSubmitRef.current(), true) : false) },
            ...defaultKeymap,
            ...historyKeymap,
            ...searchKeymap,
          ]),
          EditorState.readOnly.of(readOnly),
          EditorView.editable.of(!readOnly),
          EditorView.contentAttributes.of({
            "aria-label": label,
            "aria-multiline": "true",
            ...(readOnly ? { "aria-readonly": "true" } : {}),
          }),
          placeholder ? placeholderExt(placeholder) : [],
          compartments.ph.of(highlightPlaceholders ? placeholderHighlighting : []),
          compartments.hover.of(entries?.length ? placeholderTooltip(entries) : []),
          compartments.marks.of([]),
          compartments.wrap.of(wrap ? EditorView.lineWrapping : []),
          EditorView.updateListener.of((u) => {
            if (!u.docChanged || u.transactions.some((tr) => tr.annotation(external))) return;
            onChangeRef.current?.(u.state.doc.toString());
          }),
        ],
      }),
    });
    view.current = v;
    return () => {
      v.destroy();
      view.current = null;
    };
    // The editor is created once; props below are applied through compartments and effects.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // External value changes (file preview, server-decoded text, results).
  useEffect(() => {
    const v = view.current;
    if (!v) return;
    const current = v.state.doc.toString();
    if (current !== value) {
      v.dispatch({ changes: { from: 0, to: current.length, insert: value }, annotations: external.of(true) });
    }
  }, [value]);

  useEffect(() => {
    view.current?.dispatch({ effects: compartments.hover.reconfigure(entries?.length ? placeholderTooltip(entries) : []) });
  }, [entries, compartments]);

  useEffect(() => {
    view.current?.dispatch({ effects: compartments.ph.reconfigure(highlightPlaceholders ? placeholderHighlighting : []) });
  }, [highlightPlaceholders, compartments]);

  useEffect(() => {
    const v = view.current;
    if (!v) return;
    v.dispatch({ effects: compartments.marks.reconfigure(marks?.length ? markRanges(v.state, marks) : []) });
  }, [marks, value, compartments]);

  useEffect(() => {
    view.current?.dispatch({ effects: compartments.wrap.reconfigure(wrap ? EditorView.lineWrapping : []) });
  }, [wrap, compartments]);

  useImperativeHandle(
    ref,
    () => ({
      reveal(line, col, length = 0) {
        const v = view.current;
        if (!v || line < 1 || line > v.state.doc.lines) return;
        const l = v.state.doc.line(line);
        const from = Math.min(l.to, l.from + col - 1);
        v.dispatch({
          selection: { anchor: from, head: Math.min(l.to, from + length) },
          effects: EditorView.scrollIntoView(from, { y: "center" }),
        });
        v.focus();
      },
      focus() {
        view.current?.focus();
      },
    }),
    [],
  );

  return <div ref={host} data-sql-editor="" className={cn("h-full min-h-0 overflow-hidden", className)} />;
}

/** Test and automation helper: the full text of the editor whose content element has this label. */
export function editorText(root: ParentNode, label: string): string | null {
  const content = root.querySelector(`[aria-label="${CSS.escape(label)}"]`);
  const v = content ? EditorView.findFromDOM(content as HTMLElement) : null;
  return v ? v.state.doc.toString() : null;
}
