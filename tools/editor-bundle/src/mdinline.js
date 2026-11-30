// Inline Curodav Markdown: runs (text or one atom, with the marks on it) to and from Markdown. Mirrors
// webapp/src/notebook_markdown_inline.py rule for rule, so both sides write the same text.
import CODES from "../../../webapp/src/static/icons/lucide-codepoints.json" with { type: "json" };

export const COLORS = ["red", "orange", "yellow", "green", "teal", "blue", "purple", "pink", "gray"];
const RANK = ["link", "color", "underline", "bold", "italic", "strike", "sub", "sup", "code"];
const DELIMS = { bold: "**", italic: "*", strike: "~~", sub: "~", sup: "^" };
const PUNCT = new Set("!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~");
const isWs = (ch) => ch === " " || ch === "\t" || ch === "\n";
const isAlnum = (ch) => !!ch && /[\p{L}\p{N}]/u.test(ch);

export const ICON_BY_NAME = new Map(Object.entries(CODES).map(([name, code]) => [name, String.fromCodePoint(code)]));
export const ICON_BY_CHAR = new Map([...ICON_BY_NAME].map(([name, ch]) => [ch, name]));
const ICON_NAME = /:([a-z0-9]+(?:-[a-z0-9]+)*):/g;
const ICON_AT = /:([a-z0-9]+(?:-[a-z0-9]+)*):/y;

// Marks are strings: "bold", "color:red", "link:<href>".
export const markKind = (m) => (m.indexOf(":") === -1 ? m : m.slice(0, m.indexOf(":")));
export const markValue = (m) => m.slice(m.indexOf(":") + 1);
const rank = (m) => RANK.indexOf(markKind(m));
const byOpenOrder = (extent) => (a, b) => extent(b) - extent(a) || rank(a) - rank(b) || (a < b ? -1 : a > b ? 1 : 0);

export const textRun = (text, marks = []) => ({ text, marks: new Set(marks) });
export const atomRun = (atom, marks = [], attrs = {}) => ({ atom, marks: new Set(marks), ...attrs });
const isText = (r) => r.atom === undefined;
const sameMarks = (a, b) => a.size === b.size && [...a].every((m) => b.has(m));

export function merge(runs) {
  const out = [];
  for (const run of runs) {
    if (isText(run) && !run.text) continue;
    const last = out[out.length - 1];
    if (last && isText(run) && isText(last) && sameMarks(last.marks, run.marks)) out[out.length - 1] = textRun(last.text + run.text, run.marks);
    else out.push(run);
  }
  return out;
}

const edgeMark = (m) => DELIMS[markKind(m)] !== undefined || m === "color:yellow";

function trimMark(runs, mark) {
  const out = [];
  let i = 0;
  while (i < runs.length) {
    if (!runs[i].marks.has(mark)) {
      out.push(runs[i]);
      i += 1;
      continue;
    }
    let j = i;
    while (j < runs.length && runs[j].marks.has(mark)) j += 1;
    const span = runs.slice(i, j);
    const without = (r) => new Set([...r.marks].filter((m) => m !== mark));
    const lead = [];
    while (span.length && isText(span[0]) && /^[ \t]/.test(span[0].text)) {
      const stripped = span[0].text.replace(/^[ \t]+/, "");
      lead.push(textRun(span[0].text.slice(0, span[0].text.length - stripped.length), without(span[0])));
      if (stripped) span[0] = textRun(stripped, span[0].marks);
      else span.shift();
    }
    const tail = [];
    while (span.length && isText(span[span.length - 1]) && /[ \t]$/.test(span[span.length - 1].text)) {
      const last = span[span.length - 1];
      const stripped = last.text.replace(/[ \t]+$/, "");
      tail.unshift(textRun(last.text.slice(stripped.length), without(last)));
      if (stripped) span[span.length - 1] = textRun(stripped, last.marks);
      else span.pop();
    }
    out.push(...lead, ...span, ...tail);
    i = j;
  }
  return out;
}

