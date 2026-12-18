import katex from "katex";

// Normalize display wrappers for KaTeX only. Preserve the original LaTeX for
// inspection, editing and export, including any line or equation labels.
function unwrap(latex) {
  const source = latex.trim();
  const blocks = [...source.matchAll(/\$\$([\s\S]*?)\$\$|\\\[([\s\S]*?)\\\]/g)];
  if (
    blocks.length > 1 &&
    source.replace(/\$\$([\s\S]*?)\$\$|\\\[([\s\S]*?)\\\]/g, "").trim() === ""
  ) {
    return (
      "\\begin{gathered}" +
      blocks.map((m) => (m[1] ?? m[2]).trim()).join(" \\\\ ") +
      "\\end{gathered}"
    );
  }
  return source
    .replace(/^\$\$?|\$\$?$/g, "")
    .replace(/^\\\[|\\\]$/g, "")
    .replace(/\\(?:begin|end)\{equation\*?\}/g, "")
    .replace(/\\(begin|end)\{align\*?\}/g, "\\$1{aligned}")
    .replace(/\\(begin|end)\{gather\*?\}/g, "\\$1{gathered}");
}

export function typeset(latex) {
  if (!latex?.trim() || latex.length > 6000) return null;
  try {
    return katex.renderToString(unwrap(latex), {
      displayMode: true,
      throwOnError: true,
      trust: false,
      strict: "error",
      maxExpand: 500,
      maxSize: 24,
    });
  } catch {
    return null;
  }
}

// Compare only a few checkable features of KaTeX's MathML. Never mark a
// transcription as verified just because two decoders agree.
function fingerprint(latex) {
  const html = typeset(latex);
  if (!html) return null;
  const doc = new DOMParser().parseFromString(html, "text/html");
  const root = doc.querySelector("math semantics")?.firstElementChild;
  if (!root) return null;
  function sorted(parts) {
    return parts
      .map((p) => (p?.textContent || "").replace(/[\s\u2061-\u2064]/g, ""))
      .sort()
      .join(" | ");
  }
  const sub = [...root.querySelectorAll("msub,msubsup")];
  const sup = [...root.querySelectorAll("msup,msubsup")];
  return {
    等号数量: (root.textContent.match(/=/g) || []).length,
    下标: sorted(sub.map((p) => p.children[1])),
    指数或上标: sorted(sup.map((p) => p.lastElementChild)),
    根号: sorted([...root.querySelectorAll("msqrt,mroot")]),
    分母: sorted(
      [...root.querySelectorAll("mfrac")].map((p) => p.lastElementChild),
    ),
  };
}

export function differences(choices) {
  const candidates = choices.filter((c) => !c.reviewed);
  if (candidates.length !== 2) return [];
  const [a, b] = candidates.map((r) => fingerprint(r.latex));
  if (!a || !b) return ["排版语法"];
  return Object.keys(a).filter((key) => a[key] !== b[key]);
}
