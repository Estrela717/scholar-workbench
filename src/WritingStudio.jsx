import { useEffect, useRef, useState } from "react";
import {
  ArrowRight,
  ArrowUpRight,
  BookOpen,
  ChartNoAxesCombined,
  Check,
  ChevronRight,
  Copy,
  Download,
  History,
  Languages,
  Loader2,
  Network,
  PenLine,
  Save,
  ShieldCheck,
  Square,
  Telescope,
  Trash2,
  X,
} from "lucide-react";
import { api, brief, post, saveFile, streamAnswer } from "./client";
import { PaperPicker } from "./PaperPicker";
import { ClipShelf } from "./ClipShelf";
import { MethodDiagram } from "./MethodDiagram";
import { FigureStudio } from "./FigureStudio";
import "./writing.css";

const tools = {
  outline: {
    title: "论文框架",
    icon: PenLine,
    label: "研究设想",
    action: "生成框架",
    hint: "写出要验证的问题、方法和预期的验证方式。",
    sample:
      "将句级证据回查引入多文献检索增强生成，研究它能否减少跨文献归因错误。",
    papers: ["2005.11401", "2004.04906", "1810.04805"],
    steps: ["提出研究问题", "核对已有工作", "列出方法、评价与参考文献"],
  },
  review: {
    title: "图谱综述",
    icon: BookOpen,
    label: "综述主题",
    action: "生成综述",
    hint: "输入领域与比较视角，例如序列建模的训练目标。",
    sample: "从序列建模到预训练语言模型的表示与学习目标",
    papers: ["1706.03762v7", "1810.04805", "gpt-1", "gpt-2", "1907.11692"],
    steps: [
      "计算被引关系和 PageRank",
      "逐篇提取贡献并复核",
      "归纳方法与引用脉络",
    ],
  },
  future: {
    title: "研究提纲",
    icon: Telescope,
    label: "待验证方向",
    action: "生成提纲",
    hint: "从图谱的“研究方向”带入一组原文与后续证据，或自拟研究问题。",
    sample: "在长文档中，局部注意力能否降低计算开销并保持长程信息的可用性？",
    papers: ["1706.03762v7", "2004.05150"],
    steps: ["回看原始方向", "检查更晚年份证据", "规划可检验的后续研究"],
  },
  diagram: {
    title: "方法图",
    icon: Network,
    label: "方法流程",
    action: "生成方法图",
    hint: "描述输入、处理与输出。请说明哪些阶段并行，在哪里合并。",
    sample:
      "用户上传论文，解析文字与图片。文字分别进入关键词索引与向量索引，再融合排序并回到原文复核。图像先经 OCR 后进入同一复核模块。最后输出带引用的报告。",
    steps: [
      "提取节点与有向路径",
      "检查分支是否连通",
      "导出 Mermaid、Graphviz、TikZ 与 Matplotlib",
    ],
  },
  translate: {
    title: "学术英译",
    icon: Languages,
    label: "中文摘要或全文",
    action: "翻译为英文",
    hint: "粘贴中文，或打开 UTF-8 的 TXT、Markdown 文件。可保留公式、代码和参考编号。",
    sample:
      "我们提出一项研究计划，考察多文献问答中原文引用能否约束数值错误。我们将在 3 个公开数据集上比较两种检索方法，并报告准确率和延迟。\n\n为保持可比性，设 $L = \\sum_i w_i L_i$，固定阈值为 0.85。暂未观察到可以支持因果推断的证据 [11]。",
    steps: ["分段保护公式和代码", "翻译为学术英语", "核对数字与引文编号"],
  },
  chart: { title: "数据绘图", icon: ChartNoAxesCombined },
};
const localTime = (t) =>
  new Date(t).toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });

function Annotated({ text, draft, select, active }) {
  const n = draft.sources.length;
  function render(line) {
    return line.split(/(“[^”]*”|\[\d+\])/g).map((part, i) => {
      const m = /^\[(\d+)\]$/.exec(part);
      if (!m || +m[1] < 1 || +m[1] > n) return part;
      const key = +m[1] - 1;
      return (
        <button
          className="draft-anchor"
          aria-pressed={key === active}
          key={i}
          title={draft.sources[key]?.title}
          onClick={(event) => select(key, event.currentTarget)}
        >
          {part}
        </button>
      );
    });
  }
  return (
    <div className="manuscript">
      {text.split(/\n{2,}/).map((s, i) => {
        if (s.startsWith("## ")) return <h3 key={i}>{s.slice(3)}</h3>;
        if (s.startsWith("# ")) return <h2 key={i}>{s.slice(2)}</h2>;
        return (
          <p key={i} className={s.startsWith("[") ? "reference-line" : ""}>
            {render(s)}
          </p>
        );
      })}
    </div>
  );
}

