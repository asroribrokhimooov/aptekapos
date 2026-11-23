// Panelga faqat kerakli narsani ochamiz: so'rovsiz chop etish. Node/Electron API sahifaga berilmaydi.
const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("aptekaDesktop", {
  print: () => ipcRenderer.invoke("apteka:print"),
});
