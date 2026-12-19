import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { ArrowRight, BookOpen, Download, Scale, X } from "lucide-react";
import { saveFile } from "./client";
import { MAX_EXACT, portableGraph, sensitivity } from "./influence";
import "./influence.css";

function shiftText(n) {
  return n ? (n > 0 ? "上升 " : "下降 ") + Math.abs(n) + " 位" : "不变";
}
function Check({ graph, active, close, openSource, pick }) {
  const dialog = useRef(null);
  const data = useMemo(() => sensitivity(graph), [graph]);
  const names = useMemo(
    () => new Map(graph.nodes.map((n) => [n.id, n])),
    [graph],
  );
  const ordered = useMemo(
    () =>
      [...data.values()].sort((a, b) => a.rank - b.rank || b.score - a.score),
    [data],
  );
  const [focus, setFocus] = useState(active.id);
  const [omit, hide] = useState(null);
  const stat = data.get(focus) || ordered[0];
  const chosen = names.get(stat.id);
  const target = stat.runs.find((r) => r.removed === omit) || stat.runs[0];
  const excluded = names.get(target.removed);
  const edge = graph.edges.find(
    (e) => e.target === stat.id && e.source === target.removed,
  );
  const highlight = ordered
    .slice()
    .sort((a, b) => b.worst - a.worst || b.changed - a.changed)[0];
  const jump = (id) => {
    setFocus(id);
    hide(null);
  };
  const box = useRef(null);
  useEffect(() => {
    const node = dialog.current;
    node.showModal();
    return () => node.close();
  }, []);
  useEffect(() => {
    if (box.current) box.current.scrollTop = 0;
  }, [stat.id]);
  const download = () => {
    const json = JSON.stringify(portableGraph(graph, data), null, 2);
    saveFile("知研-引用排名复算.json", json, "application/json;charset=utf-8");
  };
  return createPortal(
    <dialog
      ref={dialog}
      className="influence"
      aria-label="排名敏感性"
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
    >
      <header>
        <div>
          <span>
            引用图谱 / {graph.nodes.length} 篇 · {graph.edges.length} 条引用
          </span>
          <h2>少一篇文献，排名会变吗？</h2>
        </div>
        <button
          className="icon-btn"
          aria-label="关闭排名敏感性"
          onClick={close}
        >
          <X size={19} />
        </button>
      </header>
      <div className="influence-body">
        <div className="influence-target">
          <label>
            <span>观察对象</span>
            <select
              aria-label="观察论文"
              value={stat.id}
              onChange={(e) => jump(e.target.value)}
            >
              {ordered.map((r) => (
                <option value={r.id} key={r.id}>
                  {r.rank} · {names.get(r.id).title}
                </option>
              ))}
            </select>
          </label>
          {highlight.worst > 0 && (
            <button className="text-button" onClick={() => jump(highlight.id)}>
              看变动最大的论文 <ArrowRight size={14} />
            </button>
          )}
        </div>
        <p className="influence-basis">
          固定所选论文，依次从计算中移除其余每一篇。重新计算
          PageRank，原文库保持不变。
        </p>
        <dl className="influence-summary" aria-live="polite">
          <div>
            <dt>当前排名</dt>
            <dd>
              第 {stat.rank} <small>/ {graph.nodes.length}</small>
            </dd>
          </div>
          <div>
            <dt>移除后的排名</dt>
            <dd>
              {stat.min === stat.max
                ? "第 " + stat.min
                : stat.min + " – " + stat.max}{" "}
              <small>名</small>
            </dd>
          </div>
          <div>
            <dt>相对名次不变</dt>
            <dd>
              {stat.stationary} <small>/ {stat.runs.length} 次</small>
            </dd>
          </div>
          <div>
            <dt>最大相对变动</dt>
            <dd>
              {stat.worst} <small>位</small>
            </dd>
          </div>
        </dl>
        <div className="influence-grid">
          <section>
            <div className="impact-labels">
              <strong>试着移除</strong>
              <span>可比原序 → 新序</span>
              <span>相对名次</span>
            </div>
            <div ref={box} className="influence-list">
              {stat.runs.map((r) => {
                const n = names.get(r.removed);
                return (
                  <button
                    key={n.id}
                    title={n.title}
                    aria-pressed={target === r}
                    onClick={() => hide(n.id)}
                  >
                    <b>{n.title}</b>
                    <span>
                      {r.before} <ArrowRight size={13} /> {r.after}
                    </span>
                    <em
                      className={r.shift > 0 ? "up" : r.shift < 0 ? "down" : ""}
                    >
                      {shiftText(r.shift)}
                    </em>
                  </button>
                );
              })}
            </div>
          </section>
          <section className="impact-explained" aria-live="polite">
            <small>本次移除</small>
            <h3>{excluded.title}</h3>
            <p>
              <strong>{chosen.title.split(/[:：]/)[0]}</strong> 在相同的{" "}
              {graph.nodes.length - 1} 篇中排第 {target.before}，重算后为第{" "}
              {target.after}。
            </p>
            {edge ? (
              <>
                <p>
                  这篇文献直接引用了观察对象。移除前，此边传入的分值为{" "}
                  <b>{target.fromCiting.toFixed(5)}</b>。
                </p>
                <button
                  className="text-button"
                  onClick={() => {
                    close();
                    openSource({
                      doc_id: edge.source,
                      page: edge.page,
                      id: edge.chunk_id,
                    });
                  }}
                >
                  <BookOpen size={15} /> 查看第 {edge.page} 页书目
                </button>
              </>
            ) : (
              <p>
                未识别出它对观察对象的直接引用。其他节点的分数和排序也会随图结构变化。
              </p>
            )}
            <div className="influence-scale">
              <span>
                原图 PageRank<b>{stat.score.toFixed(5)}</b>
              </span>
              <ArrowRight size={17} />
              <span>
                重算后<b>{target.score.toFixed(5)}</b>
              </span>
            </div>
          </section>
        </div>
        <details>
          <summary>计算口径与局限</summary>
          <p>
            计算覆盖上方选文范围内的完整合并图，包含孤立点。前后都排除移除项再比较名次，避免仅因少了一位竞争者就误判排序变化。先按六位小数比较，分数相同并列，下一名跳过并列数。观察对象不参与移除。
          </p>
          <p>
            阻尼系数为 0.85，无出边节点均匀分配。直接传入值等于 0.85 ×
            引用者得分 ÷
            引用者出度，不能用它代替重算。节点数量不同会改变分数基准。逐篇移除只测局部敏感性，未估计全领域排名或统计置信度。
          </p>
        </details>
      </div>
      <footer>
        <button className="text-button" onClick={download}>
          <Download size={15} /> 导出复算记录
        </button>
        <button
          className="button primary small"
          onClick={() => {
            pick(chosen);
            close();
          }}
        >
          回图谱查看 <ArrowRight size={14} />
        </button>
      </footer>
    </dialog>,
    document.body,
  );
}

export function InfluenceCheck({ graph, active, openSource, pick }) {
  const [opened, show] = useState(false);
  if (graph.nodes.length < 3 || !graph.edges.length) return null;
  if (graph.nodes.length > MAX_EXACT)
    return <p className="muted">选入 3 到 {MAX_EXACT} 篇可复算排名变化。</p>;
  return (
    <>
      <button
        className="button secondary small influence-open"
        onClick={() => show(true)}
      >
        <Scale size={15} /> 排名敏感性
      </button>
      {opened && (
        <Check
          {...{ graph, active, openSource, pick }}
          close={() => show(false)}
        />
      )}
    </>
  );
}
