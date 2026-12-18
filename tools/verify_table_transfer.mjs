import assert from "node:assert/strict";
import {
  initialTable,
  proofRecord,
  scalar,
  validRow,
  selectedTable,
  csvRow,
} from "../src/table-data.js";
for (const s of [
  "3.3 · 10¹⁸",
  "10!",
  "4-5",
  "",
  "100ms",
  "<2",
  "NaN",
  "1e309",
  "=4+3",
  "−23",
])
  assert.equal(scalar(s), false);
for (const s of ["0", "-.5", "10.32%", "-33", "1e-9"]) assert.ok(scalar(s));
assert.equal(csvRow(["=1+1", "-2", 'a"b']), '"\'=1+1","-2","a""b"');
const table = {
  col_count: 3,
  rows: [
    ["Run", "metric", "metric"],
    ["A", "1", "2.4"],
    ["B", "3", "41°"],
    ["C", "6", "5.1"],
  ],
  mode: "ocr_grid",
  printed_number: "7",
};
const { rows, names, x, ys } = initialTable(table);
assert.equal(new Set(names).size, 3);
assert.deepEqual(ys, [1, 2]);
assert.ok(!validRow(rows[2], x, ys));
assert.throws(() => selectedTable(rows, names, [1, 2], x, ys), /非数值/);
rows[2][2] = "4.1";
const indices = [1, 2, 3];
const selected = selectedTable(rows, names, indices, x, ys);
const result = proofRecord({
  table,
  doc: { id: "sample" },
  page: 9,
  index: 0,
  names,
  rows,
  indices,
  x,
  ys,
  selected,
});
assert.equal(result.cells[1][2].value, "4.1");
assert.equal(result.cells[1][2].recognized, "41°");
assert.deepEqual(result.edits, [
  { row: 3, col: 3, before: "41°", after: "4.1" },
]);
assert.equal(result.source.printed_number, "7");
assert.deepEqual(result.excluded, [1]);
rows[2][2] = "4.1%";
assert.throws(() => selectedTable(rows, names, [1, 2], x, ys), /百分数/);
console.log(
  "Table checks passed: OCR, annotations, units, CSV and edit history.",
);
