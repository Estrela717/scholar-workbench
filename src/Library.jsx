import { useEffect, useState, useRef } from "react";
import {
  ArrowUpRight,
  ArrowRight,
  BookOpen,
  Check,
  ChevronDown,
  Download,
  FileText,
  Files,
  FolderPlus,
  Layers,
  Loader2,
  MessagesSquare,
  Network,
  Plus,
  RefreshCw,
  Search,
  Star,
  Trash2,
  X,
} from "lucide-react";
import { api, brief, label, post } from "./client";
import { VersionInbox } from "./Versions";
import { ReviewShelf } from "./ReviewShelf";

const stateName = {
  ready: "已就绪",
  queued: "等待解析",
  parsing: "解析中",
  indexing: "索引中",
  error: "解析失败",
  interrupted: "已中断",
};
const num = (n) => n.toLocaleString("zh-CN");
const usable = (p) =>
  ["ready", "indexing"].includes(p.status) && p.page_count > 0;
function AuthorList({ paper }) {
  const names = paper.authors?.split(/, | and |，/).filter(Boolean) || [];
  return (
    <span title={paper.authors}>
      {names.length > 2
        ? names.slice(0, 2).join(", ") + " 等"
        : brief(names.join(", "), 86) || paper.filename}
    </span>
  );
}

function Cover({ paper, page = 1 }) {
  if (!usable(paper))
    return (
      <div className="paper-fallback">
        <FileText size={20} />
      </div>
    );
  return (
    <img
      loading="lazy"
      alt=""
      src={"/api/documents/" + paper.id + "/pages/" + page + "/thumbnail"}
    />
  );
}

function ReadingQueue({ docs, active, page, openSource, onAsk, setTab }) {
  const activePaper = docs.find((d) => d.id === active && usable(d));
  const featured =
    activePaper ||
    docs.find((p) => p.starred && usable(p)) ||
    docs.find((p) => usable(p) && p.arxiv_id) ||
    docs.find(usable);
  if (!featured) return null;
  const pos = activePaper ? Math.min(page, featured.page_count) : 1;
  return (
    <div className="lab-overview">
      <button
        className="resume-reading"
        onClick={() => openSource({ doc_id: featured.id, page: pos })}
      >
        <div className="resume-cover">
          <Cover paper={featured} page={pos} />
        </div>
        <div className="resume-body">
          <small>
            <BookOpen size={15} />
            {activePaper ? "继续阅读" : "打开文献"}
            <i /> 第 {pos} 页，共 {featured.page_count} 页
          </small>
          <b>{label(featured)}</b>
          <span>
            <AuthorList paper={featured} />
          </span>
          <em>
            进入双语阅读 <ArrowRight size={15} />
          </em>
        </div>
      </button>
      <div className="launchpad">
        <button onClick={() => onAsk([featured.id])}>
          <span>
            <MessagesSquare size={21} />
          </span>
          <div>
            <b>带着问题读</b>
            <small>在这篇文献中追溯原句</small>
          </div>
          <ArrowUpRight size={17} />
        </button>
        <button onClick={() => setTab("graph")}>
          <span>
            <Network size={21} />
          </span>
          <div>
            <b>探索引用关系</b>
            <small>寻找基石论文和后续进展</small>
          </div>
          <ArrowUpRight size={17} />
        </button>
      </div>
    </div>
  );
}

