export function space() {
  const key = "scholar-research-space";
  let id = localStorage.getItem(key);
  if (!/^[a-f0-9]{32}$/.test(id || "")) {
    id = Array.from(crypto.getRandomValues(new Uint8Array(16)), (v) =>
      v.toString(16).padStart(2, "0"),
    ).join("");
    localStorage.setItem(key, id);
  }
  return id;
}

export async function api(path, options = {}) {
  const response = await fetch("/api" + path, {
    ...options,
    headers: { "X-Research-Space": space(), ...options.headers },
  });
  if (!response.ok) {
    let reason;
    try {
      reason = (await response.json()).detail;
    } catch {
      reason = response.statusText;
    }
    if (response.status === 401) reason = "访问已过期，请从评审入口重新登录。";
    if (Array.isArray(reason)) reason = reason.map((x) => x.msg).join("、");
    throw new Error(
      typeof reason === "string" ? reason : "暂时无法完成请求，请稍后重试。",
    );
  }
  return response.json();
}

export const post = (path, data = {}, method = "POST") =>
  api(path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });

export const brief = (s, n = 58) => (s?.length > n ? s.slice(0, n) + "…" : s);
export const version = (p) => p.arxiv_id?.match(/v\d+$/)?.[0] || "";
export const label = (p) => p.title + (version(p) ? " · " + version(p) : "");

export function saveFile(name, text, type = "text/plain;charset=utf-8") {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1500);
}

export async function streamAnswer(
  payload,
  signal,
  onEvent,
  endpoint = "/ask/stream",
) {
  const response = await fetch("/api" + endpoint, {
    method: "POST",
    signal,
    headers: {
      "Content-Type": "application/json",
      "X-Research-Space": space(),
    },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(
      typeof body.detail === "string"
        ? body.detail
        : "请求未完成，请检查问题长度和文献范围。",
    );
  }
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let pending = "";
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      pending += value;
      let cut;
      while ((cut = pending.indexOf("\n")) >= 0) {
        const line = pending.slice(0, cut);
        pending = pending.slice(cut + 1);
        if (!line.trim()) continue;
        const event = JSON.parse(line);
        if (event.type === "error") throw new Error(event.message);
        if (event.type === "result") return event.result;
        if (event.type !== "ping") onEvent(event);
      }
    }
    throw new Error("连接已中断，未将未完成的内容写入结论。");
  } finally {
    await reader.cancel().catch(() => {});
  }
}
