"""Encrypted backups (BACKUP_AND_RECOVERY.md, D-17).

A backup file ``jarvis-YYYYMMDD-HHMMSS-<kind>.jbak`` is::

    MAGIC | 4-byte header length | header JSON | AES-256-GCM(zip)

* The header holds only what is needed to open the file (format, kind, time, Argon2id salt and
  parameters, nonce); it is authenticated as associated data, so it cannot be altered.
* The key comes from the backup password (kept in the SecretStore as ``backup.password``)
  through Argon2id. A wrong password fails the GCM tag: "wrong password", never garbage.
* The zip holds an online-backup copy of ``jarvis.db``, ``manifest.json`` (app version, schema
  revision, sha256, row counts per table, audit head hash) and ``secrets.json`` with the memory
  key (D-15), so a restore on another computer can read the encrypted memory. API keys are
  not included (they stay in the Credential Manager and are entered again after a restore).

Restore is two-step: the API checks the PIN and the password and leaves a marker with the
backup's name; the next start applies it before migrations run and before any connection is
open, keeps an encrypted ``pre_restore`` backup of the replaced state and starts in safe mode
(Emergency Stop on). No decrypted copy waits on disk.

Before a migration the live database is copied as is (``pre-migration-…db``, local, same
protection as the live file: its memory is encrypted inside) — no password is needed for it.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import secrets
import shutil
import sqlite3
import struct
import zipfile
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id

PASSWORD_SECRET = "backup.password"  # noqa: S105 (SecretStore entry name, not a value)
MEMORY_KEY_SECRET = "memory.key"  # noqa: S105 (SecretStore entry name, not a value)
MAGIC = b"JBAK1\n"
FORMAT = 1
KINDS = ("daily", "manual", "pre_restore")
MIN_PASSWORD_LENGTH = 12
KDF_PARAMS = {"iterations": 3, "lanes": 4, "memory_cost": 64 * 1024}  # 64 MiB: ~0.3 s on the laptop
NAME = re.compile(r"^jarvis-(\d{8})-(\d{6})-(daily|manual|pre_restore)\.jbak$")
PRE_MIGRATION = re.compile(r"^pre-migration-(\d{8})-(\d{6})-[\w.-]+\.db$")
RESTORE_MARKER = "restore-pending.json"
KEEP_DAILY, KEEP_WEEKLY, KEEP_MONTHLY = 7, 4, 6
KEEP_SPECIAL_DAYS = 30
STALE_AFTER = timedelta(hours=48)


class BackupError(Exception):
    """``code`` is the API error code; the message is safe to show."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class WrongPassword(BackupError):
    def __init__(self) -> None:
        super().__init__("backup_wrong_password", "Wrong backup password: this file cannot be opened with it")


@dataclass
class BackupInfo:
    id: str
    kind: str
    created_at: str
    size: int
    verified: bool | None = None
    verified_at: str | None = None
    error: str | None = None
    counts: dict[str, int] | None = None

    def out(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Opened:
    manifest: dict[str, Any]
    database: bytes
    secrets: dict[str, str]


# ---------------------------------------------------------------- helpers


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _key(password: str, salt: bytes, params: dict[str, int]) -> bytes:
    kdf = Argon2id(
        salt=salt,
        length=32,
        iterations=params["iterations"],
        lanes=params["lanes"],
        memory_cost=params["memory_cost"],
    )
    return kdf.derive(password.encode("utf-8"))


def schema_revision(connection: sqlite3.Connection) -> str | None:
    try:
        row = connection.execute("SELECT version_num FROM alembic_version").fetchone()
    except sqlite3.DatabaseError:
        return None
    return str(row[0]) if row else None


def table_counts(connection: sqlite3.Connection) -> dict[str, int]:
    names = [
        r[0]
        for r in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )
    ]
    return {name: int(connection.execute(f'SELECT count(*) FROM "{name}"').fetchone()[0]) for name in names}  # noqa: S608


