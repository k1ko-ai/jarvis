"""SecretStore: the only way to read or write secrets (SECURITY_ARCHITECTURE, D-08).

Backends:
* ``keyring`` — Windows Credential Manager / macOS Keychain / Linux Secret Service.
* ``env`` — read-only ``JARVIS_SECRET_<NAME>`` variables (Replit, headless Linux).
* ``memory`` — tests only.

Values are never returned by the API, logged, sent to the frontend or put in prompts.
Keyring cannot list entries, so names are kept in an index entry next to the values.
The encrypted-file backend for Linux hosts needs ``cryptography`` and arrives with it.
"""

from __future__ import annotations

import json
import os
import re
from typing import Protocol

from app.core.errors import ApiError

SERVICE_NAME = "jarvis"
_INDEX_KEY = "__index__"
SECRET_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,63}$")


# Managed by JARVIS itself, never through the generic secrets API: overwriting or deleting the
# memory key would make the encrypted memory unreadable for good (D-15); the backup password
# has its own endpoint (D-16).
RESERVED_NAMES = frozenset({"memory.key", "backup.password"})


def validate_name(name: str) -> str:
    if not SECRET_NAME_RE.fullmatch(name):
        raise ApiError(422, "validation_error", "Secret name must match [a-z0-9][a-z0-9_.-]{0,63}")
    return name


class SecretStore(Protocol):
    backend: str
    writable: bool

    def get(self, name: str) -> str | None: ...
    def set(self, name: str, value: str) -> None: ...
    def delete(self, name: str) -> bool: ...
    def names(self) -> list[str]: ...


class MemorySecretStore:
    backend = "memory"
    writable = True

    def __init__(self) -> None:
        self._values: dict[str, str] = {}

    def get(self, name: str) -> str | None:
        return self._values.get(name)

    def set(self, name: str, value: str) -> None:
        self._values[validate_name(name)] = value

    def delete(self, name: str) -> bool:
        return self._values.pop(name, None) is not None

    def names(self) -> list[str]:
        return sorted(self._values)


class EnvSecretStore:
    backend = "env"
    writable = False
    prefix = "JARVIS_SECRET_"

    @staticmethod
    def _var(name: str) -> str:
        return EnvSecretStore.prefix + re.sub(r"[^A-Z0-9]", "_", name.upper())

    def get(self, name: str) -> str | None:
        return os.environ.get(self._var(name)) or None

    def set(self, name: str, value: str) -> None:
        raise ApiError(
            409,
            "not_supported_on_platform",
            "Secrets come from environment variables on this host; set them in the host settings",
        )

    def delete(self, name: str) -> bool:
        self.set(name, "")
        return False

    def names(self) -> list[str]:
        return sorted(
            key[len(self.prefix) :].lower()
            for key, value in os.environ.items()
            if key.startswith(self.prefix) and value
        )


class KeyringSecretStore:
    backend = "keyring"
    writable = True

    def __init__(self, service: str = SERVICE_NAME) -> None:
        import keyring  # imported lazily: optional backends load per OS

        self._keyring = keyring
        self._service = service

    def _index(self) -> list[str]:
        raw = self._keyring.get_password(self._service, _INDEX_KEY)
        return sorted(json.loads(raw)) if raw else []

    def _save_index(self, names: list[str]) -> None:
        self._keyring.set_password(self._service, _INDEX_KEY, json.dumps(sorted(set(names))))

    def get(self, name: str) -> str | None:
        return self._keyring.get_password(self._service, name)

    def set(self, name: str, value: str) -> None:
        validate_name(name)
        self._keyring.set_password(self._service, name, value)
        self._save_index([*self._index(), name])

    def delete(self, name: str) -> bool:
        existed = name in self._index()
        try:
            self._keyring.delete_password(self._service, name)
        except self._keyring.errors.PasswordDeleteError:
            pass
        self._save_index([n for n in self._index() if n != name])
        return existed

    def names(self) -> list[str]:
        return self._index()


def keyring_usable() -> bool:
    try:
        import keyring
        from keyring.backends import fail

        return not isinstance(keyring.get_keyring(), fail.Keyring)
    except Exception:
        return False


def create_secret_store(backend: str, default_backend: str) -> SecretStore:
    """``backend`` is the configured value: auto | keyring | env | memory."""
    chosen = default_backend if backend == "auto" else backend
    if chosen == "keyring" and backend == "auto" and not keyring_usable():
        chosen = "env"
    if chosen == "keyring":
        return KeyringSecretStore()
    if chosen == "env":
        return EnvSecretStore()
    if chosen == "memory":
        return MemorySecretStore()
    raise ValueError(f"unknown secret backend {backend!r}")
