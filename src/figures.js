/** Pure data preparation: the preview, caption and downloads use the same rows and series. */
export const colors = [
  "#116b62",
  "#c57537",
  "#4366a0",
  "#9d5085",
  "#6d8540",
  "#477f97",
  "#924e40",
  "#706295",
];
export const formats = {
  line: "折线图",
  bar: "柱状图",
  radar3d: "三维雷达图",
  radar: "雷达图",
  table: "数据表",
  scatter: "散点图",
  scatter3d: "三维散点图",
};
export const fmt = (n) =>
  Number.isFinite(n) ? String(Number(n.toPrecision(6))) : "—";
const safe = (s) =>
  String(s)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll("$", "＄");
const short = (s, n = 24) => (s.length > n ? s.slice(0, n - 1) + "…" : s);
const fraction = (n, lo, hi) => (hi === lo ? 0 : (n - lo) / (hi - lo));
const close = (items) => [...items, items[0]];
const label = (data, key) =>
  key + (data.percentages?.includes(key) ? " (%)" : "");

export function analyze(values, labels) {
  const low = Math.min(...values),
    high = Math.max(...values);
  const up = values.filter((n, i) => i && n > values[i - 1]).length,
    down = values.filter((n, i) => i && n < values[i - 1]).length;
  const names = (point) => labels.filter((_, i) => values[i] === point);
  const at = (arr) =>
    arr
      .slice(0, 2)
      .map((v) => short(v, 18))
      .join("、") + (arr.length > 2 ? "等 " + arr.length + " 项" : "");
  return {
    low,
    high,
    minimum: at(names(low)),
    maximum: at(names(high)),
    mean: values.reduce((x, y) => x + y, 0) / values.length,
    first: values[0],
    last: values.at(-1),
    delta: values.at(-1) - values[0],
    direction:
      up && down ? "波动" : up ? "非递减" : down ? "非递增" : "保持不变",
  };
}

function caption(f) {
  const head = f.type === "table" ? "表 1" : "图 1";
  const subtitle =
    f.orientation === "columns"
      ? "每组表示一个观测对象，径向轴对应所选指标。"
      : "";
  const radar = f.polar
    ? (f.type === "radar3d" ? "高度只区分系列。" : "") +
      (f.scale === "unit"
        ? "半径按各指标在所选行内的极差归一化，常量列记为零。"
        : "半径为原值。")
    : "";
  const observations =
    f.orientation === "columns"
      ? f.records.length + " 个观测对象"
      : f.records.length + " 个观测值";
  const trend = f.series
    .slice(0, 3)
    .map(({ name, stats: s }) => {
      if (s.high === s.low) return name + " 恒为 " + fmt(s.high);
      if (f.type === "line")
        return (
          name +
          " 按" +
          (f.sort ? "横轴升序" : "行序") +
          "呈" +
          s.direction +
          "，起点为 " +
          fmt(s.first) +
          "，终点为 " +
          fmt(s.last) +
          "，峰值 " +
          fmt(s.high) +
          " 出现在 " +
          short(f.xTitle, 14) +
          "为 " +
          s.maximum +
          " 时"
        );
      return (
        name +
        " 的最大值为 " +
        fmt(s.high) +
        "（" +
        s.maximum +
        "），最小值为 " +
        fmt(s.low) +
        "（" +
        s.minimum +
        "）"
      );
    })
    .join("。");
  const large = f.originalSeries.length > 3 ? "文字统计列出前三个指标。" : "";
  const z =
    f.type === "scatter3d"
      ? "第三维 " +
        f.zTitle +
        " 从 " +
        fmt(Math.min(...f.zValues)) +
        " 到 " +
        fmt(Math.max(...f.zValues)) +
        "。"
      : "";
  const caution = f.scale === "unit" ? "下述统计量按原有单位报告。" : "";
  const rows =
    f.orientation === "columns"
      ? f.originalSeries
          .slice(0, 3)
          .map(
            (s) =>
              s.name +
              " 的最大值为 " +
              fmt(s.stats.high) +
              "（" +
              s.stats.maximum +
              "）",
          )
          .join("。")
      : trend;
  return (
    head +
    "　" +
    f.title.replace(/[。.]$/, "") +
    "。共 " +
    observations +
    "。" +
    subtitle +
    radar +
    caution +
    (rows ? rows + "。" : "") +
    z +
    large
  );
}

