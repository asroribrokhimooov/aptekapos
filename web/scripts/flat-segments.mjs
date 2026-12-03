// Next 16 statik eksporti segment-prefetch fayllarini ichma-ich papkaga yozadi (download/__next.download/__PAGE__.txt),
// brauzer esa ularni yassi nom bilan so'raydi (download/__next.download.__PAGE__.txt) — natijada konsolda 404.
// Bu funksiya har bir shunday faylning yassi nusxasini yoniga yozadi (asli ham qoladi).
import { copyFileSync, readdirSync } from "node:fs";
import path from "node:path";

export function flattenSegments(root) {
  let n = 0;
  const visit = (dir, base, parts) => {
    for (const e of readdirSync(dir, { withFileTypes: true })) {
      const p = path.join(dir, e.name);
      if (e.isDirectory()) {
        if (parts) visit(p, base, [...parts, e.name]);
        else if (e.name.startsWith("__next.")) visit(p, dir, [e.name]);
        else if (e.name !== "_next") visit(p, null, null);
      } else if (parts && e.name.endsWith(".txt")) {
        copyFileSync(p, path.join(base, [...parts, e.name].join(".")));
        n++;
      }
    }
  };
  visit(root, null, null);
  return n;
}