function Proof({ draft, index, setIndex, openSource, goBack }) {
  const paper = draft.sources[index],
    e = draft.evidence?.[index],
    meta = draft.references?.[index];
  if (!paper) return null;
  return (
    <div className="draft-proof">
      <div className="draft-proof-head">
        <b>文献依据</b>
        {goBack && (
          <button className="text-button" onClick={goBack}>
            返回文中
          </button>
        )}
        <div>
          {draft.sources.map((p, i) => (
            <button
              key={p.id}
              aria-label={"依据 " + (i + 1)}
              aria-pressed={i === index}
              onClick={() => setIndex(i)}
            >
              {i + 1}
            </button>
          ))}
        </div>
      </div>
      <button
        className="proof-title"
        disabled={paper.archived}
        onClick={() => openSource(paper)}
      >
        <span>{paper.title}</span>
        <ArrowUpRight size={14} />
      </button>
      <small>
        {paper.archived
          ? "原文已变更，当前仅保留快照"
          : "第 " + paper.page + " 页"}
        &emsp;{meta?.arxiv_id || paper.filename}
      </small>
      <blockquote>{e?.quote || brief(paper.text, 370)}</blockquote>
      <div className="proof-footer">
        <span>
          <ShieldCheck size={14} />
          {e?.status === "supported" ? "原句匹配 · 模型支持" : "展示原文摘录"}
        </span>
        {!paper.archived && (
          <button className="text-button" onClick={() => openSource(paper)}>
            查看原页 <ArrowRight size={13} />
          </button>
        )}
      </div>
      {!!draft.graph?.edges.length && (
        <details>
          <summary>核对 {draft.graph.edges.length} 条引用关系</summary>
          {draft.graph.edges.map((edge, i) => (
            <button
              className="proof-edge"
              key={i}
              onClick={() =>
                openSource({
                  doc_id: edge.source,
                  id: edge.chunk_id,
                  page: edge.page,
                })
              }
            >
              [{edge.from_ref}] 引用 [{edge.to_ref}]&emsp;书目第 {edge.page} 页{" "}
              <ArrowUpRight size={13} />
            </button>
          ))}
        </details>
      )}
    </div>
  );
}

