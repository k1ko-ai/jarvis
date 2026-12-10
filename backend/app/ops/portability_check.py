"""Portability check (Phase 3M, acceptance 10): a backup made on one computer opens on another.

Starts the real backend (``python -m app.main``) twice, each time as a separate process with
its own data folder:

1. In folder A: pair a device, set the PIN, add a project, tasks and a memory entry, pair a
   second device with a pairing code, make a backup. Record ``/health``, row counts, the
   device list and the memory list.
2. Copy only the backup file into an empty folder B (a "new computer"), stage the restore and
   start the backend there. Sign in with the old device token and PIN and compare.

Secrets come from ``JARVIS_SECRET_*`` variables (the read-only env store of headless Linux
hosts): the backup password as the owner would type it, and the same memory key. Synthetic
data only. CI runs it on Ubuntu; it also runs on Windows.

Run: ``python -m app.ops.portability_check`` (exit code 0 = PASS).
"""

from __future__ import annotations

import base64
import json
import os
import queue
import re
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import httpx

from app.ops import backup

BACKEND_DIR = Path(__file__).resolve().parents[2]
PIN = "482915"  # synthetic
LAUNCH_RE = re.compile(r"#launch=([A-Za-z0-9_\-]+)")
# The only table the restart itself writes to: start-up, restore and sign-in events in the audit log.
CHANGED_BY_RESTART = {"audit_log"}
HEALTH_KEYS = ("status", "version", "env", "db", "remote_access")


class CheckFailed(Exception):
    pass


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _environment(data_dir: Path, port: int, password: str, memory_key: str) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("JARVIS_")}
    env.update(
        JARVIS_CONFIG_FILE=str(data_dir.parent / "no-config.toml"),  # ignore the owner's config
        JARVIS_ENV="prod",
        JARVIS_PORT=str(port),
        JARVIS_DATA_DIR=str(data_dir),
        JARVIS_SECRET_BACKEND="env",  # noqa: S106 (backend name)
        JARVIS_SECRET_BACKUP_PASSWORD=password,
        JARVIS_SECRET_MEMORY_KEY=memory_key,
        JARVIS_MEMORY_EMBEDDER="off",  # no model download: memory uses full-text search
        JARVIS_LLM_CHECK_INTERVAL_S="0",
        JARVIS_BACKUP_CHECK_INTERVAL_S="0",
        JARVIS_LOG_LEVEL="WARNING",
        PYTHONUNBUFFERED="1",
    )
    return env


