import { SavePassage } from "./ClipShelf";
import { TranslationAudit, TranslationEdit } from "./TranslationCheck";
import React, { memo, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  ArrowUpRight,
  BookOpen,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Download,
  ExternalLink,
  FileSearch,
  GripVertical,
  Languages,
  Link2,
  Link2Off,
  ListTree,
  Loader2,
  MessagesSquare,
  Minus,
  Plus,
  ScanLine,
  Search,
  X,
} from "lucide-react";
import { api, brief, label, post, saveFile } from "./client";
import { PaperPicker } from "./PaperPicker";
import { FormulaCard } from "./research-tools";
import { TableProof } from "./TableProof";
import { VersionReview } from "./Versions";
import "./reader.css";

const refRx =
  /(\[(?:\s*\d{1,4}(?:\s*[,，、;–—-]\s*\d{1,4})*\s*|[A-Za-z][A-Za-z+\d-]{1,14}\d{2}[a-z]?)\])/g;
const tabs = [
  ["text", "双语对照"],
  ["parts", "图表公式"],
  ["refs", "参考文献"],
  ["meta", "文献信息"],
];
const names = {
  paragraph: "正文",
  heading: "标题",
  caption: "图表说明",
  reference: "参考文献",
  ocr: "OCR",
};
const clamp = (n, lo, hi) => Math.min(hi, Math.max(lo, n));
const cssRect = (b, size) => ({
  left: (100 * b[0]) / size[0] + "%",
  top: (100 * b[1]) / size[1] + "%",
  width: (100 * (b[2] - b[0])) / size[0] + "%",
  height: (100 * (b[3] - b[1])) / size[1] + "%",
});

function markerKeys(raw) {
  return raw
    .slice(1, -1)
    .trim()
    .split(/\s*[,，、;]\s*/)
    .flatMap((t) => {
      const range = /^(\d+)\s*[-–—]\s*(\d+)$/.exec(t);
      return range && +range[2] >= +range[1] && +range[2] - range[1] < 50
        ? Array.from({ length: +range[2] - range[1] + 1 }, (_, i) =>
            String(i + Number(range[1])),
          )
        : [t];
    });
}
function LinkedText({ text, byLabel, open, active = true }) {
  if (!active || !text?.includes("[")) return text;
  return text.split(refRx).map((part, i) => {
    if (i % 2 === 0) return part;
    const refs = markerKeys(part).map((k) => byLabel.get(k));
    return refs.length && refs.every(Boolean) ? (
      <span key={i} className="bib-links">
        [
        {refs.map((r, j) => (
          <React.Fragment key={r.label + j}>
            {j > 0 ? ", " : ""}
            <button
              title={brief(r.text, 160)}
              aria-label={"查看文献 " + r.label}
              onClick={(e) => {
                e.stopPropagation();
                open(r);
              }}
            >
              {r.label}
            </button>
          </React.Fragment>
        ))}
        ]
      </span>
    ) : (
      part
    );
  });
}

function CitedPassage({ chunk, byLabel, allEntries, open }) {
  const base = chunk.text;
  if (!chunk.citations?.length)
    return (
      <LinkedText
        text={base}
        byLabel={byLabel}
        open={open}
        active={chunk.kind !== "reference"}
      />
    );
  const chars = Array.from(base);
  let offset = 0;
  const parts = [];
  for (const item of chunk.citations) {
    const ref = allEntries.get(item.label);
    if (
      !ref ||
      item.start < offset ||
      chars.slice(item.start, item.end).join("") !== item.text
    )
      continue;
    parts.push(chars.slice(offset, item.start).join(""));
    parts.push(
      <button
        key={item.start}
        className="author-citation"
        title={brief(ref.text, 160)}
        aria-label={"查看引文 " + item.text.replace(/\s+/g, " ")}
        onClick={(e) => {
          e.stopPropagation();
          open(ref);
        }}
      >
        {item.text.replace(/\s+/g, " ")}
      </button>,
    );
    offset = item.end;
  }
  parts.push(chars.slice(offset).join(""));
  return parts;
}

const WordLayer = memo(function WordLayer({ words, size }) {
  const entries = useMemo(() => {
    const ctx = document.createElement("canvas").getContext("2d");
    ctx.font = "100px Georgia";
    return words.map(([x, y, x1, y1, value, ref], i) => {
      const h = Math.max(0.1, y1 - y),
        w = Math.max(0.1, x1 - x);
      const natural = Math.max(1, ctx.measureText(value).width);
      return (
        <span
          key={i}
          data-cite={ref}
          title={ref ? "查看作者年份引文 · 书目 " + ref : undefined}
          style={{
            left: (x * 100) / size[0] + "%",
            top: (y * 100) / size[1] + "%",
            fontSize: (h * 100) / size[0] + "cqw",
            transform: "scaleX(" + (w * 100) / h / natural + ")",
          }}
        >
          {value}{" "}
        </span>
      );
    });
  }, [words, size]);
  return (
    <div className="select-layer" aria-hidden="true">
      {entries}
    </div>
  );
});

function Outline({ detail, jump, page }) {
  const [filter, setFilter] = useState(""),
    [collapsed, toggle] = useState([]);
  const headings = detail.metadata?.headings || [];
  let hidden = 0;
  const current = headings.findLastIndex((x) => x.page <= page);
  return (
    <aside className="reader-outline">
      <label>
        <Search size={14} />
        <input
          placeholder="筛选章节"
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
        />
      </label>
      <div className="reader-tree">
        {headings.map((h, i) => {
          const level = h.level || 1;
          if (level <= hidden) hidden = 0;
          if (!filter && hidden) return null;
          if (filter && !h.title.toLowerCase().includes(filter.toLowerCase()))
            return null;
          const parent = headings[i + 1]?.level > level;
          if (!filter && collapsed.includes(i)) hidden = level;
          return (
            <div
              className={"outline-level" + (i === current ? " current" : "")}
              key={i}
              style={{ paddingLeft: Math.min(2, level - 1) * 11 }}
            >
              {parent ? (
                <button
                  className="expand-tree"
                  aria-label={collapsed.includes(i) ? "展开小节" : "收起小节"}
                  onClick={() =>
                    toggle(
                      collapsed.includes(i)
                        ? collapsed.filter((x) => x !== i)
                        : [...collapsed, i],
                    )
                  }
                >
                  {collapsed.includes(i) ? (
                    <ChevronRight size={13} />
                  ) : (
                    <ChevronDown size={13} />
                  )}
                </button>
              ) : (
                <span />
              )}
              <button
                className="chapter-link"
                onClick={() => jump(h.page, h.id)}
              >
                <span>{h.title}</span>
                <small>{h.page}</small>
              </button>
            </div>
          );
        })}
        {!headings.length && <p>未检测到目录。可使用工具栏页码跳转。</p>}
      </div>
    </aside>
  );
}

