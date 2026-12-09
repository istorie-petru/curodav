import { test } from "node:test";
import assert from "node:assert/strict";
import { ruleSpans, csvSeparator, csvSpans } from "../src/coderules.js";

const text = (line, spans) => spans.map((s) => [line.slice(s.from, s.to), s.cls]);

test("LaTeX commands, environments, maths and comments", () => {
  const line = "\\begin{document} \\emph{x} $a+b$ % note";
  assert.deepEqual(text(line, ruleSpans("latex", line)), [
    ["\\begin{document}", "tok-head"], ["\\emph", "tok-keyword"], ["{", "tok-brace"], ["}", "tok-brace"], ["$a+b$", "tok-math"], ["% note", "tok-comment"],
  ]);
});

test("an unknown language has no colours", () => {
  assert.deepEqual(ruleSpans("plain", "anything"), []);
});

test("CSV columns keep quoted separators", () => {
  assert.equal(csvSeparator("a;b;c"), ";");
  assert.equal(csvSeparator("a,b\tc"), ",");
  const line = 'one,"two, three",four';
  assert.deepEqual(text(line, csvSpans(line, ",")), [["one", "tok-col tok-col-0"], ['"two, three"', "tok-col tok-col-1"], ["four", "tok-col tok-col-2"]]);
});
