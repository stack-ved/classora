"""Guardian-friendly A4 PDF progress report generator using existing PyMuPDF (fitz).

Produces clean, readable, downloadable PDF reports with zero additional dependencies.
Never exposes other students' records or unreleased provisional AI marks.
"""

from __future__ import annotations

from typing import Any

import pymupdf


def render_guardian_report_pdf(report: dict[str, Any]) -> bytes:
    """Render an academic progress report snapshot dict to a clean A4 PDF byte payload."""
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)  # A4 portrait
    margin_x = 46.0
    max_y = 785.0
    y = 48.0

    def ensure_space(needed: float) -> None:
        nonlocal page, y
        if y + needed > max_y:
            page = doc.new_page(width=595, height=842)
            y = 48.0

    def write_line(
        text: str,
        *,
        size: float = 10.5,
        bold: bool = False,
        color: tuple[float, float, float] = (0.12, 0.14, 0.18),
        gap: float = 15.0,
    ) -> None:
        nonlocal y
        ensure_space(gap + 6)
        font = "hebo" if bold else "helv"
        page.insert_text((margin_x, y), text[:110], fontsize=size, fontname=font, color=color)
        y += gap

    def write_section_header(title: str) -> None:
        nonlocal y
        ensure_space(34)
        y += 6
        page.draw_line((margin_x, y), (549, y), color=(0.78, 0.82, 0.88), width=0.8)
        y += 16
        write_line(title, size=12.5, bold=True, color=(0.06, 0.28, 0.48), gap=18)

    identity = report.get("identity") or {}
    progress = report.get("academic_progress") or {}
    assignments = report.get("assignment_history") or []
    practicals = report.get("practical_records") or []

    # Header Banner
    page.draw_rect(
        pymupdf.Rect(margin_x, 34, 549, 92),
        color=(0.06, 0.28, 0.48),
        fill=(0.94, 0.97, 1.0),
        width=0.8,
    )
    page.insert_text(
        (margin_x + 12, 56),
        "CLASSORA — STUDENT ACADEMIC PROGRESS REPORT",
        fontsize=14,
        fontname="hebo",
        color=(0.06, 0.24, 0.42),
    )
    page.insert_text(
        (margin_x + 12, 74),
        f"{identity.get('institution', 'Classora Academy')}  |  Academic Year: {report.get('academic_year', '2026-2027')}",
        fontsize=10,
        fontname="helv",
        color=(0.25, 0.3, 0.38),
    )
    page.insert_text(
        (margin_x + 12, 86),
        f"Report ID: {report.get('report_id', '')}  |  Generated: {str(report.get('generated_at', ''))[:19]} UTC",
        fontsize=8.5,
        fontname="helv",
        color=(0.4, 0.45, 0.52),
    )
    y = 112.0

    # Section 1: Student Details
    write_section_header("1. Student Identity")
    write_line(f"Full Name: {identity.get('full_name') or 'Not provided'}", bold=True)
    write_line(
        f"Roll Number: {identity.get('roll_number') or 'Not set'}    |    "
        f"Student ID: {identity.get('student_code') or 'N/A'}"
    )
    sec_str = f" (Section {identity.get('section')})" if identity.get("section") else ""
    write_line(
        f"Class: {identity.get('class_name') or 'Not set'}{sec_str}    |    "
        f"Academic Year: {report.get('academic_year', '2026-2027')}"
    )

    # Section 2: Subject-Wise Performance Summary
    write_section_header("2. Subject-Wise Performance (Teacher-Approved Results Only)")
    write_line(
        f"Completed Assignments: {progress.get('completed_assignments', 0)}   |   "
        f"Pending Assignments: {progress.get('pending_assignments', 0)}   |   "
        f"Approved Practicals: {progress.get('approved_practicals', 0)}"
    )
    subj_list = progress.get("subject_performance") or []
    if not subj_list:
        write_line("No teacher-approved results released yet for this academic year.")
    else:
        for s in subj_list:
            write_line(
                f"  - {s['subject']}: {s['earned_marks']} / {s['max_marks']} "
                f"({s['percentage']}%) across {s['approved_assessments']} approved assessment(s)"
            )

    # Section 3: Assignment History
    write_section_header("3. Assignment History")
    if not assignments:
        write_line("No assignments submitted in this academic year.")
    else:
        for item in assignments:
            if item.get("is_released") and item.get("teacher_approved_marks") is not None:
                score_str = f"{item['teacher_approved_marks']} / {item['max_marks']} (Teacher Approved)"
            else:
                score_str = f"Pending Teacher Review / Approval ({item.get('evaluation_status', 'submitted')})"
            write_line(
                f"  - {item['assignment_title']} [{item.get('subject', 'Mathematics')}] — {score_str}",
                bold=bool(item.get("is_released")),
            )
            if item.get("teacher_feedback"):
                write_line(
                    f"      Teacher Feedback: {item['teacher_feedback'][:95]}",
                    size=9.5,
                    color=(0.25, 0.3, 0.36),
                )

    # Section 4: Practical Examination Marks
    write_section_header("4. Practical Examination Record (Teacher-Approved)")
    approved_practicals = [p for p in practicals if p.get("status") == "approved"]
    if not approved_practicals:
        write_line("No approved practical examination records for this academic year.")
    else:
        for p in approved_practicals:
            write_line(
                f"  - {p['title']} [{p.get('subject', '')}] ({p.get('exam_date', '')}): "
                f"{p.get('total_marks')} / {p.get('max_marks')} (Approved by {p.get('approved_by')})",
                bold=True,
            )
            if p.get("remarks"):
                write_line(
                    f"      Teacher Remarks: {p['remarks'][:95]}",
                    size=9.5,
                    color=(0.25, 0.3, 0.36),
                )

    # Section 5: Teacher Remarks & Observations
    write_section_header("5. Teacher Remarks & Learning Support")
    remarks = (report.get("teacher_remarks") or "").strip()
    write_line(
        f"Overall Teacher Remarks: {remarks if remarks else 'No additional overall remarks recorded.'}"
    )
    diffs = progress.get("repeated_difficulties") or []
    if diffs:
        write_line(
            f"Observed Difficulty Areas (Advisory): {', '.join(diffs[:4])}",
            size=9.5,
            color=(0.35, 0.28, 0.12),
        )
    recs = progress.get("improvement_recommendations") or []
    if recs:
        write_line(
            f"Recommended Practice (Advisory): {recs[0][:95]}",
            size=9.5,
            color=(0.2, 0.32, 0.25),
        )

    # Privacy Footer
    ensure_space(28)
    y += 10
    page.draw_line((margin_x, y), (549, y), color=(0.82, 0.85, 0.9), width=0.6)
    y += 14
    write_line(
        "Confidential student record — authorized guardian use only. Teacher retains final grading authority.",
        size=8.5,
        color=(0.45, 0.48, 0.54),
    )

    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes
