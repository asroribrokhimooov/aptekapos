@echo off
rem AptekaPOS: server (backend) va panelni ishga tushiradi, keyin kassani ochadi.
rem Birinchi marta: uv va pnpm o'rnatilgan bo'lishi kerak (README ga qarang).
setlocal
cd /d "%~dp0"

echo [1/4] Server (backend) ishga tushmoqda...
start "AptekaPOS server" /min cmd /c "cd /d "%~dp0backend" && uv run uvicorn app.main:app --host 127.0.0.1 --port 8000"

echo [2/4] Panel ishga tushmoqda...
if not exist "%~dp0web\.next\BUILD_ID" (
  echo Panel birinchi marta yig'ilmoqda, bir necha daqiqa kuting...
  pushd "%~dp0web"
  call pnpm install --frozen-lockfile
  call pnpm build
  popd
)
start "AptekaPOS panel" /min cmd /c "cd /d "%~dp0web" && pnpm start"

echo [3/4] Telegram bot...
findstr /r /c:"^BOT_TOKEN=..*" "%~dp0bot\.env" >nul 2>&1
if errorlevel 1 (
  echo Bot o'tkazib yuborildi: bot\.env fayliga BOT_TOKEN yozilmagan.
) else (
  start "AptekaPOS bot" /min cmd /c "cd /d "%~dp0bot" && uv run python -m aptekabot.main"
)

echo [4/4] Kassa ochilmoqda...
timeout /t 6 /nobreak >nul
call "%~dp0Kassa.bat"
endlocal
