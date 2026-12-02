[CmdletBinding()]
param([switch]$Check, [ValidateRange(1024,65535)][int]$Port=8765)
$ErrorActionPreference = "Stop"
$runtime = Join-Path $env:LOCALAPPDATA 'ThetaTAS\mcp-v2'
$python = Join-Path $runtime 'Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    & python -m venv $runtime
    if ($LASTEXITCODE -ne 0) { throw "Python venv setup failed." }
}
& $python -c "from importlib import util; import sys; from importlib.metadata import version; sys.exit(0 if util.find_spec('PIL') and util.find_spec('mcp') and (2,3) <= tuple(map(int, version('mcp').split('.')[:2])) < (3,0) else 1)"
if ($LASTEXITCODE -ne 0) {
    & $python -m pip install --disable-pip-version-check -r (Join-Path $PSScriptRoot 'requirements-mcp.txt')
    if ($LASTEXITCODE -ne 0) { throw "MCP dependency installation failed." }
}
if ($Check) {
    & $python -X utf8 (Join-Path $PSScriptRoot 'agent.py') --check --port $Port
} else {
    & (Join-Path $PSScriptRoot 'Start-Theta.ps1') -Port $Port
    & $python -X utf8 (Join-Path $PSScriptRoot 'agent.py') --port $Port
}
exit $LASTEXITCODE
