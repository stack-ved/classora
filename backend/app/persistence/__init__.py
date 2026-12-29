"""SQLite persistence and repository layer for NyayaMath AI."""

from app.persistence.classroom_repositories import (
    ClassroomRepository,
    NotificationRepository,
    StudentProfileRepository,
)
from app.persistence.database import (
    DatabaseManager,
    DuplicateRecordError,
    IntegrityConstraintError,
    PersistenceError,
    RecordNotFoundError,
)
from app.persistence.document_storage import (
    DocumentNotFoundError,
    DocumentStorageError,
    InvalidStorageKeyError,
    LocalDocumentStorage,
)
from app.persistence.portfolio_repository import (
    GuardianReportRepository,
    PortfolioRepository,
    PracticalAssessmentRepository,
)
from app.persistence.repositories import (
    AssignmentRepository,
    StudentResultRepository,
    SubmissionRepository,
    TeacherReviewRepository,
)
from app.persistence.tracking_repository import TrackingRepository

__all__ = [
    "AssignmentRepository",
    "ClassroomRepository",
    "DatabaseManager",
    "DocumentNotFoundError",
    "DocumentStorageError",
    "DuplicateRecordError",
    "GuardianReportRepository",
    "IntegrityConstraintError",
    "InvalidStorageKeyError",
    "LocalDocumentStorage",
    "NotificationRepository",
    "PersistenceError",
    "PortfolioRepository",
    "PracticalAssessmentRepository",
    "RecordNotFoundError",
    "StudentProfileRepository",
    "StudentResultRepository",
    "SubmissionRepository",
    "TeacherReviewRepository",
    "TrackingRepository",
]
