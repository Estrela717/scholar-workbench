import { createPortal } from "react-dom";
import { useEffect, useRef, useState } from "react";
import {
  Bookmark,
  BookmarkCheck,
  Check,
  Download,
  LibraryBig,
  Search,
  Trash2,
  X,
} from "lucide-react";
import { api, brief, label, post, saveFile } from "./client";
import "./clips.css";

const names = { pending: "待核对", include: "可引用", exclude: "暂不采用" };

export function SavePassage({ source, notify, compact = false }) {
  const [saved, mark] = useState(null),
    [busy, wait] = useState(false);
  const done = saved === source.id;
  const Icon = done ? BookmarkCheck : Bookmark;
  return (
    <button
      type="button"
      className={compact ? "clip-action" : "text-button clip-action"}
      title="保存原文段落到证据夹"
      aria-label={done ? "原文已加入证据夹" : "加入证据夹"}
      disabled={busy}
      onClick={async (event) => {
        event.stopPropagation();
        wait(true);
        try {
          const item = await post("/clips", {
            doc_id: source.doc_id,
            chunk_id: source.id,
            page: source.page,
            text: source.text,
          });
          mark(source.id);
          notify(
            "原文已存入证据夹 · " +
              names[item.status] +
              "，可在文献问答或写作工坊查看。",
          );
        } catch (error) {
          notify(error.message, true);
        } finally {
          wait(false);
        }
      }}
    >
      <Icon size={compact ? 14 : 15} />
      {compact ? null : done ? "已存入证据夹" : "加入证据夹"}
    </button>
  );
}

