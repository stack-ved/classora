"""Reusable Pydantic base schema and validated domain primitive types."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

IdentifierStr = Annotated[
    str,
    StringConstraints(
        min_length=1,
        max_length=128,
        pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]*$",
    ),
]

ConfidenceScore = Annotated[float, Field(ge=0.0, le=1.0, allow_inf_nan=False)]
MarksValue = Annotated[float, Field(ge=0.0, allow_inf_nan=False)]
MaxMarksValue = Annotated[float, Field(gt=0.0, allow_inf_nan=False)]


class NyayaBaseSchema(BaseModel):
    """Base schema enforcing strict field validation and clean serialization."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        validate_assignment=True,
    )
