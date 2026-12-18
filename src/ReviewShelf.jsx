import { useRef, useState } from "react";
import { BookOpenCheck, ExternalLink, Search, X } from "lucide-react";
import { api } from "./client";

export function ReviewShelf({ docs, openSource, notify }) {
  const ref = useRef(null);
  const [credits, setCredits] = useState([]),
    [q, setFilter] = useState("");
  async function open() {
    try {
      const data = credits.length ? credits : await api("/review/sources");
      setCredits(data);
      setFilter("");
      ref.current.showModal();
    } catch (e) {
      notify(e.message, true);
    }
  }
  const visible = credits.filter((d) =>
    [d.title, d.id, ...d.authors]
      .join(" ")
      .toLowerCase()
      .includes(q.trim().toLowerCase()),
  );
  return (
    <>
      <div className="review-hint samples-info">
        <div>
          <BookOpenCheck size={18} />
          评审示例库 · 可对读 XLNet 两版，也可以从 BERT
          开始提问。文件管理与整篇翻译请在本机版操作。
        </div>
        <button className="text-button" onClick={open}>
          样本来源与许可
        </button>
      </div>
      <dialog
        ref={ref}
        className="national-dialog review-credits"
        aria-labelledby="credit-title"
      >
        <header>
          <div>
            <span className="eyebrow">OPEN RESEARCH</span>
            <h2 id="credit-title">样本来源与许可</h2>
          </div>
          <button
            className="icon-btn"
            aria-label="关闭样本来源"
            onClick={() => ref.current.close()}
          >
            <X size={18} />
          </button>
        </header>
        <section>
          <p>
            评审库收录 {credits.length} 份按{" "}
            <a
              href="https://creativecommons.org/licenses/by/4.0/"
              rel="noreferrer"
              target="_blank"
            >
              CC BY 4.0
            </a>{" "}
            授权的论文。原始 PDF
            保持原样。分段、OCR、翻译、问答和图谱由本系统生成，使用前请核对原文。论文作者及出版方未参与本系统的评估。
          </p>
          <label className="credit-filter">
            <Search size={16} />
            <input
              type="search"
              value={q}
              onChange={(e) => setFilter(e.target.value)}
              aria-label="筛选论文来源"
              placeholder="按题名、作者或编号筛选"
            />
          </label>
          <ol>
            {visible.map((d) => {
              const doc = docs.find((item) => item.filename === d.id + ".pdf");
              return (
                <li key={d.id}>
                  <strong>{d.title}</strong>
                  <p>
                    {d.authors.join(", ")} · {d.year}
                  </p>
                  <div>
                    <small>
                      {d.credit}&emsp;{d.id}
                    </small>
                    <a href={d.source} rel="noreferrer" target="_blank">
                      出版记录 <ExternalLink size={13} />
                    </a>
                    <a href={d.rights_source} rel="noreferrer" target="_blank">
                      授权说明 <ExternalLink size={13} />
                    </a>
                    {doc && (
                      <button
                        className="text-button"
                        onClick={() => {
                          ref.current.close();
                          openSource({ doc_id: doc.id, page: 1 });
                        }}
                      >
                        阅读
                      </button>
                    )}
                  </div>
                </li>
              );
            })}
            {!visible.length && <li>没有匹配的文献。</li>}
          </ol>
        </section>
      </dialog>
    </>
  );
}