export function tidy(runs) {
  let out = merge(runs.map((r) => (isText(r) ? r : { ...r, marks: r.atom === "br" ? new Set() : new Set([...r.marks].filter((m) => m !== "code")) })));
  out = merge(out.map((run, n) => {
    if (!isText(run)) return run;
    let text = run.text;
    if (n === 0 || out[n - 1].atom === "br") text = text.replace(/^[ \t]+/, "");
    if (n === out.length - 1 || out[n + 1].atom === "br") text = text.replace(/[ \t]+$/, "");
    return textRun(text, run.marks);
  }));
  while (out.length && out[out.length - 1].atom === "br") out.pop();
  const marks = [...new Set(out.flatMap((r) => [...r.marks].filter(edgeMark)))].sort((a, b) => rank(a) - rank(b) || (a < b ? -1 : 1));
  for (const mark of marks) out = trimMark(out, mark);
  return merge(out.map((r) => (isText(r) && !r.text.replace(/[ \t]/g, "") ? textRun(r.text, [...r.marks].filter((m) => !edgeMark(m))) : r)));
}

// ---- Runs -> Markdown ----

export class Context {
  constructor({ brk = "\\\n", lineStart = true, cell = false, quote = false } = {}) {
    Object.assign(this, { brk, lineStart, cell, quote });
  }
}

const LINE_START = /^(#{1,6}(?=[ \t]|$)|>|[-+](?=[ \t-]|$)|:::|-- )/;
const ORDERED_START = /^(\d{1,9})([.)])(?=[ \t]|$)/;

export function escapeText(text, ctx, atLineStart) {
  const iconColons = new Set();
  for (const m of text.matchAll(ICON_NAME)) if (ICON_BY_NAME.has(m[1])) iconColons.add(m.index);
  const chars = [...text];
  const out = [];
  let offset = 0;
  chars.forEach((ch, k) => {
    const i = offset;
    offset += ch.length;
    const prev = k ? chars[k - 1] : "";
    const next = k + 1 < chars.length ? chars[k + 1] : "";
    if (ICON_BY_CHAR.has(ch)) out.push(`:${ICON_BY_CHAR.get(ch)}:`);
    else if (iconColons.has(i) || "\\*`[]~^".includes(ch)) out.push("\\" + ch);
    else if (ch === "_" && !(isAlnum(prev) && isAlnum(next))) out.push("\\_");
    else if (ch === "=" && (prev === "=" || next === "=")) out.push(next === "=" ? "\\=" : "=");
    else if (ch === "<" && (/\p{L}/u.test(next) || next === "/" || next === "!")) out.push("\\<");
    else if (ch === "|" && ctx.cell) out.push("\\|");
    else out.push(ch);
  });
  let s = out.join("");
  if (atLineStart && ctx.lineStart) s = escapeLineStart(s, ctx);
  return s;
}

function escapeLineStart(s, ctx) {
  let m = ORDERED_START.exec(s);
  if (m) return m[1] + "\\" + s.slice(m[1].length);
  m = LINE_START.exec(s);
  if (m) return m[1] === "-- " && !ctx.quote ? s : "\\" + s;
  return s;
}

export function escapedAt(s, i) {
  let k = i - 1;
  let count = 0;
  while (k >= 0 && s[k] === "\\") {
    count += 1;
    k -= 1;
  }
  return count % 2 === 1;
}

