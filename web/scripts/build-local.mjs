// Panelni kassa kompyuteri uchun statik yig'adi: natija — web/out (backend uni WEB_DIR orqali o'zi beradi).
// API o'sha serverda (nisbiy manzil), sahifalar backend'dan skript xeshlari bilan qat'iy CSP bilan chiqadi —
// alohida `next start` server kerak emas. Desktop ilova (desktop/build.ps1) ham xuddi shu natijani ishlatadi.
import { execSync } from "node:child_process";
import { existsSync, rmSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { flattenSegments } from "./flat-segments.mjs";
import { moveDir } from "./move-dir.mjs";

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
const dist = path.join(root, ".next-desktop");
const out = path.join(root, "out");

rmSync(dist, { recursive: true, force: true });
execSync("pnpm exec next build", {
  cwd: root,
  stdio: "inherit",
  env: { ...process.env, APTEKA_DESKTOP: "1", APTEKA_CLOUDFLARE: "", NEXT_PUBLIC_API_URL: "" },
});
if (!existsSync(path.join(dist, "pos", "index.html"))) {
  console.error("XATO: panel yig'ilmadi (pos/index.html yo'q)");
  process.exit(1);
}
rmSync(out, { recursive: true, force: true });
moveDir(dist, out);
flattenSegments(out);
console.log("Tayyor: web/out — Ishga-tushirish.bat uni backend orqali ochadi");
