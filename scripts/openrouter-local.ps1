param(
    [ValidateSet('Start','RestartApi','Status','Stop')][string]$Action = 'Status',
    [switch]$EnableLive
)
$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot -Parent
$python = Join-Path $repo '.venv/Scripts/python.exe'
$localConfig = Join-Path $env:LOCALAPPDATA 'AFOS/openrouter-dev/config.json'
$stateDir = Join-Path $repo 'artifacts/openrouter-smoke'
$stateFile = Join-Path $stateDir 'processes.json'
$pgData = Join-Path $stateDir 'data'
$pgCtl = 'C:\Program Files\PostgreSQL\17\bin\pg_ctl.exe'
$nodeDir = Join-Path $repo 'artifacts/node22/node_modules/node/bin'
$node = Join-Path $nodeDir 'node.exe'
$next = Join-Path $repo 'apps/web/node_modules/next/dist/bin/next'
$state = @{ api = 0; web = 0 }
if (Test-Path $stateFile) {
    $saved = Get-Content $stateFile -Raw | ConvertFrom-Json
    $state.api = [int]$saved.api
    $state.web = [int]$saved.web
}
function Quote-Path([string]$Value) { return ([char]34 + $Value + [char]34) }
function Stop-Owned([string]$Kind) {
    $processId = $state[$Kind]
    if (-not $processId) { return }
    $processInfo = Get-CimInstance Win32_Process -Filter "ProcessId=$processId"
    if ($processInfo) {
        $expected = if ($Kind -eq 'api') { 'openrouter_local_api.py' } else { 'next/dist/bin/next' }
        $normalizedCommand = $processInfo.CommandLine.Replace('\','/')
        if (-not $normalizedCommand.Contains($repo.Replace('\','/')) -or -not $normalizedCommand.Contains($expected)) {
            throw 'PID no longer belongs to this worktree; inspect before stopping.'
        }
        # Python/Next may spawn a worker; stop only descendants of the verified owner.
        Get-CimInstance Win32_Process -Filter "ParentProcessId=$processId" |
            ForEach-Object { Stop-Process -Id $_.ProcessId -ErrorAction SilentlyContinue }
        Stop-Process -Id $processId -ErrorAction SilentlyContinue
    }
    $state[$Kind] = 0
}
function Start-Api {
    if (Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue) {
        throw 'API port occupied; inspect before starting.'
    }
    $argsList = @((Quote-Path (Join-Path $repo 'scripts/openrouter_local_api.py')), 'api', '--config', (Quote-Path $localConfig))
    if ($EnableLive) { $argsList += '--enable-live' }
    $started = Start-Process $python -ArgumentList $argsList -WorkingDirectory $repo -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $stateDir 'api.out.log') -RedirectStandardError (Join-Path $stateDir 'api.err.log')
    $state.api = $started.Id
}
if ($Action -eq 'Status') {
    $configData = Get-Content $localConfig -Raw | ConvertFrom-Json
    $keyState = if ([string]::IsNullOrWhiteSpace($configData.OPENROUTER_API_KEY)) { 'absent' } else { 'present' }
    [pscustomobject]@{
        OpenRouterKey=$keyState
        ApiListening=[bool](Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue)
        WebListening=[bool](Get-NetTCPConnection -LocalPort 3000 -State Listen -ErrorAction SilentlyContinue)
        DatabaseListening=[bool](Get-NetTCPConnection -LocalPort 55439 -State Listen -ErrorAction SilentlyContinue)
        LiveClaimed=(Test-Path (Join-Path $stateDir 'live-started'))
    }
    return
}
if ($Action -eq 'Stop') {
    Stop-Owned 'api'
    Stop-Owned 'web'
    & $pgCtl -D $pgData -m fast -w stop
    if ($LASTEXITCODE -ne 0) { throw 'Database stop failed' }
} elseif ($Action -eq 'RestartApi') {
    if ($EnableLive -and (Test-Path (Join-Path $stateDir 'live-started'))) { throw 'Smoke already claimed; no automatic reset.' }
    Stop-Owned 'api'
    Start-Api
} else {
    if ($EnableLive) { throw 'Prepare first; live requires a separate RestartApi action after budget agreement.' }
    if (Get-NetTCPConnection -LocalPort 3000 -State Listen -ErrorAction SilentlyContinue) { throw 'Web port occupied.' }
    if (-not (Test-Path $node)) { throw 'Dedicated Node 22 missing.' }
    Start-Api
    $env:AFOS_API_BASE_URL = 'http://127.0.0.1:8000'
    Remove-Item Env:\OPENROUTER_API_KEY -ErrorAction SilentlyContinue
    Remove-Item Env:\OPENAI_API_KEY -ErrorAction SilentlyContinue
    $web = Start-Process $node -ArgumentList @((Quote-Path $next), 'dev', '--hostname', '127.0.0.1', '--port', '3000') -WorkingDirectory (Join-Path $repo 'apps/web') -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $stateDir 'web.out.log') -RedirectStandardError (Join-Path $stateDir 'web.err.log')
    $state.web = $web.Id
}
$state | ConvertTo-Json | Set-Content $stateFile -Encoding UTF8
Write-Output 'Local action completed; use Status and /ready to verify startup.'
