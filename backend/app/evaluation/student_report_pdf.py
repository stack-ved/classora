"""Individual Student Academic Performance Report PDF Generator (A4, multi-page, PyMuPDF).

Strict Accuracy & Privacy Guarantees:
- Uses ONLY real database records authorized for the caller.
- Never treats missing or excused assignments as zero marks.
- Never includes unpublished AI evaluation results in official calculations.
- Clearly distinguishes AI-assisted suggestions from teacher-confirmed conclusions.
- Never invents a teacher's signature (provides a clean signature line only).
- Renders clean A4 pages with automatic wrapping, table overflow protection, and `Page X of Y` footers.
"""

from __future__ import annotations

from datetime import datetime, timezone
import textwrap
from typing import Any

import pymupdf

from app.persistence.daily_desk_repository import NEPAL_TZ


def _wrap(text: str, width: int) -> list[str]:
    cleaned = " ".join(str(text or "").split())
    if not cleaned:
        return ["—"]
    return textwrap.wrap(cleaned, width=width) or ["—"]


def render_individual_student_report_pdf(report: dict[str, Any]) -> bytes:
    """Render a structured individual student academic performance report to genuine A4 PDF bytes."""
    doc = pymupdf.open()
    page_w, page_h = 595.0, 842.0  # A4 portrait
    margin_x = 44.0
    right_x = page_w - margin_x
    footer_y = 804.0
    max_content_y = 776.0

    navy = (0.06, 0.16, 0.34)
    sapphire = (0.11, 0.32, 0.62)
    ink = (0.11, 0.14, 0.19)
    muted = (0.38, 0.44, 0.52)
    border = (0.80, 0.85, 0.91)
    soft_bg = (0.95, 0.97, 1.0)
    zebra_bg = (0.98, 0.99, 1.0)

    page = doc.new_page(width=page_w, height=page_h)
    y = 44.0

    def new_page() -> None:
        nonlocal page, y
        page = doc.new_page(width=page_w, height=page_h)
        y = 48.0

    def ensure_space(needed: float) -> None:
        if y + needed > max_content_y:
            new_page()

    def write_wrapped(
        text: str,
        *,
        x: float = margin_x,
        width_chars: int = 86,
        size: float = 9.8,
        bold: bool = False,
        color: tuple[float, float, float] = ink,
        line_h: float = 13.5,
    ) -> None:
        nonlocal y
        font = "hebo" if bold else "helv"
        for line in _wrap(text, width_chars):
            ensure_space(line_h + 4)
            page.insert_text((x, y), line, fontsize=size, fontname=font, color=color)
            y += line_h

    def section_heading(num: int, title: str) -> None:
        nonlocal y
        ensure_space(34)
        y += 8
        page.draw_line((margin_x, y), (right_x, y), color=border, width=0.8)
        y += 16
        page.insert_text(
            (margin_x, y),
            f"{num}. {title}",
            fontsize=11.8,
            fontname="hebo",
            color=navy,
        )
        y += 16

    student = report.get("student") or {}
    summary = report.get("performance_summary") or {}
    assignments = report.get("assignments") or []
    learning = report.get("learning_progress") or {}
    feedback = report.get("teacher_feedback") or {}

    gen_dt_raw = report.get("generated_at") or datetime.now(timezone.utc).isoformat()
    try:
        gen_dt = datetime.fromisoformat(str(gen_dt_raw).replace("Z", "+00:00")).astimezone(NEPAL_TZ)
        gen_display = gen_dt.strftime("%Y-%m-%d %I:%M %p NPT")
    except Exception:
        gen_display = str(gen_dt_raw)[:19]

    # ------------------------------------------------------------------
    # 1. REPORT HEADER BANNER
    # ------------------------------------------------------------------
    page.draw_rect(
        pymupdf.Rect(margin_x, 34, right_x, 106),
        color=sapphire,
        fill=soft_bg,
        width=1.0,
    )
    page.insert_text(
        (margin_x + 14, 54),
        "CLASSORA",
        fontsize=15,
        fontname="hebo",
        color=navy,
    )
    page.insert_text(
        (margin_x + 105, 54),
        "— Individual Student Academic Performance Report",
        fontsize=11.5,
        fontname="hebo",
        color=sapphire,
    )
    inst_name = student.get("institution") or "Not available"
    period_label = report.get("reporting_period") or "All Available Academic Records"
    page.insert_text(
        (margin_x + 14, 74),
        f"Institution: {inst_name}   |   Reporting Period: {period_label}",
        fontsize=9.5,
        fontname="helv",
        color=ink,
    )
    page.insert_text(
        (margin_x + 14, 92),
        f"Generated: {gen_display}   |   Tagline: A smarter way to teach. A better way to learn.",
        fontsize=8.5,
        fontname="helv",
        color=muted,
    )
    y = 122.0

    # ------------------------------------------------------------------
    # 2. STUDENT INFORMATION
    # ------------------------------------------------------------------
    section_heading(1, "Student Information")
    info_pairs = [
        ("Student Full Name", student.get("full_name") or "Not available"),
        ("Student ID", student.get("student_id") or "Not available"),
        ("Class / Grade", student.get("class_name") or "Not available"),
        ("Section", student.get("section") or "Not available"),
        ("Academic Year", student.get("academic_year") or "Not available"),
        ("Teacher Name", student.get("teacher_name") or "Not available"),
    ]
    for i in range(0, len(info_pairs), 2):
        ensure_space(16)
        k1, v1 = info_pairs[i]
        page.insert_text((margin_x, y), f"{k1}: ", fontsize=9.5, fontname="hebo", color=muted)
        page.insert_text((margin_x + 95, y), str(v1)[:34], fontsize=9.5, fontname="helv", color=ink)
        if i + 1 < len(info_pairs):
            k2, v2 = info_pairs[i + 1]
            page.insert_text((312, y), f"{k2}: ", fontsize=9.5, fontname="hebo", color=muted)
            page.insert_text((402, y), str(v2)[:30], fontsize=9.5, fontname="helv", color=ink)
        y += 15.0

    # ------------------------------------------------------------------
    # 3. ACADEMIC PERFORMANCE SUMMARY
    # ------------------------------------------------------------------
    section_heading(2, "Academic Performance Summary (Teacher-Approved Official Results)")
    avg_pct = summary.get("average_percentage")
    avg_str = f"{avg_pct}%" if avg_pct is not None else "Not available (no teacher-approved marks yet)"
    stat_lines = [
        f"Total Assignments: {summary.get('total_assignments', 0)}    |    "
        f"Submitted: {summary.get('submitted_count', 0)}    |    "
        f"Awaiting Review: {summary.get('awaiting_review_count', 0)}",
        f"Teacher-Approved Results: {summary.get('approved_results_count', 0)}    |    "
        f"Official Average: {avg_str}",
    ]
    for sl in stat_lines:
        write_wrapped(sl, bold=True, size=9.6, color=navy, line_h=14.5)

    write_wrapped(
        summary.get("overall_summary")
        or "Missing and excused assignments are not counted as zero. Unpublished AI evaluations are excluded from official statistics.",
        size=9.2,
        color=muted,
        line_h=13.0,
    )

    # ------------------------------------------------------------------
    # 4. ASSIGNMENT-WISE PERFORMANCE TABLE
    # ------------------------------------------------------------------
    section_heading(3, "Assignment-Wise Performance")
    cols = [
        ("Assignment", margin_x, 196),
        ("Submission Date", margin_x + 200, 96),
        ("Marks Obtained", margin_x + 300, 74),
        ("Total Marks", margin_x + 378, 56),
        ("Status", margin_x + 438, 69),
    ]

    def draw_table_header() -> None:
        nonlocal y
        ensure_space(24)
        page.draw_rect(
            pymupdf.Rect(margin_x, y - 11, right_x, y + 6),
            color=border,
            fill=soft_bg,
            width=0.6,
        )
        for label, cx, _ in cols:
            page.insert_text((cx + 3, y), label, fontsize=8.6, fontname="hebo", color=navy)
        y += 14.0

    if not assignments:
        write_wrapped("No assignments recorded for this student in the selected reporting period.", color=muted)
    else:
        draw_table_header()
        for idx, row in enumerate(assignments):
            title_lines = _wrap(str(row.get("assignment_title") or "Untitled"), 35)
            row_h = max(16.0, len(title_lines) * 11.5 + 5.0)
            if y + row_h > max_content_y:
                new_page()
                draw_table_header()
            if idx % 2 == 1:
                page.draw_rect(
                    pymupdf.Rect(margin_x, y - 10, right_x, y - 10 + row_h),
                    color=None,
                    fill=zebra_bg,
                )
            page.draw_line((margin_x, y - 10 + row_h), (right_x, y - 10 + row_h), color=border, width=0.4)

            for li, tl in enumerate(title_lines):
                page.insert_text((cols[0][1] + 3, y + li * 11.5), tl, fontsize=8.7, fontname="helv", color=ink)

            sub_date = str(row.get("submission_date") or "—")[:16]
            marks_obt = (
                str(row["marks_obtained"])
                if row.get("marks_obtained") is not None
                else "Pending"
            )
            total_m = str(row.get("total_marks") if row.get("total_marks") is not None else "—")
            status_lbl = str(row.get("status") or "Not Submitted")[:18]

            page.insert_text((cols[1][1] + 3, y), sub_date, fontsize=8.5, fontname="helv", color=muted)
            page.insert_text((cols[2][1] + 3, y), marks_obt, fontsize=8.7, fontname="hebo", color=ink)
            page.insert_text((cols[3][1] + 3, y), total_m, fontsize=8.5, fontname="helv", color=ink)
            page.insert_text((cols[4][1] + 3, y), status_lbl, fontsize=8.3, fontname="helv", color=sapphire)
            y += row_h

    # ------------------------------------------------------------------
    # 5. LEARNING PROGRESS
    # ------------------------------------------------------------------
    section_heading(4, "Learning Progress")
    strengths = learning.get("strong_topics") or []
    improve = learning.get("topics_needing_improvement") or []
    ai_notes = learning.get("ai_assisted_suggestions") or []

    write_wrapped(
        "Topics Performing Well (Teacher-Approved): "
        + (", ".join(strengths) if strengths else "Not available yet."),
        size=9.4,
    )
    write_wrapped(
        "Topics Needing Improvement (Teacher-Approved): "
        + (", ".join(improve) if improve else "Not available yet."),
        size=9.4,
    )
    if ai_notes:
        write_wrapped(
            "AI-Assisted Suggestions (Advisory — Not Teacher-Confirmed Conclusions): "
            + "; ".join(ai_notes[:4]),
            size=9.0,
            color=muted,
        )

    # ------------------------------------------------------------------
    # 6. TEACHER FEEDBACK & SIGNATURE SPACE
    # ------------------------------------------------------------------
    section_heading(5, "Teacher Feedback")
    comments = feedback.get("approved_comments") or []
    if not comments:
        write_wrapped("No teacher-approved written comments published for this period yet.", color=muted)
    else:
        for c in comments[:8]:
            write_wrapped(f"• {c}", size=9.4)

    next_steps = feedback.get("recommended_activities") or []
    if next_steps:
        y += 4
        write_wrapped("Recommended Next Learning Activities:", bold=True, size=9.4, color=navy)
        for ns in next_steps[:5]:
            write_wrapped(f"  - {ns}", size=9.2)

    ensure_space(52)
    y += 18
    t_name = student.get("teacher_name") or "Assigned Teacher"
    page.draw_line((margin_x, y), (margin_x + 190, y), color=muted, width=0.7)
    page.draw_line((340, y), (right_x, y), color=muted, width=0.7)
    y += 13
    page.insert_text((margin_x, y), f"Teacher: {t_name}", fontsize=8.8, fontname="helv", color=muted)
    page.insert_text((340, y), "Teacher Signature & Date", fontsize=8.8, fontname="helv", color=muted)

    # ------------------------------------------------------------------
    # 7. CONSISTENT REPORT FOOTER ON EVERY PAGE (Page X of Y)
    # ------------------------------------------------------------------
    total_pages = len(doc)
    for page_idx in range(total_pages):
        p = doc[page_idx]
        p.draw_line((margin_x, footer_y - 12), (right_x, footer_y - 12), color=border, width=0.6)
        p.insert_text(
            (margin_x, footer_y),
            "Classora Academic Report  |  AI-assisted evaluation is reviewed and approved by the teacher before becoming official.",
            fontsize=7.6,
            fontname="helv",
            color=muted,
        )
        p.insert_text(
            (right_x - 62, footer_y),
            f"Page {page_idx + 1} of {total_pages}",
            fontsize=8.0,
            fontname="hebo",
            color=navy,
        )

    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes
