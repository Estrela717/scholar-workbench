import { useState, useEffect, useRef } from "react";
import { ChartColumn, Download, X, Check, ScanLine } from "lucide-react";
import { api, saveFile } from "./client";
import {
  initialTable,
  validRow,
  selectedTable,
  proofRecord,
  scalar,
} from "./table-data";
import "./table-proof.css";

const getRows = (rows, x, ys) =>
  rows.flatMap((r, i) => (validRow(r, x, ys) ? [i] : []));

function Inspect({ table, url, focus }) {
  const [n, j] = focus;
  const area = table.cell_boxes?.[n]?.[j];
  const [l, t, r, b] = table.bbox;
  const x = Math.max(0, l - 5),
    y = Math.max(0, t - 5);
  const w = r + 5 - x,
    h = b + 5 - y;
  return (
    <div className="tp-photo">
      <svg
        role="img"
        aria-label="PDF 原表和当前单元格位置"
        viewBox={[x, y, w, h].join(" ")}
      >
        <image
          href={url}
          x={x}
          y={y}
          width={w}
          height={h}
          preserveAspectRatio="none"
        />
        {area && (
          <rect
            x={area[0] - 1}
            y={area[1] - 0.8}
            width={area[2] - area[0] + 2}
            height={area[3] - area[1] + 1.6}
            rx=".8"
            stroke="#c77006"
            fill="#f7c538"
            fillOpacity=".38"
            strokeWidth="1"
          />
        )}
      </svg>
      <a href={url} rel="noreferrer" target="_blank">
        <ScanLine size={13} />
        放大原图
      </a>
    </div>
  );
}

