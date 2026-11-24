"""Windows ilovasi (desktop/) uchun server: API va panel (statik fayllar) bitta jarayonda.

Ilova (Electron) uni ishga tushiradi va sozlamalarni muhit o'zgaruvchilari orqali beradi:
APTEKA_PORT, WEB_DIR, DATABASE_URL, BACKUP_DIR; qolganlari ishchi papkadagi .env dan o'qiladi.
APTEKA_PARENT_PID berilsa — ilova yopilganda yoki qulab tushganda server ham o'zi to'xtaydi
(aks holda "yetim" server portni band qilib, keyingi ishga tushirishga xalaqit berardi).
"""

import os
import sys
import threading


def _exit_with_parent() -> None:
    pid = int(os.environ.get("APTEKA_PARENT_PID") or 0)
    if not pid or sys.platform != "win32":
        return
    import ctypes

    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
    if not handle:
        os._exit(0)  # ota jarayon allaqachon yo'q

    def wait() -> None:
        kernel32.WaitForSingleObject(handle, 0xFFFFFFFF)  # INFINITE
        os._exit(0)

    threading.Thread(target=wait, daemon=True, name="parent-watch").start()


def main() -> None:
    # Konsolsiz ishga tushirilsa stdout/stderr bo'lmasligi mumkin — loglar yo'qolsa ham server yiqilmasin
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
    if sys.stderr is None:
        sys.stderr = sys.stdout
    _exit_with_parent()

    import uvicorn

    from app.main import app

    port = int(os.environ.get("APTEKA_PORT") or 8765)
    # proxy_headers=False: X-Forwarded-For bilan IP ni soxtalashtirib, PIN cheklovini aylanib o'tib bo'lmaydi
    uvicorn.run(
        app,
        host="127.0.0.1",
        port=port,
        log_level="info",
        access_log=False,
        proxy_headers=False,
        server_header=False,
        ws="none",
        timeout_keep_alive=15,
    )


if __name__ == "__main__":
    main()
