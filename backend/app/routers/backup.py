"""Zaxira: ma'lumotlarni bo'limlar va formatlar bo'yicha yuklab olish, zaxiradan tiklash (faqat ega)."""

import asyncio
import logging
import re
import shutil
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response
from sqlalchemy import select
from starlette.background import BackgroundTask

from app import backup as backup_mod
from app import export, restore
from app.audit import record
from app.db import SessionLocal, create_schema, engine, now
from app.deps import Session, UserDep
from app.models import User

router = APIRouter(prefix="/api/backup", tags=["backup"], dependencies=[UserDep])
log = logging.getLogger("aptekapos.backup")

MIME = {
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pdf": "application/pdf",
    "html": "text/html; charset=utf-8",
    "json": "application/json",
    "csv": "text/csv; charset=utf-8",
}
_lock = asyncio.Lock()


def _attachment(name: str) -> dict:
    return {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"}


def _history() -> list[Path]:
    if not backup_mod.supported():
        return []
    names = re.compile(r"(?:auto|uboxpos|aptekapos|yangilash|oldin-tiklash)-[0-9-]+\.db")
    items = [p for p in backup_mod.folder().glob("*.db") if names.fullmatch(p.name) and p.is_file() and not p.is_symlink()]
    return sorted(items, key=lambda p: p.stat().st_mtime, reverse=True)[:60]


def _item(p: Path) -> dict:
    st = p.stat()
    return {"name": p.name, "size": st.st_size, "at": datetime.fromtimestamp(st.st_mtime, UTC).isoformat()}


@router.post("/snapshot")
async def snapshot(request: Request, session: Session):
    if not backup_mod.supported():
        raise HTTPException(400, "Mahalliy zaxira faqat SQLite uchun")
    await session.commit()
    try:
        path = await backup_mod.make()
    except restore.BadBackup as e:
        raise HTTPException(422, str(e)) from e
    except (OSError, RuntimeError) as e:
        raise HTTPException(500, "Nusxa saqlanmadi. Zaxira jildini va diskdagi joyni tekshiring") from e
    backup_mod.prune()
    record(session, request, "backup.create", path.name)
    await session.commit()
    return _item(path)


@router.get("/archive")
async def archive(name: str, request: Request, session: Session):
    path = next((p for p in _history() if p.name == name), None)
    if not path:
        raise HTTPException(404, "Nusxa topilmadi")
    record(session, request, "backup.export", name)
    await session.commit()
    work = restore.tempdir()
    target = work / "archive.zip"
    try:
        await asyncio.to_thread(restore.inspect, path)
        await asyncio.to_thread(restore.check_files, path, path)
        plan = export.Plan([], [], True)
        await asyncio.to_thread(export.write_package, target, [], plan, path, [])
    except restore.BadBackup as e:
        shutil.rmtree(work, ignore_errors=True)
        raise HTTPException(422, str(e)) from e
    except Exception:
        shutil.rmtree(work, ignore_errors=True)
        raise
    return FileResponse(target, media_type="application/zip", filename=path.stem + ".zip",
                        background=BackgroundTask(shutil.rmtree, work, ignore_errors=True))


@router.get("/meta")
async def backup_meta():
    return {
        "sections": [{"value": k, "label": v} for k, v in export.SECTIONS.items()],
        "formats": [{"value": k, "label": v} for k, v in export.FORMATS.items()],
        "restore": backup_mod.supported(),
        "history": [_item(p) for p in _history()],
        "keep": backup_mod.KEEP,
        "dbIncluded": backup_mod.supported(),
    }


@router.get("/export")
async def backup_export(
    session: Session,
    request: Request,
    sections: str | None = None,
    formats: str | None = None,
    db: bool = Query(False, description="Tiklash uchun bazaning to'liq nusxasi ham paketga qo'shilsin"),
):
    """Bitta bo'lim va bitta format (CSV dan boshqa) bo'lsa — o'sha fayl; aks holda hammasi bitta ZIP paketda."""
    try:
        plan = export.parse(sections, formats, db)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    if plan.with_db and not backup_mod.supported():
        raise HTTPException(400, "Baza nusxasi faqat SQLite uchun; Postgres'da pg_dump ishlating")
    reports = await export.build_reports(session, plan)
    docs = []
    if "hujjatlar" in plan.sections:
        from app.routers.documents import all_files

        docs = await all_files(session)
    await session.commit()  # GET sessiyasi faqat o'qish uchun: jurnal yozuvi yangi tranzaksiyada
    record(
        session,
        request,
        "backup.export",
        ", ".join(export.SECTIONS[s] for s in plan.sections),
        {"formats": plan.formats, "db": plan.with_db},
    )
    await session.commit()
    await session.close()

    stamp = f"{now():%Y%m%d-%H%M}"
    if (
        not plan.with_db
        and len(plan.sections) == 1
        and len(plan.formats) == 1
        and plan.formats[0] != "csv"
        and not docs
    ):
        fmt = plan.formats[0]
        (name, data), *_ = await asyncio.to_thread(export.render, reports[0], fmt)
        return Response(data, media_type=MIME[fmt], headers=_attachment(f"{reports[0].key}-{stamp}.{fmt}"))

    work = Path(tempfile.mkdtemp(prefix="uboxpos-eksport-"))
    db_file = None
    target = work / "paket.zip"
    try:
        if plan.with_db:
            db_file = await backup_mod.make()
            backup_mod.prune()
        await asyncio.to_thread(export.write_package, target, reports, plan, db_file, docs)
        if db_file:
            await asyncio.to_thread(restore.check_files, target, db_file)
    except restore.BadBackup as e:
        shutil.rmtree(work, ignore_errors=True)
        raise HTTPException(422, str(e)) from e
    except Exception:
        shutil.rmtree(work, ignore_errors=True)
        raise
    kind = "toliq-zaxira" if plan.with_db and len(plan.sections) == len(export.SECTIONS) else "zaxira"
    return FileResponse(
        target,
        media_type="application/zip",
        filename=f"UboxPOS-{kind}-{stamp}.zip",
        background=BackgroundTask(shutil.rmtree, work, ignore_errors=True),
    )


@router.post("/restore/check")
async def restore_check(session: Session, file: UploadFile = File(...)):
    """Tiklashdan oldin: fayl yaroqlimi va ichida nima bor (hech narsa o'zgarmaydi)."""
    await session.commit()
    await session.close()
    work = restore.tempdir()
    try:
        upload = await _save(file, work)
        db = await asyncio.to_thread(restore.extract, upload, work)
        info = await asyncio.to_thread(restore.inspect, db)
        local = await asyncio.to_thread(restore.check_files, upload, db)
        return {**info, "bytes": db.stat().st_size, "localFiles": local}
    except restore.BadBackup as e:
        raise HTTPException(422, str(e)) from e
    finally:
        shutil.rmtree(work, ignore_errors=True)


async def _save(file: UploadFile, work: Path) -> Path:
    path = work / "yuklangan"
    with path.open("wb") as out:
        while chunk := await file.read(1024 * 1024):
            out.write(chunk)
    if path.stat().st_size == 0:
        raise restore.BadBackup("Fayl bo'sh")
    return path


@router.post("/restore")
async def restore_upload(request: Request, session: Session, file: UploadFile = File(...)):
    """Zaxira nusxadan tiklash. Hozirgi baza avval `oldin-tiklash-*.db` bo'lib saqlanadi. Keyin hamma qayta kiradi."""
    # Kirish tekshiruvi ochgan tranzaksiya yozish qulfini ushlab turadi — nusxa yozishdan oldin bo'shatiladi
    await session.commit()
    await session.close()
    if not backup_mod.supported():
        raise HTTPException(400, "Tiklash faqat SQLite bazada ishlaydi")
    if _lock.locked():
        raise HTTPException(409, "Tiklash allaqachon bajarilmoqda")
    async with _lock:
        work = restore.tempdir()
        try:
            upload = await _save(file, work)
            db = await asyncio.to_thread(restore.extract, upload, work)
            info = await asyncio.to_thread(restore.inspect, db)
            await asyncio.to_thread(restore.check_files, upload, db, store=True)
            if getattr(request.app.state, "active_api", 1) > 1:
                raise HTTPException(409, "Boshqa amallar yakunlangach qayta urinib ko‘ring")
            request.app.state.restoring = True
            live = restore.live_path()
            safety = await backup_mod.make("oldin-tiklash")
            actor = getattr(request.state, "user", None)
            async with SessionLocal() as s:
                before = {uid: tv for uid, tv in await s.execute(select(User.id, User.token_version))}
            await engine.dispose()
            try:
                await asyncio.to_thread(restore.copy_into, db, live)
                await engine.dispose()
                await create_schema()  # eski versiya nusxasi bo'lsa — yangi ustun/jadvallar qo'shiladi
                from app import docstore

                async with SessionLocal() as s:
                    await docstore.migrate(s)  # eski versiya nusxasidagi (bazadagi) fayllar diskka
                # Barcha eski sessiyalar bekor: nusxadagi token versiyasi eski bo'lishi mumkin — tiklashdan oldin
                # bekor qilingan (masalan, ishdan ketgan xodimning) tokeni qayta kuchga kirmasin
                async with SessionLocal() as s:
                    for user in await s.scalars(select(User)):
                        user.token_version = max(user.token_version or 0, before.get(user.id, 0)) + 1
                    await s.commit()
            except Exception as exc:
                log.exception("Tiklash yakunlanmadi, oldingi baza qaytarilmoqda")
                await engine.dispose()
                await asyncio.to_thread(restore.copy_into, safety, live)
                await engine.dispose()
                raise HTTPException(500, "Tiklash yakunlanmadi. Oldingi baza qaytarildi") from exc
        except restore.BadBackup as e:
            raise HTTPException(422, str(e)) from e
        finally:
            request.app.state.restoring = False
            shutil.rmtree(work, ignore_errors=True)
    async with SessionLocal() as session:
        record(
            session,
            request,
            "backup.restore",
            file.filename or "zaxira",
            {
                "by": actor.username if actor else None,
                "safety": safety.name,
                **{k: v for k, v in info.items() if k != "pageSize"},
            },
        )
        await session.commit()
    log.info("Zaxiradan tiklandi: %s (oldingi baza: %s)", file.filename, safety)
    return {"ok": True, "safety": safety.name, **info}
