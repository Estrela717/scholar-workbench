import { useState, useEffect, useMemo } from "react";
import { typeset } from "./formula-preview";
import "katex/dist/katex.min.css";
import { ScanLine, PencilLine, Download, Loader2 } from "lucide-react";
import { api, post, saveFile } from "./client";

export function FormulaCard({ formula, locate, notify, review = false }) {
  const [latex, setLatex] = useState(""),
    [busy, setBusy] = useState(false),
    [loaded, setLoaded] = useState(false),
    [edited, edit] = useState(false),
    [reviewed, setReviewed] = useState(false),
    [expanded, expand] = useState(false),
    [failed, fail] = useState(false);
  const url = "/formulas/" + formula.id;
  const img = "/api" + url + "/image";
  useEffect(() => {
    let live = true;
    api(url)
      .then((r) => {
        if (live && r) {
          setLatex(r.latex);
          setReviewed(!!r.reviewed);
        }
      })
      .catch(() => {
        if (live) fail(true);
      })
      .finally(() => {
        if (live) setLoaded(true);
      });
    return () => {
      live = false;
    };
  }, [url]);
  const html = useMemo(() => typeset(latex), [latex]);
  async function transcribe() {
    setBusy(true);
    try {
      const r = await post(url, {});
      setLatex(r.latex);
      setReviewed(!!r.reviewed);
      edit(false);
      fail(false);
    } catch (e) {
      fail(true);
      expand(true);
      notify(e.message, true);
    } finally {
      setBusy(false);
    }
  }
  async function confirm() {
    setBusy(true);
    try {
      await post(url, { latex }, "PUT");
      setReviewed(true);
      edit(false);
      notify("已保存校对结果");
    } catch (e) {
      notify(e.message, true);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="card formula-editor">
      <div className="formula-heading">
        <button className="text-button" onClick={locate}>
          定位原始公式 <ScanLine size={15} />
        </button>
        <small>
          {formula.fragments?.length > 1
            ? "合并 " + formula.fragments.length + " 处文本区域"
            : "原页节选"}
        </small>
      </div>
      <a className="formula-source" href={img} target="_blank" rel="noreferrer">
        <img loading="lazy" src={img} alt="公式原图，点击放大" />
      </a>
      {html && (
        <div className="formula-view">
          <small>LaTeX 预览</small>
          <div
            className="formula-render"
            dangerouslySetInnerHTML={{ __html: html }}
          />
        </div>
      )}
      <div className="button-row">
        {!latex && !edited && (
          <button
            className="button primary small"
            disabled={!loaded || busy}
            onClick={transcribe}
          >
            {busy ? (
              <>
                <Loader2 size={14} className="spin" />
                正在识别原图…
              </>
            ) : (
              "原图转 LaTeX"
            )}
          </button>
        )}
        <button
          className="text-button"
          aria-expanded={expanded}
          disabled={!loaded || busy}
          onClick={() => expand(!expanded)}
        >
          <PencilLine size={14} />
          {expanded ? "收起源码" : latex ? "查看与校对" : "手动输入"}
        </button>
        {html && (
          <button
            className="text-button"
            onClick={() => saveFile("formula-" + formula.id + ".tex", latex)}
          >
            <Download size={14} />
            导出 LaTeX
          </button>
        )}
      </div>
      {expanded && (
        <>
          <textarea
            aria-label="公式 LaTeX"
            placeholder="输入数学表达式，例如 x^2+y^2"
            spellCheck={false}
            maxLength={6000}
            value={latex}
            disabled={busy}
            onChange={(e) => {
              setLatex(e.target.value);
              setReviewed(false);
              edit(true);
            }}
          />
          {latex && !html && (
            <p className="soft-warn">
              当前表达式无法排版，请检查括号与 KaTeX 命令。
            </p>
          )}
          <button
            className="button secondary small"
            disabled={review || busy || !html}
            onClick={confirm}
          >
            保存校对结果
          </button>
        </>
      )}
      <p className="formula-status">
        {reviewed
          ? "用户已校对"
          : edited
            ? "本次编辑尚未保存"
            : latex
              ? "自动转写待核对，请确认分母、上下标与末尾因子。"
              : failed
                ? "暂时无法读取转写，可对照原图手动输入。"
                : "从原图转写，支持手动校对。"}
        {review && expanded ? " 评审库可临时编辑并导出。" : ""}
      </p>
      <details>
        <summary>查看文字层与 OCR 片段</summary>
        <pre>{formula.text}</pre>
      </details>
    </div>
  );
}
