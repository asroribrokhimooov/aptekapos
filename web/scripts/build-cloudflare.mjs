// Panelni Cloudflare Pages uchun statik yig'adi: natija — out-cloudflare/ (xavfsizlik sarlavhalari bilan).
// NEXT_PUBLIC_API_URL — Railway'dagi backend manzili (masalan https://xxx.up.railway.app), yig'ish paytida panelga yoziladi.
import { execSync } from "node:child_process";
import { existsSync, renameSync, rmSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
const dist = path.join(root, ".next-cloudflare");
const out = path.join(root, "out-cloudflare");

let api;
try {
  api = new URL(process.env.NEXT_PUBLIC_API_URL ?? "");
} catch {
  api = null;
}
if (!api || api.protocol !== "https:" || api.pathname !== "/" || api.search) {
  console.error("XATO: NEXT_PUBLIC_API_URL ga backend manzilini yozing: https://<nom>.up.railway.app (oxirida yo'l bo'lmasin)");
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
renameSync(dist, out);

const csp = [
  "default-src 'self'",
  // Statik sahifalar ichidagi skriptlar (gidratsiya, mavzu) ishlashi uchun 'unsafe-inline' kerak
  "script-src 'self' 'unsafe-inline'",
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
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
