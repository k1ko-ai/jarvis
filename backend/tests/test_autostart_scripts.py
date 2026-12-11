"""Phase 3M Part 3, F-9: the autostart scripts never report success when Windows refused.

On the owner's laptop Register-ScheduledTask refused a wrong password, yet install-autostart.ps1
printed "Task created": the ScheduledTasks commands are CIM commands run in their own module and
ignore $ErrorActionPreference set in the script, so the error never reached `catch`.

The tests run copies of the real scripts in Windows PowerShell with the commands that touch the
system replaced by fakes in their own module, as the real ScheduledTasks commands are: a fake
error is non-terminating unless the script passes -ErrorAction Stop. Nothing real is created,
removed or stopped. The real modules are imported first and the fakes after them, so the fakes
win (a module loaded later on first use would otherwise hide them: an early version of this test
created a real task that way); the wrapper checks every fake before it runs the script, and each
test checks afterwards that Task Scheduler has no task pointing into its temporary folder.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
POWERSHELL = shutil.which("powershell.exe") or shutil.which("powershell")

pytestmark = pytest.mark.skipif(
    sys.platform != "win32" or POWERSHELL is None, reason="Windows PowerShell scripts: Windows only"
)

TASK_CALLS = (
    "Register-ScheduledTask",
    "Start-ScheduledTask",
    "Stop-ScheduledTask",
    "Unregister-ScheduledTask",
)
FAKED = (
    "New-ScheduledTaskAction",
    "New-ScheduledTaskSettingsSet",
    "New-ScheduledTaskTrigger",
    "New-ScheduledTaskPrincipal",
    *TASK_CALLS,
    "Get-ScheduledTask",
    "Get-NetTCPConnection",
    "Get-CimInstance",
    "Stop-Process",
)

WRAPPER = r"""
$global:FakeRegister = '__REGISTER__'      # ok | refuse | silent (returns, but no task appears)
$global:FakeUnregister = '__UNREGISTER__'  # ok | refuse
$global:FakeTaskExists = $__EXISTS__
# The real modules first, so that loading them later cannot hide the fakes.
Import-Module ScheduledTasks, NetTCPIP, CimCmdlets -ErrorAction Stop
New-Module -Name FakeSystem -ScriptBlock {
    function New-ScheduledTaskAction {
        [CmdletBinding()] param([Parameter(ValueFromRemainingArguments = $true)] $Rest)
        'action'
    }
    function New-ScheduledTaskSettingsSet {
        [CmdletBinding()] param([Parameter(ValueFromRemainingArguments = $true)] $Rest)
        'settings'
    }
    function New-ScheduledTaskTrigger {
        [CmdletBinding()] param([Parameter(ValueFromRemainingArguments = $true)] $Rest)
        'trigger'
    }
    function New-ScheduledTaskPrincipal {
        [CmdletBinding()] param([Parameter(ValueFromRemainingArguments = $true)] $Rest)
        'principal'
    }
    function Register-ScheduledTask {
        [CmdletBinding()] param([Parameter(ValueFromRemainingArguments = $true)] $Rest)
        if ($global:FakeRegister -eq 'refuse') {
            Write-Error 'The user name or password is incorrect.'
            return
        }
        if ($global:FakeRegister -eq 'ok') { $global:FakeTaskExists = $true }
    }
    function Get-ScheduledTask {
        [CmdletBinding()] param([string] $TaskPath, [string] $TaskName)
        if ($global:FakeTaskExists) { [pscustomobject]@{ TaskPath = $TaskPath; TaskName = $TaskName } }
    }
    function Unregister-ScheduledTask {
        [CmdletBinding(SupportsShouldProcess = $true)] param([string] $TaskPath, [string] $TaskName)
        if ($global:FakeUnregister -eq 'refuse') { Write-Error 'Access is denied.'; return }
        $global:FakeTaskExists = $false
    }
    function Stop-ScheduledTask { [CmdletBinding()] param([string] $TaskPath, [string] $TaskName) }
    function Start-ScheduledTask { [CmdletBinding()] param([string] $TaskPath, [string] $TaskName) }
    # Port 8000 looks busy, so the install script stops before it would start the task.
    function Get-NetTCPConnection {
        [CmdletBinding()] param($State, $LocalPort)
        [pscustomobject]@{ LocalPort = $LocalPort }
    }
    function Get-CimInstance { [CmdletBinding()] param([Parameter(Position = 0)] $ClassName) @() }
    function Stop-Process { [CmdletBinding()] param($Id, [switch] $Force) }
    Export-ModuleMember -Function *
} | Import-Module
foreach ($name in __FAKED__) {
    $command = Get-Command $name
    if ($command.CommandType -ne 'Function' -or $command.ModuleName -ne 'FakeSystem') {
        Write-Host "FAKE NOT IN PLACE: $name"; exit 99
    }
}
& '__SCRIPT__' __ARGS__
exit $LASTEXITCODE
"""


def _powershell(*args: str) -> subprocess.CompletedProcess[str]:
    assert POWERSHELL is not None
    return subprocess.run(  # noqa: S603 - Windows PowerShell with arguments built by this test
        [POWERSHELL, "-NoProfile", "-NonInteractive", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
        check=False,
    )


def _tasks_in(folder: Path, then: str) -> str:
    """A command over the real tasks whose program lies in `folder` (there must never be any)."""
    pattern = str(folder).replace("'", "''") + "*"
    return (
        "Get-ScheduledTask -ErrorAction SilentlyContinue | "
        f"Where-Object {{ $_.Actions.Execute -like '{pattern}' }} | {then}"
    )


@pytest.fixture
def root(tmp_path: Path) -> Iterator[Path]:
    """Copies of the scripts with the files they check for; the real repo is not touched."""
    (tmp_path / "scripts").mkdir()
    for name in ("install-autostart.ps1", "uninstall-autostart.ps1"):
        shutil.copy(REPO / "scripts" / name, tmp_path / "scripts" / name)
    (tmp_path / "backend" / ".venv" / "Scripts").mkdir(parents=True)
    (tmp_path / "backend" / ".venv" / "Scripts" / "pythonw.exe").write_bytes(b"")
    (tmp_path / "frontend" / "dist").mkdir(parents=True)
    (tmp_path / "frontend" / "dist" / "index.html").write_text("<!doctype html>", encoding="utf-8")
    yield tmp_path
    names = "ForEach-Object { $_.TaskPath + $_.TaskName }"
    leaked = _powershell("-Command", _tasks_in(tmp_path, names)).stdout
    if leaked.strip():
        _powershell("-Command", _tasks_in(tmp_path, "Unregister-ScheduledTask -Confirm:$false"))
    assert not leaked.strip(), f"the test created real tasks (removed again): {leaked}"


def run(root: Path, script: str, args: str = "", **fake: str | bool) -> tuple[int, str]:
    """Runs a copy of `script` with the fakes; `fake` sets register, unregister and exists."""
    text = (
        WRAPPER.replace("__REGISTER__", str(fake.get("register", "ok")))
        .replace("__UNREGISTER__", str(fake.get("unregister", "ok")))
        .replace("__EXISTS__", "true" if fake.get("exists") else "false")
        .replace("__FAKED__", ", ".join(f"'{name}'" for name in FAKED))
        .replace("__SCRIPT__", str(root / "scripts" / script))
        .replace("__ARGS__", args)
    )
    wrapper = root / "run.ps1"
    wrapper.write_text(text, encoding="utf-8-sig")
    result = _powershell("-ExecutionPolicy", "Bypass", "-File", str(wrapper))
    output = result.stdout + result.stderr
    assert "FAKE NOT IN PLACE" not in output, output
    return result.returncode, output


def test_install_says_so_when_windows_refuses_the_task(root: Path) -> None:
    code, output = run(root, "install-autostart.ps1", "-Mode SignIn", register="refuse")
    assert code == 1, output
    assert "Windows did not accept the task" in output
    assert "Task created" not in output


def test_install_says_so_when_no_task_appears(root: Path) -> None:
    code, output = run(root, "install-autostart.ps1", "-Mode SignIn", register="silent")
    assert code == 1, output
    assert "the task was not created" in output
    assert "Task created" not in output


def test_install_reports_the_task_it_created(root: Path) -> None:
    code, output = run(root, "install-autostart.ps1", "-Mode SignIn")
    assert code == 0, output
    assert "Task created: \\JARVIS\\JARVIS backend (SignIn)." in output
    assert "JARVIS is already running" in output


def test_uninstall_says_so_when_windows_refuses(root: Path) -> None:
    code, output = run(root, "uninstall-autostart.ps1", exists=True, unregister="refuse")
    assert code == 1, output
    assert "is removed" not in output


def test_uninstall_removes_the_task(root: Path) -> None:
    code, output = run(root, "uninstall-autostart.ps1", exists=True)
    assert code == 0, output
    assert "The JARVIS start-up task is removed" in output


def test_every_scheduled_task_call_stops_on_error() -> None:
    """The Startup path needs an administrator to run, so its calls are checked in the text."""
    for name in ("install-autostart.ps1", "uninstall-autostart.ps1"):
        text = (REPO / "scripts" / name).read_text(encoding="utf-8")
        joined = text.replace("`\r\n", " ").replace("`\n", " ")  # PowerShell line continuations
        calls = [line.strip() for line in joined.splitlines() if line.strip().startswith(TASK_CALLS)]
        assert calls, name
        for call in calls:
            assert "-ErrorAction Stop" in call, f"{name}: {call}"
