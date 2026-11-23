@echo off
rem AptekaPOS ni yangilash: yangi kodni oladi, kutubxonalarni o'rnatadi va panelni qayta yig'adi.
rem Oldin: barcha AptekaPOS oynalarini (server, panel, bot) yoping. Ma'lumotlar (baza) saqlanib qoladi.
setlocal
cd /d "%~dp0"

echo [1/4] Zaxira nusxa (har ehtimolga qarshi)...
if exist "%~dp0backend\aptekapos.db" (
  if not exist "%~dp0backend\backups" mkdir "%~dp0backend\backups"
  copy /y "%~dp0backend\aptekapos.db" "%~dp0backend\backups\yangilashdan-oldin.db" >nul
)

echo [2/4] Yangi kod...
where git >nul 2>&1 && git pull --ff-only

echo [3/4] Server va bot kutubxonalari...
pushd "%~dp0backend" && call uv sync && popd
pushd "%~dp0bot" && call uv sync && popd

echo [4/4] Panel qayta yig'ilmoqda (bir necha daqiqa)...
pushd "%~dp0web"
call pnpm install --frozen-lockfile
call pnpm build
popd

echo.
echo Tayyor. Endi Ishga-tushirish.bat ni oching.
pause
endlocal
