"""Windows ilovasini (UboxPOS-Setup-*.exe; eskisi AptekaPOS-Setup-*.exe) yuklab olish — ochiq, kirish talab qilinmaydi.

O'rnatuvchi DOWNLOADS_DIR papkasidan beriladi (desktop/build.ps1 uni backend/downloads ga o'zi qo'yadi).
Papkada fayl bo'lmasa va DESKTOP_DOWNLOAD_URL berilgan bo'lsa (masalan GitHub Releases havolasi) — o'sha manzilga yo'naltiriladi.
"""

import re
from datetime import UTC, datetime
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, RedirectResponse

from app.config import get_settings

router = APIRouter(prefix="/api/download", tags=["download"])

_NAME = re.compile(r"^(?:UboxPOS|AptekaPOS)-Setup-(?P<version>[0-9A-Za-z.\-]+)\.exe$")


def _latest() -> Path | None:
    d = Path(get_settings().downloads_dir)
    if not d.is_dir():
        return None
    files = [p for p in d.iterdir() if p.is_file() and _NAME.match(p.name)]
    return max(files, key=lambda p: p.stat().st_mtime) if files else None


@router.get("/windows/info")
async def windows_info():
    f = _latest()
    if f:
        st = f.stat()
        return {
            "available": True,
            "fileName": f.name,
            "version": _NAME.match(f.name)["version"],
            "size": st.st_size,
            "updatedAt": datetime.fromtimestamp(st.st_mtime, UTC).isoformat(),
            "url": "/api/download/windows",
            "external": False,
        }
    url = get_settings().desktop_download_url
    if url:
        return {
            "available": True,
            "fileName": None,
            "version": None,
            "size": None,
            "updatedAt": None,
            "url": url,
            "external": True,
        }
    return {"available": False}


@router.get("/windows")
async def windows():
    f = _latest()
    if f:
        return FileResponse(f, filename=f.name, media_type="application/vnd.microsoft.portable-executable")
    url = get_settings().desktop_download_url
    if url:
        return RedirectResponse(url, status_code=307)
    raise HTTPException(404, "Windows o'rnatuvchisi hali serverga qo'yilmagan")
