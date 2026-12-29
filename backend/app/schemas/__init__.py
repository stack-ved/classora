"""Pydantic schemas for request and response validation."""

from app.schemas.common import (
    ConfidenceScore,
    IdentifierStr,
    MarksValue,
    MaxMarksValue,
    NyayaBaseSchema,
)
from app.schemas.evaluation import (
    ConfidenceInfo,
    EvaluationResult,
    EvaluationStatus,
    ReviewReason,
)
from app.schemas.evidence import (
    BoundingBox,
    EvidenceReference,
    MathematicalEvidence,
    RecognizedStep,
    VerificationStatus,
)
from app.schemas.health import HealthResponse
from app.schemas.submission import (
    MathSubmission,
    SubmissionMetadata,
    SubmissionSource,
)
from app.schemas.system import (
    ErrorResponse,
    ReadinessResponse,
    SystemInfoResponse,
    ValidationErrorDetail,
)

__all__ = [
    "BoundingBox",
    "ConfidenceInfo",
    "ConfidenceScore",
    "ErrorResponse",
    "EvaluationResult",
    "EvaluationStatus",
    "EvidenceReference",
    "HealthResponse",
    "IdentifierStr",
    "MarksValue",
    "MathSubmission",
    "MathematicalEvidence",
    "MaxMarksValue",
    "NyayaBaseSchema",
    "ReadinessResponse",
    "RecognizedStep",
    "ReviewReason",
    "SubmissionMetadata",
    "SubmissionSource",
    "SystemInfoResponse",
    "ValidationErrorDetail",
    "VerificationStatus",
]

