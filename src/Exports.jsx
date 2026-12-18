import { useState } from "react";
import { Code2, Copy, Download } from "lucide-react";
import { saveFile } from "./client";
const scriptNames = {
  mermaid: ["Mermaid", "mmd"],
  tikz: ["TikZ", "tex"],
  python: ["Matplotlib", "py"],
  graphviz: ["Graphviz", "dot"],
};

export function ScriptExports({
  scripts,
  notify,
  base = "figure",
  note = "",
  open = false,
  children,
}) {
  const keys = Object.keys(scripts).filter((k) => scripts[k]);
  const [chosen, select] = useState(keys[0]);
  const current = keys.includes(chosen) ? chosen : keys[0];
  if (!current) return null;
  const text = scripts[current];
  return (
    <details className="script-exports" open={open || undefined}>
      <summary>
        <Code2 size={16} /> 可复现脚本{" "}
        <small>{keys.map((k) => scriptNames[k][0]).join(" · ")}</small>
      </summary>
      <div className="export-tools">
        <div>
          {keys.map((key) => (
            <button
              type="button"
              key={key}
              aria-pressed={current === key}
              onClick={() => select(key)}
            >
              {scriptNames[key][0]}
            </button>
          ))}
        </div>
        <div>
          <button
            className="text-button"
            onClick={() =>
              navigator.clipboard
                .writeText(text)
                .then(() => notify("已复制脚本"))
                .catch(() => notify("复制失败，可下载脚本后查看", true))
            }
          >
            <Copy size={14} />
            复制
          </button>
          <button
            className="text-button"
            onClick={() => saveFile(base + "." + scriptNames[current][1], text)}
          >
            <Download size={14} />
            下载 .{scriptNames[current][1]}
          </button>
        </div>
      </div>
      {current === "mermaid" && note && <p>{note}</p>}
      {current === "mermaid" && children}
      <pre dir="ltr">
        <code>{text}</code>
      </pre>
      {current === "tikz" && (
        <p>使用 XeLaTeX 编译，需要 standalone、TikZ、xeCJK 与中文字体。</p>
      )}
      {current === "python" && (
        <p>
          将数据与脚本一起保存，使用 Python 3 和 Matplotlib
          在本机运行。工作台不会执行脚本。
        </p>
      )}
    </details>
  );
}
