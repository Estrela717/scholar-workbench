import { useEffect, useRef, useState } from "react";
import { BookMarked, Check, ChevronDown, Search, X } from "lucide-react";
import { brief, label, version } from "./client";

export function PaperPicker({
  docs,
  value = [],
  onChange,
  multiple = false,
  disabled = false,
  allLabel = "全部已解析文献",
  max = 30,
}) {
  const [open, setOpen] = useState(false),
    [search, setSearch] = useState("");
  const root = useRef(null);
  useEffect(() => {
    const close = (e) => {
      if (!root.current?.contains(e.target)) setOpen(false);
    };
    const escape = (e) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("pointerdown", close);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("pointerdown", close);
      document.removeEventListener("keydown", escape);
    };
  }, []);
  if (!multiple)
    return (
      <div className="doc-selector">
        <select
          aria-label="当前文献"
          value={value || ""}
          onChange={(e) => onChange(e.target.value)}
          disabled={disabled}
        >
          <option value="" disabled>
            选择一篇文献
          </option>
          {docs.map((d) => (
            <option key={d.id} value={d.id}>
              {label(d)}
            </option>
          ))}
        </select>
      </div>
    );
  const records = value
    .map((id) => docs.find((p) => p.id === id))
    .filter(Boolean);
  const matches = docs.filter((p) =>
    (label(p) + " " + p.filename + " " + p.authors + " " + p.arxiv_id)
      .toLowerCase()
      .includes(search.trim().toLowerCase()),
  );
  function toggle(id) {
    onChange(
      value.includes(id) ? value.filter((i) => i !== id) : [...value, id],
    );
  }
  return (
    <div className="paper-pick" ref={root}>
      <button
        type="button"
        className="pick-toggle"
        disabled={disabled}
        onClick={() => setOpen(!open)}
        aria-expanded={open}
      >
        <BookMarked size={16} />
        <span>
          {value.length
            ? "已选 " + value.length + " 篇"
            : allLabel + " · " + docs.length}
        </span>
        <ChevronDown size={15} />
      </button>
      {records.length > 0 && (
        <div className="pick-chips">
          {records.map((p) => (
            <button
              type="button"
              key={p.id}
              onClick={() => toggle(p.id)}
              disabled={disabled}
              title={"移除 " + label(p)}
            >
              {brief(p.title, 25)} {version(p)}
              <X size={13} />
            </button>
          ))}
        </div>
      )}
      {open && !disabled && (
        <div className="pick-menu">
          <label>
            <Search size={15} />
            <input
              autoFocus
              value={search}
              placeholder="搜标题、版本、作者或编号"
              onChange={(e) => setSearch(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") e.preventDefault();
              }}
            />
          </label>
          <div className="pick-scroll">
            {matches.map((p) => (
              <button
                type="button"
                key={p.id}
                aria-pressed={value.includes(p.id)}
                onClick={() => toggle(p.id)}
                disabled={value.length >= max && !value.includes(p.id)}
              >
                <i>{value.includes(p.id) && <Check size={13} />}</i>
                <span>
                  {p.title}
                  <small>
                    {p.arxiv_id || p.filename} · {p.page_count} 页
                  </small>
                </span>
              </button>
            ))}
            {!matches.length && <p>没有匹配的文献</p>}
          </div>
          <div className="pick-end">
            <button type="button" onClick={() => onChange([])}>
              清空选择
            </button>
            <button
              type="button"
              onClick={() => {
                setOpen(false);
                setSearch("");
              }}
            >
              完成
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
