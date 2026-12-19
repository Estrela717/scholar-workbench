/** Compare the production rank engine with a separately solved linear system. */
import fs from "node:fs/promises";
import assert from "node:assert/strict";
import {
  citationScores,
  portableGraph,
  ranks,
  sensitivity,
} from "../src/influence.js";

const graph = JSON.parse(
  await fs.readFile(
    new URL("../docs/benchmarks/graph.json", import.meta.url),
    "utf8",
  ),
);
const orig = JSON.stringify(graph);
const results = sensitivity(graph);
const exportFile = portableGraph(graph, results);
assert.equal(JSON.stringify(graph), orig);
assert.equal(exportFile.nodes.length, graph.nodes.length);
assert.ok(!JSON.stringify(exportFile).includes("chunk_id"));
const scores = citationScores(graph.nodes, graph.edges);
for (const n of graph.nodes)
  assert.ok(Math.abs(scores.get(n.id) - n.score) < 5.01e-7);
let tested = 0,
  matches = 0;
for (const row of graph.runs) {
  const kept = graph.nodes.filter((n) => n.id !== row.removed);
  for (const [idx, n] of kept.entries()) {
    const actual = results
      .get(n.id)
      .runs.find((r) => r.removed === row.removed);
    assert.equal(actual.before, row.before[idx]);
    assert.equal(actual.after, row.after[idx]);
    assert.equal(actual.shift, row.before[idx] - row.after[idx]);
    assert.ok(Math.abs(actual.score - row.scores[idx]) < 2e-12);
    assert.ok(actual.fromCiting >= 0);
    if (!actual.shift) matches++;
    tested++;
  }
}
assert.equal(tested, graph.nodes.length * (graph.nodes.length - 1));
const toy = [0, 1, 2, 3].map((id) => ({ id }));
const connect = (source, target) => ({ source, target });
const pair = [connect(0, 1), connect(1, 0)];
const all = citationScores(toy, pair);
const ranksWithTies = ranks(all);
assert.deepEqual([...ranksWithTies.values()], [1, 1, 3, 3]);
assert.deepEqual(citationScores(toy, [...pair, pair[1], connect(0, 0)]), all);
assert.deepEqual([...ranks(citationScores(toy, [])).values()], [1, 1, 1, 1]);
assert.deepEqual([...ranks(all, 0).values()], [1, 2, 2]);
assert.throws(() => sensitivity({ nodes: toy.slice(0, 2), edges: [] }));
assert.throws(() =>
  sensitivity({
    nodes: Array.from({ length: 121 }, (_, id) => ({ id })),
    edges: [],
  }),
);
const moved = [...results.values()].sort(
  (a, b) => b.worst - a.worst || b.changed - a.changed,
);
console.log(tested, "verified,", matches, "unchanged. Largest changes:");
for (const item of moved.slice(0, 4)) {
  const shifted = item.runs[0];
  console.log(
    graph.nodes[item.id - 1].filename,
    item.rank,
    item.changed,
    "remove",
    graph.nodes[shifted.removed - 1].filename,
    shifted.before,
    "->",
    shifted.after,
  );
}
for (const item of [...results.values()]
  .sort((a, b) => a.rank - b.rank)
  .slice(0, 3)) {
  console.log(
    graph.nodes[item.id - 1].filename,
    item.rank,
    item.changed,
    item.min,
    item.max,
  );
}