function md(s) {
  return String(s)
    .replace(/[<>&]/g, (c) => ({ "<": "&lt;", ">": "&gt;", "&": "&amp;" })[c])
    .replace(/([\\*_[\]\x60#!|~])/g, "\\$1")
    .replace(/[\r\n]+/g, " ");
}

function exportClips(rows) {
  const lines = [
    "# 知研 · 证据夹",
    "",
    "引文来自 PDF 的文字层或 OCR 识别结果，请以原件为准。核对状态与批注由读者填写。",
  ];
  for (const [i, r] of rows.entries()) {
    const s = r.source;
    lines.push(
      "",
      "## " + (i + 1) + ". " + md(label(s)),
      "",
      md(r.reference.text),
      "",
      "PDF 第 " +
        s.page +
        " 页，段落 " +
        (s.ordinal + 1) +
        " · " +
        names[r.status] +
        (r.archived ? " · 当前原文已变化" : ""),
      "",
      "> " + md(s.text),
      "",
      "读者批注　" + md(r.note || "无"),
      "",
      "文件 SHA-256　" + s.sha256,
      "",
      "段落 SHA-256　" + r.text_sha256,
      "",
      "页内坐标　" + JSON.stringify(s.bbox),
    );
  }
  saveFile("知研-证据夹.md", lines.join("\n"), "text/markdown;charset=utf-8");
}

function ClipDialog({ close, openSource, choose, initial, actionLabel }) {
  const modal = useRef(null);
  const [items, list] = useState(null),
    [focused, focus] = useState(null),
    [picked, pick] = useState(initial);
  const [filter, change] = useState("all"),
    [query, search] = useState(""),
    [busy, wait] = useState(false);
  const [failure, fail] = useState(""),
    [note, write] = useState(""),
    [flag, setFlag] = useState("pending");
  const [feedback, say] = useState("");
  const current = items?.find((r) => r.id === focused);
  const dirty = !!current && (current.note !== note || current.status !== flag);
  function canLeave() {
    return (
      !busy && (!dirty || window.confirm("放弃尚未保存的核对状态和批注？"))
    );
  }
  function edit(r) {
    focus(r?.id || null);
    write(r?.note || "");
    setFlag(r?.status || "pending");
    fail("");
    say("");
  }
  useEffect(() => {
    const dialog = modal.current;
    dialog.showModal();
    let alive = true;
    api("/clips")
      .then((rows) => {
        if (!alive) return;
        list(rows);
        pick((old) =>
          old.filter((id) =>
            rows.some(
              (r) => r.id === id && r.status === "include" && !r.archived,
            ),
          ),
        );
        edit(rows.find((r) => initial.includes(r.id)) || rows[0]);
      })
      .catch((e) => {
        if (alive) fail(e.message);
      });
    return () => {
      alive = false;
      dialog.close();
    };
  }, []);
  useEffect(() => {
    if (!dirty) return;
    const warn = (e) => {
      e.preventDefault();
      e.returnValue = "";
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const visible = (items || []).filter(
    (r) =>
      (filter === "all" || r.status === filter) &&
      (
        r.source.title +
        " " +
        r.source.filename +
        " " +
        r.source.text +
        " " +
        r.note
      )
        .toLocaleLowerCase()
        .includes(query.trim().toLocaleLowerCase()),
  );
  const selected = picked
    .map((k) => items?.find((r) => r.id === k))
    .filter(Boolean);
  const currentSource = current?.source;
  const chosen = picked.includes(focused);
  const samePaper = selected.some(
    (r) => r.source.doc_id === currentSource?.doc_id,
  );
  const limit = selected.length >= 6;
  const problem = current?.archived
    ? "原文变化后请重新摘录"
    : dirty
      ? "请先保存更改"
      : current?.status !== "include"
        ? "核对并保存为“可引用”后才能选用"
        : chosen
          ? ""
          : samePaper
            ? "每篇文献本次限选一段"
            : limit
              ? "每次最多选 6 篇"
              : "";
  async function update(remove = false) {
    if (!current || busy) return;
    if (remove && !window.confirm("移除此段及个人批注？原论文会保留。")) return;
    wait(true);
    fail("");
    say("");
    const path = "/clips/" + current.id;
    try {
      if (remove) {
        await api(path + "?revision=" + current.revision, { method: "DELETE" });
        const next = items.filter((r) => r.id !== current.id);
        list(next);
        edit(next[0]);
        pick(picked.filter((k) => k !== current.id));
        say("已移除摘录");
      } else {
        const next = await post(
          path,
          { revision: current.revision, status: flag, note },
          "PUT",
        );
        list(items.map((r) => (r.id === next.id ? next : r)));
        if (next.status !== "include" || next.archived)
          pick(picked.filter((k) => k !== current.id));
        edit(next);
        say("已保存 · " + names[next.status]);
      }
    } catch (e) {
      fail(e.message);
    } finally {
      wait(false);
    }
  }
  return (
    <dialog
      ref={modal}
      className="clip-shelf"
      aria-labelledby="clip-title"
      onCancel={(e) => {
        e.preventDefault();
        if (canLeave()) close();
      }}
    >
      <header>
        <div>
          <span className="eyebrow">SOURCE NOTES</span>
          <h2 id="clip-title">证据夹</h2>
        </div>
        <button
          className="icon-btn"
          aria-label="关闭证据夹"
          onClick={() => {
            if (canLeave()) close();
          }}
        >
          <X size={18} />
        </button>
      </header>
      {failure && (
        <div role="alert" className="clip-error">
          {failure}
        </div>
      )}
      {!items?.length ? (
        <div className="clip-blank">
          <LibraryBig size={28} />
          <h3>
            {!items ? (failure ? "读取失败" : "正在读取…") : "从原文开始"}
          </h3>
          {items && (
            <p>
              在问答右侧或双语阅读的段落旁点书签，保存原文。核对后选取最多 6
              篇不同文献的段落写入综述或大纲。
            </p>
          )}
        </div>
      ) : (
        <div className="clip-body">
          <div className="clip-list">
            <label>
              <Search size={16} />
              <input
                type="search"
                placeholder="检索标题、原文或批注"
                aria-label="检索摘录"
                value={query}
                onChange={(e) => search(e.target.value)}
              />
            </label>
            <div className="clip-filters">
              {Object.entries({ all: "全部", ...names }).map(([k, v]) => (
                <button
                  key={k}
                  aria-pressed={filter === k}
                  onClick={() => change(k)}
                >
                  {v}{" "}
                  {items.filter((r) => k === "all" || r.status === k).length}
                </button>
              ))}
            </div>
            <div className="clip-rows">
              {visible.map((r) => (
                <button
                  key={r.id}
                  className="clip-row"
                  aria-pressed={focused === r.id}
                  onClick={() => {
                    if (canLeave()) edit(r);
                  }}
                >
                  <span>
                    {picked.includes(r.id) && <Check size={14} />} 第{" "}
                    {r.source.page} 页 ·{" "}
                    {r.archived ? "原文变化" : names[r.status]}
                  </span>
                  <b>{brief(label(r.source), 65)}</b>
                  <small>{brief(r.note || r.source.text, 95)}</small>
                </button>
              ))}
              {!visible.length && <p>当前筛选没有匹配的摘录。</p>}
            </div>
          </div>
          {current && (
            <section className="clip-detail" key={current.id}>
              <div className="clip-kicker">
                PDF 第 {currentSource.page} 页 · 段落{" "}
                {currentSource.ordinal + 1} ·{" "}
                {currentSource.kind === "ocr" ? "OCR 识别" : "原文摘录"}
              </div>
              <h3>{label(currentSource)}</h3>
              {!current.archived ? (
                <button
                  className="clip-image"
                  onClick={() => {
                    if (canLeave()) {
                      close();
                      openSource(currentSource);
                    }
                  }}
                >
                  <img
                    key={currentSource.id}
                    src={"/api/passages/" + currentSource.id + "/crop"}
                    alt="论文原页选区"
                    onError={(e) => {
                      e.currentTarget.hidden = true;
                    }}
                  />
                  <span>打开原页核对</span>
                </button>
              ) : (
                <p>当前索引已变化。仅保留旧摘录，无法用于生成。</p>
              )}
              <blockquote>{currentSource.text}</blockquote>
              <div className="clip-judgement" aria-label="核对状态">
                {Object.entries(names).map(([key, value]) => (
                  <button
                    key={key}
                    aria-pressed={flag === key}
                    onClick={() => {
                      setFlag(key);
                      say("");
                    }}
                    disabled={busy}
                  >
                    {value}
                  </button>
                ))}
              </div>
              <label>
                个人批注 <small>只供阅读和导出，不会发给生成模型</small>
                <textarea
                  value={note}
                  placeholder="记下实验条件、局限或需要追查的问题"
                  onChange={(e) => {
                    write(e.target.value);
                    say("");
                  }}
                  maxLength={1200}
                  rows={3}
                  disabled={busy}
                />
              </label>
              <div className="clip-save">
                <button
                  className="button secondary small"
                  disabled={busy || !dirty}
                  onClick={() => update()}
                >
                  保存核对
                </button>
                <small role="status">{dirty ? "未保存" : feedback}</small>
                <button
                  className="icon-btn"
                  aria-label="移除摘录"
                  title="移除摘录"
                  onClick={() => update(true)}
                  disabled={busy}
                >
                  <Trash2 size={16} />
                </button>
              </div>
              <div className="clip-select">
                <button
                  className="button secondary small"
                  aria-pressed={chosen}
                  disabled={!!problem || busy}
                  onClick={() =>
                    pick(
                      chosen
                        ? picked.filter((k) => k !== focused)
                        : [...picked, focused],
                    )
                  }
                >
                  {chosen ? "取消选用" : "选作写作依据"}
                </button>
                <small>
                  {problem || "每篇限选一段，选中后可继续核对下一篇"}
                </small>
              </div>
            </section>
          )}
        </div>
      )}
      {!!items?.length && (
        <footer>
          <button
            className="text-button"
            disabled={!visible.length || dirty || busy}
            onClick={() => exportClips(visible)}
          >
            <Download size={15} />
            导出所见 {visible.length} 段
          </button>
          <button
            className="button primary small"
            disabled={dirty || busy || !selected.length}
            onClick={() => {
              close();
              choose(selected.map((r) => r.id));
            }}
          >
            {actionLabel} · {selected.length}/6
          </button>
        </footer>
      )}
    </dialog>
  );
}

export function ClipShelf({
  initial = [],
  choose,
  openSource,
  disabled = false,
  actionLabel = "用于综述",
  compact = false,
}) {
  const [show, toggle] = useState(false);
  return (
    <>
      <button
        type="button"
        className={compact ? "text-button" : "button secondary small"}
        disabled={disabled}
        onClick={() => toggle(true)}
      >
        <LibraryBig size={15} />
        证据夹
      </button>
      {show &&
        createPortal(
          <ClipDialog
            {...{ initial, choose, openSource, actionLabel }}
            close={() => toggle(false)}
          />,
          document.body,
        )}
    </>
  );
}
