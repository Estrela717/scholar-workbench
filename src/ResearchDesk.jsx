import React, { useEffect, useRef, useState } from "react";
import {
  ArrowRight,
  BookOpen,
  Check,
  ChevronRight,
  CircleAlert,
  Clock3,
  Copy,
  Download,
  History,
  Loader2,
  Plus,
  Quote,
  ScanLine,
  Send,
  ShieldCheck,
  Square,
  Trash2,
  X,
} from "lucide-react";
import { api, brief, label, post, saveFile, streamAnswer } from "./client";
import { PaperPicker } from "./PaperPicker";
import { Calculator } from "lucide-react";
import { MeasurementPanel, priorMeasurements } from "./MeasurementPanel";
import { ClipShelf, SavePassage } from "./ClipShelf";
import reviewExamples from "./review-examples.json";
import { ScoreEvidence } from "./ScoreEvidence";
import "./proofs.css";

const states = {
  table_evidence: "表格与原文核验",
  text_evidence: "限定原文核验",
  hybrid: "混合检索",
  keyword: "关键词检索",
  keyword_fallback: "关键词回退",
  representative: "摘要选段",
  extractive: "仅有原文",
  citation_rejected: "结论已撤回",
  no_evidence: "未命中",
  insufficient: "证据不足",
  partial: "部分通过",
  bibliography: "原始书目",
  byline: "首页署名",
};
const verdicts = {
  wrong_paper: "引用错配",
  overclaim: "表述过强",
  anchored: "编号与数值已核对",
  supported: "原句匹配 · 模型支持",
  contradicted: "复核矛盾",
  invalid: "编号无效",
  mismatch: "数值不符",
  abstain: "保留意见",
  uncited: "未引用",
  uncertain: "证据不充分",
};
const actions = {
  table: "表格定位",
  rerank: "英文重排",
  measure: "测量值",
  byline: "署名",
  visual: "读图",
  caption: "图文核对",
  crossread: "对读",
  continuation: "跨页补查",
  extract: "单篇核对",
  decompose: "问题拆分",
  compare: "逐篇对照",
  plan: "任务规划",
  guard: "结果校验",
  memory: "追问",
  search: "检索",
  repair: "补查",
  graph: "图谱",
  arxiv: "外部检索",
  coverage: "覆盖检查",
  synthesize: "综合",
  review: "语义复核",
  verify: "逐句核查",
  bibliography: "参考书目",
  model: "模型服务",
};
const examples = [
  [
    "表格与正文核对",
    "请比较第 8 页表 2 和同页正文报告的 Transformer (big) 英译法 BLEU，分别给出原文依据。",
    ["1706.03762v7"],
  ],
  [
    "跨学科复算",
    "比较这两篇论文摘要给出的哈勃常数 H0 的基准测量值及其不确定度，列出数值与单位。",
    ["1807.06209v4", "2112.04510v3"],
  ],
  [
    "长书定位",
    "第 15 章图 15.7 讨论了什么？在 DCGAN 中冻结生成器，反复更新判别器后，生成器的梯度如何变化？",
    ["UnderstandingDeepLearning_02_09_26_C"],
  ],
  [
    "作者机构",
    "列出本文所有作者及机构，不能确定的单位请明确标出。",
    ["1706.03762v1"],
  ],
  [
    "实验条件",
    "Transformer 的 base 和 big 模型各用多少块 GPU、什么型号，分别训练了多久？",
    ["1706.03762v1"],
  ],
  [
    "跨文比较",
    "对照这两篇论文，BERT 继承了 Transformer 的什么编码器结构？它如何学习双向上下文？",
    ["1706.03762v1", "1810.04805"],
  ],
  [
    "模型演进",
    "对比 GPT-1、GPT-2、GPT-3 的参数量、上下文窗口长度演进与 LN 位置的调整。",
    ["gpt-1", "gpt-2", "2005.14165"],
  ],
  [
    "优化设置",
    "论文中的 Adam 优化器，β1 和 β2 分别如何设置？",
    ["1706.03762v1"],
  ],
  ["追溯书目", "请给出参考文献 [11] 的完整书目信息。", ["1706.03762v1"]],
  [
    "核查假设",
    "文中有没有报告使用 NVIDIA H100 训练时的每小时电费？",
    ["1706.03762v1"],
  ],
  ["读图核对", "图 2 的左半部分，自下而上有哪些计算步骤？", ["1706.03762v1"]],
];

function Trace({ steps, live = false }) {
  return (
    <ol className="run-trace">
      {steps.map((s, i) => {
        const running =
          live && s.status === "running" && i === steps.length - 1;
        return (
          <li className={s.status === "warning" ? "caution" : ""} key={i}>
            {running ? (
              <Loader2 size={15} className="spin" />
            ) : s.status === "warning" ? (
              <CircleAlert size={15} />
            ) : (
              <Check size={15} />
            )}
            <b>{actions[s.tool] || s.tool}</b>
            <p>{s.detail}</p>
            <time>{(s.elapsed_ms / 1000).toFixed(1)} s</time>
          </li>
        );
      })}
    </ol>
  );
}

