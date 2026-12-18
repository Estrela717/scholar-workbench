import { useEffect, useRef, useState } from "react";
import {
  ArrowUpRight,
  BellPlus,
  BookMarked,
  BookOpen,
  CheckCheck,
  ChevronRight,
  CircleAlert,
  Compass,
  Download,
  ExternalLink,
  FileSearch,
  GitBranch,
  Github,
  History,
  Loader2,
  Pause,
  Play,
  RefreshCw,
  Search,
  Star,
  ThumbsDown,
  ThumbsUp,
  Trash2,
} from "lucide-react";
import { api, brief, post } from "./client";
import { PaperPicker } from "./PaperPicker";
import "./discovery.css";

const pretty = (t) =>
  t
    ? new Date(t).toLocaleString("zh-CN", {
        hour12: false,
        year: "numeric",
        month: "2-digit",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
      })
    : "尚未更新";
const actions = [
  ["catalog", "检索与推荐", Compass],
  ["refs", "沿引文查找", GitBranch],
  ["tracks", "主题追踪", BellPlus],
];
const linkProps = { target: "_blank", rel: "noreferrer noopener" };

function RepoCheck({ item, inspect, busy }) {
  const [choice, select] = useState(0);
  const i = item.repositories[choice] ? choice : 0;
  const name = item.repositories[i],
    check = item.checks[i];
  if (!name)
    return (
      <div className="repo-empty">
        <Github size={16} />
        摘要和附注中未识别到 GitHub 地址。
      </div>
    );
  return (
    <div className="repo-check">
      <div className="repo-name">
        <Github size={17} />
        <a href={"https://github.com/" + name} {...linkProps}>
          {name} <ArrowUpRight size={14} />
        </a>
      </div>
      {item.repositories.length > 1 && (
        <select
          aria-label="选择仓库"
          value={i}
          onChange={(e) => select(+e.target.value)}
        >
          {item.repositories.map((r, j) => (
            <option key={r} value={j}>
              {r}
            </option>
          ))}
        </select>
      )}
      {check && (
        <>
          <div className="repo-grid">
            <span>
              可见状态<b>{check.archived ? "已归档或停用" : "公开"}</b>
            </span>
            <span>
              声明许可<b>{check.license || "未识别"}</b>
            </span>
            <span>
              说明文件<b>{check.readme || "根目录未见"}</b>
            </span>
            <span>
              依赖与安装<b>{check.files.join(" · ") || "根目录未见"}</b>
            </span>
          </div>
          <small>
            {[check.language, check.pushed_at && "最近推送 " + check.pushed_at]
              .filter(Boolean)
              .join(" · ")}
          </small>
          {check.code.length > 0 && (
            <small>代码文件&emsp;{check.code.join(" · ")}</small>
          )}
          <small>{check.scope}</small>
        </>
      )}
      <div className="repo-bottom">
        <button
          className="text-button"
          onClick={() => inspect(item, i)}
          disabled={!!busy}
        >
          {busy === "repo" ? (
            <Loader2 size={14} className="spin" />
          ) : (
            <RefreshCw size={14} />
          )}
          {check ? "重新核查" : "核查公开仓库"}
        </button>
        {check && (
          <small>
            {check.stale ? "历史记录 · " : ""}
            {pretty(check.checked_at)}
          </small>
        )}
      </div>
    </div>
  );
}

