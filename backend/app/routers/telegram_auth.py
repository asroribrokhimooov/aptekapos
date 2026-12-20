"""Telegram orqali kirish — yangi «Log in with Telegram» (OpenID Connect, oauth.telegram.org).

Oqim (Authorization Code + PKCE):
  1. Panel /start ni chaqiradi → server bir martalik `state` va PKCE kalitini yaratib, Telegram manzilini qaytaradi.
  2. Foydalanuvchi Telegram sahifasiga o'tadi; Telegram ilovasida «Kirishga ruxsat berasizmi?» so'rovi chiqadi.
  3. Telegram qaytish manziliga `code` va `state` bilan yo'naltiradi → panel /finish ga yuboradi.
  4. Server kodni Client Secret bilan almashtiradi (to'g'ridan-to'g'ri Telegram bilan, TLS orqali), `id_token` dagi
     `iss`, `aud`, `exp` va imzoni (JWKS bo'yicha) tekshiradi va Telegram
     foydalanuvchi ID si bo'yicha xodimni topadi.

Windows ilovasida 3-qadamni ilova oynasining o'zi ushlaydi (desktop/main.js) — qaytish manzili ochilmaydi.
"""

import base64
import hashlib
import logging
import secrets
import time
from datetime import timedelta
from types import SimpleNamespace
from urllib.parse import urlencode

import httpx
import jwt
from fastapi import APIRouter, HTTPException, Request
from pydantic import Field
from sqlalchemy import delete, func, select

from app import store, throttle
from app.audit import client_ip, record
from app.config import get_settings
from app.db import now
from app.deps import Me, Session, require_user
from app.models import OAuthState, User
from app.routers.auth import open_session, token_out, user_out
from app.schemas import In

router = APIRouter(prefix="/api/auth/telegram", tags=["auth"])
log = logging.getLogger("aptekapos")

AUTH_URL = "https://oauth.telegram.org/auth"
TOKEN_URL = "https://oauth.telegram.org/token"
JWKS_URL = "https://oauth.telegram.org/.well-known/jwks.json"
SIGNING_ALGS = {"RS256", "RS384", "RS512", "ES256", "ES384", "PS256", "EdDSA"}
ISSUER = "https://oauth.telegram.org"
SCOPE = "openid profile"
STATE_TTL = 600  # 10 daqiqa ichida kirish tugallanishi kerak
MAX_PENDING = 500  # bir vaqtda ochiq kirish so'rovlari (spamga qarshi)


_jwks: tuple[float, dict] | None = None


class StartIn(In):
    redirect_uri: str = Field(default="", max_length=300)


class FinishIn(In):
    remember: bool = True
    code: str = Field(min_length=4, max_length=600)
    state: str = Field(min_length=16, max_length=100)


async def credentials(session) -> tuple[str, str]:
    """.env (server sozlamasi) ustun; bo'lmasa — panelda ega kiritgan qiymatlar."""
    s = get_settings()
    if s.telegram_client_id and s.telegram_client_secret:
        return s.telegram_client_id, s.telegram_client_secret
    cfg = await store.get(session, "telegram")
    return str(cfg.get("clientId") or ""), str(cfg.get("clientSecret") or "")


def allowed_redirects() -> set[str]:
    s = get_settings()
    out = {s.telegram_redirect_uri} if s.telegram_redirect_uri else set()
    out |= {o.rstrip("/") + "/login/telegram/" for o in s.cors_origins if o.startswith("https://")}
    return out


