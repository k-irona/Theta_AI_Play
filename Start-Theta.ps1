[CmdletBinding()]
param([ValidateRange(1024,65535)][int]$Port = 8765)
$ErrorActionPreference = "Stop"
$base = "http://127.0.0.1:$Port/api/v1"
function Get-Bridge {
    try {
        $request = [System.Net.HttpWebRequest]::Create("$base/health")
        $request.Proxy = $null
        $request.Timeout = 2000
        $request.ReadWriteTimeout = 2000
        $response = $request.GetResponse()
        try {
            $reader = New-Object System.IO.StreamReader($response.GetResponseStream())
            try { $health = $reader.ReadToEnd() | ConvertFrom-Json } finally { $reader.Dispose() }
            if ($health.schema_version -eq 1 -and $health.status -eq "ok" -and $health.address -eq $base) { return $health }
        } finally { $response.Dispose() }
    } catch { return $null }
}
$state = Get-Bridge
if (-not $state) {
    if (Get-Process -Name 'Theta and Paralldox on Worldlines' -ErrorAction SilentlyContinue) {
        throw "Theta is already running without a bridge on port $Port. Save and exit normally, or specify its existing -Port."
    }
    $steam = (Get-ItemProperty -LiteralPath 'HKCU:\Software\Valve\Steam').SteamExe
    if (-not (Test-Path -LiteralPath $steam)) { throw "Steam executable not found." }
    Start-Process -FilePath $steam -ArgumentList '-applaunch','3219580','--llm-api','--llm-port',"$Port"
    $deadline = (Get-Date).AddSeconds(60)
    do {
        Start-Sleep -Milliseconds 500
        $state = Get-Bridge
    } until ($state -or (Get-Date) -ge $deadline)
}
if (-not $state) { throw "Game API did not start. Check the Steam launch window and the selected port." }
Write-Output "Theta TAS connected: $base"
if (-not $state.level_ready) { Write-Output "Select a save in the title window and press Play. Use a test slot for TAS." }
else { Write-Output "A level is ready for observation." }