function ResultList({
  items,
  inspect,
  react,
  read,
  download,
  busy,
  review,
  active,
  setActive,
  tracked,
  filter,
  setFilter,
}) {
  const [expanded, expand] = useState(false);
  const list = items.filter(
    (p) =>
      filter === "all" ||
      (filter === "code" && p.repositories?.length) ||
      (filter === "new" && !p.local_id) ||
      (filter === "liked" && p.feedback === 1),
  );
  const pick = list.find((x) => x.id === active) || list[0];
  const detail = useRef(null);
  function choose(p) {
    setActive(p.id);
    expand(false);
    if (window.innerWidth <= 1000)
      detail.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }
  return (
    <>
      <div className="radar-toolbar">
        <div className="discovery-filter">
          {[
            ["all", "全部"],
            ["code", "有代码线索"],
            ["new", "尚未入库"],
            ["liked", "感兴趣"],
          ].map(([k, t]) => (
            <button
              key={k}
              aria-pressed={filter === k}
              onClick={() => setFilter(k)}
            >
              {t}
            </button>
          ))}
        </div>
        <small>{list.length} 条记录</small>
      </div>
      {pick ? (
        <div className="discovery-columns">
          <div className="paper-options">
            {list.map((p) => (
              <button
                key={p.id + (p.topic || "")}
                className={p.id === pick.id ? "here" : ""}
                onClick={() => choose(p)}
              >
                <div className="paper-data">
                  {p.topic && (
                    <em>
                      {p.is_new ? "新 · " : ""}
                      {p.topic}
                    </em>
                  )}
                  <span>
                    {p.published}&emsp;{p.category}
                  </span>
                  {p.local_id && <i>已入库</i>}
                  {p.repositories.length > 0 && (
                    <i className="with-code">
                      <Github size={12} />{" "}
                      {p.checks.some(Boolean) ? "已查仓库" : "GitHub"}
                    </i>
                  )}
                  {p.feedback !== 0 &&
                    (p.feedback === 1 ? (
                      <ThumbsUp size={14} />
                    ) : (
                      <ThumbsDown size={14} />
                    ))}
                </div>
                <b>{p.title}</b>
                <small>{brief(p.authors, 85)}</small>
                <div className="why-recommend">
                  {p.title_similarity != null && (
                    <i>题名相似 {Math.round(p.title_similarity * 100)}%</i>
                  )}
                  <span>{p.recommendation_reason}</span>
                  <ChevronRight size={16} />
                </div>
              </button>
            ))}
          </div>
          <aside className="discovery-detail" ref={detail} key={pick.id}>
            <div className="paper-data">
              <a href={pick.url} {...linkProps}>
                arXiv · {pick.id} <ExternalLink size={13} />
              </a>
              <div className="preference-pair">
                {[
                  [1, "感兴趣", ThumbsUp],
                  [-1, "减少推荐", ThumbsDown],
                ].map(([v, title, Icon]) => (
                  <button
                    key={v}
                    aria-label={title}
                    title={title}
                    aria-pressed={pick.feedback === v}
                    disabled={!!busy}
                    onClick={() => react(pick, v)}
                  >
                    <Icon size={15} />
                  </button>
                ))}
              </div>
            </div>
            <h2>{pick.title}</h2>
            <p className="authors">{brief(pick.authors, 260)}</p>
            <div className="catalog-paper-actions">
              {pick.local_id ? (
                <button
                  className="button primary small"
                  onClick={() => read({ doc_id: pick.local_id, page: 1 })}
                >
                  <BookOpen size={15} />
                  阅读本地版本
                </button>
              ) : (
                !review && (
                  <button
                    className="button primary small"
                    disabled={!!busy}
                    onClick={() => download(pick)}
                  >
                    {busy === "import" ? (
                      <Loader2 className="spin" size={15} />
                    ) : (
                      <Download size={15} />
                    )}
                    下载并入库
                  </button>
                )
              )}
              {pick.other_version && (
                <button
                  className="text-button"
                  onClick={() => read({ doc_id: pick.other_version, page: 1 })}
                >
                  库中有其他版本
                </button>
              )}
              <a href={pick.pdf_url} className="text-button" {...linkProps}>
                来源 PDF <ArrowUpRight size={15} />
              </a>
            </div>
            <h3>推荐依据</h3>
            {pick.related ? (
              <button
                className="similar-paper"
                title="阅读相关的本地文献"
                onClick={() => read({ doc_id: pick.related.id, page: 1 })}
              >
                {pick.related.starred ? (
                  <Star size={17} />
                ) : (
                  <BookMarked size={17} />
                )}
                <span>{pick.related.title}</span>
                <ChevronRight size={15} />
              </button>
            ) : (
              <small>暂未检出足够接近的本地论文。</small>
            )}
            {!!pick.terms.length && (
              <div className="affinity-words">
                {pick.terms.map((t) => (
                  <span key={t}>{t}</span>
                ))}
              </div>
            )}
            <small>
              主题相似度 {pick.relevance.toFixed(3)}&emsp;代码加分{" "}
              {pick.bonus.toFixed(3)}&emsp;相邻偏好{" "}
              {pick.adaptation > 0 ? "+" : ""}
              {pick.adaptation.toFixed(3)}
            </small>
            <h3>复现线索</h3>
            <RepoCheck {...{ item: pick, busy, inspect }} />
            <h3>arXiv 摘要</h3>
            <p className={expanded ? "article-full" : "article-crop"}>
              {pick.abstract ||
                "此离线条目仅含题名和书目信息，可打开 arXiv 核查摘要。"}
            </p>
            {pick.abstract?.length > 175 && (
              <button className="text-button" onClick={() => expand(!expanded)}>
                {expanded ? "收起摘要" : "展开摘要"}
              </button>
            )}
          </aside>
        </div>
      ) : (
        <div className="discovery-empty">
          <FileSearch size={26} />
          <b>
            {items.length
              ? "此筛选条件下没有记录"
              : tracked
                ? "还没有追踪记录"
                : "暂时没有匹配的论文"}
          </b>
          <p>
            {items.length
              ? "切换筛选条件即可查看其他结果。"
              : tracked
                ? "添加主题并刷新后，新论文会出现在这里。"
                : "可尝试英文关键词、完整标题、arXiv 编号，或切换到公开样本。"}
          </p>
        </div>
      )}
    </>
  );
}