async def _begin(session, data: StartIn, mode: str, user_id: int | None) -> dict:
    client_id, secret = await credentials(session)
    if not client_id or not secret:
        raise HTTPException(409, "Telegram orqali kirish sozlanmagan (Sozlamalar → Telegram: Client ID va Secret)")
    redirect = data.redirect_uri or get_settings().telegram_redirect_uri
    if redirect not in allowed_redirects():
        raise HTTPException(422, "Qaytish manzili ruxsat etilmagan (TELEGRAM_REDIRECT_URI / CORS_ORIGINS)")
    await session.execute(delete(OAuthState).where(OAuthState.expires_at < now()))
    pending = await session.scalar(select(func.count()).select_from(OAuthState))
    if (pending or 0) >= MAX_PENDING:
        raise HTTPException(429, "Hozir juda ko'p kirish so'rovi bor — bir necha daqiqadan keyin urinib ko'ring")
    state = secrets.token_urlsafe(24)
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    session.add(
        OAuthState(
            state=state,
            verifier=verifier,
            redirect_uri=redirect,
            mode=mode,
            user_id=user_id,
            expires_at=now() + timedelta(seconds=STATE_TTL),
        )
    )
    await session.commit()
    query = {
        "client_id": client_id,
        "redirect_uri": redirect,
        "response_type": "code",
        "scope": SCOPE,
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    return {"url": f"{AUTH_URL}?{urlencode(query)}", "state": state, "redirectUri": redirect}


async def _signing_keys(client: httpx.AsyncClient) -> dict:
    global _jwks
    if _jwks and _jwks[0] > time.monotonic():
        return _jwks[1]
    res = await client.get(JWKS_URL)
    res.raise_for_status()
    _jwks = (time.monotonic() + 3600, res.json())
    return _jwks[1]


def _check_claims(claims: dict, client_id: str) -> None:
    aud = claims.get("aud")
    auds = [str(a) for a in aud] if isinstance(aud, list) else [str(aud)]
    if claims.get("iss") != ISSUER or client_id not in auds:
        raise HTTPException(401, "Telegram javobi boshqa ilova uchun berilgan")
    if float(claims.get("exp") or 0) < time.time() - 60:
        raise HTTPException(401, "Telegram tasdig'i eskirgan — qayta urinib ko'ring")


async def _exchange(session, p: SimpleNamespace, code: str) -> dict:
    client_id, secret = await credentials(session)
    await session.commit()  # Telegramdan javob kutilayotganda kassani band qilmaymiz
    async with httpx.AsyncClient(timeout=20) as client:
        try:
            res = await client.post(
                TOKEN_URL,
                auth=(client_id, secret),
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": p.redirect_uri,
                    "client_id": client_id,
                    "code_verifier": p.verifier,
                },
                headers={"Accept": "application/json"},
            )
        except httpx.HTTPError as e:
            raise HTTPException(502, "Telegram serveri bilan aloqa yo'q — internetni tekshiring") from e
        if res.status_code in (400, 401):
            log.warning("Telegram token almashuvi rad etildi (%s)", res.status_code)
            raise HTTPException(401, "Telegram kirishni tasdiqlamadi (kod eskirgan yoki Client Secret noto'g'ri)")
        if res.status_code != 200:
            raise HTTPException(502, f"Telegram serveri xatosi ({res.status_code})")
        token = (res.json() or {}).get("id_token")
        if not token:
            raise HTTPException(502, "Telegram javobida id_token yo'q")
        try:
            # Imzo har doim JWKS bo'yicha tekshiriladi (cryptography — pyjwt[crypto] bog'liqligi).
            # Algoritm sarlavhadan emas, kalitning o'zidan olinadi: «none»/HS256 ga almashtirib bo'lmaydi.
            header = jwt.get_unverified_header(token)
            keys = await _signing_keys(client)
            key = next(k for k in keys.get("keys", []) if k.get("kid") == header.get("kid"))
            alg = key.get("alg") or header.get("alg")
            if alg not in SIGNING_ALGS:
                raise jwt.InvalidAlgorithmError(f"Telegram kaliti algoritmi qo'llab-quvvatlanmaydi: {alg}")
            claims = jwt.decode(
                token,
                jwt.PyJWK(key, algorithm=alg).key,
                algorithms=[alg],
                options={"verify_aud": False, "verify_iss": False},
            )
        except (StopIteration, jwt.PyJWTError, httpx.HTTPError, KeyError) as e:
            raise HTTPException(401, "Telegram imzosi tasdiqlanmadi") from e
    _check_claims(claims, client_id)
    return claims


