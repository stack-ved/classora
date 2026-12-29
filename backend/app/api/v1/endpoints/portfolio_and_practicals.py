"""FastAPI endpoints for Digital Student Portfolios, Practical Examinations,
Guardian Progress Reports, Controlled Report Sharing, and Academic Audit Logs.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import Field

from app.api.dependencies import (
    ActorContext,
    ActorRole,
    get_current_actor,
    get_db_manager,
    require_student,
    require_teacher,
)
from app.evaluation.report_pdf import render_guardian_report_pdf
from app.persistence import DatabaseManager, StudentProfileRepository
from app.persistence.portfolio_repository import (
    GuardianReportRepository,
    PortfolioRepository,
    PracticalAssessmentRepository,
)
from app.schemas.common import NyayaBaseSchema

router = APIRouter(tags=["Portfolio, Practicals & Guardian Reports"])


# ---------------------------------------------------------------------------
# Request Schemas
# ---------------------------------------------------------------------------


class PracticalCriterionInput(NyayaBaseSchema):
    criterion_id: str | None = Field(default=None, max_length=64)
    name: str = Field(min_length=1, max_length=120)
    max_marks: float = Field(gt=0, le=500)


class PracticalCreateRequest(NyayaBaseSchema):
    title: str = Field(min_length=1, max_length=200)
    subject: str = Field(default="Mathematics", min_length=1, max_length=80)
    academic_year: str = Field(default="2026-2027", min_length=4, max_length=32)
    exam_date: str = Field(min_length=4, max_length=32)
    criteria: list[PracticalCriterionInput] = Field(min_length=1, max_length=20)
    status: str = Field(default="open", pattern=r"^(draft|open|completed)$")


class PracticalMarksSaveRequest(NyayaBaseSchema):
    criterion_marks: dict[str, float | None]
    remarks: str = Field(default="", max_length=2000)
    approve: bool = False
    correction_reason: str = Field(default="", max_length=500)


class GuardianLinkCreateRequest(NyayaBaseSchema):
    guardian_name: str = Field(min_length=2, max_length=120)
    guardian_email: str = Field(min_length=5, max_length=160)
    relationship: str = Field(default="Parent / Guardian", min_length=1, max_length=60)


class ReportGenerateRequest(NyayaBaseSchema):
    academic_year: str | None = Field(default=None, max_length=32)
    classroom_id: str | None = Field(default=None, max_length=64)
    teacher_remarks: str = Field(default="", max_length=4000)


class ReportShareCreateRequest(NyayaBaseSchema):
    guardian_link_id: str = Field(min_length=1, max_length=64)
    expires_in_days: int = Field(default=7, ge=1, le=30)


class GuardianReportAccessRequest(NyayaBaseSchema):
    guardian_email: str = Field(min_length=5, max_length=160)


# ---------------------------------------------------------------------------
# Digital Student Portfolio Endpoints
# ---------------------------------------------------------------------------


@router.get(
    "/students/me/portfolio",
    summary="Get Authenticated Student's Permanent Digital Portfolio",
)
def get_my_digital_portfolio(
    academic_year: str | None = Query(default=None, max_length=32),
    student: ActorContext = Depends(require_student),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    """Return the authenticated student's permanent academic portfolio (approved results only)."""
    profile = StudentProfileRepository(db).get_or_create_profile(student.actor_id)
    return PortfolioRepository(db).get_student_portfolio(
        profile.profile_id,
        academic_year=academic_year,
        include_teacher_only_fields=False,
    )