function Subscriptions({ tracking, mutate, busy, topic, setTopic, review }) {
  const [interval, change] = useState(24);
  return (
    <div className="subscription-panel">
      <form
        className="discovery-query"
        onSubmit={(e) => {
          e.preventDefault();
          mutate("add", { topic, enabled: true, interval_hours: interval });
        }}
      >
        <BellPlus size={19} />
        <input
          required
          value={topic}
          minLength={2}
          maxLength={150}
          aria-label="追踪主题"
          placeholder="英文术语或分类，例如 cat:cs.CL"
          onChange={(e) => setTopic(e.target.value)}
        />
        {!review && (
          <select
            aria-label="刷新周期"
            value={interval}
            onChange={(e) => change(+e.target.value)}
          >
            {[1, 6, 12, 24, 72, 168].map((n) => (
              <option value={n} key={n}>
                每 {n} 小时
              </option>
            ))}
          </select>
        )}
        <button
          className="button primary small"
          disabled={!!busy || topic.trim().length < 2}
        >
          添加追踪
        </button>
      </form>
      <div className="subscription-tools">
        <small>
          {review
            ? "评审空间只支持手动刷新，主题会发给 arXiv。可在本机版设置定期更新。"
            : "应用运行时按期从 arXiv 更新。主题会发往该服务，结果与偏好保留在本机。"}
        </small>
        <div>
          <button
            className="text-button"
            disabled={!!busy || !tracking.topics.some((x) => x.enabled)}
            onClick={() => mutate("refresh")}
          >
            <RefreshCw size={14} className={busy === "track" ? "spin" : ""} />
            立即刷新
          </button>
          <button
            className="text-button"
            disabled={!!busy || !tracking.results.some((x) => x.is_new)}
            onClick={() => mutate("read")}
          >
            <CheckCheck size={15} />
            全部已读
          </button>
        </div>
      </div>
      {tracking.topics.map((x) => (
        <div key={x.topic} className="subscription-topic">
          <div>
            <b>{x.topic}</b>
            <small>
              {x.enabled
                ? review
                  ? "手动更新"
                  : "每 " + x.interval_hours + " 小时"
                : "已暂停"}
              &emsp;{pretty(x.last_run)}
              {x.error && " · " + x.error}
            </small>
          </div>
          <div>
            <button
              className="text-button"
              disabled={!!busy}
              onClick={() =>
                mutate("toggle", {
                  topic: x.topic,
                  enabled: !x.enabled,
                  interval_hours: x.interval_hours,
                })
              }
            >
              {x.enabled ? <Pause size={14} /> : <Play size={14} />}
              {x.enabled ? "暂停" : "继续"}
            </button>
            <button
              className="icon-btn"
              disabled={!!busy}
              aria-label={"删除订阅 " + x.topic}
              title="删除此追踪"
              onClick={() => {
                if (
                  window.confirm("移除主题及其追踪记录？已下载的论文仍会保留。")
                )
                  mutate("remove", { topic: x.topic });
              }}
            >
              <Trash2 size={15} />
            </button>
          </div>
        </div>
      ))}
    </div>
  );
}

