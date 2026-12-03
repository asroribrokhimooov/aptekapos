// Ubox POS — Windows ilovasi.
// Ilova o'z ichidagi serverni (API + panel) va Telegram botni ishga tushiradi, kassani alohida oynada ochadi.
// Ma'lumotlar: %APPDATA%\AptekaPOS (baza, zaxiralar, sozlamalar, loglar) — ilovani o'chirib qayta o'rnatsangiz ham saqlanadi.
const { app, BrowserWindow, Menu, dialog, ipcMain, session, shell } = require("electron");
const { spawn } = require("child_process");
const crypto = require("crypto");
const fs = require("fs");
const http = require("http");
const net = require("net");
const path = require("path");

// APTEKAPOS_DATA_DIR — ma'lumotlarni boshqa joyda saqlash uchun (masalan D:\AptekaPOS) va sinovlar uchun
const APP_NAME = "Ubox POS";
// Papka nomi eski (AptekaPOS) qoladi: yangilangan ilova avvalgi baza va sozlamalarni o'zi topadi
const DATA = process.env.APTEKAPOS_DATA_DIR || path.join(app.getPath("appData"), "AptekaPOS");
app.setPath("userData", path.join(DATA, "app")); // Electron keshi o'z papkasida, ma'lumotlar bilan aralashmasin

const ENV_FILE = path.join(DATA, ".env");
const DB_DIR = path.join(DATA, "data");
const DB_FILE = path.join(DB_DIR, "aptekapos.db");
const LOG_DIR = path.join(DATA, "logs");
const DEFAULT_BACKUPS = path.join(DATA, "backups");
const DESKTOP_CFG = path.join(DATA, "desktop.json"); // ilova sozlamalari (chek printeri)
const PREFERRED_PORT = 8765;

// O'rnatilgan ilovada — resources\, ishlab chiqishda (npm start) — repodagi yig'ilgan fayllar
const ROOT = path.join(__dirname, "..");
const SERVER_EXE = app.isPackaged ? path.join(process.resourcesPath, "server", "aptekapos-server.exe") : path.join(ROOT, "backend", "dist", "aptekapos-server", "aptekapos-server.exe");
const BOT_EXE = app.isPackaged ? path.join(process.resourcesPath, "bot", "aptekapos-bot.exe") : path.join(ROOT, "bot", "dist", "aptekapos-bot", "aptekapos-bot.exe");
const WEB_DIR = app.isPackaged ? path.join(process.resourcesPath, "web") : path.join(ROOT, "web", "out");
const ICON = path.join(__dirname, "build", "icon.png");

// Ilova muhitidan serverga o'tib ketmasligi kerak bo'lgan sozlamalar (faqat .env va biz beradigan qiymatlar amal qiladi)
const SETTING_KEYS = ["APTEKAPOS_DATA_DIR", "DEBUG", "DATABASE_URL", "SECRET_KEY", "CORS_ORIGINS", "TIMEZONE", "ADMIN_USERNAME", "ADMIN_PASSWORD", "ADMIN_PASSWORD_HASH", "ADMIN_RESET", "OWNER_TELEGRAM_ID", "BOT_TOKEN", "SERVICE_TOKEN", "ADMIN_CHAT_IDS", "ADMIN_IDS", "BACKUP_DIR", "DOCUMENTS_DIR", "WEB_DIR", "API_URL", "STATE_FILE", "TELEGRAM_CLIENT_ID", "TELEGRAM_CLIENT_SECRET", "TELEGRAM_REDIRECT_URI", "RESET_BOT_TOKEN", "RESET_BOT_USERNAME"];

// Standart ega (yig'ishda default-owner.json dan; unda parolning faqat xeshi). Fayl bo'lmasa — tasodifiy parol yaratiladi.
const DEFAULT_OWNER = (() => {
  try {
    const o = JSON.parse(fs.readFileSync(path.join(__dirname, "default-owner.json"), "utf8"));
    return o.username && /^pbkdf2\$/.test(o.passwordHash || "") ? o : null;
  } catch {
    return null;
  }
})();

let win = null;
let server = null;
let bot = null;
let port = 0;
let quitting = false;
let restarting = false;
let botTimer = null;

// ------------------------------------------------------------------ yordamchilar

const origin = () => `http://127.0.0.1:${port}`;

function randomToken(bytes = 36) {
  return crypto.randomBytes(bytes).toString("base64url");
}

function randomPassword() {
  const abc = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"; // o'xshash belgilar (l/1, O/0) yo'q
  return Array.from(crypto.randomBytes(10), (b) => abc[b % abc.length]).join("");
}

