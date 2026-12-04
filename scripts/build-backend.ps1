# Builds the AFH Python backend into a self-contained one-folder app with PyInstaller:
#   desktop\backend-dist\afh-backend\afh-backend.exe --headless
# electron-builder then copies that folder into the installer as resources\backend (see
# desktop\package.json -> build.extraResources).
#
# Usage (from anywhere, Windows PowerShell 5.1 or newer):
#   powershell -ExecutionPolicy Bypass -File scripts\build-backend.ps1
#
# Requires the repo's .venv (created by AFH.bat or `python -m venv .venv`) with
# requirements.txt installed. PyInstaller is installed into that venv if it is missing.
#
# -Name afh -Dist cli-dist builds the standalone terminal app instead (same program, called afh).
# $env:PYTHON picks the interpreter.

param([string]$Name = 'afh-backend', [string]$Dist = 'desktop\backend-dist')

$ErrorActionPreference = 'Stop'

$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$Python = if ($env:PYTHON) { $env:PYTHON } else { Join-Path $Root '.venv\Scripts\python.exe' }
$DistPath = Join-Path $Root $Dist
$WorkPath = Join-Path $Root 'desktop\backend-build'
$Entry = Join-Path $Root 'run.py'
$WebDir = Join-Path $Root 'web'

if (-not $env:PYTHON -and -not (Test-Path $Python)) {
    throw "Python venv not found at $Python. Create it first: python -m venv .venv; .venv\Scripts\python -m pip install -r requirements.txt"
}
if (-not (Test-Path $WebDir)) {
    throw "web\ folder not found at $WebDir"
}

Write-Host "==> Using $Python"
# (no 2>$null here: PowerShell 5.1 turns native stderr into a terminating error under -ErrorAction Stop)
& $Python -c "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('PyInstaller') else 1)"
if ($LASTEXITCODE -ne 0) {
    Write-Host "==> PyInstaller not found in the venv; installing..."
    & $Python -m pip install --upgrade pyinstaller
    if ($LASTEXITCODE -ne 0) { throw "pip install pyinstaller failed" }
}
& $Python -m PyInstaller --version
if ($LASTEXITCODE -ne 0) { throw "PyInstaller is not runnable" }

# The computer tool's UI Automation goes through comtypes, whose wrappers for UIAutomationCore are
# generated on first use; generate them now so the frozen app ships them.
& $Python -c "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('comtypes') else 1)"
if ($LASTEXITCODE -ne 0) { & $Python -m pip install "comtypes>=1.4"; if ($LASTEXITCODE -ne 0) { throw "pip install comtypes failed" } }
& $Python -c "import comtypes.client as c; c.GetModule('UIAutomationCore.dll')"
if ($LASTEXITCODE -ne 0) { throw "Couldn't generate the UI Automation wrappers" }

if (Test-Path (Join-Path $DistPath $Name)) {
    Write-Host "==> Removing previous build at $DistPath\$Name"
    Remove-Item -Recurse -Force (Join-Path $DistPath $Name)
}

# WEB_DIR in afh\api.py is Path(__file__).resolve().parent.parent / "web". Inside the frozen
# app afh\api.py lives (virtually) at <_internal>\afh\api.py, so that resolves to
# <_internal>\web, which is exactly where "--add-data web;web" puts the UI. No source change needed.
$PyArgs = @(
    '-m', 'PyInstaller',
    '--noconfirm',
    '--clean',
    '--onedir',
    '--console',
    '--name', $Name,
    '--distpath', $DistPath,
    '--workpath', $WorkPath,
    '--specpath', $WorkPath,
    '--paths', $Root,
    '--add-data', "$WebDir;web",
    '--add-data', "$Root/afh/engine/data;afh/engine/data",
    # our own package + the MCP SDK (2.x: mcp, mcp_types, httpx2 are separate distributions)
    '--collect-submodules', 'afh',
    '--collect-all', 'textual',  # the terminal app: its stylesheets and widgets load by name
    '--collect-submodules', 'mcp.client',
    '--collect-submodules', 'mcp.shared',
    '--collect-submodules', 'mcp_types',
    '--collect-submodules', 'httpx2',
    '--collect-submodules', 'httpx',
    '--collect-submodules', 'websockets',  # the browser tool imports it lazily
    '--collect-submodules', 'asyncssh',  # the server install imports it lazily (password sign-in)
    '--collect-submodules', 'comtypes',  # Windows UI Automation for the computer tool (wrappers generated below)
    '--copy-metadata', 'mcp',
    # uvicorn picks its implementation modules by string at runtime
    '--hidden-import', 'uvicorn.logging',
    '--hidden-import', 'uvicorn.loops.auto',
    '--hidden-import', 'uvicorn.loops.asyncio',
    '--hidden-import', 'uvicorn.protocols.http.auto',
    '--hidden-import', 'uvicorn.protocols.http.h11_impl',
    '--hidden-import', 'uvicorn.protocols.http.httptools_impl',
    '--hidden-import', 'uvicorn.protocols.websockets.auto',
    '--hidden-import', 'uvicorn.protocols.websockets.websockets_impl',
    '--hidden-import', 'uvicorn.protocols.websockets.websockets_sansio_impl',
    '--hidden-import', 'uvicorn.protocols.websockets.wsproto_impl',
    '--hidden-import', 'uvicorn.lifespan.on',
    '--hidden-import', 'uvicorn.lifespan.off',
    '--hidden-import', 'anyio._backends._asyncio',
    '--hidden-import', 'fastapi',
    '--hidden-import', 'pydantic',
    '--hidden-import', 'zstandard',
    '--hidden-import', 'qrcode',
    '--hidden-import', 'PIL.ImageGrab',  # the computer tool captures the screen
    '--hidden-import', 'PIL._imaging',
    '--hidden-import', 'win32crypt',  # DPAPI, for importing a ChatGPT session from Chrome
    '--hidden-import', 'pywintypes',
    # the desktop shell is Electron now; never pull pywebview or Tk into the exe
    '--exclude-module', 'webview',
    '--exclude-module', 'tkinter',
    '--exclude-module', '_tkinter',
    $Entry
)

Write-Host "==> Building $Name (this takes a minute or two)..."
& $Python @PyArgs
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed (exit $LASTEXITCODE)" }

$Exe = Join-Path $DistPath "$Name\$Name.exe"
$Web = Join-Path $DistPath "$Name\_internal\web\index.html"
if (-not (Test-Path $Exe)) { throw "Build finished but $Exe is missing" }
if (-not (Test-Path $Web)) { throw "Build finished but the UI was not bundled ($Web is missing)" }

$SizeMB = [math]::Round(((Get-ChildItem -Recurse (Join-Path $DistPath $Name) | Measure-Object -Property Length -Sum).Sum / 1MB), 1)
Write-Host ""
Write-Host "==> Backend built: $Exe ($SizeMB MB)"
Write-Host "    Smoke test:  `$env:AFH_HOME='C:\temp\afh-test'; & '$Exe' --headless"
