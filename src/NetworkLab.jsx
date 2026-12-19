import { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowRight,
  ArrowUpRight,
  BookOpen,
  CalendarRange,
  ChevronRight,
  Download,
  Focus,
  GitBranch,
  Info,
  Loader2,
  Minus,
  Network,
  PenLine,
  Plus,
  RefreshCw,
  Search,
  ShieldCheck,
  Sparkles,
  Telescope,
  X,
} from "lucide-react";
import { brief, label, post, saveFile } from "./client";
import { layout, sortRank, palette, compactName } from "./network-layout";
import { PaperPicker } from "./PaperPicker";
import { InfluenceCheck } from "./InfluenceCheck";
import "./network.css";

const city = (n, d) => (d ? Number(n).toFixed(d) : n);
const ink = "#153b44";
const edgeColor = { in: "#ae7443", out: "#217e70", norm: "#9ab1b2" };
function Topology({ graph, active, pick, openEdge, timeline, neighborhood }) {
  const [hover, over] = useState(null),
    [zoom, scale] = useState(1),
    [pan, move] = useState([0, 0]),
    [drag, grab] = useState(false);
  const svg = useRef(),
    origin = useRef();
  const visible = useMemo(() => {
    if (!neighborhood || !active) return graph;
    const edges = graph.edges.filter(
      (e) => e.source === active.id || e.target === active.id,
    );
    const near = new Set([
      active.id,
      ...edges.flatMap((e) => [e.source, e.target]),
    ]);
    return { nodes: graph.nodes.filter((p) => near.has(p.id)), edges };
  }, [graph, active?.id, neighborhood]);
  const { pts, lines, w, h, years } = useMemo(
    () => layout(visible.nodes, visible.edges, timeline),
    [visible, timeline],
  );
  function reset() {
    scale(1);
    move([0, 0]);
  }
  useEffect(reset, [timeline, neighborhood, graph]);
  const selected = hover || active?.id;
  const side = (e) =>
    e.target === selected ? "in" : e.source === selected ? "out" : "norm";
  const near = new Set([
    selected,
    ...lines
      .filter((e) => side(e) !== "norm")
      .flatMap((e) => [e.target, e.source]),
  ]);
  function start(e) {
    if (e.target.closest(".net-node,.key-edge") || e.button !== 0) return;
    origin.current = { x: e.clientX, y: e.clientY, pan };
    grab(true);
    svg.current.setPointerCapture(e.pointerId);
  }
  function dragging(e) {
    if (!drag || !origin.current) return;
    const rect = svg.current.getBoundingClientRect(),
      a = origin.current;
    const s = Math.max(w / rect.width, h / rect.height) / zoom;
    move([a.pan[0] - (e.clientX - a.x) * s, a.pan[1] - (e.clientY - a.y) * s]);
  }
  function download() {
    const copy = svg.current.cloneNode(true);
    copy.setAttribute("xmlns", "http://www.w3.org/2000/svg");
    copy.setAttribute("width", w);
    copy.setAttribute("height", h);
    copy.querySelectorAll(".hit-path").forEach((el) => el.remove());
    saveFile(
      "知研-局域引用图.svg",
      new XMLSerializer().serializeToString(copy),
      "image/svg+xml",
    );
  }
  const box = [
    w / 2 - w / zoom / 2 + pan[0],
    h / 2 - h / zoom / 2 + pan[1],
    w / zoom,
    h / zoom,
  ].join(" ");
  return (
    <div className="net-board">
      <div className="net-controls">
        <button
          onClick={() => scale((v) => Math.min(v * 1.23, 4))}
          title="放大图谱"
        >
          <Plus size={15} />
        </button>
        <button
          onClick={() => scale((v) => Math.max(v / 1.23, 0.7))}
          title="缩小图谱"
        >
          <Minus size={15} />
        </button>
        <button onClick={reset} title="恢复全图">
          <Focus size={15} />
        </button>
        <button onClick={download} title="下载矢量图谱">
          <Download size={15} />
        </button>
      </div>
      <svg
        role="group"
        aria-label="文献引用关系图"
        className={drag ? "dragging" : ""}
        ref={svg}
        viewBox={box}
        onPointerDown={start}
        onPointerMove={dragging}
        onPointerUp={() => grab(false)}
        onPointerCancel={() => grab(false)}
        onDoubleClick={reset}
        style={{ fontFamily: "Segoe UI, Arial, Microsoft YaHei, sans-serif" }}
      >
        <defs>
          {Object.entries(edgeColor).map(([id, color]) => (
            <marker
              id={"tip-" + id}
              key={id}
              viewBox="0 0 10 10"
              markerWidth="6"
              markerHeight="6"
              refX="9"
              refY="5"
              orient="auto-start-reverse"
            >
              <path d="M 0 0 L 10 5 L 0 10 z" fill={color} />
            </marker>
          ))}
        </defs>
        {timeline &&
          years.map((y, i) => {
            const x = ((i + 0.5) * w) / years.length;
            return (
              <g key={y}>
                <line
                  x1={x}
                  y1="47"
                  x2={x}
                  y2={h - 25}
                  stroke="#ccdbd8"
                  strokeDasharray="3 5"
                />
                <text
                  x={x}
                  y={35}
                  fill="#53726e"
                  fontSize="16"
                  fontWeight="600"
                  textAnchor="middle"
                >
                  {y}
                </text>
              </g>
            );
          })}
        {[false, true].map((main) => (
          <g key={String(main)}>
            {lines
              .filter((e) => (side(e) !== "norm") === main)
              .map((e) => (
                <g key={e.source + e.target}>
                  <path
                    d={e.d}
                    fill="none"
                    stroke={edgeColor[side(e)]}
                    strokeWidth={main ? 1.75 : 1.1}
                    opacity={main ? 0.78 : neighborhood ? 0.7 : 0.22}
                    markerEnd={"url(#tip-" + side(e) + ")"}
                    pointerEvents="none"
                  />
                  {main && (
                    <path
                      className="hit-path key-edge"
                      d={e.d}
                      stroke="transparent"
                      strokeWidth="12"
                      fill="none"
                      onClick={() => openEdge(e)}
                    >
                      <title>核对原文书目 · 第 {e.page} 页</title>
                    </path>
                  )}
                </g>
              ))}
          </g>
        ))}
        {pts.map((n) => {
          const is = n.id === selected,
            related = near.has(n.id),
            color = palette[n.role],
            x = n.x,
            y = n.y;
          return (
            <g
              key={n.id}
              transform={"translate(" + x + "," + y + ")"}
              role="button"
              tabIndex={0}
              className="net-node"
              aria-label={"查看 " + n.title}
              onPointerEnter={(e) => {
                if (e.pointerType !== "touch") over(n.id);
              }}
              onPointerLeave={() => over(null)}
              onFocus={() => over(n.id)}
              onBlur={() => over(null)}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  pick(n);
                }
              }}
              onClick={() => pick(n)}
              opacity={hover && !related ? 0.48 : 1}
            >
              <title>
                {label(n)} · {n.year} · 库内被引 {n.in_degree}
              </title>
              {is && (
                <circle
                  r={n.radius + 8}
                  fill={color}
                  fillOpacity=".095"
                  stroke={color}
                  strokeOpacity=".46"
                  strokeWidth="1.4"
                />
              )}
              <circle r={n.radius} fill={color} stroke="#fff" strokeWidth={2} />
              {n.in_degree > 0 && n.radius >= 11 && (
                <text
                  textAnchor="middle"
                  y="4.5"
                  fontSize={n.radius > 17 ? 14 : 12}
                  fill="white"
                  fontWeight={650}
                >
                  {n.in_degree}
                </text>
              )}
              <text
                y={n.radius + 19}
                stroke="#fafcfc"
                paintOrder="stroke"
                strokeWidth="5"
                strokeLinejoin="round"
                fill={is ? color : ink}
                fontWeight={is ? 730 : 580}
                fontSize={15}
                textAnchor="middle"
              >
                {n.desc}
              </text>
            </g>
          );
        })}
      </svg>
      <div className="net-legend">
        {Object.entries(palette)
          .filter(([role]) => pts.some((n) => n.role === role))
          .map(([role, color]) => (
            <span key={role}>
              <i style={{ background: color }} />
              {role}
            </span>
          ))}
        <span className="edge-key" style={{ color: edgeColor.in }}>
          → 引用本文
        </span>
        <span style={{ color: edgeColor.out }}>→ 本文引用</span>
      </div>
    </div>
  );
}