export function figure(data, opt) {
  if (!data) return null;
  const { x, ys, z, type } = opt;
  if (!Object.hasOwn(formats, type) || !data.columns.includes(x))
    throw Error("选择横轴或分组字段。");
  const columns = ys.filter((v) => data.numeric.includes(v) && v !== x);
  if (!columns.length && type !== "table")
    throw Error("请至少选择一个不同于横轴的完整数值列。");
  const polar = type === "radar" || type === "radar3d";
  const is3 = type === "scatter3d";
  const scatter = type === "scatter" || is3;
  if (scatter && !data.numeric.includes(x))
    throw Error("散点图要求横轴为数值列。");
  if (is3 && (!data.numeric.includes(z) || z === x || z === columns[0]))
    throw Error("三维散点图需要三个不同的数值列。");
  const first = Math.max(0, Math.floor(opt.first || 1) - 1);
  const until = Math.min(data.count, Math.floor(opt.last || data.count));
  const records = data.rows.slice(first, until);
  if (!records.length) throw Error("请选择有效的起止行。");
  if (records.some((r) => !r[x]?.trim()))
    throw Error("选定区间的分组字段存在空值，请更换横轴或选择其他行。");
  const sort = !!opt.sort && data.numeric.includes(x);
  if (sort) records.sort((a, b) => Number(a[x]) - Number(b[x]));
  const unique = new Set(records.map((r) => r[x])).size === records.length;
  const xs = records.map((r, i) =>
    unique || scatter ? r[x] : r[x] + " · " + (i + 1),
  );
  const originalSeries = (is3 ? columns.slice(0, 1) : columns).map((key) => {
    const values = records.map((r) => Number(r[key]));
    return { name: label(data, key), key, values, stats: analyze(values, xs) };
  });
  const orientation =
    polar && opt.orientation === "columns" ? "columns" : "rows";
  const scale = polar && opt.scale === "unit" ? "unit" : "raw";
  const v = (s, i) =>
    scale === "unit"
      ? fraction(s.values[i], s.stats.low, s.stats.high)
      : s.values[i];
  let labels = xs;
  let series = originalSeries.map((s) => ({
    ...s,
    display: s.values.map((_, i) => v(s, i)),
  }));
  if (orientation === "columns") {
    labels = originalSeries.map((s) => s.name);
    series = records.map((r, i) => {
      const values = originalSeries.map((s) => s.values[i]);
      return {
        name: xs[i],
        key: xs[i],
        values,
        display: originalSeries.map((s) => v(s, i)),
        stats: analyze(values, labels),
      };
    });
  }
  if (polar && (labels.length < 3 || labels.length > 32))
    throw Error(
      "雷达图需 3 至 32 条轴。可切换轴向、选择更多指标或调整行区间。",
    );
  if (polar && series.length > 8)
    throw Error("雷达图最多叠加 8 个系列，请缩小行区间或切换轴向。");
  if (polar && series.some((s) => s.display.some((n) => n < 0)))
    throw Error("半径不能为负数，可选择按指标归一化。");
  if (type === "line" && records.length < 2)
    throw Error("折线图至少需要两行数据。");
  const maximum = polar ? Math.max(...series.flatMap((s) => s.display)) : 0;
  const f = {
    type,
    title: opt.title.trim() || formats[type],
    records,
    series,
    originalSeries,
    labels,
    polar,
    orientation,
    scale,
    sort,
    unique,
    first: first + 1,
    last: until,
    columns: data.columns.map((k) => label(data, k)),
    rawColumns: data.columns,
    xTitle: label(data, x),
    numericX: data.numeric.includes(x),
    x,
    zTitle: z ? label(data, z) : "",
    zValues: is3 ? records.map((r) => Number(r[z])) : [],
    bound: scale === "unit" ? 1 : maximum || 1,
  };
  f.caption = caption(f);
  return f;
}

