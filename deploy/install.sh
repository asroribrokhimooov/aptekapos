#!/usr/bin/env bash
# Ubox POS ni Ubuntu 22.04/24.04 serverga o'rnatadi yoki yangilaydi (qayta ishga tushirish xavfsiz).
#   sudo git clone <repo> /opt/uboxpos && cd /opt/uboxpos && sudo bash deploy/install.sh <domen>
# Baza bo'sh ochiladi; maxfiy kalitlar va ega paroli shu yerda, serverda yaratiladi.
set -euo pipefail

DOMAIN="${1:-}"
APP=/opt/uboxpos
DATA=/var/lib/uboxpos
PNPM_VERSION=11.7.0

[ "$(id -u)" = 0 ] || { echo "root (sudo) bilan ishga tushiring"; exit 1; }
[ -n "$DOMAIN" ] || { echo "Foydalanish: sudo bash deploy/install.sh <domen>"; exit 1; }
[[ "$DOMAIN" =~ ^[a-z0-9.-]+$ ]] || { echo "Domen xato: $DOMAIN"; exit 1; }
[ "$(cd "$(dirname "$0")/.." && pwd -P)" = "$APP" ] || { echo "Repo $APP papkasida turishi kerak"; exit 1; }

echo "==> [1/6] Dasturlar"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -yq ca-certificates curl git gnupg openssl sqlite3 debian-keyring debian-archive-keyring apt-transport-https
if ! command -v node >/dev/null || [ "$(node -p 'process.versions.node.split(".")[0]')" -lt 22 ]; then
  curl -fsSL https://deb.nodesource.com/setup_22.x | bash -
  apt-get install -yq nodejs
fi
if ! command -v caddy >/dev/null; then
  curl -fsSL https://dl.cloudsmith.io/public/caddy/stable/gpg.key | gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -fsSL https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt > /etc/apt/sources.list.d/caddy-stable.list
  chmod o+r /usr/share/keyrings/caddy-stable-archive-keyring.gpg /etc/apt/sources.list.d/caddy-stable.list
  apt-get update -q
  apt-get install -yq caddy
fi
if ! command -v uv >/dev/null; then
  curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR=/usr/local/bin INSTALLER_NO_MODIFY_PATH=1 sh
fi
command -v pnpm >/dev/null || npm install -g "pnpm@$PNPM_VERSION"

echo "==> [2/6] Foydalanuvchi va papkalar"
id uboxpos >/dev/null 2>&1 || useradd --system --home-dir "$DATA" --shell /usr/sbin/nologin uboxpos
install -d -o uboxpos -g uboxpos -m 750 "$DATA" "$DATA/data" "$DATA/backups" "$DATA/downloads"

echo "==> [3/6] Sozlamalar (.env)"
FIRST_PASSWORD=""
if [ ! -f "$APP/backend/.env" ] && [ ! -f "$APP/bot/.env" ]; then
  FIRST_PASSWORD="$(openssl rand -hex 8)"
  SERVICE_TOKEN="$(openssl rand -hex 32)"
  (
    umask 077
    # "sqlite+aiosqlite:///" + "/var/lib/..." = mutlaq yo'l (to'rtta chiziqcha)
    cat > "$APP/backend/.env" <<ENV
DEBUG=false
DATABASE_URL=sqlite+aiosqlite:///$DATA/data/aptekapos.db
SECRET_KEY=$(openssl rand -hex 32)
CORS_ORIGINS=[]
ALLOWED_HOSTS=$DOMAIN,localhost,127.0.0.1
TIMEZONE=Asia/Tashkent
ADMIN_USERNAME=admin
ADMIN_PASSWORD=$FIRST_PASSWORD
OWNER_TELEGRAM_ID=
BOT_TOKEN=
SERVICE_TOKEN=$SERVICE_TOKEN
ADMIN_CHAT_IDS=[]
BACKUP_DIR=$DATA/backups
DOWNLOADS_DIR=$DATA/downloads
DESKTOP_DOWNLOAD_URL=
WEB_DIR=$APP/web/out
ENV
    cat > "$APP/bot/.env" <<ENV
BOT_TOKEN=
API_URL=http://127.0.0.1:8000
SERVICE_TOKEN=$SERVICE_TOKEN
ADMIN_IDS=[]
TIMEZONE=Asia/Tashkent
STATE_FILE=$DATA/bot-state.json
ENV
  )
elif [ ! -f "$APP/backend/.env" ] || [ ! -f "$APP/bot/.env" ]; then
  echo "backend/.env va bot/.env dan faqat bittasi bor — SERVICE_TOKEN mos bo'lmaydi. Tekshiring."
  exit 1
fi
chown root:uboxpos "$APP/backend/.env" "$APP/bot/.env"
chmod 640 "$APP/backend/.env" "$APP/bot/.env"

echo "==> [4/6] Server, bot va panel"
if [ -f "$DATA/data/aptekapos.db" ]; then # yangilashdan oldin bazaning izchil nusxasi
  runuser -u uboxpos -- sqlite3 "$DATA/data/aptekapos.db" ".backup $DATA/backups/yangilash-$(date +%Y%m%d-%H%M%S).db"
fi
export UV_PYTHON_INSTALL_DIR=/opt/uv-python # xizmat foydalanuvchisi ham o'qiy olsin (/root ichida emas)
(cd "$APP/backend" && uv sync --frozen --no-dev --python 3.12)
(cd "$APP/bot" && uv sync --frozen --no-dev --python 3.12)
(
  cd "$APP/web"
  pnpm install --frozen-lockfile
  rm -rf .next-desktop
  APTEKA_DESKTOP=1 pnpm build
  [ -f .next-desktop/pos/index.html ] || { echo "Panel yig'ilmadi"; exit 1; }
  rm -rf out
  mv .next-desktop out
)
chmod -R go+rX "$APP/backend/app" "$APP/backend/.venv" "$APP/bot/aptekabot" "$APP/bot/.venv" "$APP/web/out"
[ ! -d /opt/uv-python ] || chmod -R go+rX /opt/uv-python

echo "==> [5/6] Xizmatlar"
cp "$APP/deploy/uboxpos-server.service" "$APP/deploy/uboxpos-bot.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable uboxpos-server
systemctl restart uboxpos-server
if grep -q '^BOT_TOKEN=.' "$APP/bot/.env"; then
  systemctl enable uboxpos-bot
  systemctl restart uboxpos-bot
else
  echo "Bot o'tkazib yuborildi: bot/.env da BOT_TOKEN yo'q"
fi
sed "s/^__DOMAIN__/$DOMAIN/" "$APP/deploy/Caddyfile" > /etc/caddy/uboxpos.caddy
grep -qxF 'import /etc/caddy/uboxpos.caddy' /etc/caddy/Caddyfile || printf '\nimport /etc/caddy/uboxpos.caddy\n' >> /etc/caddy/Caddyfile
caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
systemctl reload-or-restart caddy

echo "==> [6/6] Tekshiruv"
for i in $(seq 1 30); do
  if curl -fs -o /dev/null http://127.0.0.1:8000/health; then break; fi
  [ "$i" -lt 30 ] || { journalctl -u uboxpos-server -n 40 --no-pager; exit 1; }
  sleep 2
done
echo
echo "Tayyor: https://$DOMAIN"
if [ -n "$FIRST_PASSWORD" ]; then
  echo "Login: admin"
  echo "Parol: $FIRST_PASSWORD   (kirgach Sozlamalar -> Profil'da almashtiring)"
fi
