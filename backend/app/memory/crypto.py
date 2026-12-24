"""Memory encryption at rest (D-15).

Memory content, subject and embedding vectors are stored encrypted with AES-256-GCM; the
ciphertext is bound to its item id (associated data), so a value cannot be moved to another
row unnoticed. The full-text index holds no words: each word stem becomes an HMAC-SHA256 token
("blind index"), and a query is turned into the same tokens. The key never touches the disk:
a random 32-byte master key lives in the SecretStore (Windows Credential Manager) under
``memory.key``; encryption and index keys are derived from it with HKDF.

Losing the key makes the memory unreadable, so it is never replaced while encrypted items
exist (``KeyMissing``); encrypted backups carry a copy of it (Phase 3 part 3).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

KEY_SECRET_NAME = "memory.key"  # noqa: S105 (a secret name, not a secret)
PREFIX = "v1:"
TOKEN_HEX = 20  # 80 bits per index token: collisions are irrelevant at personal scale
MIN_STEM, MAX_STEM = 4, 8


# Function words that match everything; questions are full of them. Never searched.
STEM_STOP = frozenset(
    """
    the and for are was what when where which who whom how why with from that this have has had
    you your yours they them their there here about into does did can could would should will
    not but all any our out
    что как где когда кто какой какая какие каком какую чей чья почему зачем сколько это эти этот
    мой моя мое мои мне меня мной наш наша наше наши вас вам ваш ваша для или при про над под без
    так там тут уже еще его ее она они оно был была были быть есть нет все весь вся
    nima qanday qaysi qachon qayerda kim nega necha uchun bilan menga mening bizning sizning
    """.split()
)


class KeyMissing(Exception):
    """Encrypted memory exists but its key is not in the SecretStore."""


class DecryptError(Exception):
    pass


def _derive(master: bytes, purpose: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=b"jarvis-memory/" + purpose).derive(
        master
    )


def new_master_key() -> str:
    return base64.b64encode(os.urandom(32)).decode()


def words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower().replace("ё", "е"))


def query_stem(word: str) -> str:
    """The prefix a query word is searched by: drops a short inflection ending (ru/uz)."""
    stem = word if len(word) <= MIN_STEM else word[: max(MIN_STEM, len(word) - 2)]
    return stem[:MAX_STEM]


def index_stems(word: str) -> list[str]:
    """Every prefix a query stem could be: lengths 4..8 (whole word when shorter)."""
    if len(word) <= MIN_STEM:
        return [word]
    return [word[:n] for n in range(MIN_STEM, min(len(word), MAX_STEM) + 1)]


class MemoryCipher:
    def __init__(self, master_key_b64: str) -> None:
        master = base64.b64decode(master_key_b64)
        if len(master) != 32:
            raise ValueError("memory key must be 32 bytes")
        self._aead = AESGCM(_derive(master, b"content"))
        self._index_key = _derive(master, b"index")
        self.fingerprint = hashlib.sha256(_derive(master, b"fingerprint")).hexdigest()[:16]

    # ------------------------------------------------------------ values

    def encrypt_bytes(self, data: bytes, item_id: str) -> bytes:
        nonce = os.urandom(12)
        return nonce + self._aead.encrypt(nonce, data, item_id.encode())

    def decrypt_bytes(self, blob: bytes, item_id: str) -> bytes:
        try:
            return self._aead.decrypt(blob[:12], blob[12:], item_id.encode())
        except (InvalidTag, ValueError) as exc:
            raise DecryptError("memory value cannot be decrypted with this key") from exc

    def encrypt_text(self, text: str | None, item_id: str) -> str | None:
        if text is None:
            return None
        return PREFIX + base64.b64encode(self.encrypt_bytes(text.encode(), item_id)).decode()

    def decrypt_text(self, value: str | None, item_id: str) -> str | None:
        if value is None:
            return None
        if not value.startswith(PREFIX):
            raise DecryptError("memory value is not encrypted")
        return self.decrypt_bytes(base64.b64decode(value[len(PREFIX) :]), item_id).decode()

    # ------------------------------------------------------------ blind full-text index

    def _token(self, stem: str) -> str:
        return hmac.new(self._index_key, stem.encode(), hashlib.sha256).hexdigest()[:TOKEN_HEX]

    def lookup_token(self, kind: str, value: str) -> str:
        """A full-length HMAC of an exact value (CRM-1: the normalised phone) for duplicate lookups.
        It cannot be turned back into the value without the key."""
        return hmac.new(self._index_key, f"{kind}:{value}".encode(), hashlib.sha256).hexdigest()

    def index_tokens(self, text: str) -> str:
        tokens = {self._token(stem) for word in words(text) for stem in index_stems(word)}
        return " ".join(sorted(tokens))

    def query_tokens(self, query_words: list[str]) -> list[str]:
        return list(dict.fromkeys(self._token(query_stem(w)) for w in query_words))