function EdgeProof({ edge, graph, pick, openSource, dismiss }) {
  const from = graph.nodes.find((n) => n.id === edge.source),
    target = graph.nodes.find((n) => n.id === edge.target);
  if (!from || !target) return null;
  return (
    <div className="edge-proof">
      <div>
        <small>引用证据 · 第 {edge.page} 页</small>
        <button
          className="icon-btn"
          aria-label="关闭引用证据"
          onClick={dismiss}
        >
          <X size={14} />
        </button>
      </div>
      <b>
        {compactName(from)} → {compactName(target)}
      </b>
      <p>{edge.reference}</p>
      <button
        className="text-button"
        onClick={() =>
          openSource({ doc_id: from.id, page: edge.page, id: edge.chunk_id })
        }
      >
        查看原文书目 <ArrowUpRight size={14} />
      </button>
      <button className="text-button" onClick={() => pick(target)}>
        查看被引节点 <ChevronRight size={15} />
      </button>
    </div>
  );
}

function Details({ graph, active, pick, edge, openEdge, openSource, onAsk }) {
  const [show, tab] = useState("rank");
  const incoming = graph.edges.filter((e) => e.target === active.id),
    outgoing = graph.edges.filter((e) => e.source === active.id);
  const node = (id) => graph.nodes.find((n) => n.id === id);
  return (
    <aside className="node-info">
      <section className="node-intro">
        <div>
          <b style={{ color: palette[active.role] }}>
            <i style={{ background: palette[active.role] }} />
            {active.role}论文
          </b>
          <span>
            {active.year}&emsp;{active.arxiv_id || "本地文献"}
          </span>
        </div>
        <h3>{active.title}</h3>
        <p title={active.authors}>{brief(active.authors, 67)}</p>
        <div className="net-kpis">
          {[
            ["被引", active.in_degree],
            ["引用", active.out_degree],
            ["PageRank", city(active.score, 3)],
            ["介数", city(active.centrality, 3)],
          ].map(([title, value]) => (
            <div key={title}>
              <strong>{value}</strong>
              <small>{title}</small>
            </div>
          ))}
        </div>
        {active.versions?.length > 1 && (
          <details>
            <summary>已合并 {active.versions.length} 份同源文件</summary>
            {active.versions.map((v) => (
              <button
                key={v.id}
                className="text-button"
                onClick={() => openSource({ doc_id: v.id, page: 1 })}
              >
                {v.filename}
                {v.scan_similarity && " · OCR " + v.scan_similarity}
              </button>
            ))}
          </details>
        )}
        <div className="node-actions">
          <button
            className="button secondary small"
            onClick={() => openSource({ doc_id: active.id, page: 1 })}
          >
            <BookOpen size={14} />
            阅读
          </button>
          <button
            className="button secondary small"
            onClick={() =>
              onAsk([active.id], "论文提出了什么方法，主要实验结论是什么？")
            }
          >
            <Sparkles size={14} />
            追问
          </button>
        </div>
      </section>
      {edge ? (
        <EdgeProof
          {...{ graph, edge, pick, openSource }}
          dismiss={() => openEdge(null)}
        />
      ) : (
        <>
          <div className="list-modes">
            {[
              ["rank", "影响力"],
              ["in", "被引 " + incoming.length],
              ["out", "引用 " + outgoing.length],
            ].map(([k, l]) => (
              <button key={k} aria-pressed={show === k} onClick={() => tab(k)}>
                {l}
              </button>
            ))}
          </div>
          <div className="rank-list">
            {show === "rank"
              ? [...graph.nodes].sort(sortRank).map((n, i) => (
                  <button
                    key={n.id}
                    className={n.id === active.id ? "chosen" : ""}
                    title={n.title}
                    onClick={() => pick(n)}
                  >
                    <span>{String(i + 1).padStart(2, "0")}</span>
                    <i style={{ background: palette[n.role] }} />
                    <b>{compactName(n)}</b>
                    <em>{n.score.toFixed(3)}</em>
                  </button>
                ))
              : (show === "in" ? incoming : outgoing).map((e) => {
                  const n = node(show === "in" ? e.source : e.target);
                  return (
                    <button
                      key={n.id}
                      title={n.title}
                      onClick={() => openEdge(e)}
                    >
                      <span>{n.year}</span>
                      <b>{compactName(n)}</b>
                      <em>
                        原文 <ChevronRight size={12} />
                      </em>
                    </button>
                  );
                })}
            {show !== "rank" &&
              !(show === "in" ? incoming : outgoing).length && (
                <p className="muted">选定范围内没有匹配的引用边。</p>
              )}
          </div>
        </>
      )}
    </aside>
  );
}

