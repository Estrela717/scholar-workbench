import { useEffect, useMemo, useRef, useState } from "react";
import {
  BarChart3,
  Check,
  ChevronLeft,
  ChevronRight,
  Copy,
  Download,
  FileSpreadsheet,
  Loader2,
  RotateCcw,
  Upload,
} from "lucide-react";
import { api, saveFile } from "./client";
import sample from "./ocr-observations.csv?raw";
import { figure, formats, plot, fmt, colors } from "./figures";
import { mermaid, tikz, pythonFigure, tableCsv } from "./figure-exports";
import { ScriptExports } from "./Exports";
import { SvgPreview } from "./MethodDiagram";
import "./figures.css";

const base = {
  x: "",
  ys: [],
  z: "",
  type: "line",
  title: "",
  first: 1,
  last: 15,
  orientation: "rows",
  scale: "raw",
  sort: false,
};

function Field({ title, options, value, update }) {
  return (
    <label className="fig-group">
      {title}
      <select
        aria-label={title}
        value={value}
        onChange={(e) => update(e.target.value)}
      >
        {options.map((k) => (
          <option key={k} value={k}>
            {k}
          </option>
        ))}
      </select>
    </label>
  );
}

function Table({ f }) {
  const [page, turn] = useState(0);
  const pages = Math.ceil(f.records.length / 16);
  const visible = Math.min(page, pages - 1);
  return (
    <div className="fig-table">
      <h3>{f.title}</h3>
      <div className="fig-table-scroll">
        <table>
          <thead>
            <tr>
              {f.columns.map((h) => (
                <th key={h}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {f.records.slice(visible * 16, (visible + 1) * 16).map((r, i) => (
              <tr key={i}>
                {f.rawColumns.map((c) => (
                  <td key={c}>{r[c]}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {pages > 1 && (
        <div className="fig-paging">
          <button
            aria-label="上一页数据"
            className="icon-btn"
            disabled={!visible}
            onClick={() => turn(visible - 1)}
          >
            <ChevronLeft size={15} />
          </button>
          {visible + 1} / {pages}
          <button
            aria-label="下一页数据"
            className="icon-btn"
            disabled={visible >= pages - 1}
            onClick={() => turn(visible + 1)}
          >
            <ChevronRight size={15} />
          </button>
        </div>
      )}
    </div>
  );
}

function PublicationPlot({ f, notify }) {
  const [busy, start] = useState(true),
    [problem, error] = useState("");
  const node = useRef(null),
    lib = useRef(null);
  useEffect(() => {
    let stopped = false;
    const div = node.current;
    start(true);
    error("");
    const container = document.createElement("div");
    container.className = "fig-renderer";
    div.replaceChildren(container);
    let renderer = null,
      observer = null;
    async function draw() {
      try {
        renderer = (await import("plotly.js-dist-min")).default;
        if (stopped) return;
        const { traces, layout } = plot(f);
        if (div.clientWidth < 500) {
          layout.margin.l = f.polar ? 34 : 39;
          layout.margin.r = f.polar ? 29 : 10;
          layout.font.size = 11;
          layout.title.font.size = 13;
          if (f.title.length > 19)
            layout.title.text = layout.title.text.slice(0, 19) + "…";
        }
        await renderer.newPlot(container, traces, layout, {
          responsive: true,
          displaylogo: false,
          scrollZoom: false,
          displayModeBar: false,
        });
        if (stopped) {
          renderer.purge(container);
          return;
        }
        lib.current = renderer;
        observer = new ResizeObserver(() => {
          if (div.clientWidth > 10 && container.isConnected)
            renderer.Plots.resize(container);
        });
        observer.observe(div);
        if (f.type.endsWith("3d") && !container.querySelector("canvas"))
          error("当前浏览器没有启用 WebGL，可使用下方脚本出图或切换二维图。");
      } catch (e) {
        if (!stopped)
          error(
            "浏览器未能绘图，请检查字段、数值范围和 WebGL 支持。仍可下载同源脚本。",
          );
      } finally {
        if (!stopped) start(false);
      }
    }
    draw();
    return () => {
      stopped = true;
      observer?.disconnect();
      if (renderer && container.data) renderer.purge(container);
      container.remove();
      lib.current = null;
    };
  }, [f]);
  async function download(format) {
    if (!lib.current) return;
    const data = node.current.firstElementChild;
    try {
      await lib.current.downloadImage(data, {
        format,
        filename: "figure-" + f.type,
        width: 1100,
        height: 730,
        scale: format === "png" ? 2 : 1,
      });
    } catch {
      notify("导出失败，请尝试另一种格式或复现脚本", true);
    }
  }
  return (
    <>
      <div className="canvas-holder">
        <div
          className="publication-plot"
          data-figure={f.type}
          ref={node}
          aria-label={f.title + " · " + formats[f.type]}
          role="img"
        />
        {busy && (
          <div className="plot-loading">
            <Loader2 className="spin" size={16} />
            绘制图表
          </div>
        )}
        {problem && (
          <div className="plot-loading" role="alert">
            {problem}
          </div>
        )}
      </div>
      <div className="fig-downloads">
        <small>
          {f.type.endsWith("3d")
            ? "按住拖动旋转视角，双击恢复"
            : "拖动框选，双击恢复"}
        </small>
        <button
          className="text-button"
          disabled={busy || !!problem}
          onClick={() => download("png")}
        >
          <Download size={14} />
          PNG
        </button>
        {!f.type.endsWith("3d") && (
          <button
            className="text-button"
            disabled={busy || !!problem}
            onClick={() => download("svg")}
          >
            <Download size={14} />
            SVG
          </button>
        )}
      </div>
    </>
  );
}

function Output({ f, notify }) {
  const [caption, setCaption] = useState(f.caption);
  const [preview, show] = useState(false);
  useEffect(() => setCaption(f.caption), [f.caption]);
  const scripts = useMemo(
    () => ({ tikz: tikz(f), mermaid: mermaid(f), python: pythonFigure(f) }),
    [f],
  );
  return (
    <div className="fig-output">
      <div className="publication-panel">
        {f.type === "table" ? (
          <Table f={f} />
        ) : (
          <PublicationPlot f={f} notify={notify} />
        )}
        {f.polar && (
          <small>
            半径 0 至 {fmt(f.bound)}
            {f.scale === "unit" ? " · 归一化" : ""}
            {f.type === "radar3d"
              ? " · 图例顺序对应底层至顶层，各层尺度相同。"
              : ""}
          </small>
        )}
        {!f.unique && !f.type.startsWith("scatter") && f.type !== "table" && (
          <small>分组有重复值，已追加行序号以保留各次观测。</small>
        )}
      </div>
      <div className="fig-caption">
        <div className="fig-caption-top">
          <h3>
            学术图注 <small>Figure Caption</small>
          </h3>
          <div>
            <button
              className="icon-btn"
              title="恢复计算图注"
              aria-label="恢复计算图注"
              onClick={() => setCaption(f.caption)}
            >
              <RotateCcw size={14} />
            </button>
            <button
              className="text-button"
              onClick={() =>
                navigator.clipboard
                  .writeText(caption)
                  .then(() => notify("已复制图注"))
                  .catch(() => notify("可选中图注后复制", true))
              }
            >
              <Copy size={14} />
              复制
            </button>
            <button
              className="text-button"
              onClick={() => saveFile("caption.txt", caption)}
            >
              <Download size={14} />
              保存
            </button>
          </div>
        </div>
        <textarea
          aria-label="学术图注"
          value={caption}
          onChange={(e) => setCaption(e.target.value)}
          rows={Math.min(9, Math.max(4, 2 + Math.ceil(caption.length / 43)))}
        />
        <small>
          {caption === f.caption
            ? "按当前行与指标计算描述统计，不推断因果或显著性。"
            : "手动修改的图注，需复核。更改绘图选项后重新计算。"}
        </small>
        {!!f.originalSeries.length && (
          <details>
            <summary>核对图注数据</summary>
            <div className="fig-table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>指标</th>
                    <th>最小</th>
                    <th>最大</th>
                    <th>逐行均值</th>
                  </tr>
                </thead>
                <tbody>
                  {f.originalSeries.map((s) => (
                    <tr key={s.name}>
                      <td>{s.name}</td>
                      <td>{fmt(s.stats.low)}</td>
                      <td>{fmt(s.stats.high)}</td>
                      <td>{fmt(s.stats.mean)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        )}
      </div>
      <ScriptExports
        {...{ scripts, notify }}
        note={
          f.type === "radar3d"
            ? "Mermaid 输出分层雷达的俯视图。三维展示可用 Matplotlib 与 TikZ 脚本。"
            : f.type === "table" || f.type === "bar"
              ? "Mermaid 将首列指标绘为柱形，其他指标绘为折线，避免柱形互相遮挡。"
              : f.type.startsWith("scatter")
                ? "Mermaid 按观测顺序导出前两维的折线投影。"
                : "依所选指标顺序输出。推荐使用支持 xychart 和 radar-beta 的 Mermaid 版本。"
        }
      >
        {!f.polar && (
          <div className="figure-legend">
            {f.series.map((s, i) => (
              <span key={i}>
                <i style={{ background: colors[i] }} />
                {s.name}
              </span>
            ))}
          </div>
        )}
        {f.labels.length <= 100 && scripts.mermaid.length < 30000 ? (
          <div className="chart-preview">
            <button
              className="text-button"
              onClick={() => show(!preview)}
              aria-expanded={preview}
            >
              {preview ? "收起预览" : "预览 Mermaid"}
            </button>
            {preview && (
              <SvgPreview
                kind="mermaid"
                definition={scripts.mermaid}
                title="Mermaid 图表"
              />
            )}
          </div>
        ) : (
          <p>数据量较大。请先缩小行范围，再在此预览 Mermaid。</p>
        )}
      </ScriptExports>
    </div>
  );
}

export function FigureStudio({ notify, transfer, openSource }) {
  const [data, load] = useState(transfer?.data || null),
    [proof, attach] = useState(transfer?.log || null),
    [name, setName] = useState(transfer?.title || ""),
    [busy, start] = useState(false),
    [opt, update] = useState(() =>
      transfer
        ? {
            ...base,
            type: "bar",
            x: transfer.data.columns[0],
            ys: transfer.data.columns.slice(1),
            last: transfer.data.count,
            title: (
              transfer.data.columns.slice(1, 4).join("、") + " 对比"
            ).slice(0, 90),
          }
        : base,
    ),
    [error, fail] = useState("");
  const input = useRef(null),
    last = useRef(0);
  const set = (part) => update((o) => ({ ...o, ...part }));
  async function read(file, isSample = false) {
    if (!file) return;
    const id = ++last.current;
    fail("");
    start(true);
    try {
      if (file.size > 2000000) throw Error("CSV 不能超过 2 MB。");
      const body = new FormData();
      body.append("file", file);
      const d = await api("/csv", { method: "POST", body });
      if (id !== last.current) return;
      const x = d.columns.find((k) => !d.numeric.includes(k)) || d.columns[0];
      const ys = d.numeric.filter((k) => k !== x).slice(0, 4);
      const type = ys.length
        ? isSample || d.numeric.includes(x)
          ? "line"
          : "bar"
        : "table";
      const z = d.numeric.find((k) => k !== x && k !== ys[0]) || "";
      load(d);
      attach(null);
      setName(file.name);
      update({
        ...base,
        type,
        x,
        ys,
        z,
        last: d.count,
        title: isSample
          ? "扫描件逐页 OCR 词项 F1"
          : file.name.replace(/\.csv$/i, "").slice(0, 80),
      });
    } catch (e) {
      if (id === last.current) fail(e.message);
    } finally {
      if (id === last.current) start(false);
    }
  }
  const demo = () =>
    read(new File([sample], "OCR-15页实测.csv", { type: "text/csv" }), true);
  useEffect(() => {
    if (!transfer) demo();
    return () => {
      last.current++;
    };
  }, []);
  const current = useMemo(() => {
    try {
      const f = figure(data, opt);
      if (f && proof) {
        const p = proof.source;
        f.caption +=
          "\n数据摘自 " +
          p.title +
          "，PDF 第 " +
          p.page +
          " 页" +
          (p.printed_number ? "，表 " + p.printed_number : "") +
          "。本次从原表选取 " +
          proof.included.length +
          " 行，修订 " +
          proof.edits.length +
          " 项。";
      }
      return { f };
    } catch (e) {
      return { problem: e.message };
    }
  }, [data, opt, proof]);
  const polar = opt.type.startsWith("radar");
  function changeX(x) {
    const choices = data.numeric.filter((k) => k !== x);
    const saved = opt.ys.filter((k) => k !== x);
    set({
      x,
      ys: saved.length ? saved : choices.slice(0, 3),
      z: choices.find((k) => k !== (saved[0] || choices[0])) || "",
      sort: false,
    });
  }
  function changeType(type) {
    const fields = { type };
    if (
      type.startsWith("scatter") &&
      !data.numeric.includes(opt.x) &&
      data.numeric.length > 1
    ) {
      fields.x = data.numeric[0];
      fields.ys = data.numeric.slice(1, 4);
      fields.z = data.numeric[2] || "";
    }
    if (type.startsWith("radar")) {
      if (data.count > 32) fields.last = Math.min(data.count, +opt.first + 14);
      if (opt.ys.some((y) => data.rows.some((r) => Number(r[y]) < 0)))
        fields.scale = "unit";
    }
    set(fields);
  }
  function toggle(key) {
    if (opt.type === "scatter3d")
      return set({
        ys: [key],
        z: data.numeric.find((v) => v !== key && v !== opt.x) || "",
      });
    set({
      ys: opt.ys.includes(key)
        ? opt.ys.filter((k) => k !== key)
        : [...opt.ys, key],
    });
  }
  return (
    <section className="figure-studio">
      <aside className="fig-options">
        <div className="fig-file">
          <FileSpreadsheet size={19} />
          <div>
            <b>{busy ? "读取中" : name || "选择 CSV"}</b>
            {data && (
              <small>
                {data.count} 行 · {data.columns.length} 列 · {data.encoding}
              </small>
            )}
          </div>
        </div>
        <input
          hidden
          ref={input}
          type="file"
          accept=".csv,.tsv,text/csv"
          onChange={(e) => {
            read(e.target.files[0]);
            e.target.value = "";
          }}
        />
        {proof && (
          <div className="fig-origin">
            <b>原表校对记录</b>
            <div>{proof.source.title}</div>
            <span>
              原表选入 {proof.included.length} / {proof.input_rows} 行 · 修订{" "}
              {proof.edits.length} 项
            </span>
            <div>
              <button
                className="text-button"
                onClick={() =>
                  saveFile(
                    "table-proof.json",
                    JSON.stringify(proof, null, 2),
                    "application/json",
                  )
                }
              >
                下载校对记录
              </button>
              <button
                className="text-button"
                onClick={() => openSource(proof.source)}
              >
                查看原表所在页
              </button>
            </div>
          </div>
        )}
        <div className="fig-upload">
          <button
            className="button secondary small"
            disabled={busy}
            onClick={() => input.current.click()}
          >
            <Upload size={15} />
            导入 CSV
          </button>
          <button className="text-button" onClick={demo}>
            载入实测样例
          </button>
        </div>
        {error && (
          <div role="alert" className="soft-warn">
            {error}
            {data && " 当前保留上次成功的数据。"}
          </div>
        )}
        {data && (
          <>
            <label className="fig-group">
              图题
              <input
                value={opt.title}
                maxLength={100}
                aria-label="图题"
                onChange={(e) => set({ title: e.target.value })}
              />
            </label>
            <div className="fig-group">
              图表类型
              <div className="fig-kinds">
                {Object.entries(formats).map(([key, text]) => (
                  <button
                    key={key}
                    aria-pressed={opt.type === key}
                    onClick={() => changeType(key)}
                  >
                    {text}
                  </button>
                ))}
              </div>
            </div>
            <Field
              title={polar ? "分组字段" : "横轴字段"}
              options={data.columns}
              value={opt.x}
              update={changeX}
            />
            <div className="fig-group">
              数值指标
              <div className="metric-options">
                {data.numeric
                  .filter((k) => k !== opt.x)
                  .map((key) => (
                    <button
                      key={key}
                      aria-pressed={opt.ys.includes(key)}
                      disabled={
                        opt.type !== "scatter3d" &&
                        !opt.ys.includes(key) &&
                        opt.ys.length >= 8
                      }
                      onClick={() => toggle(key)}
                    >
                      <span>{opt.ys.includes(key) && <Check size={11} />}</span>
                      {key}
                      {data.percentages?.includes(key) ? " (%)" : ""}
                    </button>
                  ))}
              </div>
              {data.numeric.length === 0 && (
                <small>没有全列均为有限数值的指标，可先查看数据表。</small>
              )}
            </div>
            {Object.keys(data.non_numeric).some((k) => k !== opt.x) && (
              <details>
                <summary>未参与计算的列</summary>
                {Object.entries(data.non_numeric)
                  .filter(([key]) => key !== opt.x)
                  .map(([key, v]) => (
                    <small key={key}>
                      {key} · {v.invalid_count} 项为空或非数值
                    </small>
                  ))}
              </details>
            )}
            {opt.type === "scatter3d" && (
              <Field
                title="第三维字段"
                options={data.numeric.filter(
                  (k) => k !== opt.x && k !== opt.ys[0],
                )}
                value={opt.z}
                update={(z) => set({ z })}
              />
            )}
            {polar && (
              <>
                <label className="fig-group">
                  径向轴
                  <select
                    aria-label="径向轴"
                    value={opt.orientation}
                    onChange={(e) => {
                      let orientation = e.target.value;
                      set({
                        orientation,
                        last: Math.min(
                          data.count,
                          +opt.first + (orientation === "columns" ? 4 : 14),
                        ),
                      });
                    }}
                  >
                    <option value="rows">每行一条轴，按列分组</option>
                    <option value="columns">每列一条轴，按行分组</option>
                  </select>
                </label>
                <label className="fig-check">
                  <input
                    type="checkbox"
                    checked={opt.scale === "unit"}
                    onChange={(e) =>
                      set({ scale: e.target.checked ? "unit" : "raw" })
                    }
                  />
                  按指标归一化到 0 至 1
                </label>
              </>
            )}
            <div className="fig-group">
              数据行范围
              <div className="fig-bounds">
                <input
                  type="number"
                  min="1"
                  max={data.count}
                  aria-label="起始行"
                  value={opt.first}
                  onChange={(e) => set({ first: e.target.value })}
                />
                至
                <input
                  type="number"
                  min="1"
                  max={data.count}
                  aria-label="结束行"
                  value={opt.last}
                  onChange={(e) => set({ last: e.target.value })}
                />
              </div>
            </div>
            {data.numeric.includes(opt.x) && (
              <label className="fig-check">
                <input
                  checked={opt.sort}
                  onChange={(e) => set({ sort: e.target.checked })}
                  type="checkbox"
                />
                按横轴从小到大排序
              </label>
            )}
            {current.f && (
              <button
                className="text-button"
                onClick={() =>
                  saveFile(
                    "data.csv",
                    tableCsv(current.f),
                    "text/csv;charset=utf-8",
                  )
                }
              >
                <Download size={14} />
                导出所选行
              </button>
            )}
            <small>
              {name === "OCR-15页实测.csv"
                ? "样例来自同一篇公开论文的 15 页本地栅格化扫描测试。逐页 F1 的算术均值与整篇累计词项 F1 口径不同。"
                : "每项指标须为完整数值列。百分数按百分点显示，不进行插补。"}{" "}
              数据只用于本次绘图。
            </small>
          </>
        )}
      </aside>
      {current.f ? (
        <Output f={current.f} notify={notify} />
      ) : (
        <div className="discovery-empty">
          <BarChart3 size={27} />
          {current.problem || "等待可用的表格数据"}
        </div>
      )}
    </section>
  );
}