@contextmanager
def backend(data_dir: Path, password: str, memory_key: str) -> Iterator[tuple[httpx.Client, str | None]]:
    """A running backend and the launch code it printed (None if it printed none)."""
    port = _free_port()
    process = subprocess.Popen(
        [sys.executable, "-m", "app.main"],
        cwd=BACKEND_DIR,
        env=_environment(data_dir, port, password, memory_key),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    lines: queue.Queue[str] = queue.Queue()
    output: list[str] = []

    def pump() -> None:
        assert process.stdout is not None
        for line in process.stdout:
            output.append(line)
            lines.put(line)

    threading.Thread(target=pump, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    client = httpx.Client(base_url=base, timeout=30)
    try:
        code = None
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise CheckFailed("the backend stopped:\n" + "".join(output[-40:]))
            try:
                while True:
                    found = LAUNCH_RE.search(lines.get_nowait())
                    code = code or (found.group(1) if found else None)
            except queue.Empty:
                pass
            try:
                if client.get("/api/v1/health").status_code == 200:
                    break
            except httpx.TransportError:
                time.sleep(0.3)
        else:
            raise CheckFailed("the backend did not start in 90 s:\n" + "".join(output[-40:]))
        time.sleep(0.5)  # the launch link is printed during start-up; let the reader catch up
        try:
            while code is None:
                found = LAUNCH_RE.search(lines.get(timeout=2))
                code = found.group(1) if found else None
        except queue.Empty:
            pass
        yield client, code
    finally:
        client.close()
        process.terminate()
        try:
            process.wait(timeout=20)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def _ok(response: httpx.Response, status: int = 200) -> Any:
    if response.status_code != status:
        raise CheckFailed(
            f"{response.request.method} {response.request.url.path}: {response.status_code} {response.text}"
        )
    return response.json() if response.content else None


def _session(client: httpx.Client, device_token: str) -> dict[str, str]:
    body = _ok(client.post("/api/v1/auth/session", json={"device_token": device_token, "pin": PIN}))
    return {"Authorization": f"Bearer {body['session_token']}"}


def _snapshot(client: httpx.Client, headers: dict[str, str], workspace: str) -> dict[str, Any]:
    in_ws = {**headers, "X-Workspace-Id": workspace}
    health = _ok(client.get("/api/v1/health"))
    devices = _ok(client.get("/api/v1/devices", headers=headers))["items"]
    tasks = _ok(client.get("/api/v1/tasks", headers=in_ws))["items"]
    memory = _ok(client.get("/api/v1/memory", headers=in_ws))["items"]
    return {
        "health": {k: health.get(k) for k in HEALTH_KEYS},
        "kill_switch": health.get("kill_switch"),
        "devices": sorted((d["id"], d["name"], bool(d.get("revoked_at"))) for d in devices),
        "tasks": sorted(t["title"] for t in tasks),
        "memory": sorted(m["content"] for m in memory),
    }


def _counts(database: Path) -> dict[str, int]:
    connection = sqlite3.connect(f"file:{database.as_posix()}?mode=ro", uri=True)
    try:
        return backup.table_counts(connection)
    finally:
        connection.close()


def _seed_and_back_up(client: httpx.Client, code: str) -> tuple[str, str, str]:
    """Synthetic data in folder A; returns (device token, workspace id, backup id)."""
    boot = _ok(client.post("/api/v1/auth/bootstrap", json={"code": code, "device_name": "Laptop"}), 201)
    token = boot["device_token"]
    first = _ok(client.post("/api/v1/auth/session", json={"device_token": token, "pin": None}))
    headers = {"Authorization": f"Bearer {first['session_token']}"}
    _ok(client.post("/api/v1/auth/pin", json={"new_pin": PIN}, headers=headers))
    headers = _session(client, token)
    workspaces = _ok(client.get("/api/v1/workspaces", headers=headers))["items"]
    workspace = next(w["id"] for w in workspaces if w["kind"] == "personal")
    in_ws = {**headers, "X-Workspace-Id": workspace}
    project = _ok(
        client.post("/api/v1/projects", json={"name": "Переезд на новый компьютер"}, headers=in_ws), 201
    )
    for title in ("Проверить бэкап", "Купить зелёный чай", "Позвонить в сервис"):
        _ok(
            client.post("/api/v1/tasks", json={"title": title, "project_id": project["id"]}, headers=in_ws),
            201,
        )
    _ok(client.post("/api/v1/memory", json={"content": "Любимый чай зелёный"}, headers=in_ws), 201)
    pairing = _ok(client.post("/api/v1/devices/pairing", json={"pin": PIN}, headers=headers), 201)
    _ok(client.post("/api/v1/auth/bootstrap", json={"code": pairing["code"], "device_name": "iPhone"}), 201)
    item = _ok(client.post("/api/v1/backups", headers=headers), 201)
    if not item.get("verified"):
        raise CheckFailed(f"the backup did not pass its own check: {item}")
    return token, workspace, item["id"]


def run(work: Path) -> list[str]:
    """Returns the differences found; an empty list is a PASS."""
    password = "synthetic-" + secrets.token_urlsafe(18)
    memory_key = base64.b64encode(os.urandom(32)).decode()
    old, new = work / "computer-a", work / "computer-b"

    with backend(old, password, memory_key) as (client, code):
        if not code:
            raise CheckFailed("the backend in folder A printed no launch link")
        token, workspace, backup_id = _seed_and_back_up(client, code)
        before = _snapshot(client, _session(client, token), workspace)
    counts_before = backup.info(old / "backups" / backup_id).counts or _counts(old / "jarvis.db")

    (new / "backups").mkdir(parents=True)
    shutil.copy2(old / "backups" / backup_id, new / "backups" / backup_id)  # nothing else moves
    backup.stage_restore(new, backup_id, "portability-check")

    with backend(new, password, memory_key) as (client, _code):
        after = _snapshot(client, _session(client, token), workspace)
        restore = _ok(client.get("/api/v1/backups", headers=_session(client, token)))["last_restore"]
    counts_after = _counts(new / "jarvis.db")

    problems: list[str] = []
    if not restore or restore.get("ok") is not True:
        problems.append(f"restore did not succeed: {restore}")
    for key in ("health", "devices", "tasks", "memory"):
        if before[key] != after[key]:
            problems.append(f"{key} differs: before={before[key]} after={after[key]}")
    if after["kill_switch"] is not True:
        problems.append("a restored JARVIS must start in safe mode (Emergency Stop on)")
    for table in sorted(set(counts_before) | set(counts_after)):
        if table in CHANGED_BY_RESTART:
            continue
        if counts_before.get(table) != counts_after.get(table):
            problems.append(f"rows in {table}: {counts_before.get(table)} -> {counts_after.get(table)}")
    print(json.dumps({"before": before, "after": after, "rows": counts_after}, ensure_ascii=False, indent=1))
    return problems


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # Cyrillic task titles on a Windows console
    work = Path(tempfile.mkdtemp(prefix="jarvis-portability-"))
    try:
        problems = run(work)
    except CheckFailed as exc:
        print(f"FAIL: {exc}")
        return 1
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if problems:
        print("FAIL:\n  " + "\n  ".join(problems))
        return 1
    print("PASS: the backup restored on a fresh data folder matches the original")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
