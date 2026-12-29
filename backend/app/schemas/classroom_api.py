"""API schemas for permanent student identity, teacher classrooms, and enrollments."""

from datetime import datetime

from pydantic import Field

from app.domain import (
    Classroom,
    ClassroomMembership,
    ClassroomStatus,
    EnrollmentStatus,
    StudentNotification,
    StudentProfile,
)
from app.schemas.common import IdentifierStr, NyayaBaseSchema


class StudentProfileResponse(NyayaBaseSchema):
    """Permanent student identity response (student_code & public_student_id are backend-assigned)."""

    profile_id: IdentifierStr
    actor_id: IdentifierStr
    student_code: str
    public_student_id: str | None = None
    display_name: str
    full_name: str | None = None
    email: str | None = None
    roll_number: str | None = None
    academic_level: str | None = None
    class_name: str | None = None
    section: str | None = None
    academic_year: str = "2026-2027"
    institution: str = "Classora Academy"
    admission_number: str | None = None
    photo_url: str | None = None
    has_uploaded_photo: bool = False
    guardian_verification_status: str | None = None
    is_identity_complete: bool = False
    missing_identity_fields: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime | None = None

    @classmethod
    def from_domain(cls, profile: StudentProfile) -> "StudentProfileResponse":
        return cls(
            profile_id=profile.profile_id,
            actor_id=profile.actor_id,
            student_code=profile.student_code,
            public_student_id=profile.public_student_id,
            display_name=profile.display_name,
            full_name=profile.full_name,
            email=profile.email,
            roll_number=profile.roll_number,
            academic_level=profile.academic_level,
            class_name=profile.class_name,
            section=profile.section,
            academic_year=profile.academic_year,
            institution=profile.institution,
            admission_number=profile.admission_number,
            photo_url=profile.photo_url,
            has_uploaded_photo=bool(profile.photo_storage_ref),
            guardian_verification_status=profile.guardian_verification_status,
            is_identity_complete=profile.is_identity_complete,
            missing_identity_fields=profile.missing_identity_fields,
            created_at=profile.created_at,
            updated_at=profile.updated_at,
        )


class StudentIdentityUpdateRequest(NyayaBaseSchema):
    """Validated student identity update payload (cannot modify email, Student ID, or guardian status)."""

    full_name: str = Field(min_length=2, max_length=120)
    roll_number: str = Field(min_length=1, max_length=40)
    academic_level: str | None = Field(default=None, max_length=80)
    class_name: str = Field(min_length=1, max_length=60)
    academic_year: str = Field(default="2026-2027", min_length=4, max_length=32)
    section: str | None = Field(default=None, max_length=32)
    institution: str = Field(default="Classora Academy", min_length=1, max_length=160)
    admission_number: str | None = Field(default=None, max_length=64)
    photo_url: str | None = Field(default=None, max_length=500)


class TeacherStudentPreviewResponse(NyayaBaseSchema):
    """Safe teacher preview for exact Student ID lookup (NEVER exposes guardian email or private records)."""

    profile_id: IdentifierStr
    public_student_id: str | None = None
    student_code: str
    full_name: str
    roll_number: str | None = None
    institution: str
    academic_level: str | None = None
    class_name: str | None = None
    section: str | None = None
    academic_year: str
    photo_url: str | None = None
    has_uploaded_photo: bool = False
    guardian_verified: bool
    is_profile_complete: bool
    can_be_enrolled: bool


class TeacherEnrollStudentRequest(NyayaBaseSchema):
    """Owning teacher request to enroll a student by Student ID."""

    student_id: str = Field(min_length=4, max_length=40)


class ClassroomCreateRequest(NyayaBaseSchema):
    """Teacher request payload to create a new classroom."""

    name: str = Field(min_length=1, max_length=120)
    subject: str = Field(min_length=1, max_length=80)
    grade_level: str = Field(min_length=1, max_length=40)
    description: str = Field(default="", max_length=1000)
    teacher_name: str | None = Field(default=None, min_length=1, max_length=120)


class ClassroomUpdateRequest(NyayaBaseSchema):
    """Teacher request payload to edit classroom information."""

    name: str | None = Field(default=None, min_length=1, max_length=120)
    subject: str | None = Field(default=None, min_length=1, max_length=80)
    grade_level: str | None = Field(default=None, min_length=1, max_length=40)
    description: str | None = Field(default=None, max_length=1000)


class ClassroomStatusUpdateRequest(NyayaBaseSchema):
    """Teacher request payload to activate or deactivate a classroom."""

    status: ClassroomStatus


