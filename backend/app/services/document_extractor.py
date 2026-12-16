"""Document ingestion & text extraction for .pdf, .docx, .txt, and .md uploads."""

from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass
from pathlib import Path

from docx import Document as DocxDocument
from pypdf import PdfReader

from app.core.config import get_settings

ALLOWED_EXTENSIONS: set[str] = {".pdf", ".docx", ".txt", ".md"}

ALLOWED_MIME_BY_EXT: dict[str, set[str]] = {
    ".pdf": {"application/pdf", "application/octet-stream"},
    ".docx": {
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/octet-stream",
        "application/zip",
    },
    ".txt": {"text/plain", "application/octet-stream"},
    ".md": {"text/markdown", "text/x-markdown", "text/plain", "application/octet-stream"},
}


class DocumentExtractionError(Exception):
    """Domain error mapped to clean 4xx HTTP responses."""

    def __init__(self, status_code: int, title: str, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.title = title
        self.detail = detail


@dataclass(frozen=True)
class ExtractedDocument:
    filename: str
    extension: str
    text: str
    char_count: int
    truncated: bool


def extract_document_text(
    *,
    filename: str,
    data: bytes,
    content_type: str | None = None,
    max_bytes: int | None = None,
    max_chars: int = 120_000,
) -> ExtractedDocument:
    """Validate extension, MIME type, size limit, and extract clean UTF-8 text."""
    limit = max_bytes if max_bytes is not None else get_settings().max_upload_bytes
    if not filename or not filename.strip():
        raise DocumentExtractionError(400, "Invalid Filename", "Uploaded file must have a filename.")

    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise DocumentExtractionError(
            415,
            "Unsupported Media Type",
            f"Unsupported file extension '{ext or '(none)'}'. Allowed: .pdf, .docx, .txt, .md.",
        )

    if len(data) == 0:
        raise DocumentExtractionError(400, "Empty File", "Uploaded file is empty.")

    if len(data) > limit:
        raise DocumentExtractionError(
            413,
            "Payload Too Large",
            f"File exceeds maximum allowed size of {limit // (1024 * 1024)} MB.",
        )

    if content_type:
        mime = content_type.split(";", 1)[0].strip().lower()
        if mime and mime not in ALLOWED_MIME_BY_EXT[ext]:
            raise DocumentExtractionError(
                415,
                "Unsupported Media Type",
                f"MIME type '{mime}' does not match expected type for '{ext}'.",
            )

    if ext == ".pdf":
        text = _extract_pdf(data)
    elif ext == ".docx":
        text = _extract_docx(data)
    else:
        text = _extract_plain_text(data)

    cleaned = text.strip()
    if not cleaned:
        raise DocumentExtractionError(
            422,
            "Unreadable Document",
            f"No extractable text found in '{filename}'. If this is a scanned PDF, please provide a text-selectable document.",
        )

    truncated = False
    if len(cleaned) > max_chars:
        cleaned = cleaned[:max_chars]
        truncated = True

    return ExtractedDocument(
        filename=filename,
        extension=ext,
        text=cleaned,
        char_count=len(cleaned),
        truncated=truncated,
    )


def _extract_pdf(data: bytes) -> str:
    if not data.startswith(b"%PDF"):
        raise DocumentExtractionError(400, "Corrupted PDF", "File header is not a valid PDF document.")
    try:
        reader = PdfReader(io.BytesIO(data))
        pages = [page.extract_text() or "" for page in reader.pages]
        return "\n\n".join(p.strip() for p in pages if p.strip())
    except DocumentExtractionError:
        raise
    except Exception as exc:
        raise DocumentExtractionError(400, "Corrupted PDF", f"Failed to parse PDF: {exc}") from exc


def _extract_docx(data: bytes) -> str:
    if not zipfile.is_zipfile(io.BytesIO(data)):
        raise DocumentExtractionError(400, "Corrupted DOCX", "File is not a valid .docx archive.")
    try:
        doc = DocxDocument(io.BytesIO(data))
        parts: list[str] = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
        for table in doc.tables:
            for row in table.rows:
                row_text = " | ".join(cell.text.strip() for cell in row.cells if cell.text.strip())
                if row_text:
                    parts.append(row_text)
        return "\n".join(parts)
    except Exception as exc:
        raise DocumentExtractionError(400, "Corrupted DOCX", f"Failed to parse DOCX: {exc}") from exc


def _extract_plain_text(data: bytes) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise DocumentExtractionError(
            400, "Invalid Encoding", "Text/Markdown files must be valid UTF-8."
        ) from exc