const vectors = (radii, count, z) => {
  const theta = radii.map((_, i) => Math.PI * 0.5 - (2 * Math.PI * i) / count);
  return {
    x: radii.map((v, i) => v * Math.cos(theta[i])),
    y: radii.map((v, i) => v * Math.sin(theta[i])),
    z: radii.map(() => z),
  };
};

function layered(f) {
  const traces = [],
    n = f.labels.length;
  const frame = (xyz, width = 1) =>
    traces.push({
      type: "scatter3d",
      mode: "lines",
      ...xyz,
      hoverinfo: "skip",
      showlegend: false,
      line: { width, color: "#cbdcd8" },
    });
  const r = Array(n + 1).fill(f.bound);
  for (const z of [0, ...(f.series.length > 1 ? [f.series.length - 1] : [])]) {
    for (const scale of [0.25, 0.5, 0.75, 1])
      frame(
        vectors(
          r.map((v) => v * scale),
          n,
          z,
        ),
      );
    for (let i = 0; i < n; i++) {
      const pt = vectors(r, n, z);
      frame({ x: [0, pt.x[i]], y: [0, pt.y[i]], z: [z, z] });
    }
  }
  if (f.series.length > 1) {
    const outer = vectors(r, n, 0);
    for (let i = 0; i < n; i++)
      frame({
        x: [outer.x[i], outer.x[i]],
        y: [outer.y[i], outer.y[i]],
        z: [0, f.series.length - 1],
      });
  }
  const annotations = vectors(Array(n).fill(f.bound * 1.21), n, 0);
  // Keep far labels on the upper rim, so the nearer curves do not cover them at reset.
  annotations.z = annotations.x.map((x, i) =>
    x * 1.2 - annotations.y[i] * 1.5 < 0 ? f.series.length - 1 : 0,
  );
  traces.push({
    type: "scatter3d",
    ...annotations,
    mode: "text",
    text: f.labels.map((k) => safe(short(k, 13))),
    textfont: { size: 12, color: "#24454a" },
    showlegend: false,
    hoverinfo: "skip",
  });
  for (const [i, s] of f.series.entries()) {
    const xyz = vectors(close(s.display), n, i);
    traces.push({
      type: "scatter3d",
      ...xyz,
      name: safe(s.name),
      mode: "lines+markers",
      showlegend: true,
      marker: { size: 4, color: colors[i] },
      line: { width: 6, color: colors[i] },
      text: close(f.labels.map((v, k) => safe(v) + " · " + fmt(s.values[k]))),
      hovertemplate: "%{text}<extra>" + safe(s.name) + "</extra>",
    });
  }
  return traces;
}