function parseEnv(text) {
  const out = {};
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trim();
    if (!line || line.startsWith("#")) continue;
    const i = line.indexOf("=");
    if (i < 1) continue;
    let v = line.slice(i + 1).trim();
    if ((v.startsWith('"') && v.endsWith('"')) || (v.startsWith("'") && v.endsWith("'"))) v = v.slice(1, -1);
    out[line.slice(0, i).trim().toUpperCase()] = v;
  }
  return out;
}

function readEnv() {
  try {
    return parseEnv(fs.readFileSync(ENV_FILE, "utf8"));
  } catch {
    return {};
  }
}

/** Birinchi ishga tushishda sozlamalar faylini maxfiy kalitlar bilan yaratadi. Yaratilsa — admin parolini qaytaradi. */
function ensureEnv() {
  if (fs.existsSync(ENV_FILE)) return null;
  const password = DEFAULT_OWNER ? null : randomPassword();
  const text = [
    "# Ubox POS sozlamalari (Windows ilovasi).",
    "# O'zgartirgandan keyin: menyu Fayl -> Serverni qayta ishga tushirish.",
    "# Bu faylni hech kimga yubormang: unda maxfiy kalitlar bor.",
    "",
    "DEBUG=false",
    `SECRET_KEY=${randomToken()}`,
    `SERVICE_TOKEN=${randomToken()}`,
    "TIMEZONE=Asia/Tashkent",
    "",
    ...(password
      ? [
          "# Birinchi ega (faqat bo'sh bazada yaratiladi). Kirgandan keyin Sozlamalar -> Profil'da parolni almashtiring.",
          "ADMIN_USERNAME=admin",
          `ADMIN_PASSWORD=${password}`,
          "",
        ]
      : []),
    "# Parol esdan chiqsa: shu uch qatorni # siz yozing va menyu Fayl -> Serverni qayta ishga tushirish.",
    "# Har bir ADMIN_RESET qiymati bir marta ishlaydi (keyingi safar 2, 3...). Kirgach, qatorlarni o'chiring.",
    "# ADMIN_USERNAME=admin",
    "# ADMIN_PASSWORD=yangi-parol-kamida-8-belgi",
    "# ADMIN_RESET=1",
    "",
    "# Telegram bot (ixtiyoriy). Token: @BotFather. Telegram ID: botga /id yozing.",
    "BOT_TOKEN=",
    "OWNER_TELEGRAM_ID=",
    "# Bot egalari/adminlari: [111111111, 222222222]",
    "ADMIN_IDS=[]",
    "ADMIN_CHAT_IDS=[]",
    "",
    "# Zaxira nusxalar papkasi (har kuni avtomatik, oxirgi 30 kun). Bo'sh bo'lsa: %APPDATA%\\AptekaPOS\\backups",
    "# Kompyuter buzilsa yo'qolmasligi uchun boshqa diskka yoki Google Drive/OneDrive papkasiga qo'ying:",
    "# BACKUP_DIR=D:/AptekaZaxira",
    "BACKUP_DIR=",
    "",
  ].join("\r\n");
  fs.writeFileSync(ENV_FILE, text, "utf8");
  return password;
}

function backupDir() {
  return readEnv().BACKUP_DIR || DEFAULT_BACKUPS;
}

function usesDefaultDb() {
  return !readEnv().DATABASE_URL;
}

function childEnv(extra) {
  const env = { ...process.env };
  for (const k of Object.keys(env)) if (SETTING_KEYS.includes(k.toUpperCase())) delete env[k];
  const cfg = readEnv();
  Object.assign(env, { PYTHONUTF8: "1", PYTHONIOENCODING: "utf-8", APTEKA_PARENT_PID: String(process.pid) }, extra);
  if (!cfg.DATABASE_URL) env.DATABASE_URL = "sqlite+aiosqlite:///" + DB_FILE.replace(/\\/g, "/");
  if (!cfg.BACKUP_DIR) env.BACKUP_DIR = DEFAULT_BACKUPS;
  // Hujjat fayllari (ustav, shartnomalar) — ma'lumotlar papkasida, baza yonida
  if (!cfg.DOCUMENTS_DIR) env.DOCUMENTS_DIR = path.join(DATA, "documents");
  return env;
}

/** Standart ega: faqat YANGI (bo'sh) bazada yaratiladi. Mavjud bazadagi ega paroli hech qachon standartga
 * qaytarilmaydi (yangilanishda ham): standart parol hamma o'rnatuvchida bir xil, uni bilgan odam kirib olmasin.
 * Standart parol bilan kirilganda panel uni darhol almashtirishni talab qiladi. Parol esdan chiqsa — .env dagi
 * ADMIN_RESET (pastdagi izoh) yoki Telegram orqali tiklash. */
