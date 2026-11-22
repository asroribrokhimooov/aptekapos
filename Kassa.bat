@echo off
rem AptekaPOS kassasini alohida oynada ochadi. Chek so'rovsiz, to'g'ridan-to'g'ri asosiy (default) printerga chiqadi.
rem --kiosk-printing: chop etish oynasini ko'rsatmaydi. Alohida profil: flag Chrome/Edge allaqachon ochiq bo'lsa ham ishlaydi.
setlocal
set "URL=http://localhost:3001/pos"
set "PROFILE=%LOCALAPPDATA%\AptekaPOS\kassa-profil"

set "BROWSER="
if exist "%ProgramFiles%\Google\Chrome\Application\chrome.exe" set "BROWSER=%ProgramFiles%\Google\Chrome\Application\chrome.exe"
if not defined BROWSER if exist "%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe" set "BROWSER=%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"
if not defined BROWSER if exist "%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe" set "BROWSER=%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"
if not defined BROWSER if exist "%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe" set "BROWSER=%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"
if not defined BROWSER if exist "%ProgramFiles%\Microsoft\Edge\Application\msedge.exe" set "BROWSER=%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"

if not defined BROWSER (
  echo Chrome yoki Edge topilmadi. Ulardan birini o'rnating.
  pause
  exit /b 1
)

start "" "%BROWSER%" --kiosk-printing --user-data-dir="%PROFILE%" --no-first-run --start-maximized --app=%URL%
endlocal
