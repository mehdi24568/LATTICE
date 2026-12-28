"use strict";
// Records the guided demo from the running application: screenshots, a captioned video and frames for a GIF.
// Used by scripts/record.ps1. Every click and drag below goes through the real interface; captions and the pointer are
// drawn beside and over the captured picture, never into the application.
const { BrowserWindow, session } = require("electron");
const http = require("node:http");
const fs = require("node:fs");
const path = require("node:path");

const W = 1600, H = 840, STRIP = 60; // the video is the application picture with a caption strip below

module.exports = async ({ win, app }) => { // the window draws offscreen, so nothing appears on the desktop
  const dir = process.env.LATTICE_RECORD, only = process.env.LATTICE_RECORD_ONLY; // "shots" or "video"
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const js = (code) => win.webContents.executeJavaScript(code, true);
  const until = async (code, s = 60) => { for (let i = 0; i < s * 5; i++) { if (await js(`!!(${code})`)) return; await wait(200); } throw new Error("timed out: " + code); };
  const find = (what) => `(${what.startsWith("text=") ? `[...document.querySelectorAll('button,a')].find((e) => e.innerText.trim() === ${JSON.stringify(what.slice(5))})` : `document.querySelector(${JSON.stringify(what)})`})`;
  const zoom = () => win.webContents.getZoomFactor();
  const centre = async (what, fx = 0.5, fy = 0.5) => { const z = zoom(), r = await js(`(() => { const r = ${find(what)}.getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; })()`); return [(r[0] + r[2] * fx) * z, (r[1] + r[3] * fy) * z]; };
  const send = (type, x, y, more) => win.webContents.sendInputEvent({ type, x: Math.round(x), y: Math.round(y), ...more });
  const goto = async (hash, mark) => { await js(`location.hash = ${JSON.stringify(hash)}; 0`); await until(`document.querySelector(${JSON.stringify(mark)})`); };
  const scroll = (y, ms = 700) => js(`(async () => { const e = document.querySelector('.stage'), a = e.scrollTop, b = Math.min(${y}, e.scrollHeight), t0 = performance.now(); for (;;) { const t = Math.min(1, (performance.now() - t0) / ${ms}); e.scrollTop = a + (b - a) * (t * t * (3 - 2 * t)); if (t === 1) break; await new Promise((r) => setTimeout(r, 16)); } })()`);
  const top = (what) => js(`(() => { const e = ${find(what)}, s = document.querySelector('.stage'); return e.getBoundingClientRect().top - s.getBoundingClientRect().top + s.scrollTop - 14; })()`);
  let at = [W * 0.6, H * 0.6], fail, t0 = 0;
  const log = [], frames = [], note = (e) => { if (t0) log.push({ t: Date.now() - t0, ...e }); };
  const move = async (x, y, ms = 550, drag = false) => {
    const [a, b] = at, n = Math.max(2, Math.round(ms / 25));
    for (let i = 1; i <= n; i++) {
      const t = i / n, s = t * t * (3 - 2 * t);
      at = [a + (x - a) * s, b + (y - b) * s];
      send("mouseMove", ...at, drag ? { button: "left", modifiers: ["leftButtonDown"] } : {});
      note({ p: [at[0] / W, at[1] / H] });
      await wait(25);
    }
  };
  const click = async (what, fx, fy) => {
    await move(...(await centre(what, fx, fy)));
    send("mouseDown", ...at, { button: "left", clickCount: 1 });
    note({ hit: 1 });
    await wait(70);
    send("mouseUp", ...at, { button: "left", clickCount: 1 });
  };
  const drag = async (from, to, ms) => { await move(...from); send("mouseDown", ...from, { button: "left", clickCount: 1 }); note({ hit: 1 }); await move(...to, ms, true); send("mouseUp", ...to, { button: "left", clickCount: 1 }); };
  const say = (t) => note({ say: t }), card = (...t) => note({ card: t[0] ? t : null });
  const shot = async (name) => { await wait(900); win.webContents.invalidate(); await wait(300); fs.writeFileSync(path.join(dir, name + ".png"), last.toPNG()); };
  const size = async (w, h, z) => { win.setContentSize(w, h); win.webContents.setZoomFactor(z); await wait(1500); const s = last.getSize(); if (s.width !== w || s.height !== h) throw new Error(`the window is ${s.width} x ${s.height}, not ${w} x ${h}`); };
  let last;
  win.webContents.setFrameRate(30);
  win.webContents.on("paint", (_e, _r, image) => { last = image; if (t0) { fs.writeFile(path.join(dir, "frames", frames.length + ".jpg"), image.toJPEG(92), (e) => { if (e) fail = String(e); }); frames.push(Date.now() - t0); } });

  try {
    fs.mkdirSync(path.join(dir, "frames"), { recursive: true });
    await until("document.querySelector('.welcome canvas')");
    await js("document.fonts.ready.then(() => 0)");

    if (only !== "video") {
      await size(2160, 1350, 1.35); await shot("00-welcome");
      await js(`${find("text=Start demo")}.click(); 0`);
      await until("document.querySelector('.plies')"); await wait(1200); await shot("02-geometry");
      await goto("demo/simulate", ".usage"); await wait(2200); await shot("03-simulation");
      await goto("demo/learn", ".step .two svg"); await wait(2500); await shot("04-surrogates");
      await goto("demo/validate", ".step .chart path[fill-opacity]"); await until("document.querySelector('.verdict')");
      const s = await centre(".story .slider input", 0.31), e = await centre(".story .slider input", 0.005); await drag(s, e, 500); await until("document.querySelector('.verdict.outside')"); await shot("05-uncertainty");
      await goto("demo/optimize", ".compare .head canvas"); await wait(2500); await shot("06-pareto");
      await scroll(await top(".compare"), 1); await wait(1200); await shot("07-candidates");
      await goto("demo/export", ".step .usage"); await js(`${find("text=Build the engineering report")}.click(); 0`); await until("document.querySelector('iframe.report')", 60); await wait(1500); await shot("08-report");
      await goto("explore/overview", ".flow"); await wait(2000); await shot("01-overview");
      await js("location.hash = 'mine'; 0"); await until("document.querySelector('.welcome canvas')");
    }

    if (only !== "shots") {
      if (only !== "video") { // film a first visit, not the state the screenshots left behind
        await js("fetch('/api/demo/reset', { method: 'POST', headers: { 'X-Lattice-Token': window.lattice.token } }).then((r) => r.status)");
        await win.loadURL(win.webContents.getURL().split("#")[0]); await until("document.querySelector('.welcome canvas')"); await wait(6000);
      }
      await size(W, H, 1);
      t0 = Date.now(); win.webContents.invalidate();
      card("LATTICE", "Physics-Informed Surrogate & Structural Optimization Studio", "Recorded from the running application"); await wait(3600);
      card(null); say("The task: a light carbon-fibre panel that carries 214 kg and bends less than 2.4 mm."); await wait(2600);
      await click("text=Start demo"); await until("document.querySelector('.plies')"); await wait(1500);
      say("01  Design. Inspect the lattice, its load and its supports."); const [vx, vy] = await centre(".view .viewer", 0.55, 0.6);
      await drag([vx, vy], [vx - 190, vy - 55], 1700); await drag([vx - 190, vy - 55], [vx - 20, vy + 5], 1500); await wait(400);
      say("Every change to the struts updates the exact mass."); await drag(await centre(".knobs .slider:nth-child(4) input", 0.5), await centre(".knobs .slider:nth-child(4) input", 0.78), 1100); await wait(900); await click("text=Back to the starting design"); await wait(900);
      say("02  Simulate. The solver runs now, on this computer. The first guess bends too far."); await click("text=Solve this panel"); await until("document.querySelector('.usage')"); await wait(4300);
      say("Vibration, buckling and strength are checked as well."); await click("text=Vibration"); await wait(3000); await click("text=Strength"); await wait(1900);
      say("03  Learn. Twelve models, trained on 360 solved panels, ranked on panels they never saw."); await click("text=See the training data"); await until("document.querySelector('.step .two svg')"); await wait(5200); await scroll(700, 900); await wait(2300);
      say("04  Validate. Leave the tested range, and this prediction grows to twice the solver's value."); await click("text=Test the predictions"); await until("document.querySelector('.step .chart path[fill-opacity]') && document.querySelector('.verdict')"); await wait(1500);
      await drag(await centre(".story .slider input", 0.31), await centre(".story .slider input", 0.005), 2600); await wait(3300);
      say("05  Optimize. A genetic search breeds lighter and stiffer designs."); await click("text=Search for better designs"); await until("document.querySelector('.compare .head canvas')"); await wait(1500); await click("text=Replay the search"); await wait(7600);
      say("Every finalist was solved again. Compare the trade-offs before choosing."); await scroll(await top(".compare"), 1000); await wait(5200);
      say("06  Export. The report keeps every setting, limit, source and identifier."); await click("text=Export the chosen design"); await until("document.querySelector('.step .usage')"); await wait(1300); await click("text=Build the engineering report"); await until("document.querySelector('iframe.report')", 60); await wait(3600);
      say("CAD files are read back and checked after saving."); await click("text=STEP"); await until("document.querySelector('.story .result')", 60); await wait(2600);
      card("LATTICE", "Runs on your computer. Open source, Apache-2.0.", "Research prototype. No result has been validated by a physical experiment."); await wait(4200); note({ end: 1 }); t0 = 0;
      fs.writeFileSync(path.join(dir, "frames", "log.json"), JSON.stringify({ frames, log }));
      const files = http.createServer((q, r) => { r.setHeader("Access-Control-Allow-Origin", "*"); fs.readFile(path.join(dir, "frames", path.basename(q.url)), (e, d) => { r.statusCode = e ? 404 : 200; r.end(d); }); });
      await new Promise((r) => files.listen(0, "127.0.0.1", r));
      const rec = new BrowserWindow({ show: false, webPreferences: { session: session.fromPartition("recorder"), backgroundThrottling: false } }), ui = (code) => rec.webContents.executeJavaScript(code, true);
      await rec.loadURL("data:text/html,<body></body>");
      const info = await ui(`(${encode})(${JSON.stringify(frames)}, ${JSON.stringify(log)}, "http://127.0.0.1:${files.address().port}/", ${W}, ${H}, ${STRIP})`), video = path.join(dir, "demo." + info.ext);
      fs.rmSync(video, { force: true });
      for (let i = 0; i < info.parts; i++) fs.appendFileSync(video, Buffer.from(await ui(`part(${i})`), "base64"));
      fs.mkdirSync(path.join(dir, "small"), { recursive: true });
      for (let i = 0; i < info.small; i++) fs.writeFileSync(path.join(dir, "small", String(i).padStart(4, "0") + ".jpg"), Buffer.from(await ui(`small(${i})`), "base64"));
      fs.writeFileSync(path.join(dir, "video.json"), JSON.stringify({ ...info, said: log.filter((e) => e.say) }, null, 1));
      files.close();
    }
  } catch (e) { fail = String(e.stack || e); }
  fs.writeFileSync(process.env.LATTICE_SMOKE, JSON.stringify({ passed: !fail, error: fail }, null, 2));
  process.exitCode = fail ? 1 : 0;
  app.quit();
};