function ownerEnv() {
  if (!DEFAULT_OWNER || readEnv().ADMIN_RESET) return {};
  return { ADMIN_USERNAME: DEFAULT_OWNER.username, ADMIN_PASSWORD_HASH: DEFAULT_OWNER.passwordHash };
}

function logStream(name) {
  const file = path.join(LOG_DIR, `${name}.log`);
  try {
    if (fs.statSync(file).size > 5 * 1024 * 1024) fs.renameSync(file, path.join(LOG_DIR, `${name}.old.log`));
  } catch {}
  const s = fs.createWriteStream(file, { flags: "a" });
  s.write(`\r\n===== ${new Date().toISOString()} ishga tushdi =====\r\n`);
  return s;
}

function tail(name, lines = 25) {
  try {
    return fs.readFileSync(path.join(LOG_DIR, `${name}.log`), "utf8").split(/\r?\n/).filter(Boolean).slice(-lines).join("\n");
  } catch {
    return "";
  }
}

function portFree(p) {
  return new Promise((resolve) => {
    const s = net.createServer();
    s.once("error", () => resolve(false));
    s.listen(p, "127.0.0.1", () => s.close(() => resolve(true)));
  });
}

// Panel manzili (port) o'zgarsa, brauzer xotirasi (kirish tokeni) boshqa manzilga tegishli bo'lib qoladi va
// foydalanuvchi qayta kirishga majbur bo'ladi. Shuning uchun avval bir nechta doimiy port sinab ko'riladi.
const FALLBACK_PORTS = [PREFERRED_PORT, 8766, 8767, 8768, 18765, 28765];

async function pickPort() {
  for (const p of FALLBACK_PORTS) if (await portFree(p)) return p;
  return new Promise((resolve) => {
    const s = net.createServer();
    s.listen(0, "127.0.0.1", () => {
      const p = s.address().port;
      s.close(() => resolve(p));
    });
  });
}

function health() {
  return new Promise((resolve) => {
    const req = http.get(`${origin()}/health`, { timeout: 1500 }, (res) => {
      let body = "";
      res.on("data", (c) => (body += c));
      res.on("end", () => resolve(res.statusCode === 200 && body.includes("aptekapos")));
    });
    req.on("error", () => resolve(false));
    req.on("timeout", () => req.destroy());
  });
}

// ------------------------------------------------------------------ server va bot

function startServer() {
  if (!fs.existsSync(SERVER_EXE)) throw new Error(`Server fayli topilmadi: ${SERVER_EXE}`);
  const log = logStream("server");
  const child = spawn(SERVER_EXE, [], {
    cwd: DATA,
    env: childEnv({ APTEKA_PORT: String(port), WEB_DIR, ...ownerEnv() }),
    windowsHide: true,
    stdio: ["ignore", "pipe", "pipe"],
  });
  child.stdout.pipe(log);
  child.stderr.pipe(log);
  child.on("exit", (code) => {
    log.end(`===== to'xtadi (kod ${code}) =====\r\n`);
    if (server === child) server = null;
    if (!quitting && !restarting && child.ready) void serverCrashed(code);
  });
  server = child;
  return child;
}

async function waitReady(child, seconds = 90) {
  const until = Date.now() + seconds * 1000;
  while (Date.now() < until) {
    if (child.exitCode !== null) return false;
    if (await health()) {
      child.ready = true;
      return true;
    }
    await new Promise((r) => setTimeout(r, 400));
  }
  return false;
}

function stopChild(child) {
  return new Promise((resolve) => {
    if (!child || child.exitCode !== null) return resolve();
    child.once("exit", () => resolve());
    child.kill();
    setTimeout(resolve, 5000);
  });
}

function startBot() {
  clearTimeout(botTimer);
  if (bot || quitting || !readEnv().BOT_TOKEN || !fs.existsSync(BOT_EXE)) return;
  const log = logStream("bot");
  const child = spawn(BOT_EXE, [], {
    cwd: DATA,
    env: childEnv({ API_URL: origin(), STATE_FILE: path.join(DATA, "bot-state.json") }),
    windowsHide: true,
    stdio: ["ignore", "pipe", "pipe"],
  });
  child.stdout.pipe(log);
  child.stderr.pipe(log);
  child.on("exit", (code) => {
    log.end(`===== to'xtadi (kod ${code}) =====\r\n`);
    if (bot === child) bot = null;
    // Internet uzilishi va h.k. — bot o'zi qayta ishga tushadi
    if (!quitting && !restarting) botTimer = setTimeout(startBot, 30000);
  });
  bot = child;
}

