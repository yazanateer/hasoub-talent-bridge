"""ORM models. Importing this package registers every table on ``Base.metadata``."""

from app.models.erased_cv_version import ErasedCvVersion
from app.models.parse_job import ParseJob, ParseJobStatus
from app.models.raw_extraction import RawExtraction
from app.models.structured_extraction import ExtractedField, StructuredExtraction

__all__ = [
    "ErasedCvVersion",
    "ExtractedField",
    "ParseJob",
    "ParseJobStatus",
    "RawExtraction",
    "StructuredExtraction",
]