function codeSpan(text) {
  const longest = Math.max(0, ...(text.match(/`+/g) || []).map((m) => m.length));
  const fence = "`".repeat(longest + 1);
  const pad = text.startsWith("`") || text.endsWith("`") || (text.startsWith(" ") && text.endsWith(" ") && text.trim()) ? " " : "";
  return `${fence}${pad}${text}${pad}${fence}`;
}

const linkDest = (href) => (/[\s()<>]/.test(href) ? "<" + href.replace(/</g, "%3C").replace(/>/g, "%3E") + ">" : href);

function opener(mark) {
  const kind = markKind(mark);
  if (DELIMS[kind] !== undefined) return DELIMS[kind];
  return mark === "color:yellow" ? "==" : "[";
}

function closer(mark) {
  const kind = markKind(mark);
  if (DELIMS[kind] !== undefined) return DELIMS[kind];
  if (kind === "color") return markValue(mark) === "yellow" ? "==" : "]{." + markValue(mark) + "}";
  if (kind === "underline") return "]{.underline}";
  if (kind === "link") return "](" + linkDest(markValue(mark)) + ")";
  return "";
}

function autolink(runs, i, mark) {
  const run = runs[i];
  const href = markValue(mark);
  return isText(run) && run.marks.size === 1 && run.marks.has(mark) && run.text === href && /^(https?:\/\/|mailto:)\S+$/.test(href)
    && (i + 1 >= runs.length || !runs[i + 1].marks.has(mark)) && (i === 0 || !runs[i - 1].marks.has(mark));
}

const isEdge = edgeMark;

export function writeRuns(input, ctx, atomWriter) {
  const runs = tidy(input);
  const out = [];
  const stack = [];
  let lineStart = true;
  let textAt = -1;
  const extentAt = (i) => (mark) => {
    let j = i;
    while (j < runs.length && runs[j].marks.has(mark)) j += 1;
    return j - i;
  };
  // An `=` written next to another `=` is escaped so it never joins a highlight marker.
  const emit = (piece, text = false) => {
    if (!piece) return;
    const tail = out[out.length - 1];
    if (piece.startsWith("=") && tail && tail.endsWith("=") && !escapedAt(tail, tail.length - 1)) {
      if (text) piece = "\\" + piece;
      else if (textAt === out.length - 1) out[out.length - 1] = tail.slice(0, -1) + "\\=";
    }
    out.push(piece);
    if (text) textAt = out.length - 1;
  };
  // A delimiter cannot close after a space, so trailing spaces move outside it.
  const close = (mark) => {
    if (isEdge(mark) && out.length && textAt === out.length - 1) {
      const tail = out[out.length - 1];
      const stripped = tail.replace(/[ \t]+$/, "");
      if (stripped !== tail && !stripped.endsWith("\\")) {
        out[out.length - 1] = stripped;
        emit(closer(mark));
        emit(tail.slice(stripped.length), true);
        return;
      }
    }
    emit(closer(mark));
  };
  runs.forEach((run, i) => {
    const needed = run.marks;
    let keep = 0;
    while (keep < stack.length && needed.has(stack[keep])) keep += 1;
    for (const mark of stack.slice(keep).reverse()) close(mark);
    stack.length = keep;
    const opening = [...needed].filter((m) => !stack.includes(m) && m !== "code").sort(byOpenOrder(extentAt(i)));
    const link = opening.find((m) => markKind(m) === "link");
    if (link && autolink(runs, i, link)) {
      emit("<" + run.text + ">");
      lineStart = false;
      return;
    }
    let body = isText(run) ? run.text : "";
    for (const mark of opening) {
      if (isEdge(mark) && isText(run) && !needed.has("code") && /^[ \t]/.test(body)) {
        const lead = /^[ \t]+/.exec(body)[0];
        emit(lead, true);
        body = body.slice(lead.length);
      }
      emit(opener(mark));
      stack.push(mark);
    }
    if (!isText(run)) {
      if (run.atom === "br") {
        emit(ctx.brk);
        lineStart = true;
      } else {
        emit(atomWriter(run));
        lineStart = false;
      }
      return;
    }
    if (needed.has("code")) {
      const code = codeSpan(body);
      emit(ctx.cell ? code.replace(/\|/g, "\\|") : code);
    } else {
      let text = escapeText(body, ctx, lineStart && !opening.length);
      if (i < runs.length - 1 && /[@$!]$/.test(text) && !escapedAt(text, text.length - 1)) text = text.slice(0, -1) + "\\" + text.slice(-1);
      if (text.startsWith(":") && !opening.length && i && runs[i - 1].atom === "note") {
        const first = String.fromCodePoint(body.codePointAt(0));
        text = ICON_BY_CHAR.has(first) ? first + escapeText(body.slice(first.length), ctx, false) : "\\" + text;
      }
      emit(text, true);
    }
    lineStart = false;
  });
  for (const mark of stack.slice().reverse()) close(mark);
  return out.join("");
}

// ---- Markdown -> runs ----

const MARK_OF = { "*": { 1: "italic", 2: "bold" }, _: { 1: "italic", 2: "bold" }, "~": { 1: "sub", 2: "strike" }, "^": { 1: "sup" }, "=": { 2: "color:yellow" } };

function use(char, open, close) {
  if (char === "^") return 1;
  if (char === "=") return open >= 2 && close >= 2 ? 2 : 0;
  return open >= 2 && close >= 2 ? 2 : 1;
}

export const unescape = (s) => s.replace(/\\([!-/:-@[-`{-~])/g, "$1");

function findClose(s, start) {
  let depth = 0;
  let i = start;
  while (i < s.length) {
    const ch = s[i];
    if (ch === "\\") {
      i += 2;
      continue;
    }
    if (ch === "`") {
      const run = /^`+/.exec(s.slice(i))[0].length;
      const re = new RegExp("(?<!`)" + "`".repeat(run) + "(?!`)", "g");
      re.lastIndex = i + run;
      const m = re.exec(s);
      i = m ? m.index + run : i + run;
      continue;
    }
    if (ch === "[") depth += 1;
    else if (ch === "]") {
      depth -= 1;
      if (depth === 0) return i;
    }
    i += 1;
  }
  return -1;
}

export function firstUnescaped(s, target, start = 0) {
  let i = start;
  while (i < s.length) {
    if (s[i] === "\\") {
      i += 2;
      continue;
    }
    if (s.startsWith(target, i)) return i;
    i += 1;
  }
  return -1;
}

export class Reader {
  constructor(refs = new Set()) {
    this.refs = refs;
  }

  read(s) {
    return merge(this.flatten(this.nodes(s), new Set()));
  }

  nodes(s) {
    const nodes = [];
    let text = [];
    let i = 0;
    const n = s.length;
    const flush = () => {
      if (text.length) {
        nodes.push({ t: "text", text: text.join("") });
        text = [];
      }
    };
    while (i < n) {
      const ch = s[i];
      if (ch === "\\" && s[i + 1] === "\n") {
        flush();
        nodes.push({ t: "atom", run: atomRun("br") });
        i += 2;
        continue;
      }
      if (ch === "\\" && i + 1 < n && PUNCT.has(s[i + 1])) {
        text.push(s[i + 1]);
        i += 2;
        continue;
      }
      if (ch === "\n") {
        while (text.length && (text[text.length - 1] === " " || text[text.length - 1] === "\t")) text.pop();
        flush();
        nodes.push({ t: "atom", run: atomRun("br") });
        i += 1;
        continue;
      }
      if (ch === "`") {
        const run = /^`+/.exec(s.slice(i))[0].length;
        const re = new RegExp("(?<!`)" + "`".repeat(run) + "(?!`)", "g");
        re.lastIndex = i + run;
        const m = re.exec(s);
        if (m) {
          let code = s.slice(i + run, m.index).replace(/\n/g, " ");
          if (code.length > 1 && code.startsWith(" ") && code.endsWith(" ") && code.trim()) code = code.slice(1, -1);
          flush();
          nodes.push({ t: "runs", runs: [textRun(code, ["code"])] });
          i = m.index + run;
          continue;
        }
        text.push("`".repeat(run));
        i += run;
        continue;
      }
      if (ch === "<") {
        let m = /^<br\s*\/?>/i.exec(s.slice(i));
        if (m) {
          flush();
          nodes.push({ t: "atom", run: atomRun("br") });
          i += m[0].length;
          continue;
        }
        m = /^<((?:https?:\/\/|mailto:)[^\s<>]+)>/.exec(s.slice(i));
        if (m) {
          flush();
          nodes.push({ t: "runs", runs: [textRun(m[1], ["link:" + m[1]])] });
          i += m[0].length;
          continue;
        }
      }
      if (ch === "!" && s.startsWith("![[", i)) {
        const end = firstUnescaped(s, "]]", i + 3);
        if (end !== -1 && !s.slice(i + 3, end).includes("\n")) {
          flush();
          nodes.push({ t: "atom", run: this.wikilink(s.slice(i + 3, end)) });
          i = end + 2;
          continue;
        }
      }
      if (ch === "[" && s.startsWith("[[", i)) {
        const end = firstUnescaped(s, "]]", i + 2);
        const inner = end !== -1 ? s.slice(i + 2, end) : "";
        if (end !== -1 && inner && !inner.includes("\n") && firstUnescaped(inner, "[") === -1 && firstUnescaped(inner, "]") === -1) {
          flush();
          nodes.push({ t: "atom", run: this.wikilink(inner) });
          i = end + 2;
          continue;
        }
      }
      if (ch === "[" && s.startsWith("[^", i)) {
        const m = /^\[\^([^\]\s]+)\]/.exec(s.slice(i));
        if (m && this.refs.has(m[1])) {
          flush();
          nodes.push({ t: "atom", run: atomRun("ref", [], { label: m[1] }) });
          i += m[0].length;
          continue;
        }
      }
      if ((ch === "@" || ch === "$") && s[i + 1] === "[") {
        const end = firstUnescaped(s, "]", i + 2);
        if (end !== -1 && !s.slice(i + 2, end).includes("\n") && s.slice(i + 2, end).trim()) {
          flush();
          nodes.push({ t: "atom", run: this.mention(ch, unescape(s.slice(i + 2, end))) });
          i = end + 1;
          continue;
        }
      }
      if (ch === "[") {
        const end = findClose(s, i);
        if (end !== -1) {
          const inner = s.slice(i + 1, end);
          const after = s.slice(end + 1);
          const cls = /^\{\.([\w-]+)\}/.exec(after);
          if (cls) {
            const mark = cls[1] === "underline" ? "underline" : COLORS.includes(cls[1]) ? "color:" + cls[1] : null;
            flush();
            const runs = this.read(inner);
            nodes.push({ t: "runs", runs: mark ? runs.map((r) => ({ ...r, marks: new Set([...r.marks, mark]) })) : runs });
            i = end + 1 + cls[0].length;
            continue;
          }
          const dest = linkDestination(after);
          if (dest) {
            flush();
            nodes.push({ t: "runs", runs: this.read(inner).map((r) => ({ ...r, marks: new Set([...r.marks, "link:" + dest.href]) })) });
            i = end + 1 + dest.length;
            continue;
          }
        }
        text.push("[");
        i += 1;
        continue;
      }
      if (ch === ":") {
        ICON_AT.lastIndex = i;
        const m = ICON_AT.exec(s);
        if (m && ICON_BY_NAME.has(m[1])) {
          text.push(ICON_BY_NAME.get(m[1]));
          i += m[0].length;
          continue;
        }
      }
      if ("*_~^=".includes(ch)) {
        let run = 1;
        while (s[i + run] === ch) run += 1;
        const prev = i ? s[i - 1] : "";
        const next = i + run < n ? s[i + run] : "";
        let canOpen = next !== "" && !isWs(next);
        let canClose = prev !== "" && !isWs(prev);
        if (ch === "_") {
          canOpen = canOpen && !isAlnum(prev);
          canClose = canClose && !isAlnum(next);
        }
        if (ch === "=" && run < 2) canOpen = canClose = false;
        if (canOpen || canClose) {
          flush();
          nodes.push({ t: "delim", char: ch, count: run, canOpen, canClose, length: run });
          i += run;
          continue;
        }
        text.push(ch.repeat(run));
        i += run;
        continue;
      }
      const cp = s.codePointAt(i);
      const char = String.fromCodePoint(cp);
      text.push(char);
      i += char.length;
    }
    flush();
    return emphasis(nodes);
  }

  wikilink(inner) {
    let target = inner;
    let alias = "";
    const bar = firstUnescaped(inner, "|");
    if (bar !== -1) {
      target = inner.slice(0, bar);
      alias = inner.slice(bar + 1);
    }
    let heading = "";
    const hash = firstUnescaped(target, "#");
    if (hash !== -1) {
      heading = target.slice(hash + 1);
      target = target.slice(0, hash);
    }
    return atomRun("wikilink", [], { title: unescape(target).trim(), heading: unescape(heading).trim(), label: unescape(alias) });
  }

  mention(trigger, label) {
    if (trigger === "@") return atomRun("mention", [], { kind: "contact", label });
    const m = /^(.*),\s*(\d{4}-\d{2}-\d{2})$/s.exec(label);
    if (m) return atomRun("mention", [], { kind: "event", label: m[1].trim(), date: m[2] });
    return atomRun("mention", [], { kind: "task", label });
  }

  flatten(nodes, marks) {
    const out = [];
    for (const node of nodes) {
      if (node.t === "text") out.push(textRun(node.text, marks));
      else if (node.t === "delim") out.push(textRun(node.char.repeat(node.count), marks));
      else if (node.t === "atom") out.push({ ...node.run, marks: new Set([...node.run.marks, ...marks]) });
      else if (node.t === "runs") out.push(...node.runs.map((r) => ({ ...r, marks: new Set([...r.marks, ...marks]) })));
      else if (node.t === "span") out.push(...this.flatten(node.children, new Set([...marks, node.mark])));
    }
    return out;
  }
}

