"""Store a secret from the console without echoing it: ``python -m app.ops.set_secret <name>``.

Used by ``scripts/set-secret.ps1`` to put provider API keys into the SecretStore
(Windows Credential Manager on the laptop) before the Settings screen exists, or
without opening the UI. The value is read with ``getpass`` and is never printed,
logged or passed on the command line, so it stays out of shell history.
"""

from __future__ import annotations

import argparse
import getpass
import sys

from app.config import load_settings
from app.platform import get_platform
from app.platform.secrets import SECRET_NAME_RE, create_secret_store


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Store a JARVIS secret without echoing it.")
    parser.add_argument("name", help="secret name, e.g. provider.openai.api_key")
    parser.add_argument("--delete", action="store_true", help="delete the secret instead")
    args = parser.parse_args(argv)

    if not SECRET_NAME_RE.fullmatch(args.name):
        print("Invalid name: use lowercase letters, digits and . _ -", file=sys.stderr)
        return 2

    settings = load_settings()
    store = create_secret_store(settings.secret_backend, get_platform().default_secret_backend)
    if not store.writable:
        print(f"The '{store.backend}' secret backend is read-only on this host.", file=sys.stderr)
        return 1

    if args.delete:
        existed = store.delete(args.name)
        print("Deleted." if existed else "No such secret.")
        return 0

    value = getpass.getpass(f"Paste the value for {args.name} (input is hidden), then Enter: ").strip()
    if not value:
        print("Empty value: nothing stored.", file=sys.stderr)
        return 1
    store.set(args.name, value)
    print(f"Stored '{args.name}' in the {store.backend} secret store ({len(value)} characters).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
