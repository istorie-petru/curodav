// Which Prism grammar paints a piece of code: the fence's own word (```java) when Prism knows it, otherwise a guess from the text.
// Shared by the live editor (highlight.js) and the Markdown view (raw.js).

const ALIASES = { "c++": "cpp", "c#": "csharp", html: "markup", xml: "markup", svg: "markup", jsx: "javascript", tsx: "typescript", zsh: "bash", console: "bash", shell: "bash", sh: "bash", yml: "yaml", py: "python", js: "javascript", ts: "typescript", rb: "ruby", rs: "rust", golang: "go", md: "markdown" };

// Each language: [pattern, weight]; the best total wins, and under 3 points the text stays plain.
const SIGNS = {
  java: [[/\b(?:public|private|protected)\s+(?:static\s+)?(?:final\s+)?(?:class|interface|enum|void|int|long|boolean|double|String)\b/, 3], [/System\.(?:out|err)\.print/, 4], [/^\s*import\s+java[x]?\./m, 4], [/^\s*package\s+[\w.]+;/m, 2], [/@Override\b/, 3], [/\bString\[\]/, 2], [/\bnew\s+[A-Z]\w*(?:<[^>]*>)?\(/, 1], [/\b(?:extends|implements)\s+[A-Z]\w*/, 2], [/;\s*$/m, 1], [/\b(?:int|double|boolean|long)\s+\w+\s*=/, 1], [/\bthrows\s+\w+/, 2]],
  csharp: [[/^\s*using\s+System/m, 4], [/\bnamespace\s+[\w.]+/, 3], [/Console\.Write(?:Line)?\(/, 4], [/\b(?:public|private|internal)\s+(?:static\s+)?(?:async\s+)?(?:void|string|int|bool|class)\b/, 2], [/\bvar\s+\w+\s*=\s*new\b/, 2], [/\{\s*get;\s*(?:set;)?\s*\}/, 3]],
  cpp: [[/#include\s*<[\w./]+>/, 3], [/\bstd::/, 4], [/\bcout\s*<</, 4], [/\busing\s+namespace\b/, 3], [/\btemplate\s*</, 3]],
  c: [[/#include\s*[<"][\w./]+[>"]/, 3], [/\bint\s+main\s*\(/, 3], [/\b(?:printf|scanf|malloc|free)\s*\(/, 2], [/\bstruct\s+\w+\s*\{/, 1], [/\b(?:char|int|void)\s*\*/, 1]],
  python: [[/^\s*def\s+\w+\s*\(.*\)\s*(?:->\s*[\w\[\], .]+)?:\s*$/m, 4], [/^\s*(?:from\s+[\w.]+\s+)?import\s+[\w., ]+\s*$/m, 2], [/^\s*(?:if|elif|else|for|while|try|except|with|class)\b[^\n]*:\s*$/m, 2], [/\bself\.\w+/, 2], [/^\s*@\w+/m, 1], [/\bprint\(/, 1], [/\b(?:True|False|None)\b/, 1], [/\bf["']/, 1]],
  javascript: [[/\b(?:const|let)\s+[\w{[]/, 2], [/=>/, 1], [/\bfunction\s*\w*\s*\(/, 2], [/console\.(?:log|error)\(/, 3], [/\b(?:document|window)\.\w+/, 2], [/^\s*(?:import\s.+\sfrom\s|export\s)/m, 3], [/\brequire\(/, 2], [/===|!==/, 1], [/\bawait\b/, 1]],
  typescript: [[/:\s*(?:string|number|boolean|void|any|unknown)\b/, 3], [/\binterface\s+\w+\s*\{/, 3], [/\btype\s+\w+\s*=/, 3], [/\b(?:const|let)\s+\w+\s*:\s*\w/, 3], [/<[A-Z]\w*(?:\[\])?>/, 1], [/\bas\s+(?:const|\w+)\b/, 1], [/\benum\s+\w+\s*\{/, 2]],
  go: [[/^\s*package\s+\w+\s*$/m, 3], [/\bfunc\s+(?:\(\w+\s+\*?\w+\)\s*)?\w+\s*\(/, 3], [/:=/, 2], [/\bfmt\.\w+\(/, 3], [/^\s*import\s+\(/m, 2]],
  rust: [[/\bfn\s+\w+\s*[(<]/, 3], [/\blet\s+mut\b/, 3], [/\bprintln!\(/, 4], [/\bimpl\b|\bpub\s+(?:fn|struct)/, 2], [/::\w+\(/, 1], [/->\s*(?:Result|Option|&|\w+)\b/, 1]],
  php: [[/<\?php/, 5], [/\$\w+\s*=/, 2], [/\becho\s/, 1], [/->\w+\(/, 1]],
  ruby: [[/^\s*def\s+\w+[?!]?(?:\([^)]*\))?\s*$/m, 3], [/^\s*end\s*$/m, 3], [/\bputs\s+/, 2], [/\battr_(?:reader|accessor)\b/, 3], [/\bdo\s*\|\w+\|/, 3], [/@\w+\s*=/, 1], [/^\s*require\s+['"]/m, 2]],
  bash: [[/^#!\s*\/(?:usr\/)?bin\/(?:env\s+)?(?:ba|z)?sh/, 5], [/^\s*\$\s+\S/m, 3], [/^\s*(?:sudo|apt|apt-get|pacman|npm|pip|git|cd|ls|mkdir|chmod|curl|wget|export|echo|cat|grep)\s/m, 2], [/\s\|\s\w+/, 1], [/\$\{?\w+\}?/, 1], [/^\s*(?:if|for|while)\b.*;\s*(?:then|do)\s*$/m, 3], [/^\s*fi\s*$/m, 2]],
  sql: [[/\bselect\b[\s\S]+\bfrom\b/i, 4], [/\binsert\s+into\b/i, 4], [/\bcreate\s+table\b/i, 4], [/\bupdate\s+\w+\s+set\b/i, 4], [/\bdelete\s+from\b/i, 4], [/\b(?:where|group\s+by|order\s+by|inner\s+join|left\s+join)\b/i, 2]],
  css: [[/[.#]?[\w-]+(?:\s*[>+~,]\s*[.#]?[\w-]+)*\s*\{[^{}]*:[^{}]*;[^{}]*\}/, 4], [/^\s*[\w-]+\s*:\s*[^;{}\n]+;\s*$/m, 1], [/@media\b|@import\b|:root\b/, 3]],
  markup: [[/<!doctype\s+html/i, 5], [/<\/?(?:div|span|p|a|ul|li|html|head|body|script|style|table|tr|td|h[1-6]|img|input|button|form|section|nav)\b[^>]*>/i, 3], [/<\w[\w:-]*(?:\s+[\w:-]+(?:=(?:"[^"]*"|'[^']*'))?)*\s*\/?>/, 1], [/<\?xml\b/, 5]],
  yaml: [[/^---\s*$/m, 1], [/^(?:[\w-]+:(?:\s+\S.*)?)\s*$/m, 1], [/^\s*-\s+[\w-]+:\s+\S/m, 2], [/^\s*-\s+\S/m, 1]],
};

function jsonLike(code) {
  const t = code.trim();
  if (!/^[[{]/.test(t) || !/[\]}]$/.test(t)) return false;
  try {
    JSON.parse(t);
    return true;
  } catch {
    return /^\{\s*"[^"\n]+"\s*:/.test(t) && /"\s*:\s*(?:"|\d|true|false|null|\[|\{)/.test(t);
  }
}

export function detect(code, known) {
  if (!code || code.trim().length < 12) return null;
  if (known("json") && jsonLike(code)) return "json";
  let best = null;
  let top = 2;
  const scores = {};
  for (const [name, signs] of Object.entries(SIGNS)) {
    if (!known(name)) continue;
    let score = 0;
    for (const [re, weight] of signs) if (re.test(code)) score += weight;
    scores[name] = score;
  }
  if (scores.typescript > 3 && scores.javascript !== undefined) scores.typescript += scores.javascript;
  if (scores.cpp > 3 && scores.c !== undefined) scores.cpp += scores.c;
  if (scores.csharp > 3 && scores.java !== undefined) scores.java = Math.max(0, scores.java - 3);
  if (scores.markup > 3 && scores.yaml) scores.yaml = 0;
  for (const [name, score] of Object.entries(scores)) {
    if (score > top) {
      top = score;
      best = name;
    }
  }
  if (best === "yaml" && code.trim().split("\n").filter((l) => /^[\w-]+:\s|^\s*-\s/.test(l)).length < 3) return null;
  return best;
}

export function grammarFor(Prism, language, code) {
  if (!Prism) return null;
  const known = (name) => !!Prism.languages[name];
  let name = String(language || "").trim().toLowerCase();
  name = ALIASES[name] || name;
  if (!name || name === "plaintext" || name === "text" || name === "plain") name = detect(code, known);
  return name && known(name) ? { name, grammar: Prism.languages[name] } : null;
}

// Prism's token tree as flat spans: { from, to, classes } with offsets into the code.
export function tokenSpans(tokens, offset, out, parentTypes) {
  let at = offset;
  for (const token of tokens) {
    if (typeof token === "string") {
      at += token.length;
      continue;
    }
    const types = parentTypes.concat(token.type, token.alias || []);
    const inner = Array.isArray(token.content) ? token.content : [String(token.content)];
    out.push({ from: at, to: at + token.length, classes: "token " + types.join(" ") });
    tokenSpans(inner, at, out, types);
    at += token.length;
  }
}

export function spansFor(Prism, language, code) {
  const found = grammarFor(Prism, language, code);
  if (!found) return [];
  const out = [];
  tokenSpans(Prism.tokenize(code, found.grammar), 0, out, []);
  return out;
}