function ReferenceHunt({
  doc,
  setDoc,
  ready,
  search,
  read,
  notify,
  download,
  review,
  restore,
}) {
  const [report, setReport] = useState(null),
    [problem, error] = useState(""),
    [bucket, sort] = useState(restore.bucket || "core"),
    [busy, start] = useState(false),
    [selection, select] = useState([]),
    [batch, setBatch] = useState([]),
    [term, match] = useState(restore.term || "");
  const stop = useRef(false);
  useEffect(() => {
    if (!doc) return;
    let live = true;
    stop.current = false;
    setReport(null);
    select([]);
    setBatch([]);
    error("");
    api("/discover/references/" + doc)
      .then((r) => {
        if (live) {
          setReport(r);
          if (!r.core) sort("all");
        }
      })
      .catch((e) => live && error(e.message));
    return () => {
      live = false;
      stop.current = true;
    };
  }, [doc]);
  const refs = report?.items || [];
  const visible = refs.filter(
    (r) =>
      (bucket === "all" || bucket === r.bucket) &&
      ("[" + r.label + "] " + r.text)
        .toLowerCase()
        .includes(term.trim().toLowerCase()),
  );
  const context = (r) =>
    read(
      { doc_id: doc, page: r.page, id: r.chunk_id || r.id },
      { bucket, term },
    );
  const add = (id) => {
    select((ids) =>
      ids.includes(id) ? ids.filter((k) => k !== id) : [...ids, id],
    );
    setBatch([]);
  };
  async function resolve() {
    if (busy) return;
    start(true);
    setBatch([]);
    stop.current = false;
    for (const r of refs.filter((r) => selection.includes(r.id))) {
      if (stop.current) break;
      try {
        const result = await post("/discover", {
          q: r.query,
          mode: r.by_id ? "topic" : "title",
        });
        const hit = result.results[0];
        const exact = hit && (r.by_id || hit.title_similarity >= 0.94);
        setBatch((old) => [
          ...old,
          {
            label: r.label,
            q: r.query,
            hit: exact ? hit : null,
            reason: exact ? "" : hit ? "标题未达到匹配阈值" : "未查询到匹配项",
          },
        ]);
      } catch (e) {
        setBatch((old) => [
          ...old,
          { label: r.label, q: r.query, reason: e.message },
        ]);
      }
    }
    start(false);
  }
  async function importChosen() {
    const verified = batch.filter((b) => b.hit && !b.hit.local_id && !b.done);
    if (!verified.length || busy) return;
    if (
      !window.confirm(
        "将从 arXiv 下载已核对的 " +
          verified.length +
          " 份公开 PDF 并入库，确认继续？",
      )
    )
      return;
    start(true);
    stop.current = false;
    for (const row of verified) {
      if (stop.current) break;
      const ok = await download(row.hit, true);
      setBatch((old) =>
        old.map((b) =>
          b.label === row.label
            ? { ...b, done: ok, reason: ok ? "" : "导入失败，请稍后重试" }
            : b,
        ),
      );
    }
    start(false);
  }
  return (
    <div className="ref-hunt">
      <div className="ref-picker">
        <span>来源论文</span>
        <PaperPicker
          docs={ready}
          value={doc}
          disabled={busy}
          onChange={(id) => {
            setDoc(id);
            match("");
            sort("core");
          }}
        />
      </div>
      {problem ? (
        <div className="soft-warn" role="alert">
          {problem}
        </div>
      ) : !doc ? (
        <div className="discovery-empty">请先选择已解析的论文。</div>
      ) : !report ? (
        <div className="work-busy">
          <Loader2 size={16} className="spin" />
          回查正文出现位置
        </div>
      ) : (
        <>
          <p className="ref-explain">{report.method}</p>
          <div className="hunt-grid">
            <section>
              <div className="discovery-filter">
                {[
                  ["core", "重点", report.core],
                  [
                    "context",
                    "背景",
                    refs.length - report.core - report.unmatched,
                  ],
                  ["unknown", "待核", report.unmatched],
                  ["all", "全部", refs.length],
                ].map(([k, t, n]) => (
                  <button
                    key={k}
                    aria-pressed={bucket === k}
                    onClick={() => {
                      sort(k);
                      match("");
                    }}
                  >
                    {t} {n}
                  </button>
                ))}
              </div>
              <label className="hunt-filter">
                <Search size={15} />
                <input
                  value={term}
                  aria-label="筛选参考文献"
                  onChange={(e) => match(e.target.value)}
                  placeholder="输入 [11]、作者或论文标题"
                />
              </label>
              <div className="hunt-refs">
                {visible.map((r) => (
                  <article key={r.id}>
                    <div className="hunt-paper">
                      <input
                        type="checkbox"
                        aria-label={"查找书目 " + r.label}
                        disabled={
                          busy ||
                          !r.query ||
                          !!r.target_doc_id ||
                          (!selection.includes(r.id) && selection.length >= 5)
                        }
                        checked={selection.includes(r.id)}
                        onChange={() => add(r.id)}
                      />
                      <div>
                        <button
                          className="ref-raw"
                          onClick={() => context(r)}
                          title="在原页查看书目"
                        >
                          {!r.text.startsWith("[") && "条目 " + r.label + " · "}
                          {r.text}
                        </button>
                        <div className="ref-signals">
                          {r.reasons.map((s) => (
                            <span key={s}>{s}</span>
                          ))}
                        </div>
                        {!!r.contexts.length && (
                          <details>
                            <summary>查看引用语境</summary>
                            {r.contexts.map((h, i) => (
                              <button
                                className="cite-context"
                                key={i}
                                onClick={() => read(h, { bucket, term })}
                              >
                                <b>
                                  第 {h.page} 页 · {h.marker}{" "}
                                  <ArrowUpRight size={12} />
                                </b>
                                {h.quote}
                              </button>
                            ))}
                          </details>
                        )}
                        <div className="ref-actions">
                          <button
                            className="text-button"
                            onClick={() => context(r)}
                          >
                            书目第 {r.page} 页 <ArrowUpRight size={13} />
                          </button>
                          {r.target_doc_id ? (
                            <button
                              className="text-button"
                              onClick={() =>
                                read(
                                  { doc_id: r.target_doc_id, page: 1 },
                                  { bucket, term },
                                )
                              }
                            >
                              已入库 · 阅读
                            </button>
                          ) : (
                            <button
                              className="text-button"
                              disabled={busy}
                              onClick={() =>
                                search(
                                  r.query || brief(r.text, 180),
                                  r.by_id ? "topic" : "title",
                                  !!r.query,
                                )
                              }
                            >
                              <Search size={14} />
                              {r.by_id
                                ? "按编号查找"
                                : r.query
                                  ? "按题名查找"
                                  : "编辑检索词"}
                            </button>
                          )}
                        </div>
                      </div>
                    </div>
                  </article>
                ))}
                {!visible.length && (
                  <div className="discovery-empty">当前没有匹配的书目。</div>
                )}
              </div>
            </section>
            <aside className="hunt-batch">
              <div className="paper-data">
                <b>下钻检索</b>
                <span>已选 {selection.length} / 5</span>
              </div>
              <p>
                仅将勾选的编号或题名发至
                arXiv。按编号精确匹配，按标题检索时只接受字符相似度达到 94%
                的首条结果。
              </p>
              <button
                className="text-button"
                disabled={busy}
                onClick={() => {
                  const next = visible
                    .filter((r) => r.query && !r.target_doc_id)
                    .slice(0, 5);
                  select(next.map((r) => r.id));
                  setBatch([]);
                  if (!next.length) notify("当前没有可查找的新书目");
                }}
              >
                选择当前前五条可查书目
              </button>
              {refs
                .filter((r) => selection.includes(r.id))
                .map((r) => (
                  <div className="hunt-selected" key={r.id}>
                    <small>
                      [{r.label}]&emsp;{brief(r.query, 95)}
                    </small>
                  </div>
                ))}
              <div className="ref-actions">
                <button
                  className="button primary small"
                  disabled={busy || !selection.length}
                  onClick={resolve}
                >
                  {busy ? (
                    <Loader2 size={15} className="spin" />
                  ) : (
                    <Search size={15} />
                  )}
                  批量查找
                </button>
                {busy ? (
                  <button
                    className="text-button"
                    onClick={() => {
                      stop.current = true;
                      notify("当前条目处理后停止");
                    }}
                  >
                    停止后续
                  </button>
                ) : (
                  <button
                    className="text-button"
                    onClick={() => {
                      select([]);
                      setBatch([]);
                    }}
                  >
                    清空
                  </button>
                )}
              </div>
              {batch.map((r) => (
                <div className="hunt-match" key={r.label}>
                  <b>
                    [{r.label}]&emsp;
                    {r.hit ? (
                      <a href={r.hit.url} {...linkProps}>
                        {r.hit.title} <ExternalLink size={12} />
                      </a>
                    ) : (
                      brief(r.q, 60)
                    )}
                  </b>
                  <small>
                    {r.done
                      ? "已导入"
                      : r.reason || (r.hit?.local_id ? "已在库中" : r.hit?.id)}
                  </small>
                </div>
              ))}
              {!review &&
                batch.some((b) => b.hit && !b.hit.local_id && !b.done) && (
                  <button
                    className="button secondary small"
                    disabled={busy}
                    onClick={importChosen}
                  >
                    <Download size={15} />
                    导入匹配的论文
                  </button>
                )}
            </aside>
          </div>
        </>
      )}
    </div>
  );
}

