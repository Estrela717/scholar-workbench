import React, { useEffect, useState, useRef } from "react";
import {
  ArrowRight,
  ChevronLeft,
  ChevronRight,
  CopyCheck,
  Files,
  GitCompareArrows,
  Loader2,
  X,
} from "lucide-react";
import { api, post } from "./client";

function Passage({ entry, openSource }) {
  if (!entry) return <div className="version-empty">这一侧没有对应段落</div>;
  return (
    <article className="version-excerpt">
      <button onClick={() => openSource(entry)}>
        第 {entry.page} 页 · {entry.heading || "正文"} <ArrowRight size={14} />
      </button>
      <p>
        {entry.text
          .split(/\s+/)
          .map((word, i) =>
            entry.mark?.some(([a, b]) => a <= i && i < b) ? (
              <mark key={i}>{word} </mark>
            ) : (
              <React.Fragment key={i}>{word} </React.Fragment>
            ),
          )}
      </p>
    </article>
  );
}

const changeLabels = {
  add: "新增段落",
  remove: "移出段落",
  edit: "文字修订",
  reflow: "排版或大幅改写",
};
export function VersionReview({
  pair,
  onClose,
  onResolved,
  notify,
  openSource,
  review,
}) {
  const dialog = useRef(null),
    [report, setReport] = useState(null),
    [position, move] = useState(0),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const { current, other } = pair;
  useEffect(() => {
    const el = dialog.current;
    if (el && !el.open) el.showModal();
    return () => {
      if (el?.open) el.close();
    };
  }, []);
  useEffect(() => {
    let live = true;
    setReport(null);
    move(0);
    setError("");
    api("/documents/" + current.id + "/compare/" + other.id)
      .then((data) => live && setReport(data))
      .catch((e) => live && setError(e.message));
    return () => {
      live = false;
    };
  }, [current.id, other.id]);
  async function resolve(action) {
    if (action !== "keep") {
      const removed = action === "replace" ? other : current;
      if (
        !window.confirm(
          "将移除 " +
            removed.filename +
            " 及其索引、译文和证据夹批注。草稿和问答中仍保留历史摘录。确认移除？",
        )
      )
        return;
    }
    setBusy(true);
    try {
      const res = await post(
        "/documents/" + current.id + "/resolve-duplicate",
        { other_id: other.id, action },
      );
      notify(action === "keep" ? "已记录保留两个版本" : "已保留所选版本");
      onResolved(res.kept_id);
      onClose();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  const c = report?.changes[position];
  const pending = [current, other].some((x) => x.status !== "ready");
  return (
    <dialog
      className="national-dialog version-review"
      ref={dialog}
      onCancel={(e) => {
        e.preventDefault();
        if (!busy) onClose();
      }}
      aria-labelledby="versions-title"
    >
      <header>
        <div>
          <span className="eyebrow">REVISION HISTORY</span>
          <h2 id="versions-title">版本对照</h2>
        </div>
        <button
          className="icon-btn"
          aria-label="关闭版本对照"
          disabled={busy}
          onClick={onClose}
        >
          <X size={19} />
        </button>
      </header>
      <section className="version-body">
        <div className="match-note">
          <CopyCheck size={20} />
          <div>
            <b>
              {other.reason} · {other.recommendation}
            </b>
            <p>
              正文词项重合 {(other.score * 100).toFixed(1)}%&emsp;
              {other.semantic_score != null
                ? "语义余弦相似度 " + other.semantic_score.toFixed(3)
                : "尚无双侧语义向量"}
            </p>
            <small>
              词项比较取前 100 个内容块，语义比较取前 80
              块的已有向量均值。两项都可辅助判断。
            </small>
          </div>
        </div>
        {error && (
          <p role="alert" className="soft-warn">
            {error}
          </p>
        )}
        {!report && !error && <Loader2 className="spin" />}
        {report && (
          <>
            <div className="compare-files">
              {[report.before, report.after].map((p) => (
                <article key={p.id}>
                  <span>
                    {p.id === current.id ? "本次导入" : "库中已有"}{" "}
                    {p.id === report.newer_id && " · 较新版本"}
                  </span>
                  <b title={p.title}>{p.filename}</b>
                  <small>
                    {p.arxiv_id || "未标明版本"} · {p.page_count} 页 ·{" "}
                    {p.references} 条书目
                  </small>
                </article>
              ))}
            </div>
            <div className="version-summary">
              <b>{report.summary}</b>
              <p>
                相同 {report.counts.equal} 段&emsp;移出 {report.counts.removed}{" "}
                段&emsp;加入 {report.counts.added} 段
              </p>
              <small>
                {report.description}
                {report.limited ? "超长文档仅取前 4,000 段。" : ""}
              </small>
            </div>
            {c ? (
              <>
                <div className="change-picker">
                  <b>
                    <GitCompareArrows size={17} />
                    {changeLabels[c.type]}
                  </b>
                  <button
                    className="icon-btn"
                    aria-label="上一处差异"
                    disabled={!position}
                    onClick={() => move(position - 1)}
                  >
                    <ChevronLeft size={16} />
                  </button>
                  <span>
                    {position + 1} / {report.changes.length} 处节选
                  </span>
                  <button
                    className="icon-btn"
                    aria-label="下一处差异"
                    disabled={position + 1 === report.changes.length}
                    onClick={() => move(position + 1)}
                  >
                    <ChevronRight size={16} />
                  </button>
                </div>
                <div className="compare-files">
                  {[c.before, c.after].map((p, i) => (
                    <Passage
                      key={position + "-" + i}
                      entry={p}
                      openSource={(s) => {
                        onClose();
                        openSource(s);
                      }}
                    />
                  ))}
                </div>
              </>
            ) : (
              <p>没有检测到可展示的正文变动。</p>
            )}
          </>
        )}
      </section>
      <footer>
        {review || pending ? (
          <span>
            {review
              ? "评审示例库已保护，可在本机版管理版本。"
              : "请等待索引完成后再处理版本。"}
          </span>
        ) : (
          <>
            <button
              className="button secondary small"
              disabled={busy}
              onClick={() => resolve("keep")}
            >
              <Files size={15} />
              两版都保留
            </button>
            <button
              className="button secondary small"
              disabled={busy}
              onClick={() => resolve("replace")}
            >
              用本次文件覆盖旧文件
            </button>
            <button
              className="button primary small"
              disabled={busy}
              onClick={() => resolve("discard_upload")}
            >
              只保留库中已有文件
            </button>
          </>
        )}
      </footer>
    </dialog>
  );
}

export function VersionInbox({
  docs,
  pairs,
  setPairs,
  openSource,
  notify,
  refresh,
  review,
  setActive,
  increment,
  autoPair,
}) {
  const [expanded, expand] = useState(false),
    [selected, show] = useState(null);
  const lastSeen = useRef("");
  const signature = docs.map((d) => d.id + "-" + d.status).join();
  useEffect(() => {
    let live = true;
    if (!docs.length) {
      setPairs([]);
      return;
    }
    api("/versions")
      .then((data) => {
        if (!live) return;
        setPairs(data);
        const next = data.find(
          (t) => autoPair.current.has(t.current.id) && !t.acknowledged,
        );
        if (next && lastSeen.current !== next.current.id) {
          show(next);
          lastSeen.current = next.current.id;
          autoPair.current.delete(next.current.id);
        }
      })
      .catch((e) => live && notify(e.message, true));
    return () => {
      live = false;
    };
  }, [signature, increment]);
  if (!pairs.length) return null;
  const pending = pairs.filter((p) => !p.acknowledged);
  const livePair =
    selected &&
    pairs.find(
      (t) =>
        t.current.id === selected.current.id &&
        t.other.id === selected.other.id,
    );
  return (
    <section className={"inbox" + (pending.length ? " unresolved" : "")}>
      <div>
        <GitCompareArrows size={18} />
        <b>
          {pending.length
            ? pending.length + " 组版本待核对"
            : "已保留 " + pairs.length + " 组相关版本"}
        </b>
        <span>
          {pending[0]?.other.recommendation || "可随时查看修订记录。"}
        </span>
        <button className="text-button" onClick={() => expand(!expanded)}>
          {expanded ? "收起" : "查看全部"}
        </button>
        <button
          className="button secondary small"
          onClick={() => show(pending[0] || pairs[0])}
        >
          对照版本 <ArrowRight size={14} />
        </button>
      </div>
      {expanded &&
        pairs.map((t) => (
          <button
            className="version-option"
            key={t.current.id + t.other.id}
            onClick={() => show(t)}
          >
            <span>
              {t.current.filename}&emsp;/&emsp;{t.other.filename}
            </span>
            <b>{t.acknowledged ? "已保留" : t.other.reason}</b>
            <ChevronRight size={15} />
          </button>
        ))}
      {livePair && (
        <VersionReview
          pair={livePair}
          onClose={() => show(null)}
          notify={notify}
          review={review}
          openSource={openSource}
          onResolved={(id) => {
            if (id) setActive(id);
            refresh();
          }}
        />
      )}
    </section>
  );
}
