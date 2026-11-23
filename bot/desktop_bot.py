"""Windows ilovasi (desktop/) uchun Telegram bot. Ilova yopilsa (APTEKA_PARENT_PID) bot ham to'xtaydi."""

import asyncio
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
        os._exit(0)

    def wait() -> None:
        kernel32.WaitForSingleObject(handle, 0xFFFFFFFF)
        os._exit(0)

    threading.Thread(target=wait, daemon=True, name="parent-watch").start()


def main() -> None:
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
    if sys.stderr is None:
        sys.stderr = sys.stdout
    _exit_with_parent()

    from aptekabot.main import main as run

    asyncio.run(run())


if __name__ == "__main__":
    main()
