/** Placeholder categories, colours and lookup. Mirrors backend/sqlanon/mapping.py prefixes. */

export type PhCategory = "object" | "column" | "alias" | "container" | "routine" | "variable" | "string" | "number";

const PREFIX_CATEGORY: Record<string, PhCategory> = {
  tbl: "object",
  vw: "object",
  obj: "object",
  cte: "object",
  tmp: "object",
  gtmp: "object",
  col: "column",
  a: "alias",
  sch: "container",
  db: "container",
  proc: "routine",
  fn: "routine",
  v: "variable",
  str: "string",
  num: "number",
};

export const CATEGORY_ORDER: PhCategory[] = ["object", "column", "alias", "container", "routine", "variable", "string", "number"];

export const CATEGORY_LABEL: Record<PhCategory, string> = {
  object: "Tables & objects",
  column: "Columns",
  alias: "Aliases",
  container: "Schemas & databases",
  routine: "Procedures & functions",
  variable: "Variables",
  string: "String values",
  number: "Numbers",
};

/** A placeholder token, with its optional @ / # / ## sigil. Case-insensitive (case encodes spelling). */
export const PLACEHOLDER_RE = /(?<![A-Za-z0-9_@#$])(@|##|#)?([A-Za-z]{1,4})_(\d{4,})(?![A-Za-z0-9_$])/g;

export function categoryOfPrefix(prefix: string): PhCategory | null {
  return PREFIX_CATEGORY[prefix.toLowerCase()] ?? null;
}

/** "TBL_0001" -> "tbl_0001", "@V_0002" -> "@v_0002". */
export function canonicalPlaceholder(text: string): string {
  return text.toLowerCase();
}

export function categoryOfPlaceholder(placeholder: string): PhCategory | null {
  const m = /^(?:@|##|#)?([A-Za-z]+)_\d+$/.exec(placeholder);
  return m ? categoryOfPrefix(m[1]!) : null;
}
