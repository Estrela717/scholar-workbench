import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { ChevronRight, ClipboardCheck, SquarePen, X } from "lucide-react";
import { api, post } from "./client";
import "./translation-check.css";

const groups = [
  ["generated", "机器译文"],
  ["verbatim", "保留原文"],
  ["review", "需要复核"],
  ["manual", "读者校订"],
  ["pending", "尚未处理"],
];

function Surface({ title, children, close, dirty = false, busy = false }) {
  const ref = useRef(null);
  function reject() {
    if (!busy && (!dirty || window.confirm("放弃未保存的校订内容？"))) close();
  }
  useEffect(() => {
    const el = ref.current;
    el.showModal();
    return () => el.close();
  }, []);
  useEffect(() => {
    if (!dirty) return;
    function warn(e) {
      e.preventDefault();
      e.returnValue = "";
    }
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);
  return createPortal(
    <dialog
      className="translation-check"
      aria-label={title}
      ref={ref}
      onClick={(e) => e.stopPropagation()}
      onKeyDown={(e) => e.stopPropagation()}
      onCancel={(e) => {
        e.preventDefault();
        reject();
      }}
    >
      <header>
        <h2>{title}</h2>
        <button
          className="icon-btn"
          disabled={busy}
          aria-label="关闭译文检查"
          onClick={reject}
        >
          <X size={17} />
        </button>
      </header>
      {children}
    </dialog>,
    document.body,
  );
}

export function TranslationAudit({ base, jump, review }) {
  const [data, load] = useState(null),
    [visible, show] = useState(false),
    [error, fail] = useState("");
  const [tab, choose] = useState("review"),
    [page, change] = useState(0);
  const take = 12;
  const rows = data?.issues.filter((r) => r.status === tab) || [];
  useEffect(() => {
    if (!visible) return;
    let active = true;
    api(base + "/translation/audit")
      .then((value) => {
        if (!active) return;
        load(value);
        choose(
          value.counts.review || !value.counts.manual ? "review" : "manual",
        );
      })
      .catch((e) => {
        if (active) fail(e.message);
      });
    return () => {
      active = false;
    };
  }, [visible, base]);
  return (
    <>
      <button
        className="reader-audit"
        onClick={() => {
          load(null);
          fail("");
          show(true);
          change(0);
        }}
        title="汇总各类内容并定位待复核段落"
      >
        <ClipboardCheck size={15} />
        译文检查
      </button>
      {visible && (
        <Surface title="译文检查" close={() => show(false)}>
          {!data ? (
            <p role="status">{error || "正在核对原文和已保存的译文…"}</p>
          ) : (
            <>
              <p>
                按原文内容块统计，共 {data.total}{" "}
                块。公式、参考书目和部分表格会保留原文。
                {review
                  ? "当前展示评审库已保存的状态，临时重译仅在当前页面预览。"
                  : "点击下方条目定位段落，核对后可用笔形按钮校订。"}
              </p>
              <dl>
                {groups.map(([id, name]) => (
                  <div key={id} className={id}>
                    <dt>{name}</dt>
                    <dd>{data.counts[id]}</dd>
                  </div>
                ))}
              </dl>
              <div className="translation-tabs">
                {["review", "manual"].map((id, i) => (
                  <button
                    key={id}
                    aria-pressed={tab === id}
                    onClick={() => {
                      choose(id);
                      change(0);
                    }}
                  >
                    {i ? "读者校订" : "需要复核"}
                  </button>
                ))}
              </div>
              {rows.length === 0 ? (
                <p>
                  {tab === "review"
                    ? "没有发现触发自动检查的片段。使用前仍需对照原文核实语义。"
                    : "当前文献尚无读者校订。"}
                </p>
              ) : (
                <div className="translation-jumps">
                  {rows.slice(page * take, (page + 1) * take).map((r) => (
                    <button
                      key={r.id}
                      onClick={() => {
                        show(false);
                        jump(r.page, r.id);
                      }}
                    >
                      <b>
                        第 {r.page} 页 · 段落 {r.ordinal + 1}
                      </b>
                      <span>{r.preview}</span>
                      <ChevronRight size={15} />
                    </button>
                  ))}
                </div>
              )}
              {rows.length > take && (
                <footer>
                  <button
                    className="text-button"
                    disabled={!page}
                    onClick={() => change(page - 1)}
                  >
                    上一页
                  </button>
                  <small>
                    {page + 1} / {Math.ceil(rows.length / take)}
                  </small>
                  <button
                    className="text-button"
                    disabled={(page + 1) * take >= rows.length}
                    onClick={() => change(page + 1)}
                  >
                    下一页
                  </button>
                </footer>
              )}
            </>
          )}
        </Surface>
      )}
    </>
  );
}

export function TranslationEdit({ base, chunk, disabled, saved }) {
  const [visible, show] = useState(false),
    [text, write] = useState(""),
    [error, fail] = useState(""),
    [busy, wait] = useState(false);
  const [start, setStart] = useState(null);
  const changed = text !== start?.translation;
  async function save() {
    if (!changed || !text.trim() || busy) return;
    wait(true);
    fail("");
    try {
      const res = await post(
        base + "/translation/" + chunk.id,
        { text, revision: start.revision },
        "PUT",
      );
      show(false);
      saved(res);
    } catch (e) {
      fail(e.message);
    } finally {
      wait(false);
    }
  }
  return (
    <>
      <button
        title="人工校订译文"
        disabled={disabled}
        aria-label={"校订段落 " + (chunk.ordinal + 1)}
        onClick={(event) => {
          event.stopPropagation();
          setStart({
            translation: chunk.translation || "",
            revision: chunk.translation_revision,
          });
          write(chunk.translation || "");
          fail("");
          show(true);
        }}
      >
        <SquarePen size={13} />
      </button>
      {visible && (
        <Surface
          title="校订译文"
          dirty={changed}
          busy={busy}
          close={() => show(false)}
        >
          <div onClick={(e) => e.stopPropagation()}>
            <p>
              第 {chunk.page} 页 · 段落 {chunk.ordinal + 1}
              。请逐项保留原文数字、公式、代码与引用编号。
            </p>
            <div className="translation-original">{chunk.text}</div>
            <label>
              中文译文
              <textarea
                value={text}
                rows={6}
                maxLength={50000}
                disabled={busy}
                onChange={(e) => {
                  write(e.target.value);
                  fail("");
                }}
              />
            </label>
            {error && <p role="alert">{error}</p>}
            <footer>
              <small>
                保存在当前文献库，导出时会注明读者校订。自动翻译会保留这份修改。
              </small>
              <button
                className="button primary small"
                disabled={!changed || busy || !text.trim()}
                onClick={save}
              >
                保存校订
              </button>
            </footer>
          </div>
        </Surface>
      )}
    </>
  );
}
