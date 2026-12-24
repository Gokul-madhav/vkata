"""Upload validation (type sniffing from the bytes, not the client's Content-Type) and text
extraction for PDF, DOCX and TXT, plus deterministic chunking.

Error messages are shown to users, so they say what to do and never include file content.
"""

from __future__ import annotations

import io
import re
import unicodedata
import zipfile
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Literal

Mime = Literal[
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "text/plain",
]
PDF: Mime = "application/pdf"
DOCX: Mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
TXT: Mime = "text/plain"
EXTENSIONS: dict[str, Mime] = {".pdf": PDF, ".docx": DOCX, ".txt": TXT, ".md": TXT}

# DOCX is a ZIP: cap what it may expand to (zip bombs).
MAX_ZIP_ENTRIES = 5000
MAX_ZIP_UNCOMPRESSED = 100 * 1024 * 1024


class RejectedFile(Exception):
    """The upload is not acceptable (HTTP 415/422)."""


class ExtractionError(Exception):
    """The file was accepted but no usable text came out (document status: failed)."""


def safe_filename(name: str) -> str:
    base = PurePosixPath(name.replace("\\", "/")).name
    # Vowel signs (Telugu, Hindi, ...) are not letters to \w: without them a name is unreadable.
    base = "".join(
        c if c in ".- _\u200c\u200d" or c.isalnum() or unicodedata.category(c)[0] == "M" else "_"
        for c in base
    ).strip(" .")
    return (base or "document")[:200]


def sniff(data: bytes, filename: str) -> Mime:
    """The real type of the upload. It must also match the file extension."""
    ext = PurePosixPath(filename.lower()).suffix
    expected = EXTENSIONS.get(ext)
    if expected is None:
        raise RejectedFile("Only PDF, DOCX and TXT files are supported.")
    if data.startswith(b"%PDF-"):
        actual: Mime = PDF
    elif data.startswith(b"PK\x03\x04"):
        _check_docx(data)
        actual = DOCX
    elif _is_text(data):
        actual = TXT
    else:
        raise RejectedFile("The file is not a readable PDF, DOCX or text file.")
    if actual != expected:
        raise RejectedFile("The file's content doesn't match its extension.")
    return actual


def _check_docx(data: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            infos = zf.infolist()
            names = {i.filename for i in infos}
    except zipfile.BadZipFile as e:
        raise RejectedFile("The DOCX file is damaged.") from e
    if "word/document.xml" not in names or "[Content_Types].xml" not in names:
        raise RejectedFile("The file is a ZIP archive, not a Word document.")
    if len(infos) > MAX_ZIP_ENTRIES or sum(i.file_size for i in infos) > MAX_ZIP_UNCOMPRESSED:
        raise RejectedFile("The DOCX file expands to more than 100 MB.")


def _is_text(data: bytes) -> bool:
    if not data or b"\x00" in data[:8192]:
        return False
    try:
        data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return False
    return True


def extract_text(data: bytes, mime: str, *, max_pages: int, max_chars: int) -> str:
    if mime == PDF:
        text = _pdf(data, max_pages)
    elif mime == DOCX:
        text = _docx(data)
    elif mime == TXT:
        text = data.decode("utf-8-sig")
    else:
        raise ExtractionError(f"Unsupported type {mime}.")
    text = normalize(text)
    if not text:
        raise ExtractionError(
            "No text found in the file. Scanned PDFs (images of pages) need OCR, "
            "which isn't supported yet."
        )
    if len(text) > max_chars:
        raise ExtractionError(
            f"The document has more than {max_chars:,} characters of text. Split it into "
            "smaller files."
        )
    return text


def _pdf(data: bytes, max_pages: int) -> str:
    from pypdf import PdfReader  # noqa: PLC0415 (heavy import, only when needed)
    from pypdf.errors import PyPdfError  # noqa: PLC0415

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise ExtractionError("The PDF is password-protected. Upload an unprotected copy.")
        if len(reader.pages) > max_pages:
            raise ExtractionError(f"The PDF has more than {max_pages} pages.")
        return "\n\n".join(page.extract_text() or "" for page in reader.pages)
    except ExtractionError:
        raise
    except (PyPdfError, ValueError, KeyError, TypeError) as e:
        raise ExtractionError("The PDF couldn't be read. It may be damaged.") from e


def _docx(data: bytes) -> str:
    import docx  # noqa: PLC0415

    try:
        document = docx.Document(io.BytesIO(data))
    except (ValueError, KeyError, zipfile.BadZipFile) as e:
        raise ExtractionError("The DOCX file couldn't be read. It may be damaged.") from e
    parts = [p.text for p in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            parts.append(" | ".join(cell.text.strip() for cell in row.cells))
    return "\n\n".join(parts)


_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_SPACES = re.compile(r"[^\S\n]+")  # whitespace except newlines (tabs, no-break spaces)
_BLANKS = re.compile(r"\n{3,}")


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFC", text).replace("\r\n", "\n").replace("\r", "\n")
    text = _CONTROL.sub("", text)
    lines = [_SPACES.sub(" ", line).strip() for line in text.split("\n")]
    return _BLANKS.sub("\n\n", "\n".join(lines)).strip()


LINE = "\n"
PARAGRAPH = "\n\n"
# Sentence ends, including the Devanagari danda used in Hindi.
_SENTENCE = re.compile(r"(?<=[.!?।])\s+|\n")


@dataclass(frozen=True)
class Chunk:
    seq: int
    content: str

    @property
    def token_estimate(self) -> int:
        # ~4 characters per token for English; an estimate, shown as such.
        return max(1, len(self.content) // 4)


def _pieces(text: str, size: int, overlap: int) -> list[str]:
    """Paragraphs that fit, otherwise their sentences, otherwise hard slices."""
    pieces: list[str] = []
    for raw in text.split(PARAGRAPH):
        paragraph = raw.strip()
        if len(paragraph) <= size:
            if paragraph:
                pieces.append(paragraph)
            continue
        for part in _SENTENCE.split(paragraph):
            sentence = part.strip()
            while len(sentence) > size:  # no sentence break: hard split
                pieces.append(sentence[:size])
                sentence = sentence[size - overlap :]
            if sentence:
                pieces.append(sentence)
    return pieces


def _tail(pieces: list[str], overlap: int) -> list[str]:
    """The last pieces of a chunk that fit in `overlap` characters."""
    carry: list[str] = []
    used = 0
    for prev in reversed(pieces):
        if used + len(prev) > overlap:
            break
        carry.insert(0, prev)
        used += len(prev) + 1
    return carry


def chunk_text(text: str, *, size: int, overlap: int) -> list[Chunk]:
    """Pack paragraphs, then sentences, into chunks of at most `size` characters. Each chunk
    after the first starts with up to `overlap` characters of the previous one's last sentences,
    so a fact split across a boundary is still retrievable. Deterministic."""
    if size < 100 or not 0 <= overlap < size // 2:
        raise ValueError("chunk size must be >= 100 and overlap < size / 2")
    chunks: list[str] = []
    current: list[str] = []
    for piece in _pieces(text, size, overlap):
        if current and len(LINE.join([*current, piece])) > size:
            chunks.append(LINE.join(current))
            current = _tail(current, overlap)
            if len(LINE.join([*current, piece])) > size:
                current = []
        current.append(piece)
    if current:
        chunks.append(LINE.join(current))
    return [Chunk(i, c) for i, c in enumerate(chunks)]
