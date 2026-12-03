#!/usr/bin/env bash
# Railway konteyneri: server va (BOT_TOKEN bo'lsa) Telegram bot. Ma'lumotlar volume'da saqlanadi.
set -euo pipefail
APP="${APP_DIR:-/app}"
VENV_BIN="${VENV_BIN:-.venv/bin}"

die() { echo "XATO: $*" >&2; exit 1; }

# Volume ulanmagan bo'lsa, har deploy'da baza o'chib ketardi — bunday holatda umuman ishga tushmaymiz
DATA="${RAILWAY_VOLUME_MOUNT_PATH:-}"
[ -n "$DATA" ] || die "Volume ulanmagan. Railway: xizmatga Volume qo'shing, mount path: /data"
[ "${#SECRET_KEY}" -ge 32 ] 2>/dev/null || die "SECRET_KEY kamida 32 belgi bo'lsin (Railway -> Variables)"
mkdir -p "$DATA/db" "$DATA/backups" "$DATA/downloads"

# Root huquqidan voz kechish: volume "app" foydalanuvchisiga beriladi, skript shu foydalanuvchi nomidan qayta
# ishga tushadi (setpriv — util-linux, Debian'da bor). Server buzib kirilsa ham tizim fayllariga yozolmaydi.
if [ "$(id -u)" = "0" ] && id app >/dev/null 2>&1 && command -v setpriv >/dev/null 2>&1; then
  [ "$(stat -c %u "$DATA/db")" = "$(id -u app)" ] || chown -R app:app "$DATA"
  exec setpriv --reuid=app --regid=app --init-groups --inh-caps=-all env HOME=/tmp bash "$0" "$@"
fi

PORT="${PORT:-8000}"
export DEBUG=false
export DATABASE_URL="sqlite+aiosqlite:///$DATA/db/aptekapos.db"
export BACKUP_DIR="$DATA/backups" DOWNLOADS_DIR="$DATA/downloads" STATE_FILE="$DATA/bot-state.json"
# healthcheck.railway.app — Railway'ning holat tekshiruvi shu Host bilan keladi
export ALLOWED_HOSTS="localhost,127.0.0.1,healthcheck.railway.app,${RAILWAY_PUBLIC_DOMAIN:-localhost}${EXTRA_HOSTS:+,$EXTRA_HOSTS}"
# Mijozning haqiqiy IP manzili (PIN/parol cheklovi uchun) — Railway proksisi shu sarlavhani o'zi yozadi.
# Login/PIN cheklovi IP'ga bog'liq bo'lmagan kalit bilan ham ishlaydi (login bo'yicha), shuning uchun sarlavha
# soxtalashtirilsa ham parolni terib topib bo'lmaydi.
export CLIENT_IP_HEADER=x-real-ip
# Server va bot bitta konteynerda: ichki token berilmasa, har ishga tushishda yangisi yaratiladi
export SERVICE_TOKEN="${SERVICE_TOKEN:-$(head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n')}"
export API_URL="http://127.0.0.1:$PORT"

SERVER="" BOT=""
stop() { kill -TERM $SERVER $BOT 2>/dev/null || true; }
trap stop TERM INT

cd "$APP/backend"
"$VENV_BIN/python" -m uvicorn app.main:app --host 0.0.0.0 --port "$PORT" --no-proxy-headers --no-server-header --timeout-graceful-shutdown 8 &
SERVER=$!

if [ -n "${BOT_TOKEN:-}" ]; then
  (
    trap 'kill -TERM $child 2>/dev/null; exit 0' TERM INT
    cd "$APP/bot"
    while true; do # bot to'xtab qolsa, kassaga tegmasdan qayta ishga tushadi
      "$VENV_BIN/python" -m aptekabot.main &
      child=$!
      wait "$child" || true
      echo "Bot to'xtadi, 15 soniyadan keyin qayta ishga tushadi" >&2
      sleep 15 &
      child=$!
      wait "$child" || true
    done
  ) &
  BOT=$!
else
  echo "Bot o'chiq: BOT_TOKEN berilmagan"
fi

# Server to'xtasa — konteyner ham to'xtaydi (Railway qayta ishga tushiradi)
code=0
wait "$SERVER" || code=$?
if kill -0 "$SERVER" 2>/dev/null; then wait "$SERVER" || code=$?; fi # signal kelgan: yakunlanishini kutamiz
stop
exit "$code"