function linkDestination(after) {
  const m = /^\(\s*<([^<>\n]*)>(?:\s+"(?:[^"\\]|\\.)*")?\s*\)/.exec(after) || /^\(\s*([^\s()]*)(?:\s+"(?:[^"\\]|\\.)*")?\s*\)/.exec(after);
  return m ? { href: unescape(m[1]), length: m[0].length } : null;
}

// CommonMark's rule: a run that can both open and close does not pair with one when their lengths add up to a multiple of three.
function ruleOfThree(open, close) {
  const both = open.canClose || close.canOpen;
  return both && (open.length + close.length) % 3 === 0 && !(open.length % 3 === 0 && close.length % 3 === 0);
}

function emphasis(nodes) {
  const stack = [];
  let i = 0;
  while (i < nodes.length) {
    const node = nodes[i];
    if (node.t !== "delim") {
      i += 1;
      continue;
    }
    let matched = false;
    if (node.canClose && !(i > 0 && nodes[i - 1].t === "delim")) {
      let k = stack.length - 1;
      while (k >= 0 && (nodes[stack[k]].char !== node.char || ruleOfThree(nodes[stack[k]], node))) k -= 1;
      if (k >= 0) {
        const oi = stack[k];
        const open = nodes[oi];
        const amount = use(node.char, open.count, node.count);
        const mark = amount && MARK_OF[node.char][amount];
        if (mark) {
          const span = { t: "span", mark, children: nodes.slice(oi + 1, i) };
          nodes.splice(oi + 1, i - oi - 1, span);
          i = oi + 2;
          open.count -= amount;
          node.count -= amount;
          stack.length = k + 1;
          if (open.count === 0) {
            nodes.splice(oi, 1);
            stack.pop();
            i -= 1;
          }
          if (node.count === 0) nodes.splice(i, 1);
          matched = true;
        }
      }
    }
    if (matched) continue;
    if (node.canOpen && node.count) stack.push(i);
    i += 1;
  }
  return nodes;
}

