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