def _telegram_id(claims: dict) -> int:
    raw = claims.get("id")
    try:
        tid = int(raw)
    except (TypeError, ValueError) as e:
        raise HTTPException(422, "Telegram profil ma'lumotini bermadi (profile ruxsati kerak)") from e
    if not 0 < tid < 2**52:
        raise HTTPException(422, "Telegram ID noto'g'ri")
    return tid


@router.get("/config")
async def config(session: Session):
    client_id, secret = await credentials(session)
    return {
        "enabled": bool(client_id and secret),
        "clientId": client_id,
        "managed": bool(get_settings().telegram_client_id and get_settings().telegram_client_secret),
        "redirectUri": get_settings().telegram_redirect_uri,
    }


@router.post("/start")
async def start(data: StartIn, session: Session, request: Request):
    ip = client_ip(request)
    throttle.check(f"tg-ip:{ip}")
    throttle.hit(f"tg-start:{ip}")  # har bir so'rov bazaga yozuv yaratadi — sanaladi
    return await _begin(session, data, "login", None)


@router.post("/link/start")
async def link_start(data: StartIn, session: Session, me: Me):
    return await _begin(session, data, "link", me.id)


@router.post("/finish")
async def finish(data: FinishIn, session: Session, request: Request):
    keys = (f"tg-ip:{client_ip(request)}",)
    throttle.check(*keys)
    row = await session.get(OAuthState, data.state)
    p = None
    if row:
        p = SimpleNamespace(
            verifier=row.verifier,
            redirect_uri=row.redirect_uri,
            mode=row.mode,
            user_id=row.user_id,
            expires_at=row.expires_at,
        )
        await session.delete(row)  # bir martalik: qayta yuborilgan kod ishlamaydi
        await session.commit()
    if not p or p.expires_at < now():
        throttle.fail(*keys)
        raise HTTPException(401, "Kirish so'rovi eskirgan — «Telegram orqali kirish» ni qayta bosing")
    claims = await _exchange(session, p, data.code)
    tid = _telegram_id(claims)
    name = str(claims.get("name") or claims.get("preferred_username") or "")[:120]

    if p.mode == "link":
        user = await require_user(request, session, request.headers.get("authorization"))
        if user.id != p.user_id:
            raise HTTPException(403, "Telegram ulash so‘rovi boshqa profil uchun boshlangan")
        taken = await session.scalar(
            select(User.id).where(User.telegram_id == tid, User.id != user.id, User.is_active.is_(True))
        )
        if taken:
            raise HTTPException(409, "Bu Telegram akkaunt boshqa xodimga biriktirilgan")
        user.telegram_id = tid
        record(session, request, "profile.telegram", user.username, {"telegramId": tid}, user=user)
        await session.commit()
        return {"linked": True, "user": user_out(user)}

    user = await session.scalar(select(User).where(User.telegram_id == tid, User.is_active.is_(True)))
    owner_tid = get_settings().owner_telegram_id
    if not user and owner_tid and tid == owner_tid:
        # Ega Telegram ID si server sozlamasida berilgan — birinchi kirishda ega hisobiga biriktiriladi
        user = await session.scalar(
            select(User).where(User.role == "owner", User.is_active.is_(True)).order_by(User.id).limit(1)
        )
        if user and not user.telegram_id:
            user.telegram_id = tid
        elif user and user.telegram_id != tid:
            user = None
    if not user:
        throttle.fail(*keys)
        raise HTTPException(
            403,
            f"Bu Telegram akkaunt ({name or 'ID ' + str(tid)}) hech bir xodimga biriktirilmagan. "
            f"Ega Xodimlar bo'limida Telegram ID ni kiritsin: {tid}",
        )
    throttle.success(*keys)
    user.last_login_at = now()
    record(session, request, "auth.telegram", user.username, {"telegramId": tid}, user=user)
    # Login va parol hali yaratilmagan bo'lsa — 30 daqiqalik «birinchi kirish» tokeni (sessiya /setup'da ochiladi)
    sid = None if not user.credentials_set else open_session(
        session, request, user, remember=data.remember, kind="telegram"
    )
    await session.commit()
    return {**token_out(user, remember=data.remember, setup=not user.credentials_set, sid=sid), "weakPassword": False}
