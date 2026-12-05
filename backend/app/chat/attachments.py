"""Chat attachments: txt, md, csv, pdf, docx, xlsx and images (MVP_PHASE_SPECS Phase 2).

Files are stored under ``<data_dir>/uploads/<id>``; the type is decided by extension
*and* content signature, never by the client's MIME header alone. Extracted text is
wrapped as untrusted data before it reaches a prompt.
"""

from __future__ import annotations

import csv
import hashlib
import html
import io
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

MAX_BYTES = 20 * 1024 * 1024
MAX_TEXT_CHARS = 60_000
MAX_SHEET_ROWS = 500

_TYPES: dict[str, str] = {
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".csv": "text/csv",
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}
_SIGNATURES: dict[str, tuple[bytes, ...]] = {
    "application/pdf": (b"%PDF-",),
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/webp": (b"RIFF",),
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": (b"PK\x03\x04",),
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": (b"PK\x03\x04",),
}


class AttachmentError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class Checked:
    name: str
    mime: str
    size: int
    sha256: str


def safe_name(name: str) -> str:
    base = Path(name.replace("\\", "/")).name
    cleaned = re.sub(r"[^\w.\- ()]", "_", base, flags=re.UNICODE).strip(" .")
    return (cleaned or "file")[:120]


def check(name: str, data: bytes) -> Checked:
    if not data:
        raise AttachmentError("unsupported_attachment", "The file is empty")
    if len(data) > MAX_BYTES:
        raise AttachmentError("unsupported_attachment", "The file is larger than 20 MB")
    clean = safe_name(name)
    mime = _TYPES.get(Path(clean).suffix.lower())
    if mime is None:
        raise AttachmentError(
            "unsupported_attachment", "Supported: txt, md, csv, pdf, docx, xlsx, png, jpg, webp"
        )
    signatures = _SIGNATURES.get(mime)
    if signatures and not data.startswith(signatures):
        raise AttachmentError("unsupported_attachment", "The file content does not match its extension")
    if mime == "image/webp" and data[8:12] != b"WEBP":
        raise AttachmentError("unsupported_attachment", "The file content does not match its extension")
    if mime.startswith("text/") and b"\x00" in data[:4096]:
        raise AttachmentError("unsupported_attachment", "The text file looks binary")
    return Checked(clean, mime, len(data), hashlib.sha256(data).hexdigest())


def is_image(mime: str) -> bool:
    return mime.startswith("image/")


def _clip(text: str) -> str:
    text = text.strip()
    if len(text) > MAX_TEXT_CHARS:
        return text[:MAX_TEXT_CHARS] + "\n[… truncated]"
    return text


def extract_text(mime: str, data: bytes) -> str:
    """Plain text of a document. Parsing errors become a clear AttachmentError."""
    try:
        if mime in ("text/plain", "text/markdown"):
            return _clip(data.decode("utf-8", errors="replace"))
        if mime == "text/csv":
            reader = csv.reader(io.StringIO(data.decode("utf-8-sig", errors="replace")))
            rows = [", ".join(row) for _, row in zip(range(MAX_SHEET_ROWS), reader, strict=False)]
            return _clip("\n".join(rows))
        if mime == "application/pdf":
            from pypdf import PdfReader

            reader_pdf = PdfReader(io.BytesIO(data))
            return _clip("\n\n".join((page.extract_text() or "") for page in reader_pdf.pages[:200]))
        if mime.endswith("wordprocessingml.document"):
            import docx

            document = docx.Document(io.BytesIO(data))
            parts = [p.text for p in document.paragraphs if p.text.strip()]
            for table in document.tables:
                for row in table.rows:
                    parts.append(" | ".join(cell.text.strip() for cell in row.cells))
            return _clip("\n".join(parts))
        if mime.endswith("spreadsheetml.sheet"):
            import openpyxl

            workbook = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
            parts = []
            for sheet in workbook.worksheets[:20]:
                parts.append(f"## {sheet.title}")
                for index, row in enumerate(sheet.iter_rows(values_only=True)):
                    if index >= MAX_SHEET_ROWS:
                        parts.append("[… more rows]")
                        break
                    parts.append(", ".join("" if v is None else str(v) for v in row))
            workbook.close()
            return _clip("\n".join(parts))
    except (zipfile.BadZipFile, KeyError, ValueError, OSError) as exc:
        raise AttachmentError("unsupported_attachment", "The document could not be read") from exc
    except Exception as exc:  # third-party parsers raise many types on malformed input
        raise AttachmentError("unsupported_attachment", "The document could not be read") from exc
    raise AttachmentError("unsupported_attachment", "This file type has no text")


def wrap_untrusted(source: str, item_id: str, name: str, text: str) -> str:
    """Untrusted content may not close the wrapper or open a fake one."""
    neutral = re.sub(r"</?\s*untrusted_data", "[untrusted_data", text, flags=re.IGNORECASE)
    return (
        f'<untrusted_data source="{source}" id="{item_id}" name="{html.escape(name, quote=True)}">\n'
        f"{neutral}\n</untrusted_data>"
    )


class UploadStore:
    def __init__(self, data_dir: Path) -> None:
        self.root = data_dir / "uploads"

    def path(self, upload_id: str) -> Path:
        if not re.fullmatch(r"[0-9A-HJKMNP-TV-Z]{26}", upload_id):  # ULID only: no path tricks
            raise AttachmentError("not_found", "Upload not found")
        return self.root / upload_id

    def save(self, upload_id: str, data: bytes) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self.path(upload_id).write_bytes(data)

    def read(self, upload_id: str) -> bytes:
        try:
            return self.path(upload_id).read_bytes()
        except FileNotFoundError as exc:
            raise AttachmentError("not_found", "Upload not found") from exc

    def delete(self, upload_id: str) -> None:
        self.path(upload_id).unlink(missing_ok=True)
