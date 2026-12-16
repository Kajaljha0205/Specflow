"""Presentation exporters: editable 16:9 PowerPoint (.pptx) via python-pptx & Google Slides API."""

from __future__ import annotations

import io
from typing import Any

import httpx
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Inches, Pt

from app.db.models import User
from app.services.prd_export import refresh_google_access_token

INDIGO = RGBColor(0x4F, 0x46, 0xE5)
DARK = RGBColor(0x18, 0x18, 0x1B)
MUTED = RGBColor(0x52, 0x52, 0x5B)
LIGHT_BG = RGBColor(0xF4, 0xF4, 0xF5)
RED = RGBColor(0xDC, 0x26, 0x26)
EMERALD = RGBColor(0x05, 0x96, 0x69)


def _add_textbox(
    slide, left: float, top: float, width: float, height: float, text: str,
    *, font_size: int = 14, bold: bool = False, color: RGBColor = DARK
) -> None:
    box = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    tf = box.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = text
    p.font.name = "Calibri"
    p.font.size = Pt(font_size)
    p.font.bold = bold
    p.font.color.rgb = color


def export_slides_pptx(*, project_name: str, slides: list[dict[str, Any]]) -> bytes:
    """Render all 6 executive slide layouts into a clean, native editable 16:9 `.pptx` deck."""
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank_layout = prs.slide_layouts[6]

    for sl in slides:
        slide = prs.slides.add_slide(blank_layout)
        stype = str(sl.get("type") or "custom")
        tag = str(sl.get("tag") or "EXECUTIVE DECK")
        title = str(sl.get("title") or project_name)

        # Top Tag & Title
        _add_textbox(slide, 0.7, 0.45, 11.8, 0.35, tag.upper(), font_size=11, bold=True, color=INDIGO)
        _add_textbox(
            slide,
            0.7,
            0.85,
            11.8,
            0.9,
            title,
            font_size=34 if stype == "title" else 26,
            bold=True,
            color=DARK,
        )

        if stype == "title":
            subtitle = str(sl.get("subtitle") or "")
            if subtitle:
                _add_textbox(slide, 0.7, 1.95, 10.5, 0.9, subtitle, font_size=18, color=MUTED)
            metrics = (sl.get("metrics") or [])[:3]
            for i, m in enumerate(metrics):
                x = 0.7 + i * 4.0
                _add_textbox(slide, x, 4.6, 3.6, 0.7, str(m.get("value") or ""), font_size=30, bold=True, color=INDIGO)
                _add_textbox(slide, x, 5.35, 3.6, 0.5, str(m.get("label") or ""), font_size=13, color=MUTED)

        elif stype == "problem":
            bullets = sl.get("bullets") or []
            box = slide.shapes.add_textbox(Inches(0.7), Inches(2.0), Inches(8.0), Inches(4.6))
            tf = box.text_frame
            tf.word_wrap = True
            for i, b in enumerate(bullets):
                p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
                p.text = f"•  {b}"
                p.space_after = Pt(12)
                p.font.name = "Calibri"
                p.font.size = Pt(16)
                p.font.color.rgb = DARK

            callout = sl.get("callout") or {}
            if callout:
                shape = slide.shapes.add_shape(1, Inches(9.2), Inches(2.2), Inches(3.4), Inches(2.4))
                shape.fill.solid()
                shape.fill.fore_color.rgb = LIGHT_BG
                _add_textbox(slide, 9.4, 2.6, 3.0, 0.9, str(callout.get("value") or ""), font_size=36, bold=True, color=RED)
                _add_textbox(slide, 9.4, 3.55, 3.0, 0.8, str(callout.get("label") or ""), font_size=13, color=MUTED)

        elif stype == "solution":
            cards = (sl.get("cards") or [])[:3]
            for i, card in enumerate(cards):
                x = 0.7 + i * 4.05
                shape = slide.shapes.add_shape(1, Inches(x), Inches(2.1), Inches(3.8), Inches(3.8))
                shape.fill.solid()
                shape.fill.fore_color.rgb = LIGHT_BG
                _add_textbox(slide, x + 0.25, 2.35, 3.3, 0.6, str(card.get("title") or ""), font_size=16, bold=True, color=INDIGO)
                _add_textbox(slide, x + 0.25, 3.05, 3.3, 2.5, str(card.get("desc") or ""), font_size=13, color=DARK)

        elif stype == "roadmap":
            phases = (sl.get("phases") or [])[:3]
            for i, ph in enumerate(phases):
                x = 0.7 + i * 4.05
                shape = slide.shapes.add_shape(1, Inches(x), Inches(2.1), Inches(3.8), Inches(3.8))
                shape.fill.solid()
                shape.fill.fore_color.rgb = LIGHT_BG
                _add_textbox(slide, x + 0.25, 2.3, 3.3, 0.4, str(ph.get("phase") or "").upper(), font_size=11, bold=True, color=INDIGO)
                _add_textbox(slide, x + 0.25, 2.75, 3.3, 0.5, str(ph.get("title") or ""), font_size=16, bold=True, color=DARK)
                _add_textbox(slide, x + 0.25, 3.35, 3.3, 2.2, str(ph.get("desc") or ""), font_size=13, color=MUTED)

        elif stype == "risks":
            risks = (sl.get("risks") or [])[:4]
            y = 2.0
            for r in risks:
                _add_textbox(slide, 0.7, y, 5.8, 0.9, f"Risk: {r.get('risk', '')}", font_size=13, bold=True, color=RED)
                _add_textbox(slide, 6.7, y, 5.9, 0.9, f"Mitigation: {r.get('mitigation', '')}", font_size=13, color=EMERALD)
                y += 1.05
            ask = str(sl.get("ask") or "")
            if ask:
                _add_textbox(slide, 0.7, 6.1, 11.9, 0.6, ask, font_size=15, bold=True, color=INDIGO)

        else:
            bullets = sl.get("bullets") or []
            box = slide.shapes.add_textbox(Inches(0.7), Inches(2.0), Inches(11.8), Inches(4.6))
            tf = box.text_frame
            tf.word_wrap = True
            for i, b in enumerate(bullets):
                p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
                p.text = f"•  {b}"
                p.space_after = Pt(12)
                p.font.name = "Calibri"
                p.font.size = Pt(16)
                p.font.color.rgb = DARK

        # Footer
        _add_textbox(slide, 0.7, 6.95, 11.8, 0.3, f"Specflow • {project_name}", font_size=10, color=MUTED)

    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


