$ErrorActionPreference = "Stop"

$projectRoot = (Resolve-Path $PSScriptRoot).Path
$port = 8501
$streamlitPattern = '(?i)(?:-m\s+streamlit\s+run|streamlit(?:\.web\.cli)?\s+run)'
$entryPointPattern = '(?i)(?:^|[\\/"\s])(?:interviewer_matcha|interview)\.py(?:["\s]|$)'
$processes = @(Get-CimInstance Win32_Process)
$listeners = @(
    Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue |
        Select-Object -ExpandProperty OwningProcess -Unique
)
$targets = @{}
$unrecognized = @()

foreach ($listenerId in $listeners) {
    $listener = $processes |
        Where-Object { $_.ProcessId -eq $listenerId } |
        Select-Object -First 1

    if ($null -eq $listener -or
        $listener.CommandLine -notmatch $streamlitPattern -or
        $listener.CommandLine -notmatch $entryPointPattern) {
        $unrecognized += $listenerId
        continue
    }

    $targets[$listener.ProcessId] = $listener
    $parent = $processes |
        Where-Object { $_.ProcessId -eq $listener.ParentProcessId } |
        Select-Object -First 1
    if ($null -ne $parent -and
        $parent.Name -match '(?i)^python(?:w)?\.exe$' -and
        $parent.CommandLine -match $streamlitPattern -and
        $parent.CommandLine -match $entryPointPattern) {
        $targets[$parent.ProcessId] = $parent
    }
}

if ($unrecognized.Count -gt 0) {
    throw "Port $port is in use by an unrecognized process (PID $($unrecognized -join ', ')). It was left running."
}

foreach ($processId in $targets.Keys) {
    if (Get-Process -Id $processId -ErrorAction SilentlyContinue) {
        Stop-Process -Id $processId -Force
        Write-Host "Stopped stale Legacy Keeper Streamlit process $processId."
    }
}

for ($attempt = 0; $attempt -lt 20; $attempt++) {
    $remainingListeners = @(
        Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    )
    if ($remainingListeners.Count -eq 0) {
        break
    }
    Start-Sleep -Milliseconds 250
}

if ($remainingListeners.Count -gt 0) {
    throw "Port $port is still in use after stopping the Legacy Keeper server."
}

Set-Location $projectRoot
$pythonPath = Join-Path $projectRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $pythonPath)) {
    $pythonPath = (Get-Command python -ErrorAction Stop).Source
}
Write-Host "Starting Legacy Keeper on http://localhost:$port"
& $pythonPath -m streamlit run (Join-Path $projectRoot "interviewer_matcha.py") --server.port $port
exit $LASTEXITCODE
