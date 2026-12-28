"use strict";
const { app, BrowserWindow, dialog, ipcMain, nativeTheme, session, shell } = require("electron");
const { spawn } = require("node:child_process");
const crypto = require("node:crypto");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const readline = require("node:readline");

const root = process.env.LATTICE_ROOT || path.resolve(__dirname, "..");
const home = path.resolve(process.env.LATTICE_HOME || path.join(os.homedir(), ".lattice", "data"));
const token = crypto.randomBytes(24).toString("hex");
let backend, origin, win, quitting = false;

function python() {
  const bin = process.platform === "win32" ? ["Scripts", "python.exe"] : ["bin", "python"];
  const found = [process.env.LATTICE_PYTHON, path.join(os.homedir(), ".lattice", "venv", ...bin)].filter(Boolean).find((p) => fs.existsSync(p));
  if (!found) throw new Error("The LATTICE Python environment is missing. Run scripts\\setup.ps1, then start LATTICE again.");
  return found;
}

function startBackend() {
  return new Promise((resolve, reject) => {
    // Port 0 lets the system pick a free port. stdin stays open: closing it stops the service.
    backend = spawn(python(), ["-m", "lattice", "--home", home, "serve", "--port", "0", "--parent-pipe"], {
      cwd: root, windowsHide: true, stdio: ["pipe", "pipe", "pipe"],
      env: { ...process.env, PYTHONPATH: path.join(root, "backend"), LATTICE_TOKEN: token, PYTHONUNBUFFERED: "1", PYTHONDONTWRITEBYTECODE: "1" },
    });
    let errors = "";
    backend.stderr.on("data", (d) => { errors = (errors + d).slice(-4000); });
    const timer = setTimeout(() => reject(new Error("The calculation service did not start within 90 seconds.")), 90000);
    readline.createInterface({ input: backend.stdout }).on("line", (line) => {
      try {
        const m = JSON.parse(line);
        if (m.event === "listening") { clearTimeout(timer); resolve(`http://127.0.0.1:${m.port}`); }
      } catch { /* not a status line */ }
    });
    backend.once("error", reject);
    backend.once("exit", (code) => {
      clearTimeout(timer);
      reject(new Error(`The calculation service stopped (code ${code}).\n${errors}`));
      if (!quitting && win) dialog.showErrorBox("LATTICE stopped calculating", `The calculation service ended unexpectedly. Restart LATTICE.\n\n${errors.slice(-800)}`);
    });
  });
}

function stopBackend() {
  return new Promise((resolve) => {
    if (!backend || backend.exitCode !== null) return resolve();
    const timer = setTimeout(() => backend.kill(), 25000);
    backend.once("exit", () => { clearTimeout(timer); resolve(); });
    backend.stdin.end();
  });
}

const trusted = (e) => { try { return new URL(e.senderFrame.url).origin === origin; } catch { return false; } };

ipcMain.on("lattice:token", (e) => { e.returnValue = trusted(e) ? token : ""; });
ipcMain.handle("lattice:reveal", (e, target) => {
  if (!trusted(e) || typeof target !== "string") throw new Error("Request refused.");
  const p = path.resolve(target);
  if (p !== home && !p.startsWith(home + path.sep)) throw new Error("Only files in the LATTICE results folder can be shown.");
  if (!fs.existsSync(p)) throw new Error("That file no longer exists.");
  shell.showItemInFolder(p);
});
ipcMain.handle("lattice:save-pdf", async (e, id) => {
  if (!trusted(e) || typeof id !== "string" || !/^rep-\d{6}-[0-9a-f]{6}$/.test(id)) throw new Error("Request refused.");
  const r = await dialog.showSaveDialog(win, { defaultPath: `${id}.pdf`, filters: [{ name: "PDF", extensions: ["pdf"] }] });
  if (r.canceled) return null;
  await writePdf(id, r.filePath);
  return r.filePath;
});

async function writePdf(id, target) { // reports are in the user's workspace or in the demo's
  const page = new BrowserWindow({ show: false, webPreferences: { sandbox: true, contextIsolation: true, nodeIntegration: false, javascript: false } });
  try {
    const file = [home, path.join(home, "demo")].map((h) => path.join(h, "artifacts", id, "report.html")).find((p) => fs.existsSync(p));
    if (!file) throw new Error("That report no longer exists.");
    await page.loadFile(file);
    fs.writeFileSync(target, await page.webContents.printToPDF({ printBackground: true, pageSize: "A4" }));
  } finally { page.destroy(); }
}

const demo = (args) => args.includes("demo"); // LATTICE.cmd demo

async function open() {
  try { origin = await startBackend(); } catch (err) {
    dialog.showErrorBox("LATTICE could not start", String(err.message));
    return app.exit(1);
  }
  session.defaultSession.setPermissionRequestHandler((_w, _p, done) => done(false));
  const record = !!process.env.LATTICE_RECORD; // draws the same interface to memory, at sizes a small screen cannot show
  win = new BrowserWindow({
    ...(record ? { frame: false, enableLargerThanScreen: true } : {}),
    width: 1440, height: 940, minWidth: 900, minHeight: 640, title: "LATTICE", backgroundColor: nativeTheme.shouldUseDarkColors ? "#10191d" : "#f4f0e6", autoHideMenuBar: true, show: !process.env.LATTICE_SMOKE,
    webPreferences: { preload: path.join(__dirname, "preload.cjs"), contextIsolation: true, nodeIntegration: false, sandbox: true, offscreen: record },
  });
  win.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
  win.webContents.on("will-navigate", (e, url) => { if (new URL(url).origin !== origin) e.preventDefault(); });
  win.on("closed", () => { win = null; });
  if (process.env.LATTICE_SMOKE && !record) win.showInactive(); // hidden windows do not paint, so screenshots would hang
  await win.loadURL(origin + (demo(process.argv) ? "#demo/design" : ""));
  if (process.env.LATTICE_SMOKE) require(path.join(root, "desktop", process.env.LATTICE_RECORD ? "record.cjs" : "smoke.cjs"))({ win, origin, home, writePdf, app });
}

app.setPath("userData", process.env.LATTICE_SMOKE ? path.join(home, "shell") : path.join(os.homedir(), ".lattice", "shell"));
if (!app.requestSingleInstanceLock()) app.quit();
else {
  app.on("second-instance", (_e, args) => {
    if (!win) return;
    if (win.isMinimized()) win.restore();
    win.focus();
    if (demo(args)) win.webContents.executeJavaScript('location.hash = "demo/design"; 0');
  });
  app.whenReady().then(open);
  app.on("window-all-closed", () => app.quit());
  app.on("before-quit", (e) => {
    if (quitting) return;
    e.preventDefault();
    quitting = true;
    stopBackend().then(() => app.exit(process.exitCode || 0));
  });
}
