export interface CodeToken {
  type: "plain" | "keyword" | "type" | "string" | "comment" | "annotation" | "number";
  text: string;
}

const KEYWORDS = new Set([
  "package",
  "import",
  "public",
  "private",
  "protected",
  "class",
  "interface",
  "enum",
  "record",
  "extends",
  "implements",
  "static",
  "final",
  "void",
  "return",
  "if",
  "else",
  "for",
  "while",
  "new",
  "this",
  "throw",
  "throws",
  "default",
  "var",
  "const",
  "let",
  "export",
  "from",
  "async",
  "await",
  "function",
  "true",
  "false",
  "null",
  "undefined",
  "boolean",
  "int",
  "long",
  "double",
  "string",
  "number",
]);

const TOKEN_RE =
  /(\/\/.*$|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`|@[A-Za-z_]\w*|\b\d+(?:\.\d+)?[LlFf]?\b|\b[A-Za-z_]\w*\b)/gm;

export function tokenizeLine(line: string): CodeToken[] {
  const tokens: CodeToken[] = [];
  let lastIndex = 0;

  for (const match of line.matchAll(TOKEN_RE)) {
    const idx = match.index ?? 0;
    if (idx > lastIndex) {
      tokens.push({ type: "plain", text: line.slice(lastIndex, idx) });
    }
    const text = match[0];
    let type: CodeToken["type"] = "plain";
    if (text.startsWith("//")) {
      type = "comment";
    } else if (text.startsWith('"') || text.startsWith("'") || text.startsWith("`")) {
      type = "string";
    } else if (text.startsWith("@")) {
      type = "annotation";
    } else if (/^\d/.test(text)) {
      type = "number";
    } else if (KEYWORDS.has(text)) {
      type = "keyword";
    } else if (/^[A-Z][A-Za-z0-9_]*$/.test(text)) {
      type = "type";
    }
    tokens.push({ type, text });
    lastIndex = idx + text.length;
  }

  if (lastIndex < line.length) {
    tokens.push({ type: "plain", text: line.slice(lastIndex) });
  }
  return tokens.length > 0 ? tokens : [{ type: "plain", text: "" }];
}