export function Discover({
  ready,
  active: current,
  discoverDoc,
  discoverQuery,
  backState,
  stats,
  openSource,
  notify,
  refresh,
  autoPair,
}) {
  const resume = useRef(backState.current.discover || {}).current;
  const [view, tab] = useState(
      resume.view || (discoverDoc ? "refs" : "catalog"),
    ),
    [mode, switchMode] = useState(
      resume.mode || (discoverQuery ? "latest" : "topic"),
    ),
    [q, change] = useState(resume.q || discoverQuery || ""),
    [active, setActive] = useState(resume.active || ""),
    [data, display] = useState(resume.data || null),
    [filter, setFilter] = useState(resume.filter || "all"),
    [error, fail] = useState(""),
    [doc, setDoc] = useState(
      resume.doc ||
        discoverDoc ||
        ready.find((x) => x.id === current)?.id ||
        ready[0]?.id ||
        "",
    ),
    [busy, start] = useState(""),
    [tracking, feed] = useState({ topics: [], results: [] }),
    [topic, setTopic] = useState("");
  const last = useRef(resume.last || { q: "", mode: "samples" }),
    rev = useRef(0);
  const review = stats?.review;
  function read(s, extra = {}) {
    backState.current.discover = {
      view,
      q,
      mode,
      active,
      doc,
      data,
      filter,
      last: last.current,
      ...extra,
    };
    openSource(s);
  }
  async function subscriptions() {
    const result = await api("/tracking");
    feed(result);
  }
  async function lookup(
    terms = q,
    type = mode,
    refresh = false,
    retain = false,
  ) {
    const n = ++rev.current;
    start("search");
    fail("");
    try {
      const record = await post("/discover", {
        q: terms.trim(),
        mode: type,
        refresh,
      });
      if (n !== rev.current) return;
      last.current = { q: terms, mode: type };
      display(record);
      if (!retain) {
        setActive("");
        setFilter("all");
      }
    } catch (e) {
      if (n === rev.current) {
        fail(e.message);
        display(null);
      }
    } finally {
      if (n === rev.current) start("");
    }
  }
  useEffect(() => {
    if (!resume.data && view === "catalog" && !discoverQuery)
      lookup("", "samples");
    subscriptions().catch((e) => fail(e.message));
    return () => {
      rev.current++;
    };
  }, []);
  useEffect(() => {
    if (view !== "tracks") return;
    const timer = setInterval(() => {
      if (!document.hidden) subscriptions().catch(() => {});
    }, 30000);
    return () => clearInterval(timer);
  }, [view]);
  function switchTab(name) {
    tab(name);
    fail("");
    setFilter("all");
    setActive("");
    if (name === "catalog" && !data && !q) lookup("", "samples");
  }
  async function refreshCurrent() {
    if (view === "tracks") await subscriptions();
    else await lookup(last.current.q, last.current.mode, false, true);
  }
  async function mutate(kind, body = {}) {
    if (busy) return;
    start("track");
    fail("");
    try {
      if (["add", "toggle", "remove"].includes(kind))
        await post("/tracking", body, kind === "remove" ? "DELETE" : "PUT");
      if (kind === "read") await post("/tracking/read");
      if (kind === "add" || kind === "refresh") {
        if (kind === "add") setTopic("");
        const report = await post("/tracking/refresh");
        notify(
          report.busy
            ? "已有追踪任务运行中"
            : report.topics +
                " 个主题完成刷新，新增 " +
                report.new +
                " 条" +
                (report.errors ? "，" + report.errors + " 个主题失败" : ""),
        );
      }
      await subscriptions();
    } catch (e) {
      fail(e.message);
    } finally {
      start("");
    }
  }
  async function inspect(p, index) {
    start("repo");
    try {
      const report = await post("/discover/code", {
        arxiv_id: p.id,
        index,
        refresh: !!p.checks[index],
      });
      notify(report.warning || "已核查仓库元数据与根目录");
      setActive(p.id);
      await refreshCurrent();
    } catch (e) {
      notify(e.message, true);
    } finally {
      start("");
    }
  }
  async function react(p, vote) {
    start("vote");
    try {
      const next = vote === p.feedback ? 0 : vote;
      await post("/discover/feedback", { arxiv_id: p.id, vote: next }, "PUT");
      setActive(p.id);
      await refreshCurrent();
      notify(next ? "已根据反馈更新当前空间的推荐" : "已撤销反馈");
    } catch (e) {
      notify(e.message, true);
    } finally {
      start("");
    }
  }
  async function download(p, batch = false) {
    start("import");
    try {
      const result = await post("/discover/import", { arxiv_id: p.id });
      if (!result.duplicate) autoPair.current.add(result.document.id);
      await refresh();
      if (!batch) {
        notify(
          result.duplicate
            ? "这份文件已在库中"
            : "下载完成，在文献库查看解析进度",
        );
        setActive(p.id);
      }
      return true;
    } catch (e) {
      notify(e.message, true);
      return false;
    } finally {
      start("");
    }
  }
  const search = (text, type, run = true) => {
    switchTab("catalog");
    change(text);
    switchMode(type);
    if (run) lookup(text, type);
    else display(null);
  };
  const results = view === "tracks" ? tracking.results : data?.results || [];
  return (
    <section className="discovery">
      <header className="study-heading">
        <div>
          <span className="eyebrow">PAPER DISCOVERY</span>
          <h1>发现论文</h1>
        </div>
        <div className="discovery-modes">
          {actions.map(([k, t, Icon]) => (
            <button
              aria-pressed={view === k}
              key={k}
              disabled={!!busy}
              onClick={() => switchTab(k)}
            >
              <Icon size={16} />
              {t}
              {k === "tracks" && tracking.results.some((x) => x.is_new) && (
                <em>{tracking.results.filter((x) => x.is_new).length}</em>
              )}
            </button>
          ))}
        </div>
      </header>
      {view === "refs" ? (
        <ReferenceHunt
          {...{
            doc,
            setDoc,
            ready,
            search,
            read,
            notify,
            download,
            review,
            restore: resume,
          }}
        />
      ) : (
        <>
          {view === "tracks" ? (
            <Subscriptions
              {...{ tracking, mutate, busy, topic, setTopic, review }}
            />
          ) : (
            <div className="discovery-entry">
              <form
                className="discovery-query"
                onSubmit={(e) => {
                  e.preventDefault();
                  lookup(q, mode, true);
                }}
              >
                <Search size={19} />
                <input
                  type="search"
                  aria-label="检索主题或论文"
                  placeholder="输入英文关键词、论文标题或 arXiv 编号"
                  maxLength={300}
                  value={q}
                  onChange={(e) => change(e.target.value)}
                />
                <select
                  aria-label="检索方式"
                  value={mode}
                  onChange={(e) => switchMode(e.target.value)}
                >
                  <option value="topic">按主题</option>
                  <option value="title">完整题名</option>
                  <option value="latest">最新发表</option>
                  <option value="samples">离线样本</option>
                </select>
                <button
                  className="button primary small"
                  type="submit"
                  disabled={!!busy || (!q.trim() && mode !== "samples")}
                >
                  {busy === "search" ? (
                    <Loader2 size={15} className="spin" />
                  ) : null}
                  {mode === "samples" ? "查样本" : "检索 arXiv"}
                </button>
              </form>
              <div className="quick-topics">
                <span>填入示例</span>
                {[
                  ["Sparse Attention", "sparse attention", "latest"],
                  ["Transformer 原论文", "Attention Is All You Need", "title"],
                  ["LoRA", "2106.09685", "topic"],
                ].map(([name, t, k]) => (
                  <button
                    key={k}
                    disabled={!!busy}
                    onClick={() => {
                      change(t);
                      switchMode(k);
                    }}
                  >
                    {name}
                  </button>
                ))}
                <button
                  disabled={!!busy}
                  onClick={() => {
                    change("");
                    switchMode("samples");
                    lookup("", "samples");
                  }}
                >
                  公开样本
                </button>
                {q.trim().length > 1 && q.trim().length <= 150 && (
                  <button
                    className="track-it"
                    onClick={() => {
                      setTopic(q.trim());
                      switchTab("tracks");
                    }}
                  >
                    <BellPlus size={14} />
                    追踪此主题
                  </button>
                )}
              </div>
            </div>
          )}
          {error && (
            <div className="soft-warn" role="alert">
              <CircleAlert size={15} /> {error}
            </div>
          )}
          {busy === "search" && !data ? (
            <div className="work-busy">
              <Loader2 className="spin" size={16} />
              正在读取论文目录
            </div>
          ) : view === "catalog" && !data ? (
            <div className="discovery-empty">
              <Search size={28} />
              <b>确认检索词后再联网</b>
              <p>只会向 arXiv 提交检索词。离线样本无需网络。</p>
            </div>
          ) : (
            <>
              {view === "catalog" && (
                <div className="discovery-provenance">
                  <span>
                    <History size={14} />
                    {data.source}{" "}
                    {last.current.q && "· " + brief(last.current.q, 45)}&emsp;
                    {pretty(data.retrieved_at)}
                  </span>
                  <small>
                    {data.warning ||
                      (last.current.mode === "latest"
                        ? "按首次发表日期排序"
                        : "按本地主题、代码线索与反馈排序")}
                  </small>
                </div>
              )}
              <ResultList
                items={results}
                tracked={view === "tracks"}
                {...{
                  inspect,
                  react,
                  read,
                  download,
                  busy,
                  review,
                  active,
                  setActive,
                  filter,
                  setFilter,
                }}
              />
            </>
          )}
          <details className="graph-details">
            <summary>推荐算法、数据范围和外部访问</summary>
            <p>
              本地文献的题名、摘要与候选条目使用同一套 TF-IDF
              词项权重。相似度取最接近的三篇不同来源，依次加权
              70%、20%、10%，收藏文献提高权重。点击感兴趣或减少推荐会影响该文和相似论文。偏好由浏览器研究空间区分，未登录到个人账户。
            </p>
            <p>
              默认综合分由 0.76
              倍主题相似度、代码加分、相邻偏好及直接反馈组成。按题名检索时优先题名相似度，最新模式优先日期。联网检索向
              arXiv 提交检索词，核查仓库仅向 GitHub
              请求公开信息。归档或缺失许可的仓库需另行核实。
            </p>
          </details>
        </>
      )}
    </section>
  );
}
