"use strict";
const { contextBridge, ipcRenderer } = require("electron");

// The whole surface the page can reach: two file actions and the token for the local service.
contextBridge.exposeInMainWorld("lattice", {
  token: ipcRenderer.sendSync("lattice:token"),
  reveal: (path) => ipcRenderer.invoke("lattice:reveal", path),
  savePdf: (reportId) => ipcRenderer.invoke("lattice:save-pdf", reportId),
});
