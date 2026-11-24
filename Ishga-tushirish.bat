@echo off
rem Ubox POS: server (backend) va panelni ishga tushiradi, keyin kassani ochadi.
rem Birinchi marta: uv va pnpm o'rnatilgan bo'lishi kerak (README ga qarang).
rem Kod yangilangandan keyin (git pull) - Yangilash.bat ni ishga tushiring.
setlocal
cd /d "%~dp0"

if not exist "%~dp0backend\.env" (
  echo XATO: backend\.env fayli yo'q. backend\.env.example dan nusxa olib to'ldiring ^(README^).
  pause
  exit /b 1
)

echo [1/4] Server (backend) ishga tushmoqda...
rem /k - server xato bilan to'xtasa, oyna yopilmaydi va sababi ko'rinib turadi
start "Ubox POS server" /min cmd /k "cd /d "%~dp0backend" && uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers --no-server-header"

echo [2/4] Panel ishga tushmoqda...
if not exist "%~dp0web\.next\BUILD_ID" (
  echo Panel birinchi marta yig'ilmoqda, bir necha daqiqa kuting...
  pushd "%~dp0web"
  call pnpm install --frozen-lockfile
  call pnpm build
  popd
)
start "Ubox POS panel" /min cmd /k "cd /d "%~dp0web" && pnpm start"

echo [3/4] Telegram bot...
findstr /r /c:"^BOT_TOKEN=..*" "%~dp0bot\.env" >nul 2>&1
if errorlevel 1 (
  echo Bot o'tkazib yuborildi: bot\.env fayliga BOT_TOKEN yozilmagan.
) else (
  start "Ubox POS bot" /min cmd /k "cd /d "%~dp0bot" && uv run python -m aptekabot.main"
)

echo [4/4] Server tayyor bo'lishini kutyapmiz...
set /a TRIES=0
:wait
set /a TRIES+=1
curl -s -o nul -f http://127.0.0.1:8000/health && goto ready
if %TRIES% geq 45 goto failed
timeout /t 2 /nobreak >nul
goto wait

:failed
echo.
echo XATO: server 90 soniyada ishga tushmadi. Vazifalar panelidagi "Ubox POS server" oynasini oching -
echo u yerda sababi yozilgan (ko'pincha: backend\.env dagi SECRET_KEY / ADMIN_PASSWORD / SERVICE_TOKEN).
pause
exit /b 1

:ready
timeout /t 3 /nobreak >nul
call "%~dp0Kassa.bat"
endlocal