const flags = {
  progress: "局部进展",
  uncertain: "尚待核实",
  resolved: "目标已覆盖",
  candidate: "待复核",
  no_match: "暂无后文",
};
function Frontier({
  scope,
  notify,
  openSource: read,
  onWrite,
  onDiscover,
  restore = {},
}) {
  const [report, load] = useState(null),
    [error, fail] = useState(""),
    [running, start] = useState(false),
    [filter, select] = useState(restore.filter || "open"),
    [current, show] = useState(restore.current || ""),
    [side, choose] = useState(restore.side || 0),
    [query, find] = useState(restore.query || "");
  const openSource = (s) => read(s, { filter, current, side, query });
  useEffect(() => {
    if (report && current)
      document
        .querySelector(".frontier-lab button.picked")
        ?.scrollIntoView({ block: "nearest" });
  }, [report, current]);
  const signature = scope.join();
  async function update() {
    fail("");
    try {
      load(await post("/frontier", { doc_ids: scope }));
    } catch (e) {
      fail(e.message);
    }
  }
  useEffect(() => {
    let live = true;
    load(null);
    fail("");
    post("/frontier", { doc_ids: scope })
      .then((r) => live && load(r))
      .catch((e) => live && fail(e.message));
    return () => {
      live = false;
    };
  }, [signature]);
  async function verify(rows) {
    if (running || !rows.length) return;
    start(true);
    try {
      const res = await post("/frontier/check", {
        doc_ids: scope,
        keys: rows.map((r) => r.key),
      });
      await update();
      notify("已核查 " + Object.keys(res.checks).length + " 组证据");
    } catch (e) {
      notify(e.message, true);
    } finally {
      start(false);
    }
  }
  if (error)
    return (
      <div className="soft-warn">
        {error}
        <button className="text-button" onClick={update}>
          重试
        </button>
      </div>
    );
  if (!report)
    return (
      <div className="work-busy">
        <Loader2 size={18} className="spin" />
        正在提取原文方向，查找更晚年份的关联证据
      </div>
    );
  const modes = [
    ["open", "保留方向", (r) => r.status !== "resolved"],
    ["progress", "有进展", (r) => r.status === "progress"],
    [
      "uncertain",
      "待复核",
      (r) => ["candidate", "uncertain", "no_match"].includes(r.status),
    ],
    ["resolved", "已覆盖", (r) => r.status === "resolved"],
  ];
  const kept = report.ideas
    .filter(modes.find((x) => x[0] === filter)[2])
    .filter((r) =>
      (
        r.origin.title +
        " " +
        r.origin.text +
        " " +
        r.keywords.join(" ") +
        " " +
        r.candidates.map((c) => c.check?.question || "").join(" ")
      )
        .toLowerCase()
        .includes(query.toLowerCase()),
    );
  const row = kept.find((r) => r.key === current) || kept[0],
    candidate = row?.candidates[side] || row?.candidates[0];
  const check = candidate?.check;
  const untested = kept
    .map((r) => r.candidates[0])
    .filter((c) => c && !c.check)
    .slice(0, 3);
  return (
    <div className="frontier-lab">
      <div className="frontier-lead">
        <div>
          <b>
            {report.papers} 篇文献 · {report.ideas.length} 个方向 ·{" "}
            {report.excluded} 个已覆盖
          </b>
          <p>
            合并了 {report.versions} 份同源文件及 {report.duplicates}{" "}
            个重复方向。{report.method}
          </p>
        </div>
        <button
          className="button secondary small"
          disabled={running || !untested.length}
          onClick={() => verify(untested)}
        >
          {running ? (
            <Loader2 className="spin" size={15} />
          ) : (
            <ShieldCheck size={15} />
          )}
          {running
            ? "核查中…"
            : untested.length
              ? "核查后续 " + untested.length + " 项"
              : "已有首轮核查"}
        </button>
      </div>
      <div className="frontier-modes">
        <div className="library-tabs">
          {modes.map(([k, l, test]) => (
            <button
              key={k}
              className={filter === k ? "here" : ""}
              onClick={() => {
                select(k);
                choose(0);
              }}
            >
              {l}
              <small>{report.ideas.filter(test).length}</small>
            </button>
          ))}
        </div>
        <label className="net-search">
          <Search size={15} />
          <input
            aria-label="筛选研究方向"
            placeholder="文献、术语或问题"
            value={query}
            onChange={(e) => {
              find(e.target.value);
              choose(0);
            }}
          />
        </label>
      </div>
      {row ? (
        <div className="frontier-columns">
          <div className="frontier-list">
            {kept.map((r) => {
              const question = r.candidates.find((c) => c.check?.question)
                ?.check?.question;
              return (
                <button
                  key={r.key}
                  onClick={() => {
                    show(r.key);
                    choose(0);
                  }}
                  className={r.key === row.key ? "picked" : ""}
                >
                  <div>
                    <small>
                      {r.origin.year || "年份待查"} · {compactName(r.origin)}
                    </small>
                    <span className={"flag " + r.status}>
                      {flags[r.status]}
                    </span>
                  </div>
                  <b>{brief(question || r.origin.text, 105)}</b>
                  <p>
                    {r.candidates.length} 篇后文候选&emsp;
                    {r.keywords.slice(0, 2).join(" · ")}
                  </p>
                </button>
              );
            })}
          </div>
          <article className="frontier-inspection" key={row.key}>
            <div className="concept-header">
              <span className="eyebrow">FUTURE WORK</span>
              <span className={"flag " + row.status}>{flags[row.status]}</span>
            </div>
            <h2>{check?.question || row.keywords.slice(0, 4).join(" · ")}</h2>
            {check?.question && (
              <small>模型提炼的研究问题，请与下方原句对照</small>
            )}
            <div className="proof-path">
              <div>
                <time>{row.origin.year || "—"}</time>
                <button
                  className="paper-ref"
                  onClick={() => openSource(row.origin)}
                >
                  <b>{row.origin.title}</b>
                  <span>
                    第 {row.origin.page} 页<ArrowUpRight size={14} />
                  </span>
                </button>
                <blockquote>{row.origin.text}</blockquote>
              </div>
              {candidate ? (
                <div>
                  <time>{candidate.paper.year}</time>
                  {row.candidates.length > 1 && (
                    <div className="followup-tabs">
                      {row.candidates.map((c, i) => (
                        <button
                          key={c.key}
                          aria-pressed={candidate.key === c.key}
                          onClick={() => choose(i)}
                          title={c.paper.title}
                        >
                          {i + 1} · {brief(compactName(c.paper), 17)}
                        </button>
                      ))}
                    </div>
                  )}
                  <button
                    className="paper-ref"
                    onClick={() => openSource(candidate.paper)}
                  >
                    <b>{candidate.paper.title}</b>
                    <span>
                      第 {candidate.paper.page} 页 <ArrowUpRight size={14} />
                    </span>
                  </button>
                  <blockquote>
                    {check?.later_quote || brief(candidate.paper.text, 485)}
                  </blockquote>
                  <small>
                    共同词项&emsp;{candidate.terms.slice(0, 5).join(" · ")}
                    {candidate.cosine != null
                      ? "　余弦 " + candidate.cosine
                      : ""}
                    {candidate.cites ? "　直接引用前文" : ""}
                  </small>
                </div>
              ) : (
                <div>
                  <time>—</time>
                  <p className="muted">
                    选定的文献里暂时没有年份更晚且满足检索条件的原文。可以到发现页补入相关工作后再核查。
                  </p>
                </div>
              )}
            </div>
            {check ? (
              <div className={"comparison-check " + check.status}>
                <b>
                  <ShieldCheck size={16} />
                  {flags[check.status]} ·{" "}
                  {check.quote_match ? "两侧原句均可定位" : "引文未对齐"}
                </b>
                <p>{check.reason}</p>
                <small>
                  {check.model}{" "}
                  的证据判定，可回到两篇论文复核。只有目标完全覆盖时才移出保留列表。
                </small>
              </div>
            ) : (
              candidate && (
                <p className="muted">
                  检索到相似文段，尚未确认是否解决了原问题。
                </p>
              )
            )}
            <div className="topic-actions">
              {candidate && !check && (
                <button
                  className="button primary small"
                  disabled={running}
                  onClick={() => verify([candidate])}
                >
                  <ShieldCheck size={15} />
                  核查两段证据
                </button>
              )}
              <button
                className="button secondary small"
                onClick={() =>
                  onWrite({
                    kind: "future",
                    docs: [
                      row.origin.doc_id,
                      ...(candidate ? [candidate.paper.doc_id] : []),
                    ],
                    topic: check?.question || row.keywords.join(" "),
                    idea_key: row.key,
                    pair_key: candidate?.key,
                    idea_scope: scope,
                  })
                }
              >
                <PenLine size={15} />
                整理为研究提纲
              </button>
              <button
                className="text-button"
                onClick={() =>
                  onDiscover(null, row.keywords.slice(0, 3).join(" "))
                }
              >
                检索更新论文 <ArrowRight size={15} />
              </button>
            </div>
          </article>
        </div>
      ) : (
        <div className="library-empty">
          <Telescope size={29} />
          <h3>
            {filter === "resolved"
              ? "尚无双侧证据支持排除"
              : "未找到符合条件的方向"}
          </h3>
          <p>
            {filter === "resolved"
              ? "对照证据不充分时，系统会继续保留研究问题。"
              : "请调整筛选条件或补充其他年份的文献。"}
          </p>
        </div>
      )}
    </div>
  );
}

