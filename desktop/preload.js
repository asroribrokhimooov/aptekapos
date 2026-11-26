// Panelga faqat kerakli narsani ochamiz: chek printeriga so'rovsiz chop etish, printer tanlash, PDF saqlash.
// Node/Electron API sahifaga berilmaydi.
const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("aptekaDesktop", {
  print: () => ipcRenderer.invoke("apteka:print"),
  printers: () => ipcRenderer.invoke("apteka:printers"),
  setPrinter: (name) => ipcRenderer.invoke("apteka:set-printer", String(name || "")),
  savePdf: (name) => ipcRenderer.invoke("apteka:save-pdf", String(name || "")),
});
