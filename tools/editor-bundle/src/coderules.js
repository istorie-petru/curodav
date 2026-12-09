// Colours for the file types Prism does not know (Markdown, LaTeX, settings files, CSV, shell and style sheets), one line at a time.
// Each language is a list of [pattern, class] tried left to right; the first match at a place wins.

const RULES = {
  markdown: [[/^#{1,6}\s.*$/, "head"], [/^\s*>.*$/, "quote"], [/^\s*(?:[-*+]|\d+[.)])\s/, "list"], [/`[^`]+`/, "code"], [/\*\*[^*]+\*\*|__[^_]+__/, "strong"],
    [/\*[^*\s][^*]*\*|_[^_\s][^_]*_/, "em"], [/!?\[[^\]]*\]\([^)]*\)|\[\[[^\]]+\]\]/, "link"], [/^(?:-{3,}|\*{3,})\s*$/, "rule"]],
  latex: [[/%.*$/, "comment"], [/\\(?:begin|end)\{[^}]*\}/, "head"], [/\\(?:part|chapter|(?:sub)*section|paragraph)\*?(?=\{)/, "head"], [/\\[a-zA-Z@]+\*?/, "keyword"], [/\$\$?[^$]*\$\$?/, "math"], [/[{}[\]]/, "brace"]],
  yaml: [[/#.*$/, "comment"], [/^\s*[\w.-]+(?=\s*:)/, "keyword"], [/"[^"]*"|'[^']*'/, "string"], [/\b(?:true|false|null|yes|no)\b/, "math"], [/-?\b\d+(?:\.\d+)?\b/, "number"]],
  ini: [[/^\s*[#;].*$/, "comment"], [/^\s*\[.*\]\s*$/, "head"], [/^\s*[\w.-]+(?=\s*=)/, "keyword"], [/"[^"]*"|'[^']*'/, "string"], [/-?\b\d+(?:\.\d+)?\b/, "number"]],
  code: [[/(?:#|\/\/).*$/, "comment"], [/\/\*.*?\*\//, "comment"], [/"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'/, "string"], [/\$\{?\w+\}?/, "math"],
    [/\b(?:if|then|else|elif|fi|for|while|do|done|case|esac|function|return|export|local|in|import|from|const|let|var|true|false|null)\b/, "keyword"],
    [/#[0-9a-fA-F]{3,8}\b|-?\b\d+(?:\.\d+)?(?:px|em|rem|%|vh|vw|s|ms)?\b/, "number"], [/@[\w-]+|:[\w-]+(?=\s*\()|[.#][\w-]+(?=[^;{}]*\{)/, "keyword"]],
};

export const RULE_LANGS = Object.keys(RULES);

export function ruleSpans(lang, line) {
  const rules = RULES[lang];
  const out = [];
  if (!rules) return out;
  let at = 0;
  while (at < line.length) {
    const rest = line.slice(at);
    let best = null;
    for (const [re, cls] of rules) {
      const m = re.exec(rest);
      if (m && m[0] && (best === null || m.index < best.index)) best = { index: m.index, length: m[0].length, cls };
      if (best && best.index === 0) break;
    }
    if (!best) break;
    out.push({ from: at + best.index, to: at + best.index + best.length, cls: "tok-" + best.cls });
    at += best.index + best.length;
  }
  return out;
}

// The separator a CSV file uses: whichever of , ; and tab appears most in its first line.
export function csvSeparator(firstLine) {
  let best = ",";
  let top = 0;
  for (const sep of [",", ";", "\t"]) {
    const count = firstLine.split(sep).length - 1;
    if (count > top) {
      top = count;
      best = sep;
    }
  }
  return best;
}

// Each column in its own colour (six, then again), quoted cells kept whole.
export function csvSpans(line, sep) {
  const out = [];
  let col = 0;
  let start = 0;
  let quoted = false;
  for (let i = 0; i <= line.length; i++) {
    const ch = line[i];
    if (ch === '"') quoted = !quoted;
    else if ((ch === sep && !quoted) || i === line.length) {
      if (i > start) out.push({ from: start, to: i, cls: "tok-col tok-col-" + (col % 6) });
      col++;
      start = i + 1;
    }
  }
  return out;
}