export function TableProof({ table, doc, page, index, url, onClose, onWrite }) {
  const dialog = useRef(null);
  const initial = useRef(initialTable(table)).current;
  const [rows, setRows] = useState(initial.rows),
    [names, label] = useState(initial.names),
    [x, pickX] = useState(0),
    [ys, pickY] = useState(initial.ys),
    [chosen, choose] = useState(() => getRows(initial.rows, 0, initial.ys)),
    [checked, confirm] = useState(false),
    [focus, select] = useState([chosen[0] || 0, ys[0] || 0]),
    [busy, start] = useState(false),
    [error, fail] = useState("");
  useEffect(() => {
    const el = dialog.current;
    el.showModal();
    return () => el.close();
  }, []);
  function reset() {
    confirm(false);
    fail("");
  }
  const indices = [...chosen].sort((a, b) => a - b);
  const title =
    "第 " +
    page +
    " 页 · " +
    (table.printed_number
      ? "表 " + table.printed_number
      : "本页第 " + (index + 1) + " 个表格");
  const selected = (() => {
    try {
      return selectedTable(rows, names, indices, x, ys);
    } catch (e) {
      return { problem: e.message };
    }
  })();
  const allowed = checked && !selected.problem && !busy;
  async function submit(download = false) {
    if (!allowed) return;
    const log = proofRecord({
      table,
      doc,
      page,
      index,
      names,
      rows,
      indices,
      x,
      ys,
      selected,
    });
    if (download) {
      saveFile(
        "table-" + page + "-" + (index + 1) + "-proof.json",
        JSON.stringify(log, null, 2),
        "application/json",
      );
      return;
    }
    start(true);
    try {
      const body = new FormData();
      body.append(
        "file",
        new File([selected.csv], "table.csv", { type: "text/csv" }),
      );
      const data = await api("/csv", { method: "POST", body });
      if (!data.columns.slice(1).every((k) => data.numeric.includes(k)))
        throw Error("存在不可绘制的指标，请先修正。");
      if (dialog.current?.open)
        onWrite({ kind: "chart", transfer: { data, log, title } });
    } catch (e) {
      fail(e.message);
      start(false);
    }
  }
  function changeColumns(key, metrics) {
    reset();
    pickX(key);
    pickY(metrics);
    choose(getRows(rows, key, metrics));
  }
  const hasChanges =
    rows.some((row, n) => row.some((v, j) => v !== initial.rows[n][j])) ||
    names.some((v, j) => v !== initial.names[j]);
  function close() {
    if (!hasChanges || window.confirm("关闭后不保存本次修订。确定返回阅读吗？"))
      onClose();
  }
  function toggleRow(i) {
    reset();
    choose(chosen.includes(i) ? chosen.filter((n) => n !== i) : [...chosen, i]);
  }
  return (
    <dialog
      ref={dialog}
      className="tp-dialog"
      aria-label="核对表格并绘图"
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
    >
      <header>
        <div>
          <h2>核对表格并绘图</h2>
          <small>
            {title} · {doc.title}
          </small>
        </div>
        <button aria-label="关闭校对" className="icon-btn" onClick={close}>
          <X size={19} />
        </button>
      </header>
      <div className="tp-content">
        <section className="tp-preview">
          <Inspect table={table} url={url} focus={focus} />
          <div className="tp-notes">
            <strong>
              原表第 {focus[0] + 1} 行 · 第 {focus[1] + 1} 列
            </strong>
            <p>
              识别值 <b>{table.rows[focus[0]][focus[1]] || "空白"}</b>
            </p>
            <p>
              选中单元格可在原图核对位置。表头和数值可编辑，修订仅用于本次绘图。
            </p>
            <small>
              橙色标记的内容可能有误。合并单元格、指数与单位请逐项检查。
            </small>
          </div>
        </section>
        <div className="tp-tools">
          <label>
            类别列
            <select
              value={x}
              onChange={(e) => {
                const k = +e.target.value;
                changeColumns(
                  k,
                  ys.filter((i) => i !== k),
                );
              }}
            >
              {names.map((s, j) => (
                <option key={j} value={j}>
                  第 {j + 1} 列 {s.slice(0, 25)}
                </option>
              ))}
            </select>
          </label>
          <span>勾选列名旁的指标，换列后自动重选有效行</span>
          <button
            className="text-button"
            onClick={() => {
              reset();
              choose(getRows(rows, x, ys));
            }}
          >
            重选完整行
          </button>
          <button
            className="text-button"
            onClick={() => {
              reset();
              choose([]);
            }}
          >
            清空选择
          </button>
        </div>
        <div className="tp-grid">
          <table>
            <thead>
              <tr>
                <th>绘制</th>
                {names.map((s, j) => (
                  <th key={j}>
                    {j === x ? (
                      <span>类别</span>
                    ) : (
                      <input
                        type="checkbox"
                        aria-label={"指标列 " + (j + 1)}
                        checked={ys.includes(j)}
                        onChange={() =>
                          changeColumns(
                            x,
                            ys.includes(j)
                              ? ys.filter((i) => i !== j)
                              : [...ys, j].sort((a, b) => a - b),
                          )
                        }
                      />
                    )}
                    <input
                      type="text"
                      aria-label={"列名 " + (j + 1)}
                      value={s}
                      maxLength={90}
                      onChange={(e) => {
                        reset();
                        label(
                          names.map((v, i) => (i === j ? e.target.value : v)),
                        );
                      }}
                    />
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, n) => (
                <tr key={n} className={chosen.includes(n) ? "included" : ""}>
                  <td>
                    <label>
                      <input
                        type="checkbox"
                        checked={chosen.includes(n)}
                        aria-label={"绘制第 " + (n + 1) + " 行"}
                        onChange={() => toggleRow(n)}
                      />
                      {n + 1}
                    </label>
                  </td>
                  {row.map((v, j) => {
                    const warn =
                      table.uncertain_cells?.[n]?.[j] ||
                      (chosen.includes(n) && ys.includes(j) && !scalar(v));
                    return (
                      <td
                        key={j}
                        className={
                          v !== initial.rows[n][j]
                            ? "corrected"
                            : warn
                              ? "doubt"
                              : ""
                        }
                      >
                        <input
                          type="text"
                          spellCheck={false}
                          maxLength={200}
                          aria-label={
                            "第 " + (n + 1) + " 行第 " + (j + 1) + " 列"
                          }
                          value={v}
                          title={v}
                          onFocus={() => select([n, j])}
                          onChange={(e) => {
                            reset();
                            setRows(
                              rows.map((r, k) =>
                                k === n
                                  ? r.map((c, i) =>
                                      j === i ? e.target.value : c,
                                    )
                                  : r,
                              ),
                            );
                          }}
                        />
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
      <footer>
        <div>
          <b>
            选中 {indices.length} / {rows.length} 行 · {ys.length} 个指标
          </b>
          {error || selected.problem ? (
            <p role="status">{error || selected.problem}</p>
          ) : (
            <label>
              <input
                type="checkbox"
                disabled={busy}
                checked={checked}
                onChange={(e) => confirm(e.target.checked)}
              />
              已核对选中行、单位与列名
            </label>
          )}
        </div>
        <button
          className="button secondary small"
          disabled={!allowed}
          onClick={() => submit(true)}
        >
          <Download size={14} />
          导出校对记录
        </button>
        <button
          className="button primary small"
          disabled={!allowed}
          onClick={() => submit()}
        >
          {busy ? <Check size={14} /> : <ChartColumn size={15} />}带入绘图
        </button>
      </footer>
    </dialog>
  );
}
