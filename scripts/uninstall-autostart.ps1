# JARVIS 2.0 - stop starting JARVIS by itself (Phase 3M, Part 3).
# Stops the JARVIS started by the task and removes the task "\JARVIS\JARVIS backend".
# Your data in .jarvis-data is not touched.
# Run from the repository root:  .\scripts\uninstall-autostart.ps1
$ErrorActionPreference = 'Stop'
$TaskPath = '\JARVIS\'
$TaskName = 'JARVIS backend'

$task = Get-ScheduledTask -TaskPath $TaskPath -TaskName $TaskName -ErrorAction SilentlyContinue
if (-not $task) {
    Write-Host 'There is no JARVIS start-up task: nothing to remove.'
    exit 0
}
function Stop-JarvisTree {
    # The task runs the supervisor (python -m app.ops.supervise), which runs the backend as its
    # child. Stopping the task ends only the first process, so end the whole tree, children first.
    $all = @(Get-CimInstance Win32_Process)
    $tree = @($all | Where-Object { $_.CommandLine -like '*-m app.ops.supervise*' } | ForEach-Object { $_.ProcessId })
    for ($i = 0; $i -lt $tree.Count; $i++) {
        $tree += @($all | Where-Object { $_.ParentProcessId -eq $tree[$i] -and $tree -notcontains $_.ProcessId } |
            ForEach-Object { $_.ProcessId })
    }
    [array]::Reverse($tree)
    foreach ($id in $tree) { Stop-Process -Id $id -Force -ErrorAction SilentlyContinue }
}

try {
    Stop-JarvisTree  # first, while the supervisor still links the backend to the task
    # -ErrorAction Stop: the ScheduledTasks commands ignore $ErrorActionPreference set here (F-9).
    Stop-ScheduledTask -TaskPath $TaskPath -TaskName $TaskName -ErrorAction Stop
    Unregister-ScheduledTask -TaskPath $TaskPath -TaskName $TaskName -Confirm:$false -ErrorAction Stop
} catch {
    Write-Host "ERROR: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host 'A task that starts before sign-in can only be removed from PowerShell "Run as administrator".'
    exit 1
}
if (Get-ScheduledTask -TaskPath $TaskPath -TaskName $TaskName -ErrorAction SilentlyContinue) {
    Write-Host 'ERROR: the JARVIS start-up task is still there; Windows did not remove it.' -ForegroundColor Red
    Write-Host 'A task that starts before sign-in can only be removed from PowerShell "Run as administrator".'
    exit 1
}
Write-Host 'The JARVIS start-up task is removed; JARVIS started by it is stopped.' -ForegroundColor Green
Write-Host 'Start JARVIS by hand when you need it:  .\scripts\dev.ps1'