/** Server (va bot)ni ishga tushiradi; tayyor bo'lmasa — sababini ko'rsatadi. true — kassa ochiladi. */
async function boot() {
  for (;;) {
    let ok = false;
    try {
      const child = startServer();
      ok = await waitReady(child);
      if (!ok) await stopChild(child);
    } catch (e) {
      fs.appendFileSync(path.join(LOG_DIR, "server.log"), `\r\n${e.stack || e}\r\n`);
    }
    if (ok) {
      startBot();
      return true;
    }
    const r = await dialog.showMessageBox(win, {
      type: "error",
      title: APP_NAME,
      message: "Server ishga tushmadi",
      detail: `Sabab server logida (oxirgi qatorlar):\n\n${tail("server", 12) || "(log bo'sh)"}\n\nKo'pincha: sozlamalar faylidagi xato qiymat. Fayl: ${ENV_FILE}`,
      buttons: ["Qayta urinish", "Sozlamalar faylini ochish", "Loglar papkasi", "Chiqish"],
      defaultId: 0,
      cancelId: 3,
      noLink: true,
    });
    if (r.response === 1) openEnvFile();
    if (r.response === 2) void shell.openPath(LOG_DIR);
    if (r.response === 3) {
      quitting = true;
      app.quit();
      return false;
    }
  }
}

async function serverCrashed(code) {
  const r = await dialog.showMessageBox(win, {
    type: "error",
    title: APP_NAME,
    message: "Server kutilmaganda to'xtadi",
    detail: `Kod: ${code}\n\n${tail("server", 10)}\n\nKiritilgan va saqlangan ma'lumotlar joyida. Qayta ishga tushiring.`,
    buttons: ["Qayta ishga tushirish", "Chiqish"],
    defaultId: 0,
    cancelId: 1,
    noLink: true,
  });
  if (r.response === 1) {
    quitting = true;
    return app.quit();
  }
  await restartServer();
}

async function restartServer() {
  restarting = true;
  clearTimeout(botTimer);
  await stopChild(bot);
  await stopChild(server);
  restarting = false;
  if (await boot()) openPos();
}

// ------------------------------------------------------------------ oyna

function openPos() {
  if (win && !win.isDestroyed()) void win.loadURL(`${origin()}/pos/`);
}

function sameOrigin(url) {
  try {
    return new URL(url).origin === origin();
  } catch {
    return false;
  }
}

