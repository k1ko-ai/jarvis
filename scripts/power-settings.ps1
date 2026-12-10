# JARVIS 2.0 - power settings so the phone can reach JARVIS while the laptop is plugged in
# (Phase 3M, Part 3). Without options it only SHOWS the current values and changes nothing.
#
#   .\scripts\power-settings.ps1           show: sleep, hibernate and lid close, on AC and on battery
#   .\scripts\power-settings.ps1 -Apply    on AC power only: never sleep, never hibernate,
#                                          closing the lid does nothing. Battery values stay as they are.
#   .\scripts\power-settings.ps1 -Undo     put back the AC values saved by -Apply
#
# The values before -Apply are saved in .jarvis-data\power-before.json. Same as
# Windows Settings -> System -> Power, and Control Panel -> Power Options -> "Choose what closing
# the lid does".
param([switch]$Apply, [switch]$Undo)
$ErrorActionPreference = 'Stop'
$Root = Resolve-Path (Join-Path $PSScriptRoot '..')
$saved = Join-Path $Root '.jarvis-data\power-before.json'

$items = @(
    @{ key = 'sleep'; sub = 'SUB_SLEEP'; setting = 'STANDBYIDLE'; label = 'Sleep after' },
    @{ key = 'hibernate'; sub = 'SUB_SLEEP'; setting = 'HIBERNATEIDLE'; label = 'Hibernate after' },
    @{ key = 'lid'; sub = 'SUB_BUTTONS'; setting = 'LIDACTION'; label = 'Closing the lid' }
)
$lidActions = @{ 0 = 'does nothing'; 1 = 'sleep'; 2 = 'hibernate'; 3 = 'shut down' }

function Get-PowerValue($item) {
    # /qh also lists settings Windows hides; the last two hex numbers are the AC and DC values
    # (the labels are in the Windows display language, the numbers are not).
    $text = powercfg /qh SCHEME_CURRENT $item.sub $item.setting
    if ($LASTEXITCODE -ne 0) { throw "powercfg could not read $($item.setting)" }
    $numbers = @([regex]::Matches(($text -join "`n"), ':\s*0x([0-9a-fA-F]+)') | ForEach-Object { [Convert]::ToInt64($_.Groups[1].Value, 16) })
    if ($numbers.Count -lt 2) { throw "powercfg did not show $($item.setting) on this laptop" }
    @{ ac = $numbers[-2]; dc = $numbers[-1] }
}

function Format-PowerValue($item, [long]$value) {
    if ($item.key -eq 'lid') { return $lidActions[[int]$value] }
    if ($value -eq 0) { return 'never' }
    return ('{0} min' -f [math]::Round($value / 60))
}

function Set-AcValue($item, [long]$value) {
    powercfg /setacvalueindex SCHEME_CURRENT $item.sub $item.setting $value
    if ($LASTEXITCODE -ne 0) { throw "powercfg could not change $($item.setting)" }
}

function Show-PowerValues {
    $good = $true
    Write-Host ''
    Write-Host ('{0,-18} {1,-16} {2}' -f '', 'Plugged in (AC)', 'On battery')
    foreach ($item in $items) {
        $v = Get-PowerValue $item
        if ($v.ac -ne 0) { $good = $false }
        $color = if ($v.ac -eq 0) { 'Green' } else { 'Yellow' }
        Write-Host ('{0,-18} {1,-16} {2}' -f $item.label, (Format-PowerValue $item $v.ac), (Format-PowerValue $item $v.dc)) -ForegroundColor $color
    }
    Write-Host ''
    if ($good) {
        Write-Host 'OK: while plugged in, the laptop stays awake and JARVIS stays reachable.' -ForegroundColor Green
    } else {
        Write-Host 'While plugged in, the laptop may go to sleep and the phone will lose JARVIS.' -ForegroundColor Yellow
        Write-Host 'To change only the plugged-in values:  .\scripts\power-settings.ps1 -Apply'
    }
    Write-Host 'On battery the laptop keeps its usual sleep settings, to save the battery.'
    return $good
}

if ($Apply -and $Undo) { Write-Host 'ERROR: use -Apply or -Undo, not both.' -ForegroundColor Red; exit 1 }

if ($Apply) {
    $before = @{}
    foreach ($item in $items) { $before[$item.key] = (Get-PowerValue $item).ac }
    if (-not (Test-Path $saved)) {  # keep the very first values, so -Undo always goes back to them
        New-Item -ItemType Directory -Force (Split-Path $saved) | Out-Null
        $before | ConvertTo-Json | Set-Content -Path $saved -Encoding utf8
    }
    foreach ($item in $items) { Set-AcValue $item 0 }
    powercfg /setactive SCHEME_CURRENT
    Write-Host 'Changed (plugged-in values only). Undo:  .\scripts\power-settings.ps1 -Undo' -ForegroundColor Green
} elseif ($Undo) {
    if (-not (Test-Path $saved)) { Write-Host 'Nothing to undo: -Apply was not used.'; exit 0 }
    $before = Get-Content $saved -Raw | ConvertFrom-Json
    foreach ($item in $items) { Set-AcValue $item ([long]$before.($item.key)) }
    powercfg /setactive SCHEME_CURRENT
    Remove-Item $saved
    Write-Host 'The plugged-in values are back to what they were before -Apply.' -ForegroundColor Green
}

$ok = Show-PowerValues
if ($ok) { exit 0 } else { exit 2 }
