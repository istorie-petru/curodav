import test from "node:test";
import assert from "node:assert/strict";
import { detect } from "../src/codelang.js";

const all = () => true;
const CASES = [
  ["java", 'public class Hello {\n  public static void main(String[] args) {\n    System.out.println("Hi");\n  }\n}'],
  ["python", 'def greet(name):\n    return f"Hello {name}"\n\nprint(greet("x"))'],
  ["javascript", "const total = items.map((i) => i.price);\nconsole.log(total);"],
  ["typescript", "interface User { name: string }\nconst u: User = { name: 'a' };"],
  ["sql", "SELECT name, count(*) FROM notes WHERE year > 2020 GROUP BY name;"],
  ["json", '{\n  "name": "curodav",\n  "version": 1\n}'],
  ["bash", "#!/bin/bash\nsudo apt update\necho done"],
  ["go", 'package main\n\nfunc main() {\n  x := 1\n  fmt.Println(x)\n}'],
  ["css", "body {\n  color: red;\n  margin: 0;\n}"],
];

for (const [name, code] of CASES) test(`a ${name} sample is recognised`, () => assert.equal(detect(code, all), name));

test("prose and short text stay plain", () => {
  assert.equal(detect("This is a plain sentence about a class, and a for loop in my day.", all), null);
  assert.equal(detect("x = 1", all), null);
  assert.equal(detect("no language here, just a plain block with words", all), null);
});

test("a language Prism does not have is never chosen", () => {
  assert.notEqual(detect("public class A { void f() {} }\nSystem.out.println(1);", (n) => n !== "java"), "java");
});