function References({ detail, selected, onRef, onJump, onDiscover, onFollow }) {
  const [filter, find] = useState(""),
    [calls, setCalls] = useState(null);
  const current = detail.references.find((r) => r.label === selected);
  const rows = detail.references.filter((r) =>
    (r.label + " " + r.text).toLowerCase().includes(filter.toLowerCase()),
  );
  useEffect(() => {
    let live = true;
    setCalls(null);
    if (current)
      api(
        "/documents/" +
          detail.id +
          "/mentions/" +
          encodeURIComponent(current.label),
      )
        .then((data) => live && setCalls(data))
        .catch(() => live && setCalls({ items: [], explicit: false }));
    return () => {
      live = false;
    };
  }, [selected, detail.id]);
  return (
    <div className="reader-refs">
      {current && (
        <section className="ref-detail">
          <div>
            <b>
              书目 {current.label} · 第 {current.page} 页
            </b>
            <button
              className="icon-btn"
              aria-label="关闭书目详情"
              onClick={() => onRef(null)}
            >
              <X size={16} />
            </button>
          </div>
          <p>{current.text}</p>
          {current.target_doc_id && (
            <button
              className="text-button"
              onClick={() => onFollow(current.target_doc_id)}
            >
              打开库中被引论文 <ArrowUpRight size={15} />
            </button>
          )}
          <h4>
            正文中的引用位置 {calls?.items.length || ""}
            {calls?.style === "author-year" && " · 作者与年份匹配"}
          </h4>
          {calls ? (
            calls.items.length ? (
              calls.items.map((c) => (
                <button
                  key={c.id}
                  className="mention"
                  onClick={() => onJump(c.page, c.id)}
                >
                  <span>
                    第 {c.page} 页&emsp;{brief(c.heading, 34)}
                  </span>
                  {c.text}
                </button>
              ))
            ) : (
              <small>
                {calls.explicit
                  ? "未找到其他带该标号的正文段落。"
                  : calls.style === "ambiguous"
                    ? "未能唯一确定作者和年份，请人工核对。"
                    : "未定位到可靠的作者年份引用。"}
              </small>
            )
          ) : (
            <Loader2 size={14} className="spin" />
          )}
        </section>
      )}
      <div className="ref-filter">
        <input
          value={filter}
          placeholder="查找作者、标号或篇名"
          onChange={(e) => find(e.target.value)}
        />
        <button
          className="button secondary small"
          onClick={() => onDiscover(detail.id)}
        >
          沿引用检索
        </button>
      </div>
      {!rows.length && <p className="muted">没有匹配的参考文献。</p>}
      {rows.slice(0, 200).map((r) => (
        <button
          key={r.id}
          className={"reference-row" + (r.label === selected ? " chosen" : "")}
          onClick={() => onRef(r)}
        >
          <small>
            书目 {r.label} · 第 {r.page} 页{" "}
            {r.target_doc_id ? " · 库内可读" : ""}
          </small>
          <p>{r.text}</p>
        </button>
      ))}
      {rows.length > 200 && (
        <small>已显示前 200 条，可输入标题或作者缩小范围。</small>
      )}
    </div>
  );
}