function Inline({ text, sources, onSelect }) {
  return text.split(/(\[\d+\])/g).map((part, i) => {
    const idx = /^\[(\d+)\]$/.exec(part);
    return idx && sources[Number(idx[1]) - 1] ? (
      <button
        key={i}
        className="cite-id"
        onClick={() => onSelect(Number(idx[1]) - 1)}
        title="查看对应原文"
      >
        {idx[1]}
      </button>
    ) : (
      <React.Fragment key={i}>{part.replaceAll("**", "")}</React.Fragment>
    );
  });
}

function fullAnswer(item) {
  const lines = [item.answer || "仅检索原文"];
  for (const p of item.findings || []) lines.push("", "### " + p.title, p.text);
  if (item.visual) {
    const v = item.visual;
    lines.push(
      "",
      "### " + v.label + " · 读图线索（请人工确认）",
      "图注 [" + v.ref + "] · 图像 SHA-256 " + v.digest,
    );
    if (v.observation)
      lines.push(v.observation, "OCR 一致标签 " + v.matched.join(" / "));
    if (v.geometry)
      lines.push(
        "箭头方向核查 · " + v.geometry.direction,
        v.geometry.labels.join(" → "),
      );
  }
  return lines.join("\n");
}

const sectionNames = {
  collection: "构造方法",
  dimensions: "评价维度",
  normalization: "归一化位置",
  requirement: "能力要求",
};

function pagePairs(item) {
  const pairs = (item.audit?.section_checks || [])
    .filter((c) => c.kind === "continuation" && c.from_ref)
    .map((c) => [c.from_ref, c.ref]);
  return [...(item.audit?.page_neighbors || []), ...pairs];
}

function exportRun(item) {
  const lines = [
    "# " + item.question,
    "",
    fullAnswer(item),
    "",
    "## 证据与定位",
  ];
  item.sources.forEach((s, i) =>
    lines.push(
      "",
      "### [" + (i + 1) + "] " + label(s) + " · PDF 第 " + s.page + " 页",
      "",
      "> " + s.text.replace(/\n/g, "\n> "),
      "",
      "文件 SHA-256 " + s.sha256,
      "段落序号 " + (s.ordinal + 1) + " · PDF 坐标 " + JSON.stringify(s.bbox),
    ),
  );
  if (item.table_evidence?.cells?.length) {
    lines.push("", "## 表格读数与原页坐标", "");
    for (const cell of item.table_evidence.cells) {
      lines.push(
        "### " + cell.filename + " · 第 " + cell.page + " 页表 " + cell.table,
        "",
        "网格第 " +
          cell.row +
          " 行第 " +
          cell.column +
          " 列。" +
          cell.name +
          " / " +
          cell.headers.join(" / ") +
          " = " +
          cell.value,
        "",
      );
      [cell.value, cell.name, ...cell.headers].forEach((s, i) =>
        lines.push(
          "- " +
            s +
            " [" +
            cell.anchor_refs[i] +
            "] · PDF 坐标 " +
            JSON.stringify(cell.boxes[i]),
        ),
      );
      for (const note of cell.notes)
        lines.push(
          "- 第 " +
            note.page +
            " 页" +
            (note.kind === "body" ? "正文" : "摘要") +
            " [" +
            note.ref +
            "] " +
            note.value +
            (note.same ? "，与表中数值一致" : "，与表中数值不一致") +
            (note.unspecified ? "，未注明模型规模" : ""),
        );
      lines.push("");
    }
    if (item.audit?.model_review)
      lines.push(
        "模型复读 " +
          item.audit.model_review.model +
          " · " +
          item.audit.model_review.state,
        "输入 SHA-256 " + item.audit.model_review.input_sha256,
      );
  }
  for (const [a, b] of pagePairs(item))
    lines.push(
      "",
      "可能跨页接续的原文 [" + a + "] → [" + b + "]。请逐页核对。",
    );
  if (item.audit?.section_checks?.length) {
    lines.push(
      "",
      "## 补查段落",
      "",
      "这些位置供回看原文，只有回答中标出的编号用于支持相应结论。",
      "",
    );
    for (const [name, refs] of Object.entries(
      item.audit.version_mentions || {},
    )) {
      lines.push(
        "- " +
          name +
          (refs.length
            ? " 出现于 " + refs.map((n) => "[" + n + "]").join(" ")
            : " 在本次摘录中未找到"),
      );
    }
    for (const { kind, ref } of item.audit.section_checks) {
      if (sectionNames[kind])
        lines.push("- " + sectionNames[kind] + " [" + ref + "]");
    }
  }
  lines.push("", "## 核验情况");
  for (const c of item.claims || [])
    lines.push(
      "- " +
        verdicts[c.status] +
        " · " +
        (c.claim || c.reason) +
        (c.quote ? "\n  > " + c.quote : ""),
    );
  lines.push(
    "",
    "## 执行记录",
    "",
    ...(item.trace || []).map((t) => "- " + t.tool + " · " + t.detail),
  );
  if (item.audit)
    lines.push(
      "",
      "提示模板 " + item.audit.version + " · " + item.audit.system_sha256,
      ...(item.audit.review_sha256
        ? ["复核模板 " + item.audit.review_sha256]
        : []),
      ...(item.audit.comparison_prompts || []).map(
        (p) =>
          "第 " +
          p.pass +
          " 轮单篇提示 · 原文 " +
          p.refs.join("、") +
          " · SHA-256 " +
          p.sha256,
      ),
      ...(item.audit.withheld_parts
        ? [
            "证据不足，未作肯定回答的部分共 " +
              item.audit.withheld_parts +
              " 项",
          ]
        : []),
    );
  saveFile("知研-研究记录.md", lines.join("\n"), "text/markdown;charset=utf-8");
}