// ---- Runs -> editor HTML (for figure captions and endnote text, which the editor keeps as HTML) ----

const TAGS = { bold: "strong", italic: "em", strike: "s", underline: "u", code: "code", sub: "sub", sup: "sup" };
export const escapeHtml = (text) => String(text).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
export const escapeAttr = (text) => escapeHtml(text).replace(/"/g, "&quot;").replace(/'/g, "&#x27;");

export function runsToHtml(input, atomHtml) {
  const runs = merge(input);
  const out = [];
  const stack = [];
  const extentAt = (i) => (mark) => {
    let j = i;
    while (j < runs.length && runs[j].marks.has(mark)) j += 1;
    return j - i;
  };
  const open = (m) => (markKind(m) === "link" ? `<a href="${escapeAttr(markValue(m))}">` : markKind(m) === "color" ? `<mark class="nb-hl-${markValue(m)}">` : `<${TAGS[m]}>`);
  const close = (m) => (markKind(m) === "link" ? "</a>" : markKind(m) === "color" ? "</mark>" : `</${TAGS[m]}>`);
  runs.forEach((run, i) => {
    let keep = 0;
    while (keep < stack.length && run.marks.has(stack[keep])) keep += 1;
    for (const m of stack.slice(keep).reverse()) out.push(close(m));
    stack.length = keep;
    for (const m of [...run.marks].filter((x) => !stack.includes(x)).sort(byOpenOrder(extentAt(i)))) {
      out.push(open(m));
      stack.push(m);
    }
    if (!isText(run)) out.push(run.atom === "br" ? "<br>" : atomHtml(run));
    else out.push(escapeHtml(run.text));
  });
  for (const m of stack.slice().reverse()) out.push(close(m));
  return out.join("");
}