function PageStructures({
  docId,
  detail,
  page,
  notify,
  locate,
  review,
  onAsk,
  onWrite,
}) {
  const [checking, check] = useState(null);
  const [data, setData] = useState(null),
    [err, error] = useState("");
  const path = "/documents/" + docId + "/pages/" + page;
  useEffect(() => {
    let live = true;
    setData(null);
    error("");
    api(path + "/structures")
      .then((d) => live && setData(d))
      .catch((e) => live && error(e.message));
    return () => {
      live = false;
    };
  }, [path]);
  if (err) return <p className="soft-warn">{err}</p>;
  if (!data)
    return (
      <div className="work-busy">
        <Loader2 className="spin" size={18} />
        正在读取本页版面
      </div>
    );
  function exportTable(table, index) {
    const safe = (val) => {
      const s = String(val ?? "");
      return (
        '"' +
        (/^\s*[=+@-]/.test(s) && !/^[-+]?\d+(\.\d+)?$/.test(s) ? "'" : "") +
        s.replaceAll('"', '""') +
        '"'
      );
    };
    saveFile(
      "page-" + page + "-table-" + index + ".csv",
      "\uFEFF" +
        table.rows
          .map((r, n) =>
            r
              .map((v, j) =>
                safe(table.uncertain_cells?.[n]?.[j] ? "[待复核] " + v : v),
              )
              .join(","),
          )
          .join("\r\n"),
      "text/csv;charset=utf-8",
    );
  }
  return (
    <div className="reader-structures">
      <p className="muted">{data.note}</p>
      {data.warnings.map((w, i) => (
        <p key={i} className="soft-warn">
          {w}
        </p>
      ))}
      {data.figures.map((fig, i) => (
        <article key={"f" + i}>
          <button className="text-button" onClick={() => locate(fig.bbox)}>
            图像 {i + 1} ·{" "}
            {fig.kind === "scan"
              ? "扫描图候选"
              : fig.kind === "raster"
                ? "位图"
                : "矢量图候选"}{" "}
            <ScanLine size={14} />
          </button>
          <a
            href={"/api" + path + "/region/figures/" + i}
            target="_blank"
            rel="noreferrer"
          >
            <img
              loading="lazy"
              src={"/api" + path + "/region/figures/" + i}
              alt={"图像 " + (i + 1)}
            />
          </a>
        </article>
      ))}
      {data.tables.map((table, i) => (
        <article key={"t" + i}>
          <button className="text-button" onClick={() => locate(table.bbox)}>
            {table.printed_number
              ? "表 " + table.printed_number
              : "本页表格 " + (i + 1)}{" "}
            · {table.row_count} 行 {table.col_count} 列{" "}
            {table.mode.startsWith("ocr")
              ? "· OCR 候选"
              : table.mode === "text_grid"
                ? "· 按间距推断"
                : ""}
            <ScanLine size={14} />
          </button>
          <img
            loading="lazy"
            src={"/api" + path + "/region/tables/" + i}
            alt={"原表 " + (i + 1)}
          />
          {table.cell_boxes && (
            <p className="table-note">
              点单元格定位原文。空白可能来自合并单元格或识别遗漏。
            </p>
          )}
          <div className="reading-table">
            <table>
              <tbody>
                {table.rows.map((r, n) => (
                  <tr key={n}>
                    {r.map((v, j) => {
                      const bounds = table.cell_boxes?.[n]?.[j];
                      const risk = table.uncertain_cells?.[n]?.[j];
                      return (
                        <td key={j}>
                          {bounds && v ? (
                            <button
                              className={"cell-proof" + (risk ? " doubt" : "")}
                              title={
                                "定位第 " +
                                (n + 1) +
                                " 行、第 " +
                                (j + 1) +
                                " 列"
                              }
                              onClick={() => locate(bounds)}
                            >
                              {risk ? "待核对 · " : ""}
                              {v}
                            </button>
                          ) : (
                            v
                          )}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="button-row">
            {table.col_count >= 2 &&
              table.col_count <= 40 &&
              table.rows.length > 1 && (
                <button
                  className="button secondary small"
                  onClick={() => check(i)}
                >
                  核对并绘图
                </button>
              )}
            <button
              className="text-button"
              onClick={() => exportTable(table, i + 1)}
            >
              <Download size={14} />
              导出识别结果 CSV
            </button>
          </div>
          {checking === i && (
            <TableProof
              table={table}
              index={i}
              doc={detail}
              page={page}
              url={"/api" + path + "/region/tables/" + i}
              onClose={() => check(null)}
              onWrite={onWrite}
            />
          )}
        </article>
      ))}
      {data.captions.map((c) => {
        const m =
          /^\s*((?:fig(?:ure)?\.?|table|表|图)\s*\d+(?:\.\d+){0,2})(?=\s*[:.：]|\s+[A-Z(])/i.exec(
            c.text,
          );
        return (
          <article key={c.id}>
            <button className="text-button" onClick={() => locate(c.bbox)}>
              图表说明 <ScanLine size={14} />
            </button>
            <p>{c.text}</p>
            {m && (
              <button
                className="text-button"
                onClick={() =>
                  onAsk(
                    [docId],
                    "请结合原图与正文，说明 " +
                      m[1] +
                      " 比较了哪些对象，能直接观察到什么？",
                  )
                }
              >
                对照原图提问
              </button>
            )}
          </article>
        );
      })}
      {data.formula_candidates.map((f) => (
        <FormulaCard
          key={f.id}
          formula={f}
          locate={() => locate(f.bbox)}
          notify={notify}
          review={review}
        />
      ))}
      {!(
        data.formula_candidates.length +
        data.tables.length +
        data.figures.length +
        data.captions.length
      ) && <p>本页没有可确认的结构候选，可对照原页或切换到下一页。</p>}
    </div>
  );
}

function PaperInfo({ detail, compare, onAsk, onDiscover, locate }) {
  const m = detail.metadata || {};
  return (
    <div className="paper-details">
      <h3>{label(detail)}</h3>
      <p>{detail.authors || "没有识别到作者"}</p>
      <small>
        {detail.year}&emsp;{detail.arxiv_id || detail.doi || detail.filename}
      </small>
      <h4>机构及署名线索</h4>
      {!!m.byline?.length && (
        <div className="byline-table">
          {m.byline.map((person) => (
            <div key={person.name}>
              <button
                title="定位原文署名"
                onClick={() => locate(person.anchors?.[0])}
              >
                {person.name}
              </button>
              <button
                title="定位署名或机构"
                onClick={() => locate(person.anchors?.at(-1))}
              >
                {person.affiliations.join(" / ") || "待核对"}
              </button>
            </div>
          ))}
        </div>
      )}
      {!!m.byline?.length && (
        <small>
          按明示的脚注符号、文本块或相邻栏位匹配。点击姓名或机构可核对首页。
        </small>
      )}
      {(m.affiliations || []).length ? (
        <details>
          <summary>首页机构原文</summary>
          {m.affiliations.map((s, i) => (
            <p key={i}>{s}</p>
          ))}
        </details>
      ) : (
        <p>请核对原文首页。</p>
      )}
      <h4>摘要</h4>
      <p>{detail.abstract || "未单独识别出摘要。请在原文中核实。"}</p>
      <div className="detail-actions">
        <button
          className="button secondary small"
          onClick={() => onAsk([detail.id])}
        >
          <MessagesSquare size={14} />
          针对本文提问
        </button>
        <button
          className="button secondary small"
          onClick={() => onDiscover(detail.id)}
        >
          <FileSearch size={14} />
          沿引用检索
        </button>
      </div>
      {detail.duplicates?.map((q) => (
        <button key={q.id} className="text-button" onClick={() => compare(q)}>
          对照 {q.filename}
          <ArrowRight size={13} />
        </button>
      ))}
      <h4>解析情况</h4>
      <p>
        {detail.page_count} 页 · {detail.chunk_count} 个内容块 ·{" "}
        {detail.references?.length} 条书目
      </p>
      {detail.warnings.map((w, i) => (
        <p className="soft-warn" key={i}>
          {w}
        </p>
      ))}
      <small>SHA-256&emsp;{detail.sha256}</small>
    </div>
  );
}

function mapPosition(points, x) {
  if (points.length < 2) return 0;
  const i = points.findIndex(([a]) => a >= x);
  if (i === 0) return points[0][1];
  if (i < 0) return points.at(-1)[1];
  const [a, b] = points[i - 1],
    [c, d] = points[i];
  return b + ((x - a) / Math.max(c - a, 1)) * (d - b);
}
const WordPage = memo(function WordPage({ path, data, onLoad }) {
  return (
    <>
      <img
        draggable={false}
        className="pdf-image"
        src={path + "/image"}
        alt={"PDF 第 " + data.page + " 页"}
        onLoad={onLoad}
      />
      {!!data.words?.length && (
        <WordLayer words={data.words} size={data.size} />
      )}
    </>
  );
});
const goNames = {
  library: "文献库",
  ask: "文献问答",
  discover: "发现论文",
  graph: "引用图谱",
  write: "写作工坊",
};

export function Reader({
  ready,
  active,
  setActive,
  page,
  setPage,
  highlight,
  setHighlight,
  notify,
  refresh,
  stats,
  setTab,
  onAsk,
  onDiscover,
  onWrite,
  prior,
}) {
  const [detail, setDetail] = useState(null),
    [data, setData] = useState(null),
    [err, error] = useState(""),
    [view, changeView] = useState("text"),
    [tree, showTree] = useState(() => window.innerWidth > 1280),
    [paired, pair] = useState(true),
    [manualZoom, scale] = useState(null),
    [entry] = useState(() =>
      highlight &&
      prior === "ask" &&
      window.matchMedia("(max-width: 600px)").matches
        ? { id: highlight, active, page }
        : null,
    ),
    [ratio, setRatio] = useState(51),
    [anchor, select] = useState(null),
    [hover, setHover] = useState(null),
    [selected, pick] = useState(""),
    [translation, setTranslation] = useState(""),
    [waiting, busy] = useState(null),
    [job, setJob] = useState(null),
    [revision, reload] = useState(0),
    [comparison, compare] = useState(null),
    [section, focusSection] = useState(() =>
      highlight && prior === "ask" ? "original" : "text",
    ),
    [trail, remember] = useState([]),
    [focusRef, setFocusRef] = useState(null),
    [place, editPlace] = useState(String(page)),
    [marker, draw] = useState(null),
    [fullScreen, expand] = useState(false);
  const paper = useRef(),
    original = useRef(),
    text = useRef(),
    dock = useRef(),
    pending = useRef(null),
    sync = useRef(null),
    stop = useRef(false),
    transient = useRef(0),
    source = useRef(null),
    restored = useRef(false);
  const doc = ready.find((p) => p.id === active);
  const base = "/documents/" + active;
  const pagePath = base + "/pages/" + page;
  const review = Boolean(stats?.review);
  const byLabel = useMemo(
    () =>
      new Map(
        detail?.references
          ?.filter((r) => r.text.trimStart().startsWith("[" + r.label + "]"))
          .map((r) => [r.label, r]) || [],
      ),
    [detail],
  );
  const allEntries = useMemo(
    () => new Map(detail?.references?.map((r) => [r.label, r]) || []),
    [detail],
  );
  const focus = highlight || anchor;
  // In a narrow viewport, start on the relevant column rather than
  // shrinking both columns to phone width. Keep normal page zoom elsewhere.
  const entryBox =
    entry &&
    active === entry.active &&
    page === entry.page &&
    data?.page === page
      ? data.chunks.find((c) => c.id === entry.id)?.bbox
      : null;
  const fraction = entryBox ? (entryBox[2] - entryBox[0]) / data.size[0] : 1;
  const columnZoom =
    fraction > 0 && fraction < 0.62
      ? clamp(Math.floor(10 / fraction) * 10, 100, 220)
      : 100;
  const zoom = manualZoom ?? columnZoom;
  function mode(key) {
    changeView(key);
    focusSection("text");
    draw(null);
  }
  function jump(n, id = null, tab = "text") {
    if (!doc) return;
    const target = clamp(Number(n) || 1, 1, doc.page_count);
    editPlace(String(target));
    mode(tab);
    select(null);
    setPage(target);
    setHighlight(id || null);
    draw(null);
    if (!id && target === page) {
      if (original.current) original.current.scrollTop = 0;
      if (text.current) text.current.scrollTop = 0;
    }
  }
  function changePaper(id) {
    setActive(id);
    setPage(1);
    editPlace("1");
    setHighlight(null);
    select(null);
    setFocusRef(null);
    mode("text");
    remember([]);
    showTree(window.innerWidth > 1280);
  }
  function keepSpot() {
    remember((prev) => [
      ...prev.slice(-9),
      {
        id: active,
        page,
        highlight,
        anchor,
        view,
        focusRef,
        section,
        left: original.current?.scrollTop || 0,
        x: original.current?.scrollLeft || 0,
        right: text.current?.scrollTop || 0,
      },
    ]);
  }
  function undo() {
    const spot = trail.at(-1);
    if (!spot) return;
    pending.current = spot;
    remember((prev) => prev.slice(0, -1));
    setActive(spot.id);
    setPage(spot.page);
    setHighlight(spot.highlight);
    select(spot.anchor);
    changeView(spot.view);
    setFocusRef(spot.focusRef);
    focusSection(spot.section);
  }
  function openRef(r) {
    if (!r) {
      setFocusRef(null);
      return;
    }
    keepSpot();
    setFocusRef(r.label);
    jump(r.page, r.chunk_id, "refs");
    requestAnimationFrame(() => {
      if (text.current) text.current.scrollTop = 0;
    });
  }
  function locate(bbox) {
    if (!bbox || !paper.current || !original.current || !data) return;
    const el = original.current;
    const canvas = paper.current;
    const [w, h] = data.size;
    sync.current = { target: el, until: performance.now() + 220 };
    const start = canvas.offsetTop + (bbox[1] / h) * canvas.clientHeight;
    const height = ((bbox[3] - bbox[1]) / h) * canvas.clientHeight;
    el.scrollTop = start - Math.max(10, el.clientHeight * 0.42 - height / 2);
    el.scrollLeft =
      canvas.offsetLeft +
      ((bbox[0] + bbox[2]) / 2 / w) * canvas.clientWidth -
      el.clientWidth / 2;
  }
  function scrollText(id) {
    const col = text.current,
      node = document.getElementById("read-block-" + id);
    if (!col || !node) return;
    sync.current = { target: col, until: performance.now() + 190 };
    col.scrollTop +=
      node.getBoundingClientRect().top -
      col.getBoundingClientRect().top -
      col.clientHeight * 0.23;
  }
  function mark(c, fromPaper = false) {
    if (!c) return;
    setHighlight(null);
    select(c.id);
    draw(null);
    if (fromPaper) {
      if (c.kind === "reference") {
        const b = detail?.references.find((r) => r.chunk_id === c.id);
        if (b) {
          openRef(b);
          return;
        }
      }
      mode("text");
      requestAnimationFrame(() => scrollText(c.id));
    } else locate(c.bbox);
  }
  function syncPanes(el) {
    if (
      !paired ||
      view !== "text" ||
      !data ||
      !paper.current ||
      !original.current ||
      !text.current
    )
      return;
    if (sync.current?.target === el && performance.now() < sync.current.until)
      return;
    const left = original.current,
      right = text.current,
      img = paper.current;
    const fromPDF = el === left,
      target = fromPDF ? right : left;
    const maxLeft = left.scrollHeight - left.clientHeight,
      maxRight = right.scrollHeight - right.clientHeight;
    if (!fromPDF) {
      const goal =
        right.getBoundingClientRect().top + right.clientHeight * 0.34;
      const block = data.chunks.find(
        (c) =>
          document.getElementById("read-block-" + c.id)?.getBoundingClientRect()
            .bottom > goal,
      );
      if (block) {
        select(block.id);
        if (highlight) setHighlight(null);
      }
    }
    if (Math.min(maxLeft, maxRight) <= 4) return;
    const pairs = [[0, 0]];
    // Pair real PDF block centers with translated DOM positions. Separate columns can overlap vertically.
    const top = right.getBoundingClientRect().top;
    const aligned = [];
    for (const c of data.chunks) {
      const block = document.getElementById("read-block-" + c.id);
      if (!block) continue;
      const box = block.getBoundingClientRect();
      const a =
        img.offsetTop +
        ((c.bbox[1] + c.bbox[3]) / 2 / data.size[1]) * img.clientHeight -
        left.clientHeight * 0.42;
      const b =
        box.top -
        top +
        right.scrollTop +
        Math.min(box.height * 0.45, right.clientHeight * 0.28) -
        right.clientHeight * 0.42;
      if (a > 0 && b > 0 && a < maxLeft && b < maxRight) aligned.push([a, b]);
    }
    if (!fromPDF) {
      // Scrolling down a two-column translation reaches the top of the second column on the PDF.
      for (const [a, b] of aligned)
        if (b > pairs.at(-1)[0] + 1) pairs.push([b, a]);
      pairs.push([maxRight, maxLeft]);
    } else {
      const current = right.scrollTop;
      const relevant = aligned.filter(
        ([, b]) => Math.abs(b - current) < right.clientHeight * 2.2,
      );
      for (const [a, b] of relevant.length ? relevant : aligned)
        if (a > pairs.at(-1)[0] + 4 && b > pairs.at(-1)[1]) pairs.push([a, b]);
      pairs.push([maxLeft, maxRight]);
    }
    sync.current = { target, until: performance.now() + 100 };
    target.scrollTop = mapPosition(pairs, el.scrollTop);
  }
  useEffect(() => {
    const small = window.matchMedia("(max-width: 1280px)");
    const update = () => showTree(!small.matches);
    small.addEventListener("change", update);
    return () => small.removeEventListener("change", update);
  }, []);
  useEffect(() => {
    if (!doc && ready.length) {
      changePaper(ready[0].id);
    }
  }, [active, ready.map((p) => p.id).join()]);
  useEffect(() => {
    let live = true;
    if (!doc) return;
    setDetail(null);
    setJob(null);
    error("");
    api(base)
      .then((d) => {
        if (!live) return;
        setDetail(d);
        if (page > d.page_count) setPage(1);
      })
      .catch((e) => live && error(e.message));
    return () => {
      live = false;
    };
  }, [active, doc?.status, revision]);
  useEffect(() => {
    if (!doc) return;
    let live = true,
      timer;
    async function load() {
      try {
        const j = await api(base + "/translation");
        if (!live) return;
        setJob(j);
        if (["queued", "running"].includes(j.status))
          timer = setTimeout(load, 3000);
      } catch (e) {
        if (live) notify(e.message, true);
      }
    }
    load();
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [active, revision, !!doc]);
  useEffect(() => {
    let live = true;
    setData(null);
    error("");
    editPlace(String(page));
    pick("");
    setTranslation("");
    draw(null);
    setHover(null);
    restored.current = false;
    if (!doc || page > doc.page_count) return;
    source.current = pagePath;
    api(pagePath + "?words=true")
      .then((d) => {
        if (live) setData(d);
      })
      .catch((e) => live && error(e.message));
    return () => {
      live = false;
      stop.current = true;
    };
  }, [active, page, !!doc, revision]);
  useEffect(() => {
    if (job?.status !== "done" || !data || !doc) return;
    let live = true;
    if (data.chunks.some((c) => !c.translation))
      api(pagePath + "?words=true")
        .then((d) => live && setData(d))
        .catch(() => {});
    return () => {
      live = false;
    };
  }, [job?.status]);
  useEffect(() => {
    if (!data || !detail || data.page !== page || detail.id !== active) return;
    const el = original.current,
      col = text.current;
    if (!el || !col) return;
    const saved = pending.current;
    const a = requestAnimationFrame(() => {
      if (saved && saved.id === active && saved.page === page) {
        sync.current = { target: el, until: performance.now() + 260 };
        el.scrollTop = saved.left;
        el.scrollLeft = saved.x;
        col.scrollTop = saved.right;
        pending.current = null;
        restored.current = true;
        return;
      }
      if (highlight) {
        const c = data.chunks.find((r) => r.id === highlight);
        if (c) {
          if (el.clientWidth) locate(c.bbox);
          if (view === "text" && col.clientWidth) scrollText(highlight);
        }
      } else if (!restored.current) {
        el.scrollTop = 0;
        col.scrollTop = 0;
        el.scrollLeft = 0;
      }
      restored.current = true;
    });
    return () => cancelAnimationFrame(a);
  }, [
    active,
    page,
    data?.page,
    detail?.id,
    highlight,
    view,
    trail.length,
    section,
    zoom,
  ]);
  useEffect(() => {
    const onKey = (e) => {
      if (
        /INPUT|TEXTAREA|SELECT/.test(e.target.tagName) ||
        document.querySelector("dialog[open]")
      )
        return;
      if (e.key === "ArrowRight" && page < doc?.page_count) {
        e.preventDefault();
        jump(page + 1);
      }
      if (e.key === "ArrowLeft" && page > 1) {
        e.preventDefault();
        jump(page - 1);
      }
      if (e.key === "Escape") {
        expand(false);
        pick("");
        setTranslation("");
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });
  async function translate(list, force = false) {
    if (waiting) return;
    const path = pagePath;
    stop.current = false;
    try {
      for (const c of list) {
        if (source.current !== path || stop.current) break;
        busy(c.id);
        const res = await post("/translate", { chunk_id: c.id, force });
        if (source.current === path)
          setData(
            (prev) =>
              prev && {
                ...prev,
                chunks: prev.chunks.map((p) =>
                  p.id === c.id
                    ? {
                        ...p,
                        translation: res.text,
                        translation_model: res.model,
                        translation_revision:
                          res.revision || p.translation_revision,
                        temporary: res.preview,
                      }
                    : p,
                ),
              },
          );
      }
    } catch (e) {
      notify(e.message, true);
    } finally {
      busy(null);
    }
  }
  async function fullTranslation() {
    const running = ["queued", "running"].includes(job?.status);
    try {
      await post(base + "/translation" + (running ? "/cancel" : ""));
      notify(
        running
          ? "翻译已停止，处理完成的段落会保留"
          : "已启动全文翻译，进度会保存在文献库中",
      );
      reload((n) => n + 1);
    } catch (e) {
      notify(e.message, true);
    }
  }
  function selection() {
    const value = window.getSelection()?.toString().trim();
    if (value && value.length <= 5000) {
      pick(value);
      setTranslation("");
    }
  }
  async function translateSelection() {
    if (!selected) return;
    const n = ++transient.current;
    busy("selection");
    try {
      const r = await post("/translate", { text: selected });
      if (n === transient.current) setTranslation(r.text);
    } catch (e) {
      notify(e.message, true);
    } finally {
      busy(null);
    }
  }
  function chooseFromPage(e) {
    if (!data || window.getSelection()?.toString().trim()) return;
    const rect = paper.current.getBoundingClientRect();
    const x = ((e.clientX - rect.left) / rect.width) * data.size[0],
      y = ((e.clientY - rect.top) / rect.height) * data.size[1];
    const c = data.chunks.find(
      ({ bbox: b }) =>
        b[0] - 1 <= x && b[2] + 1 >= x && b[1] - 1 <= y && b[3] + 1 >= y,
    );
    const word = data.words?.find(
      (w) => w[0] - 1 <= x && w[2] + 1 >= x && w[1] - 1 <= y && w[3] + 1 >= y,
    );
    const key = word?.[4]?.match(/\[([\w+-]+)\]/)?.[1];
    const linked = allEntries.get(e.target?.dataset?.cite || word?.[5]);
    if (linked && c?.kind !== "reference") {
      openRef(linked);
      return;
    }
    if (key && byLabel.get(key) && c?.kind !== "reference") {
      openRef(byLabel.get(key));
      return;
    }
    mark(c, true);
  }
  function resize(e) {
    if (!dock.current || window.innerWidth < 861) return;
    const rect = dock.current.getBoundingClientRect();
    setRatio(clamp(((e.clientX - rect.left) / rect.width) * 100, 34, 68));
  }
  if (!ready.length)
    return (
      <section className="library-empty">
        <BookOpen size={32} />
        <h2>先选择一篇可读文献</h2>
        <button className="button primary" onClick={() => setTab("library")}>
          回到文献库
        </button>
      </section>
    );
  const state = job?.status,
    running = ["queued", "running"].includes(state);
  let activeBox =
    marker || data?.chunks.find((c) => c.id === (hover || focus))?.bbox;
  if (view === "refs" && highlight && activeBox && data) {
    const start = data.chunks.findIndex((c) => c.id === highlight);
    const ids = new Set(detail?.references?.map((r) => r.chunk_id));
    for (const c of data.chunks.slice(start + 1, start + 5)) {
      if (
        c.kind !== "reference" ||
        ids.has(c.id) ||
        c.bbox[1] < activeBox[1] ||
        c.bbox[1] - activeBox[3] > 20
      )
        break;
      activeBox = [
        Math.min(c.bbox[0], activeBox[0]),
        activeBox[1],
        Math.max(c.bbox[2], activeBox[2]),
        Math.max(c.bbox[3], activeBox[3]),
      ];
    }
  }
  const returned = () => {
    if (trail.length) undo();
    else setTab(prior || "library");
  };
  return (
    <section className={"study-reader" + (fullScreen ? " focus-screen" : "")}>
      <header className="reader-head">
        <button className="reader-return" onClick={returned}>
          <ArrowLeft size={16} />
          {trail.length ? "返回引用处" : goNames[prior] || "文献库"}
        </button>
        <PaperPicker
          docs={ready}
          value={doc?.id || ""}
          onChange={changePaper}
        />
        <button
          className="button secondary small"
          onClick={() =>
            onAsk(
              [active],
              selected ? "请结合原文解释这段话 " + brief(selected, 450) : "",
            )
          }
        >
          <MessagesSquare size={15} />
          本文提问
        </button>
        <a
          className="icon-btn"
          href={"/api" + base + "/file#page=" + page}
          target="_blank"
          rel="noreferrer"
          title="原始 PDF"
        >
          <ExternalLink size={16} />
        </a>
        <button
          className="icon-btn"
          title={fullScreen ? "退出专注模式" : "专注模式"}
          onClick={() => expand(!fullScreen)}
        >
          {fullScreen ? <X size={18} /> : <ScanLine size={17} />}
        </button>
      </header>
      <div className="reader-actions">
        <button
          className={tree ? "mini-active" : ""}
          aria-pressed={tree}
          onClick={() => showTree(!tree)}
        >
          <ListTree size={16} />
          目录
        </button>
        <div className="page-control">
          <button
            title="上一页"
            disabled={page <= 1}
            onClick={() => jump(page - 1)}
          >
            <ChevronLeft size={16} />
          </button>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              jump(parseInt(place, 10) || page);
            }}
          >
            <input
              value={place}
              inputMode="numeric"
              aria-label="跳转页码"
              onBlur={() => editPlace(String(page))}
              onChange={(e) => editPlace(e.target.value)}
            />
          </form>
          <span>/ {doc?.page_count}</span>
          <button
            title="下一页"
            disabled={page >= doc?.page_count}
            onClick={() => jump(page + 1)}
          >
            <ChevronRight size={16} />
          </button>
        </div>
        <div className="zoom-control">
          <button
            title="缩小原文"
            onClick={() => scale(Math.max(70, zoom - 10))}
          >
            <Minus size={14} />
          </button>
          <button title="适应宽度" onClick={() => scale(100)}>
            {zoom}%
          </button>
          <button
            title="放大原文"
            onClick={() => scale(Math.min(220, zoom + 10))}
          >
            <Plus size={14} />
          </button>
        </div>
        <button
          className={paired ? "mini-active" : ""}
          aria-pressed={paired}
          onClick={() => pair(!paired)}
        >
          {paired ? <Link2 size={15} /> : <Link2Off size={15} />}
          {paired ? "联动滚动" : "独立滚动"}
        </button>
        <div className="reader-spacer" />
        {data && <TranslationAudit base={base} jump={jump} review={review} />}
        <button
          disabled={!!waiting || !data}
          onClick={() => translate(data.chunks.filter((c) => !c.translation))}
        >
          <Languages size={15} />
          翻译本页
        </button>
        {!review && (
          <button
            disabled={doc?.status !== "ready" || state === "done"}
            title={job?.error || "按段落处理，公式及代码保留原文"}
            onClick={fullTranslation}
          >
            {running ? (
              <Loader2 className="spin" size={14} />
            ) : (
              <BookOpen size={15} />
            )}
            {running
              ? "停止 " + job.completed + "/" + job.total
              : state === "done"
                ? "全篇已处理"
                : state && state !== "none"
                  ? "继续全文翻译"
                  : "全文翻译"}
          </button>
        )}
        <a
          title="导出译文 Markdown"
          href={"/api" + base + "/translation/export"}
        >
          <Download size={15} />
          译文
        </a>
      </div>

      {err ? (
        <p className="soft-warn" role="alert">
          {err}{" "}
          <button className="text-button" onClick={() => reload((n) => n + 1)}>
            重试
          </button>
        </p>
      ) : !doc ||
        !data ||
        !detail ||
        data.page !== page ||
        detail.id !== active ? (
        <div className="work-busy">
          <Loader2 className="spin" size={18} />
          读取第 {page} 页
        </div>
      ) : (
        <>
          {job?.error && <p className="soft-warn">翻译暂停 · {job.error}</p>}
          {waiting && typeof waiting === "number" && (
            <div className="reader-progress">
              <Loader2 size={14} className="spin" />
              正在处理本页译文{" "}
              <button
                onClick={() => {
                  stop.current = true;
                }}
              >
                完成当前段后停止
              </button>
            </div>
          )}
          <div className="mobile-reader-switch">
            <button
              aria-pressed={section === "original"}
              className={section === "original" ? "chosen" : ""}
              onClick={() => focusSection("original")}
            >
              原始页面
            </button>
            <button
              aria-pressed={section === "text"}
              className={section === "text" ? "chosen" : ""}
              onClick={() => focusSection("text")}
            >
              译文与工具
            </button>
          </div>
          <div className="reading-station">
            {tree && (
              <Outline
                detail={detail}
                page={page}
                jump={(p, id) => {
                  jump(p, id);
                  if (window.innerWidth < 1160) showTree(false);
                }}
              />
            )}
            <div
              ref={dock}
              className={"tandem view-" + section}
              style={{ "--split": ratio + "%" }}
            >
              <section className="original-pane">
                <header>
                  <b>
                    <BookOpen size={14} />
                    原文
                  </b>
                  <span>第 {page} 页</span>
                  {columnZoom > 100 && (
                    <button
                      type="button"
                      className="evidence-zoom"
                      onClick={() => {
                        setHighlight(entry.id);
                        scale(zoom === columnZoom ? 100 : null);
                      }}
                    >
                      {zoom === columnZoom ? "查看整页" : "放大本段"}
                    </button>
                  )}
                  <span>
                    {data.words?.length
                      ? "可划词翻译"
                      : "图像页 · 右侧选取识别文本"}
                  </span>
                </header>
                <div
                  className="original-viewport"
                  ref={original}
                  onMouseUp={selection}
                  onScroll={() => syncPanes(original.current)}
                >
                  <div
                    className="paper-sheet"
                    ref={paper}
                    style={{
                      width: zoom + "%",
                      aspectRatio: data.size[0] + "/" + data.size[1],
                    }}
                    onClick={chooseFromPage}
                  >
                    <WordPage path={"/api" + pagePath} data={data} />
                    {activeBox && (
                      <span
                        className="area-highlight"
                        style={cssRect(activeBox, data.size)}
                      />
                    )}
                  </div>
                </div>
              </section>
              <div
                className="pane-divider"
                role="separator"
                aria-label="调整原文和译文宽度"
                aria-orientation="vertical"
                tabIndex={0}
                aria-valuemin={34}
                aria-valuemax={68}
                aria-valuenow={Math.round(ratio)}
                onPointerDown={(e) => {
                  e.currentTarget.setPointerCapture(e.pointerId);
                  resize(e);
                }}
                onPointerMove={(e) =>
                  e.currentTarget.hasPointerCapture(e.pointerId) && resize(e)
                }
                onKeyDown={(e) => {
                  if (["ArrowLeft", "ArrowRight"].includes(e.key)) {
                    e.stopPropagation();
                    e.preventDefault();
                    setRatio((n) =>
                      clamp(n + (e.key === "ArrowLeft" ? -3 : 3), 34, 68),
                    );
                  }
                }}
              >
                <GripVertical size={14} />
              </div>
              <section className="notes-pane">
                <header>
                  {tabs.map(([k, name]) => (
                    <button
                      key={k}
                      aria-pressed={view === k}
                      onClick={() => {
                        mode(k);
                        if (text.current) text.current.scrollTop = 0;
                      }}
                    >
                      {name}
                    </button>
                  ))}
                </header>
                <div
                  className="notes-viewport"
                  ref={text}
                  onMouseUp={selection}
                  onScroll={() => syncPanes(text.current)}
                >
                  {view === "text" && (
                    <div className="page-blocks">
                      {data.chunks.map((c) => (
                        <article
                          key={c.id}
                          className={
                            "read-chunk " +
                            c.kind +
                            (focus === c.id ? " selected" : "")
                          }
                          id={"read-block-" + c.id}
                          onMouseEnter={() => setHover(c.id)}
                          onMouseLeave={() => setHover(null)}
                          onClick={() => {
                            if (!window.getSelection()?.toString().trim())
                              mark(c);
                          }}
                        >
                          <div className="passage-info">
                            <button
                              onClick={(e) => {
                                e.stopPropagation();
                                mark(c);
                                focusSection("original");
                              }}
                              title="定位原文"
                            >
                              <ScanLine size={13} />
                              {names[c.kind] || c.kind} {c.ordinal + 1}
                            </button>
                            <span>
                              {c.temporary ? "本页预览 · " : ""}
                              {c.translation_model === "reader/revised"
                                ? "读者校订"
                                : c.translation_model === "original/review"
                                  ? "需要复核"
                                  : c.translation_model === "original/verbatim"
                                    ? "保留原文"
                                    : c.translation
                                      ? "机器译文"
                                      : ""}
                            </span>
                            <SavePassage
                              compact
                              source={{ ...c, doc_id: active, page: data.page }}
                              notify={notify}
                            />
                            {!review && (
                              <TranslationEdit
                                base={base}
                                chunk={c}
                                disabled={!!waiting || running}
                                saved={(res) => {
                                  setData(
                                    (previous) =>
                                      previous && {
                                        ...previous,
                                        chunks: previous.chunks.map((s) =>
                                          s.id === c.id
                                            ? {
                                                ...s,
                                                translation: res.text,
                                                translation_model: res.model,
                                                translation_revision:
                                                  res.revision,
                                              }
                                            : s,
                                        ),
                                      },
                                  );
                                  notify("校订已保存，导出时将注明读者校订");
                                }}
                              />
                            )}
                            {c.translation_model !== "reader/revised" && (
                              <button
                                className="translate-chunk"
                                disabled={!!waiting}
                                onClick={(e) => {
                                  e.stopPropagation();
                                  translate([c], !!c.translation);
                                }}
                              >
                                {waiting === c.id ? (
                                  <Loader2 size={13} className="spin" />
                                ) : (
                                  <Languages size={13} />
                                )}
                                {c.translation ? "重译" : "翻译"}
                              </button>
                            )}
                          </div>
                          <p className="passage-en">
                            <CitedPassage
                              chunk={c}
                              byLabel={byLabel}
                              allEntries={allEntries}
                              open={openRef}
                            />
                          </p>
                          {c.translation && c.translation !== c.text && (
                            <p className="passage-zh">
                              <LinkedText
                                text={c.translation}
                                byLabel={byLabel}
                                open={openRef}
                                active={c.kind !== "reference"}
                              />
                            </p>
                          )}
                          {c.kind === "reference" &&
                            detail.references
                              .filter((r) => r.chunk_id === c.id)
                              .map((r) => (
                                <button
                                  key={r.id}
                                  className="text-button"
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    openRef(r);
                                  }}
                                >
                                  查看正文引用 <ArrowUpRight size={14} />
                                </button>
                              ))}
                        </article>
                      ))}
                      {!data.chunks.length && (
                        <p className="muted">
                          本页没有可读取的文字。请查看左侧 PDF 页面。
                        </p>
                      )}
                      {page < doc.page_count && (
                        <button
                          className="text-button next-page"
                          onClick={() => jump(page + 1)}
                        >
                          继续阅读第 {page + 1} 页 <ArrowRight size={16} />
                        </button>
                      )}
                    </div>
                  )}
                  {view === "parts" && (
                    <PageStructures
                      key={active + "-" + page}
                      docId={active}
                      detail={detail}
                      onWrite={onWrite}
                      page={page}
                      notify={notify}
                      review={review}
                      onAsk={onAsk}
                      locate={(box) => {
                        draw(box);
                        focusSection("original");
                        requestAnimationFrame(() => locate(box));
                      }}
                    />
                  )}
                  {view === "refs" && (
                    <References
                      detail={detail}
                      selected={focusRef}
                      onRef={openRef}
                      onJump={(p, id) => jump(p, id)}
                      onFollow={(id) => {
                        keepSpot();
                        setActive(id);
                        setPage(1);
                        setHighlight(null);
                        select(null);
                        mode("text");
                      }}
                      onDiscover={onDiscover}
                    />
                  )}
                  {view === "meta" && (
                    <PaperInfo
                      detail={detail}
                      compare={compare}
                      onAsk={onAsk}
                      onDiscover={onDiscover}
                      locate={(id) => {
                        keepSpot();
                        jump(1, id);
                      }}
                    />
                  )}
                </div>
              </section>
            </div>
          </div>
          {selected && (
            <aside className="selection-panel">
              <div>
                <strong>划词翻译</strong>
                <button
                  className="icon-btn"
                  aria-label="关闭划词翻译"
                  onClick={() => {
                    transient.current++;
                    pick("");
                    setTranslation("");
                  }}
                >
                  <X size={16} />
                </button>
              </div>
              <p>{brief(selected, 280)}</p>
              {translation && <p className="passage-zh">{translation}</p>}
              <div>
                <button
                  className="text-button"
                  disabled={!!waiting}
                  onClick={translateSelection}
                >
                  {waiting === "selection" ? (
                    <Loader2 size={14} className="spin" />
                  ) : (
                    <Languages size={14} />
                  )}
                  翻译所选内容
                </button>
                <button
                  className="text-button"
                  onClick={() =>
                    onAsk(
                      [active],
                      "请根据原文解释这段内容 " + brief(selected, 480),
                    )
                  }
                >
                  <MessagesSquare size={14} />
                  提问
                </button>
              </div>
            </aside>
          )}
          {comparison && (
            <VersionReview
              pair={{ current: detail, other: comparison }}
              onClose={() => compare(null)}
              onResolved={(id) => {
                if (id && id !== active) changePaper(id);
                refresh();
                reload((n) => n + 1);
              }}
              notify={notify}
              review={review}
              openSource={(s) => {
                setActive(s.doc_id);
                setPage(s.page);
                setHighlight(s.id);
                mode("text");
              }}
            />
          )}
        </>
      )}
    </section>
  );
}
