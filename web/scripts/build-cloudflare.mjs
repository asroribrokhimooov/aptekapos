// Panelni Cloudflare uchun statik yig'adi: natija — out-cloudflare/ (xavfsizlik sarlavhalari bilan).
// NEXT_PUBLIC_API_URL — Railway'dagi backend manzili (berilmasa DEFAULT_API), yig'ish paytida panelga yoziladi.
import { execSync } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { flattenSegments } from "./flat-segments.mjs";
import { moveDir } from "./move-dir.mjs";

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
const dist = path.join(root, ".next-cloudflare");
const out = path.join(root, "out-cloudflare");

// Cloudflare'da o'zgaruvchi berilmasa, shu manzil ishlatiladi (u baribir panel kodida ochiq turadi, maxfiy emas)
const DEFAULT_API = "https://aptekapos-production.up.railway.app";
const raw = process.env.NEXT_PUBLIC_API_URL;
const given = (raw ?? "").trim().replace(/^["']|["']$/g, "");
const value = !given ? DEFAULT_API : /^[a-z]+:\/\//i.test(given) ? given : `https://${given}`;
console.log(`NEXT_PUBLIC_API_URL: ${raw === undefined ? "berilmagan" : JSON.stringify(raw)} -> ${value}`);

let api;
try {
  api = new URL(value);
} catch {
  api = null;
}
const reason = !api
  ? "manzil noto'g'ri yozilgan"
  : api.protocol !== "https:"
    ? "manzil https:// bilan boshlansin"
    : api.port || api.pathname !== "/" || api.search || api.hash || api.username
      ? "faqat domen bo'lsin: port va yo'l yozilmaydi"
      : "";
if (reason) {
  console.error(`XATO: NEXT_PUBLIC_API_URL — ${reason}. Namuna: ${DEFAULT_API}`);
  process.exit(1);
}

for (const dir of [dist, out]) rmSync(dir, { recursive: true, force: true });
execSync("pnpm exec next build", {
  cwd: root,
  stdio: "inherit",
  env: { ...process.env, APTEKA_CLOUDFLARE: "1", APTEKA_DESKTOP: "", NEXT_PUBLIC_API_URL: api.origin },
});
if (!existsSync(path.join(dist, "pos", "index.html"))) {
  console.error("XATO: panel yig'ilmadi (pos/index.html yo'q)");
  process.exit(1);
}
moveDir(dist, out);
console.log(`Prefetch: ${flattenSegments(out)} ta segment fayli yassi nom bilan ham yozildi`);

// Har HTML sahifaga o'zining inline skriptlari xeshi bilan qat'iy CSP (<meta>): sahifaga begona skript kirib qolsa
// ham brauzer uni bajarmaydi. Sarlavhadagi umumiy CSP bilan birga ikkalasi ham amal qiladi (eng qat'iysi ustun).
const INLINE = /<script(?![^>]*\bsrc=)[^>]*>([\s\S]*?)<\/script>/gi;
let pages = 0;
const walk = (dir) => {
  for (const e of readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) walk(p);
    else if (e.name.endsWith(".html")) {
      const html = readFileSync(p, "utf8");
      const hashes = [...new Set([...html.matchAll(INLINE)].map((m) => `'sha256-${createHash("sha256").update(m[1], "utf8").digest("base64")}'`))];
      const meta = `<meta http-equiv="Content-Security-Policy" content="script-src 'self' ${hashes.join(" ")}; object-src 'none'; base-uri 'self'">`;
      const next = html.replace(/<head([^>]*)>/i, (m) => m + meta);
      if (next === html) throw new Error(`<head> topilmadi: ${p}`);
      writeFileSync(p, next);
      pages++;
    }
  }
};
walk(out);
console.log(`CSP: ${pages} ta sahifaga skript xeshlari yozildi`);

const csp = [
  "default-src 'self'",
  // Inline skriptlar har sahifadagi <meta> CSP'dagi xeshlar bilan cheklanadi ('unsafe-inline' u yerda yo'q)
  "script-src 'self' 'unsafe-inline'",
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
  "frame-src 'self' blob:",
  "font-src 'self' data:",
  `connect-src 'self' ${api.origin}`,
  "frame-ancestors 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "object-src 'none'",
].join("; ");

writeFileSync(
  path.join(out, "_headers"),
  `/*
  Content-Security-Policy: ${csp}
  X-Content-Type-Options: nosniff
  X-Frame-Options: DENY
  Referrer-Policy: no-referrer
  Permissions-Policy: camera=(), microphone=(), geolocation=(), payment=(), usb=()
  Cross-Origin-Opener-Policy: same-origin
  Strict-Transport-Security: max-age=31536000
  X-Robots-Tag: noindex

/_next/static/*
  Cache-Control: public, max-age=31536000, immutable
`,
);
console.log(`Tayyor: out-cloudflare (API: ${api.origin})`);
