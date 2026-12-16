"""Full-payload Excel (.xlsx) exporter via openpyxl (all Epics, Stories, and granular Tasks)."""

from __future__ import annotations

import io
from typing import Any

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from app.agents.tasks_strategy import build_summary_view


def export_tasks_xlsx(
    *, project_name: str, version_number: int, tasks_payload: dict[str, Any]
) -> bytes:
    wb = openpyxl.Workbook()
    summary = build_summary_view(tasks_payload)

    thin = Side(style="thin", color="CBD5E1")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    hdr_fill = PatternFill("solid", fgColor="1E293B")
    hdr_font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
    epic_fill = PatternFill("solid", fgColor="E0E7FF")
    story_fill = PatternFill("solid", fgColor="F0F7FF")
    white_fill = PatternFill("solid", fgColor="FFFFFF")
    bold_font = Font(name="Calibri", size=10, bold=True, color="1E293B")
    body_font = Font(name="Calibri", size=10, color="1F2937")

    # Tab 1: Summary
    ws_sum = wb.active
    ws_sum.title = "Summary"
    ws_sum["A1"] = f"{project_name} — Task Batch v{version_number} Summary"
    ws_sum["A1"].font = Font(name="Calibri", size=14, bold=True, color="1E293B")
    ws_sum.merge_cells("A1:D1")

    ws_sum.append([])
    ws_sum.append(["Metric", "Count"])
    for col in (1, 2):
        c = ws_sum.cell(row=3, column=col)
        c.fill = hdr_fill
        c.font = hdr_font
        c.border = border

    metrics = [
        ("Epics", summary["total_epics"]),
        ("Stories", summary["total_stories"]),
        ("Granular Tasks", summary["total_tasks"]),
        ("Total Story Points", summary["total_points"]),
    ]
    for r_idx, (label, val) in enumerate(metrics, start=4):
        c1 = ws_sum.cell(row=r_idx, column=1, value=label)
        c2 = ws_sum.cell(row=r_idx, column=2, value=val)
        c1.font = bold_font
        c2.font = body_font
        c1.border = border
        c2.border = border
    ws_sum.column_dimensions["A"].width = 24
    ws_sum.column_dimensions["B"].width = 16

    # Tab 2: Full Jira Backlog (all Epics, Stories, and every granular Task)
    ws = wb.create_sheet("Jira Backlog")
    headers = [
        "ID",
        "Issue Type",
        "Parent Link",
        "Summary",
        "Description",
        "Acceptance Criteria",
        "Priority",
        "Story Points",
        "Labels",
    ]
    ws.append(headers)
    ws.row_dimensions[1].height = 26
    for col_idx in range(1, len(headers) + 1):
        c = ws.cell(row=1, column=col_idx)
        c.fill = hdr_fill
        c.font = hdr_font
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = border

    issues = tasks_payload.get("issues") or []
    for row_idx, item in enumerate(issues, start=2):
        itype = str(item.get("issue_type") or "")
        labels_val = ", ".join(str(x) for x in (item.get("labels") or []))
        ws.append(
            [
                str(item.get("id") or ""),
                itype,
                str(item.get("parent_id") or ""),
                str(item.get("summary") or ""),
                str(item.get("description") or ""),
                str(item.get("acceptance_criteria") or ""),
                str(item.get("priority") or ""),
                item.get("story_points"),
                labels_val,
            ]
        )

        rfill = epic_fill if itype == "Epic" else (story_fill if itype == "Story" else white_fill)
        rfont = bold_font if itype in ("Epic", "Story") else body_font
        ws.row_dimensions[row_idx].height = 38

        for col_idx in range(1, len(headers) + 1):
            c = ws.cell(row=row_idx, column=col_idx)
            c.fill = rfill
            c.font = rfont
            c.border = border
            c.alignment = Alignment(
                horizontal="center" if col_idx in (1, 2, 3, 7, 8) else "left",
                vertical="top",
                wrap_text=True,
            )

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:I{max(1, len(issues) + 1)}"
    widths = {1: 11, 2: 12, 3: 12, 4: 34, 5: 48, 6: 48, 7: 11, 8: 13, 9: 20}
    for col_idx, width in widths.items():
        ws.column_dimensions[get_column_letter(col_idx)].width = width

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