function openExternal(url) {
  if (/^https?:\/\//i.test(url)) void shell.openExternal(url);
}

const webPreferences = () => ({
  preload: path.join(__dirname, "preload.js"),
  contextIsolation: true,
  nodeIntegration: false,
  sandbox: true,
  webviewTag: false,
  spellcheck: false,
  plugins: true, // Hujjatlar bo'limida PDF (ustav, shartnoma) ilova ichida ochilsin
  devTools: !app.isPackaged || process.env.UBOXPOS_DEVTOOLS === "1",
});

// Telegram kirish oynasi alohida (preload'siz) seansda: panel ma'lumotlari va ko'prigi unga berilmaydi
const TG_PARTITION = "persist:telegram-login";
const TG_ORIGINS = ["https://oauth.telegram.org", "https://telegram.org", "https://core.telegram.org"];

function isTelegramContents(contents) {
  try {
    return contents.session === session.fromPartition(TG_PARTITION);
  } catch {
    return false;
  }
}

function guard(contents) {
  if (isTelegramContents(contents)) return; // o'z qo'riqchisi telegramLogin() da
  // Panel faqat o'z serveri sahifalarini ochadi; begona sayt ilova ichida (preload bilan) ochilmaydi
  const stay = (e, url) => {
    if (!sameOrigin(url)) {
      e.preventDefault();
      openExternal(url);
    }
  };
  contents.on("will-navigate", stay);
  contents.on("will-redirect", stay);
  contents.on("will-frame-navigate", (e) => {
    if (!e.isMainFrame && !sameOrigin(e.url)) e.preventDefault();
  });
  contents.on("will-attach-webview", (e) => e.preventDefault());
  contents.setWindowOpenHandler(({ url }) => {
    if (sameOrigin(url)) return { action: "allow", overrideBrowserWindowOptions: { autoHideMenuBar: true, icon: ICON, webPreferences: webPreferences() } };
    openExternal(url);
    return { action: "deny" };
  });
}

function createWindow() {
  win = new BrowserWindow({
    width: 1366,
    height: 860,
    minWidth: 1024,
    minHeight: 640,
    show: false,
    title: APP_NAME,
    icon: ICON,
    backgroundColor: "#efece6",
    autoHideMenuBar: true,
    webPreferences: webPreferences(),
  });
  win.once("ready-to-show", () => {
    win.maximize();
    win.show();
  });
  win.on("page-title-updated", (e) => e.preventDefault());
  // Windows o'chirilayotganda/qayta yuklanayotganda "yopilsinmi?" so'rovi jarayonni to'sib qo'ymasin
  win.on("query-session-end", () => {
    quitting = true;
  });
  win.on("close", (e) => {
    if (quitting) return;
    const r = dialog.showMessageBoxSync(win, {
      type: "question",
      title: APP_NAME,
      message: `${APP_NAME} yopilsinmi?`,
      detail: "Ilova yopilsa kassa va Telegram hisobotlari ham to'xtaydi.",
      buttons: ["Yopish", "Bekor qilish"],
      defaultId: 1,
      cancelId: 1,
      noLink: true,
    });
    if (r === 0) quitting = true;
    else e.preventDefault();
  });
  win.on("closed", () => {
    win = null;
    app.quit();
  });
  void win.loadFile(path.join(__dirname, "splash.html"));
}

app.on("web-contents-created", (_e, contents) => guard(contents));

// ------------------------------------------------------------------ chop etish

// Faylga "chop etadigan" virtual printerlar: chek ularga yuborilmaydi (aks holda har chek kompyuterga PDF bo'lib saqlanadi)
const VIRTUAL_PRINTER = /pdf|xps|onenote|fax|document writer|send to|print to file|faylga/i;

function readCfg() {
  try {
    return JSON.parse(fs.readFileSync(DESKTOP_CFG, "utf8")) || {};
  } catch {
    return {};
  }
}

function writeCfg(patch) {
  const cfg = { ...readCfg(), ...patch };
  fs.writeFileSync(DESKTOP_CFG, JSON.stringify(cfg, null, 2), "utf8");
  return cfg;
}

function isVirtual(p) {
  return VIRTUAL_PRINTER.test(`${p.name} ${p.displayName || ""} ${(p.options && p.options["printer-make-and-model"]) || ""}`);
}

/** Chek qaysi printerga: tanlangani (ulangan bo'lsa) → asosiy (virtual bo'lmasa) → birinchi haqiqiy printer. */
async function receiptPrinter(wc) {
  const list = await wc.getPrintersAsync();
  const real = list.filter((p) => !isVirtual(p));
  const chosen = readCfg().printer;
  return real.find((p) => p.name === chosen) || real.find((p) => p.isDefault) || real[0] || null;
}

function trusted(e) {
  return sameOrigin(e.senderFrame?.url || "");
}

// Chek va hisobotlar: so'rov oynasisiz chek printeriga. Printer topilmasa — oyna ochilmaydi, faylga saqlanmaydi,
// sababi kassaga qaytadi (kassir "Printer topilmadi" xabarini ko'radi).
ipcMain.handle("apteka:print", async (e) => {
  if (!trusted(e)) return { ok: false, reason: "forbidden" };
  const wc = e.sender;
  const printer = await receiptPrinter(wc);
  if (!printer) return { ok: false, reason: "no-printer" };
  return new Promise((resolve) => {
    wc.print({ silent: true, printBackground: true, deviceName: printer.name }, (ok, reason) =>
      resolve(ok ? { ok: true, printer: printer.displayName || printer.name } : { ok: false, reason: reason || "printer xatosi", printer: printer.name }),
    );
  });
});

ipcMain.handle("apteka:printers", async (e) => {
  if (!trusted(e)) return { printers: [], selected: "" };
  const list = await e.sender.getPrintersAsync();
  return {
    printers: list.map((p) => ({ name: p.name, displayName: p.displayName || p.name, isDefault: !!p.isDefault, virtual: isVirtual(p) })),
    selected: readCfg().printer || "",
  };
});

ipcMain.handle("apteka:set-printer", (e, name) => {
  if (!trusted(e)) return { ok: false };
  writeCfg({ printer: typeof name === "string" ? name.slice(0, 200) : "" });
  return { ok: true };
});

// Chekni PDF qilib saqlash — faqat foydalanuvchi o'zi "PDF saqlash" ni bosganda va qayerga saqlashni o'zi tanlaydi
ipcMain.handle("apteka:save-pdf", async (e, name) => {
  if (!trusted(e)) return { ok: false };
  const base = String(name || "chek").replace(/[^\p{L}\p{N}._-]+/gu, "-").slice(0, 80) || "chek";
  const pick = await dialog.showSaveDialog(BrowserWindow.fromWebContents(e.sender) || win, {
    title: "PDF qilib saqlash",
    defaultPath: path.join(app.getPath("documents"), `${base}.pdf`),
    filters: [{ name: "PDF", extensions: ["pdf"] }],
  });
  if (pick.canceled || !pick.filePath) return { ok: false, canceled: true };
  const data = await e.sender.printToPDF({ printBackground: true, pageSize: "A4" });
  fs.writeFileSync(pick.filePath, data);
  return { ok: true, path: pick.filePath };
});

// ------------------------------------------------------------------ Telegram orqali kirish

let tgWindow = null;

function telegramOrigin(url) {
  try {
    return TG_ORIGINS.includes(new URL(url).origin);
  } catch {
    return false;
  }
}

/** Telegram'ning kirish sahifasini ochadi; qaytish manziliga yetganda (sahifani ochmasdan) manzilni qaytaradi.
 *  Telegram ilovasi (tg://) tashqarida ochiladi — u yerda «Kirishga ruxsat berasizmi?» so'rovi chiqadi. */
ipcMain.handle("apteka:telegram-login", async (e, url, redirectUri) => {
  if (!trusted(e)) return { ok: false, reason: "forbidden" };
  if (!/^https:\/\/oauth\.telegram\.org\/auth\?/.test(url) || !/^https:\/\//.test(redirectUri)) return { ok: false, reason: "Manzil noto'g'ri" };
  if (tgWindow && !tgWindow.isDestroyed()) tgWindow.close();
  const parent = BrowserWindow.fromWebContents(e.sender) || win;
  return new Promise((resolve) => {
    let done = false;
    const finish = (result) => {
      if (done) return;
      done = true;
      resolve(result);
      if (tgWindow && !tgWindow.isDestroyed()) tgWindow.close();
    };
    tgWindow = new BrowserWindow({
      parent,
      modal: true,
      width: 520,
      height: 720,
      minWidth: 380,
      minHeight: 520,
      title: "Telegram orqali kirish",
      icon: ICON,
      autoHideMenuBar: true,
      backgroundColor: "#ffffff",
      webPreferences: { partition: TG_PARTITION, contextIsolation: true, nodeIntegration: false, sandbox: true, webviewTag: false, devTools: !app.isPackaged },
    });
    const wc = tgWindow.webContents;
    const intercept = (ev, target) => {
      if (target.startsWith(redirectUri)) {
        ev.preventDefault();
        finish({ ok: true, url: target });
        return;
      }
      if (/^tg:/i.test(target) || /^https:\/\/t\.me\//i.test(target)) {
        ev.preventDefault();
        void shell.openExternal(target); // Telegram ilovasi ochiladi
        return;
      }
      if (!telegramOrigin(target)) {
        ev.preventDefault();
        openExternal(target);
      }
    };
    wc.on("will-navigate", intercept);
    wc.on("will-redirect", intercept);
    wc.on("will-frame-navigate", (ev) => {
      if (!ev.isMainFrame && !telegramOrigin(ev.url)) ev.preventDefault();
    });
    wc.setWindowOpenHandler(({ url: target }) => {
      if (target.startsWith(redirectUri)) finish({ ok: true, url: target });
      else if (/^tg:/i.test(target) || /^https:\/\/t\.me\//i.test(target)) void shell.openExternal(target);
      else if (telegramOrigin(target)) void wc.loadURL(target);
      else openExternal(target);
      return { action: "deny" };
    });
    tgWindow.on("closed", () => {
      tgWindow = null;
      void session.fromPartition(TG_PARTITION).cookies.flushStore().catch(() => {});
      finish({ ok: false, reason: "closed" });
    });
    void tgWindow.loadURL(url).catch(() => finish({ ok: false, reason: "Telegram sahifasi ochilmadi — internetni tekshiring" }));
  });
});

app.whenReady().then(() => {
  // Telegram seansida tg:// kabi tashqi protokollar uchun ruxsat so'rovlari rad etiladi (kamera va h.k. kerak emas)
  const tg = session.fromPartition(TG_PARTITION);
  tg.setPermissionRequestHandler((_wc, _permission, done) => done(false));
  // Telegram kirish sahifasi telefon raqamini «seans» cookie'sida saqlaydi — ilova yopilganda o'chib ketardi va har safar
  // raqam qayta so'ralardi. Telegram domenlaridagi seans cookie'larini 1 yillik qilib saqlaymiz (brauzerdagidek eslab qoladi).
  tg.cookies.on("changed", (_e, cookie, _cause, removed) => {
    if (removed || !cookie.session) return;
    const domain = String(cookie.domain || "").replace(/^\./, "");
    if (!/(^|\.)telegram\.org$/i.test(domain)) return;
    const { hostOnly, session: _s, ...rest } = cookie;
    void tg.cookies
      .set({ ...rest, domain: hostOnly ? undefined : cookie.domain, url: `https://${domain}${cookie.path || "/"}`, expirationDate: Date.now() / 1000 + 365 * 24 * 3600 })
      .catch(() => {});
  });
});

app.on("before-quit", () => {
  try {
    void session.fromPartition(TG_PARTITION).cookies.flushStore();
  } catch {}
});

// ------------------------------------------------------------------ menyu

function openEnvFile() {
  spawn("notepad.exe", [ENV_FILE], { detached: true, stdio: "ignore" }).unref();
}

/** SQLite bazasimi va unda Ubox POS jadvallari bormi (sarlavha + "products" jadvali nomi) */
function looksLikeOurDb(file) {
  const fd = fs.openSync(file, "r");
  try {
    const head = Buffer.alloc(16);
    fs.readSync(fd, head, 0, 16, 0);
    if (head.toString("latin1") !== "SQLite format 3\0") return false;
    const size = Math.min(fs.fstatSync(fd).size, 4 * 1024 * 1024);
    const buf = Buffer.alloc(size);
    fs.readSync(fd, buf, 0, size, 0);
    return buf.includes("CREATE TABLE products") || buf.includes('CREATE TABLE "products"');
  } finally {
    fs.closeSync(fd);
  }
}

async function restoreBackup() {
  if (!usesDefaultDb()) {
    return dialog.showMessageBox(win, { type: "info", title: APP_NAME, message: "Sozlamalarda boshqa baza (DATABASE_URL) ko'rsatilgan — tiklashni qo'lda bajaring." });
  }
  const pick = await dialog.showOpenDialog(win, {
    title: "Zaxira nusxani yoki eski bazani tanlang",
    defaultPath: fs.existsSync(backupDir()) ? backupDir() : DATA,
    filters: [{ name: "Ubox POS bazasi", extensions: ["db"] }],
    properties: ["openFile"],
  });
  if (pick.canceled || !pick.filePaths[0]) return;
  const src = pick.filePaths[0];
  if (path.resolve(src).toLowerCase() === path.resolve(DB_FILE).toLowerCase()) {
    return dialog.showMessageBox(win, { type: "info", title: APP_NAME, message: "Bu — hozir ishlayotgan bazaning o'zi. Zaxira nusxani tanlang." });
  }
  let valid = false;
  try {
    valid = looksLikeOurDb(src);
  } catch {
    valid = false;
  }
  if (!valid) {
    return dialog.showMessageBox(win, { type: "error", title: APP_NAME, message: "Bu fayl Ubox POS (AptekaPOS) bazasi emas." });
  }
  const stamp = new Date().toISOString().replace(/[-:]/g, "").replace("T", "-").slice(0, 15);
  const safety = path.join(backupDir(), `oldin-tiklash-${stamp}`);
  const ok = await dialog.showMessageBox(win, {
    type: "warning",
    title: APP_NAME,
    message: "Hozirgi ma'lumotlar tanlangan nusxa bilan almashtirilsinmi?",
    detail: `Tanlangan: ${src}\n\nHozirgi baza avval shu papkaga saqlab qo'yiladi:\n${safety}`,
    buttons: ["Tiklash", "Bekor qilish"],
    defaultId: 1,
    cancelId: 1,
    noLink: true,
  });
  if (ok.response !== 0) return;
  restarting = true;
  clearTimeout(botTimer);
  await stopChild(bot);
  await stopChild(server);
  try {
    fs.mkdirSync(safety, { recursive: true });
    for (const ext of ["", "-wal", "-shm"]) {
      if (fs.existsSync(DB_FILE + ext)) fs.copyFileSync(DB_FILE + ext, path.join(safety, "aptekapos.db" + ext));
    }
    // Avval vaqtinchalik faylga, keyin bir zumda almashtirish — nusxalash yarmida uzilsa ham baza buzilmaydi
    const tmp = DB_FILE + ".tiklash";
    fs.copyFileSync(src, tmp);
    if (fs.existsSync(src + "-wal")) fs.copyFileSync(src + "-wal", tmp + "-wal");
    for (const ext of ["-wal", "-shm"]) fs.rmSync(DB_FILE + ext, { force: true });
    fs.renameSync(tmp, DB_FILE);
    if (fs.existsSync(tmp + "-wal")) fs.renameSync(tmp + "-wal", DB_FILE + "-wal");
  } catch (e) {
    dialog.showErrorBox(APP_NAME, `Tiklab bo'lmadi: ${e.message}`);
  }
  restarting = false;
  if (await boot()) openPos();
}

function buildMenu() {
  const autoStart = app.getLoginItemSettings().openAtLogin;
  const template = [
    {
      label: "Fayl",
      submenu: [
        { label: "Kassa", accelerator: "CmdOrCtrl+Shift+K", click: openPos },
        { type: "separator" },
        { label: "Sozlamalar faylini ochish (.env)", click: openEnvFile },
        { label: "Serverni qayta ishga tushirish", click: () => void restartServer() },
        { type: "separator" },
        { label: "Zaxira nusxalar papkasi", click: () => void shell.openPath(fs.existsSync(backupDir()) ? backupDir() : DATA) },
        { label: "Zaxira nusxadan tiklash / eski bazani olib kelish…", click: () => void restoreBackup() },
        { label: "Ma'lumotlar papkasi", click: () => void shell.openPath(DATA) },
        { label: "Loglar papkasi", click: () => void shell.openPath(LOG_DIR) },
        { type: "separator" },
        {
          label: "Windows yoqilganda avtomatik ochilsin",
          type: "checkbox",
          checked: autoStart,
          click: (item) => app.setLoginItemSettings({ openAtLogin: item.checked }),
        },
        { type: "separator" },
        { label: "Chiqish", accelerator: "Alt+F4", click: () => (win ? win.close() : app.quit()) },
      ],
    },
    {
      label: "Ko'rinish",
      submenu: [
        { label: "Qayta yuklash", role: "reload" },
        { label: "To'liq ekran", role: "togglefullscreen" },
        { type: "separator" },
        { label: "Kattalashtirish", role: "zoomIn" },
        { label: "Kichraytirish", role: "zoomOut" },
        { label: "Asl o'lcham", role: "resetZoom" },
        ...(app.isPackaged ? [] : [{ type: "separator" }, { label: "Dasturchi vositalari", role: "toggleDevTools" }]),
      ],
    },
    {
      label: "Yordam",
      submenu: [
        {
          label: `${APP_NAME} haqida`,
          click: () =>
            dialog.showMessageBox(win, {
              type: "info",
              title: APP_NAME,
              message: `${APP_NAME} ${app.getVersion()}`,
              detail: `Ma'lumotlar: ${DATA}\nZaxiralar: ${backupDir()}\nServer: ${origin()}`,
            }),
        },
      ],
    },
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}

// ------------------------------------------------------------------ ishga tushish

if (!app.requestSingleInstanceLock()) {
  // Ikkinchi nusxa bir bazaga ikkinchi serverni ochmasin — birinchi oynani oldinga chiqaramiz
  app.quit();
} else {
  app.on("second-instance", () => {
    if (!win) return;
    if (win.isMinimized()) win.restore();
    win.focus();
  });

  app.on("before-quit", () => {
    quitting = true;
    clearTimeout(botTimer);
    for (const c of [bot, server]) if (c && c.exitCode === null) c.kill();
  });

  app.whenReady().then(async () => {
    app.setAppUserModelId("uz.aptekapos.desktop");
    // Kamera, mikrofon, joylashuv va boshqa ruxsatlar kerak emas — hammasi rad etiladi
    session.defaultSession.setPermissionRequestHandler((_wc, permission, done) => done(permission === "clipboard-sanitized-write"));
    session.defaultSession.setPermissionCheckHandler((_wc, permission) => permission === "clipboard-sanitized-write");
    keepAutoStart();
    for (const d of [DATA, DB_DIR, LOG_DIR]) fs.mkdirSync(d, { recursive: true });
    const firstDb = !fs.existsSync(DB_FILE);
    const password = ensureEnv();
    port = await pickPort();
    buildMenu();
    createWindow();
    if (!(await boot())) return;
    openPos();
    if (password && firstDb) {
      void dialog.showMessageBox(win, {
        type: "info",
        title: `${APP_NAME} — birinchi kirish`,
        message: `Login: admin\nParol: ${password}`,
        detail: "Parolni yozib oling. Kirgandan keyin Sozlamalar → Profil'da o'zingizning parolingizga almashtiring va PIN o'rnating.\n\nParol sozlamalar faylida ham saqlangan (Fayl → Sozlamalar faylini ochish).",
        noLink: true,
      });
    }
  });
}

/** Ilova fayli nomi o'zgargan (AptekaPOS.exe → UboxPOS.exe): avtomatik ishga tushish yoqilgan bo'lsa, yangi faylga ko'chiriladi */
function keepAutoStart() {
  try {
    const s = app.getLoginItemSettings();
    if (!s.openAtLogin && (s.launchItems || []).some((i) => /AptekaPOS\.exe/i.test(i.path || ""))) {
      app.setLoginItemSettings({ openAtLogin: true });
    }
  } catch {
    // muhim emas
  }
}
