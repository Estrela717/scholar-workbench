import { colors, fmt } from "./figures.js";

const atom = (v) =>
  String(v)
    .replace(/[<>{}"[\]()\x60;$\\%#\r\n]/g, " ")
    .replace(/,+/g, "，")
    .trim()
    .slice(0, 72) || "value";
const tex = (v) =>
  String(v)
    .replace(/[\r\n\t]/g, " ")
    .replace(
      /[\\#$%&_{}~^]/g,
      (x) =>
        ({
          "\\": "\\textbackslash{}",
          "~": "\\textasciitilde{}",
          "^": "\\textasciicircum{}",
        })[x] || "\\" + x,
    );
const compact = (s, length) =>
  s.length <= length ? s : s.slice(0, length - 1) + "…";
const num = (x) => Number(x.toFixed(5));
const at = (x, y) => "(" + num(x) + "," + num(y) + ")";
const color = (i) => "s" + String.fromCharCode(65 + i);
const safeCodeJSON = (val) =>
  JSON.stringify(JSON.stringify(val))
    .replace(/\u2028/g, "\\u2028")
    .replace(/\u2029/g, "\\u2029");

export function mermaid(f) {
  const lines = [];
  const values = (s) =>
    s.display
      .map((v) =>
        /e/i.test(String(v))
          ? v.toLocaleString("en-US", {
              maximumFractionDigits: 17,
              useGrouping: false,
            })
          : v,
      )
      .join(", ");
  const title = '    title "' + atom(f.title) + '"';
  if (f.polar) {
    lines.push("radar-beta", "    title " + atom(f.title));
    lines.push(
      "    axis " +
        f.labels
          .map((name, i) => "a" + i + '["' + atom(name) + '"]')
          .join(", "),
    );
    f.series.forEach((s, i) =>
      lines.push(
        "    curve s" + i + '["' + atom(s.name) + '"]{' + values(s) + "}",
      ),
    );
  } else {
    if (!f.series.length) return "";
    const bar = f.type === "bar" || f.type === "table";
    lines.push(
      "xychart",
      title,
      '    x-axis ["' + f.labels.map((k) => atom(k)).join('", "') + '"]',
    );
    const range = f.series.flatMap((s) => s.values);
    const floor = Math.min(0, ...range),
      ceil = Math.max(0, ...range);
    let yAxis =
      f.series.length === 1 ? ' "' + atom(f.series[0].name) + '"' : "";
    if (
      bar &&
      ceil > floor &&
      [floor, ceil].every((n) => !/[eE]/.test(String(n)))
    )
      yAxis += " " + floor + " --> " + ceil;
    if (yAxis) lines.push("    y-axis" + yAxis);
    // Multiple bars at the same category overlap in Mermaid. Overlay lines after the first bar.
    f.series.forEach((s, i) => {
      lines.push("    %% " + (i + 1) + " " + atom(s.name));
      lines.push(
        "    " + (bar && i === 0 ? "bar" : "line") + " [" + values(s) + "]",
      );
    });
  }
  return lines.join("\n") + "\n";
}

function frameTikz(f, lines) {
  const scatter = f.type.startsWith("scatter");
  const values = f.series.flatMap((s) => s.values);
  const lo = Math.min(...values, 0),
    hi = Math.max(...values, 0);
  const step = hi - lo || 1;
  const y = (v) => 5.25 * ((v - lo) / step);
  const n = f.labels.length;
  const x0 = Math.min(...f.labels.map(Number)),
    x1 = Math.max(...f.labels.map(Number));
  const x = (i) =>
    scatter
      ? 0.3 + (11.4 * (Number(f.labels[i]) - x0)) / (x1 - x0 || 1)
      : (12 * (i + 0.5)) / n;
  for (let i = 0; i <= 5; i++) {
    const yc = i * 1.05;
    lines.push(
      "\\draw[black!12] " + at(0, yc) + " -- " + at(12, yc) + ";",
      "\\node[left] at " + at(0, yc) + " {" + fmt(lo + (i * step) / 5) + "};",
    );
  }
  lines.push("\\draw[black!50] " + at(0, y(0)) + " -- " + at(12, y(0)) + ";");
  if (scatter) {
    for (let i = 0; i <= 5; i++)
      lines.push(
        "\\node[below] at " +
          at(0.3 + (i * 11.4) / 5, 0) +
          " {" +
          fmt(x0 + (i * (x1 - x0)) / 5) +
          "};",
      );
  } else {
    const delta = Math.max(1, Math.ceil(n / 14));
    for (let i = 0; i < n; i += delta)
      lines.push(
        "\\node[rotate=38,anchor=east] at " +
          at(x(i), -0.1) +
          " {" +
          tex(compact(f.labels[i], 12)) +
          "};",
      );
  }
  lines.push("\\node at (6,-1.6) {" + tex(f.xTitle) + "};");
  f.series.forEach((s, j) => {
    if (f.type === "bar") {
      const width = ((12 / n) * 0.78) / f.series.length;
      s.values.forEach((v, i) => {
        const a = x(i) + width * (j - f.series.length / 2);
        lines.push(
          "\\fill[" +
            color(j) +
            "] " +
            at(a, y(0)) +
            " rectangle " +
            at(a + width * 0.93, y(v)) +
            ";",
        );
      });
    } else {
      const points = s.values.map((v, i) => at(x(i), y(v)));
      if (!scatter)
        lines.push(
          "\\draw[" + color(j) + ",thick] " + points.join(" -- ") + ";",
        );
      if (scatter || n < 90)
        points.forEach((pt) =>
          lines.push(
            "\\fill[" + color(j) + "] " + pt + " circle[radius=1.4pt];",
          ),
        );
    }
  });
}

export function tikz(f) {
  const table = f.type === "table";
  const lines = [
    "% XeLaTeX. The diagram is built directly from the selected CSV rows.",
    "\\documentclass[tikz,border=8pt]{standalone}",
    "\\usepackage{xeCJK}",
    "\\IfFontExistsTF{Microsoft YaHei}{\\setCJKmainfont{Microsoft YaHei}}{\\IfFontExistsTF{Noto Sans CJK SC}{\\setCJKmainfont{Noto Sans CJK SC}}{\\setCJKmainfont{FandolHei-Regular}}}",
    "\\begin{document}",
  ];
  if (table) {
    lines.push(
      "\\begin{tikzpicture}",
      "\\node[inner sep=0] {\\begin{tabular}{" +
        "l".repeat(f.columns.length) +
        "}",
      "\\hline",
      f.columns.map(tex).join(" & ") + " \\\\",
      "\\hline",
    );
    f.records.forEach((r) =>
      lines.push(f.rawColumns.map((c) => tex(r[c])).join(" & ") + " \\\\"),
    );
    lines.push(
      "\\hline",
      "\\end{tabular}};",
      "\\end{tikzpicture}",
      "\\end{document}",
    );
    return lines.join("\n");
  }
  lines.push("\\begin{tikzpicture}[font=\\small]");
  f.series.forEach((s, i) =>
    lines.push(
      "\\definecolor{" + color(i) + "}{HTML}{" + colors[i].slice(1) + "}",
    ),
  );
  let titleY = 6.3,
    legendY = -2.35;
  if (f.polar) {
    const layered = f.type === "radar3d";
    const n = f.labels.length;
    const level = (i) => (layered ? i * 1.18 : 0);
    const ring = (i, r = 1, z = 0) => {
      const a = Math.PI / 2 - (i * 2 * Math.PI) / n;
      return at(
        5.6 + 4.5 * r * Math.cos(a),
        level(z) + (layered ? 1.8 : 4.5) * r * Math.sin(a),
      );
    };
    const polygon = (z, scale) =>
      f.labels.map((_, i) => ring(i, scale, z)).join(" -- ") + " -- cycle;";
    const top = f.series.length - 1;
    for (const z of layered && top ? [0, top] : [0]) {
      for (const scale of [0.25, 0.5, 0.75, 1])
        lines.push("\\draw[black!14] " + polygon(z, scale));
      f.labels.forEach((s, i) =>
        lines.push(
          "\\draw[black!12] " + ring(i, 0, z) + " -- " + ring(i, 1, z) + ";",
        ),
      );
    }
    f.labels.forEach((s, i) => {
      if (layered)
        lines.push(
          "\\draw[black!18] " + ring(i) + " -- " + ring(i, 1, top) + ";",
        );
      lines.push(
        "\\node[font=\\scriptsize] at " +
          ring(i, 1.19) +
          " {" +
          tex(compact(s, 14)) +
          "};",
      );
    });
    f.series.forEach((s, z) => {
      const points = s.display.map((v, i) => ring(i, v / f.bound, z));
      lines.push(
        "\\draw[" +
          color(z) +
          ",very thick] " +
          points.join(" -- ") +
          " -- cycle;",
      );
      points.forEach((pt) =>
        lines.push("\\fill[" + color(z) + "] " + pt + " circle[radius=1.4pt];"),
      );
    });
    titleY = level(top) + (layered ? 2.9 : 6.4);
    legendY = layered ? -3.1 : -6.1;
    lines.push(
      "\\node[font=\\scriptsize] at " +
        at(5.6, legendY + 0.43) +
        " {" +
        (f.scale === "unit" ? "Normalized radius" : "Radius") +
        " 0 -- " +
        fmt(f.bound) +
        "};",
    );
  } else if (f.type === "scatter3d") {
    const norm = (vs) => {
      const lo = Math.min(...vs),
        hi = Math.max(...vs);
      return vs.map((v) => (v - lo) / (hi - lo || 1));
    };
    const a = norm(f.labels.map(Number)),
      b = norm(f.series[0].values),
      c = norm(f.zValues);
    lines.push(
      "\\draw[->] (0,0) -- (9,0) node[right]{" + tex(f.xTitle) + "};",
      "\\draw[->] (0,0) -- (2,1.5) node[right]{" + tex(f.series[0].name) + "};",
      "\\draw[->] (0,0) -- (0,4.5) node[above]{" + tex(f.zTitle) + "};",
    );
    a.forEach((v, i) =>
      lines.push(
        "\\fill[sA] " +
          at(v * 9 + b[i] * 2, b[i] * 1.5 + c[i] * 4.5) +
          " circle[radius=1.55pt];",
      ),
    );
    titleY = 7;
    legendY = -0.65;
    lines.push(
      "\\node at (5,-.28) {Each axis scaled to [0,1] for projection};",
    );
  } else frameTikz(f, lines);
  lines.push(
    "\\node[font=\\bfseries] at " +
      at(5.8, titleY) +
      " {" +
      tex(f.title) +
      "};",
  );
  f.series.forEach((s, i) =>
    lines.push(
      "\\node[" +
        color(i) +
        "] at " +
        at(1.6 + (i % 3) * 4.15, legendY - Math.floor(i / 3) * 0.58) +
        " {" +
        tex(compact(s.name, 19)) +
        "};",
    ),
  );
  lines.push("\\end{tikzpicture}", "\\end{document}");
  return lines.join("\n") + "\n";
}

export function pythonFigure(f) {
  const geometry = {
    labels: f.labels,
    series: f.series.map((s, i) => ({
      name: s.name,
      values: s.display,
      color: colors[i],
    })),
    kind: f.type,
    title: f.title,
    x: f.xTitle,
    z: f.zTitle,
    zValues: f.zValues,
    bound: f.bound,
    scale: f.scale,
    columns: f.columns,
    data:
      f.type === "table"
        ? f.records.map((row) => f.rawColumns.map((k) => row[k]))
        : [],
  };
  return (
    `# Python 3 + matplotlib. All selected values are embedded as data.
# Run in a writable directory to create figure.pdf and figure.png.
import json
import math
import matplotlib.pyplot as plt

d = json.loads(` +
    safeCodeJSON(geometry) +
    `)
plt.rcParams.update({"font.sans-serif":["Noto Sans CJK SC","Microsoft YaHei","SimHei","DejaVu Sans"],
                     "axes.unicode_minus":False, "pdf.fonttype":42, "text.parse_math":False})
labels, series, kind = d["labels"], d["series"], d["kind"]
n = len(labels)
fig = plt.figure(figsize=(9, 6.7), layout="constrained")
if kind == "table":
    ax = fig.add_subplot()
    ax.axis("off")
    fig.set_size_inches(max(7, len(d["columns"])*2), min(115, max(2, .31*(n+4))))
    tbl = ax.table(cellText=d["data"], colLabels=d["columns"], loc="center", cellLoc="center")
    tbl.auto_set_font_size(False)
    tbl.set_fontsize(9)
    tbl.scale(1, 1.45)
    for (row, col), cell in tbl.get_celld().items():
        cell.set_edgecolor("#dce7e5")
        cell.set_facecolor("#dcefe6" if not row else "#f6f9f8" if row % 2 else "white")
elif kind.startswith("radar"):
    stack = kind == "radar3d"
    ax = fig.add_subplot(projection="3d" if stack else "polar")
    angles = [2*math.pi*i/n for i in range(n+1)]
    if stack:
        def circle(rad, z, **kwargs):
            ax.plot([r*math.sin(t) for t,r in zip(angles,rad)],
                    [r*math.cos(t) for t,r in zip(angles,rad)], zs=z, **kwargs)
        for z in sorted({0, len(series)-1}):
            for step in (.25, .5, .75, 1):
                circle([step*d["bound"]]*(n+1), z, color="#bfcfcd", lw=.65)
        for label, t in zip(labels, angles):
            x,y=d["bound"]*math.sin(t),d["bound"]*math.cos(t)
            ax.plot([x,x],[y,y],[0,len(series)-1],color="#cbd8d5",lw=.6)
            ax.text(x*1.13,y*1.13,0,label,ha="center",fontsize=8)
        ax.view_init(elev=33,azim=-56)
        ax.set_axis_off()
    else:
        ax.set_theta_zero_location("N")
        ax.set_theta_direction(-1)
        ax.set_xticks(angles[:-1], labels)
        ax.set_ylim(0,d["bound"])
    for i,s in enumerate(series):
        v=s["values"]+[s["values"][0]]
        options=dict(label=s["name"],color=s["color"],lw=2,marker="o",ms=3.8)
        if stack:
            circle(v,i,**options)
        else:
            ax.plot(angles,v,**options)
    fig.text(.02,.02,"Radius 0 – "+str(d["bound"])+(" (normalized)" if d["scale"]=="unit" else ""),fontsize=9)
elif kind=="scatter3d":
    ax = fig.add_subplot(projection="3d")
    ax.scatter(list(map(float, labels)), series[0]["values"], d["zValues"], c=d["zValues"], cmap="viridis")
    ax.set(xlabel=d["x"], ylabel=series[0]["name"], zlabel=d["z"])
else:
    ax = fig.add_subplot()
    for i,s in enumerate(series):
        kw=dict(label=s["name"],color=s["color"])
        if kind=="bar":
            w=.78/len(series)
            ax.bar([j+w*(i-(len(series)-1)*.5) for j in range(n)],s["values"],width=w*.96,**kw)
        elif kind=="scatter":
            ax.scatter(list(map(float,labels)),s["values"],s=30,alpha=.78,**kw)
        else:
            ax.plot(range(n),s["values"],lw=2,marker="o" if n<75 else None,ms=4,**kw)
    if kind!="scatter":
        k=max(1,math.ceil(n/15))
        ax.set_xticks(range(0,n,k),labels[::k],rotation=30,ha="right")
    ax.set_xlabel(d["x"])
    ax.spines[["top","right"]].set_visible(False)
    ax.grid(axis="y",alpha=.22)
    ax.set_axisbelow(True)
if kind not in ("table","scatter3d"):
    ax.legend(frameon=False,loc="upper center",bbox_to_anchor=(.5,-.18),ncols=min(4,len(series)))
ax.set_title(d["title"],loc="left",pad=19)
fig.savefig("figure.pdf",bbox_inches="tight")
fig.savefig("figure.png",dpi=220,bbox_inches="tight")
plt.close(fig)
`
  );
}

export function tableCsv(f) {
  const cell = (s) => {
    let v = String(s);
    if (/^[\t\r ]*[=@+-]/.test(v) && !Number.isFinite(Number(v))) v = "'" + v;
    return '"' + v.replaceAll('"', '""') + '"';
  };
  return (
    "\ufeff" +
    [f.columns, ...f.records.map((r) => f.rawColumns.map((k) => r[k]))]
      .map((row) => row.map(cell).join(","))
      .join("\r\n") +
    "\r\n"
  );
}
