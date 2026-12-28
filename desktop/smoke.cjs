"use strict";
// Runs inside the real desktop shell when LATTICE_SMOKE names a result file. Checks security settings, the guided demo
// and every page, and saves screenshots of the pages when LATTICE_SHOTS names a folder.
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
  const limit = setTimeout(() => { out.passed = false; out.errors.push("smoke test exceeded 400 seconds"); finish(); }, 400000);
  const until = async (code, tries = 80) => { for (let i = 0; i < tries && !(await js(`!!(${code})`)); i++) await wait(250); return js(`!!(${code})`); };
  const look = (at) => js(`({ text: document.querySelector('${at}').innerText.length, alerts: [...document.querySelectorAll('${at} [role=alert]')].map((e) => e.innerText), overflow: document.querySelector('${at}').scrollWidth - document.querySelector('${at}').clientWidth })`);
  const click = (text) => js(`(() => { const b = [...document.querySelectorAll('button,a')].find((e) => e.innerText.trim() === ${JSON.stringify(text)}); b && b.click(); return !!b; })()`);
  win.webContents.on("console-message", (e) => { if (e.level === "error") out.errors.push(e.message); });
  try {
    await until("document.querySelector('.page, .welcome')");
    const first = await js("!!document.querySelector('.welcome')"); // only an empty workspace opens with the welcome screen
    if (first) {
      out.checks.welcome_starts_demo = await click("Start demo") && await until("document.querySelector('.demo .story h1')");
      const ready = { design: ".plies", simulate: ".usage", learn: ".two svg", validate: ".show .chart path", optimize: ".compare .head", export: ".usage" };
      for (const [step, mark] of Object.entries(ready)) {
        await js(`location.hash = "demo/${step}"; 0`);
        out.checks["demo_" + step] = await until(`document.querySelector('.step ${mark}')`, 160);
        await wait(700);
        out.pages["demo_" + step] = await look(".stage");
      }
      out.checks.demo_report = await click("Build the engineering report") && await until("document.querySelector('iframe.report')", 120);
      const id = await js("document.querySelector('.show .panel code').innerText"), pdf = process.env.LATTICE_SMOKE + ".demo.pdf";
      await writePdf(id, pdf);
      out.checks.demo_report_pdf = fs.readFileSync(pdf).subarray(0, 5).toString() === "%PDF-";
      await js('location.hash = "explore/simulation"; 0');
      out.checks.explore_marks_demo = await until("document.querySelector('.app.borrowed .spacebar')") && await until("document.querySelector('.page .stats')");
      await js('location.hash = "mine"; 0');
      out.checks.own_workspace_still_empty = await until("document.querySelector('.welcome')");
      await click("Open an empty workspace");
      await until("document.querySelector('.page')");
    }
    if (shots) win.webContents.setZoomFactor(0.8);
    await js('location.hash = "validation"; 0'); // published tests, from opening the files to the stored comparison
    if (await until("document.querySelector('.empty .choices, .labbar')") && await js("!!document.querySelector('.empty .choices')")) {
      await click("Open the published beam tests");
      out.checks.real_tests_open = await until("document.querySelector('.labbar') && document.querySelector('.chart path')", 120);
      await click("Predict and compare");
      out.checks.real_tests_compared = await until("document.querySelector('.finding')", 360);
      out.checks.real_tests_say_what_they_show = await js("document.querySelector('.finding').innerText.includes('does not validate')");
    }
    out.checks.interface_loaded = await js("!!document.querySelector('.page')");
    out.checks.no_node_in_page = await js("typeof require === 'undefined' && typeof process === 'undefined'");
    out.checks.bridge_is_minimal = await js("Object.keys(window.lattice).sort().join() === 'reveal,savePdf,token'");
    out.checks.reveal_outside_refused = await js("window.lattice.reveal('C:/Windows/System32').then(() => false, () => true)");
    out.checks.pdf_bad_id_refused = await js("window.lattice.savePdf('../x').then(() => false, () => true)");
    out.checks.token_required = (await fetch(origin + "/api/system")).status === 401;
    out.checks.api_with_token = await js("fetch('/api/system', { headers: { 'X-Lattice-Token': window.lattice.token } }).then((r) => r.status === 200)");
    for (const p of ["overview", "geometry", "simulation", "dataset", "physics", "surrogate", "reliability", "validation", "optimization", "experiment", "reports", "analyst", "settings"]) {
      await js(`location.hash = "${p}"; 0`);
      await wait(p === "reliability" ? 4500 : 1800);
      for (let i = 0; i < 30 && (await js("document.querySelector('main').innerText.length")) < 100; i++) await wait(300);
      if (p === "reports" || p === "analyst") { // the search for a local model and the embedded report load after the page
        for (let i = 0; i < 40 && (await js("document.querySelector('main').innerText.includes('Looking for Ollama')")); i++) await wait(250);
        await wait(1500);
      }
      out.pages[p] = await look("main");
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