async def export_slides_to_google_slides(
    *, user: User, project_name: str, version_number: int, slides: list[dict[str, Any]]
) -> str:
    """Create an editable Google Slides presentation via Slides API v1 and return its URL."""
    access_token = await refresh_google_access_token(user)
    headers = {"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"}
    title = f"{project_name} — Leadership Deck v{version_number}"

    async with httpx.AsyncClient(timeout=20.0) as client:
        create_resp = await client.post(
            "https://slides.googleapis.com/v1/presentations",
            headers=headers,
            json={"title": title},
        )
        if create_resp.status_code != 200:
            raise RuntimeError(f"Google Slides create failed (HTTP {create_resp.status_code})")
        pres = create_resp.json()
        pres_id = pres["presentationId"]

        requests: list[dict[str, Any]] = []
        for idx, sl in enumerate(slides):
            page_id = f"pm_slide_{idx + 1}"
            title_id = f"pm_title_{idx + 1}"
            body_id = f"pm_body_{idx + 1}"
            requests.append(
                {
                    "createSlide": {
                        "objectId": page_id,
                        "slideLayoutReference": {"predefinedLayout": "TITLE_AND_BODY"},
                        "placeholderIdMappings": [
                            {"layoutPlaceholder": {"type": "TITLE"}, "objectId": title_id},
                            {"layoutPlaceholder": {"type": "BODY"}, "objectId": body_id},
                        ],
                    }
                }
            )
            requests.append(
                {"insertText": {"objectId": title_id, "text": str(sl.get("title") or project_name)}}
            )
            body_lines: list[str] = []
            if sl.get("subtitle"):
                body_lines.append(str(sl["subtitle"]))
            for b in sl.get("bullets") or []:
                body_lines.append(f"• {b}")
            for c in sl.get("cards") or []:
                body_lines.append(f"• {c.get('title', '')}: {c.get('desc', '')}")
            for ph in sl.get("phases") or []:
                body_lines.append(f"• {ph.get('phase', '')} — {ph.get('title', '')}: {ph.get('desc', '')}")
            for r in sl.get("risks") or []:
                body_lines.append(f"• Risk: {r.get('risk', '')} | Mitigation: {r.get('mitigation', '')}")
            if sl.get("ask"):
                body_lines.append(str(sl["ask"]))

            if body_lines:
                requests.append(
                    {"insertText": {"objectId": body_id, "text": "\n".join(body_lines)}}
                )

        if requests:
            batch_resp = await client.post(
                f"https://slides.googleapis.com/v1/presentations/{pres_id}:batchUpdate",
                headers=headers,
                json={"requests": requests},
            )
            if batch_resp.status_code != 200:
                raise RuntimeError(f"Google Slides populate failed (HTTP {batch_resp.status_code})")

    return f"https://docs.google.com/presentation/d/{pres_id}/edit"
