"use strict";
// Runs inside the real desktop shell when LATTICE_SMOKE names a result file. Checks security settings and every page,
// and saves screenshots when LATTICE_SHOTS names a folder.
const fs = require("node:fs");
const path = require("node:path");

module.exports = async ({ win, origin, home, writePdf, app }) => {
  const out = { checks: {}, errors: [], pages: {} };
  const js = (code) => win.webContents.executeJavaScript(code, true);
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const shots = process.env.LATTICE_SHOTS;
  const finish = () => {
    fs.writeFileSync(process.env.LATTICE_SMOKE, JSON.stringify(out, null, 2));
    process.exitCode = out.passed ? 0 : 1;
    app.quit();
  };
  const limit = setTimeout(() => { out.passed = false; out.errors.push("smoke test exceeded 100 seconds"); finish(); }, 100000);
  win.webContents.on("console-message", (e) => { if (e.level === "error") out.errors.push(e.message); });
  try {
    for (let i = 0; i < 80 && !(await js("!!document.querySelector('.page')")); i++) await wait(250);
    if (shots) win.webContents.setZoomFactor(0.8);
    out.checks.interface_loaded = await js("!!document.querySelector('.page')");
    out.checks.no_node_in_page = await js("typeof require === 'undefined' && typeof process === 'undefined'");
    out.checks.bridge_is_minimal = await js("Object.keys(window.lattice).sort().join() === 'reveal,savePdf,token'");
    out.checks.reveal_outside_refused = await js("window.lattice.reveal('C:/Windows/System32').then(() => false, () => true)");
    out.checks.pdf_bad_id_refused = await js("window.lattice.savePdf('../x').then(() => false, () => true)");
    out.checks.token_required = (await fetch(origin + "/api/system")).status === 401;
    out.checks.api_with_token = await js("fetch('/api/system', { headers: { 'X-Lattice-Token': window.lattice.token } }).then((r) => r.status === 200)");
    for (const p of ["overview", "geometry", "simulation", "dataset", "physics", "surrogate", "reliability", "optimization", "reports", "analyst", "settings"]) {
      await js(`location.hash = "${p}"; 0`);
      await wait(p === "reliability" ? 4500 : 1800);
      for (let i = 0; i < 30 && (await js("document.querySelector('main').innerText.length")) < 100; i++) await wait(300);
      if (p === "reports" || p === "analyst") { // the search for a local model and the embedded report load after the page
        for (let i = 0; i < 40 && (await js("document.querySelector('main').innerText.includes('Looking for Ollama')")); i++) await wait(250);
        await wait(1500);
      }
      out.pages[p] = await js("({ text: document.querySelector('main').innerText.length, alerts: [...document.querySelectorAll('main [role=alert]')].map((e) => e.innerText), overflow: document.querySelector('main').scrollWidth - document.querySelector('main').clientWidth })");
      if (shots) fs.writeFileSync(path.join(shots, p + ".png"), (await win.webContents.capturePage()).toPNG());
    }
    const report = await js("fetch('/api/records?kind=report', { headers: { 'X-Lattice-Token': window.lattice.token } }).then((r) => r.json()).then((r) => r[0] && r[0].id)");
    if (report) {
      const f = process.env.LATTICE_SMOKE + ".pdf";
      await writePdf(report, f);
      out.checks.report_pdf = fs.readFileSync(f).subarray(0, 5).toString() === "%PDF-";
      out.pdf_bytes = fs.statSync(f).size;
    }
  } catch (e) { out.errors.push(String(e.stack || e)); }
  out.passed = !out.errors.length && Object.values(out.checks).every(Boolean) && Object.values(out.pages).every((p) => p.text > 80 && !p.alerts.length && p.overflow <= 0);
  clearTimeout(limit);
  finish();
};
