import { existsSync, readFileSync } from "node:fs";
import assert from "node:assert/strict";
import { typeset } from "../src/formula-preview.js";

const examples = [
  String.raw`\begin{align*}X &= Y \\ Y &= Z \end{align*}`,
  String.raw`$$L = \sqrt{2}$$
$$P = \frac{1}{3}$$`,
  String.raw`\begin{equation*}u = v\end{equation*}`,
  String.raw`\[\mathrm{Attention}(Q,K,V)=\mathrm{softmax}(\frac{QK^T}{\sqrt{d_k}})V\]`,
  String.raw`\[x\]\[y\]`,
];
for (const source of examples) {
  assert(typeset(source)?.includes("katex-display"), source);
}
assert.equal(typeset("x_{{unmatched"), null);
assert.equal(typeset("a".repeat(6001)), null);
assert.equal(typeset(""), null);
assert(!typeset(String.raw`\href{javascript:alert(1)}{link}`)?.includes("<a "));
assert(
  !typeset(String.raw`\includegraphics{https://example.org/track}`)?.includes(
    "<img ",
  ),
);
console.log(
  "Preview syntax, error boundaries and disabled external links passed.",
);
const report = "artifacts/national/tables-formulas.json";
if (existsSync(report)) {
  const cases = JSON.parse(readFileSync(report, "utf8"))
    .papers.flatMap((paper) => paper.pages)
    .flatMap((page) => page.formula || [])
    .filter((row) => row.latex);
  let count = 0;
  for (const row of cases) {
    assert(typeset(row.latex), row.name);
    for (const entry of row.alternatives || []) {
      assert(typeset(entry.latex), row.name + " " + entry.model);
      if (entry.sha256) assert.equal(entry.sha256, row.sha256);
      count++;
    }
  }
  console.log(count, "model outputs from verified input regions.");
  console.log(
    "Previewed",
    cases.length,
    "local crops. Rendering alone does not certify correctness.",
  );
}