/** Runs in the helper window: plays the captured frames back with pointer and caption, and encodes the result. */
async function encode(frames, log, base, w, h, strip) {
  const c = document.createElement("canvas"), g = c.getContext("2d"), end = log[log.length - 1].t;
  c.width = w; c.height = h + strip;
  const type = ["video/mp4;codecs=avc1.640028", "video/mp4;codecs=avc1.42E01E", "video/webm;codecs=vp9"].find((t) => MediaRecorder.isTypeSupported(t));
  const m = new MediaRecorder(c.captureStream(30), { mimeType: type, videoBitsPerSecond: 0.9e6 }), chunks = [], small = [], st = { text: "", since: 0, p: null, hit: -1e4, title: null };
  m.ondataavailable = (e) => chunks.push(e.data);
  let i = -1, k = 0, picture = null, late = 0;
  const paint = async (now) => {
    let n = i; while (n + 1 < frames.length && frames[n + 1] <= now) n++;
    if (n !== i) { i = n; const next = await createImageBitmap(await (await fetch(base + n + ".jpg")).blob()); picture?.close(); picture = next; }
    for (; k < log.length && log[k].t <= now; k++) { const e = log[k]; if (e.say !== undefined) { st.text = e.say; st.since = e.t; } if (e.p) st.p = [e.p[0] * w, e.p[1] * h]; if (e.hit) st.hit = e.t; if (e.card !== undefined) st.title = e.card; }
    g.fillStyle = "#0e3b43"; g.fillRect(0, 0, w, h + strip);
    if (st.title) {
      g.textAlign = "center"; g.fillStyle = "#fff"; g.font = "600 92px 'Segoe UI'"; g.fillText(st.title[0], w / 2, h / 2 - 10);
      g.font = "400 32px 'Segoe UI'"; g.fillText(st.title[1], w / 2, h / 2 + 56); g.fillStyle = "#d3ab5c"; g.font = "400 23px 'Segoe UI'"; g.fillText(st.title[2], w / 2, h / 2 + 112);
    } else {
      if (picture) g.drawImage(picture, 0, 0, w, h);
      if (st.p) {
        const r = Math.max(0, 1 - (now - st.hit) / 450);
        if (r) { g.beginPath(); g.arc(st.p[0], st.p[1], 14 + 22 * (1 - r), 0, 7); g.strokeStyle = `rgba(176,122,30,${r})`; g.lineWidth = 4; g.stroke(); }
        g.beginPath(); [[0, 0], [0, 23], [5.5, 18], [9.5, 26.5], [13, 25], [9.2, 16.6], [16.5, 16]].forEach(([x, y], q) => (q ? g.lineTo(st.p[0] + x, st.p[1] + y) : g.moveTo(st.p[0], st.p[1]))); g.closePath();
        g.fillStyle = "#fff"; g.fill(); g.strokeStyle = "#23302f"; g.lineWidth = 1.6; g.stroke();
      }
      g.textAlign = "left"; g.globalAlpha = Math.min(1, Math.max(0, (now - st.since) / 350)); g.fillStyle = "#fff"; g.font = "400 25px 'Segoe UI'"; g.fillText(st.text, 28, h + strip / 2 + 9); g.globalAlpha = 1;
    }
    if (now >= small.length * 100) small.push(c.toDataURL("image/jpeg", 0.92));
  };
  await paint(0);
  m.start();
  const t0 = performance.now();
  for (let now = 0; now < end;) { await paint(now); const spent = performance.now() - t0 - now; if (spent > 34) late++; await new Promise((r) => setTimeout(r, Math.max(1, 33 - spent))); now = performance.now() - t0; }
  await new Promise((r) => { m.onstop = r; m.stop(); });
  const bytes = new Uint8Array(await new Blob(chunks).arrayBuffer()), text = (b) => { let s = ""; for (let q = 0; q < b.length; q += 8192) s += String.fromCharCode(...b.subarray(q, q + 8192)); return btoa(s); };
  window.part = (n) => text(bytes.subarray(n * 3e6, (n + 1) * 3e6));
  window.small = (n) => small[n].split(",")[1];
  return { ext: type.includes("mp4") ? "mp4" : "webm", type, parts: Math.ceil(bytes.length / 3e6), small: small.length, bytes: bytes.length, seconds: end / 1000, captured: frames.length, late };
}
