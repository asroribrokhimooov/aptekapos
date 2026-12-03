// Windows'da yig'ilgan papkani ko'chirish: antivirus yoki Next worker fayllarni bir lahza ushlab tursa, rename EPERM
// beradi. Bir necha marta qayta urinamiz, bo'lmasa — nusxalab, keyin eskisini o'chiramiz.
import { cpSync, renameSync, rmSync } from "node:fs";

export function moveDir(from, to) {
  for (let i = 0; i < 8; i++) {
    try {
      renameSync(from, to);
      return;
    } catch (e) {
      if (!["EPERM", "EBUSY", "EACCES"].includes(e.code)) throw e;
      Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 250 * (i + 1));
    }
  }
  cpSync(from, to, { recursive: true });
  try {
    rmSync(from, { recursive: true, force: true, maxRetries: 5, retryDelay: 300 });
  } catch {
    // vaqtinchalik papka qolib ketsa ham natija tayyor
  }
}