function StudyComparison({ item, select }) {
  const { columns, rows } = item.matrix;
  function missing(row, column) {
    const clue = item.findings?.find(
      (p) =>
        p.kind === "table_equivalence" &&
        p.subject &&
        [p.subject, p.subject + "-1", p.subject + "1"].some(
          (s) =>
            s.toLowerCase() === row.file.toLowerCase().replace(/\.pdf$/, ""),
        ),
    );
    const image = item.visual && item.sources[item.visual.ref - 1];
    const jump = (selector) =>
      document.querySelector(selector)?.scrollIntoView({
        block: "center",
        behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches
          ? "instant"
          : "smooth",
      });
    if (column === "模型参数量" && clue && clue.doc_id !== row.id)
      return (
        <>
          <span>所引段落无总量</span>
          <button className="matrix-hint" onClick={() => jump(".proof-read")}>
            间接线索 · {clue.value}
            <ChevronRight size={13} />
          </button>
        </>
      );
    if (column === "归一化位置" && image?.doc_id === row.id)
      return (
        <>
          <span>需核对结构图</span>
          <button className="matrix-hint" onClick={() => jump(".visual-proof")}>
            查看{item.visual.label}
            <ChevronRight size={13} />
          </button>
        </>
      );
    return <span>缺少直接证据</span>;
  }
  return (
    <div className="study-comparison">
      <div className="matrix-scroll">
        <table>
          <caption>逐篇对照 · 点击编号查看原文</caption>
          <thead>
            <tr>
              <th scope="col">论文</th>
              {columns.map((c) => (
                <th key={c} scope="col">
                  {c}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <th scope="row" title={r.title}>
                  <strong>
                    {r.alias ||
                      (/^[a-z][a-z0-9-]{1,20}\.pdf$/i.test(r.file)
                        ? r.file.slice(0, -4).toUpperCase()
                        : brief(r.title, 35))}
                  </strong>
                  {r.year && <small>{r.year}</small>}
                </th>
                {r.cells.map((cell, k) => (
                  <td key={k} data-field={columns[k]}>
                    {cell.length
                      ? cell.map(({ text }, n) => (
                          <p key={n}>
                            <Inline
                              text={text.replace(
                                /^(?:当前论文|本论文)(?:自身|所用模型|所训练)?的?/,
                                "",
                              )}
                              sources={item.sources}
                              onSelect={select}
                            />
                          </p>
                        ))
                      : missing(r, columns[k])}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <small>编号指向论文原文。间接线索与读图结果需单独核对。</small>
    </div>
  );
}

function ExtraEvidence({ item, select, openSource }) {
  const view = item.visual,
    paper = view && item.sources[view.ref - 1];
  const [showZones, highlight] = useState(false);
  useEffect(() => highlight(false), [item.run_id]);
  return (
    <>
      {item.findings?.map((f, i) => (
        <section className="proof-read" key={i}>
          <h3>
            <BookOpen size={16} />
            {f.title}
          </h3>
          <p>
            <Inline text={f.text} sources={item.sources} onSelect={select} />
          </p>
          {f.chain && (
            <div className="proof-chain">
              {f.chain.map((q, n) => (
                <React.Fragment key={n}>
                  {n > 0 && <ArrowRight size={14} />}
                  <button onClick={() => select(q.ref - 1)}>
                    <b>[{q.ref}]</b> {q.text}
                  </button>
                </React.Fragment>
              ))}
            </div>
          )}
        </section>
      ))}
      {paper && (
        <section className="visual-proof">
          <div>
            <b>
              <ScanLine size={16} />
              读图核对 · {view.label}
            </b>
            <button
              className="text-button"
              onClick={() => select(view.ref - 1)}
            >
              查看图注 [{view.ref}]
            </button>
          </div>
          <p>
            {paper.title}&emsp;·&emsp;第 {paper.page} 页
            {view.kind === "estimate" ? "　·　估算区域" : ""}
          </p>
          {!paper.archived && (
            <button
              className="open-plate"
              title="回看图表所在原页"
              onClick={() => openSource(paper)}
            >
              <span
                style={
                  view.image_size
                    ? {
                        maxWidth:
                          (360 * view.image_size[0]) / view.image_size[1],
                      }
                    : {}
                }
              >
                <img
                  alt={view.label + " 所在区域"}
                  src={"/api/passages/" + paper.id + "/visual"}
                />
                {showZones &&
                  view.zones.map((z, n) => (
                    <i
                      key={n}
                      title={z.label}
                      style={{
                        width: z.w * 100 + "%",
                        height: z.h * 100 + "%",
                        top: z.y * 100 + "%",
                        left: z.x * 100 + "%",
                      }}
                    />
                  ))}
              </span>
            </button>
          )}
          {view.observation ? (
            <>
              <p>
                {view.general && <b>概览&emsp;</b>}
                {view.observation}
              </p>
              <div className="observed-steps">
                {(view.geometry?.labels || view.matched).map((s, i) => (
                  <React.Fragment key={i}>
                    {i > 0 && view.geometry && <ArrowRight size={14} />}
                    <span>{s}</span>
                  </React.Fragment>
                ))}
                {!paper.archived && view.zones?.length > 0 && (
                  <button
                    className="text-button"
                    onClick={() => highlight(!showZones)}
                    aria-pressed={showZones}
                  >
                    {showZones ? "取消标亮" : "标亮 OCR 位置"}
                  </button>
                )}
              </div>
              <small>
                {view.model} 读图线索。
                {view.geometry
                  ? "按 " +
                    view.geometry.arrow_count +
                    " 处箭头方向和标签坐标排序，未展示全部支路。"
                  : "OCR 仅核对标签文字。"}
                请对照原图确认。
              </small>
            </>
          ) : (
            <small>未能对齐图内标签，仅保留原图与图注。</small>
          )}
        </section>
      )}
    </>
  );
}

function ReadingGuide({ item, index, select }) {
  const checks = item.audit?.section_checks;
  if (!checks?.length) return null;
  const entries = [];
  const missing = [];
  for (const [name, refs] of Object.entries(
    item.audit.version_mentions || {},
  )) {
    if (!refs.length) missing.push(name);
    for (const ref of refs) entries.push([ref, name + " 版本"]);
  }
  for (const { kind, ref, from_ref: from } of checks) {
    if (from) entries.push([from, "断词处"], [ref, "可能续文"]);
    else if (sectionNames[kind]) entries.push([ref, sectionNames[kind]]);
  }
  const groups = new Map();
  for (const [ref, title] of entries) {
    const source = item.sources[ref - 1];
    if (!source) continue;
    const key = source.doc_id;
    if (!groups.has(key)) groups.set(key, { source, links: [] });
    groups.get(key).links.push({ ref, title, page: source.page });
  }
  if (!groups.size && !missing.length) return null;
  return (
    <section className="reading-guide" aria-label="补查段落">
      <div className="guide-title">
        <BookOpen size={15} aria-hidden="true" />
        <strong>补查段落</strong>
        <small>点击回看原文，结论依据以句末引用为准</small>
      </div>
      {missing.length > 0 && (
        <p>本次摘录中未找到 {missing.join("、")} 的版本名。</p>
      )}
      {[...groups].map(([key, { source, links }]) => (
        <div className="guide-row" key={key}>
          {groups.size > 1 && (
            <span title={source.title}>
              {brief(
                source.filename?.replace(/\.pdf$/i, "") || source.title,
                28,
              )}
            </span>
          )}
          {links.map(({ ref, title, page }) => (
            <button
              key={ref + title}
              type="button"
              title={source.title + " · PDF 第 " + page + " 页"}
              aria-pressed={index + 1 === ref}
              onClick={() => select(ref - 1)}
            >
              {title} <b>[{ref}]</b>
            </button>
          ))}
        </div>
      ))}
    </section>
  );
}

function AnswerLines({ item, select }) {
  const body = (
    <div className="answer-lines">
      {item.answer.split("\n").map((t, i) =>
        t.startsWith("【") && t.endsWith("】") ? (
          <h4 className="paper-label" key={i}>
            {t.slice(1, -1)}
          </h4>
        ) : (
          <p key={i}>
            <Inline text={t} sources={item.sources} onSelect={select} />
          </p>
        ),
      )}
    </div>
  );
  return item.matrix ? (
    <>
      <StudyComparison {...{ item, select }} />
      <details className="answer-all">
        <summary>查看完整逐篇回答</summary>
        {body}
      </details>
    </>
  ) : (
    body
  );
}

function EvidenceRail({ item, index, setIndex, openSource, notify }) {
  const sources = item?.sources || [];
  const current = sources[index];
  const claim = item?.claims?.find((c) => c.quote_ref === index + 1 && c.quote);
  const [copied, setCopied] = useState(false);
  const [preview, setPreview] = useState(true);
  useEffect(() => {
    setPreview(true);
    setCopied(false);
  }, [current?.id]);
  if (!current)
    return (
      <aside className="evidence-rail empty-rail">
        <div className="eyeline">
          <ScanLine size={17} /> 原文证据
        </div>
        <div className="rail-blank">
          <Quote size={29} />
          <h3>核对每个出处</h3>
          <p>
            提交问题后，在这里逐条查看原文、页码和命中位置。编号与本次回答对应。
          </p>
        </div>
      </aside>
    );
  const quote = claim?.quote;
  const pair = pagePairs(item).find((refs) => refs.includes(index + 1));
  const neighbor = pair?.find((ref) => ref !== index + 1);
  const other = sources[neighbor - 1];
  return (
    <aside className="evidence-rail">
      <div className="rail-head">
        <b>
          <ScanLine size={17} /> 原文证据
        </b>
        <span>
          {index + 1} / {sources.length}
        </span>
      </div>
      <div className="source-dots">
        {sources.map((s, i) => (
          <button
            key={s.id + "-" + i}
            onClick={() => setIndex(i)}
            className={index === i ? "chosen" : ""}
            title={s.title + " 第 " + s.page + " 页"}
          >
            {i + 1}
          </button>
        ))}
      </div>
      <h3>{label(current)}</h3>
      <p className="s-meta">
        PDF 第 {current.page} 页 · 段落 {current.ordinal + 1}
      </p>
      {other && other.doc_id === current.doc_id && (
        <button
          className="neighbor-link"
          onClick={() => setIndex(neighbor - 1)}
        >
          <BookOpen size={15} aria-hidden="true" />
          <span>
            可能跨页 · {other.page > current.page ? "续读" : "回看"}第{" "}
            {other.page} 页
          </span>
          <b>[{neighbor}]</b>
        </button>
      )}
      {current.archived ? (
        <p className="soft-warn">文献已移除或重建索引，只显示保存的摘录。</p>
      ) : (
        <button
          className="crop-preview"
          onClick={() => openSource(current)}
          title="在完整页面中查看"
        >
          {preview && (
            <img
              key={current.id}
              onError={() => setPreview(false)}
              src={"/api/passages/" + current.id + "/crop"}
              alt={"第 " + current.page + " 页原文位置"}
            />
          )}
          <span>
            <BookOpen size={15} />
            打开完整原文
            <ArrowRight size={14} />
          </span>
        </button>
      )}
      {quote && (
        <div className="exact-quote">
          <span>
            <ShieldCheck size={15} /> 原句匹配
          </span>
          <blockquote>{quote}</blockquote>
        </div>
      )}
      <details open={!quote} key={current.id}>
        <summary>查看完整段落</summary>
        <p className="evidence-text">{current.text}</p>
      </details>
      <div className="signal-row">
        {current.signals?.bm25 !== undefined && <span>BM25 命中</span>}
        {current.signals?.refined_rank && (
          <span>交叉重排 · 第 {current.signals.refined_rank} 位</span>
        )}
        {current.signals?.cosine !== undefined && (
          <span>余弦相似度 {current.signals.cosine.toFixed(3)}</span>
        )}
        {current.kind === "ocr" && <span>OCR 识别</span>}
      </div>
      {!current.archived && <SavePassage source={current} notify={notify} />}
      <button
        className="text-button"
        onClick={async () => {
          try {
            await navigator.clipboard.writeText(
              current.text + "\n" + label(current) + ", p." + current.page,
            );
            setCopied(true);
            setTimeout(() => setCopied(false), 1800);
          } catch {
            setCopied(false);
          }
        }}
      >
        <Copy size={14} />
        {copied ? "已复制" : "复制原文与出处"}
      </button>
    </aside>
  );
}

function restore() {
  try {
    return JSON.parse(sessionStorage.getItem("open-research") || "null");
  } catch {
    return null;
  }
}

function firstCitation(result) {
  const first = result.claims?.find(
    (c) => c.quote_ref || (c.refs?.length && c.claim),
  );
  return (first?.quote_ref || first?.refs?.[0] || 1) - 1;
}

export function ResearchDesk({
  ready,
  notify,
  openSource: goToPage,
  backState,
  onWrite,
  seed,
  consumeSeed,
  stats,
}) {
  const [measure, setMeasure] = useState(() =>
    seed ? null : priorMeasurements(),
  );
  const [item, setItem] = useState(null),
    [history, setHistory] = useState([]),
    [scope, setScope] = useState([]),
    [question, setQuestion] = useState(""),
    [mode, setMode] = useState("agent"),
    [network, setNetwork] = useState(false),
    [work, setWork] = useState(null),
    [index, setIndex] = useState(0),
    [showHistory, setShowHistory] = useState(false);
  const canceller = useRef(),
    input = useRef(),
    rail = useRef();
  // The unsent follow-up belongs to this navigation only. Keep it in
  // memory, outside the saved research run and the browser's storage.
  const [resume] = useState(() => !seed && backState.current.ask);
  const returnTo = useRef(resume);
  function openSource(source) {
    if (!work && !measure) {
      const selected = item?.sources?.findIndex(
        (s) => s.id === source.id && s.sha256 === source.sha256,
      );
      backState.current.ask = {
        run: item?.run_id,
        transient: item?.run_id ? null : item,
        scope,
        question,
        mode,
        network,
        index: selected >= 0 ? selected : index,
        top: window.scrollY,
      };
    }
    goToPage(source);
  }
  function resumeForm(saved) {
    setQuestion(saved.question);
    setScope(saved.scope);
    setMode(saved.mode);
    setNetwork(saved.network);
  }
  useEffect(() => {
    const saved = returnTo.current;
    if (
      !saved ||
      (saved.run ? saved.run !== item?.run_id : saved.transient !== item)
    )
      return;
    const id = requestAnimationFrame(() => {
      window.scrollTo({ top: saved.top, behavior: "instant" });
      returnTo.current = null;
      if (backState.current.ask === saved) delete backState.current.ask;
    });
    return () => cancelAnimationFrame(id);
  }, [item, backState]);
  const refresh = () =>
    api("/runs")
      .then(setHistory)
      .catch((e) => notify(e.message, true));
  async function load(id, saved) {
    try {
      const r = await api("/runs/" + id);
      setItem(r);
      if (saved?.run === r.run_id) resumeForm(saved);
      else setScope(r.scope || []);
      setIndex(
        saved?.run === r.run_id && r.sources?.[saved.index]
          ? saved.index
          : firstCitation(r),
      );
      setShowHistory(false);
      sessionStorage.setItem("open-research", JSON.stringify(id));
    } catch {
      sessionStorage.removeItem("open-research");
    }
  }
  useEffect(() => {
    refresh();
    if (seed) {
      setScope(seed.docs || []);
      setQuestion(seed.query || "");
      consumeSeed();
    } else if (resume && !resume.run) {
      setItem(resume.transient);
      setIndex(resume.index);
      resumeForm(resume);
    } else if (resume?.run || restore()) load(resume?.run || restore(), resume);
    return () => canceller.current?.abort();
  }, []);

  function clear() {
    setItem(null);
    setQuestion("");
    setIndex(0);
    setScope([]);
    setShowHistory(false);
    sessionStorage.removeItem("open-research");
    input.current?.focus();
  }
  async function ask(e) {
    e.preventDefault();
    const q = question.trim();
    if (!q || work) return;
    const controller = new AbortController();
    canceller.current = controller;
    setWork({ steps: [], draft: "", sources: [], question: q });
    setIndex(0);
    try {
      const payload = {
        query: q,
        doc_ids: scope,
        agent: mode === "agent",
        allow_external: mode === "agent" && network,
        parent: item?.run_id || null,
      };
      const result =
        mode === "search"
          ? await post("/search", payload)
          : await streamAnswer(payload, controller.signal, (ev) => {
              if (controller.signal.aborted) return;
              if (ev.type === "step")
                setWork((s) => ({ ...s, steps: [...s.steps, ev.step] }));
              if (ev.type === "delta")
                setWork((s) => ({ ...s, draft: s.draft + ev.text }));
              if (ev.type === "reset") setWork((s) => ({ ...s, draft: "" }));
              if (ev.type === "sources")
                setWork((s) => ({ ...s, sources: ev.sources }));
            });
      if (controller.signal.aborted) return;
      setItem({ ...result, question: q });
      setIndex(firstCitation(result));
      if (result.run_id)
        sessionStorage.setItem("open-research", JSON.stringify(result.run_id));
      else sessionStorage.removeItem("open-research");
      setQuestion("");
      refresh();
    } catch (err) {
      if (err.name !== "AbortError") notify(err.message, true);
    } finally {
      setWork(null);
    }
  }
  function select(i) {
    setIndex(i);
    if (window.innerWidth < 980)
      rail.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }
  const showed = work || item;
  const chosen = scope.length
    ? ready.filter((p) => scope.includes(p.id))
    : ready;
  const unavailable = scope.length > chosen.length;
  const prompts = stats?.review
    ? reviewExamples
    : examples.filter(
        ([, , ids], i) =>
          i >= 3 ||
          ids.every((name) =>
            ready.some(
              (p) => p.arxiv_id === name || p.filename === name + ".pdf",
            ),
          ),
      );
  if (measure)
    return (
      <MeasurementPanel
        initial={measure}
        ready={ready}
        close={() => setMeasure(null)}
        openSource={openSource}
      />
    );
  return (
    <section className="desk">
      <header className="study-heading">
        <div>
          <span className="eyebrow">RESEARCH DESK</span>
          <h1>文献问答</h1>
        </div>
        <div className="desk-actions">
          <ClipShelf
            openSource={openSource}
            disabled={!!work}
            choose={(keys) =>
              onWrite({
                kind: "review",
                topic: item?.question || question,
                clip_ids: keys,
              })
            }
          />
          <button
            className="button secondary small"
            disabled={!!work}
            onClick={() =>
              setMeasure({
                scope: scope.length <= 2 ? scope : [],
                query: question.slice(0, 180),
              })
            }
          >
            <Calculator size={16} />
            数值复算
          </button>
          <button
            className="button secondary small"
            disabled={!!work}
            onClick={() => setShowHistory(!showHistory)}
          >
            <History size={16} />
            研究记录
          </button>
          <button
            className="button primary small"
            disabled={!!work}
            onClick={clear}
          >
            <Plus size={16} />
            新问题
          </button>
        </div>
      </header>
      {showHistory && (
        <section className="run-history">
          <div>
            <b>最近记录</b>
            <button className="icon-btn" onClick={() => setShowHistory(false)}>
              <X size={18} />
            </button>
          </div>
          {!history.length && <p>还没有保存的问答。</p>}
          {history.map((r) => (
            <div key={r.id}>
              <button onClick={() => load(r.id)}>
                <Clock3 size={15} />
                <span>{r.question}</span>
                <small>{new Date(r.created_at).toLocaleDateString()}</small>
              </button>
              <button
                aria-label="删除这条记录"
                className="icon-btn"
                onClick={async () => {
                  if (!window.confirm("删除这条问答记录？")) return;
                  try {
                    await api("/runs/" + r.id, { method: "DELETE" });
                    if (item?.run_id === r.id) clear();
                    refresh();
                  } catch (e) {
                    notify(e.message, true);
                  }
                }}
              >
                <Trash2 size={15} />
              </button>
            </div>
          ))}
        </section>
      )}
      <div className="desk-grid">
        <div className="desk-main">
          <form className="ask-box" onSubmit={ask}>
            <PaperPicker
              docs={ready}
              value={scope}
              onChange={setScope}
              multiple
              disabled={!!work}
            />
            {unavailable && (
              <small className="soft-warn">
                部分已选文献不可用，请重新选择范围。
              </small>
            )}
            <textarea
              ref={input}
              aria-label="研究问题"
              value={question}
              disabled={!!work}
              maxLength={2000}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder={
                item?.run_id
                  ? "继续追问，或选择新的文献范围…"
                  : "提出一个具体问题，核对实验条件、比较方法或追溯引用…"
              }
              onKeyDown={(e) => {
                if (
                  e.key === "Enter" &&
                  !e.shiftKey &&
                  !e.nativeEvent.isComposing
                ) {
                  e.preventDefault();
                  ask(e);
                }
              }}
            />
            <div className="ask-actions">
              <select
                aria-label="研究方式"
                value={mode}
                disabled={!!work}
                onChange={(e) => setMode(e.target.value)}
              >
                <option value="agent">深度核查</option>
                <option value="quick">快速问答</option>
                <option value="search">仅检索原文</option>
              </select>
              {mode === "agent" && (
                <label title="仅允许将检索词传给 arXiv">
                  <input
                    type="checkbox"
                    checked={network}
                    disabled={!!work}
                    onChange={(e) => setNetwork(e.target.checked)}
                  />
                  允许检索 arXiv
                </label>
              )}
              {work ? (
                <button
                  type="button"
                  className="button secondary small"
                  onClick={() => canceller.current?.abort()}
                >
                  <Square size={14} />
                  停止
                </button>
              ) : (
                <button
                  className="button primary small"
                  disabled={!question.trim() || !chosen.length || unavailable}
                >
                  <Send size={15} />
                  {mode === "search" ? "检索" : "提问"}
                </button>
              )}
            </div>
          </form>

          {!showed ? (
            <div className="desk-examples">
              <h2>从一个问题开始</h2>
              <p>选择示例可自动匹配库中论文。提交前可修改问题和范围。</p>
              <div>
                {prompts.map(([type, q, ids]) => {
                  const matched = ids
                    .map(
                      (id) =>
                        ready.find(
                          (p) =>
                            (p.arxiv_id?.startsWith(id) ||
                              p.filename?.toLowerCase() ===
                                id.toLowerCase() + ".pdf") &&
                            !/scan|_img/i.test(p.filename),
                        )?.id,
                    )
                    .filter(Boolean);
                  const complete = matched.length === ids.length;
                  return (
                    <button
                      key={q}
                      onClick={() => {
                        setScope(complete ? matched : scope);
                        setQuestion(q);
                        input.current?.focus();
                      }}
                    >
                      <small>
                        {type}
                        {complete ? " · 已匹配 " + matched.length + " 篇" : ""}
                        <ArrowRight size={15} />
                      </small>
                      <span>{q}</span>
                    </button>
                  );
                })}
              </div>
              {!ready.length && <p>请先在文献库中导入可检索的文献。</p>}
            </div>
          ) : (
            <article className="research-result">
              <div className="run-overline">
                {work ? (
                  <>
                    <Loader2 size={15} className="spin" />
                    正在研究
                  </>
                ) : (
                  <>
                    <ShieldCheck size={16} />
                    {states[item.mode] || "研究结果"}{" "}
                    {item.elapsed_ms
                      ? " · " + (item.elapsed_ms / 1000).toFixed(1) + " 秒"
                      : ""}
                    <button onClick={() => exportRun(item)}>
                      <Download size={14} />
                      导出记录
                    </button>
                  </>
                )}
              </div>
              <h2>{showed.question}</h2>
              {work ? (
                <div aria-live="polite">
                  {work.draft && (
                    <div className="pending-answer">
                      <small>正在生成 · 尚未通过核查</small>
                      <p>{work.draft}</p>
                    </div>
                  )}
                  <Trace steps={work.steps} live />
                </div>
              ) : (
                <>
                  {item.answer ? (
                    <AnswerLines {...{ item, select }} />
                  ) : (
                    <p>
                      {item.sources.length
                        ? "在右侧逐条查看命中的原文。"
                        : "没有检索到相关段落，请调整关键词。"}
                    </p>
                  )}
                  <ScoreEvidence {...{ item, index, select, openSource }} />
                  <ReadingGuide {...{ item, index, select }} />
                  <ExtraEvidence {...{ item, select, openSource }} />
                  {item.measurements_available === 2 &&
                    item.scope?.length === 2 && (
                      <button
                        className="button secondary small"
                        onClick={() =>
                          setMeasure({
                            scope: item.scope,
                            query: item.question.slice(0, 180),
                          })
                        }
                      >
                        <Calculator size={16} />
                        核对原值并复算差值
                      </button>
                    )}
                  {item.coverage?.length > 1 && (
                    <div className="coverage-list">
                      {item.coverage.map((g) => (
                        <button
                          key={g.doc_id}
                          className={g.cited.length ? "" : "absent"}
                          title={g.title}
                          disabled={!g.available.length}
                          onClick={() =>
                            select((g.cited[0] || g.available[0]) - 1)
                          }
                        >
                          <b>
                            {brief(
                              g.title ||
                                ready.find((p) => p.id === g.doc_id)?.title ||
                                "未命中",
                              38,
                            )}
                          </b>
                          <span>检索 {g.available.length} 段</span>
                          <span>引用 {g.cited.length} 段</span>
                        </button>
                      ))}
                    </div>
                  )}
                  {item.claims?.length > 0 && (
                    <section className="claim-panel">
                      <h3>
                        逐句核查
                        {item.audit?.withheld_parts > 0 && (
                          <small>
                            {" · "}
                            {item.audit.withheld_parts} 处证据不足
                          </small>
                        )}
                      </h3>
                      {item.claims.map((c, i) => (
                        <button
                          key={i}
                          disabled={!c.claim || !c.refs?.length}
                          onClick={() => select((c.quote_ref || c.refs[0]) - 1)}
                          className={"claim-row " + c.status}
                        >
                          <span>
                            {c.extraction === "table_cell"
                              ? "表格行列已核对"
                              : c.extraction === "direction"
                                ? "前后值提取"
                                : c.extraction === "maximum"
                                  ? "表格极值提取"
                                  : c.extraction === "sequence"
                                    ? "训练序列提取"
                                    : verdicts[c.status]}
                          </span>
                          <p>{brief(c.claim || c.reason, 88)}</p>
                          {c.claim && c.refs.length > 0 && (
                            <ChevronRight size={15} />
                          )}
                        </button>
                      ))}
                      <small>
                        编号与数值核对不代表语义正确。标有“模型支持”的条目已额外复核，仍请点击原文确认。
                      </small>
                    </section>
                  )}
                  {item.graph && (
                    <p className="graph-find">
                      局域图谱 · {item.graph.papers} 篇 · {item.graph.edges}{" "}
                      条引用
                      <br />
                      {item.graph.core
                        .map((n) => n.title + " (" + n.score.toFixed(3) + ")")
                        .join(" / ")}
                    </p>
                  )}
                  {item.discoveries?.length > 0 && (
                    <div className="external-finds">
                      <b>相关摘要 · 未作为全文证据</b>
                      {item.discoveries.map((p) => (
                        <a
                          key={p.id}
                          href={p.url}
                          target="_blank"
                          rel="noreferrer"
                        >
                          {p.title}
                        </a>
                      ))}
                    </div>
                  )}
                  {item.trace?.length > 0 && (
                    <details className="desk-details">
                      <summary>查看检索与校验记录</summary>
                      <Trace steps={item.trace} />
                      <button
                        className="text-button"
                        onClick={() =>
                          saveFile(
                            "知研-审计记录.json",
                            JSON.stringify(item, null, 2),
                            "application/json",
                          )
                        }
                      >
                        导出核查数据 JSON
                      </button>
                    </details>
                  )}
                </>
              )}
            </article>
          )}
        </div>
        <div className="rail-container" ref={rail}>
          <EvidenceRail
            item={showed}
            index={index}
            setIndex={setIndex}
            openSource={openSource}
            notify={notify}
          />
        </div>
      </div>
    </section>
  );
}