export function PaperLibrary({
  docs,
  active,
  page,
  stats,
  openSource,
  notify,
  refresh,
  setActive,
  autoPair,
  onImport,
  onAsk,
  setTab,
  onGraph,
  onDiscover,
}) {
  const [query, setQuery] = useState(""),
    [filter, select] = useState("all"),
    [order, sort] = useState("recent"),
    [chosen, choose] = useState([]),
    [pairs, setPairs] = useState([]),
    [limit, showMore] = useState(16),
    [increment, reload] = useState(0),
    [confirm, setConfirm] = useState(null);
  const search = useRef(null);
  const review = stats?.review;
  useEffect(() => {
    const handle = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        search.current?.focus();
      }
      if (e.key === "Escape") {
        setConfirm(null);
        if (document.activeElement === search.current) setQuery("");
      }
    };
    window.addEventListener("keydown", handle);
    return () => window.removeEventListener("keydown", handle);
  }, []);
  function toggle(id) {
    choose((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id],
    );
  }
  const filters = [
    ["all", "全部", () => true],
    ["stars", "收藏", (p) => p.starred],
    ["ocr", "需核对", (p) => p.warning_count || p.error],
    ["long", "长文档", (p) => p.page_count >= 100],
    [
      "pending",
      "处理中",
      (p) => ["queued", "parsing", "indexing"].includes(p.status),
    ],
  ];
  const currentFilter = filters.find((f) => f[0] === filter);
  const words = query.trim().toLowerCase().split(/\s+/);
  const rows = docs.filter(
    (d) =>
      currentFilter[2](d) &&
      words.every((word) =>
        [d.title, d.filename, d.authors, d.arxiv_id, d.year, d.doi]
          .join(" ")
          .toLowerCase()
          .includes(word),
      ),
  );
  if (order === "year")
    rows.sort(
      (a, b) => b.year.localeCompare(a.year) || a.title.localeCompare(b.title),
    );
  if (order === "title") rows.sort((a, b) => a.title.localeCompare(b.title));
  if (order === "pages") rows.sort((a, b) => b.page_count - a.page_count);
  const scope = chosen.filter((id) =>
    docs.some((d) => d.id === id && usable(d)),
  );
  const total = (key) => num(docs.reduce((n, d) => n + (d[key] || 0), 0));
  async function act(p, action) {
    try {
      if (action === "remove") {
        if (confirm !== p.id) {
          setConfirm(p.id);
          return;
        }
        await api("/documents/" + p.id, { method: "DELETE" });
        notify("已移除文献和本地索引");
        if (active === p.id) setActive(null);
        setConfirm(null);
      } else await post("/documents/" + p.id + "/" + action);
      await refresh();
    } catch (e) {
      notify(e.message, true);
    }
  }
  return (
    <section className="library-view">
      <header className="study-heading">
        <div>
          <span className="eyebrow">RESEARCH LIBRARY</span>
          <h1>文献库</h1>
          <p className="overview-counts">
            {docs.length} 份文档 <i /> {total("page_count")} 页 <i />{" "}
            {total("indexed_chunks")} 个内容块已建立语义索引
          </p>
        </div>
        <div className="desk-actions">
          {docs.length > 0 && (
            <a href="/api/export/bibtex" className="button secondary small">
              <Download size={15} />
              导出 BibTeX
            </a>
          )}
          {!review && (
            <button className="button primary" onClick={onImport}>
              <Plus size={17} />
              导入文献
            </button>
          )}
        </div>
      </header>
      {review && <ReviewShelf {...{ docs, openSource, notify }} />}
      <ReadingQueue {...{ docs, active, page, onAsk, openSource, setTab }} />
      <VersionInbox
        {...{
          docs,
          pairs,
          setPairs,
          openSource,
          notify,
          review,
          setActive,
          increment,
          autoPair,
        }}
        refresh={() => {
          reload((n) => n + 1);
          refresh();
        }}
      />
      {!docs.length ? (
        <div className="library-empty">
          <FolderPlus size={31} />
          <h2>从第一篇论文开始</h2>
          <p>导入一份 PDF 或一组论文。解析后可以对照原文、追踪引用并提问。</p>
          {!review && (
            <button className="button primary" onClick={onImport}>
              <Plus size={16} />
              选择 PDF 文件
            </button>
          )}
          <button className="text-button" onClick={() => setTab("discover")}>
            检索 arXiv <ArrowRight size={15} />
          </button>
        </div>
      ) : (
        <>
          <div className="lib-controls">
            <div className="library-tabs">
              {filters.map(([id, name, match]) => (
                <button
                  className={filter === id ? "here" : ""}
                  aria-pressed={filter === id}
                  key={id}
                  onClick={() => {
                    select(id);
                    showMore(16);
                  }}
                >
                  {name}
                  <small>{docs.filter(match).length}</small>
                </button>
              ))}
            </div>
            <div className="shelf-search">
              <label>
                <Search size={16} />
                <input
                  type="search"
                  ref={search}
                  value={query}
                  onChange={(e) => {
                    setQuery(e.target.value);
                    showMore(16);
                  }}
                  aria-label="搜索文献"
                  placeholder="标题、作者、编号"
                />
                {!query && <kbd>Ctrl K</kbd>}
              </label>
              <select
                value={order}
                aria-label="文献排序"
                onChange={(e) => sort(e.target.value)}
              >
                <option value="recent">最近导入</option>
                <option value="year">最新发表</option>
                <option value="title">标题 A–Z</option>
                <option value="pages">页数最多</option>
              </select>
            </div>
          </div>
          {scope.length > 0 && (
            <div className="batch-bar">
              <b>已选 {scope.length} 篇</b>
              <button onClick={() => onAsk(scope)}>
                <MessagesSquare size={15} />
                联合问答
              </button>
              <button onClick={() => onGraph(scope)}>
                <Network size={15} />
                局域图谱
              </button>
              <button onClick={() => choose([])}>
                <X size={15} />
                取消选择
              </button>
            </div>
          )}
          <div className="shelf">
            <div className="shelf-label">
              <input
                type="checkbox"
                aria-label="选择当前可读文献"
                checked={
                  rows.some(usable) &&
                  rows.filter(usable).every((p) => scope.includes(p.id))
                }
                onChange={(e) =>
                  choose(
                    e.target.checked
                      ? rows.filter(usable).map((p) => p.id)
                      : [],
                  )
                }
              />
              <span>文献信息</span>
              <span>发表年份</span>
              <span>解析与索引</span>
              <span>操作</span>
            </div>
            {!rows.length && (
              <div className="blank-library">
                当前筛选下没有文献。
                <button
                  className="text-button"
                  onClick={() => {
                    select("all");
                    setQuery("");
                  }}
                >
                  清除筛选
                </button>
              </div>
            )}
            {rows.slice(0, limit).map((p) => {
              const readable = usable(p),
                pending = ["queued", "parsing", "indexing"].includes(p.status);
              return (
                <article
                  className={
                    "shelf-row " + (scope.includes(p.id) ? "row-active" : "")
                  }
                  key={p.id}
                >
                  <input
                    type="checkbox"
                    checked={scope.includes(p.id)}
                    disabled={!readable}
                    aria-label={"选择 " + p.filename}
                    onChange={() => toggle(p.id)}
                  />
                  <button
                    className="paper-title"
                    title={p.filename}
                    disabled={!readable}
                    onClick={() =>
                      openSource({
                        doc_id: p.id,
                        page: p.id === active ? page : 1,
                      })
                    }
                  >
                    <div className="mini-paper">
                      <Cover paper={p} />
                    </div>
                    <div className="paper-info">
                      <b>{p.title}</b>
                      <AuthorList paper={p} />
                      <small>
                        {p.arxiv_id && <em>{p.arxiv_id}</em>}
                        {p.page_count} 页&emsp;{p.reference_count} 条书目
                        {p.warning_count > 0 && (
                          <strong>需核对 {p.warning_count} 项</strong>
                        )}
                      </small>
                    </div>
                  </button>
                  <span className="year-label">{p.year || "—"}</span>
                  <div className="index-info">
                    <b
                      className={
                        pending ? "working" : !readable ? "problem" : ""
                      }
                    >
                      {pending ? (
                        <Loader2 size={13} className="spin" />
                      ) : readable ? (
                        <Check size={13} />
                      ) : null}
                      {pending
                        ? stateName[p.status] + " " + p.progress + "%"
                        : readable &&
                            p.indexed_chunks === p.chunk_count &&
                            p.chunk_count
                          ? "混合检索"
                          : readable
                            ? "关键词检索"
                            : stateName[p.status]}
                    </b>
                    {pending ? (
                      <progress max="100" value={p.progress} />
                    ) : readable ? (
                      <small>
                        {num(p.chunk_count)} 块
                        {p.translated ? " · 已处理 " + p.translated : ""}
                      </small>
                    ) : null}
                    {p.error && (
                      <small className="doc-error" title={p.error}>
                        {brief(p.error, 28)}
                      </small>
                    )}
                  </div>
                  <div className="paper-tools">
                    {!review && (
                      <button
                        className={"icon-btn " + (p.starred ? "saved" : "")}
                        title={p.starred ? "取消收藏" : "收藏文献"}
                        onClick={() => act(p, "star")}
                      >
                        <Star
                          size={16}
                          fill={p.starred ? "currentColor" : "none"}
                        />
                      </button>
                    )}
                    {readable && (
                      <>
                        <button
                          className="icon-btn"
                          title="针对这篇文献提问"
                          onClick={() => onAsk([p.id])}
                        >
                          <MessagesSquare size={16} />
                        </button>
                        <button
                          className="icon-btn"
                          title="沿参考文献检索"
                          onClick={() => onDiscover(p.id)}
                        >
                          <Files size={16} />
                        </button>
                      </>
                    )}
                    {!pending && !review && (
                      <>
                        {readable && p.indexed_chunks < p.chunk_count && (
                          <button
                            className="icon-btn"
                            title="补建语义索引"
                            onClick={() => act(p, "index")}
                          >
                            <Layers size={16} />
                          </button>
                        )}
                        {!readable && (
                          <button
                            className="icon-btn"
                            title="重试解析"
                            onClick={() => act(p, "parse")}
                          >
                            <RefreshCw size={16} />
                          </button>
                        )}
                        <button
                          className="icon-btn remove-paper"
                          title="移除文件"
                          onClick={() => act(p, "remove")}
                        >
                          <Trash2 size={15} />
                        </button>
                      </>
                    )}
                  </div>
                  {confirm === p.id && (
                    <div className="inline-confirm" role="alert">
                      移除 {p.filename}{" "}
                      及其索引、译文和证据夹批注？已保存的问答和草稿会保留摘录。移除操作无法撤销。
                      <button onClick={() => setConfirm(null)}>取消</button>
                      <button
                        className="danger"
                        onClick={() => act(p, "remove")}
                      >
                        确认移除
                      </button>
                    </div>
                  )}
                </article>
              );
            })}
          </div>
          {rows.length > limit && (
            <button
              className="load-shelf text-button"
              onClick={() => showMore((n) => n + 16)}
            >
              继续加载，剩余 {rows.length - limit} 篇 <ChevronDown size={15} />
            </button>
          )}
        </>
      )}
    </section>
  );
}
