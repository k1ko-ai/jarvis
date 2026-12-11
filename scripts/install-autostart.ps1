# JARVIS 2.0 - start JARVIS by itself when the laptop starts (Phase 3M, Part 3).
# Creates the Task Scheduler task "\JARVIS\JARVIS backend" under your own Windows account.
# It runs the backend without a window; the backend also serves the app, so nothing else is
# needed. If it stops with an error, it is started again after a minute, up to 3 times
# in 10 minutes (backend\app\ops\supervise.py; log: .jarvis-data\logs\autostart.log).
#
#   .\scripts\install-autostart.ps1                 at laptop start, before you sign in (default)
#   .\scripts\install-autostart.ps1 -Mode SignIn    when you sign in to Windows
#
# -Mode Startup needs PowerShell "Run as administrator" (only to create the task: JARVIS itself
# runs with your normal rights) and asks for your Windows password: Windows keeps it with the
# task, JARVIS never sees it. If the keys in Windows Credential Manager turn out unreadable
# before sign-in, the script says so: then use -Mode SignIn.
# Remove the task:  .\scripts\uninstall-autostart.ps1
param(
    [ValidateSet('Startup', 'SignIn')][string]$Mode = 'Startup',
    [int]$Port = 8000
)
$ErrorActionPreference = 'Stop'
# The ScheduledTasks commands ignore $ErrorActionPreference set here (they are CIM commands run in
# their own module): each call passes -ErrorAction Stop, and the task is looked up after it is
# registered, so the script never says "Task created" when Windows refused it (F-9).
$Root = Resolve-Path (Join-Path $PSScriptRoot '..')
$backendDir = Join-Path $Root 'backend'
$pythonw = Join-Path $backendDir '.venv\Scripts\pythonw.exe'
$TaskPath = '\JARVIS\'
$TaskName = 'JARVIS backend'

function Write-Fail([string]$text) { Write-Host "ERROR: $text" -ForegroundColor Red; exit 1 }

if (-not (Test-Path $pythonw)) { Write-Fail 'backend\.venv not found. Run .\scripts\setup.ps1 first.' }
if (-not (Test-Path (Join-Path $Root 'frontend\dist\index.html'))) {
    Write-Fail 'the app is not built yet. Run:  cd frontend; npm run build'
}

$me = "$env:USERDOMAIN\$env:USERNAME"
$action = New-ScheduledTaskAction -Execute $pythonw -Argument '-m app.ops.supervise' -WorkingDirectory $backendDir
$settings = New-ScheduledTaskSettingsSet `
    -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -DontStopOnIdleEnd `
    -StartWhenAvailable -MultipleInstances IgnoreNew -Priority 5
$description = 'JARVIS backend on 127.0.0.1:' + $Port + '. Installed by scripts\install-autostart.ps1; remove with scripts\uninstall-autostart.ps1.'

if ($Mode -eq 'Startup') {
    $admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator)
    if (-not $admin) {
        Write-Fail ('creating a task that runs before sign-in needs PowerShell opened with "Run as administrator".' +
            "`n       Or start JARVIS when you sign in instead:  .\scripts\install-autostart.ps1 -Mode SignIn")
    }
    $trigger = New-ScheduledTaskTrigger -AtStartup
    Write-Host 'Windows will ask for your Windows password, so the task can start before you sign in.'
    Write-Host 'Windows keeps it with the task; JARVIS never sees it.'
    $credential = Get-Credential -UserName $me -Message 'Your Windows password (for the JARVIS start-up task)'
    if (-not $credential) { Write-Fail 'no password entered; nothing was changed.' }
    try {
        Register-ScheduledTask -TaskPath $TaskPath -TaskName $TaskName -Description $description `
            -Action $action -Trigger $trigger -Settings $settings -RunLevel Limited `
            -User $credential.UserName -Password $credential.GetNetworkCredential().Password -Force -ErrorAction Stop | Out-Null
    } catch {
        Write-Fail ("Windows did not accept the task: $($_.Exception.Message)" +
            "`n       A wrong password is the usual cause. Or use:  .\scripts\install-autostart.ps1 -Mode SignIn")
    } finally {
        $credential = $null
    }
} else {
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $me
    $principal = New-ScheduledTaskPrincipal -UserId $me -LogonType Interactive -RunLevel Limited
    try {
        Register-ScheduledTask -TaskPath $TaskPath -TaskName $TaskName -Description $description `
            -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Force -ErrorAction Stop | Out-Null
    } catch {
        Write-Fail "Windows did not accept the task: $($_.Exception.Message)"
    }
}
$task = Get-ScheduledTask -TaskPath $TaskPath -TaskName $TaskName -ErrorAction SilentlyContinue
if (-not $task) {
    Write-Fail ("the task was not created: Task Scheduler has no $TaskPath$TaskName. Nothing was changed." +
        "`n       Check:  Get-ScheduledTask -TaskPath '$TaskPath'")
}
Write-Host "Task created: $TaskPath$TaskName ($Mode)." -ForegroundColor Green

# Try it now, unless a JARVIS started by hand already holds the port.
$busy = Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue
if ($busy) {
    Write-Host ''
    Write-Host "JARVIS is already running (port $Port is busy), so the task was not started now." -ForegroundColor Yellow
    $when = if ($Mode -eq 'Startup') { 'the laptop starts' } else { 'you sign in to Windows' }
    Write-Host "It starts by itself the next time $when. To try it at once: close the running"
    Write-Host "JARVIS, then run:  Start-ScheduledTask -TaskPath '$TaskPath' -TaskName '$TaskName'"
    exit 0
}

Start-ScheduledTask -TaskPath $TaskPath -TaskName $TaskName -ErrorAction Stop
$health = $null
for ($i = 0; $i -lt 90; $i++) {
    try { $health = Invoke-RestMethod "http://127.0.0.1:$Port/api/v1/health" -TimeoutSec 2; break } catch { Start-Sleep -Seconds 1 }
}
if (-not $health) {
    Write-Fail "the task started but JARVIS did not answer in 90 s. See .jarvis-data\logs\jarvis.log"
}
Write-Host "JARVIS answers on http://127.0.0.1:$Port (status: $($health.status))." -ForegroundColor Green
$reason = $health.memory.locked_reason
if ($Mode -eq 'Startup' -and $reason -in @('key_missing', 'secret_store_read_only')) {
    Write-Host ''
    Write-Host 'The keys in Windows Credential Manager are not readable from the start-up task.' -ForegroundColor Yellow
    Write-Host 'Switch to starting at sign-in:  .\scripts\install-autostart.ps1 -Mode SignIn' -ForegroundColor Yellow
    exit 2
}
if ($reason) { Write-Host "Note: memory is locked ($reason). See Settings -> Memory." -ForegroundColor Yellow }
exit 0
