"""Unit tests for S3/MinIO storage scoping and .pdf/.docx/.txt/.md document extraction."""

from __future__ import annotations

import io
import pytest
from docx import Document as DocxDocument

from app.services.document_extractor import DocumentExtractionError, extract_document_text
from app.services.storage import (
    ObjectStorageService,
    StorageScopeError,
    assert_key_in_scope,
    build_scoped_key,
)


class _InMemoryS3Client:
    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}

    def put_object(self, *, Bucket: str, Key: str, Body: bytes, ContentType: str) -> None:
        self.objects[(Bucket, Key)] = Body

    def get_object(self, *, Bucket: str, Key: str) -> dict[str, io.BytesIO]:
        return {"Body": io.BytesIO(self.objects[(Bucket, Key)])}

    def generate_presigned_url(self, _op: str, *, Params: dict[str, str], ExpiresIn: int) -> str:
        return f"https://storage.local/{Params['Bucket']}/{Params['Key']}?expires={ExpiresIn}"


def _build_minimal_pdf(text: str) -> bytes:
    """Create a valid minimal single-page PDF containing the given ASCII text."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("ascii")
    objects = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        b"4 0 obj << /Length " + str(len(stream)).encode("ascii") + b" >> stream\n" + stream + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    buf = io.BytesIO()
    buf.write(b"%PDF-1.4\n")
    offsets = []
    for obj in objects:
        offsets.append(buf.tell())
        buf.write(obj)
    xref_pos = buf.tell()
    buf.write(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets:
        buf.write(f"{off:010d} 00000 n \n".encode("ascii"))
    buf.write(
        f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return buf.getvalue()


def test_storage_scoping_and_roundtrip() -> None:
    storage = ObjectStorageService(client=_InMemoryS3Client(), bucket="pm-harness-artifacts")
    stored = storage.put_bytes(
        user_id="user-1",
        project_id="proj-1",
        category="uploads",
        filename="../evil/spec.md",
        data=b"# Spec",
        content_type="text/markdown",
    )
    assert stored.key.startswith("users/user-1/projects/proj-1/uploads/")
    assert ".." not in stored.key
    assert storage.get_bytes(user_id="user-1", project_id="proj-1", key=stored.key) == b"# Spec"

    # Cross-user or cross-project access must fail
    with pytest.raises(StorageScopeError):
        storage.get_bytes(user_id="user-2", project_id="proj-1", key=stored.key)
    with pytest.raises(StorageScopeError):
        assert_key_in_scope(stored.key, "user-1", "proj-2")
    with pytest.raises(StorageScopeError):
        build_scoped_key("user/1", "proj-1", "uploads", "a.txt")


def test_extract_txt_and_md() -> None:
    res_txt = extract_document_text(filename="notes.txt", data=b"Checkout discovery notes", content_type="text/plain")
    assert res_txt.text == "Checkout discovery notes"
    assert res_txt.extension == ".txt"

    res_md = extract_document_text(filename="prd.md", data=b"# Title\n- Goal 1", content_type="text/markdown")
    assert "Goal 1" in res_md.text
    assert res_md.extension == ".md"


def test_extract_docx_and_pdf() -> None:
    doc = DocxDocument()
    doc.add_paragraph("Express Checkout Requirements")
    buf = io.BytesIO()
    doc.save(buf)
    res_docx = extract_document_text(
        filename="requirements.docx",
        data=buf.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
    assert "Express Checkout Requirements" in res_docx.text

    pdf_bytes = _build_minimal_pdf("PM Harness PDF Spec")
    res_pdf = extract_document_text(filename="spec.pdf", data=pdf_bytes, content_type="application/pdf")
    assert "PM Harness PDF Spec" in res_pdf.text


def test_extract_error_codes_for_size_extension_mime_and_corruption() -> None:
    # 415 Unsupported extension
    with pytest.raises(DocumentExtractionError) as exc_ext:
        extract_document_text(filename="malware.exe", data=b"MZ...")
    assert exc_ext.value.status_code == 415

    # 415 MIME mismatch
    with pytest.raises(DocumentExtractionError) as exc_mime:
        extract_document_text(filename="spec.pdf", data=b"%PDF-1.4", content_type="image/png")
    assert exc_mime.value.status_code == 415

    # 413 Exceeds 10 MB limit
    with pytest.raises(DocumentExtractionError) as exc_size:
        extract_document_text(filename="big.txt", data=b"a" * 2048, max_bytes=1024)
    assert exc_size.value.status_code == 413

    # 400 Corrupted PDF
    with pytest.raises(DocumentExtractionError) as exc_pdf:
        extract_document_text(filename="bad.pdf", data=b"not a pdf")
    assert exc_pdf.value.status_code == 400

    # 400 Corrupted DOCX
    with pytest.raises(DocumentExtractionError) as exc_docx:
        extract_document_text(filename="bad.docx", data=b"not a zip")
    assert exc_docx.value.status_code == 400
