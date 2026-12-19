/** Local citation sensitivity. No writes and no calls to a model.
 * Recompute on the induced subgraph after hiding one vertex and its
 * incident edges. All other vertices, including isolates, stay in scope.
 */
export const MAX_EXACT = 120;
export const DAMPING = 0.85;
const PRECISION = 1e6;
const rounded = (value) => Math.round(value * PRECISION);

// Dense storage is used for the vectors only. Iterations cost O(V + E).
export function citationScores(nodes, edges, removed = null) {
  const ids = nodes.map((n) => n.id).filter((id) => id !== removed);
  const N = ids.length;
  const pos = new Map(ids.map((id, i) => [id, i]));
  if (N !== pos.size) throw Error("图谱含重复节点。");
  if (!N) return new Map();
  const targets = ids.map(() => new Set());
  for (const edge of edges) {
    const i = pos.get(edge.source),
      j = pos.get(edge.target);
    if (i !== undefined && j !== undefined && i !== j) targets[i].add(j);
  }
  const out = targets.map((s) => [...s]);
  let current = new Float64Array(N).fill(1 / N),
    next = new Float64Array(N);
  // Sink mass follows the uniform restart distribution.
  for (let it = 0; it < 200; it++) {
    let sink = 0;
    for (let i = 0; i < N; i++) if (!out[i].length) sink += current[i];
    next.fill((1 - DAMPING + DAMPING * sink) / N);
    for (let i = 0; i < N; i++) {
      if (!out[i].length) continue;
      const p = (DAMPING * current[i]) / out[i].length;
      for (const j of out[i]) next[j] += p;
    }
    let error = 0;
    for (let i = 0; i < N; i++) error += Math.abs(current[i] - next[i]);
    [current, next] = [next, current];
    if (error < 1e-12) break;
  }
  return new Map(ids.map((id, i) => [id, current[i]]));
}

// Competition ranks. Removing a higher ranked node frees a place by
// construction. Exclude it from both sides before counting rank movements.
export function ranks(scores, skip = null) {
  const order = [...scores]
    .filter(([id]) => id !== skip)
    .map(([id, x]) => [id, rounded(x)])
    .sort((a, b) => b[1] - a[1]);
  const result = new Map();
  let last = null,
    rank = 0;
  for (const [i, [id, value]] of order.entries()) {
    if (value !== last) rank = i + 1;
    result.set(id, rank);
    last = value;
  }
  return result;
}

export function sensitivity({ nodes, edges }) {
  if (nodes.length > MAX_EXACT) throw Error("请先缩小图谱范围。");
  if (nodes.length < 3) throw Error("请至少选择三篇不同的论文。");
  const scores = citationScores(nodes, edges);
  const initial = ranks(scores);
  const results = new Map(
    nodes.map((n) => [
      n.id,
      {
        id: n.id,
        rank: initial.get(n.id),
        score: scores.get(n.id),
        runs: [],
      },
    ]),
  );
  const neighbors = new Map(nodes.map((n) => [n.id, new Map()]));
  for (const edge of edges) {
    if (
      edge.source !== edge.target &&
      scores.has(edge.source) &&
      scores.has(edge.target)
    )
      neighbors.get(edge.source).set(edge.target, edge);
  }
  for (const { id } of nodes) {
    const adjusted = citationScores(nodes, edges, id);
    const before = ranks(scores, id),
      after = ranks(adjusted);
    for (const [focus, score] of adjusted) {
      const out = neighbors.get(id);
      const direct = out.get(focus);
      results.get(focus).runs.push({
        removed: id,
        before: before.get(focus),
        after: after.get(focus),
        shift: before.get(focus) - after.get(focus),
        score,
        fromCiting: direct ? (DAMPING * scores.get(id)) / out.size : 0,
        citedPage: direct?.page ?? null,
      });
    }
  }
  for (const item of results.values()) {
    const { runs } = item;
    runs.sort(
      (a, b) =>
        Math.abs(b.shift) - Math.abs(a.shift) ||
        b.fromCiting - a.fromCiting ||
        Math.abs(b.score - item.score) - Math.abs(a.score - item.score),
    );
    item.min = Math.min(...runs.map((r) => r.after));
    item.max = Math.max(...runs.map((r) => r.after));
    item.changed = runs.filter((r) => r.shift).length;
    item.worst = Math.max(...runs.map((r) => Math.abs(r.shift)));
    item.stationary = runs.length - item.changed;
  }
  return results;
}

export function portableGraph(graph, data) {
  const ids = new Map(graph.nodes.map((n, i) => [n.id, i + 1]));
  return {
    scope:
      "当前所选论文的合并图。逐一移除其他节点，仅在共同节点上比较原序与新序。同分并列。不能外推全领域。",
    policy: {
      damping: DAMPING,
      teleport: "uniform",
      sink: "uniform",
      digits: 6,
      comparison: "competition-rank-on-common-vertices",
      positive_shift: "up",
    },
    nodes: graph.nodes.map((n) => ({
      id: ids.get(n.id),
      title: n.title,
      filename: n.filename,
      year: n.year,
      arxiv_id: n.arxiv_id,
    })),
    edges: graph.edges.map((e) => ({
      source: ids.get(e.source),
      target: ids.get(e.target),
      page: e.page,
      label: e.label,
    })),
    results: [...data.values()].map((r) => ({
      ...r,
      id: ids.get(r.id),
      runs: r.runs.map((t) => ({ ...t, removed: ids.get(t.removed) })),
    })),
  };
}