function DraftBox({ draft, notify, updated, openSource, restore, setEditing }) {
  const [editing, edit] = useState(false),
    [text, change] = useState(draft.text),
    [busy, start] = useState(false),
    [index, select] = useState(
      restore?.draft?.id === draft.id ? restore.index || 0 : 0,
    );
  const area = useRef(null),
    [anchor, remember] = useState(null);
  useEffect(() => {
    change(draft.text);
    edit(false);
    setEditing(false);
  }, [draft.id, draft.revision]);
  const modified = text !== draft.text;
  function toggle() {
    if (editing && modified && !window.confirm("放弃本次未保存的修改？"))
      return;
    change(draft.text);
    edit(!editing);
    setEditing(!editing);
  }
  async function save(value) {
    start(true);
    try {
      const d = await post(
        "/notes/" + draft.id,
        { revision: draft.revision, text: value },
        "PUT",
      );
      updated(d);
      notify("已保存到当前研究空间");
    } catch (e) {
      notify(e.message, true);
    } finally {
      start(false);
    }
  }
  function choose(i, target) {
    select(i);
    if (target) remember(target);
    requestAnimationFrame(() =>
      area.current
        ?.querySelector(".draft-proof")
        ?.scrollIntoView({ block: "nearest" }),
    );
  }
  function back() {
    anchor?.scrollIntoView({ block: "center" });
    anchor?.focus({ preventScroll: true });
    remember(null);
  }
  if (draft.kind === "diagram")
    return <MethodDiagram {...{ draft, notify, updated, setEditing }} />;
  const manual = draft.edited || modified;
  return (
    <div className="draft-document" ref={area}>
      <div className="draft-toolbar">
        <b>
          {tools[draft.kind]?.title || "草稿"}{" "}
          <small>
            v{draft.revision} · {localTime(draft.updated_at)}
          </small>
        </b>
        <div>
          <button className="text-button" onClick={toggle}>
            <PenLine size={14} />
            {editing ? "取消" : "编辑"}
          </button>
          {editing && (
            <button
              className="text-button"
              disabled={busy || !modified}
              onClick={() => save(text)}
            >
              <Save size={14} />
              保存
            </button>
          )}
          <button
            className="text-button"
            onClick={() =>
              saveFile(
                "scholar-" + draft.kind + ".md",
                text,
                "text/markdown;charset=utf-8",
              )
            }
          >
            <Download size={14} />
            Markdown
          </button>
          {draft.bibtex && (
            <button
              className="text-button"
              title="导出原始书目"
              onClick={() => saveFile("references.bib", draft.bibtex)}
            >
              <Download size={14} />
              BibTeX
            </button>
          )}
          <button
            className="icon-btn"
            title="复制内容"
            aria-label="复制内容"
            onClick={() =>
              navigator.clipboard
                .writeText(text)
                .then(() => notify("已复制草稿"))
                .catch(() => notify("复制失败，请下载文件", true))
            }
          >
            <Copy size={15} />
          </button>
        </div>
      </div>
      {manual ? (
        <div className="manual-note">
          已手动修改，原文核验结果仅对应初稿。
          {draft.edited && !editing && (
            <button
              className="text-button"
              onClick={() => {
                if (window.confirm("用最初生成的内容替换当前草稿？"))
                  save(draft.original);
              }}
            >
              恢复初稿
            </button>
          )}
        </div>
      ) : draft.audit ? (
        <div className="draft-audit">
          <ShieldCheck size={15} />
          {draft.references.length} 篇本地文献&emsp;{draft.audit.supported}{" "}
          条转述通过原句复核&emsp;{draft.audit.extracts} 条保留为摘录
        </div>
      ) : draft.segments ? (
        <div className="draft-audit">
          <Check size={15} />
          {draft.segments.length} 段&emsp;{draft.symbols}{" "}
          处公式、代码或引用保留&emsp;数字核对通过
        </div>
      ) : null}
      {editing ? (
        <textarea
          className="draft-editor"
          autoFocus
          aria-label="编辑草稿"
          maxLength={120000}
          value={text}
          onChange={(e) => change(e.target.value)}
        />
      ) : draft.kind === "translate" ? (
        <div className="translation-copy" lang="en">
          {text}
        </div>
      ) : (
        <Annotated
          {...{ text, draft, select: choose, active: anchor ? index : null }}
        />
      )}
      {!!draft.sources?.length && (
        <Proof
          draft={draft}
          index={index}
          setIndex={select}
          goBack={anchor?.isConnected ? back : null}
          openSource={(s) => openSource(s, index)}
        />
      )}
      <small>
        当前研究空间 · {draft.model || "早期记录"}
        &emsp;请在使用前核查译文、归因与书目信息。
      </small>
    </div>
  );
}

function DraftShelf({ items, read, remove, close }) {
  const modal = useRef(null);
  useEffect(() => {
    const el = modal.current;
    if (!el.open) el.showModal();
    return () => {
      if (el?.open) el.close();
    };
  }, []);
  return (
    <dialog
      ref={modal}
      className="national-dialog draft-shelf"
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
    >
      <header>
        <h2>最近的草稿</h2>
        <button className="icon-btn" aria-label="关闭草稿列表" onClick={close}>
          <X size={18} />
        </button>
      </header>
      <div>
        {items.map((d) => (
          <div key={d.id}>
            <button onClick={() => read(d.id)}>
              <small>
                {tools[d.kind]?.title || "旧版草稿"}&emsp;
                {localTime(d.updated_at)}&emsp;v{d.revision}
              </small>
              <b>{brief(d.title, 87)}</b>
            </button>
            <button
              className="icon-btn"
              title="删除草稿"
              aria-label={"删除 " + d.title}
              onClick={() => remove(d)}
            >
              <Trash2 size={15} />
            </button>
          </div>
        ))}
        {!items.length && (
          <p>尚无草稿。完成一次生成后会保存到当前浏览器的研究空间。</p>
        )}
      </div>
    </dialog>
  );
}

