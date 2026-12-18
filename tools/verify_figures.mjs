/** Exercise the very same geometry, captions and exports as the browser. */
import fs from "node:fs/promises";
import assert from "node:assert/strict";
import path from "node:path";
import { figure, formats, plot } from "../src/figures.js";
import {
  tikz,
  mermaid,
  pythonFigure,
  tableCsv,
} from "../src/figure-exports.js";

const folder = path.resolve("artifacts", "national", "figures");
await fs.mkdir(folder, { recursive: true });
const input = await fs.readFile("src/ocr-observations.csv", "utf8");
const [columns, ...entries] = input
  .trim()
  .split(/\r?\n/)
  .map((s) => s.split(","));
const data = {
  columns,
  numeric: columns,
  rows: entries.map((row) =>
    Object.fromEntries(columns.map((c, i) => [c, row[i]])),
  ),
  count: entries.length,
};
assert.equal(data.count, 15);
const opts = {
  x: "页码",
  ys: columns.slice(1),
  z: columns[3],
  title: "逐页 OCR 词项 F1 对照",
  scale: "raw",
  orientation: "rows",
};
const methods = {};
for (const type of Object.keys(formats)) {
  const results = figure(data, { ...opts, type });
  assert.match(results.caption, /15 个观测/);
  if (type !== "table") assert.ok(plot(results).traces.length);
  if (type === "radar3d") {
    const traces = plot(results).traces.filter(
      (t) => t.mode === "lines+markers",
    );
    assert.deepEqual(
      traces.map((t) => t.z[0]),
      [0, 1, 2],
    );
    assert.ok(traces.every((t) => t.x.length === 16));
  }
  const scripts = {
    py: pythonFigure(results),
    tex: tikz(results),
    mmd: mermaid(results),
  };
  methods[type] = {
    columns: results.series.length,
    rows: results.records.length,
    caption: results.caption,
  };
  for (const [ext, script] of Object.entries(scripts)) {
    assert.ok(script.length > 70);
    await fs.writeFile(path.join(folder, type + "." + ext), script);
  }
}
const example = figure(data, { ...opts, type: "line" });
assert.equal(example.series[0].stats.low, 0.6667);
assert.equal(example.series[0].stats.maximum, "9");
assert.equal(example.series[0].stats.minimum, "13");
const columnsAsAxes = figure(data, {
  ...opts,
  type: "radar3d",
  scale: "unit",
  orientation: "columns",
  last: 5,
});
assert.equal(columnsAsAxes.series.length, 5);
assert.ok(
  columnsAsAxes.series.every((s) => s.display.every((n) => n >= 0 && n <= 1)),
);
assert.throws(
  () => figure(data, { ...opts, type: "radar3d", last: 2 }),
  /雷达图/,
);
const changed = structuredClone(data);
changed.rows[2][opts.x] = "=1+2";
assert.ok(
  tableCsv(figure(changed, { ...opts, type: "table" })).includes("'=1+2"),
);
const plain = figure(data, {
  ...opts,
  type: "line",
  title: "Value % error $_#",
});
assert.ok(tikz(plain).includes("Value \\% error \\$\\_\\#"));
await fs.writeFile(
  path.join(folder, "summary.json"),
  JSON.stringify({ tested: new Date().toISOString(), methods }, null, 2),
);
console.log(
  "Verified data, captions, geometry and exports for",
  Object.keys(formats),
);
