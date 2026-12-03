# Ubox POS backend + Telegram bot (bitta konteyner). Baza, zaxiralar va bot holati — /data volume'da.
FROM python:3.12-slim-bookworm
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never

WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project --no-cache

WORKDIR /app/bot
COPY bot/pyproject.toml bot/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project --no-cache

COPY backend/app /app/backend/app
COPY bot/aptekabot /app/bot/aptekabot
COPY deploy/railway/start.sh /app/start.sh

# Server root sifatida ishlamaydi: start.sh volume egasini to'g'rilaydi va shu foydalanuvchiga o'tadi
RUN useradd --system --uid 10001 --user-group --no-create-home --home-dir /tmp --shell /usr/sbin/nologin app

WORKDIR /app
CMD ["bash", "/app/start.sh"]
