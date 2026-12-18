/** Check UTF-8 splits, missing or conflicting terminators, and real HTTP cancellation. */
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { once } from "node:events";
import { streamAnswer } from "../src/client.js";

const event = (type, fields = {}) => JSON.stringify({ type, ...fields }) + "\n";
const terminal = event("result", { result: { answer: "证据在第 7 页" } });
const started =
  event("start") + event("ping") + event("text", { text: "核对语句" });
const success = started + terminal;
const originalFetch = globalThis.fetch;
const previous = Object.getOwnPropertyDescriptor(globalThis, "localStorage");
Object.defineProperty(globalThis, "localStorage", {
  configurable: true,
  value: { getItem: () => "1".repeat(32) },
});
let closed = 0,
  aborted = 0;
const server = createServer((req, res) => {
  req.resume();
  res.writeHead(200, { "content-type": "application/x-ndjson" });
  res.on("close", () => {
    if (res.writableFinished) closed++;
    else aborted++;
  });
  let data = {
    "/api/ok": success,
    "/api/eof": started,
    "/api/duplicate": success + terminal,
    "/api/tail": success + '{"type"',
    "/api/error": started + event("error", { message: "有一项证据未能核实" }),
    "/api/cancel": started,
  }[req.url];
  const bytes = Buffer.from(data);
  const split = bytes.indexOf(Buffer.from("核")) + 1;
  res.write(bytes.subarray(0, split));
  res.write(bytes.subarray(split));
  setTimeout(() => res.end(), req.url.endsWith("cancel") ? 120 : 32);
});
try {
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  globalThis.fetch = (url, opts) =>
    originalFetch("http://127.0.0.1:" + server.address().port + url, opts);
  const received = [];
  const response = await streamAnswer(
    {},
    undefined,
    (e) => received.push(e),
    "/ok",
  );
  assert.equal(response.answer, "证据在第 7 页");
  assert.deepEqual(received, [
    { type: "start" },
    { type: "text", text: "核对语句" },
  ]);
  assert.equal(aborted, 0);
  assert.equal(closed, 1);
  for (const [path, reason] of [
    ["eof", /连接已中断/],
    ["tail", /连接已中断/],
    ["error", /未能核实/],
    ["duplicate", /额外记录/],
  ]) {
    await assert.rejects(
      streamAnswer({}, undefined, () => {}, "/" + path),
      reason,
    );
  }
  const controller = new AbortController();
  await assert.rejects(
    streamAnswer({}, controller.signal, () => controller.abort(), "/cancel"),
    { name: "AbortError" },
  );
  await new Promise((resolve) => setTimeout(resolve, 160));
  assert.ok(aborted >= 1);
  console.log(
    "Completed normally, decoded split characters, rejected 4 malformed/error responses and cancelled on demand.",
  );
} finally {
  server.close();
  server.closeAllConnections();
  globalThis.fetch = originalFetch;
  if (previous) Object.defineProperty(globalThis, "localStorage", previous);
  else delete globalThis.localStorage;
}
