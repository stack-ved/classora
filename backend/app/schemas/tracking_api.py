"""Pydantic API schemas for teacher tracking analytics and student progress."""

from datetime import datetime

from pydantic import Field

from app.schemas.common import IdentifierStr, MarksValue, MaxMarksValue, NyayaBaseSchema


class ClassroomAssignmentSummaryResponse(NyayaBaseSchema):
    assignment_id: IdentifierStr
    title: str
    status: str
    due_at: datetime | None = None
    published_at: datetime | None = None
    total_max_marks: MaxMarksValue
    allow_late_submissions: bool
    eligible_students: int = Field(ge=0)
    submitted_count: int = Field(ge=0)
    pending_count: int = Field(ge=0)
    late_count: int = Field(ge=0)
    awaiting_ocr_count: int = Field(ge=0)
    awaiting_review_count: int = Field(ge=0)
    reviewed_not_released_count: int = Field(ge=0)
    released_count: int = Field(ge=0)


class ClassroomOverviewResponse(NyayaBaseSchema):
    classroom_id: IdentifierStr
    classroom_name: str
    subject: str
    grade_level: str
    total_enrolled_students: int = Field(ge=0)
    total_published_assignments: int = Field(ge=0)
    total_submissions: int = Field(ge=0)
    pending_submissions: int = Field(ge=0)
    late_submissions: int = Field(ge=0)
    awaiting_ocr_or_evaluation: int = Field(ge=0)
    awaiting_teacher_review: int = Field(ge=0)
    reviewed_not_released: int = Field(ge=0)
    released_results: int = Field(ge=0)
    assignments: list[ClassroomAssignmentSummaryResponse]


class AssignmentTrackingRowResponse(NyayaBaseSchema):
    student_profile_id: IdentifierStr | None = None
    student_actor_id: IdentifierStr
    student_name: str
    student_code: str | None = None
    submission_id: IdentifierStr | None = None
    tracking_status: str
    submitted_at: datetime | None = None
    timeliness: str
    ocr_evaluation_status: str
    teacher_review_status: str
    is_released: bool
    provisional_marks: MarksValue | None = None
    confirmed_marks: MarksValue | None = None
    max_marks: MaxMarksValue


class AssignmentTrackingResponse(NyayaBaseSchema):
    assignment_id: IdentifierStr
    title: str
    classroom_id: IdentifierStr | None = None
    classroom_name: str | None = None
    status: str
    due_at: datetime | None = None
    due_timezone: str
    allow_late_submissions: bool
    total_max_marks: MaxMarksValue
    eligible_students: int = Field(ge=0)
    submitted_count: int = Field(ge=0)
    pending_count: int = Field(ge=0)
    late_count: int = Field(ge=0)
    awaiting_review_count: int = Field(ge=0)
    released_count: int = Field(ge=0)
    items: list[AssignmentTrackingRowResponse]


class StudentClassroomBriefResponse(NyayaBaseSchema):
    classroom_id: IdentifierStr
    name: str
    subject: str
    grade_level: str


class StudentAssignmentHistoryItemResponse(NyayaBaseSchema):
    assignment_id: IdentifierStr
    assignment_title: str
    classroom_id: IdentifierStr
    classroom_name: str
    due_at: datetime | None = None
    submission_id: IdentifierStr | None = None
    tracking_status: str
    submitted_at: datetime | None = None
    is_late: bool
    is_released: bool
    confirmed_marks: MarksValue | None = None
    max_marks: MaxMarksValue


class TeacherStudentProgressResponse(NyayaBaseSchema):
    student_profile_id: IdentifierStr
    student_actor_id: IdentifierStr
    student_code: str
    student_name: str
    enrolled_classrooms: list[StudentClassroomBriefResponse]
    total_eligible_assignments: int = Field(ge=0)
    submitted_assignments: int = Field(ge=0)
    pending_assignments: int = Field(ge=0)
    late_submissions: int = Field(ge=0)
    reviewed_assignments: int = Field(ge=0)
    released_results: int = Field(ge=0)
    history: list[StudentAssignmentHistoryItemResponse]


class StudentSelfProgressResponse(NyayaBaseSchema):
    """Student-safe dashboard progress summary (zero provisional or unreleased marks)."""

    enrolled_classrooms: int = Field(ge=0)
    available_assignments: int = Field(ge=0)
    submitted_assignments: int = Field(ge=0)
    pending_assignments: int = Field(ge=0)
    late_submissions: int = Field(ge=0)
    awaiting_teacher_review: int = Field(ge=0)
    released_results: int = Field(ge=0)


class UpcomingDeadlineResponse(NyayaBaseSchema):
    assignment_id: IdentifierStr
    title: str
    classroom_id: IdentifierStr | None = None
    classroom_name: str | None = None
    due_at: datetime
    submitted_count: int = Field(ge=0)
    pending_count: int = Field(ge=0)


class TeacherInboxItemResponse(NyayaBaseSchema):
    submission_id: IdentifierStr
    student_profile_id: IdentifierStr | None = None
    student_actor_id: IdentifierStr
    student_name: str
    student_code: str | None = None
    assignment_id: IdentifierStr
    assignment_title: str
    classroom_id: IdentifierStr | None = None
    classroom_name: str | None = None
    submitted_at: datetime
    is_late: bool
    evaluation_status: str
    ocr_status: str
    review_status: str
    provisional_marks: MarksValue | None = None
    confirmed_marks: MarksValue | None = None
    max_marks: MaxMarksValue


class TeacherWorkbenchResponse(NyayaBaseSchema):
    total_assignments: int = Field(ge=0)
    pending_submissions: int = Field(ge=0)
    awaiting_teacher_review: int = Field(ge=0)
    evaluated_submissions: int = Field(ge=0)
    recently_returned: int = Field(ge=0)
    upcoming_deadlines: list[UpcomingDeadlineResponse]
    inbox: list[TeacherInboxItemResponse]
    inbox_total: int = Field(ge=0)
