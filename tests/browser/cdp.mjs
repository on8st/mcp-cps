// SPDX-License-Identifier: GPL-3.0-or-later
// A small browser driver for the dashboard tests: headless Chrome over the DevTools protocol, real mouse and keys.
//   node tests/browser/cdp.mjs <devtools-port> <steps.json>
// Steps (one object each): {"go": url} {"click": css | "text:Label"} {"hold": css|text, "ms": 1700} {"type": [css, text]}
// {"key": "Escape"} {"wait": ms} {"until": text, "ms": max} {"expect": text} {"absent": text} {"count": [css, n]}
// {"shot": path} {"close": true} {"eval": js} {"size": [w, h]}. Prints one line per step; exits 1 at the first failure.
import { writeFileSync } from "node:fs";
import { readFileSync } from "node:fs";

const [port, file] = process.argv.slice(2);
const steps = JSON.parse(readFileSync(file, "utf8"));
const base = `http://127.0.0.1:${port}`;
let ws, id = 0;
const waiting = new Map();

async function connect(url) {
  const tgt = await (await fetch(`${base}/json/new?${encodeURIComponent(url)}`, { method: "PUT" })).json();
  ws = new WebSocket(tgt.webSocketDebuggerUrl);
  ws.onmessage = m => { const d = JSON.parse(m.data); if (waiting.has(d.id)) { waiting.get(d.id)(d); waiting.delete(d.id); } };
  await new Promise(r => ws.onopen = r);
  await send("Page.enable"); await send("Runtime.enable");
  return tgt;
}
const send = (method, params = {}) => new Promise(r => { const i = ++id; waiting.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
async function ev(expr) {
  const d = await send("Runtime.evaluate", { expression: expr, returnByValue: true, awaitPromise: true });
  if (d.result && d.result.exceptionDetails) throw new Error(d.result.exceptionDetails.text + " " + JSON.stringify(d.result.exceptionDetails.exception?.description || ""));
  return d.result.result.value;
}
const sleep = ms => new Promise(r => setTimeout(r, ms));
// find an element by css, or "text:Label" = the smallest visible element whose own text is Label
const finder = sel => sel.startsWith("text:")
  ? `(() => { const want = ${JSON.stringify(sel.slice(5))}; const all = [...document.querySelectorAll("button,a,summary,label,.item,span,div,h2")]
      .filter(e => e.offsetParent !== null && e.textContent.trim() === want); return all[all.length - 1] || null; })()`
  : `document.querySelector(${JSON.stringify(sel)})`;
async function centre(sel) {
  for (let i = 0; i < 20; i++) {
    const r = await ev(`(() => { const e = ${finder(sel)}; if (!e) return null; e.scrollIntoView({block: "center"}); const b = e.getBoundingClientRect(); return [b.x + b.width / 2, b.y + b.height / 2]; })()`);
    if (r) return r;
    await sleep(150);
  }
  throw new Error(`not found: ${sel}`);
}
const mouse = (type, [x, y]) => send("Input.dispatchMouseEvent", { type, x, y, button: "left", clickCount: 1 });
const text = () => ev("document.body.innerText");

let tgt;
for (const s of steps) {
  const what = JSON.stringify(s);
  try {
    if (s.go) { tgt = await connect(s.go); await sleep(1200); }
    else if (s.click) { const p = await centre(s.click); await mouse("mouseMoved", p); await mouse("mousePressed", p); await mouse("mouseReleased", p); await sleep(s.ms ?? 500); }
    else if (s.hold) { const p = await centre(s.hold); await mouse("mouseMoved", p); await mouse("mousePressed", p); await sleep(s.ms ?? 1700); await mouse("mouseReleased", p); await sleep(400); }
    else if (s.type) { await ev(`(() => { const e = ${finder(s.type[0])}; e.focus(); e.value = ""; })()`); await send("Input.insertText", { text: s.type[1] }); await ev(`${finder(s.type[0])}.dispatchEvent(new Event("input", {bubbles: true}))`); await sleep(300); }
    else if (s.key) { for (const type of ["keyDown", "keyUp"]) await send("Input.dispatchKeyEvent", { type, key: s.key, code: s.key, windowsVirtualKeyCode: s.key === "Escape" ? 27 : 0 }); await sleep(400); }
    else if (s.size) { await send("Emulation.setDeviceMetricsOverride", { width: s.size[0], height: s.size[1], deviceScaleFactor: 2, mobile: s.size[0] < 600 }); await sleep(600); }
    else if (s.wait) await sleep(s.wait);
    else if (s.until) { const end = Date.now() + (s.ms ?? 10000); while (!(await text()).includes(s.until)) { if (Date.now() > end) throw new Error(`never showed: ${s.until}`); await sleep(250); } }
    else if (s.expect) { const tx = await text(); if (!tx.includes(s.expect)) throw new Error(`missing: ${s.expect}\n--- page ---\n${tx.slice(0, 1500)}`); }
    else if (s.absent) { if ((await text()).includes(s.absent)) throw new Error(`still there: ${s.absent}`); }
    else if (s.count) { const n = await ev(`document.querySelectorAll(${JSON.stringify(s.count[0])}).length`); if (n !== s.count[1]) throw new Error(`count ${s.count[0]} = ${n}, want ${s.count[1]}`); }
    else if (s.eval) { const v = await ev(s.eval); if (v === false) throw new Error(`eval false: ${s.eval}`); if (typeof v === "string") console.log("     =", v); }
    else if (s.shot) { const png = await send("Page.captureScreenshot", { format: "png", captureBeyondViewport: !!s.full }); writeFileSync(s.shot, Buffer.from(png.result.data, "base64")); }
    else if (s.close) { await fetch(`${base}/json/close/${tgt.id}`); ws.close(); await sleep(300); }
    console.log("ok  ", what);
  } catch (e) {
    console.log("FAIL", what, "\n", e.message);
    process.exit(1);
  }
}
process.exit(0);
