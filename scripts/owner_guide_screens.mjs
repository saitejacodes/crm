// Screenshots of the demo (demo data only, never real members) at 360x780 for docs/OWNER_GUIDE.md.
// Uses the Chrome already installed on a Mac; no packages. From the repository root:
//   (cd frontend && VITE_DEMO=1 npx vite build --outDir ../dist-demo)
//   python3 scripts/spa_server.py dist-demo &      # serves it on 127.0.0.1:5198
//   node scripts/owner_guide_screens.mjs docs/screens
//   kill %1
import { spawn } from "node:child_process";
import { writeFileSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
const OUT = process.argv[2], BASE = "http://127.0.0.1:5198";
const chrome = spawn("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", [
  "--headless=new", "--remote-debugging-port=9333", "--no-first-run", "--no-default-browser-check",
  `--user-data-dir=${mkdtempSync(tmpdir() + "/shots-")}`, "about:blank"], { stdio: "ignore" });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let ws, id = 0; const waiting = new Map();
try {
  let targets;
  for (let i = 0; i < 50; i++) { try { targets = await (await fetch("http://127.0.0.1:9333/json/list")).json(); if (targets.length) break; } catch {} await sleep(200); }
  const page = targets.find((t) => t.type === "page");
  ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((r) => ws.addEventListener("open", r));
  ws.addEventListener("message", (e) => { const m = JSON.parse(e.data); if (m.id && waiting.has(m.id)) { waiting.get(m.id)(m); waiting.delete(m.id); } });
  const send = (method, params = {}) => new Promise((r) => { const i = ++id; waiting.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
  const js = async (expr) => { const r = await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true }); return r.result?.result?.value; };
  const click = async (text, sel = "button, a, [role=button], div, span") => {
    const ok = await js(`(() => { const t = ${JSON.stringify(text)}; const els = [...document.querySelectorAll(${JSON.stringify(sel)})].filter(e => e.offsetParent !== null);
      const el = els.find(e => e.innerText && e.innerText.trim() === t) || els.find(e => e.children.length === 0 && e.innerText && e.innerText.trim().startsWith(t)) || els.find(e => e.innerText && e.innerText.trim().startsWith(t));
      if (!el) return false; el.click(); return true; })()`);
    if (!ok) throw new Error("not found: " + text); await sleep(900);
  };
  const go = async (hash) => { await js(`location.hash = ${JSON.stringify(hash)}`); await sleep(1300); };
  const shot = async (name) => { const r = await send("Page.captureScreenshot", { format: "png" }); writeFileSync(`${OUT}/${name}.png`, Buffer.from(r.result.data, "base64")); console.log("saved", name); };
  const closeSheet = async () => { await js(`[...document.querySelectorAll("button")].find(b => b.innerText.trim() === "Close")?.click()`); await sleep(600); };

  await send("Page.enable"); await send("Runtime.enable");
  await send("Emulation.setDeviceMetricsOverride", { width: 360, height: 780, deviceScaleFactor: 2, mobile: true });
  await send("Page.navigate", { url: BASE + "/#/login" }); await sleep(2500);
  await click("Owner", "button"); await sleep(1500);

  const fresh = async (hash) => {
    await send("Page.navigate", { url: BASE + "/" + hash }); await sleep(300); await send("Page.reload"); await sleep(2200);
    await js(`(() => { const st = document.createElement("style"); st.textContent = ".shots-hide{display:none!important}"; document.head.append(st);
      [...document.querySelectorAll("button")].filter(b => b.innerText.trim() === "Demo").forEach(b => b.classList.add("shots-hide")); })()`);
  };
  await fresh("#/");
  await js(`[...document.querySelectorAll("button")].find(b => b.innerText.trim() === "Not now")?.click()`); await sleep(600);
  await fresh("#/"); await shot("1-today");
  await click("+ Add member", "button"); await sleep(1200); await shot("2-add-member-qr");
  await fresh("#/"); await click("Check and approve"); await sleep(800);
  await js(`[...document.querySelectorAll("*")].find(e => e.children.length <= 2 && e.innerText?.startsWith("Plan and payment"))?.scrollIntoView({block: "start"})`); await sleep(500);
  await shot("3-approve");
  await fresh("#/"); await js(`[...document.querySelectorAll("button")].filter(b => b.offsetParent && b.innerText.trim() === "Renew")[0]?.click()`); await sleep(1200); await shot("4-renew");
  await fresh("#/"); await click("Send today's reminders", "button"); await sleep(1200); await shot("5-reminder-round");
  await fresh("#/payments"); await shot("6-payments");
  await fresh("#/machine"); await shot("7-machine");
} finally { try { ws?.close(); } catch {} chrome.kill(); }
