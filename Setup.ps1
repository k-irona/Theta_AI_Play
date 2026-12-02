[CmdletBinding()]
param([int]$Port=8765,[switch]$CheckOnly,[string]$ThreadId=$env:CODEX_THREAD_ID)
$ErrorActionPreference="Stop"
Push-Location -LiteralPath $PSScriptRoot
try {
    $python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $python)) {
        & python -m venv .venv
        if ($LASTEXITCODE -ne 0) {throw 'Install Windows Python 3.10+ with tkinter and venv.'}
    }
    & $python -m pip install --disable-pip-version-check -r requirements-mcp.txt
    if ($LASTEXITCODE -ne 0) {throw 'Dependency installation failed.'}
    & $python -X utf8 -c "import tkinter, hud, theta_mcp, host; print('Theta environment ready')"
    if ($LASTEXITCODE -ne 0) {throw 'Environment check failed.'}
    if ($CheckOnly) {return}
    & .\Start-Theta.ps1 -Port $Port
    if ($ThreadId) {
        & $python -X utf8 host.py --port $Port bind manager --thread $ThreadId
        if ($LASTEXITCODE -ne 0) {throw 'Could not bind the specified management chat.'}
    }
    Start-Process -FilePath (Join-Path $PSScriptRoot '.venv\Scripts\pythonw.exe') -ArgumentList @('hud.py','--port',"$Port") -WorkingDirectory $PSScriptRoot -WindowStyle Hidden
    & $python -X utf8 theta.py --port $Port health
    if ($LASTEXITCODE -ne 0) {throw 'Game health check failed.'}
} finally {Pop-Location}
