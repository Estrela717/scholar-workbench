import { useEffect, useState } from "react";
import {
  ArrowLeft,
  ArrowUpRight,
  Calculator,
  Check,
  Download,
  Loader2,
  Search,
} from "lucide-react";
import { PaperPicker } from "./PaperPicker";
import { brief, post, saveFile } from "./client";
import "./measurements.css";

const storage = "scholar-measurements-v1";
export function priorMeasurements() {
  try {
    return JSON.parse(sessionStorage.getItem(storage) || "null");
  } catch {
    return null;
  }
}
const fmt = (v, n = 4) => Number(v.toPrecision(n)).toString();
const coords = (p) => ({ chunk: p.chunk, key: p.key });
function chartData(inputs) {
  const lo = Math.min(...inputs.map((p) => p.value - p.uncertainty));
  const hi = Math.max(...inputs.map((p) => p.value + p.uncertainty));
  if (!(hi > lo)) return null;
  const x = (v) => 64 + ((v - lo) / (hi - lo)) * 416;
  return { lo, hi, x };
}

function Intervals({ result }) {
  const data = chartData(result.inputs);
  if (!data) return null;
  const { lo, hi, x } = data;
  const [a, b] = result.inputs;
  return (
    <svg
      viewBox="0 0 535 175"
      role="img"
      aria-label={"A、B 两项估计值和对称标准不确定度，单位 " + result.unit}
    >
      {Array.from({ length: 5 }, (_, i) => {
        const val = lo + (i * (hi - lo)) / 4;
        return (
          <g key={i}>
            <line
              x1={x(val)}
              x2={x(val)}
              y1="22"
              y2="133"
              stroke="#d7e3de"
              strokeDasharray="4 4"
            />
            <text
              x={x(val)}
              y="155"
              textAnchor="middle"
              fill="#536c71"
              fontSize="13"
            >
              {fmt(val, 5)}
            </text>
          </g>
        );
      })}
      <path
        d={"M" + x(a.value) + " 47 L" + x(b.value) + " 108"}
        stroke="#a5bbb5"
        fill="none"
        strokeDasharray="4 4"
      />
      {result.inputs.map((p, i) => {
        const color = i ? "#4965ad" : "#0c7765",
          left = x(p.value - p.uncertainty),
          right = x(p.value + p.uncertainty);
        return (
          <g
            key={i}
            transform={"translate(0," + (47 + 61 * i) + ")"}
            stroke={color}
            strokeWidth="2.3"
          >
            <text
              x="14"
              y="5"
              fill={color}
              fontWeight="650"
              fontSize="16"
              stroke="none"
            >
              {i ? "B" : "A"}
            </text>
            <line x1={left} x2={right} />
            <line x1={left} x2={left} y1="-8" y2="8" />
            <line x1={right} x2={right} y1="-8" y2="8" />
            <circle cx={x(p.value)} r="6" fill={color} stroke="white" />
            <text
              x={x(p.value)}
              y="-15"
              textAnchor="middle"
              fill={color}
              stroke="none"
              fontWeight="600"
              fontSize="14"
            >
              {fmt(p.value, 6)}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

function Result({ data }) {
  return (
    <div className="measure-result" aria-live="polite">
      <div className="measure-metrics">
        <span>
          差值 B − A<b>{fmt(data.delta, 6)}</b>
          {data.unit}
        </span>
        <span>
          合成标准不确定度<b>{fmt(data.combined, 5)}</b>
          {data.unit}
        </span>
        <span>
          标准化差值<b>{fmt(data.ratio, 4)}</b>|Δ| / u(Δ)
        </span>
      </div>
      <div className="measure-plot">
        <div>
          <b>{data.quantity} · 估计值与误差棒</b>
          <small>± 1 个标准不确定度 · {data.unit}</small>
          <Intervals result={data} />
        </div>
        <div>
          <b>相关性对结果的影响</b>
          <small>假定相关系数 ρ 改变，其余输入不变</small>
          {data.sensitivity.map((r) => (
            <div className="measure-alt" key={r.rho}>
              <span>ρ = {r.rho}</span>
              <i>
                <span
                  style={{
                    width:
                      (r.ratio /
                        Math.max(
                          ...data.sensitivity.map((row) => row.ratio),
                          1e-20,
                        )) *
                        100 +
                      "%",
                  }}
                />
              </i>
              <strong>{fmt(r.ratio, 4)}</strong>
            </div>
          ))}
          <small>每条横线表示相应的标准化差值。</small>
        </div>
      </div>
      <div className="measure-formula">
        <p>{data.formula}</p>
        <p>{data.caveat}</p>
        <div>
          <a href={data.reference} target="_blank" rel="noreferrer">
            误差传播依据 · NIST TN 1297 <ArrowUpRight size={14} />
          </a>
          <button
            className="text-button"
            onClick={() =>
              saveFile(
                "知研-数值复算.json",
                JSON.stringify(data, null, 2),
                "application/json",
              )
            }
          >
            <Download size={15} />
            导出原值与计算记录
          </button>
        </div>
      </div>
    </div>
  );
}

function SourceCard({ paper, current, idx, choose, open }) {
  const code = idx ? "B" : "A";
  return (
    <article className="measure-card">
      <header>
        <b>{code}</b>
        <h3 title={paper.title}>{brief(paper.title, 78)}</h3>
        {current && (
          <button type="button" onClick={() => open(current)}>
            第 {current.page} 页 <ArrowUpRight size={14} />
          </button>
        )}
      </header>
      {!current ? (
        <p className="measure-error">
          没有找到含 ± 的对称测量值。可打开原文核查公式和表格。
        </p>
      ) : (
        <>
          <div>
            <strong>
              {current.symbol ? current.symbol + " = " : ""}
              {current.match}
            </strong>
            <span>{current.unit || "待确认单位"}</span>
          </div>
          <blockquote>
            {current.before.length >= 145 && "…"}
            {current.before}
            <mark>{current.match}</mark>
            {current.after}
            {current.after.length >= 155 && "…"}
          </blockquote>
          <footer>
            <span>
              共 {paper.total} 处 · 显示前 {paper.items.length} 处
            </span>
            <select
              aria-label={code + " 原文测量值"}
              value={current.key}
              onChange={(e) =>
                choose(paper.items.find((r) => r.key === e.target.value))
              }
            >
              {paper.items.map((r) => (
                <option key={r.key} value={r.key}>
                  {r.symbol + " " + r.match + " " + r.unit + " · p." + r.page}
                </option>
              ))}
            </select>
          </footer>
          {!!current.warnings.length && (
            <p className="measure-error">
              {current.warnings.join("、")}，此项仅供查阅。
            </p>
          )}
        </>
      )}
    </article>
  );
}

export function MeasurementPanel({ initial, ready, close, openSource }) {
  const [scope, setScope] = useState(initial.scope || []),
    [query, setQuery] = useState(initial.query || "");
  const [papers, setPapers] = useState([]),
    [values, setValues] = useState([]),
    [result, setResult] = useState(null);
  const [label, setLabel] = useState(""),
    [unit, setUnit] = useState(""),
    [rho, setRho] = useState("0");
  const [confirmed, setConfirmed] = useState(false),
    [standard, setStandard] = useState(false);
  const [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const planck = ready.find((p) => p.arxiv_id?.startsWith("1807.06209")),
    shoes = ready.find((p) => p.arxiv_id?.startsWith("2112.04510"));
  const hasPair = values.length === 2 && values.every(Boolean);
  const conflict =
    hasPair &&
    values[0].unit &&
    values[1].unit &&
    values[0].unit !== values[1].unit;
  const flagged = hasPair && values.some((v) => v.warnings.length > 0);
  function clear() {
    setError("");
    setConfirmed(false);
    setStandard(false);
    setResult(null);
  }
  function reset() {
    clear();
    setPapers([]);
    setValues([]);
    setRho("0");
  }
  function choose(next) {
    clear();
    setValues(next);
    const both = next[0]?.symbol && next[0]?.symbol === next[1]?.symbol;
    setLabel(both ? next[0].symbol : "");
    setUnit(next[0]?.unit || next[1]?.unit || "");
  }
  async function find(ids = scope, term = query, keys = []) {
    reset();
    setBusy(true);
    try {
      const response = await post("/measurements", {
        doc_ids: ids,
        query: term.trim().slice(0, 180),
      });
      if (response.papers.length !== 2)
        throw new Error("部分文献尚未就绪，请重新选择两篇已解析论文。");
      setPapers(response.papers);
      choose(
        response.papers.map(
          (p, i) => p.items.find((r) => r.key === keys[i]) || p.items[0],
        ),
      );
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    sessionStorage.removeItem(storage);
    if (initial.scope?.length === 2 && (initial.query || initial.keys))
      find(initial.scope, initial.query || "", initial.keys || []);
  }, []);
  async function calculate() {
    setResult(null);
    setError("");
    setBusy(true);
    try {
      const data = await post("/measurements/compare", {
        first: coords(values[0]),
        second: coords(values[1]),
        quantity: label.trim(),
        unit: unit.trim(),
        rho: Number(rho),
        comparable: confirmed,
        standard_uncertainty: standard,
      });
      setResult(data);
      requestAnimationFrame(() =>
        document
          .querySelector(".measure-result")
          ?.scrollIntoView({ block: "nearest", behavior: "smooth" }),
      );
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  function open(v) {
    sessionStorage.setItem(
      storage,
      JSON.stringify({ scope, query, keys: values.map((r) => r?.key) }),
    );
    openSource({ ...v, id: v.chunk });
  }
  function example() {
    const ids = [planck.id, shoes.id];
    setQuery("H0");
    setScope(ids);
    find(ids, "H0");
  }
  return (
    <section className="measure-lab">
      <header className="study-heading">
        <div>
          <span className="eyebrow">MEASUREMENT CHECK</span>
          <h1>数值复算</h1>
        </div>
        <button
          className="button secondary small"
          onClick={() => {
            sessionStorage.removeItem(storage);
            close();
          }}
        >
          <ArrowLeft size={15} />
          返回文献问答
        </button>
      </header>
      <div className="measure-controls">
        <PaperPicker
          docs={ready}
          value={scope}
          disabled={busy}
          max={2}
          onChange={(ids) => {
            setScope(ids);
            reset();
          }}
          multiple
          allLabel="选择两篇文献"
        />
        <form
          onSubmit={(e) => {
            e.preventDefault();
            find();
          }}
        >
          <input
            aria-label="测量对象或符号"
            disabled={busy}
            placeholder="输入测量对象或原文符号，如 H0"
            maxLength={180}
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              reset();
            }}
          />
          <button
            className="button primary small"
            disabled={busy || scope.length !== 2}
          >
            {busy ? (
              <Loader2 className="spin" size={16} />
            ) : (
              <Search size={16} />
            )}
            查找原值
          </button>
        </form>
      </div>
      {error && (
        <p className="measure-error" role="alert">
          {error}
        </p>
      )}
      {!papers.length && !busy && (
        <article className="measure-intro">
          <span>
            <Calculator size={24} />
          </span>
          <h2>两篇文章的测量结果相差多少？</h2>
          <p>
            从正文定位形如 x ± u
            的对称测量值。先核对研究对象、单位和误差定义，再计算差值及其不确定度。
          </p>
          {planck && shoes && (
            <button className="button secondary" onClick={example}>
              试算两篇论文中的哈勃常数 <ArrowUpRight size={15} />
            </button>
          )}
        </article>
      )}
      <div className="measure-sources">
        {papers.map((p, i) => (
          <SourceCard
            key={p.doc_id}
            paper={p}
            current={values[i]}
            idx={i}
            open={open}
            choose={(v) => choose(values.map((q, j) => (i === j ? v : q)))}
          />
        ))}
      </div>
      {conflict && (
        <p className="measure-error">
          两项原文单位不同，无法直接比较。请重新选择相同量纲、相同单位的测量值。
        </p>
      )}
      {hasPair && !conflict && !flagged && (
        <div className="measure-settings">
          <div className="measure-variables">
            <label>
              测量对象
              <input
                aria-label="测量对象"
                disabled={busy}
                value={label}
                maxLength={80}
                placeholder="同一物理量或指标"
                onChange={(e) => {
                  clear();
                  setLabel(e.target.value);
                }}
              />
            </label>
            <label>
              共同单位
              <input
                aria-label="共同单位"
                disabled={busy || !!values[0].unit || !!values[1].unit}
                value={unit}
                maxLength={35}
                placeholder="由原文确认，或注明无量纲"
                onChange={(e) => {
                  clear();
                  setUnit(e.target.value);
                }}
              />
            </label>
            <label>
              相关系数 ρ
              <input
                type="number"
                disabled={busy}
                min="-1"
                max="1"
                step="0.01"
                value={rho}
                onChange={(e) => {
                  setRho(e.target.value);
                  setResult(null);
                }}
              />
            </label>
            <button
              className="button primary"
              disabled={
                busy ||
                !confirmed ||
                !standard ||
                !unit.trim() ||
                !label.trim() ||
                !rho ||
                Math.abs(Number(rho)) > 1
              }
              onClick={calculate}
            >
              {result ? <Check size={16} /> : <Calculator size={16} />}
              {result ? "已复算" : "复算差值"}
            </button>
          </div>
          <div className="measure-checks">
            <label>
              <input
                type="checkbox"
                disabled={busy}
                checked={confirmed}
                onChange={(e) => {
                  setConfirmed(e.target.checked);
                  setResult(null);
                }}
              />
              已核对对象、测量条件和单位可比
            </label>
            <label>
              <input
                type="checkbox"
                disabled={busy}
                checked={standard}
                onChange={(e) => {
                  setStandard(e.target.checked);
                  setResult(null);
                }}
              />
              按对称的标准不确定度（1σ）计算
            </label>
          </div>
          <p>
            ρ = 0
            表示假设两项误差不相关。若共享样本或标定，请核查相关性。使用不同模型时，结果仅供条件性比较。
          </p>
        </div>
      )}
      {result && <Result data={result} />}
    </section>
  );
}