class ClassroomJoinRequest(NyayaBaseSchema):
    """Optional student display name supplied during first-time enrollment."""

    display_name: str | None = Field(default=None, min_length=1, max_length=120)


class ClassroomResponse(NyayaBaseSchema):
    """Teacher-visible classroom details including invitation code and link path."""

    classroom_id: IdentifierStr
    teacher_id: IdentifierStr
    teacher_name: str
    name: str
    subject: str
    grade_level: str
    description: str
    invitation_code: str
    invitation_path: str
    status: ClassroomStatus
    student_count: int = Field(default=0, ge=0)
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_domain(
        cls,
        classroom: Classroom,
        *,
        student_count: int = 0,
    ) -> "ClassroomResponse":
        return cls(
            classroom_id=classroom.classroom_id,
            teacher_id=classroom.teacher_id,
            teacher_name=classroom.teacher_name,
            name=classroom.name,
            subject=classroom.subject,
            grade_level=classroom.grade_level,
            description=classroom.description,
            invitation_code=classroom.invitation_code,
            invitation_path=f"/join-class/{classroom.invitation_code}",
            status=classroom.status,
            student_count=student_count,
            created_at=classroom.created_at,
            updated_at=classroom.updated_at,
        )


class ClassroomListResponse(NyayaBaseSchema):
    items: list[ClassroomResponse]
    total: int = Field(ge=0)


class ClassroomInvitationPreviewResponse(NyayaBaseSchema):
    """Safe invitation preview exposing ZERO student PII or roster data."""

    classroom_name: str
    subject: str
    grade_level: str
    description: str
    teacher_name: str
    invitation_code: str
    is_active: bool


class ClassroomMemberResponse(NyayaBaseSchema):
    """Teacher-visible roster entry for an enrolled student."""

    membership_id: IdentifierStr
    classroom_id: IdentifierStr
    student_profile_id: IdentifierStr
    student_code: str
    student_name: str
    roll_number: str | None = None
    class_name: str | None = None
    section: str | None = None
    academic_year: str | None = None
    status: EnrollmentStatus
    enrolled_at: datetime

    @classmethod
    def from_domain(cls, membership: ClassroomMembership) -> "ClassroomMemberResponse":
        return cls(
            membership_id=membership.membership_id,
            classroom_id=membership.classroom_id,
            student_profile_id=membership.student_profile_id,
            student_code=membership.student_code,
            student_name=membership.student_name,
            roll_number=membership.roll_number,
            class_name=membership.class_name,
            section=membership.section,
            academic_year=membership.academic_year,
            status=membership.status,
            enrolled_at=membership.enrolled_at,
        )


class ClassroomMemberListResponse(NyayaBaseSchema):
    items: list[ClassroomMemberResponse]
    total: int = Field(ge=0)


class StudentClassroomSummaryResponse(NyayaBaseSchema):
    """Student-visible view of a classroom they have joined."""

    classroom_id: IdentifierStr
    name: str
    subject: str
    grade_level: str
    description: str
    teacher_name: str
    status: ClassroomStatus
    enrolled_at: datetime
    membership_status: EnrollmentStatus


class StudentClassroomListResponse(NyayaBaseSchema):
    student_profile: StudentProfileResponse
    items: list[StudentClassroomSummaryResponse]
    total: int = Field(ge=0)


class ClassroomJoinResponse(NyayaBaseSchema):
    classroom: StudentClassroomSummaryResponse
    student_profile: StudentProfileResponse
    membership_id: IdentifierStr


class StudentNotificationResponse(NyayaBaseSchema):
    notification_id: IdentifierStr
    classroom_id: IdentifierStr
    classroom_name: str
    assignment_id: IdentifierStr
    assignment_title: str
    due_at: datetime | None = None
    link_path: str
    message: str
    is_read: bool
    created_at: datetime
    read_at: datetime | None = None

    @classmethod
    def from_domain(cls, item: StudentNotification) -> "StudentNotificationResponse":
        return cls(
            notification_id=item.notification_id,
            classroom_id=item.classroom_id,
            classroom_name=item.classroom_name,
            assignment_id=item.assignment_id,
            assignment_title=item.assignment_title,
            due_at=item.due_at,
            link_path=item.link_path,
            message=item.message,
            is_read=item.is_read,
            created_at=item.created_at,
            read_at=item.read_at,
        )


class StudentNotificationListResponse(NyayaBaseSchema):
    items: list[StudentNotificationResponse]
    total: int = Field(ge=0)
    unread_count: int = Field(ge=0)
