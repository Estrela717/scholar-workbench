// Strict opt-in transfer from a PDF table to the chart studio.
export const clean = (v) =>
  String(v ?? "")
    .replaceAll(/\s+/g, " ")
    .trim();
const number = /^[-+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?$/;
export function scalar(v) {
  // Never treat a flattened power, interval, "<5", or a dash as a number.
  const s = clean(v)
    .replace(/[%％]$/, "")
    .trim();
  return (
    number.test(s) && Number.isFinite(Number(s)) && Math.abs(Number(s)) <= 1e100
  );
}

export function csvRow(row) {
  return row
    .map((v) => {
      const s = String(v ?? "");
      const prefix = /^[\s\uFEFF]*[=+@-]/.test(s) && !scalar(s) ? "'" : "";
      return '"' + prefix + s.replaceAll('"', '""') + '"';
    })
    .join(",");
}

function initialColumns(values) {
  if (!values.length) return [];
  return values[0]
    .map((_, i) => i)
    .filter(
      (i) => i !== 0 && values.filter((row) => scalar(row[i])).length >= 2,
    )
    .slice(0, 2);
}

export function initialTable(table) {
  const cols = Math.min(40, table.col_count);
  const rows = table.rows.map((row) =>
    Array.from({ length: cols }, (_, i) => clean(row[i])),
  );
  const ys = initialColumns(rows);
  const first = rows.findIndex((row) => ys.some((i) => scalar(row[i])));
  const headers = rows.slice(0, Math.max(first, 0));
  const names = rows[0].map((_, j) => {
    let name = [...headers]
      .reverse()
      .map((row) => row[j])
      .find((s) => s && !scalar(s) && s.length < 60);
    if (!name) name = j === 0 ? "类别" : "指标 " + (j + 1);
    return name;
  });
  const unique = names.map((name, j) =>
    names.filter((n) => n === name).length > 1 ? name + " · " + (j + 1) : name,
  );
  return { rows, names: unique, x: 0, ys };
}

export function validRow(row, x, ys) {
  return Boolean(
    ys.length && clean(row[x]) && ys.every((col) => scalar(row[col])),
  );
}

export function selectedTable(rows, names, indices, x, ys) {
  if (!ys.length || ys.length > 8) throw new Error("请选择 1 至 8 个指标。");
  const cols = [x, ...ys];
  if (new Set(cols).size !== cols.length)
    throw new Error("类别列不能同时作为指标。");
  const keys = cols.map((c) => clean(names[c]).normalize("NFKC"));
  if (
    keys.some((k) => !k || k.length > 90) ||
    new Set(keys).size !== keys.length
  )
    throw new Error("请为每个选中列填写不同的名称。");
  const result = indices.map((i) => cols.map((c) => clean(rows[i][c])));
  if (result.length < 2) throw new Error("至少勾选两行有效数据。");
  if (indices.some((i) => !validRow(rows[i], x, ys)))
    throw new Error("选中行中有空值或非数值。请核对、修正或取消勾选。");
  for (let j = 1; j < cols.length; j++) {
    const units = new Set(result.map((row) => /[%％]$/.test(row[j])));
    if (units.size > 1) throw new Error("同一指标不可混用百分数与普通数值。");
  }
  const csv = "\uFEFF" + [keys, ...result].map(csvRow).join("\r\n");
  return { cols, keys, values: result, csv };
}

export function proofRecord({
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
}) {
  const source = {
    doc_id: doc.id,
    title: doc.title,
    filename: doc.filename,
    sha256: doc.sha256,
    arxiv_id: doc.arxiv_id || "",
    doi: doc.doi || "",
    page,
    table_at_page: index + 1,
    printed_number: table.printed_number || null,
    mode: table.mode,
    bbox: table.bbox,
  };
  const edits = [];
  rows.forEach((row, n) =>
    row.forEach((s, j) => {
      if (clean(table.rows[n]?.[j]) !== s)
        edits.push({
          row: n + 1,
          col: j + 1,
          before: clean(table.rows[n]?.[j]),
          after: s,
        });
    }),
  );
  return {
    format: "scholar-table-v1",
    source,
    coordinate_system:
      "PDF points, top-left origin, [left,top,right,bottom], rows and columns 1-based",
    checked_by_user: true,
    input_rows: table.rows.length,
    included: indices.map((i) => i + 1),
    excluded: rows.map((_, i) => i + 1).filter((n) => !indices.includes(n - 1)),
    fields: [x, ...ys].map((c, j) => ({
      col: c + 1,
      title: names[c],
      role: j ? "value" : "label",
    })),
    edits,
    cells: indices.map((n, row) =>
      selected.cols.map((col, j) => ({
        row: n + 1,
        col: col + 1,
        recognized: table.rows[n][col] ?? null,
        value: selected.values[row][j],
        bbox: table.cell_boxes?.[n]?.[col] || null,
        flagged: !!table.uncertain_cells?.[n]?.[col],
      })),
    ),
  };
}
