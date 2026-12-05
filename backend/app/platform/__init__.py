"""Platform boundary (D-08). OS-specific code lives only in this package.

The core imports :func:`get_platform` and never ``winreg``/``win32*`` directly, so the
backend runs unchanged on Windows, on a Linux mini-PC/VPS and in Linux CI.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass


@dataclass(frozen=True)
class PlatformAdapter:
    name: str  # "windows" | "linux" | "macos"
    default_secret_backend: str  # "keyring" | "env"


def get_platform() -> PlatformAdapter:
    if sys.platform == "win32":
        return PlatformAdapter(name="windows", default_secret_backend="keyring")  # noqa: S106 (backend name)
    if sys.platform == "darwin":
        return PlatformAdapter(name="macos", default_secret_backend="keyring")  # noqa: S106 (backend name)
    # Linux host: keyring when a Secret Service is available, otherwise env (see secrets.py).
    return PlatformAdapter(name="linux", default_secret_backend="keyring")  # noqa: S106 (backend name)
