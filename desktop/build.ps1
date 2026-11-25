# Ubox POS Windows o'rnatuvchisini (Setup.exe) yig'adi.
# Ishga tushirish (repo ildizidan yoki istalgan joydan):  powershell -ExecutionPolicy Bypass -File desktop\build.ps1
# Kerak: uv, pnpm, Node.js. Natija: desktop\dist\UboxPOS-Setup-<versiya>.exe
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

# Yig'ish vositalari aniq versiyada (har safar bir xil natija; yangi versiya kutilmaganda buzmasin)
$PyInstaller = "pyinstaller==6.22.3"
$PyHooks = "pyinstaller-hooks-contrib==2026.10"

# Raqamli imzo (ixtiyoriy). Sertifikat bo'lsa, electron-builder Setup.exe va ichidagi barcha .exe larni o'zi imzolaydi:
#   $env:CSC_LINK = "C:\yo'l\sertifikat.pfx"   (yoki base64 matni)
#   $env:CSC_KEY_PASSWORD = "<pfx paroli>"
# Imzosiz yig'ilsa ham ishlaydi, faqat Windows SmartScreen "noma'lum nashriyotchi" deb ogohlantiradi.
if (-not $env:CSC_LINK -and -not $env:WIN_CSC_LINK) {
  Write-Host "Eslatma: CSC_LINK berilmagan - o'rnatuvchi imzosiz yig'iladi." -ForegroundColor Yellow
}

function Invoke-Step([string]$title, [string]$dir, [scriptblock]$cmd) {
  Write-Host ""
  Write-Host "==> $title" -ForegroundColor Cyan
  Push-Location $dir
  try {
    & $cmd
    if ($LASTEXITCODE -ne 0) { throw "$title muvaffaqiyatsiz (kod $LASTEXITCODE)" }
  } finally { Pop-Location }
}

function Remove-Dir([string]$path) {
  if (Test-Path $path) { Remove-Item -Recurse -Force $path }
}

# 1. Panel -> statik fayllar (web\out)
Remove-Dir "$root\web\out"
Remove-Dir "$root\web\.next-desktop"
Invoke-Step "Panel (web\out)" "$root\web" {
  $env:APTEKA_DESKTOP = "1"
  pnpm install --frozen-lockfile
  if ($LASTEXITCODE -eq 0) { pnpm build }
  Remove-Item Env:APTEKA_DESKTOP
}
# Next.js statik eksportni distDir (.next-desktop) ga yozadi - uni web\out ga ko'chiramiz
Remove-Dir "$root\web\out"
Move-Item "$root\web\.next-desktop" "$root\web\out"
if (-not (Test-Path "$root\web\out\pos\index.html")) { throw "Panel yig'ilmadi: web\out\pos\index.html yo'q" }

# 2. Server -> backend\dist\aptekapos-server\aptekapos-server.exe
Remove-Dir "$root\backend\dist"
Remove-Dir "$root\backend\build"
Invoke-Step "Server (aptekapos-server.exe)" "$root\backend" {
  uv sync --frozen
  if ($LASTEXITCODE -eq 0) {
    uv run --with $PyInstaller --with $PyHooks pyinstaller --noconfirm --clean --log-level WARN --name aptekapos-server `
      --distpath dist --workpath build\pyi --specpath build `
      --collect-submodules app --collect-submodules uvicorn `
      --hidden-import aiosqlite --hidden-import sqlalchemy.dialects.sqlite.aiosqlite `
      --collect-data tzdata --collect-submodules tzdata --collect-submodules fpdf --collect-data fpdf `
      --add-data "$root\backend\app\fonts;app\fonts" --add-data "$root\backend\app\assets;app\assets" desktop_server.py
  }
}

# 3. Telegram bot -> bot\dist\aptekapos-bot\aptekapos-bot.exe
Remove-Dir "$root\bot\dist"
Remove-Dir "$root\bot\build"
Invoke-Step "Telegram bot (aptekapos-bot.exe)" "$root\bot" {
  uv sync --frozen
  if ($LASTEXITCODE -eq 0) {
    uv run --with $PyInstaller --with $PyHooks pyinstaller --noconfirm --clean --log-level WARN --name aptekapos-bot `
      --distpath dist --workpath build\pyi --specpath build `
      --collect-submodules aptekabot --collect-submodules aiogram `
      --collect-data tzdata --collect-submodules tzdata desktop_bot.py
  }
}

