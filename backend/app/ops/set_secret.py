"""Store a secret from the console without echoing it: ``python -m app.ops.set_secret <name>``.

Used by ``scripts/set-secret.ps1`` to put provider API keys into the SecretStore
(Windows Credential Manager on the laptop) before the Settings screen exists, or
without opening the UI. The value is read with ``getpass`` and is never printed,
logged or passed on the command line, so it stays out of shell history.

D-65: the change is written to the Journal (the name and "script", never the value), and a test
build (a git worktree or a copy of the data) cannot change the owner's keys.
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import sys

from app.config import REPO_ROOT, Settings, load_settings
from app.db.engine import create_engine, create_sessionmaker
from app.platform import get_platform
from app.platform.secrets import SECRET_NAME_RE, create_secret_store, guard_shared_store
from app.services import audit


async def _journal(settings: Settings, action: str, name: str) -> None:
    engine = create_engine(settings.database_path)
    try:
        async with create_sessionmaker(engine)() as session:
            await audit.append(session, action, actor="user", target=name, data={"source": "script"})
            await session.commit()
    finally:
        await engine.dispose()


def journal(settings: Settings, action: str, name: str) -> None:
    """The Journal of the owner's JARVIS; before its first start there is no database yet."""
    if not settings.database_path.exists():
        print("The Journal is not created yet (JARVIS has never started): nothing written there.")
        return
    try:
        asyncio.run(_journal(settings, action, name))
    except Exception as exc:  # the key is already changed: say so instead of hiding it
        print(f"WARNING: the change is not in the Journal ({type(exc).__name__}).", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Store a JARVIS secret without echoing it.")
    parser.add_argument("name", help="secret name, e.g. provider.openai.api_key")
    parser.add_argument("--delete", action="store_true", help="delete the secret instead")
    args = parser.parse_args(argv)

    if not SECRET_NAME_RE.fullmatch(args.name):
        print("Invalid name: use lowercase letters, digits and . _ -", file=sys.stderr)
        return 2

    settings = load_settings()
    store = guard_shared_store(
        create_secret_store(settings.secret_backend, get_platform().default_secret_backend),
        settings.data_dir,
        REPO_ROOT,
    )
    if not store.writable:
        reason = getattr(store, "read_only_reason", None)
        if reason:
            print(f"This is a test build ({reason}): it cannot change the owner's keys.", file=sys.stderr)
        else:
            print(f"The '{store.backend}' secret backend is read-only on this host.", file=sys.stderr)
        return 1

    if args.delete:
        existed = store.delete(args.name)
        print("Deleted." if existed else "No such secret.")
        if existed:
            journal(settings, "secret.delete", args.name)
        return 0

    value = getpass.getpass(f"Paste the value for {args.name} (input is hidden), then Enter: ").strip()
    if not value:
        print("Empty value: nothing stored.", file=sys.stderr)
        return 1
    store.set(args.name, value)
    print(f"Stored '{args.name}' in the {store.backend} secret store ({len(value)} characters).")
    journal(settings, "secret.set", args.name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