export function plot(f) {
  const series = f.series;
  const layout = {
    autosize: true,
    barmode: "group",
    bargap: 0.27,
    showlegend: series.length > 1,
    hovermode: f.type === "line" ? "x unified" : "closest",
    paper_bgcolor: "white",
    plot_bgcolor: "white",
    margin: { l: 65, r: 24, t: 75, b: 73 },
    font: {
      family: "Segoe UI, Microsoft YaHei, sans-serif",
      size: 13,
      color: "#34545a",
    },
    title: {
      text: safe(short(f.title, 62)),
      x: 0.03,
      xanchor: "left",
      font: { size: 17, color: "#173b43" },
    },
    legend: { orientation: "h", x: 0.5, xanchor: "center", y: -0.19 },
    xaxis: {
      title: { text: safe(f.xTitle), standoff: 13 },
      automargin: true,
      showgrid: false,
      zeroline: false,
      tickfont: { size: 12 },
    },
    yaxis: {
      title: {
        text: series.length === 1 ? safe(series[0].name) : "",
        standoff: 12,
      },
      automargin: true,
      gridcolor: "#e3ebe9",
      zerolinecolor: "#95aea8",
      rangemode: f.type === "bar" ? "tozero" : "normal",
    },
  };
  const type = f.type;
  const zaxis = { title: { text: safe(f.zTitle) }, gridcolor: "#e3ebe9" };
  if (type === "radar3d") {
    const range = [-f.bound * 1.29, f.bound * 1.29];
    const axis = {
      range,
      showgrid: false,
      showticklabels: false,
      showbackground: false,
      zeroline: false,
      title: { text: "" },
    };
    layout.scene = {
      xaxis: axis,
      yaxis: { ...axis },
      zaxis: { ...axis, range: [-0.25, Math.max(0.5, series.length - 0.5)] },
      aspectmode: "manual",
      aspectratio: {
        x: 2.0,
        y: 2.0,
        z: Math.max(0.4, Math.min(1.5, series.length * 0.45)),
      },
      camera: {
        eye: { x: 1.2, y: -1.5, z: 1.45 },
        projection: { type: "orthographic" },
      },
    };
    layout.margin = { l: 0, r: 0, t: 42, b: 40 };
    layout.legend.y = -0.035;
    return { traces: layered(f), layout };
  }
  if (type === "radar") {
    layout.polar = {
      radialaxis: { range: [0, f.bound], gridcolor: "#dbe5e4" },
      angularaxis: {
        rotation: 90,
        direction: "clockwise",
        gridcolor: "#dbe5e4",
      },
    };
    layout.margin = { l: 73, r: 73, t: 82, b: 85 };
    return {
      traces: series.map((s, i) => ({
        type: "scatterpolar",
        name: safe(s.name),
        theta: close(f.labels.map(safe)),
        r: close(s.display),
        mode: "lines+markers",
        line: { color: colors[i], width: 2.2 },
        marker: { size: 5 },
        customdata: close(s.values),
        hovertemplate:
          "%{theta} · %{customdata}<extra>" + safe(s.name) + "</extra>",
      })),
      layout,
    };
  }
  if (type === "scatter3d") {
    layout.scene = {
      xaxis: { title: { text: safe(f.xTitle) } },
      yaxis: { title: { text: safe(series[0].name) } },
      zaxis,
    };
    layout.margin = { l: 10, r: 10, t: 55, b: 32 };
    return {
      traces: [
        {
          type: "scatter3d",
          mode: "markers",
          x: f.labels.map(Number),
          y: series[0].values,
          z: f.zValues,
          name: safe(series[0].name),
          marker: {
            size: 6,
            color: f.zValues,
            colorscale: [
              [0, "#185b50"],
              [0.42, "#269079"],
              [1, "#d59b51"],
            ],
            opacity: 0.9,
          },
        },
      ],
      layout,
    };
  }
  const scatter = type === "scatter";
  layout.xaxis.type = scatter ? "linear" : "category";
  if (!scatter && f.labels.length > 16)
    layout.xaxis.dtick = Math.ceil(f.labels.length / 12);
  return {
    traces: series.map((s, i) => ({
      type: type === "bar" ? "bar" : "scatter",
      name: safe(s.name),
      x: scatter
        ? f.labels.map(Number)
        : f.labels.map((k) => safe(short(k, 50))),
      y: s.values,
      mode: scatter
        ? "markers"
        : f.records.length > 100
          ? "lines"
          : "lines+markers",
      line: { width: 2.4, color: colors[i] },
      marker: {
        size: scatter ? 7 : 5.2,
        color: colors[i],
        opacity: scatter ? 0.82 : 1,
      },
      hovertemplate: "%{y:.6g}<extra>" + safe(s.name) + "</extra>",
    })),
    layout,
  };
}
