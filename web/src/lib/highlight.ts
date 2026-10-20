// Small regex tokenizers for Python and Verilog. They only colour text; every
// character of the input appears in exactly one token, so the editor's highlight
// layer stays aligned with its textarea.

export type TokenKind = "keyword" | "type" | "string" | "number" | "comment" | "function" | "decorator" | "plain";
export interface Token {
  kind: TokenKind;
  text: string;
}

interface Rule {
  kind: TokenKind;
  re: RegExp;
}

const words = (list: string) => new RegExp(`\\b(?:${list.trim().split(/\s+/).join("|")})\\b`, "y");

const PYTHON: Rule[] = [
  { kind: "comment", re: /#[^\n]*/y },
  { kind: "string", re: /[rbfRBF]{0,2}("""[\s\S]*?(?:"""|$)|'''[\s\S]*?(?:'''|$)|"(?:\\.|[^"\\\n])*"?|'(?:\\.|[^'\\\n])*'?)/y },
  { kind: "decorator", re: /@[A-Za-z_][\w.]*/y },
  { kind: "function", re: /(?<=\b(?:def|class)\s+)[A-Za-z_]\w*/y },
  {
    kind: "keyword",
    re: words(`and as assert break class continue def del elif else except False finally for from global
      if import in is lambda None nonlocal not or pass raise return True try while with yield match case self`),
  },
  {
    kind: "type",
    re: words(`UInt SInt Bool Bits Module Input Output Reg Wire Mem Clock Reset AsyncReset IntEnum Enum int bool range len abs min max
      cat rep signed unsigned module comb seq`),
  },
  { kind: "number", re: /\b(?:0[xX][\da-fA-F_]+|0[bB][01_]+|0[oO][0-7_]+|\d[\d_]*(?:\.\d+)?)\b/y },
];

const VERILOG: Rule[] = [
  { kind: "comment", re: /\/\/[^\n]*|\/\*[\s\S]*?(?:\*\/|$)/y },
  { kind: "string", re: /"(?:\\.|[^"\\\n])*"?/y },
  { kind: "decorator", re: /`\w+|\$\w+/y },
  { kind: "function", re: /(?<=\b(?:module|function)\s+(?:(?:signed\s+)?\[[^\]]*\]\s*)?)[A-Za-z_]\w*/y },
  {
    kind: "keyword",
    re: words(`module endmodule input output inout wire reg assign always initial begin end if else case casez
      endcase default for function endfunction localparam parameter posedge negedge or and not integer
      genvar generate endgenerate`),
  },
  { kind: "type", re: words(`signed unsigned`) },
  { kind: "number", re: /(?:\d+)?'[sS]?[bBoOdDhH][\da-fA-FxXzZ_?]+|\b\d[\d_]*\b/y },
];

function tokenize(text: string, rules: Rule[]): Token[] {
  const out: Token[] = [];
  let plain = "";
  let i = 0;
  outer: while (i < text.length) {
    for (const { kind, re } of rules) {
      re.lastIndex = i;
      const m = re.exec(text);
      if (m && m[0].length > 0) {
        if (plain) out.push({ kind: "plain", text: plain });
        plain = "";
        out.push({ kind, text: m[0] });
        i += m[0].length;
        continue outer;
      }
    }
    // Consume a whole identifier at once so keyword rules cannot match inside one.
    const ident = /[A-Za-z_]\w*/y;
    ident.lastIndex = i;
    const m = ident.exec(text);
    const step = m ? m[0].length : 1;
    plain += text.slice(i, i + step);
    i += step;
  }
  if (plain) out.push({ kind: "plain", text: plain });
  return out;
}

export const highlightPython = (text: string) => tokenize(text, PYTHON);
export const highlightVerilog = (text: string) => tokenize(text, VERILOG);
export const highlightShell = (text: string): Token[] =>
  text.startsWith("#") ? [{ kind: "comment", text }] : [{ kind: "plain", text }];

/** Split a token stream into lines (tokens spanning a newline are cut). */
export function tokenLines(tokens: Token[]): Token[][] {
  const lines: Token[][] = [[]];
  for (const t of tokens) {
    const parts = t.text.split("\n");
    parts.forEach((part, k) => {
      if (k > 0) lines.push([]);
      if (part) lines[lines.length - 1].push({ kind: t.kind, text: part });
    });
  }
  return lines;
}
