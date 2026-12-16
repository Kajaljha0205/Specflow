"""PRD exporters: .md, .docx (python-docx), .pdf (fpdf2), and Google Docs API."""

from __future__ import annotations

import io
import re
import httpx
from docx import Document as DocxDocument
from fpdf import FPDF

from app.core.auth import GOOGLE_TOKEN_URL
from app.core.config import get_settings
from app.core.security import CryptoVault
from app.db.models import User


def _sanitize_pdf_text(text: str) -> str:
    """Normalize common Unicode punctuation to latin-1 safe characters for built-in PDF fonts."""
    replacements = {
        "\u2014": "--",
        "\u2013": "-",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2022": "-",
        "\u2192": "->",
        "\u00a0": " ",
    }
    for src, dst in replacements.items():
        text = text.replace(src, dst)
    return text.encode("latin-1", errors="replace").decode("latin-1")


def export_prd_markdown(*, project_name: str, version_number: int, content_markdown: str) -> bytes:
    header = f"# {project_name} — PRD v{version_number}\n\n"
    if content_markdown.lstrip().startswith("# "):
        return content_markdown.encode("utf-8")
    return (header + content_markdown).encode("utf-8")


def export_prd_docx(*, project_name: str, version_number: int, model_used: str, content_markdown: str) -> bytes:
    doc = DocxDocument()
    doc.add_heading(f"{project_name} — PRD v{version_number}", level=0)
    meta = doc.add_paragraph(f"Generated via {model_used} • Specflow")
    meta.italic = True

    for raw_line in content_markdown.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("### "):
            doc.add_heading(line[4:].strip(), level=2)
        elif line.startswith("## "):
            doc.add_heading(line[3:].strip(), level=1)
        elif line.startswith("# "):
            doc.add_heading(line[2:].strip(), level=1)
        elif line.startswith(("- ", "* ", "• ")):
            doc.add_paragraph(re.sub(r"^[-*•]\s+", "", line), style="List Bullet")
        else:
            doc.add_paragraph(line)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def export_prd_pdf(*, project_name: str, version_number: int, model_used: str, content_markdown: str) -> bytes:
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    w = pdf.epw

    pdf.set_font("Helvetica", "B", 16)
    pdf.multi_cell(w, 9, _sanitize_pdf_text(f"{project_name} — PRD v{version_number}"), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "I", 9)
    pdf.set_text_color(110, 110, 120)
    pdf.multi_cell(w, 6, _sanitize_pdf_text(f"Generated via {model_used} | Specflow"), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)
    pdf.set_text_color(24, 24, 27)

    for raw_line in content_markdown.splitlines():
        line = raw_line.strip()
        if not line:
            pdf.ln(2)
            continue
        if line.startswith("## ") or line.startswith("# "):
            pdf.ln(2)
            pdf.set_font("Helvetica", "B", 12)
            heading = re.sub(r"^#{1,3}\s+", "", line)
            pdf.multi_cell(w, 7, _sanitize_pdf_text(heading), new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("Helvetica", "", 10)
        elif line.startswith("### "):
            pdf.set_font("Helvetica", "B", 11)
            pdf.multi_cell(w, 6, _sanitize_pdf_text(line[4:].strip()), new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("Helvetica", "", 10)
        elif line.startswith(("- ", "* ", "• ")):
            pdf.set_font("Helvetica", "", 10)
            bullet_body = re.sub(r"^[-*•]\s+", "", line)
            pdf.multi_cell(w, 5.5, _sanitize_pdf_text(f"  - {bullet_body}"), new_x="LMARGIN", new_y="NEXT")
        else:
            pdf.set_font("Helvetica", "", 10)
            pdf.multi_cell(w, 5.5, _sanitize_pdf_text(line), new_x="LMARGIN", new_y="NEXT")

    return bytes(pdf.output())


async def refresh_google_access_token(user: User) -> str:
    """Exchange stored encrypted Google refresh token for a fresh OAuth access token."""
    settings = get_settings()
    if not user.encrypted_google_refresh_token:
        raise ValueError("No Google refresh token available; re-consent required.")
    vault = CryptoVault()
    refresh_token = vault.decrypt(
        user.encrypted_google_refresh_token, aad=f"{user.user_id}:google_refresh"
    )
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(
            GOOGLE_TOKEN_URL,
            data={
                "client_id": settings.google_client_id,
                "client_secret": settings.google_client_secret.get_secret_value(),
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            },
        )
        if resp.status_code != 200:
            raise ValueError("Google OAuth refresh token expired or revoked.")
        token = resp.json().get("access_token")
        if not token:
            raise ValueError("Google OAuth did not return an access token.")
        return str(token)


async def export_prd_to_google_docs(
    *,
    user: User,
    project_name: str,
    version_number: int,
    content_markdown: str,
) -> str:
    """Create a formatted Google Doc in the user's Drive and return its URL."""
    access_token = await refresh_google_access_token(user)
    headers = {"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"}
    title = f"{project_name} — PRD v{version_number}"

    async with httpx.AsyncClient(timeout=20.0) as client:
        create_resp = await client.post(
            "https://docs.googleapis.com/v1/documents",
            headers=headers,
            json={"title": title},
        )
        if create_resp.status_code != 200:
            raise RuntimeError(f"Google Docs create failed (HTTP {create_resp.status_code})")
        doc_id = create_resp.json()["documentId"]

        batch_resp = await client.post(
            f"https://docs.googleapis.com/v1/documents/{doc_id}:batchUpdate",
            headers=headers,
            json={
                "requests": [
                    {
                        "insertText": {
                            "location": {"index": 1},
                            "text": content_markdown,
                        }
                    }
                ]
            },
        )
        if batch_resp.status_code != 200:
            raise RuntimeError(f"Google Docs populate failed (HTTP {batch_resp.status_code})")

    return f"https://docs.google.com/document/d/{doc_id}/edit"
