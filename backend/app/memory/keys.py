"""The memory key: created once, never replaced while encrypted memory exists (D-15).

The same key encrypts the memory items, the L-2 profiles and the CRM client data. "Encrypted data
exists" means a row in ANY of those tables (F-50: it used to look at the memory items only, so a
lost key with a profile but no memory items would have been silently replaced).

* No key and no encrypted data → a new random key is stored in the SecretStore.
* No key but encrypted data exists → memory stays locked (``key_missing``): nothing is read or
  written, nothing is overwritten. The owner restores the key from an encrypted backup.
* A key that does not decrypt the existing data (a different key) → locked (``key_mismatch``).
* A SecretStore that cannot store values (env backend) → locked (``secret_store_read_only``).
"""

from __future__ import annotations

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import CrmClient, MemoryItem, ProfileVersion
from app.memory.crypto import KEY_SECRET_NAME, DecryptError, MemoryCipher, new_master_key
from app.platform.secrets import SecretStore
from app.services import audit

log = structlog.get_logger("jarvis.memory")


async def encrypted_samples(session: AsyncSession) -> list[tuple[str, str]]:
    """One (ciphertext, row id) per table encrypted with the memory key that has rows."""
    samples: list[tuple[str, str]] = []
    item = await session.scalar(select(MemoryItem).limit(1))
    if item is not None:
        samples.append((item.content, item.id))
    profile = await session.scalar(select(ProfileVersion).where(ProfileVersion.fields_enc != "").limit(1))
    if profile is not None:
        samples.append((profile.fields_enc, profile.id))
    client = await session.scalar(select(CrmClient).limit(1))
    if client is not None:
        samples.append((client.name_enc, client.id))
    return samples


async def load_cipher(session: AsyncSession, secrets: SecretStore) -> tuple[MemoryCipher | None, str | None]:
    """(cipher, None) when memory is usable, else (None, reason)."""
    samples = await encrypted_samples(session)
    key = secrets.get(KEY_SECRET_NAME)
    if not key:
        if samples:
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
    for value, row_id in samples:
        try:
            cipher.decrypt_text(value, row_id)
        except DecryptError:
            log.error("memory_key_mismatch")
            return None, "key_mismatch"
    return cipher, None