def audit_head(connection: sqlite3.Connection) -> str | None:
    try:
        row = connection.execute("SELECT hash FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
    except sqlite3.DatabaseError:
        return None
    return str(row[0]) if row else None


def online_copy(source: Path, target: Path) -> None:
    """Consistent copy of a live SQLite database (Online Backup API), WAL included."""
    target.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(source) as src, sqlite3.connect(target) as dst:
        src.backup(dst)
    # sqlite3's context manager commits but does not close
    src.close()
    dst.close()


def _read_header(path: Path) -> tuple[dict[str, Any], bytes, bytes]:
    data = path.read_bytes()
    if not data.startswith(MAGIC) or len(data) < len(MAGIC) + 4:
        raise BackupError("backup_invalid", "Not a JARVIS backup file")
    (length,) = struct.unpack(">I", data[len(MAGIC) : len(MAGIC) + 4])
    start = len(MAGIC) + 4
    header_bytes = data[start : start + length]
    try:
        header = json.loads(header_bytes)
    except ValueError:
        raise BackupError("backup_invalid", "The backup header is damaged") from None
    if header.get("format") != FORMAT:
        raise BackupError("backup_invalid", "Unsupported backup format")
    return header, MAGIC + data[len(MAGIC) : start + length], data[start + length :]


# ---------------------------------------------------------------- create / open / verify


def create(
    database: Path,
    backups_dir: Path,
    password: str,
    *,
    kind: str,
    app_version: str,
    memory_key: str | None,
    now: datetime | None = None,
) -> BackupInfo:
    if kind not in KINDS:
        raise ValueError(kind)
    if len(password) < MIN_PASSWORD_LENGTH:
        raise BackupError("backup_password_not_set", "The backup password is not set")
    moment = now or datetime.now(UTC)
    backups_dir.mkdir(parents=True, exist_ok=True)
    name = f"jarvis-{moment.astimezone(UTC):%Y%m%d-%H%M%S}-{kind}.jbak"
    while (backups_dir / name).exists():  # two backups in the same second
        moment += timedelta(seconds=1)
        name = f"jarvis-{moment.astimezone(UTC):%Y%m%d-%H%M%S}-{kind}.jbak"
    work = backups_dir / f".tmp-{secrets.token_hex(6)}"
    work.mkdir()
    try:
        copy = work / "jarvis.db"
        online_copy(database, copy)
        with sqlite3.connect(copy) as connection:
            counts = table_counts(connection)
            revision = schema_revision(connection)
            head = audit_head(connection)
        connection.close()
        db_bytes = copy.read_bytes()
    finally:
        shutil.rmtree(work, ignore_errors=True)
    manifest = {
        "format": FORMAT,
        "app_version": app_version,
        "schema_revision": revision,
        "created_at": _iso(moment),
        "kind": kind,
        "sha256": hashlib.sha256(db_bytes).hexdigest(),
        "counts": counts,
        "audit_head": head,
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("jarvis.db", db_bytes)
        archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        archive.writestr("secrets.json", json.dumps({MEMORY_KEY_SECRET: memory_key} if memory_key else {}))
    salt, nonce = secrets.token_bytes(16), secrets.token_bytes(12)
    header = {
        "format": FORMAT,
        "kind": kind,
        "created_at": manifest["created_at"],
        "app_version": app_version,
        "kdf": {"name": "argon2id", "salt": base64.b64encode(salt).decode(), **KDF_PARAMS},
        "cipher": "aes-256-gcm",
        "nonce": base64.b64encode(nonce).decode(),
    }
    header_bytes = json.dumps(header, separators=(",", ":")).encode()
    aad = MAGIC + struct.pack(">I", len(header_bytes)) + header_bytes
    sealed = AESGCM(_key(password, salt, KDF_PARAMS)).encrypt(nonce, buffer.getvalue(), aad)
    target = backups_dir / name
    partial = backups_dir / f".{name}.part"
    partial.write_bytes(aad + sealed)
    os.replace(partial, target)
    return BackupInfo(name, kind, _iso(moment), target.stat().st_size, counts=counts)


def open_backup(path: Path, password: str) -> Opened:
    header, aad, sealed = _read_header(path)
    kdf = header.get("kdf") or {}
    try:
        salt = base64.b64decode(kdf["salt"])
        nonce = base64.b64decode(header["nonce"])
        params = {k: int(kdf[k]) for k in ("iterations", "lanes", "memory_cost")}
    except (KeyError, ValueError):
        raise BackupError("backup_invalid", "The backup header is damaged") from None
    try:
        plain = AESGCM(_key(password, salt, params)).decrypt(nonce, sealed, aad)
    except InvalidTag:
        raise WrongPassword() from None
    with zipfile.ZipFile(io.BytesIO(plain)) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        database = archive.read("jarvis.db")
        stored = json.loads(archive.read("secrets.json"))
    return Opened(manifest, database, {str(k): str(v) for k, v in stored.items()})


def _check(opened: Opened, work: Path) -> Path:
    """Write the database to ``work`` and check it; returns its path."""
    if hashlib.sha256(opened.database).hexdigest() != opened.manifest.get("sha256"):
        raise BackupError("backup_corrupt", "The database in the backup does not match its checksum")
    work.mkdir(parents=True, exist_ok=True)
    copy = work / "jarvis.db"
    copy.write_bytes(opened.database)
    with sqlite3.connect(copy) as connection:
        result = connection.execute("PRAGMA integrity_check").fetchone()[0]
        counts = table_counts(connection)
    connection.close()
    if result != "ok":
        raise BackupError("backup_corrupt", f"Integrity check failed: {result}")
    if counts != opened.manifest.get("counts"):
        raise BackupError("backup_corrupt", "Row counts differ from the backup manifest")
    return copy


def _status_path(path: Path) -> Path:
    return path.with_name(path.name + ".status.json")


def verify(path: Path, password: str) -> BackupInfo:
    """Decrypt into a temporary folder, ``integrity_check``, compare counts; record the result."""
    work = path.parent / f".tmp-{secrets.token_hex(6)}"
    status: dict[str, Any] = {"verified_at": _iso(datetime.now(UTC))}
    try:
        opened = open_backup(path, password)
        _check(opened, work)
        status.update(verified=True, error=None)
    except WrongPassword:
        raise  # a wrong password says nothing about the file
    except BackupError as exc:
        status.update(verified=False, error=exc.code)
        _status_path(path).write_text(json.dumps(status), encoding="utf-8")
        raise
    finally:
        shutil.rmtree(work, ignore_errors=True)
    _status_path(path).write_text(json.dumps(status), encoding="utf-8")
    return info(path)


# ---------------------------------------------------------------- listing and rotation


def info(path: Path) -> BackupInfo:
    header, _, _ = _read_header(path)
    item = BackupInfo(path.name, str(header["kind"]), str(header["created_at"]), path.stat().st_size)
    status = _status_path(path)
    if status.is_file():
        try:
            data = json.loads(status.read_text(encoding="utf-8"))
            item.verified, item.verified_at, item.error = (
                data.get("verified"),
                data.get("verified_at"),
                data.get("error"),
            )
        except ValueError:
            pass
    return item


def list_backups(backups_dir: Path) -> list[BackupInfo]:
    if not backups_dir.is_dir():
        return []
    items = []
    for path in backups_dir.iterdir():
        if NAME.match(path.name):
            try:
                items.append(info(path))
            except BackupError:
                continue
    return sorted(items, key=lambda i: i.created_at, reverse=True)


def resolve(backups_dir: Path, backup_id: str) -> Path:
    """The file of a backup id; never a path outside the backups folder."""
    if not NAME.match(backup_id):
        raise BackupError("not_found", "Backup not found")
    path = backups_dir / backup_id
    if not path.is_file():
        raise BackupError("not_found", "Backup not found")
    return path


def _created(match: re.Match[str]) -> datetime:
    return datetime.strptime(match.group(1) + match.group(2), "%Y%m%d%H%M%S").replace(tzinfo=UTC)


def rotation_victims(names: Iterable[str], now: datetime) -> list[str]:
    """Files to remove: regular backups beyond 7 daily + 4 weekly + 6 monthly; pre-restore and
    pre-migration copies older than 30 days (the newest of each is always kept)."""
    regular: list[tuple[datetime, str]] = []
    special: dict[str, list[tuple[datetime, str]]] = {"pre_restore": [], "pre_migration": []}
    for name in names:
        if match := NAME.match(name):
            group = "pre_restore" if match.group(3) == "pre_restore" else "regular"
            (regular if group == "regular" else special["pre_restore"]).append((_created(match), name))
        elif match := PRE_MIGRATION.match(name):
            special["pre_migration"].append((_created(match), name))
    keep: set[str] = set()
    for period, limit in (("%Y-%m-%d", KEEP_DAILY), ("%G-W%V", KEEP_WEEKLY), ("%Y-%m", KEEP_MONTHLY)):
        seen: list[str] = []
        for created, name in sorted(regular, reverse=True):
            bucket = created.strftime(period)
            if bucket in seen:
                continue
            if len(seen) >= limit:
                break
            seen.append(bucket)
            keep.add(name)
    for items in special.values():
        ordered = sorted(items, reverse=True)
        keep.update(name for created, name in ordered if now - created <= timedelta(days=KEEP_SPECIAL_DAYS))
        if ordered:
            keep.add(ordered[0][1])
    every = [name for _, name in regular] + [name for items in special.values() for _, name in items]
    return sorted(name for name in every if name not in keep)


def rotate(backups_dir: Path, now: datetime | None = None) -> list[str]:
    if not backups_dir.is_dir():
        return []
    victims = rotation_victims((p.name for p in backups_dir.iterdir()), now or datetime.now(UTC))
    for name in victims:
        (backups_dir / name).unlink(missing_ok=True)
        _status_path(backups_dir / name).unlink(missing_ok=True)
    return victims


# ---------------------------------------------------------------- pre-migration copy and restore


def pre_migration_copy(
    database: Path, backups_dir: Path, head: str, now: datetime | None = None
) -> Path | None:
    """A local copy of the live database before migrations change it; None when nothing to migrate."""
    if not database.is_file():
        return None
    with sqlite3.connect(database) as connection:
        current = schema_revision(connection)
    connection.close()
    if current is None or current == head:
        return None
    moment = now or datetime.now(UTC)
    target = backups_dir / f"pre-migration-{moment:%Y%m%d-%H%M%S}-{current}.db"
    online_copy(database, target)
    return target


def stage_restore(data_dir: Path, backup_id: str, requested_by: str) -> None:
    marker = {"backup": backup_id, "requested_at": _iso(datetime.now(UTC)), "requested_by": requested_by}
    (data_dir / RESTORE_MARKER).write_text(json.dumps(marker), encoding="utf-8")


def pending_restore(data_dir: Path) -> dict[str, Any] | None:
    marker = data_dir / RESTORE_MARKER
    if not marker.is_file():
        return None
    try:
        data: dict[str, Any] = json.loads(marker.read_text(encoding="utf-8"))
    except ValueError:
        return None
    return data


def cancel_restore(data_dir: Path) -> bool:
    marker = data_dir / RESTORE_MARKER
    existed = marker.is_file()
    marker.unlink(missing_ok=True)
    return existed


@dataclass
class Applied:
    backup: str
    pre_restore: str
    memory_key: str | None


def apply_restore(
    database: Path,
    backups_dir: Path,
    data_dir: Path,
    password: str,
    *,
    current_memory_key: str | None,
    app_version: str,
) -> Applied | None:
    """At start-up, before migrations: replace the database with a staged backup.

    The current state is first saved as an encrypted ``pre_restore`` backup (with its own memory
    key) and that copy is verified like any other: if it cannot be read back, the restore stops
    before anything is replaced. The marker is removed whatever happens, so a failing restore
    cannot loop; a failure leaves the current database untouched and raises.
    """
    marker = pending_restore(data_dir)
    if marker is None:
        return None
    cancel_restore(data_dir)
    path = resolve(backups_dir, str(marker.get("backup", "")))
    opened = open_backup(path, password)
    work = backups_dir / f".tmp-{secrets.token_hex(6)}"
    try:
        restored = _check(opened, work)
        pre = None
        if database.is_file():
            pre = create(
                database,
                backups_dir,
                password,
                kind="pre_restore",
                app_version=app_version,
                memory_key=current_memory_key,
            )
            verify(backups_dir / pre.id, password)
        with sqlite3.connect(restored) as src, sqlite3.connect(database) as dst:
            src.backup(dst)
        src.close()
        dst.close()
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return Applied(path.name, pre.id if pre else "", opened.secrets.get(MEMORY_KEY_SECRET))


def last_success(items: list[BackupInfo]) -> str | None:
    good = [i.created_at for i in items if i.kind != "pre_restore" and i.verified]
    return max(good) if good else None


def is_stale(items: list[BackupInfo], now: datetime | None = None) -> bool:
    last = last_success(items)
    if last is None:
        return True
    created = datetime.fromisoformat(last.replace("Z", "+00:00"))
    return (now or datetime.now(UTC)) - created > STALE_AFTER