# Standart ega (login va parol xeshi): kerakli.md -> desktop\default-owner.json (git'ga kirmaydi)
Invoke-Step "Standart ega" "$root\backend" { uv run --frozen python ..\desktop\make-default-owner.py }

# 4. Ilova va o'rnatuvchi -> desktop\dist\UboxPOS-Setup-<versiya>.exe
Remove-Dir "$root\desktop\dist"
Invoke-Step "Ilova kutubxonalari (npm ci)" "$root\desktop" { npm ci }

# Electron'ning o'z o'rnatish skripti ba'zi kompyuterlarda arxivni ochishda qotib qoladi.
# Shuning uchun Electron'ni o'zimiz yuklaymiz: rasmiy SHA256 bilan tekshirib, node_modules\electron\dist ga ochamiz.
$electronDir = Join-Path $root "desktop\node_modules\electron"
if (-not (Test-Path "$electronDir\dist\electron.exe")) {
  Write-Host ""
  Write-Host "==> Electron yuklanmoqda" -ForegroundColor Cyan
  $ver = (Get-Content "$electronDir\package.json" -Raw | ConvertFrom-Json).version
  $name = "electron-v$ver-win32-x64.zip"
  $cache = Join-Path $env:LOCALAPPDATA "AptekaPOS-build"
  New-Item -ItemType Directory -Force $cache | Out-Null
  $zip = Join-Path $cache $name
  $base = "https://github.com/electron/electron/releases/download/v$ver"
  $sums = (& curl.exe -sSL --fail "$base/SHASUMS256.txt") -join "`n"
  if ($LASTEXITCODE -ne 0) { throw "SHASUMS256.txt yuklanmadi" }
  $expected = ([regex]::Match($sums, "([0-9a-f]{64}) \*?$([regex]::Escape($name))")).Groups[1].Value
  if (-not $expected) { throw "$name uchun nazorat yig'indisi topilmadi" }
  if (-not (Test-Path $zip) -or (Get-FileHash $zip -Algorithm SHA256).Hash -ne $expected.ToUpper()) {
    & curl.exe -sSL --fail --retry 3 -o $zip "$base/$name"
    if ($LASTEXITCODE -ne 0) { throw "Electron yuklanmadi" }
  }
  if ((Get-FileHash $zip -Algorithm SHA256).Hash -ne $expected.ToUpper()) { throw "Electron arxivining nazorat yig'indisi mos emas" }
  Remove-Dir "$electronDir\dist"
  New-Item -ItemType Directory -Force "$electronDir\dist" | Out-Null
  # Windows'ning o'z tar'i ZIP'ni ochadi (Git Bash'dagi GNU tar ocholmaydi) - shuning uchun aniq yo'l bilan
  $winTar = Join-Path $env:SystemRoot "System32\tar.exe"
  if (Test-Path $winTar) {
    & $winTar -xf $zip -C "$electronDir\dist"
    if ($LASTEXITCODE -ne 0) { throw "Electron arxivi ochilmadi" }
  } else {
    Expand-Archive -Path $zip -DestinationPath "$electronDir\dist" -Force
  }
  if (-not (Test-Path "$electronDir\dist\electron.exe")) { throw "Electron arxivi ochilmadi: electron.exe yo'q" }
  Set-Content -Path "$electronDir\path.txt" -Value "electron.exe" -NoNewline -Encoding ascii
}

Invoke-Step "O'rnatuvchi (Setup.exe)" "$root\desktop" { npm run dist }

$setup = Get-ChildItem "$root\desktop\dist\UboxPOS-Setup-*.exe" | Select-Object -First 1
if (-not $setup) { throw "Setup.exe yaratilmadi" }

# Panelning /download sahifasi uchun: server o'rnatuvchini backend\downloads dan beradi (eskilari olib tashlanadi)
$downloads = "$root\backend\downloads"
New-Item -ItemType Directory -Force $downloads | Out-Null
Get-ChildItem "$downloads\*POS-Setup-*.exe" -ErrorAction SilentlyContinue | Remove-Item -Force
Copy-Item $setup.FullName $downloads
Write-Host "Panelda yuklab olish uchun qo'yildi: $downloads\$($setup.Name)  (sahifa: /download)"
Write-Host ""
Write-Host ("Tayyor: {0}  ({1:N0} MB)" -f $setup.FullName, ($setup.Length / 1MB)) -ForegroundColor Green
