import { useEffect, useState } from "react";
import { Download, Loader2, Save } from "lucide-react";
import { post } from "./client";
import { ScriptExports } from "./Exports";

let dotLib;
export async function renderDefinition(kind, definition) {
  if (kind === "graphviz") {
    const viz = await (dotLib ||= import("@viz-js/viz").then((m) =>
      m.instance(),
    ));
    return viz.renderSVGElement(definition).outerHTML;
  }
  const { default: m } = await import("mermaid");
  m.initialize({
    startOnLoad: false,
    securityLevel: "strict",
    htmlLabels: false,
    suppressErrorRendering: true,
    flowchart: {
      htmlLabels: false,
      useMaxWidth: false,
      curve: "basis",
      padding: 10,
    },
    theme: "base",
    themeVariables: {
      primaryColor: "#e8f3ee",
      primaryTextColor: "#183f3e",
      primaryBorderColor: "#448478",
      lineColor: "#3b646e",
      fontFamily: "Microsoft YaHei, sans-serif",
      fontSize: "15px",
      xyChart: {
        plotColorPalette:
          "#116b62,#c57537,#4366a0,#9d5085,#6d8540,#477f97,#924e40,#706295",
      },
    },
  });
  const { svg } = await m.render(
    "method" + Math.random().toString(36).slice(2),
    definition,
  );
  return svg;
}

export function SvgPreview({ kind, definition, title = "方法图" }) {
  const [url, show] = useState(""),
    [error, fail] = useState("");
  useEffect(() => {
    let live = true,
      local;
    show("");
    fail("");
    renderDefinition(kind, definition)
      .then((s) => {
        if (!live) return;
        const doc = new DOMParser().parseFromString(s, "image/svg+xml");
        if (!doc.documentElement || doc.querySelector("parsererror, script"))
          throw new Error("非有效 SVG");
        const svg = doc.documentElement;
        svg.setAttribute("xmlns", "http://www.w3.org/2000/svg");
        svg
          .querySelectorAll("script,iframe,object,embed,image")
          .forEach((node) => node.remove());
        for (const node of svg.querySelectorAll("*"))
          for (const attr of Array.from(node.attributes)) {
            if (
              /^on|(?:^|:)href$/i.test(attr.name) &&
              !attr.value.startsWith("#")
            )
              node.removeAttribute(attr.name);
          }
        const view = (svg.getAttribute("viewBox") || "")
          .trim()
          .split(/[\s,]+/)
          .map(Number);
        if (view.length === 4 && view[2] > 0 && view[3] > 0) {
          svg.setAttribute("width", String(view[2]));
          svg.setAttribute("height", String(view[3]));
        }
        local = URL.createObjectURL(
          new Blob([new XMLSerializer().serializeToString(svg)], {
            type: "image/svg+xml;charset=utf-8",
          }),
        );
        show(local);
      })
      .catch(
        () =>
          live &&
          fail("当前结构未通过渲染，请调整节点与路径，或选择另一种格式。"),
      );
    return () => {
      live = false;
      if (local) URL.revokeObjectURL(local);
    };
  }, [kind, definition]);
  return (
    <>
      {error ? (
        <div className="soft-warn" role="alert">
          {error}
        </div>
      ) : url ? (
        <div className="diagram-snapshot">
          <div className="diagram-zoom">
            <img alt={title} src={url} />
          </div>
          <a className="text-button" href={url} download={kind + "-figure.svg"}>
            <Download size={14} />
            导出 SVG
          </a>
        </div>
      ) : (
        <div className="work-busy">
          <Loader2 size={16} className="spin" />
          渲染矢量图
        </div>
      )}
    </>
  );
}

export function MethodDiagram({ draft, updated, notify, setEditing }) {
  const [renderer, select] = useState("mermaid"),
    [busy, start] = useState(false),
    [paths, edit] = useState("");
  const lines = draft.paths?.join("\n") || "";
  useEffect(() => edit(lines), [lines, draft.id]);
  async function save() {
    start(true);
    try {
      const result = await post(
        "/notes/" + draft.id + "/topology",
        {
          revision: draft.revision,
          paths: paths
            .split(/\n/)
            .map((s) => s.trim())
            .filter(Boolean),
        },
        "PUT",
      );
      updated(result);
      notify("已同步更新四种脚本");
    } catch (e) {
      notify(e.message, true);
    } finally {
      start(false);
    }
  }
  return (
    <>
      <div className="method-panel">
        <div className="method-head">
          <h3>
            {draft.topology.nodes.length} 个节点 · {draft.topology.edges.length}{" "}
            条连线
          </h3>
          <div className="discovery-filter">
            {[
              ["mermaid", "Mermaid"],
              ["graphviz", "Graphviz"],
            ].map(([k, t]) => (
              <button
                key={k}
                aria-pressed={renderer === k}
                onClick={() => select(k)}
              >
                {t}
              </button>
            ))}
          </div>
        </div>
        <SvgPreview kind={renderer} definition={draft.scripts[renderer]} />
        <label>
          修订路径
          <textarea
            aria-label="修订结构图路径"
            value={paths}
            rows={Math.min(7, Math.max(3, paths.split("\n").length + 1))}
            onChange={(e) => {
              edit(e.target.value);
              setEditing(e.target.value !== lines);
            }}
            maxLength={5200}
          />
        </label>
        <div className="method-head">
          <small>每行一条路径，用 → 连接节点。同名节点自动合并。</small>
          <button
            className="button secondary small"
            disabled={busy || !paths.trim() || paths === lines}
            onClick={save}
          >
            <Save size={15} />
            保存并重绘
          </button>
        </div>
      </div>
      <ScriptExports
        scripts={draft.scripts}
        notify={notify}
        base="method"
        open
      />
    </>
  );
}