export function NetworkLab({
  ready,
  graphScope,
  notify,
  openSource: read,
  onAsk,
  onWrite,
  onDiscover,
  backState,
}) {
  const restore = useRef(backState.current.graph || {}).current;
  const [scope, limit] = useState(restore.scope || graphScope || []),
    [graph, load] = useState(null),
    [selected, choose] = useState(null),
    [timeline, switchTime] = useState(restore.timeline || false),
    [neighborhood, toggle] = useState(restore.neighborhood || false),
    [mode, tab] = useState(restore.mode || "network"),
    [edge, openEdge] = useState(null),
    [search, find] = useState(""),
    [error, fail] = useState(""),
    [revision, reload] = useState(0);
  function openSource(s, direction) {
    backState.current.graph = {
      scope,
      timeline,
      neighborhood,
      mode,
      selected,
      direction,
      edge,
    };
    read(s);
  }
  const readyKey = ready.map((p) => p.id).join();
  const scopeKey = scope.join();
  useEffect(() => {
    let active = true;
    fail("");
    load(null);
    openEdge(null);
    choose(null);
    post("/graph", { doc_ids: scope })
      .then((g) => {
        if (!active) return;
        load(g);
        const keep = g.nodes.find(
          (n) => n.id === (selected || restore.selected),
        );
        choose(keep?.id || [...g.nodes].sort(sortRank)[0]?.id);
        if (keep?.id === restore.selected && restore.edge)
          openEdge(
            g.edges.find(
              (e) =>
                e.source === restore.edge.source &&
                e.target === restore.edge.target,
            ) || null,
          );
      })
      .catch((e) => active && fail(e.message));
    return () => {
      active = false;
    };
  }, [readyKey, scopeKey, revision]);
  const active = graph?.nodes.find((n) => n.id === selected) || graph?.nodes[0];
  function pick(n) {
    choose(n.id);
    openEdge(null);
    find("");
  }
  const matches =
    search && graph
      ? graph.nodes
          .filter((n) =>
            (n.title + " " + n.authors + " " + n.filename)
              .toLowerCase()
              .includes(search.toLowerCase()),
          )
          .slice(0, 9)
      : [];
  const top = graph ? [...graph.nodes].sort(sortRank).slice(0, 6) : [];
  return (
    <section className="network-lab">
      <header className="study-heading">
        <div>
          <span className="eyebrow">CITATION NETWORK</span>
          <h1>引用图谱</h1>
        </div>
        <div className="desk-actions">
          {graph && active && mode === "network" && (
            <InfluenceCheck {...{ graph, active, openSource, pick }} />
          )}
          <button
            className="button secondary small"
            disabled={!top.length}
            onClick={() =>
              onWrite({
                kind: "review",
                docs: top.map((p) => p.id),
                topic:
                  "围绕 " +
                  top.slice(0, 3).map(compactName).join("、") +
                  " 总结核心方法、关联与局限",
              })
            }
          >
            <PenLine size={15} />
            生成图谱综述
          </button>
          <button
            className="icon-btn"
            title="更新图谱"
            onClick={() => reload((n) => n + 1)}
          >
            <RefreshCw size={16} />
          </button>
        </div>
      </header>
      <div className="graph-top">
        <div className="net-view-switch">
          <button
            aria-pressed={mode === "network"}
            onClick={() => tab("network")}
          >
            <Network size={16} />
            引用关系
          </button>
          <button
            aria-pressed={mode === "frontier"}
            onClick={() => tab("frontier")}
          >
            <Telescope size={16} />
            研究方向
          </button>
        </div>
        <PaperPicker multiple value={scope} onChange={limit} docs={ready} />
      </div>
      {error ? (
        <div role="alert" className="soft-warn">
          {error}
        </div>
      ) : !graph ? (
        <div className="work-busy">
          <Loader2 size={17} className="spin" />
          计算局域图谱
        </div>
      ) : !active ? (
        <div className="library-empty">
          <Network size={28} />
          <h2>没有可用的图谱节点</h2>
          <p>请调整文献范围，或先导入含参考文献的 PDF。</p>
        </div>
      ) : mode === "frontier" ? (
        <Frontier
          key={scopeKey}
          restore={
            scopeKey === restore.scope?.join() ? restore.direction : undefined
          }
          {...{ scope, notify, openSource, onWrite, onDiscover }}
        />
      ) : (
        <>
          <div className="network-body">
            <div className="net-panel">
              <div className="net-panel-head">
                <div>
                  <b>{graph.nodes.length}</b> 篇文献&emsp;
                  <b>{graph.edges.length}</b> 条引用{" "}
                  {graph.version_count > 0 && (
                    <small>· 合并 {graph.version_count} 份同源文件</small>
                  )}
                </div>
                <div className="display-options">
                  <button
                    className={!timeline ? "checked" : ""}
                    onClick={() => switchTime(false)}
                  >
                    <GitBranch size={14} />
                    拓扑
                  </button>
                  <button
                    className={timeline ? "checked" : ""}
                    onClick={() => switchTime(true)}
                  >
                    <CalendarRange size={14} />
                    时间线
                  </button>
                  <button
                    className={neighborhood ? "checked" : ""}
                    onClick={() => toggle(!neighborhood)}
                  >
                    <Focus size={14} />
                    一跳
                  </button>
                </div>
              </div>
              <label className="net-search">
                <Search size={15} />
                <input
                  aria-label="定位节点"
                  placeholder="定位标题或作者"
                  value={search}
                  onChange={(e) => find(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && matches.length) pick(matches[0]);
                    if (e.key === "Escape") find("");
                  }}
                />
                {search && (
                  <button className="icon-btn" onClick={() => find("")}>
                    <X size={13} />
                  </button>
                )}
                {search && (
                  <div className="net-matches">
                    {matches.map((n) => (
                      <button key={n.id} onClick={() => pick(n)}>
                        {n.title}
                      </button>
                    ))}
                    {!matches.length && <p>未找到节点</p>}
                  </div>
                )}
              </label>
              <Topology
                {...{ graph, active, pick, openEdge, timeline, neighborhood }}
              />
              <div className="graph-explain">
                <Info size={14} />
                <span>
                  {graph.edges.length
                    ? "圆点大小对应 PageRank，数字为库内被引次数。选择高亮连线核对原始书目。"
                    : "当前文献之间未识别出明确的引文关系，已保留孤立节点。"}
                </span>
              </div>
            </div>
            <Details
              {...{ graph, active, pick, edge, openEdge, openSource, onAsk }}
            />
          </div>
          <details className="graph-details">
            <summary>计算方法与使用范围</summary>
            <p>{graph.scope}</p>
            <p>
              {graph.algorithm}
              。图谱只统计所选全文，按标识和可辨认的完整标题匹配书目。以较新版本的参考文献为准，扫描副本依前四页字符重合归并。未匹配到的边不会自动补入。排名不能代表全领域影响力。
            </p>
          </details>
        </>
      )}
    </section>
  );
}
