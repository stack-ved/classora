"""Validated domain contracts for permanent student identity and classroom management."""

from datetime import datetime
from enum import Enum

from pydantic import Field, model_validator

from app.domain.models import _require_timezone_aware
from app.schemas.common import IdentifierStr, NyayaBaseSchema


class ClassroomStatus(str, Enum):
    """Availability status for a teacher-managed classroom."""

    ACTIVE = "active"
    INACTIVE = "inactive"


class EnrollmentStatus(str, Enum):
    """Status of a student's membership in a classroom."""

    ACTIVE = "active"
    REMOVED = "removed"


class StudentProfile(NyayaBaseSchema):
    """Permanent student identity record with random non-sequential public Student ID."""

    profile_id: IdentifierStr
    actor_id: IdentifierStr
    student_code: str = Field(pattern=r"^NYM-\d{4}-\d{6}$")
    public_student_id: str | None = Field(default=None, pattern=r"^CLS-[A-Z0-9]{8}$")
    display_name: str = Field(min_length=1, max_length=120)
    full_name: str | None = Field(default=None, max_length=120)
    email: str | None = Field(default=None, max_length=160)
    roll_number: str | None = Field(default=None, max_length=40)
    academic_level: str | None = Field(default=None, max_length=80)
    class_name: str | None = Field(default=None, max_length=60)
    section: str | None = Field(default=None, max_length=32)
    academic_year: str = Field(default="2026-2027", min_length=4, max_length=32)
    institution: str = Field(default="Classora Academy", min_length=1, max_length=160)
    admission_number: str | None = Field(default=None, max_length=64)
    photo_url: str | None = Field(default=None, max_length=500)
    photo_storage_ref: str | None = Field(default=None, max_length=128)
    guardian_verification_status: str | None = Field(default=None, max_length=64)
    created_at: datetime
    updated_at: datetime | None = None

    @property
    def is_identity_complete(self) -> bool:
        return bool(
            (self.full_name or "").strip()
            and (self.roll_number or "").strip()
            and (self.class_name or "").strip()
            and (self.academic_year or "").strip()
            and (self.institution or "").strip()
        )

    @property
    def missing_identity_fields(self) -> list[str]:
        missing: list[str] = []
        if not (self.full_name or "").strip():
            missing.append("full_name")
        if not (self.roll_number or "").strip():
            missing.append("roll_number")
        if not (self.class_name or "").strip():
            missing.append("class_name")
        if not (self.academic_year or "").strip():
            missing.append("academic_year")
        if not (self.institution or "").strip():
            missing.append("institution")
        return missing

    @model_validator(mode="after")
    def _validate_timestamps(self) -> "StudentProfile":
        _require_timezone_aware(self.created_at, "created_at")
        if self.updated_at is not None:
            _require_timezone_aware(self.updated_at, "updated_at")
        return self


class Classroom(NyayaBaseSchema):
    """Teacher-owned classroom with unique unpredictable enrollment code."""

    classroom_id: IdentifierStr
    teacher_id: IdentifierStr
    teacher_name: str = Field(min_length=1, max_length=120)
    name: str = Field(min_length=1, max_length=120)
    subject: str = Field(min_length=1, max_length=80)
    grade_level: str = Field(min_length=1, max_length=40)
    description: str = Field(default="", max_length=1000)
    invitation_code: str = Field(
        min_length=8,
        max_length=32,
        pattern=r"^[A-Z0-9-]+$",
    )
    status: ClassroomStatus = ClassroomStatus.ACTIVE
    created_at: datetime
    updated_at: datetime

    @model_validator(mode="after")
    def _validate_timestamps(self) -> "Classroom":
        _require_timezone_aware(self.created_at, "created_at")
        _require_timezone_aware(self.updated_at, "updated_at")
        if self.updated_at < self.created_at:
            raise ValueError("updated_at cannot be earlier than created_at.")
        return self


class ClassroomMembership(NyayaBaseSchema):
    """Enrolled student membership inside a classroom."""

    membership_id: IdentifierStr
    classroom_id: IdentifierStr
    student_profile_id: IdentifierStr
    student_actor_id: IdentifierStr
    student_code: str = Field(pattern=r"^NYM-\d{4}-\d{6}$")
    student_name: str = Field(min_length=1, max_length=120)
    roll_number: str | None = None
    class_name: str | None = None
    section: str | None = None
    academic_year: str | None = None
    status: EnrollmentStatus = EnrollmentStatus.ACTIVE
    enrolled_at: datetime

    @model_validator(mode="after")
    def _validate_timestamps(self) -> "ClassroomMembership":
        _require_timezone_aware(self.enrolled_at, "enrolled_at")
        return self


class StudentNotification(NyayaBaseSchema):
    """In-app student notification created when a classroom assignment is published."""

    notification_id: IdentifierStr
    student_actor_id: IdentifierStr
    classroom_id: IdentifierStr
    classroom_name: str = Field(min_length=1, max_length=120)
    assignment_id: IdentifierStr
    assignment_title: str = Field(min_length=1, max_length=200)
    due_at: datetime | None = None
    link_path: str = Field(min_length=1, max_length=255)
    message: str = Field(min_length=1, max_length=500)
    is_read: bool = False
    created_at: datetime
    read_at: datetime | None = None

    @model_validator(mode="after")
    def _validate_notification_timestamps(self) -> "StudentNotification":
        _require_timezone_aware(self.created_at, "created_at")
        if self.due_at is not None:
            _require_timezone_aware(self.due_at, "due_at")
        if self.read_at is not None:
            _require_timezone_aware(self.read_at, "read_at")
        return self
