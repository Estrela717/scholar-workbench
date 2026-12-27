import React, { useState } from "react";
import { ArrowUpRight, Check, TriangleAlert } from "lucide-react";
import "./score-evidence.css";

const reviewLabel = {
  agrees: "模型复读一致",
  disagrees: "模型复读有分歧，请核对原表",
  skipped: "本次未调用模型复读",
  unavailable: "模型暂不可用，已保留原文读数",
  invalid: "模型输出格式异常，已保留原文读数",
};

function coordinates(box, region) {
  const [x, y, right, bottom] = region;
  return {
    left: ((box[0] - x) / (right - x)) * 100 + "%",
    top: ((box[1] - y) / (bottom - y)) * 100 + "%",
    width: ((box[2] - box[0]) / (right - x)) * 100 + "%",
    height: ((box[3] - box[1]) / (bottom - y)) * 100 + "%",
  };
}

function OriginalTable({ cell, open, archived }) {
  const [failed, setFailed] = useState(false);
  if (archived || failed || !cell.region_bbox)
    return (
      <p className="score-unavailable">
        {archived
          ? "当前文献已经变更，仅显示存档的引文。"
          : "暂时无法预览原表，可通过引文回查原页。"}
      </p>
    );
  const [, top, , bottom] = cell.region_bbox;
  // Exclude the cropped tail of the preceding line while preserving all grid coordinates.
  const clipTop = (100 * Math.max(0, cell.bbox[1] - top - 1)) / (bottom - top);
  const clipBottom =
    (100 * Math.max(0, bottom - cell.bbox[3] - 1)) / (bottom - top);
  return (
    <button
      type="button"
      className="score-original"
      onClick={open}
      title="打开原文页面"
      aria-label={"打开第 " + cell.page + " 页表 " + cell.table + " 的原文"}
    >
      <img
        style={{ clipPath: "inset(" + clipTop + "% 0 " + clipBottom + "% 0)" }}
        alt={
          "表 " +
          cell.table +
          "，已标出 " +
          cell.name +
          " 行、" +
          cell.headers.join(" 与 ") +
          " 表头和数值 " +
          cell.value
        }
        src={
          "/api/documents/" +
          encodeURIComponent(cell.doc_id) +
          "/pages/" +
          cell.page +
          "/region/tables/" +
          cell.index
        }
        onError={() => setFailed(true)}
      />
      {cell.boxes.map((box, i) => (
        <span
          className={i === 0 ? "score-focus" : "score-mark"}
          key={i}
          style={coordinates(box, cell.region_bbox)}
        />
      ))}
    </button>
  );
}

function ScoreComparison({ cell, index, select, item, openSource }) {
  const [first, ...labels] = cell.anchor_refs || cell.refs;
  const source = item.sources[first - 1];
  const archived = cell.refs.some((n) => item.sources[n - 1]?.archived);
  const entries = [
    {
      ref: first,
      page: cell.page,
      name: "表 " + cell.table,
      value: cell.value,
    },
    ...cell.notes.map((n) => ({
      ...n,
      name: n.kind === "body" ? "正文" : "摘要",
    })),
  ];
  const rowLabel = [cell.name, ...cell.headers];
  return (
    <section
      className="score-comparison"
      aria-label={"原表核验 " + cell.name + " " + cell.headers.join(" ")}
    >
      <div className="score-filename">{cell.filename}</div>
      <div className="score-heading">
        <div>
          {rowLabel.map((label, i) => (
            <React.Fragment key={i}>
              {i > 0 && <span aria-hidden="true"> / </span>}
              <button
                type="button"
                onClick={() => select((labels[i] || first) - 1)}
                aria-pressed={index + 1 === (labels[i] || first)}
              >
                {label} <small>[{labels[i] || first}]</small>
              </button>
            </React.Fragment>
          ))}
        </div>
        {cell.notes.length > 0 &&
          (cell.conflict ? (
            <strong className="score-warning">
              <TriangleAlert size={14} />
              数值不一致
            </strong>
          ) : (
            <strong>
              <Check size={14} />
              数值一致
            </strong>
          ))}
      </div>
      <div className="score-readings">
        {entries.map((n, i) => (
          <button
            type="button"
            key={i}
            aria-pressed={index + 1 === n.ref}
            onClick={() => select(n.ref - 1)}
          >
            <span>
              第 {n.page} 页 · {n.name} [{n.ref}] <ArrowUpRight size={13} />
            </span>
            <b>{n.value}</b>
            {n.unspecified && <small>原句未注明模型规模</small>}
          </button>
        ))}
      </div>
      <OriginalTable {...{ cell, archived }} open={() => openSource(source)} />
      <div className="score-foot">
        <span>
          第 {cell.page} 页 · 表 {cell.table} · 网格第 {cell.row} 行第{" "}
          {cell.column} 列
        </span>
        {!archived && (
          <button type="button" onClick={() => openSource(source)}>
            查看原页 <ArrowUpRight size={13} />
          </button>
        )}
      </div>
      {cell.mode?.startsWith("ocr") && (
        <p className="score-unavailable">
          扫描页识别结果，请对照原图检查小数点与行列位置。
        </p>
      )}
    </section>
  );
}

export function ScoreEvidence({ item, index, select, openSource }) {
  const evidence = item.table_evidence;
  if (!evidence?.cells?.length) return null;
  const state = item.audit?.model_review?.state;
  return (
    <div className="score-evidence">
      {evidence.cells.map((cell, i) => (
        <ScoreComparison
          key={item.run_id + "-" + i}
          {...{ item, cell, index, select, openSource }}
        />
      ))}
      <div className="score-status">
        表格数字按原页坐标提取{state && <span> · {reviewLabel[state]}</span>}
      </div>
      {evidence.issues.map((issue, i) => (
        <p className="score-unavailable" key={i}>
          {issue}
        </p>
      ))}
    </div>
  );
}