export function WritingStudio({
  ready,
  notify,
  openSource,
  writingSeed,
  clearWritingSeed,
  backState,
  leaveCheck,
  stats,
}) {
  const initial = useRef(writingSeed || backState.current.write || {}).current;
  const [kind, choose] = useState(initial.kind || "outline"),
    [topic, fill] = useState(initial.topic || ""),
    [ids, setIds] = useState(initial.docs || []),
    [clips, setClips] = useState(initial.clip_ids || []),
    [direction, setDirection] = useState(initial.idea_key ? initial : null),
    [draft, show] = useState(initial.draft || null),
    [busy, start] = useState(false),
    [steps, track] = useState([]),
    [items, load] = useState([]),
    [history, browse] = useState(false),
    [error, fail] = useState(""),
    [editing, setEditing] = useState(false);
  const controller = useRef(null),
    file = useRef(null);
  const config = tools[kind];
  const usePapers =
    kind === "outline" || kind === "review" || kind === "future";
  const max = kind === "translate" ? 50000 : 2000;
  const shelf = () => api("/notes").then(load);
  useEffect(() => {
    clearWritingSeed();
    shelf().catch(() => {});
    return () => controller.current?.abort();
  }, []);
  const requireConfirm = () =>
    !editing ||
    window.confirm("草稿正在编辑，离开会丢失未保存内容。确认离开？");
  useEffect(() => {
    if (!editing && !busy) return;
    leaveCheck.current = busy
      ? () => window.confirm("正在生成中，离开将停止当前任务。确认离开？")
      : requireConfirm;
    function warn(e) {
      e.preventDefault();
      e.returnValue = true;
    }
    window.addEventListener("beforeunload", warn);
    return () => {
      window.removeEventListener("beforeunload", warn);
      leaveCheck.current = null;
    };
  }, [editing, busy]);
  function updated(d) {
    show(d);
    setEditing(false);
    shelf().catch(() => {});
  }
  async function read(id) {
    if (!requireConfirm()) return;
    try {
      const d = await api("/notes/" + id);
      const spec = d.input || {};
      choose(tools[d.kind] ? d.kind : "outline");
      fill(spec.topic || d.title);
      setIds((spec.doc_ids || []).filter((k) => ready.some((p) => p.id === k)));
      setClips(spec.clip_ids || []);
      setDirection(spec.idea_key ? spec : null);
      show(d);
      browse(false);
      fail("");
      setEditing(false);
    } catch (e) {
      notify(e.message, true);
    }
  }
  async function remove(d) {
    if (!window.confirm("删除这份草稿及其证据快照？")) return;
    try {
      await api("/notes/" + d.id, { method: "DELETE" });
      if (draft?.id === d.id) {
        show(null);
        setEditing(false);
      }
      await shelf();
    } catch (e) {
      notify(e.message, true);
    }
  }
  function switchTool(k) {
    if (k === kind || !requireConfirm()) return;
    const useOld = ["outline", "review", "future"].includes(k) && usePapers;
    choose(k);
    show(null);
    fill("");
    fail("");
    setEditing(false);
    track([]);
    setDirection(null);
    setClips([]);
    if (!useOld) setIds([]);
  }
  function sample() {
    setClips([]);
    const demo =
      stats?.review &&
      {
        outline: {
          papers: [
            "2023.emnlp-main.398",
            "2024.naacl-long.20",
            "2020.emnlp-main.550",
          ],
        },
        review: {
          sample: "从阅读理解到多跳检索，问答系统如何给出可信依据？",
          papers: [
            "D16-1264",
            "P18-2124",
            "D18-1259",
            "2020.emnlp-main.550",
            "2023.emnlp-main.398",
          ],
        },
        future: {
          sample: "跨语言检索增强生成中，如何评估答案的依据和引用的完整性？",
          papers: [
            "2023.emnlp-main.398",
            "2024.naacl-long.20",
            "2025.acl-long.1101",
          ],
        },
      }[kind];
    fill(demo?.sample || config.sample);
    const chosen = (demo?.papers || config.papers || [])
      .map(
        (name) =>
          ready.find(
            (d) =>
              (d.arxiv_id || "").startsWith(name) ||
              d.filename === name + ".pdf",
          )?.id,
      )
      .filter(Boolean);
    setIds(chosen);
    setDirection(null);
    fail("");
  }
  async function generate() {
    if (!topic.trim() || busy || !requireConfirm()) return;
    start(true);
    fail("");
    track([]);
    show(null);
    setEditing(false);
    const control = new AbortController();
    controller.current = control;
    try {
      const payload = {
        kind,
        topic: topic.trim(),
        doc_ids: usePapers && !clips.length ? ids : [],
        clip_ids: usePapers ? clips : [],
      };
      if (direction?.idea_key && kind === "future")
        Object.assign(payload, {
          idea_key: direction.idea_key,
          pair_key: direction.pair_key,
          idea_scope: direction.idea_scope || [],
        });
      const result = await streamAnswer(
        payload,
        control.signal,
        (ev) => {
          if (ev.type === "step") track((previous) => [...previous, ev.step]);
        },
        "/write/stream",
      );
      if (!control.signal.aborted) updated(result);
    } catch (e) {
      if (e.name !== "AbortError") fail(e.message);
      else notify("已停止本次写作任务");
    } finally {
      start(false);
      controller.current = null;
    }
  }
  async function textFile(f) {
    if (!f) return;
    if (f.size > 220000)
      return notify("文本文件过大，请选择 5 万字以内的 UTF-8 文件", true);
    try {
      const content = new TextDecoder("utf-8", { fatal: true }).decode(
        await f.arrayBuffer(),
      );
      if (content.length > 50000 || content.includes("\0"))
        return notify("请使用 5 万字以内的 UTF-8 纯文本文件", true);
      fill(content);
      fail("");
    } catch {
      notify("请将文件保存为 UTF-8 编码的纯文本", true);
    }
  }
  function locate(source, index) {
    backState.current.write = {
      kind,
      topic,
      docs: ids,
      clip_ids: clips,
      draft,
      index,
      idea_key: direction?.idea_key,
      pair_key: direction?.pair_key,
      idea_scope: direction?.idea_scope,
    };
    openSource(source);
  }
  return (
    <section className="writing-studio">
      <header className="study-heading">
        <div>
          <span className="eyebrow">ACADEMIC STUDIO</span>
          <h1>写作工坊</h1>
        </div>
        <button
          className="button secondary small"
          disabled={busy}
          onClick={() => {
            shelf().catch((e) => notify(e.message, true));
            browse(true);
          }}
        >
          <History size={15} />
          草稿记录 {items.length || ""}
        </button>
      </header>
      <div className="studio-modes">
        {Object.entries(tools).map(([id, t]) => (
          <button
            key={id}
            disabled={busy}
            aria-pressed={kind === id}
            onClick={() => switchTool(id)}
          >
            <t.icon size={16} />
            {t.title}
          </button>
        ))}
      </div>
      {kind === "chart" ? (
        <FigureStudio
          notify={notify}
          transfer={initial.transfer}
          openSource={openSource}
        />
      ) : (
        <div className="studio-layout">
          <aside className="writing-prompt">
            <div className="prompt-label">
              <b>{config.label}</b>
              <button className="text-button" disabled={busy} onClick={sample}>
                填入示例
              </button>
            </div>
            <textarea
              aria-label={config.label}
              rows={kind === "translate" ? 14 : 7}
              disabled={busy}
              placeholder={config.hint}
              maxLength={max}
              value={topic}
              onChange={(e) => fill(e.target.value)}
            />
            <div className="prompt-count">
              {kind === "translate" ? (
                <button
                  className="text-button"
                  disabled={busy}
                  onClick={() => file.current.click()}
                >
                  打开 TXT / MD
                </button>
              ) : (
                <span />
              )}
              <input
                ref={file}
                type="file"
                accept=".txt,.md,text/plain,text/markdown"
                hidden
                onChange={(e) => {
                  textFile(e.target.files[0]);
                  e.target.value = "";
                }}
              />
              <small>
                {topic.length} / {max}
              </small>
            </div>
            {usePapers && (
              <>
                <div className="prompt-label">
                  <b>依据范围</b>
                  {kind !== "future" && (
                    <ClipShelf
                      compact
                      initial={clips}
                      disabled={busy}
                      actionLabel="采用选段"
                      openSource={(source) => {
                        if (requireConfirm()) locate(source, 0);
                      }}
                      choose={(keys) => {
                        setIds([]);
                        setClips(keys);
                        setDirection(null);
                        fail("");
                      }}
                    />
                  )}
                </div>
                {clips.length > 0 ? (
                  <div className="writing-direction">
                    仅用证据夹已核对的 {clips.length}{" "}
                    段原文。跳过自动选文，批注不参与生成。
                    <button
                      className="text-button"
                      disabled={busy}
                      onClick={() => setClips([])}
                    >
                      改用文献库
                    </button>
                  </div>
                ) : (
                  <>
                    <PaperPicker
                      multiple
                      docs={ready}
                      value={ids}
                      onChange={(d) => {
                        setIds(d);
                        setDirection(null);
                      }}
                      disabled={busy || !!direction}
                    />
                    {direction ? (
                      <div className="writing-direction">
                        已绑定图谱中的原始问题与后续证据。
                        <button
                          className="text-button"
                          onClick={() => setDirection(null)}
                          disabled={busy}
                        >
                          解除关联
                        </button>
                      </div>
                    ) : (
                      <small>
                        {kind === "review"
                          ? "按所选范围计算 PageRank，合并同源版本，最多摘录排名靠前的六篇。"
                          : "不选择时从文献库按主题匹配，手选时优先取范围内排名靠前的六篇。"}
                      </small>
                    )}
                  </>
                )}
              </>
            )}
            {busy ? (
              <button
                className="button secondary"
                onClick={() => controller.current?.abort()}
              >
                <Square size={15} />
                停止生成
              </button>
            ) : (
              <button
                className="button primary"
                onClick={generate}
                disabled={!topic.trim() || (usePapers && !ready.length)}
              >
                <PenLine size={16} />
                {config.action}
              </button>
            )}
            {error && (
              <div className="soft-warn" role="alert">
                {error}
              </div>
            )}
            {items.length > 0 && (
              <div className="recent-draft">
                <div className="prompt-label">
                  <b>最近使用</b>
                </div>
                {items.slice(0, 3).map((item) => (
                  <button
                    key={item.id}
                    disabled={busy}
                    onClick={() => read(item.id)}
                  >
                    <span>
                      <small>
                        {tools[item.kind]?.title || "草稿"} ·{" "}
                        {localTime(item.updated_at)}
                      </small>
                      {brief(item.title, 55)}
                    </span>
                    <ChevronRight size={15} />
                  </button>
                ))}
              </div>
            )}
          </aside>
          <section className="studio-output">
            {busy ? (
              <div className="writing-progress" role="status">
                <Loader2 size={24} className="spin" />
                <h2>正在处理{config.title}</h2>
                {steps.slice(-8).map((s, i, arr) => (
                  <div key={s.elapsed_ms + "-" + i}>
                    {i === arr.length - 1 ? (
                      <Loader2 className="spin" size={14} />
                    ) : (
                      <Check size={15} />
                    )}
                    {s.detail}
                  </div>
                ))}
              </div>
            ) : draft ? (
              <DraftBox
                key={draft.id}
                {...{
                  draft,
                  updated,
                  notify,
                  openSource: locate,
                  restore: initial,
                  setEditing,
                }}
              />
            ) : (
              <div className="studio-empty">
                <span className="empty-stamp">
                  <config.icon size={26} />
                </span>
                <h2>{config.label}写作流程</h2>
                {config.steps.map((s, i) => (
                  <div key={i}>
                    <span>{i + 1}</span>
                    {s}
                  </div>
                ))}
                <p>
                  {usePapers
                    ? "参考书目直接从本地文献生成。原文依据可回看，手动改写后需要重新核查。"
                    : "任务完成后可在当前研究空间查看和导出结果。"}
                </p>
                <button className="text-button" onClick={sample}>
                  使用一组示例 <ArrowRight size={14} />
                </button>
              </div>
            )}
          </section>
        </div>
      )}
      {history && (
        <DraftShelf
          items={items}
          read={read}
          remove={remove}
          close={() => browse(false)}
        />
      )}
    </section>
  );
}