@router.get(
    "/teacher/students/{student_profile_id}/portfolio",
    summary="Get Enrolled Student's Permanent Digital Portfolio (Teacher)",
)
def get_teacher_student_portfolio(
    student_profile_id: str,
    academic_year: str | None = Query(default=None, max_length=32),
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    """Return a student's permanent digital portfolio for an authorized teacher."""
    repo = PortfolioRepository(db)
    if not repo.is_teacher_authorized_for_student(
        teacher_id=teacher.actor_id,
        student_profile_id=student_profile_id,
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to view the portfolio of a student outside your classrooms.",
        )
    return repo.get_student_portfolio(
        student_profile_id,
        academic_year=academic_year,
        include_teacher_only_fields=True,
    )


# ---------------------------------------------------------------------------
# Practical Examination Mark Management Endpoints
# ---------------------------------------------------------------------------


@router.post(
    "/classrooms/{classroom_id}/practicals",
    status_code=status.HTTP_201_CREATED,
    summary="Create Practical Assessment (Teacher)",
)
def create_practical_assessment(
    classroom_id: str,
    payload: PracticalCreateRequest,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    repo = PracticalAssessmentRepository(db)
    return repo.create_practical(
        classroom_id=classroom_id,
        teacher_id=teacher.actor_id,
        title=payload.title,
        subject=payload.subject,
        academic_year=payload.academic_year,
        exam_date=payload.exam_date,
        criteria=[c.model_dump() for c in payload.criteria],
        status=payload.status,
    )


@router.get(
    "/classrooms/{classroom_id}/practicals",
    summary="List Classroom Practical Assessments (Teacher)",
)
def list_classroom_practicals(
    classroom_id: str,
    academic_year: str | None = Query(default=None, max_length=32),
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    items = PracticalAssessmentRepository(db).list_by_classroom(
        classroom_id,
        teacher_id=teacher.actor_id,
        academic_year=academic_year,
    )
    return {"items": items, "total": len(items)}


@router.get(
    "/practicals/{practical_id}/sheet",
    summary="Open Practical Class Assessment Sheet (Teacher)",
)
def get_practical_assessment_sheet(
    practical_id: str,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    return PracticalAssessmentRepository(db).get_class_assessment_sheet(
        practical_id,
        teacher_id=teacher.actor_id,
    )


@router.put(
    "/practicals/{practical_id}/marks/{student_profile_id}",
    summary="Save Draft or Approve Practical Marks for a Student (Teacher)",
)
def save_practical_student_marks(
    practical_id: str,
    student_profile_id: str,
    payload: PracticalMarksSaveRequest,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    return PracticalAssessmentRepository(db).save_student_marks(
        practical_id=practical_id,
        student_profile_id=student_profile_id,
        criterion_marks=payload.criterion_marks,
        remarks=payload.remarks,
        teacher_id=teacher.actor_id,
        approve=payload.approve,
        correction_reason=payload.correction_reason,
    )


# ---------------------------------------------------------------------------
# Guardian Links, Progress Reports, PDF Download & Controlled Sharing
# ---------------------------------------------------------------------------


@router.post(
    "/teacher/students/{student_profile_id}/guardians",
    status_code=status.HTTP_201_CREATED,
    summary="Link Authorized Guardian to Student (Teacher)",
)
def link_student_guardian(
    student_profile_id: str,
    payload: GuardianLinkCreateRequest,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    if not PortfolioRepository(db).is_teacher_authorized_for_student(
        teacher_id=teacher.actor_id,
        student_profile_id=student_profile_id,
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to manage guardians for a student outside your classrooms.",
        )
    return GuardianReportRepository(db).link_guardian(
        student_profile_id=student_profile_id,
        guardian_name=payload.guardian_name,
        guardian_email=payload.guardian_email,
        relationship=payload.relationship,
        teacher_id=teacher.actor_id,
    )


@router.get(
    "/teacher/students/{student_profile_id}/guardians",
    summary="List Linked Guardians for Student (Teacher)",
)
def list_student_guardians(
    student_profile_id: str,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    if not PortfolioRepository(db).is_teacher_authorized_for_student(
        teacher_id=teacher.actor_id,
        student_profile_id=student_profile_id,
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to view guardians for a student outside your classrooms.",
        )
    items = GuardianReportRepository(db).list_guardians(student_profile_id)
    return {"items": items, "total": len(items)}


@router.post(
    "/teacher/students/{student_profile_id}/reports",
    status_code=status.HTTP_201_CREATED,
    summary="Generate Student Progress Report (Teacher)",
)
def generate_student_progress_report(
    student_profile_id: str,
    payload: ReportGenerateRequest,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    if not PortfolioRepository(db).is_teacher_authorized_for_student(
        teacher_id=teacher.actor_id,
        student_profile_id=student_profile_id,
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to generate reports for a student outside your classrooms.",
        )
    return GuardianReportRepository(db).generate_report(
        student_profile_id=student_profile_id,
        teacher_id=teacher.actor_id,
        academic_year=payload.academic_year,
        classroom_id=payload.classroom_id,
        teacher_remarks=payload.teacher_remarks,
    )


@router.get(
    "/teacher/students/{student_profile_id}/reports",
    summary="List Generated Reports for Student (Teacher)",
)
def list_student_reports(
    student_profile_id: str,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    if not PortfolioRepository(db).is_teacher_authorized_for_student(
        teacher_id=teacher.actor_id,
        student_profile_id=student_profile_id,
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to view reports for a student outside your classrooms.",
        )
    items = GuardianReportRepository(db).list_reports_for_student(student_profile_id)
    return {"items": items, "total": len(items)}


@router.get(
    "/reports/{report_id}/pdf",
    summary="Download Guardian-Friendly Progress Report PDF (Authorized Teacher or Student)",
)
def download_report_pdf(
    report_id: str,
    actor: ActorContext = Depends(get_current_actor),
    db: DatabaseManager = Depends(get_db_manager),
) -> Response:
    report = GuardianReportRepository(db).get_report(report_id)
    if report is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Report not found.",
        )
    if actor.role == ActorRole.TEACHER:
        if report["generated_by_teacher_id"] != actor.actor_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not authorized to download another teacher's report.",
            )
    else:
        if report["student_actor_id"] != actor.actor_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not authorized to access another student's academic report.",
            )

    pdf_bytes = render_guardian_report_pdf(report)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="classora_report_{report_id}.pdf"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post(
    "/reports/{report_id}/shares",
    status_code=status.HTTP_201_CREATED,
    summary="Create Revocable Time-Limited Guardian Share (Teacher)",
)
def create_guardian_report_share(
    report_id: str,
    payload: ReportShareCreateRequest,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    return GuardianReportRepository(db).create_share(
        report_id=report_id,
        guardian_link_id=payload.guardian_link_id,
        teacher_id=teacher.actor_id,
        expires_in_days=payload.expires_in_days,
    )


@router.post(
    "/report-shares/{share_id}/revoke",
    summary="Revoke Guardian Report Share (Teacher)",
)
def revoke_guardian_report_share(
    share_id: str,
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    return GuardianReportRepository(db).revoke_share(
        share_id=share_id,
        teacher_id=teacher.actor_id,
    )


@router.post(
    "/guardian/shared-reports/{share_token}/access",
    summary="Authorized Guardian Report Preview (Email + Token Verification)",
)
def access_guardian_shared_report(
    share_token: str,
    payload: GuardianReportAccessRequest,
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    """Verify revocable token + expiry + linked guardian email before returning report."""
    return GuardianReportRepository(db).access_shared_report(
        share_token=share_token,
        guardian_email=payload.guardian_email,
    )


@router.post(
    "/guardian/shared-reports/{share_token}/pdf",
    summary="Authorized Guardian Report PDF Download (Email + Token Verification)",
)
def download_guardian_shared_report_pdf(
    share_token: str,
    payload: GuardianReportAccessRequest,
    db: DatabaseManager = Depends(get_db_manager),
) -> Response:
    report = GuardianReportRepository(db).access_shared_report(
        share_token=share_token,
        guardian_email=payload.guardian_email,
    )
    pdf_bytes = render_guardian_report_pdf(report)
    rep_id = report.get("report_id", "shared")
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="classora_guardian_report_{rep_id}.pdf"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get(
    "/teacher/audit-logs",
    summary="List Academic Record Audit Logs (Teacher)",
)
def list_academic_audit_logs(
    student_profile_id: str | None = Query(default=None, max_length=64),
    teacher: ActorContext = Depends(require_teacher),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    if student_profile_id and not PortfolioRepository(db).is_teacher_authorized_for_student(
        teacher_id=teacher.actor_id,
        student_profile_id=student_profile_id,
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to view audit logs for this student.",
        )
    items = GuardianReportRepository(db).list_audit_logs(
        student_profile_id=student_profile_id,
    )
    return {"items": items, "total": len(items)}
