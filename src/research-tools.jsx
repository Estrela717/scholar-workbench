import { useState, useEffect, useMemo, useRef } from "react";
import { differences, typeset } from "./formula-preview";
import "katex/dist/katex.min.css";
import { ScanLine, PencilLine, Download, Loader2 } from "lucide-react";
import { api, post, saveFile } from "./client";

function FormulaPreview({ html, model }) {
  const container = useRef(null);
  const [actual, setActual] = useState(false);
  useEffect(() => {
    const root = container.current;
    let live = true;
    function fit() {
      if (!live || !root?.clientWidth) return;
      const canvas = root.querySelector(".formula-render");
      const rendered = canvas?.querySelector(".katex-html");
      if (!rendered) return;
      canvas.style.fontSize = "1em";
      const width = rendered.getBoundingClientRect().width;
      const ratio = Math.min(1, (canvas.clientWidth - 8) / Math.max(width, 1));
      if (!actual && ratio < 1)
        canvas.style.fontSize = Math.max(0.73, ratio) + "em";
      root.dataset.zoom = actual || ratio < 1 ? "yes" : "no";
      root.dataset.scroll =
        canvas.querySelector(".katex-display")?.scrollWidth >
        canvas.clientWidth + 1
          ? "yes"
          : "no";
    }
    const observer = new ResizeObserver(fit);
    observer.observe(root);
    document.fonts?.ready.then(fit);
    fit();
    return () => {
      live = false;
      observer.disconnect();
    };
  }, [actual, html]);
  return (
    <div className="formula-view" ref={container}>
      <div className="formula-heading">
        <small>LaTeX 预览{model ? " · " + model : ""}</small>
        <button
          className="text-button"
          aria-pressed={actual}
          onClick={() => setActual(!actual)}
        >
          {actual ? "适应栏宽" : "原尺寸"}
        </button>
      </div>
      <div
        className="formula-render"
        dangerouslySetInnerHTML={{ __html: html }}
      />
      <small className="formula-pan">横向滚动可查看完整公式</small>
    </div>
  );
}

export function FormulaCard({ formula, locate, notify, review = false }) {
  const [latex, setLatex] = useState(""),
    [options, setOptions] = useState([]),
    [model, selectModel] = useState(""),
    [compare, setCompare] = useState(false),
    [draft, setDraft] = useState(null),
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
          setOptions(r.alternatives || [r]);
          selectModel(r.model);
          setCompare(!!r.can_compare);
          setLatex(r.latex);
          if (!typeset(r.latex)) expand(true);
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
  const differencesList = useMemo(() => differences(options), [options]);
  function choose(item) {
    setLatex(item.latex);
    selectModel(item.model);
    setReviewed(!!item.reviewed);
    edit(item.model === "draft");
    if (!typeset(item.latex)) expand(true);
  }
  async function transcribe() {
    setBusy(true);
    try {
      const r = await post(url, {});
      setOptions(r.alternatives || [r]);
      choose(r);
      setCompare(!!r.can_compare);
      if (r.warning) notify(r.warning, true);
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
      const confirmed = { model: "user-reviewed", latex, reviewed: true };
      setOptions([confirmed, ...options.filter((x) => !x.reviewed)]);
      setDraft(null);
      choose(confirmed);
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
      {options.length > 0 && (
        <div
          className="formula-choices"
          role="group"
          aria-label="选择公式识别结果"
        >
          {[...options, ...(draft ? [draft] : [])].map((item) => (
            <button
              key={item.model}
              type="button"
              title={item.model}
              aria-pressed={model === item.model}
              onClick={() => choose(item)}
              disabled={busy}
            >
              {item.reviewed
                ? "我的校对"
                : item.model === "draft"
                  ? "未保存"
                  : item.model.startsWith("Pix2Text")
                    ? "公式专用"
                    : "视觉大模型"}
            </button>
          ))}
        </div>
      )}
      {differencesList.length > 0 && !reviewed && (
        <p className="formula-difference" role="status">
          两次识别的{differencesList.join("、")}有差异，请对照原图。
        </p>
      )}
      {html && (
        <FormulaPreview html={html} model={edited || reviewed ? "" : model} />
      )}
      <div className="button-row">
        {!loaded && <small aria-live="polite">正在读取转写记录…</small>}
        {loaded && (!latex || compare) && !edited && (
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
            ) : latex ? (
              "补充模型对照"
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
              setDraft({ latex: e.target.value, model: "draft" });
              selectModel("draft");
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
