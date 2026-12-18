import { useState, useEffect } from "react";
import katex from "katex";
import "katex/dist/katex.min.css";

import { api, post, saveFile as download } from "./client";
const request = (path, data, method) =>
  data === undefined ? api(path) : post(path, data, method);

export function FormulaCard({ formula, locate, notify, review = false }) {
  const [latex, setLatex] = useState(""),
    [busy, setBusy] = useState(false),
    [reviewed, setReviewed] = useState(false);
  useEffect(() => {
    let live = true;
    request("/formulas/" + formula.id)
      .then((r) => {
        if (live && r) {
          setLatex(r.latex);
          setReviewed(!!r.reviewed);
        }
      })
      .catch(() => {});
    return () => {
      live = false;
    };
  }, [formula.id]);
  const render = () => {
    try {
      return katex.renderToString(
        latex
          .replace(/^\$\$?|\$\$?$/g, "")
          .replace(/^\\\[|\\\]$/g, "")
          .replace(/\\(?:begin|end)\{equation\*?\}/g, ""),
        {
          displayMode: true,
          throwOnError: true,
          trust: false,
          strict: "error",
          maxExpand: 1000,
        },
      );
    } catch {
      return null;
    }
  };
  const html = latex ? render() : null;
  return (
    <div className="card formula-editor">
      <button className="text-button" onClick={locate}>
        定位原始公式 ↗
      </button>
      <pre>{formula.text}</pre>
      <button
        className="button secondary small"
        disabled={busy}
        onClick={async () => {
          setBusy(true);
          try {
            const r = await request("/formulas/" + formula.id, {});
            setLatex(r.latex);
            setReviewed(!!r.reviewed);
          } catch (e) {
            notify(e.message, true);
          } finally {
            setBusy(false);
          }
        }}
      >
        {busy ? "正在识别原图…" : "原图转 LaTeX"}
      </button>
      {latex && (
        <>
          <textarea
            aria-label="公式 LaTeX"
            value={latex}
            onChange={(e) => {
              setLatex(e.target.value);
              setReviewed(false);
            }}
          />
          {html ? (
            <div
              className="formula-render"
              dangerouslySetInnerHTML={{ __html: html }}
            />
          ) : (
            <p>表达式尚不能渲染，请对照原图修正。</p>
          )}
          <div className="button-row">
            <button
              className="button secondary small"
              disabled={review}
              onClick={async () => {
                try {
                  await request("/formulas/" + formula.id, { latex }, "PUT");
                  setReviewed(true);
                  notify("已保存校对结果");
                } catch (e) {
                  notify(e.message, true);
                }
              }}
            >
              保存校对结果
            </button>
            <button
              className="text-button"
              onClick={() => download("formula.tex", latex)}
            >
              导出 LaTeX
            </button>
          </div>
          <small>
            {reviewed ? "用户已校对" : "自动识别待核对，请比照原页检查公式"}
          </small>
        </>
      )}
    </div>
  );
}
