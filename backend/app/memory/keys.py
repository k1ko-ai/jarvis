"""The memory key: created once, never replaced while encrypted memory exists (D-15).

* No key and no memory items → a new random key is stored in the SecretStore.
* No key but items exist → memory stays locked (``key_missing``): nothing is read or written,
  nothing is overwritten. The owner restores the key from an encrypted backup.
* A key that does not decrypt the existing items (a different key) → locked (``key_mismatch``).
* A SecretStore that cannot store values (env backend) → locked (``secret_store_read_only``).
"""

from __future__ import annotations

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import MemoryItem
from app.memory.crypto import KEY_SECRET_NAME, DecryptError, MemoryCipher, new_master_key
from app.platform.secrets import SecretStore
from app.services import audit

log = structlog.get_logger("jarvis.memory")


async def load_cipher(session: AsyncSession, secrets: SecretStore) -> tuple[MemoryCipher | None, str | None]:
    """(cipher, None) when memory is usable, else (None, reason)."""
    sample = await session.scalar(select(MemoryItem).limit(1))
    key = secrets.get(KEY_SECRET_NAME)
    if not key:
        if sample is not None:
            log.error("memory_key_missing")
            return None, "key_missing"
        if not getattr(secrets, "writable", True):
            log.warning("memory_key_not_storable")
            return None, "secret_store_read_only"
        key = new_master_key()
        secrets.set(KEY_SECRET_NAME, key)
        log.info("memory_key_created")
        # D-65: every change of a key is in the Journal (the name, never the value).
        await audit.append(
            session, "secret.set", actor="jarvis", target=KEY_SECRET_NAME, data={"source": "jarvis"}
        )
        await session.commit()
    try:
        cipher = MemoryCipher(key)
    except ValueError:
        return None, "key_invalid"
    if sample is not None:
        try:
            cipher.decrypt_text(sample.content, sample.id)
        except DecryptError:
            log.error("memory_key_mismatch")
            return None, "key_mismatch"
    return cipher, None
